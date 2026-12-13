import { useEffect, useMemo, useRef, useState } from "react";
import type { TrackSummary } from "../api/types";
import { TrackTable, MiniTrack } from "../components/TrackTable";
import { CompatBreakdown, ErrorBanner, OriginTag, Confidence } from "../components/common";
import { useApp, useAsync, navigate, isTyping } from "../state";
import { bpm, duration, keyLabel } from "../lib/format";

const STATUS = ["", "done", "pending", "error"] as const;

export function Library() {
  const { api, libraryVersion, preview, setDraft, toast } = useApp();
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  const [bpmMin, setBpmMin] = useState("");
  const [bpmMax, setBpmMax] = useState("");
  const [camelot, setCamelot] = useState("");
  const [status, setStatus] = useState<(typeof STATUS)[number]>("");
  const [sort, setSort] = useState<{ key: string; dir: "asc" | "desc" }>({ key: "artist", dir: "asc" });
  const [selected, setSelected] = useState<TrackSummary | null>(null);
  const search = useRef<HTMLInputElement>(null);

  useEffect(() => { const t = setTimeout(() => setDebounced(q), 180); return () => clearTimeout(t); }, [q]);
  useEffect(() => {
    const on = (e: KeyboardEvent) => { if (e.key === "/" && !isTyping(e)) { e.preventDefault(); search.current?.focus(); } };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, []);

  const { data, error } = useAsync(
    () => api.tracks({ q: debounced, bpm_min: bpmMin || undefined, bpm_max: bpmMax || undefined, camelot: camelot || undefined, status: status || undefined, sort: sort.key, dir: sort.dir, limit: 5000 }),
    [debounced, bpmMin, bpmMax, camelot, status, sort.key, sort.dir, libraryVersion],
  );
  const tracks = data?.items ?? [];

  const onSort = (key: string) => setSort((s) => ({ key, dir: s.key === key && s.dir === "asc" ? "desc" : "asc" }));
  const addToPool = (t: TrackSummary) => {
    setDraft((d) => ({ ...d, pool: { ...d.pool, track_ids: Array.from(new Set([...(d.pool.track_ids ?? []), t.id])) } }));
    toast(`Added “${t.title}” to the composer pool`);
  };

  return (
    <div className="view fill">
      <div className="view-head">
        <div>
          <div className="eyebrow">Collection</div>
          <h1>Music Library</h1>
        </div>
        <span className="num muted">{data ? `${tracks.length} of ${data.total}` : ""}</span>
      </div>
      <div className="toolbar" role="search">
        <label className="field" style={{ flex: "1 1 260px" }}>
          <span>Search <span className="kbd">/</span></span>
          <input ref={search} className="input" placeholder="Title, artist, album, genre, label" value={q} onChange={(e) => setQ(e.target.value)}
                 onKeyDown={(e) => { if (e.key === "Escape") { setQ(""); (e.target as HTMLInputElement).blur(); } }} />
        </label>
        <label className="field"><span>BPM from</span><input className="input num" inputMode="decimal" value={bpmMin} onChange={(e) => setBpmMin(e.target.value)} /></label>
        <label className="field"><span>to</span><input className="input num" inputMode="decimal" value={bpmMax} onChange={(e) => setBpmMax(e.target.value)} /></label>
        <label className="field"><span>Camelot</span><input className="input num" placeholder="8A" value={camelot} onChange={(e) => setCamelot(e.target.value.toUpperCase())} /></label>
        <label className="field"><span>Analysis</span>
          <select className="input" value={status} onChange={(e) => setStatus(e.target.value as typeof status)}>
            <option value="">All</option><option value="done">Analysed</option><option value="pending">Pending</option><option value="error">Failed</option>
          </select>
        </label>
      </div>
      <ErrorBanner error={error} />
      <div className="split">
        <TrackTable
          label="Tracks"
          tracks={tracks}
          selectedId={selected?.id ?? null}
          onSelect={setSelected}
          onOpen={(t) => navigate({ name: "track", id: t.id })}
          onKey={(e, t) => {
            if (e.key === " ") { e.preventDefault(); preview.toggle(t.id); }
            if (e.key === "x") addToPool(t);
            if (e.key === "c") navigate({ name: "compare", a: t.id, b: null });
          }}
          sort={sort}
          onSort={onSort}
          empty={
            <div className="empty">
              <strong>{data?.total === 0 && !debounced ? "No tracks yet" : "No matches"}</strong>
              <span>{data?.total === 0 && !debounced ? "Add a music folder in Settings to start." : "Try a broader search or clear filters."}</span>
              {data?.total === 0 && !debounced && <button className="btn primary" onClick={() => navigate({ name: "settings" })}>Open Settings</button>}
            </div>
          }
        />
        <aside className="side" aria-label="Selected track">
          {selected ? <TrackPanel key={selected.id} t={selected} onAdd={() => addToPool(selected)} /> : (
            <div className="panel hint">
              Select a track. <span className="kbd">↑↓</span>/<span className="kbd">j k</span> move, <span className="kbd">Enter</span> opens
              analysis, <span className="kbd">Space</span> previews, <span className="kbd">x</span> adds to the composer pool, <span className="kbd">c</span> compares.
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}

function TrackPanel({ t, onAdd }: { t: TrackSummary; onAdd: () => void }) {
  const { api, preview, libraryVersion } = useApp();
  const similar = useAsync(() => (t.analysis_status === "done" ? api.similar(t.id, 12) : Promise.resolve(null)), [t.id, libraryVersion]);
  const [expanded, setExpanded] = useState<number | null>(null);
  const playing = preview.trackId === t.id && preview.playing;
  const items = useMemo(() => similar.data?.items ?? [], [similar.data]);

  return (
    <>
      <section className="panel">
        <div className="eyebrow">{t.artist ?? "Unknown artist"}</div>
        <div style={{ fontSize: 18, fontWeight: 600, margin: "2px 0 12px", overflowWrap: "anywhere" }}>{t.title}</div>
        <div className="metrics" style={{ gridTemplateColumns: "repeat(3, 1fr)", marginBottom: 12 }}>
          <div className="metric"><span className="l">BPM {t.bpm && <OriginTag origin={t.bpm.origin} />}</span><span className="v">{bpm(t.bpm)}</span>{t.bpm?.origin === "measured" && <Confidence value={t.bpm.confidence} />}</div>
          <div className="metric"><span className="l">Key {t.key && <OriginTag origin={t.key.origin} />}</span><span className="v">{keyLabel(t.key)}</span><span className="s">{t.key ? `${t.key.tonic} ${t.key.mode}` : ""}</span></div>
          <div className="metric"><span className="l">Length</span><span className="v">{duration(t.duration_s)}</span><span className="s">{t.format.toUpperCase()}</span></div>
        </div>
        {t.analysis_status === "error" && <div className="banner error" style={{ marginBottom: 10 }}>Analysis failed: {t.analysis_error}</div>}
        {t.missing && <div className="banner warn" style={{ marginBottom: 10 }}>File not found at its last known location.</div>}
        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          <button className="btn primary sm" onClick={() => navigate({ name: "track", id: t.id })}>Open analysis</button>
          <button className="btn sm" aria-pressed={playing} onClick={() => preview.toggle(t.id)}>{playing ? "Stop preview" : "Preview"}</button>
          <button className="btn sm" onClick={onAdd}>Add to pool</button>
          <button className="btn sm" onClick={() => navigate({ name: "compare", a: t.id, b: null })}>Compare…</button>
          {t.analysis_status !== "done" && <button className="btn sm" onClick={() => void api.analyze([t.id])}>Analyse now</button>}
        </div>
      </section>
      <section className="panel" style={{ padding: 0 }}>
        <h2 style={{ padding: "14px 16px 0" }}>Similar & compatible <span className="muted" style={{ textTransform: "none", letterSpacing: 0 }}>sound features v0</span></h2>
        {t.analysis_status !== "done" && <p className="hint" style={{ padding: "0 16px" }}>Available after analysis.</p>}
        <div className="list">
          {items.map((it) => (
            <div key={it.track.id}>
              <div className="li" style={{ gridTemplateColumns: "1fr auto" }} onClick={() => setExpanded(expanded === it.track.id ? null : it.track.id)}>
                <MiniTrack t={it.track} />
                <button className="btn ghost sm" aria-expanded={expanded === it.track.id} aria-label={`Compatibility ${it.compat.score ?? "unknown"}. Show breakdown`}>
                  <span className={`score ${it.compat.score != null && it.compat.score >= 75 ? "good" : it.compat.score != null && it.compat.score >= 55 ? "ok" : "weak"}`}>{it.compat.score?.toFixed(0) ?? "—"}</span>
                </button>
              </div>
              {expanded === it.track.id && (
                <div style={{ padding: "8px 16px 12px", background: "var(--carbon)" }}>
                  <CompatBreakdown compat={it.compat} title={`Sound similarity ${it.similarity.toFixed(2)}`} />
                  <div style={{ display: "flex", gap: 6, marginTop: 8 }}>
                    <button className="btn sm" onClick={() => navigate({ name: "compare", a: t.id, b: it.track.id })}>Compare side by side</button>
                    <button className="btn sm" onClick={() => navigate({ name: "track", id: it.track.id })}>Open</button>
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      </section>
    </>
  );
}
