import { DIMENSIONS, DIMENSION_LABELS, type TrackDetail } from "../api/types";
import { CompatBreakdown, ErrorBanner, OriginTag } from "../components/common";
import { TrackPicker } from "../components/TrackPicker";
import { num } from "../lib/format";
import { navigate, useApp, useAsync } from "../state";

export function Comparison({ a, b }: { a: number | null; b: number | null }) {
  const { api } = useApp();
  const ready = a != null && b != null;
  const { data, error } = useAsync(() => (ready ? api.compat(a!, b!) : Promise.resolve(null)), [a, b]);

  return (
    <div className="view">
      <div className="view-head">
        <div><div className="eyebrow">Side by side</div><h1>Track Comparison</h1></div>
        {ready && <button className="btn" onClick={() => navigate({ name: "compare", a: b, b: a })}>Swap A ↔ B</button>}
      </div>
      <ErrorBanner error={error} />
      {!ready && (
        <div className="grid cols-2">
          <section className="panel">
            <h2>Track A</h2>
            {a ? <Picked id={a} onClear={() => navigate({ name: "compare", a: null, b })} /> : <TrackPicker autoFocus onPick={(t) => navigate({ name: "compare", a: t.id, b })} />}
          </section>
          <section className="panel">
            <h2>Track B</h2>
            {b ? <Picked id={b} onClear={() => navigate({ name: "compare", a, b: null })} /> : <TrackPicker autoFocus={!!a} onPick={(t) => navigate({ name: "compare", a, b: t.id })} />}
          </section>
        </div>
      )}
      {data && (
        <>
          <div className="grid cols-2" style={{ marginBottom: 14 }}>
            <Head t={data.a} side="A" onChange={() => navigate({ name: "compare", a: null, b })} />
            <Head t={data.b} side="B" onChange={() => navigate({ name: "compare", a, b: null })} />
          </div>
          <div className="grid cols-3">
            <section className="panel"><h2>Transition A → B</h2><CompatBreakdown compat={data.a_to_b} /></section>
            <section className="panel"><h2>Transition B → A</h2><CompatBreakdown compat={data.b_to_a} /></section>
            <section className="panel">
              <h2>Sound similarity</h2>
              <div className="kpi"><span className="v">{data.similarity == null ? "—" : data.similarity.toFixed(2)}</span><span className="l">cosine, −1…1</span></div>
              <p className="hint">Computed from timbre, spectral balance, rhythm and loudness descriptors, standardised across your library. Not a learned embedding yet.</p>
            </section>
          </div>
          <section className="panel" style={{ marginTop: 14 }}>
            <h2>Measurements & profile</h2>
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
              <thead><tr className="eyebrow"><th style={{ textAlign: "left", padding: 6 }}>Feature</th><th style={{ textAlign: "right" }}>A</th><th style={{ width: 260 }}></th><th style={{ textAlign: "left" }}>B</th></tr></thead>
              <tbody>
                {rows(data.a, data.b).map((r) => (
                  <tr key={r.label} style={{ borderTop: "1px solid var(--rule)" }}>
                    <td style={{ padding: "7px 6px" }}>{r.label} {r.tag}</td>
                    <td className="num" style={{ textAlign: "right" }}>{r.a}</td>
                    <td style={{ padding: "0 16px" }}>{r.bar}</td>
                    <td className="num">{r.b}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </>
      )}
    </div>
  );
}

function Picked({ id, onClear }: { id: number; onClear: () => void }) {
  const { api } = useApp();
  const { data } = useAsync(() => api.track(id), [id]);
  return <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}><span>{data?.title ?? "…"} <span className="muted">{data?.artist}</span></span><button className="btn sm" onClick={onClear}>Change</button></div>;
}

function Head({ t, side, onChange }: { t: TrackDetail; side: string; onChange: () => void }) {
  return (
    <section className="panel" style={{ display: "flex", alignItems: "center", gap: 12 }}>
      <span className="num" style={{ fontSize: 22, color: "var(--signal)" }}>{side}</span>
      <div style={{ minWidth: 0, flex: 1 }}>
        <div style={{ fontWeight: 600, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{t.title}</div>
        <div className="muted" style={{ fontSize: 12 }}>{t.artist}</div>
      </div>
      <span className="num">{t.bpm?.value ?? "—"} · {t.key?.camelot ?? "—"}</span>
      <button className="btn sm" onClick={() => navigate({ name: "track", id: t.id })}>Open</button>
      <button className="btn ghost sm" onClick={onChange}>Change</button>
    </section>
  );
}

function rows(a: TrackDetail, b: TrackDetail) {
  const dual = (x: number | null | undefined, y: number | null | undefined) => (
    <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 2 }} aria-hidden>
      <div className="bar" style={{ transform: "scaleX(-1)" }}><i style={{ width: `${(x ?? 0) * 100}%` }} /></div>
      <div className="bar signal"><i style={{ width: `${(y ?? 0) * 100}%` }} /></div>
    </div>
  );
  const out: { label: string; a: string; b: string; bar?: JSX.Element; tag?: JSX.Element }[] = [
    { label: "BPM", a: String(a.bpm?.value ?? "—"), b: String(b.bpm?.value ?? "—"), tag: <OriginTag origin="measured" /> },
    { label: "Key", a: a.key ? `${a.key.camelot} ${a.key.tonic}${a.key.mode === "minor" ? "m" : ""}` : "—", b: b.key ? `${b.key.camelot} ${b.key.tonic}${b.key.mode === "minor" ? "m" : ""}` : "—", tag: <OriginTag origin="measured" /> },
    { label: "Loudness (LUFS)", a: num(a.analysis?.lufs_integrated), b: num(b.analysis?.lufs_integrated), tag: <OriginTag origin="measured" /> },
    { label: "Loudness range (LU)", a: num(a.analysis?.loudness_range_lu), b: num(b.analysis?.loudness_range_lu), tag: <OriginTag origin="measured" /> },
    { label: "Centroid (Hz)", a: num(a.analysis?.spectral.centroid_hz as number, 0), b: num(b.analysis?.spectral.centroid_hz as number, 0), tag: <OriginTag origin="measured" /> },
  ];
  for (const d of DIMENSIONS) {
    const pa = a.profile[d], pb = b.profile[d];
    out.push({
      label: DIMENSION_LABELS[d].label,
      a: pa?.value == null ? "—" : (pa.value * 10).toFixed(1) + (pa.origin === "user" ? "*" : ""),
      b: pb?.value == null ? "—" : (pb.value * 10).toFixed(1) + (pb.origin === "user" ? "*" : ""),
      bar: dual(pa?.value, pb?.value),
      tag: <OriginTag origin="estimated" />,
    });
  }
  return out;
}
