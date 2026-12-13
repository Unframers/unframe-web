import type { CurvePreset } from "../api/types";

/** Mirrors strata_engine.composer.CURVES so the preview matches what the engine targets. */
export const CURVES: Record<Exclude<CurvePreset, "custom">, [number, number][]> = {
  warmup: [[0, 0.15], [0.6, 0.45], [1, 0.65]],
  journey: [[0, 0.25], [0.35, 0.5], [0.7, 0.92], [0.85, 0.8], [1, 0.6]],
  peak: [[0, 0.7], [0.5, 0.9], [1, 0.97]],
  closing: [[0, 0.85], [0.5, 0.65], [1, 0.3]],
  flat: [[0, 0.55], [1, 0.55]],
};

export function curveAt(points: [number, number][], t: number): number {
  const pts = [...points].sort((a, b) => a[0] - b[0]);
  if (t <= pts[0][0]) return pts[0][1];
  for (let i = 1; i < pts.length; i++) {
    const [x0, y0] = pts[i - 1];
    const [x1, y1] = pts[i];
    if (t <= x1) return x1 === x0 ? y1 : y0 + ((y1 - y0) * (t - x0)) / (x1 - x0);
  }
  return pts[pts.length - 1][1];
}
