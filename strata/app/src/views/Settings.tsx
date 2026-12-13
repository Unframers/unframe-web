import { useEffect, useState } from "react";
import { isTauri } from "../api/client";
import type { Settings as S } from "../api/types";
import { ErrorBanner } from "../components/common";
import { useApp, useAsync } from "../state";

export function Settings() {
  const { api, job, toast, bumpLibrary } = useApp();
  const roots = useAsync(() => api.roots(), [job.job?.status]);
  const health = useAsync(() => api.health(), []);
  const { data: settings, setData } = useAsync(() => api.settings(), []);
  const [path, setPath] = useState("");
  const [draft, setDraft] = useState<S | null>(null);
  useEffect(() => { if (settings) setDraft(settings); }, [settings]);

  const addFolder = async (p: string) => {
    try {
      await api.addRoot(p);
      setPath("");
      roots.reload();
      await api.scan();
      toast("Folder added — scanning in the background");
    } catch (e) {
      toast((e as Error).message, "error");
    }
  };

  const pick = async () => {
    const { open } = await import("@tauri-apps/plugin-dialog");
    const dir = await open({ directory: true, multiple: false, title: "Choose a music folder" });
    if (typeof dir === "string") await addFolder(dir);
  };

  const saveSettings = async () => {
    if (!draft) return;
    try {
      setData(await api.saveSettings(draft));
      toast("Settings saved");
    } catch (e) {
      toast((e as Error).message, "error");
    }
  };

  const dirty = JSON.stringify(draft) !== JSON.stringify(settings);
  return (
    <div className="view">
      <div className="view-head"><div><div className="eyebrow">Preferences</div><h1>Settings</h1></div></div>
      <div className="grid cols-2">
        <section className="panel">
          <h2>Music folders</h2>
          <ErrorBanner error={roots.error} />
          <div className="list" style={{ marginBottom: 12 }}>
            {roots.data?.length === 0 && <p className="hint">No folders yet.</p>}
            {roots.data?.map((r) => (
              <div key={r.id} className="li" style={{ gridTemplateColumns: "1fr auto auto" }}>
                <div style={{ minWidth: 0 }}>
                  <div className="t mono" style={{ fontSize: 12 }}>{r.path}</div>
                  <div className="sub">{r.track_count} tracks · last scan {r.last_scan_at ? new Date(r.last_scan_at).toLocaleString() : "never"}</div>
                </div>
                <button className="btn ghost sm danger" onClick={async () => {
                  if (!confirm(`Stop tracking ${r.path}?\n\nYour files are not touched. Analysis and corrections for its tracks are kept unless you choose to forget them.`)) return;
                  const purge = confirm("Also forget analysis and corrections for tracks in this folder?");
                  await api.removeRoot(r.id, purge); roots.reload(); bumpLibrary();
                }}>Remove</button>
              </div>
            ))}
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {isTauri() && <button className="btn primary" onClick={() => void pick()}>Add folder…</button>}
            <form style={{ display: "flex", gap: 8, flex: 1 }} onSubmit={(e) => { e.preventDefault(); void addFolder(path); }}>
              <input className="input mono" style={{ flex: 1, fontSize: 12 }} placeholder="/Users/you/Music/Techno" value={path} onChange={(e) => setPath(e.target.value)} aria-label="Folder path" />
              <button className="btn" type="submit" disabled={!path}>Add path</button>
            </form>
          </div>
          <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
            <button className="btn" disabled={job.busy} onClick={() => api.scan().then(() => toast("Scan started")).catch((e) => toast(e.message, "error"))}>Rescan all folders</button>
            <button className="btn" disabled={job.busy} onClick={() => api.analyze().then(() => toast("Analysing pending tracks")).catch((e) => toast(e.message, "error"))}>Analyse pending</button>
          </div>
          <p className="hint">Rescans are incremental: unchanged files are skipped, moved files keep their analysis and your corrections.</p>
        </section>

        <section className="panel">
          <h2>Privacy & data</h2>
          <ul className="hint" style={{ paddingLeft: 18, margin: 0, display: "grid", gap: 6 }}>
            <li>All analysis runs on this computer. STRATA makes no network requests with your audio or metadata.</li>
            <li>Audio files are opened read-only. Tags are never written. rekordbox, Traktor and Serato databases are never touched.</li>
            <li>Your corrections live in STRATA's local database and survive re-analysis and file moves.</li>
          </ul>
          <h2 style={{ marginTop: 18 }}>About</h2>
          <dl className="kv">
            <dt>Engine</dt><dd>{health.data ? `v${health.data.version}` : "…"}</dd>
            <dt>Analyser</dt><dd>{health.data ? `v${health.data.analyzer}` : "…"}</dd>
            <dt>Shell</dt><dd>{isTauri() ? "Desktop (Tauri)" : "Browser (development)"}</dd>
          </dl>
        </section>

        {draft && (
          <section className="panel">
            <h2>Transition scoring weights</h2>
            <p className="hint" style={{ marginTop: -6 }}>How much each factor counts when scoring a transition. Applied to similarity lists, comparison and the composer.</p>
            {(Object.keys(draft.compat_weights) as (keyof S["compat_weights"])[]).map((k) => (
              <Slider key={k} label={k} value={draft.compat_weights[k]} max={1} step={0.05}
                      onChange={(v) => setDraft({ ...draft, compat_weights: { ...draft.compat_weights, [k]: v } })} />
            ))}
            <label className="field" style={{ marginTop: 10 }}><span>Maximum pitch adjustment you accept (%)</span>
              <input className="input num" type="number" min={1} max={16} step={0.5} value={draft.max_pitch_pct} onChange={(e) => setDraft({ ...draft, max_pitch_pct: Number(e.target.value) })} />
            </label>
          </section>
        )}
        {draft && (
          <section className="panel">
            <h2>Composer & analysis</h2>
            {(Object.keys(draft.composer_objective) as (keyof S["composer_objective"])[]).map((k) => (
              <Slider key={k} label={`${k} fit`} value={draft.composer_objective[k]} max={1} step={0.05}
                      onChange={(v) => setDraft({ ...draft, composer_objective: { ...draft.composer_objective, [k]: v } })} />
            ))}
            <Slider label="share of each track played" value={draft.play_ratio} min={0.3} max={1} step={0.05} onChange={(v) => setDraft({ ...draft, play_ratio: v })} />
            <label className="field" style={{ marginTop: 10 }}><span>Lowest expected tempo (BPM) — detections are folded into [x, 2x)</span>
              <input className="input num" type="number" min={60} max={120} value={draft.tempo_fold_min} onChange={(e) => setDraft({ ...draft, tempo_fold_min: Number(e.target.value) })} />
            </label>
            <p className="hint">Changing the tempo range affects tracks analysed afterwards. Use Re-analyse on existing tracks to apply it.</p>
            <label style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 10 }}>
              <input type="checkbox" checked={draft.auto_analyze} onChange={(e) => setDraft({ ...draft, auto_analyze: e.target.checked })} />
              Analyse new tracks automatically after each scan
            </label>
          </section>
        )}
      </div>
      <div style={{ display: "flex", gap: 8, marginTop: 14 }}>
        <button className="btn primary" disabled={!dirty} onClick={() => void saveSettings()}>Save settings</button>
        <button className="btn ghost" disabled={!dirty} onClick={() => setDraft(settings ?? null)}>Discard changes</button>
      </div>
    </div>
  );
}

function Slider({ label, value, onChange, min = 0, max, step }: { label: string; value: number; onChange: (v: number) => void; min?: number; max: number; step: number }) {
  return (
    <label className="comp-row" style={{ gridTemplateColumns: "190px 1fr 44px" }}>
      <span style={{ textTransform: "capitalize" }}>{label}</span>
      <input type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))} />
      <span className="num muted" style={{ textAlign: "right" }}>{value.toFixed(2)}</span>
    </label>
  );
}
