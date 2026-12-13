import { describe, expect, it } from "vitest";
import { camelotIndex, confidenceWord, duration, keyLabel, scoreClass } from "./format";
import { curveAt, CURVES } from "./curves";

describe("format", () => {
  it("formats durations", () => {
    expect(duration(65)).toBe("1:05");
    expect(duration(3725)).toBe("1:02:05");
    expect(duration(null)).toBe("—");
  });
  it("labels keys", () => {
    const k = { tonic: "A", mode: "minor" as const, camelot: "8A", origin: "measured" as const, confidence: 0.9 };
    expect(keyLabel(k)).toBe("8A");
    expect(keyLabel(k, "name")).toBe("Am");
  });
  it("describes confidence in words", () => {
    expect(confidenceWord(0.9)).toBe("high");
    expect(confidenceWord(0.5)).toBe("medium");
    expect(confidenceWord(0.1)).toBe("low");
    expect(confidenceWord(0)).toBe("none");
  });
  it("orders camelot codes", () => {
    expect(camelotIndex("1A")).toBe(0);
    expect(camelotIndex("1B")).toBe(1);
    expect(camelotIndex("12B")).toBe(23);
    expect(camelotIndex("x")).toBeNull();
  });
  it("classifies scores", () => {
    expect(scoreClass(80)).toBe("good");
    expect(scoreClass(60)).toBe("ok");
    expect(scoreClass(30)).toBe("weak");
  });
});

describe("curves", () => {
  it("interpolates presets like the engine", () => {
    expect(curveAt(CURVES.warmup, 0)).toBeCloseTo(0.15);
    expect(curveAt(CURVES.warmup, 0.3)).toBeCloseTo(0.3);
    expect(curveAt(CURVES.journey, 0.7)).toBeCloseTo(0.92);
    expect(curveAt(CURVES.flat, 0.42)).toBeCloseTo(0.55);
  });
});
