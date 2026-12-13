import type { Compat, Origin } from "../api/types";
import { confidenceWord, scoreClass } from "../lib/format";

const ORIGIN_TEXT: Record<Origin, string> = { measured: "meas", estimated: "est", user: "user", unknown: "n/a" };
const ORIGIN_TITLE: Record<Origin, string> = {
  measured: "Measured from the audio signal with a documented method",
  estimated: "Estimated by a heuristic or model — may be wrong; editable",
  user: "Set by you — overrides analysis",
  unknown: "Not available from current analysis",
};

export function OriginTag({ origin }: { origin: Origin }) {
  return <span className={`tag ${origin}`} title={ORIGIN_TITLE[origin]}>{ORIGIN_TEXT[origin]}</span>;
}

export function Confidence({ value, showWord = true }: { value: number | null | undefined; showWord?: boolean }) {
  if (value == null) return null;
  const on = Math.round(value * 5);
  const word = confidenceWord(value);
  return (
    <span className={`conf ${word}`} title={`Confidence ${(value * 100).toFixed(0)}%`} aria-label={`confidence ${word}, ${(value * 100).toFixed(0)} percent`}>
      <span className="leds" aria-hidden>
        {[0, 1, 2, 3, 4].map((i) => <i key={i} className={i < on ? "on" : ""} />)}
      </span>
      {showWord && <span>{word}</span>}
    </span>
  );
}

export function Score({ value }: { value: number | null | undefined }) {
  return <span className={`score ${scoreClass(value)}`} title="Transition compatibility (0–100)">{value == null ? "—" : value.toFixed(0)}</span>;
}

export function Bar({ value, signal }: { value: number | null | undefined; signal?: boolean }) {
  return <div className={`bar ${signal ? "signal" : ""}`} aria-hidden><i style={{ width: `${Math.max(0, Math.min(1, value ?? 0)) * 100}%` }} /></div>;
}

export function CompatBreakdown({ compat, title }: { compat: Compat; title?: string }) {
  return (
    <div>
      <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 8 }}>
        {title && <span className="muted" style={{ fontSize: 12 }}>{title}</span>}
        <span className="spacer" />
        <Score value={compat.score} />
      </div>
      {compat.components.map((c) => (
        <div className="comp-row" key={c.name}>
          <span style={{ textTransform: "capitalize" }}>{c.name}</span>
          <Bar value={c.score} signal={c.score >= 0.75} />
          <span className="num muted" style={{ fontSize: 11, textAlign: "right" }}>{Math.round(c.score * 100)}</span>
          <span className="d">{c.detail} · w {c.weight.toFixed(2)}</span>
        </div>
      ))}
      {compat.unknown.length > 0 && (
        <p className="hint" style={{ margin: "6px 0 0" }}>Not scored (data unavailable): {compat.unknown.join(", ")}</p>
      )}
    </div>
  );
}

export function StatusDot({ status }: { status: string }) {
  const label = { done: "analysed", pending: "waiting for analysis", queued: "queued", running: "analysing", error: "analysis failed" }[status] ?? status;
  return <span className={`status-dot ${status}`} role="img" aria-label={label} title={label} />;
}

export function Loading({ what = "Loading" }: { what?: string }) {
  return <div className="empty" role="status"><span className="mono">{what}…</span></div>;
}

export function ErrorBanner({ error }: { error: Error | null | undefined }) {
  if (!error) return null;
  return <div className="banner error" role="alert">{error.message}</div>;
}
