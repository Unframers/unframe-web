import { curveAt } from "../lib/curves";

/** Minimal SVG bar chart. Values are always also available as text via the title/aria-label. */
export function Bars({ data, height = 110, label, format = (x) => String(x) }: {
  data: [string | number, number][]; height?: number; label: string; format?: (x: string | number) => string;
}) {
  const max = Math.max(1, ...data.map(([, v]) => v));
  const w = 100 / Math.max(1, data.length);
  return (
    <figure style={{ margin: 0 }}>
      <svg viewBox={`0 0 100 ${height}`} preserveAspectRatio="none" width="100%" height={height} role="img" aria-label={label}>
        {data.map(([k, v], i) => {
          const h = (v / max) * (height - 4);
          return (
            <rect key={String(k)} x={i * w + w * 0.12} width={w * 0.76} y={height - h} height={h} fill="#c8f56b" opacity={0.85}>
              <title>{`${format(k)}: ${v}`}</title>
            </rect>
          );
        })}
      </svg>
      {data.length > 0 && (
        <figcaption className="num muted" style={{ display: "flex", justifyContent: "space-between", fontSize: 10.5, marginTop: 4 }}>
          <span>{format(data[0][0])}</span><span>{format(data[data.length - 1][0])}</span>
        </figcaption>
      )}
    </figure>
  );
}

/** Camelot wheel: 12 positions × inner (A, minor) / outer (B, major) ring. */
export function CamelotWheel({ counts, size = 220 }: { counts: Record<string, number>; size?: number }) {
  const max = Math.max(1, ...Object.values(counts));
  const c = size / 2;
  const arc = (r0: number, r1: number, i: number) => {
    const a0 = ((i - 0.5) / 12) * Math.PI * 2 - Math.PI / 2;
    const a1 = ((i + 0.5) / 12) * Math.PI * 2 - Math.PI / 2;
    const p = (r: number, a: number) => `${c + r * Math.cos(a)},${c + r * Math.sin(a)}`;
    return `M${p(r0, a0)} L${p(r1, a0)} A${r1},${r1} 0 0 1 ${p(r1, a1)} L${p(r0, a1)} A${r0},${r0} 0 0 0 ${p(r0, a0)}Z`;
  };
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label="Key distribution on the Camelot wheel">
      {Array.from({ length: 12 }, (_, i) => (["A", "B"] as const).map((L) => {
        const code = `${i + 1}${L}`;
        const n = counts[code] ?? 0;
        const [r0, r1] = L === "A" ? [c * 0.36, c * 0.66] : [c * 0.68, c * 0.98];
        const mid = ((i / 12) * Math.PI * 2) - Math.PI / 2;
        const rl = (r0 + r1) / 2;
        return (
          <g key={code}>
            <path d={arc(r0, r1, i)} fill="#c8f56b" fillOpacity={n ? 0.12 + 0.88 * (n / max) : 0.03} stroke="#111311" strokeWidth={1.5}>
              <title>{`${code}: ${n} track${n === 1 ? "" : "s"}`}</title>
            </path>
            <text x={c + rl * Math.cos(mid)} y={c + rl * Math.sin(mid)} textAnchor="middle" dominantBaseline="central"
                  fontFamily="IBM Plex Mono" fontSize={9} fill={n / max > 0.55 ? "#111311" : "#888f86"} pointerEvents="none">{code}</text>
          </g>
        );
      }))}
    </svg>
  );
}

/** Target energy curve (line) with the energy rank of the placed tracks (dots). */
export function EnergyCurve({ points, placed, height = 120 }: { points: [number, number][]; placed?: { t: number; e: number | null; target?: number }[]; height?: number }) {
  const W = 600;
  const path = Array.from({ length: 61 }, (_, i) => {
    const t = i / 60;
    return `${i ? "L" : "M"}${t * W},${height - curveAt(points, t) * (height - 10) - 5}`;
  }).join(" ");
  return (
    <svg viewBox={`0 0 ${W} ${height}`} width="100%" height={height} preserveAspectRatio="none" role="img" aria-label="Energy curve: target line and placed tracks">
      {[0.25, 0.5, 0.75].map((g) => <line key={g} x1={0} x2={W} y1={height - g * (height - 10) - 5} y2={height - g * (height - 10) - 5} stroke="#2f342f" strokeDasharray="2 4" />)}
      <path d={path} fill="none" stroke="#888f86" strokeWidth={1.5} vectorEffect="non-scaling-stroke" />
      {placed?.map((p, i) => p.e == null ? null : (
        <g key={i}>
          {p.target != null && <line x1={p.t * W} x2={p.t * W} y1={height - p.e * (height - 10) - 5} y2={height - p.target * (height - 10) - 5} stroke="#c8f56b" strokeOpacity={0.35} vectorEffect="non-scaling-stroke" />}
          <rect x={p.t * W - 3} y={height - p.e * (height - 10) - 8} width={6} height={6} fill="#c8f56b"><title>{`Track ${i + 1}: energy rank ${(p.e * 100).toFixed(0)}%`}</title></rect>
        </g>
      ))}
    </svg>
  );
}
