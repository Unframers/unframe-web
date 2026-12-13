import { useEffect, useState } from "react";
import { isTauri } from "../api/client";
import type { SavedSet } from "../api/types";
import { CompatBreakdown, ErrorBanner, Loading, Score } from "../components/common";
import { bpm, duration, keyLabel } from "../lib/format";
import { defaultDraft, navigate, useApp, useAsync } from "../state";

export function SavedSets({ id }: { id: number | null }) {
  const { api } = useApp();
  const { data, error, reload } = useAsync(() => api.sets(), [id]);
  return (
    <div className="view">
      <div className="view-head"><div><div className="eyebrow">Library of sets</div><h1>Saved Sets</h1></div></div>
      <ErrorBanner error={error} />
      <div className="grid" style={{ gridTemplateColumns: "300px minmax(0, 1fr)", alignItems: "start" }}>
        <nav className="panel" style={{ padding: 0 }} aria-label="Saved sets">
          <div className="list">
            {data?.length === 0 && <div className="empty"><strong>No saved sets</strong><button className="btn primary" onClick={() => navigate({ name: "composer" })}>Compose one</button></div>}
            {data?.map((s) => (
              <a key={s.id} href={`#/sets/${s.id}`} className={`li ${s.id === id ? "selected" : ""}`} style={{ textDecoration: "none", color: "inherit", gridTemplateColumns: "1fr auto" }} aria-current={s.id === id ? "page" : undefined}>
                <div style={{ minWidth: 0 }}><div className="t">{s.name}</div><div className="sub">{new Date(s.updated_at).toLocaleString()}</div></div>
                <span className="num muted" style={{ fontSize: 12 }}>{s.track_count} · {duration(s.total_duration_s)}</span>
              </a>
            ))}
          </div>
        </nav>
        {id ? <SetDetail key={id} id={id} onChanged={reload} /> : <div className="panel hint">Select a set to view, edit notes, export, or load it into the composer.</div>}
      </div>
    </div>
  );
}

function SetDetail({ id, onChanged }: { id: number; onChanged: () => void }) {
  const { api, setDraft, toast } = useApp();
  const { data: s, error, setData } = useAsync(() => api.set(id), [id]);
  const [name, setName] = useState("");
  const [notes, setNotes] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  useEffect(() => { if (s) { setName(s.name); setNotes(s.notes); } }, [s]);
  if (error) return <ErrorBanner error={error} />;
  if (!s) return <Loading />;

  const saveMeta = async () => {
    const u = await api.updateSet(id, { name, notes });
    setData(u);
    onChanged();
    toast("Saved");
  };

  const doExport = async (format: "m3u8" | "csv") => {
    try {
      const { filename, body } = await api.exportSet(id, format);
      if (isTauri()) {
        const { save } = await import("@tauri-apps/plugin-dialog");
        const path = await save({ defaultPath: filename, filters: [{ name: format.toUpperCase(), extensions: [format] }] });
        if (!path) return;
        const { invoke } = await import("@tauri-apps/api/core");
        await invoke("write_text_file", { path, contents: body });
        toast(`Exported to ${path}`);
      } else {
        const blob = new Blob([body], { type: format === "csv" ? "text/csv" : "audio/x-mpegurl" });
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = filename;
        a.click();
        URL.revokeObjectURL(a.href);
        toast(`Downloaded ${filename}`);
      }
    } catch (e) {
      toast((e as Error).message, "error");
    }
  };

  const loadIntoComposer = (set: SavedSet) => {
    const base = defaultDraft();
    const { pool, ...params } = set.params ?? {};
    setDraft(() => ({
      ...base,
      params: { ...base.params, ...params, locked: [] },
      pool: pool ?? {},
      name: set.name,
      savedId: set.id,
      result: { items: set.items.map((it) => ({ ...it, locked: !!it.locked })), warnings: [] },
    }));
    navigate({ name: "composer" });
  };

  const total = s.items.reduce((a, it) => a + (it.track.duration_s ?? 0), 0);
  const scores = s.items.flatMap((it) => (it.transition?.score != null ? [it.transition.score] : []));
  return (
    <div className="grid" style={{ gap: 14 }}>
      <section className="panel">
        <div className="toolbar" style={{ marginBottom: 10 }}>
          <label className="field" style={{ flex: 1 }}><span>Name</span><input className="input" value={name} onChange={(e) => setName(e.target.value)} /></label>
          <button className="btn" onClick={() => void saveMeta()} disabled={name === s.name && notes === s.notes}>Save</button>
          <button className="btn primary" onClick={() => loadIntoComposer(s)}>Edit in composer</button>
        </div>
        <label className="field"><span>Notes</span><textarea className="input" rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Venue, slot, intentions, mix notes…" /></label>
        <div style={{ display: "flex", gap: 8, marginTop: 12, alignItems: "center", flexWrap: "wrap" }}>
          <span className="num muted" style={{ fontSize: 12 }}>{s.items.length} tracks · {duration(total)} total audio · mean transition {scores.length ? (scores.reduce((a, b) => a + b, 0) / scores.length).toFixed(0) : "—"}</span>
          <span className="spacer" />
          <button className="btn" onClick={() => void doExport("m3u8")}>Export M3U8</button>
          <button className="btn" onClick={() => void doExport("csv")}>Export CSV</button>
          <button className="btn danger" onClick={async () => { if (confirm(`Delete “${s.name}”? Tracks are not affected.`)) { await api.deleteSet(id); onChanged(); navigate({ name: "sets", id: null }); } }}>Delete</button>
        </div>
        <p className="hint" style={{ marginBottom: 0 }}>M3U8 uses absolute file paths and imports into rekordbox (File → Import → Playlist), Traktor and Serato. STRATA does not write to any DJ software database.</p>
      </section>
      <section className="panel" style={{ padding: 0 }}>
        <div className="list">
          {s.items.map((it, i) => (
            <div key={i}>
              {it.transition && (
                <button style={{ all: "unset", display: "flex", gap: 8, alignItems: "center", padding: "2px 10px 2px 46px", fontSize: 11, color: "var(--ash)", fontFamily: "var(--font-mono)", cursor: "pointer", background: "var(--carbon)", width: "100%", boxSizing: "border-box" }}
                        onClick={() => setOpen(open === i ? null : i)} aria-expanded={open === i}>
                  <Score value={it.transition.score} /> <span>{it.transition.components.filter((c) => c.score < 0.6).map((c) => c.detail).join(" · ") || "smooth"}</span>
                </button>
              )}
              {open === i && it.transition && <div style={{ padding: "8px 16px 12px 46px", background: "var(--carbon)" }}><CompatBreakdown compat={it.transition} /></div>}
              <div className={`li ${it.locked ? "locked" : ""}`} style={{ gridTemplateColumns: "26px minmax(0,1fr) 60px 40px 56px" }}>
                <span className="num muted">{i + 1}</span>
                <div style={{ minWidth: 0 }}><div className="t">{it.track.title}</div><div className="sub">{it.track.artist}</div></div>
                <span className="num">{bpm(it.track.bpm)}</span>
                <span className="num">{keyLabel(it.track.key)}</span>
                <span className="num muted">{duration(it.track.duration_s)}</span>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
