import type { Bpm, Key } from "../api/types";

export function duration(s: number | null | undefined): string {
  if (s == null || !isFinite(s)) return "—";
  const total = Math.round(s);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const sec = total % 60;
  return h > 0 ? `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}` : `${m}:${String(sec).padStart(2, "0")}`;
}

export function bpm(b: Bpm | null | undefined): string {
  if (!b) return "—";
  return Number.isInteger(b.value) ? b.value.toFixed(0) : b.value.toFixed(2);
}

export function keyLabel(k: Key | null | undefined, notation: "camelot" | "name" = "camelot"): string {
  if (!k) return "—";
  return notation === "camelot" ? k.camelot : `${k.tonic}${k.mode === "minor" ? "m" : ""}`;
}

export function pct(v: number | null | undefined, digits = 0): string {
  return v == null ? "—" : `${(v * 100).toFixed(digits)}%`;
}

export function num(v: number | null | undefined, digits = 1, unit = ""): string {
  return v == null || !isFinite(v) ? "—" : `${v.toFixed(digits)}${unit ? " " + unit : ""}`;
}

/** Confidence bucket in words, so meaning is not carried by a bar alone. */
export function confidenceWord(c: number | null | undefined): string {
  if (c == null) return "n/a";
  if (c >= 0.75) return "high";
  if (c >= 0.45) return "medium";
  if (c > 0) return "low";
  return "none";
}

export function scoreClass(score: number | null | undefined): "good" | "ok" | "weak" | "none" {
  if (score == null) return "none";
  if (score >= 75) return "good";
  if (score >= 55) return "ok";
  return "weak";
}

/** Camelot wheel position (0..23) for ordering and colouring. */
export function camelotIndex(code: string | null | undefined): number | null {
  const m = /^(\d{1,2})([AB])$/.exec(code ?? "");
  if (!m) return null;
  return (Number(m[1]) - 1) * 2 + (m[2] === "B" ? 1 : 0);
}

export function fileName(path: string): string {
  return path.split(/[\\/]/).pop() ?? path;
}
