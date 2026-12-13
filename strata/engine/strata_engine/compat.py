"""Explainable transition-compatibility score between two tracks (A → B).

score = Σ wᵢ·sᵢ / Σ wᵢ over available components, each sᵢ ∈ [0, 1].
Components whose inputs are unknown are dropped (and reported), never guessed.
"""

from __future__ import annotations

import math
from typing import Any

DEFAULT_WEIGHTS = {"tempo": 0.30, "key": 0.25, "energy": 0.15, "timbre": 0.20, "groove": 0.10}
DEFAULT_MAX_PITCH_PCT = 6.0


def _camelot(code: str | None) -> tuple[int, str] | None:
    if not code:
        return None
    return int(code[:-1]), code[-1]


def key_relation(a: str | None, b: str | None) -> tuple[float, str] | None:
    ca, cb = _camelot(a), _camelot(b)
    if not ca or not cb:
        return None
    (na, la), (nb, lb) = ca, cb
    d = (nb - na) % 12
    step = min(d, 12 - d)
    if na == nb and la == lb:
        return 1.0, "same key"
    if la == lb and step == 1:
        return 0.9, "adjacent on the wheel (perfect fifth)"
    if na == nb:
        return 0.85, "relative major/minor"
    if la != lb and step == 1:
        return 0.6, "diagonal move (mood shift)"
    if la == lb and d == 2:
        return 0.5, "+2 energy boost"
    if la == lb and d == 7:
        return 0.45, "+1 semitone energy boost"
    return 0.1, "harmonic clash"


def tempo_relation(a: float | None, b: float | None, max_pitch_pct: float) -> tuple[float, str] | None:
    if not a or not b:
        return None
    best = None
    for factor, label in ((1.0, ""), (2.0, " (double-time)"), (0.5, " (half-time)")):
        pct = abs(b * factor / a - 1) * 100
        if best is None or pct < best[0]:
            best = (pct, label, factor)
    pct, label, factor = best  # type: ignore[misc]
    s = max(0.0, 1 - pct / max_pitch_pct)
    if factor != 1.0:
        s *= 0.85
    return s, f"{pct:.1f}% pitch change{label}"


def _lin(x: float, lo: float, hi: float) -> float:
    return max(0.0, min(1.0, (x - lo) / (hi - lo)))


def score(a: dict[str, Any], b: dict[str, Any], similarity: float | None,
          weights: dict[str, float] | None = None, max_pitch_pct: float = DEFAULT_MAX_PITCH_PCT) -> dict[str, Any]:
    """``a``/``b`` are track summaries from store.summarize()."""
    w = {**DEFAULT_WEIGHTS, **(weights or {})}
    comps: list[dict[str, Any]] = []
    unknown: list[str] = []

    def add(name: str, res: tuple[float, str] | None):
        if res is None:
            unknown.append(name)
        else:
            comps.append({"name": name, "score": round(res[0], 3), "weight": w[name], "detail": res[1]})

    bpm_a = (a.get("bpm") or {}).get("value")
    bpm_b = (b.get("bpm") or {}).get("value")
    add("tempo", tempo_relation(bpm_a, bpm_b, max_pitch_pct))

    ka, kb = a.get("key") or {}, b.get("key") or {}
    rel = key_relation(ka.get("camelot"), kb.get("camelot"))
    if rel:
        ca = 1.0 if ka.get("origin") == "user" else (ka.get("confidence") or 0.0)
        cb = 1.0 if kb.get("origin") == "user" else (kb.get("confidence") or 0.0)
        c = min(ca, cb)
        s = 0.5 + (rel[0] - 0.5) * c  # uncertain keys pull toward neutral
        rel = (s, f"{ka['camelot']} → {kb['camelot']}: {rel[1]}" + ("" if c >= 0.6 else f" (key confidence {c:.2f})"))
    add("key", rel)

    def prof(t: dict[str, Any], dim: str) -> float | None:
        return ((t.get("profile") or {}).get(dim) or {}).get("value")

    ea, eb = prof(a, "energy"), prof(b, "energy")
    add("energy", None if ea is None or eb is None else
        (1 - abs(eb - ea), f"energy {ea:.2f} → {eb:.2f} ({'+' if eb >= ea else ''}{eb - ea:.2f})"))
    add("timbre", None if similarity is None or math.isnan(similarity) else
        (_lin(similarity, -0.2, 0.9), f"sound similarity {similarity:.2f}"))
    ga, gb = prof(a, "groove"), prof(b, "groove")
    add("groove", None if ga is None or gb is None else (1 - abs(gb - ga), f"groove {ga:.2f} → {gb:.2f}"))

    tw = sum(c["weight"] for c in comps)
    total = sum(c["score"] * c["weight"] for c in comps) / tw if tw > 0 else None
    return {"score": None if total is None else round(total * 100, 1), "components": comps, "unknown": unknown}
