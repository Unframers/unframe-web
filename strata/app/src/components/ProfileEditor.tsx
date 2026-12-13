import { useEffect, useState } from "react";
import { DIMENSIONS, DIMENSION_LABELS, type Dimension, type ProfileDetail } from "../api/types";
import { Confidence, OriginTag } from "./common";

interface Props {
  profile: Partial<Record<Dimension, ProfileDetail>>;
  onChange: (dim: Dimension, value: number | null) => Promise<void>;
}

/**
 * Editable perceptual profile. Each row shows: the effective value (slider), the
 * model estimate as a tick mark, provenance, confidence, and how the estimate was made.
 * Moving a slider creates a user override; "reset" removes it.
 */
export function ProfileEditor({ profile, onChange }: Props) {
  return (
    <div role="group" aria-label="Track profile">
      {DIMENSIONS.map((d) => <Row key={d} dim={d} p={profile[d]} onChange={onChange} />)}
    </div>
  );
}

function Row({ dim, p, onChange }: { dim: Dimension; p?: ProfileDetail; onChange: Props["onChange"] }) {
  const meta = DIMENSION_LABELS[dim];
  const effective = p?.value ?? null;
  const [local, setLocal] = useState<number | null>(effective);
  useEffect(() => setLocal(effective), [effective]);
  const origin = p?.origin ?? "unknown";
  const commit = (v: number) => { if (v !== effective) void onChange(dim, Math.round(v * 1000) / 1000); };
  const id = `prof-${dim}`;

  return (
    <div className={`prof-row ${origin === "user" ? "user-set" : ""}`}>
      <label htmlFor={id} className="name">{meta.label}</label>
      <div>
        <div className="slider-wrap">
          <input id={id} type="range" min={0} max={1} step={0.01} value={local ?? 0.5}
                 aria-valuetext={local == null ? "not set" : `${(local * 10).toFixed(1)} of 10, ${origin}`}
                 style={{ opacity: local == null ? 0.35 : 1 }}
                 onChange={(e) => setLocal(Number(e.target.value))}
                 onPointerUp={(e) => commit(Number((e.target as HTMLInputElement).value))}
                 onKeyUp={(e) => { if (e.key.startsWith("Arrow") || e.key === "Home" || e.key === "End" || e.key.startsWith("Page")) commit(Number((e.target as HTMLInputElement).value)); }} />
          {p?.estimate != null && origin === "user" && (
            <span className="est-mark" style={{ left: `${p.estimate * 100}%` }} title={`Estimate: ${(p.estimate * 10).toFixed(1)}`} />
          )}
        </div>
        <div className="ends"><span>{meta.low}</span><span>{meta.high}</span></div>
      </div>
      <span className={`num ${origin === "estimated" ? "est-value" : ""}`} style={{ textAlign: "right" }}>
        {local == null ? "—" : (local * 10).toFixed(1)}
      </span>
      <span style={{ display: "flex", flexDirection: "column", gap: 3, alignItems: "flex-start" }}>
        <OriginTag origin={origin} />
        {origin === "estimated" && <Confidence value={p?.confidence} showWord={false} />}
      </span>
      <button className="btn ghost sm" title="Reset to estimate" aria-label={`Reset ${meta.label} to estimate`}
              disabled={origin !== "user"} onClick={() => void onChange(dim, null)}>↺</button>
      <details className="explain">
        <summary>{p?.explanation?.reason ? "Why no estimate?" : "How was this estimated?"}</summary>
        {p?.explanation?.reason && <p style={{ margin: "6px 0" }}>{p.explanation.reason}</p>}
        {p?.explanation?.method && <p style={{ margin: "6px 0" }}>{p.source}: {p.explanation.method}. Confidence {((p.confidence ?? 0) * 100).toFixed(0)}%.</p>}
        {!!p?.explanation?.inputs?.length && (
          <table>
            <tbody>
              {p.explanation.inputs.map((i) => (
                <tr key={i.input}><td>{i.input}</td><td>{i.normalised.toFixed(2)}</td><td>× {i.weight.toFixed(2)}</td></tr>
              ))}
            </tbody>
          </table>
        )}
      </details>
    </div>
  );
}
