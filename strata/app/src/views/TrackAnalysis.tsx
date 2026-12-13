import { useState } from "react";
import type { Dimension, TrackDetail } from "../api/types";
import { CompatBreakdown, Confidence, ErrorBanner, Loading, OriginTag } from "../components/common";
import { ProfileEditor } from "../components/ProfileEditor";
import { TrackPicker } from "../components/TrackPicker";
import { MiniTrack } from "../components/TrackTable";
import { Waveform } from "../components/Waveform";
import { duration, num } from "../lib/format";
import { navigate, useApp, useAsync } from "../state";

export function TrackAnalysis({ id }: { id: number | null }) {
  if (id == null) {
    return (
      <div className="view">
        <div className="view-head"><div><div className="eyebrow">Inspect</div><h1>Track Analysis</h1></div></div>
        <div className="panel" style={{ maxWidth: 620 }}><TrackPicker autoFocus onPick={(t) => navigate({ name: "track", id: t.id })} /></div>
      </div>
    );
  }
  return <Detail key={id} id={id} />;
}

function Detail({ id }: { id: number }) {
  const { api, libraryVersion, toast, setDraft } = useApp();
  const { data: t, error, setData } = useAsync(() => api.track(id), [id, libraryVersion]);
  if (error) return <div className="view"><ErrorBanner error={error} /></div>;
  if (!t) return <Loading />;

  const save = async (changes: Record<string, unknown>) => {
    try {
      setData(await api.setOverrides(id, changes));
    } catch (e) {
      toast((e as Error).message, "error");
    }
  };
  const onProfile = (dim: Dimension, value: number | null) => save({ [`profile.${dim}`]: value });
  const a = t.analysis;

  return (
    <div className="view">
      <div className="view-head">
        <div style={{ minWidth: 0 }}>
          <div className="eyebrow">{t.artist ?? "Unknown artist"}{t.album ? ` · ${t.album}` : ""}{t.label ? ` · ${t.label}` : ""}</div>
          <h1 style={{ overflowWrap: "anywhere" }}>{t.title}</h1>
        </div>
        <div style={{ display: "flex", gap: 6 }}>
          <button className="btn" onClick={() => { setDraft((d) => ({ ...d, pool: { ...d.pool, track_ids: Array.from(new Set([...(d.pool.track_ids ?? []), t.id])) } })); toast("Added to composer pool"); }}>Add to pool</button>
          <button className="btn" onClick={() => navigate({ name: "compare", a: t.id, b: null })}>Compare</button>
          <button className="btn" onClick={() => api.analyze([t.id]).then(() => toast("Re-analysis queued")).catch((e) => toast(e.message, "error"))}>Re-analyse</button>
        </div>
      </div>

      {!a ? (
        <div className="panel">
          {t.analysis_status === "error"
            ? <div className="banner error">Analysis failed: {t.analysis_error}</div>
            : <p className="hint">This track has not been analysed yet ({t.analysis_status}). Measurements appear here when it is.</p>}
        </div>
      ) : (
        <div className="grid" style={{ gap: 14 }}>
          <section className="panel">
            <Waveform trackId={t.id} durationS={a.decoded_duration_s} breakdowns={a.structure.breakdowns as [number, number][]} intro={a.structure.intro_s} outro={a.structure.outro_s} />
          </section>

          <div className="grid cols-2">
            <section className="panel">
              <h2>Measured <span className="tag measured">signal analysis</span></h2>
              <div className="metrics">
                <Corrected label="BPM" t={t} field="bpm" display={t.bpm ? String(t.bpm.value) : "—"} origin={t.bpm?.origin ?? "unknown"}
                           sub={a.bpm != null ? `detected ${a.bpm}${a.bpm_raw && a.bpm_raw !== a.bpm ? ` (raw ${a.bpm_raw})` : ""}` : "no stable pulse"}
                           confidence={a.bpm_confidence} onSave={save} placeholder="e.g. 124" />
                <Corrected label="Key" t={t} field="key" display={t.key ? `${t.key.camelot} · ${t.key.tonic}${t.key.mode === "minor" ? "m" : ""}` : "—"} origin={t.key?.origin ?? "unknown"}
                           sub={a.key_runner_up ? `runner-up ${a.key_runner_up}` : ""} confidence={a.key_confidence} onSave={save} placeholder="e.g. 8A or Am" />
                <Metric l="Tempo stability" v={a.bpm_stability == null ? "—" : `${Math.round(a.bpm_stability * 100)}%`} s="30 s windows agreeing ±1%" />
                <Metric l="Integrated loudness" v={num(a.lufs_integrated, 1)} s="LUFS · BS.1770-4" />
                <Metric l="Loudness range" v={num(a.loudness_range_lu, 1)} s="LU · EBU 3342" />
                <Metric l="True peak" v={num(a.true_peak_dbtp, 1)} s="dBTP · 4× oversampled" />
                <Metric l="PLR" v={num(a.plr_db, 1)} s="dB · peak to loudness" />
                <Metric l="Crest factor" v={num(a.crest_factor_db, 1)} s="dB · peak to RMS" />
                <Metric l="Spectral centroid" v={num(a.spectral.centroid_hz as number, 0)} s="Hz · median" />
                <Metric l="Percussive share" v={num((a.rhythm.percussive_ratio ?? 0) * 100, 0)} s="% energy · HPSS" />
                <Metric l="Onset rate" v={num(a.rhythm.onset_rate, 2)} s="events / s" />
                <Metric l="Off-beat emphasis" v={num(a.rhythm.offbeat_ratio, 2)} s="vs on-beat onset strength" />
                <Metric l="Pulse clarity" v={num(a.rhythm.pulse_clarity, 2)} s="beat-lag autocorrelation" />
                <Metric l="Kick pulse" v={num(a.rhythm.low_pulse_clarity, 2)} s="< 200 Hz pulse clarity" />
                <Metric l="Repetition" v={num(a.structure.repetition, 2)} s="bar-to-bar similarity" />
                <Metric l="Mix-in / out" v={`${duration(a.structure.intro_s)} / ${duration(a.structure.outro_s)}`} s="loudness-based estimate" />
              </div>
              <SpectralBalance spectral={a.spectral} />
            </section>

            <section className="panel">
              <h2>Profile <span className="tag estimated">estimates · editable</span></h2>
              <p className="hint" style={{ marginTop: -6 }}>
                Heuristic estimates from the measurements on the left, not judgements of quality. Drag to correct; your value is used everywhere and kept on re-analysis.
              </p>
              <ProfileEditor profile={t.profile} onChange={onProfile} />
            </section>
          </div>

          <div className="grid cols-2">
            <Similar id={t.id} />
            <section className="panel">
              <h2>File</h2>
              <dl className="kv">
                <dt>Path</dt><dd>{t.path}</dd>
                <dt>Format</dt><dd>{String(t.file.format).toUpperCase()} {t.file.codec ? `(${t.file.codec})` : ""}</dd>
                <dt>Sample rate</dt><dd>{t.file.sample_rate ?? "—"} Hz {t.file.bit_depth ? `· ${t.file.bit_depth}-bit` : ""} {t.file.bitrate_kbps ? `· ${Math.round(Number(t.file.bitrate_kbps))} kbps` : ""}</dd>
                <dt>Tag BPM / key</dt><dd>{t.tag_bpm ?? "—"} / {t.tag_key ?? "—"}</dd>
                <dt>Genre</dt><dd>{t.genre ?? "—"}</dd>
                <dt>Analyser</dt><dd>v{a.analyzer_version} · {(a.elapsed_ms / 1000).toFixed(1)} s · {a.analyzed_at}</dd>
              </dl>
              <p className="hint">STRATA never writes to this file. Corrections are stored in STRATA's own database.</p>
            </section>
          </div>
        </div>
      )}
    </div>
  );
}

function Metric({ l, v, s }: { l: string; v: string; s?: string }) {
  return <div className="metric"><span className="l">{l}</span><span className="v">{v}</span>{s && <span className="s">{s}</span>}</div>;
}

function Corrected({ label, field, display, origin, sub, confidence, onSave, placeholder }: {
  label: string; t: TrackDetail; field: "bpm" | "key"; display: string; origin: "measured" | "user" | "unknown" | "estimated";
  sub: string; confidence: number | null; onSave: (c: Record<string, unknown>) => Promise<void>; placeholder: string;
}) {
  const [editing, setEditing] = useState(false);
  const [val, setVal] = useState("");
  return (
    <div className="metric big" style={{ gridColumn: "span 2" }}>
      <span className="l">{label} <OriginTag origin={origin} /></span>
      {editing ? (
        <form style={{ display: "flex", gap: 6 }} onSubmit={(e) => { e.preventDefault(); void onSave({ [field]: field === "bpm" ? Number(val) : val }).then(() => setEditing(false)); }}>
          <input className="input" autoFocus value={val} placeholder={placeholder} onChange={(e) => setVal(e.target.value)} aria-label={`Correct ${label}`}
                 onKeyDown={(e) => e.key === "Escape" && setEditing(false)} />
          <button className="btn primary sm" type="submit">Save</button>
        </form>
      ) : <span className="v">{display}</span>}
      <span className="s" style={{ display: "flex", gap: 8, alignItems: "center" }}>
        {origin === "measured" && <Confidence value={confidence} />}
        <span>{sub}</span>
      </span>
      <span style={{ display: "flex", gap: 6, marginTop: 4 }}>
        {!editing && <button className="btn sm" onClick={() => { setVal(""); setEditing(true); }}>Correct</button>}
        {origin === "user" && <button className="btn ghost sm" onClick={() => void onSave({ [field]: null })}>Use detected</button>}
      </span>
    </div>
  );
}

function SpectralBalance({ spectral }: { spectral: Record<string, unknown> }) {
  const bands: [string, string][] = [["band_sub", "Sub <60"], ["band_bass", "Bass 60–250"], ["band_lowmid", "Low-mid –2k"], ["band_highmid", "High-mid –6k"], ["band_high", "High >6k"]];
  return (
    <div style={{ marginTop: 14 }}>
      <div className="eyebrow" style={{ marginBottom: 8 }}>Spectral balance · share of energy</div>
      {bands.map(([k, l]) => {
        const v = Number(spectral[k] ?? 0);
        return (
          <div key={k} className="comp-row" style={{ gridTemplateColumns: "110px 1fr 48px" }}>
            <span className="muted">{l}</span>
            <div className="bar"><i style={{ width: `${Math.min(100, v * 100)}%` }} /></div>
            <span className="num muted" style={{ textAlign: "right", fontSize: 11 }}>{(v * 100).toFixed(1)}%</span>
          </div>
        );
      })}
    </div>
  );
}

function Similar({ id }: { id: number }) {
  const { api } = useApp();
  const { data } = useAsync(() => api.similar(id, 10), [id]);
  return (
    <section className="panel" style={{ padding: 0 }}>
      <h2 style={{ padding: "14px 16px 0" }}>Most similar <span className="muted" style={{ textTransform: "none", letterSpacing: 0 }}>{data?.method}</span></h2>
      <div className="list">
        {data?.items.map((it) => (
          <details key={it.track.id} className="li" style={{ display: "block" }}>
            <summary style={{ listStyle: "none", cursor: "pointer" }}>
              <MiniTrack t={it.track} right={<span className={`score ${it.compat.score != null && it.compat.score >= 75 ? "good" : "ok"}`}>{it.compat.score?.toFixed(0) ?? "—"}</span>} />
            </summary>
            <div style={{ paddingTop: 8 }}>
              <CompatBreakdown compat={it.compat} title={`Similarity ${it.similarity.toFixed(2)}`} />
              <button className="btn sm" style={{ marginTop: 6 }} onClick={() => navigate({ name: "track", id: it.track.id })}>Open</button>
            </div>
          </details>
        ))}
      </div>
    </section>
  );
}
