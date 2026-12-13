"""Set composer: constrained beam search over a track pool.

Objective per placed track (all terms 0..1, weights configurable):
    w_t · transition compatibility (prev → this, and this → next locked track)
  + w_e · closeness to the target energy curve at this point of the set
  + w_b · closeness to the target BPM progression at this point of the set
  − penalties (artist repeated within `artist_gap` tracks, vocal preference)

Energy targets are matched against the *pool-relative rank* of each track's
energy (0 = lowest energy in the pool, 1 = highest). Heuristic energy estimates
are not calibrated across libraries, but their ordering is meaningful; ranks
make the curve presets behave consistently on any collection.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from . import compat

CURVES: dict[str, list[tuple[float, float]]] = {
    "warmup": [(0.0, 0.15), (0.6, 0.45), (1.0, 0.65)],
    "journey": [(0.0, 0.25), (0.35, 0.5), (0.7, 0.92), (0.85, 0.8), (1.0, 0.6)],
    "peak": [(0.0, 0.7), (0.5, 0.9), (1.0, 0.97)],
    "closing": [(0.0, 0.85), (0.5, 0.65), (1.0, 0.3)],
    "flat": [(0.0, 0.55), (1.0, 0.55)],
}

DEFAULT_OBJECTIVE = {"transition": 0.5, "energy": 0.3, "bpm": 0.2}


@dataclass
class ComposeParams:
    duration_min: float = 60.0
    bpm_start: float | None = None
    bpm_end: float | None = None
    curve: str = "journey"
    curve_points: list[tuple[float, float]] | None = None
    artist_gap: int = 3
    vocal: str = "any"            # any | avoid | prefer
    play_ratio: float = 0.7       # fraction of each track heard in the mix
    seed: int = 0
    beam_width: int = 48
    locked: list[dict[str, int]] = field(default_factory=list)  # [{position, track_id}]
    objective: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_OBJECTIVE))
    weights: dict[str, float] | None = None
    max_pitch_pct: float = compat.DEFAULT_MAX_PITCH_PCT

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ComposeParams":
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__ and v is not None}
        p = cls(**known)
        p.duration_min = float(min(max(p.duration_min, 5), 12 * 60))
        p.play_ratio = float(min(max(p.play_ratio, 0.2), 1.0))
        p.beam_width = int(min(max(p.beam_width, 4), 256))
        p.artist_gap = int(min(max(p.artist_gap, 0), 20))
        if p.vocal not in ("any", "avoid", "prefer"):
            raise ValueError("vocal must be any|avoid|prefer")
        if p.curve != "custom" and p.curve not in CURVES:
            raise ValueError(f"unknown curve '{p.curve}'")
        return p


def curve_at(points: list[tuple[float, float]], t: float) -> float:
    xs, ys = zip(*sorted(points))
    return float(np.interp(t, xs, ys))


class Pool:
    """Vectorised view of candidate tracks + pairwise compatibility matrix."""

    def __init__(self, tracks: list[dict[str, Any]], sim: np.ndarray, weights: dict[str, float] | None, max_pitch_pct: float):
        self.tracks = tracks
        self.ids = [t["id"] for t in tracks]
        self.index = {tid: i for i, tid in enumerate(self.ids)}
        n = len(tracks)
        g = lambda t, k: ((t.get("profile") or {}).get(k) or {}).get("value")  # noqa: E731
        self.bpm = np.array([(t.get("bpm") or {}).get("value") or np.nan for t in tracks], dtype=np.float64)
        self.dur = np.array([t.get("duration_s") or 0.0 for t in tracks], dtype=np.float64)
        energy = np.array([g(t, "energy") if g(t, "energy") is not None else np.nan for t in tracks])
        self.energy_known = ~np.isnan(energy)
        self.energy_rank = np.full(n, 0.5)
        if self.energy_known.sum() > 1:
            e = energy[self.energy_known]
            ranks = e.argsort().argsort() / (len(e) - 1)
            self.energy_rank[self.energy_known] = ranks
        self.vocal = np.array([g(t, "vocal") if g(t, "vocal") is not None else np.nan for t in tracks])
        self.artist = [(t.get("artist") or "").strip().lower() for t in tracks]
        self.sim = sim
        self.weights = {**compat.DEFAULT_WEIGHTS, **(weights or {})}
        self.max_pitch_pct = max_pitch_pct
        self.C = self._compat_matrix(tracks, energy)

    def _compat_matrix(self, tracks: list[dict[str, Any]], energy: np.ndarray) -> np.ndarray:
        """Vectorised equivalent of compat.score()/100 for all pairs (row → column)."""
        w = self.weights
        n = len(tracks)
        num = np.zeros((n, 2))
        valid_key = np.zeros(n, bool)
        kconf = np.zeros(n)
        for i, t in enumerate(tracks):
            k = t.get("key") or {}
            if k.get("camelot"):
                num[i] = (int(k["camelot"][:-1]), 0 if k["camelot"][-1] == "A" else 1)
                valid_key[i] = True
                kconf[i] = 1.0 if k.get("origin") == "user" else (k.get("confidence") or 0.0)
        acc = np.zeros((n, n))
        wsum = np.zeros((n, n))

        # tempo
        a, b = self.bpm[:, None], self.bpm[None, :]
        with np.errstate(invalid="ignore", divide="ignore"):
            pct = np.stack([np.abs(b * f / a - 1) * 100 for f in (1.0, 2.0, 0.5)])
        best = np.nanargmin(np.where(np.isnan(pct), np.inf, pct), axis=0)
        pmin = np.take_along_axis(pct, best[None], 0)[0]
        s = np.clip(1 - pmin / self.max_pitch_pct, 0, 1) * np.where(best == 0, 1.0, 0.85)
        m = ~np.isnan(pmin)
        acc[m] += w["tempo"] * s[m]
        wsum[m] += w["tempo"]

        # key
        na, nb = num[:, 0][:, None], num[:, 0][None, :]
        la, lb = num[:, 1][:, None], num[:, 1][None, :]
        d = (nb - na) % 12
        step = np.minimum(d, 12 - d)
        rel = np.full((n, n), 0.1)
        rel[(la == lb) & (d == 7)] = 0.45
        rel[(la == lb) & (d == 2)] = 0.5
        rel[(la != lb) & (step == 1)] = 0.6
        rel[(na == nb) & (la != lb)] = 0.85
        rel[(la == lb) & (step == 1)] = 0.9
        rel[(na == nb) & (la == lb)] = 1.0
        c = np.minimum(kconf[:, None], kconf[None, :])
        ks = 0.5 + (rel - 0.5) * c
        m = valid_key[:, None] & valid_key[None, :]
        acc[m] += w["key"] * ks[m]
        wsum[m] += w["key"]

        # energy (absolute estimate, as in pairwise score)
        m = self.energy_known[:, None] & self.energy_known[None, :]
        es = 1 - np.abs(energy[None, :] - energy[:, None])
        acc[m] += w["energy"] * es[m]
        wsum[m] += w["energy"]

        # timbre
        ts = np.clip((self.sim - (-0.2)) / 1.1, 0, 1)
        acc += w["timbre"] * ts
        wsum += w["timbre"]

        # groove
        groove = np.array([((t.get("profile") or {}).get("groove") or {}).get("value") for t in tracks], dtype=float)
        gk = ~np.isnan(groove)
        m = gk[:, None] & gk[None, :]
        gs = 1 - np.abs(groove[None, :] - groove[:, None])
        acc[m] += w["groove"] * gs[m]
        wsum[m] += w["groove"]

        with np.errstate(invalid="ignore", divide="ignore"):
            C = np.where(wsum > 0, acc / wsum, 0.0)
        np.fill_diagonal(C, 0.0)
        return C


@dataclass
class _Beam:
    seq: list[int]
    elapsed: float
    total: float
    terms: list[dict[str, float]]


def _search(pool: Pool, p: ComposeParams, prefix: list[int], n_slots: int | None, target_s: float,
            next_fixed: int | None, locked_at: dict[int, int], exclude: set[int],
            avoid: set[int] | None = None) -> list[_Beam]:
    obj = {**DEFAULT_OBJECTIVE, **(p.objective or {})}
    points = p.curve_points if p.curve == "custom" and p.curve_points else CURVES.get(p.curve, CURVES["journey"])
    rng = np.random.default_rng(p.seed)
    noise = rng.random(len(pool.ids)) * 0.03  # tie-breaker; changes with seed for alternatives
    eff = pool.dur * p.play_ratio
    median_bpm = float(np.nanmedian(pool.bpm)) if np.isfinite(pool.bpm).any() else 124.0
    b0 = p.bpm_start or median_bpm
    b1 = p.bpm_end or b0
    placeable = np.isfinite(pool.bpm) & (pool.dur > 30)

    start_elapsed = float(sum(eff[i] for i in prefix))
    beams = [_Beam(list(prefix), start_elapsed, 0.0, [])]
    slot = len(prefix)
    done: list[_Beam] = []
    max_slots = n_slots if n_slots is not None else 200

    for _ in range(max_slots):
        expanded: list[_Beam] = []
        for beam in beams:
            if n_slots is None and beam.elapsed >= target_s:
                done.append(beam)
                continue
            used = set(beam.seq) | exclude
            forced = locked_at.get(slot)
            if forced is not None:
                cand = np.array([forced])
            else:
                mask = placeable.copy()
                idx_used = [i for i in used if i < len(mask)]
                mask[idx_used] = False
                for li in locked_at.values():
                    mask[li] = False
                cand = np.flatnonzero(mask)
            if cand.size == 0:
                done.append(beam)
                continue
            t_mid = np.clip((beam.elapsed + eff[cand] / 2) / target_s, 0, 1)
            e_target = np.array([curve_at(points, x) for x in t_mid])
            b_target = b0 + (b1 - b0) * t_mid
            prev = beam.seq[-1] if beam.seq else None
            trans = pool.C[prev, cand] if prev is not None else np.full(cand.size, 0.75)
            nxt = locked_at.get(slot + 1, next_fixed if (n_slots is not None and slot + 1 == len(prefix) + n_slots) else None)
            if nxt is not None:
                trans = (trans + pool.C[cand, nxt]) / 2
            e_fit = 1 - np.abs(pool.energy_rank[cand] - e_target)
            with np.errstate(invalid="ignore"):
                b_fit = np.nan_to_num(np.clip(1 - np.abs(pool.bpm[cand] - b_target) / (b_target * 0.04), 0, 1))
            penalty = np.zeros(cand.size)
            if p.artist_gap > 0 and beam.seq:
                recent = {pool.artist[i] for i in beam.seq[-p.artist_gap:] if pool.artist[i]}
                penalty += np.array([0.35 if pool.artist[c] in recent else 0.0 for c in cand])
            if avoid:
                penalty += np.array([0.25 if int(c) in avoid else 0.0 for c in cand])
            if p.vocal != "any":
                v = pool.vocal[cand]
                known = ~np.isnan(v)
                if p.vocal == "avoid":
                    penalty[known] += 0.3 * v[known]
                else:
                    penalty[known] += 0.3 * (1 - v[known])
            step = obj["transition"] * trans + obj["energy"] * e_fit + obj["bpm"] * b_fit - penalty
            if forced is None:
                step = step + noise[cand]
            top = np.argsort(step)[::-1][: p.beam_width]
            for j in top:
                c = int(cand[j])
                expanded.append(_Beam(
                    beam.seq + [c], beam.elapsed + float(eff[c]), beam.total + float(step[j]),
                    beam.terms + [{"transition": float(trans[j]), "energy_fit": float(e_fit[j]), "bpm_fit": float(b_fit[j]),
                                   "energy_target": float(e_target[j]), "bpm_target": float(b_target[j]),
                                   "energy_rank": float(pool.energy_rank[c]),
                                   "penalty": float(penalty[j]), "step": float(step[j])}],
                ))
        if not expanded:
            break
        # rank by mean step score so longer/shorter sequences compete fairly
        expanded.sort(key=lambda b: b.total / max(1, len(b.terms)), reverse=True)
        beams = expanded[: p.beam_width]
        slot += 1
    done.extend(beams)
    done.sort(key=lambda b: b.total / max(1, len(b.terms)), reverse=True)
    return done


def compose(tracks: list[dict[str, Any]], sim: np.ndarray, p: ComposeParams) -> dict[str, Any]:
    pool = Pool(tracks, sim, p.weights, p.max_pitch_pct)
    locked_at: dict[int, int] = {}
    for lk in p.locked:
        if lk["track_id"] not in pool.index:
            raise ValueError(f"Locked track {lk['track_id']} is not in the pool")
        locked_at[int(lk["position"])] = pool.index[lk["track_id"]]
    target_s = p.duration_min * 60
    beams = _search(pool, p, [], None, target_s, None, locked_at, set())
    if not beams or not beams[0].seq:
        return {"items": [], "warnings": ["No placeable tracks: tracks need a BPM and a duration over 30 s."]}
    best = beams[0]
    # locks past the end of the generated sequence are appended in order
    for pos in sorted(locked_at):
        if pos >= len(best.seq) and locked_at[pos] not in best.seq:
            best.seq.append(locked_at[pos])
            best.terms.append({})
    return _result(pool, p, best.seq, best.terms, {pos for pos in locked_at})


def regenerate_section(tracks: list[dict[str, Any]], sim: np.ndarray, p: ComposeParams,
                       current: list[int], start: int, end: int) -> dict[str, Any]:
    """Replace slots [start, end) of ``current`` (track ids), keeping everything else fixed."""
    pool = Pool(tracks, sim, p.weights, p.max_pitch_pct)
    missing = [t for t in current if t not in pool.index]
    if missing:
        raise ValueError(f"Tracks {missing} are not in the pool")
    if not 0 <= start < end <= len(current):
        raise ValueError("Invalid section")
    seq = [pool.index[t] for t in current]
    locked_positions = {int(lk["position"]) for lk in p.locked}
    locked_at = {pos: seq[pos] for pos in locked_positions if start <= pos < end}
    eff = pool.dur * p.play_ratio
    target_s = float(sum(eff[i] for i in seq))
    prefix, old, suffix = seq[:start], seq[start:end], seq[end:]
    next_fixed = suffix[0] if suffix else None
    exclude = set(prefix) | set(suffix)
    # Offer alternatives: exclude the previous picks outright when the pool has enough
    # other placeable tracks, otherwise only penalise them (small, curated pools).
    previous = {i for i in old if i not in locked_at.values()}
    alt_exclude = exclude | previous
    placeable = int((np.isfinite(pool.bpm) & (pool.dur > 30)).sum())
    if placeable - len(alt_exclude) >= (end - start):
        beams = _search(pool, p, prefix, end - start, target_s, next_fixed, locked_at, alt_exclude)
    else:
        beams = _search(pool, p, prefix, end - start, target_s, next_fixed, locked_at, exclude, avoid=previous)
    best = beams[0]
    new_section = best.seq[len(prefix):]
    terms_prefix: list[dict[str, float]] = [{} for _ in prefix]
    full = prefix + new_section + suffix
    terms = terms_prefix + best.terms + [{} for _ in suffix]
    return _result(pool, p, full, terms, locked_positions)


def _result(pool: Pool, p: ComposeParams, seq: list[int], terms: list[dict[str, float]], locked: set[int]) -> dict[str, Any]:
    items = []
    warnings: list[str] = []
    elapsed = 0.0
    for pos, i in enumerate(seq):
        t = pool.tracks[i]
        item = {"position": pos, "track_id": t["id"], "locked": pos in locked, "start_s": round(elapsed, 1),
                "reason": {k: round(v, 3) for k, v in (terms[pos] if pos < len(terms) else {}).items()}}
        if pos > 0:
            prev = pool.tracks[seq[pos - 1]]
            s = float(pool.sim[seq[pos - 1], i])
            item["transition"] = compat.score(prev, t, s, pool.weights, p.max_pitch_pct)
        items.append(item)
        elapsed += float(pool.dur[i] * p.play_ratio)
    if not pool.energy_known.any():
        warnings.append("No energy estimates in pool; the energy curve was not applied.")
    if p.vocal != "any" and np.isnan(pool.vocal).all():
        warnings.append("Vocal preference ignored: no tracks have a vocal value. Set vocal intensity in Track Analysis.")
    if elapsed < p.duration_min * 60 * 0.9:
        warnings.append(f"Pool too small for {p.duration_min:.0f} min: set runs {elapsed / 60:.0f} min.")
    trans = [it["transition"]["score"] for it in items if it.get("transition") and it["transition"]["score"] is not None]
    return {
        "items": items,
        "summary": {"tracks": len(items), "estimated_duration_s": round(elapsed, 1),
                    "mean_transition": round(float(np.mean(trans)), 1) if trans else None,
                    "weakest_transition": round(float(np.min(trans)), 1) if trans else None},
        "warnings": warnings,
    }
