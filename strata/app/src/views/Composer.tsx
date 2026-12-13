import { useEffect, useMemo, useState, type KeyboardEvent } from "react";
import type { ComposeParams, CurvePreset, SetItem } from "../api/types";
import { EnergyCurve } from "../components/Charts";
import { CompatBreakdown, Score } from "../components/common";
import { TrackPicker } from "../components/TrackPicker";
import { CURVES } from "../lib/curves";
import { bpm, duration, keyLabel } from "../lib/format";
import { navigate, useApp, useAsync } from "../state";

const CURVE_LABELS: Record<Exclude<CurvePreset, "custom">, string> = {
  warmup: "Warm-up", journey: "Journey", peak: "Peak time", closing: "Closing", flat: "Steady",
};

export function Composer() {
  const { api, draft, setDraft, toast } = useApp();
  const { params, pool, result } = draft;
  const [busy, setBusy] = useState(false);
  const [sel, setSel] = useState<{ a: number; b: number } | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [inserting, setInserting] = useState(false);
  const stats = useAsync(() => api.stats(), []);
  const settings = useAsync(() => api.settings(), []);
  const items = result?.items ?? [];

  const setParams = (p: Partial<ComposeParams>) => setDraft((d) => ({ ...d, params: { ...d.params, ...p } }));
  const lockedFromItems = (its: SetItem[]) => its.flatMap((it, i) => (it.locked ? [{ position: i, track_id: it.track_id }] : []));

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    try { await fn(); } catch (e) { toast((e as Error).message, "error"); } finally { setBusy(false); }
  };

  const generate = () => run(async () => {
    const p = { ...params, locked: lockedFromItems(items), seed: params.seed };
    const r = await api.generate(p, pool);
    setDraft((d) => ({ ...d, params: p, result: r }));
    setSel(null);
  });

  const regenerate = () => run(async () => {
    if (!sel) return;
    const seed = params.seed + 1;
    const p = { ...params, seed, locked: lockedFromItems(items) };
    const r = await api.regenerate(p, pool, items.map((i) => i.track_id), sel.a, sel.b + 1);
    r.items.forEach((it, i) => { it.locked = items[i]?.track_id === it.track_id ? items[i].locked : it.locked; });
    setDraft((d) => ({ ...d, params: p, result: { ...r, warnings: r.warnings } }));
  });

  /** Re-score after manual edits (reorder, remove, insert, lock). */
  const applyEdit = (next: SetItem[]) => run(async () => {
    const ev = await api.evaluate(next.map((i) => i.track_id));
    let t = 0;
    const ratio = settings.data?.play_ratio ?? 0.7;
    const merged = ev.items.map((it, i) => {
      const out = { ...it, locked: next[i].locked, reason: next[i].reason, start_s: t };
      t += (it.track.duration_s ?? 0) * ratio;
      return out;
    });
    const scores = merged.flatMap((m) => (m.transition?.score != null ? [m.transition.score] : []));
    setDraft((d) => ({
      ...d,
      result: {
        items: merged,
        warnings: [],
        pool_size: d.result?.pool_size,
        summary: { tracks: merged.length, estimated_duration_s: t, mean_transition: scores.length ? scores.reduce((a, b) => a + b, 0) / scores.length : null, weakest_transition: scores.length ? Math.min(...scores) : null },
      },
    }));
  });

  const move = (i: number, d: number) => {
    const j = i + d;
    if (j < 0 || j >= items.length) return;
    const next = [...items];
    [next[i], next[j]] = [next[j], next[i]];
    setSel({ a: j, b: j });
    void applyEdit(next);
  };
  const remove = (i: number) => { const next = items.filter((_, k) => k !== i); setSel(null); void applyEdit(next); };
  const toggleLock = (i: number) => setDraft((d) => ({ ...d, result: d.result && { ...d.result, items: d.result.items.map((it, k) => (k === i ? { ...it, locked: !it.locked } : it)) } }));

  const onRowKey = (e: KeyboardEvent, i: number) => {
    if (e.altKey && e.key === "ArrowUp") { e.preventDefault(); move(i, -1); }
    else if (e.altKey && e.key === "ArrowDown") { e.preventDefault(); move(i, 1); }
    else if (e.key === "ArrowDown") { e.preventDefault(); (document.getElementById(`seq-${i + 1}`) as HTMLElement | null)?.focus(); if (e.shiftKey && sel) setSel({ a: sel.a, b: Math.min(items.length - 1, i + 1) }); else setSel({ a: i + 1, b: i + 1 }); }
    else if (e.key === "ArrowUp") { e.preventDefault(); (document.getElementById(`seq-${i - 1}`) as HTMLElement | null)?.focus(); if (e.shiftKey && sel) setSel({ a: Math.max(0, Math.min(sel.a, i - 1)), b: sel.b }); else setSel({ a: i - 1, b: i - 1 }); }
    else if (e.key === "l") toggleLock(i);
    else if (e.key === "Delete" || e.key === "Backspace") remove(i);
    else if (e.key === "r" && sel) void regenerate();
  };

  const curvePoints = params.curve === "custom" ? params.curve_points ?? CURVES.journey : CURVES[params.curve];
  const totalS = result?.summary?.estimated_duration_s || params.duration_min * 60;
  const ratio = settings.data?.play_ratio ?? 0.7;
  const placed = useMemo(() => items.map((it) => ({
    t: Math.min(1, ((it.start_s ?? 0) + ((it.track.duration_s ?? 0) * ratio) / 2) / Math.max(1, totalS)),
    e: it.reason?.energy_rank ?? it.track.profile.energy?.value ?? null,
    target: it.reason?.energy_target,
  })), [items, totalS, ratio]);

  const save = () => run(async () => {
    const name = draft.name.trim() || `Set ${new Date().toLocaleDateString()}`;
    const body = { name, params: { ...params, pool }, items: items.map((i) => ({ track_id: i.track_id, locked: !!i.locked })) };
    const s = draft.savedId ? await api.updateSet(draft.savedId, body) : await api.createSet(body);
    setDraft((d) => ({ ...d, savedId: s.id, name: s.name }));
    toast(`Saved “${s.name}”`);
  });

  useEffect(() => { if (sel && sel.b >= items.length) setSel(null); }, [items.length, sel]);
  const genres = stats.data?.top_genres.map(([g]) => g) ?? [];

  return (
    <div className="view fill">
      <div className="view-head">
        <div><div className="eyebrow">Compose</div><h1>Set Composer</h1></div>
        <div style={{ display: "flex", gap: 8, alignItems: "flex-end" }}>
          <label className="field"><span>Set name</span><input className="input" style={{ width: 240 }} value={draft.name} onChange={(e) => setDraft((d) => ({ ...d, name: e.target.value }))} placeholder="Untitled set" /></label>
          <button className="btn" disabled={!items.length || busy} onClick={save}>{draft.savedId ? "Save changes" : "Save set"}</button>
          {draft.savedId && <button className="btn ghost" onClick={() => navigate({ name: "sets", id: draft.savedId })}>Open in Saved Sets</button>}
        </div>
      </div>
      <div className="composer">
        <form className="panel" onSubmit={(e) => { e.preventDefault(); void generate(); }} aria-label="Set parameters">
          <h2>Shape</h2>
          <div className="grid cols-2" style={{ gap: 10 }}>
            <label className="field"><span>Duration (min)</span><input className="input" type="number" min={5} max={720} value={params.duration_min} onChange={(e) => setParams({ duration_min: Number(e.target.value) })} /></label>
            <label className="field"><span>Artist gap (tracks)</span><input className="input" type="number" min={0} max={20} value={params.artist_gap} onChange={(e) => setParams({ artist_gap: Number(e.target.value) })} /></label>
            <label className="field"><span>BPM start</span><input className="input" type="number" step={0.5} value={params.bpm_start ?? ""} onChange={(e) => setParams({ bpm_start: e.target.value ? Number(e.target.value) : null })} /></label>
            <label className="field"><span>BPM end</span><input className="input" type="number" step={0.5} value={params.bpm_end ?? ""} onChange={(e) => setParams({ bpm_end: e.target.value ? Number(e.target.value) : null })} /></label>
          </div>
          <fieldset style={{ border: "none", padding: 0, margin: "14px 0 0" }}>
            <legend className="eyebrow" style={{ marginBottom: 8 }}>Energy curve</legend>
            <div className="chips">
              {(Object.keys(CURVE_LABELS) as (keyof typeof CURVE_LABELS)[]).map((c) => (
                <button type="button" key={c} className="chip" aria-pressed={params.curve === c} onClick={() => setParams({ curve: c })}>{CURVE_LABELS[c]}</button>
              ))}
            </div>
            <div style={{ marginTop: 10 }}><EnergyCurve points={curvePoints} height={70} /></div>
            <p className="hint" style={{ margin: "4px 0 0" }}>Targets are relative to the pool: 0 = its calmest track, 1 = its most intense.</p>
          </fieldset>
          <label className="field" style={{ marginTop: 12 }}><span>Vocals</span>
            <select className="input" value={params.vocal} onChange={(e) => setParams({ vocal: e.target.value as ComposeParams["vocal"] })}>
              <option value="any">No preference</option><option value="avoid">Prefer instrumental</option><option value="prefer">Prefer vocal</option>
            </select>
          </label>
          {params.vocal !== "any" && <p className="hint">Uses vocal intensity you set per track; tracks without a value are treated as neutral.</p>}

          <h2 style={{ marginTop: 20 }}>Pool</h2>
          <div className="chips" style={{ marginBottom: 8 }}>
            <button type="button" className="chip" aria-pressed={!pool.track_ids?.length} onClick={() => setDraft((d) => ({ ...d, pool: { ...d.pool, track_ids: undefined } }))}>Whole library</button>
            <button type="button" className="chip" aria-pressed={!!pool.track_ids?.length} disabled={!pool.track_ids?.length}>Picked tracks ({pool.track_ids?.length ?? 0})</button>
            {!!pool.track_ids?.length && <button type="button" className="btn ghost sm" onClick={() => setDraft((d) => ({ ...d, pool: { ...d.pool, track_ids: undefined } }))}>Clear picks</button>}
          </div>
          {genres.length > 0 && (
            <div className="field"><span>Genres (from tags)</span>
              <div className="chips">
                {genres.map((g) => {
                  const on = pool.genres?.includes(g) ?? false;
                  return <button type="button" key={g} className="chip" aria-pressed={on} onClick={() => setDraft((d) => ({ ...d, pool: { ...d.pool, genres: on ? d.pool.genres?.filter((x) => x !== g) : [...(d.pool.genres ?? []), g] } }))}>{g}</button>;
                })}
              </div>
            </div>
          )}
          <div className="grid cols-2" style={{ gap: 10, marginTop: 10 }}>
            <label className="field"><span>Pool BPM min</span><input className="input" type="number" value={pool.bpm_min ?? ""} onChange={(e) => setDraft((d) => ({ ...d, pool: { ...d.pool, bpm_min: e.target.value ? Number(e.target.value) : null } }))} /></label>
            <label className="field"><span>Pool BPM max</span><input className="input" type="number" value={pool.bpm_max ?? ""} onChange={(e) => setDraft((d) => ({ ...d, pool: { ...d.pool, bpm_max: e.target.value ? Number(e.target.value) : null } }))} /></label>
          </div>
          <button className="btn primary" type="submit" disabled={busy} style={{ marginTop: 18, width: "100%", justifyContent: "center" }}>
            {busy ? "Composing…" : items.length ? "Regenerate (keep locks)" : "Generate set"}
          </button>
          <p className="hint">Locked tracks keep their position. Alternatives: change nothing and regenerate a section.</p>
        </form>

        <section className="panel" style={{ display: "flex", flexDirection: "column", padding: 0 }} aria-label="Sequence">
          <div style={{ padding: "14px 16px 6px", display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
            <h2 style={{ margin: 0 }}>Sequence</h2>
            {result?.summary && (
              <span className="num muted" style={{ fontSize: 12 }}>
                {result.summary.tracks} tracks · ≈{duration(result.summary.estimated_duration_s)} · mean transition {result.summary.mean_transition?.toFixed(0) ?? "—"} · weakest {result.summary.weakest_transition?.toFixed(0) ?? "—"}
                {result.pool_size != null && ` · pool ${result.pool_size}`}
              </span>
            )}
            <span className="spacer" />
            <button className="btn sm" disabled={!sel || busy} onClick={() => void regenerate()} title="Regenerate selected slots (r)">
              Regenerate {sel ? `${sel.a + 1}–${sel.b + 1}` : "selection"}
            </button>
            <button className="btn sm" disabled={busy} onClick={() => setInserting(true)}>Insert track…</button>
          </div>
          {items.length > 0 && <div style={{ padding: "0 16px" }}><EnergyCurve points={curvePoints} placed={placed} height={90} /></div>}
          {result?.warnings.map((w) => <div key={w} className="banner warn" style={{ margin: "6px 16px" }}>{w}</div>)}
          <div className="list" style={{ overflow: "auto", flex: 1 }} role="listbox" aria-multiselectable aria-label="Set tracks. Arrow keys move, Shift extends selection, Alt+arrows reorder, l locks, Delete removes, r regenerates selection.">
            {items.length === 0 && (
              <div className="empty">
                <strong>No set yet</strong>
                <span>Choose a shape and press Generate. Only analysed tracks with a detected or corrected BPM are used.</span>
              </div>
            )}
            {items.map((it, i) => {
              const inSel = sel && i >= sel.a && i <= sel.b;
              return (
                <div key={`${it.track_id}-${i}`}>
                  {i > 0 && it.transition && (
                    <button className="transition-row" style={{ all: "unset", display: "flex", gap: 8, alignItems: "center", padding: "2px 10px 2px 46px", fontSize: 11, color: "var(--ash)", fontFamily: "var(--font-mono)", cursor: "pointer", background: "var(--carbon)", borderBottom: "1px solid var(--rule)", width: "100%", boxSizing: "border-box" }}
                            onClick={() => setOpen(open === i ? null : i)} aria-expanded={open === i} aria-label={`Transition ${i} to ${i + 1}, score ${it.transition.score}`}>
                      <Score value={it.transition.score} />
                      <span>{it.transition.components.filter((c) => c.score < 0.6).map((c) => c.detail).join(" · ") || "smooth"}</span>
                    </button>
                  )}
                  {open === i && it.transition && <div style={{ padding: "8px 16px 12px 46px", background: "var(--carbon)" }}><CompatBreakdown compat={it.transition} /></div>}
                  <div id={`seq-${i}`} role="option" aria-selected={!!inSel} tabIndex={0}
                       className={`li ${inSel ? "selected" : ""} ${it.locked ? "locked" : ""}`}
                       style={{ gridTemplateColumns: "26px 52px minmax(0,1fr) 60px 40px 48px auto" }}
                       onClick={(e) => setSel(e.shiftKey && sel ? { a: Math.min(sel.a, i), b: Math.max(sel.b, i) } : { a: i, b: i })}
                       onKeyDown={(e) => onRowKey(e, i)}>
                    <span className="num muted" style={{ fontSize: 12 }}>{i + 1}</span>
                    <span className="num muted" style={{ fontSize: 11 }}>{duration(it.start_s)}</span>
                    <div style={{ minWidth: 0 }}>
                      <div className="t">{it.track.title}</div>
                      <div className="sub">{it.track.artist}</div>
                    </div>
                    <span className="num" style={{ fontSize: 12 }}>{bpm(it.track.bpm)}</span>
                    <span className="num" style={{ fontSize: 12 }}>{keyLabel(it.track.key)}</span>
                    <span className="num muted" style={{ fontSize: 11 }} title="Energy estimate (0–10)">{it.track.profile.energy?.value != null ? (it.track.profile.energy.value * 10).toFixed(1) : "—"}</span>
                    <span style={{ display: "flex", gap: 2 }}>
                      <button className="btn ghost sm" aria-pressed={!!it.locked} aria-label={it.locked ? "Unlock" : "Lock"} title="Lock position (l)" onClick={(e) => { e.stopPropagation(); toggleLock(i); }}>{it.locked ? "■" : "□"}</button>
                      <button className="btn ghost sm" aria-label="Move up" title="Alt+↑" onClick={(e) => { e.stopPropagation(); move(i, -1); }}>↑</button>
                      <button className="btn ghost sm" aria-label="Move down" title="Alt+↓" onClick={(e) => { e.stopPropagation(); move(i, 1); }}>↓</button>
                      <button className="btn ghost sm danger" aria-label="Remove" title="Delete" onClick={(e) => { e.stopPropagation(); remove(i); }}>×</button>
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      </div>
      {inserting && (
        <div className="dialog-backdrop" role="dialog" aria-modal aria-label="Insert track" onKeyDown={(e) => e.key === "Escape" && setInserting(false)}>
          <div className="panel dialog">
            <h2>Insert track {sel ? `after #${sel.b + 1}` : "at end"} <button className="btn ghost sm" onClick={() => setInserting(false)}>Close</button></h2>
            <TrackPicker autoFocus onPick={(t) => {
              const at = sel ? sel.b + 1 : items.length;
              const next = [...items];
              next.splice(at, 0, { position: at, track_id: t.id, track: t, locked: false });
              setInserting(false);
              void applyEdit(next);
            }} />
          </div>
        </div>
      )}
    </div>
  );
}
