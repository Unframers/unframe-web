import { useEffect, useRef, useState } from "react";
import WaveSurfer from "wavesurfer.js";
import RegionsPlugin from "wavesurfer.js/dist/plugins/regions.esm.js";
import { useApp } from "../state";
import { duration as fmt } from "../lib/format";

interface Props {
  trackId: number;
  durationS: number;
  breakdowns?: [number, number][];
  intro?: number | null;
  outro?: number | null;
}

/** Waveform from precomputed peaks (no client-side decoding) + streamed playback. */
export function Waveform({ trackId, durationS, breakdowns = [], intro, outro }: Props) {
  const { api } = useApp();
  const host = useRef<HTMLDivElement>(null);
  const strip = useRef<HTMLCanvasElement>(null);
  const ws = useRef<WaveSurfer | null>(null);
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let destroyed = false;
    setError(null);
    api.waveform(trackId).then((w) => {
      if (destroyed || !host.current) return;
      const regions = RegionsPlugin.create();
      const inst = WaveSurfer.create({
        container: host.current,
        height: 112,
        waveColor: "#5d665b",
        progressColor: "#c8f56b",
        cursorColor: "#e8ebe5",
        cursorWidth: 1,
        barWidth: 2,
        barGap: 1,
        barRadius: 0,
        normalize: true,
        url: api.audioUrl(trackId),
        peaks: [w.peaks],
        duration: durationS,
        plugins: [regions],
      });
      inst.on("ready", () => {
        for (const [a, b] of breakdowns) {
          regions.addRegion({ start: a, end: b, color: "rgba(136,143,134,0.12)", drag: false, resize: false, content: "breakdown" });
        }
      });
      inst.on("play", () => setPlaying(true));
      inst.on("pause", () => setPlaying(false));
      inst.on("timeupdate", (t) => setTime(t));
      let transcoded = false;
      inst.on("error", (e) => {
        // The web engine could not decode this codec (e.g. ALAC/AIFF in Chromium/WebView2):
        // fall back to a FLAC preview transcoded by the engine.
        if (!transcoded) {
          transcoded = true;
          void inst.load(api.audioUrl(trackId, true), [w.peaks], durationS);
          return;
        }
        const m = e as unknown as { message?: string; code?: number };
        setError(m?.message || (m?.code ? `media error ${m.code}` : String(e)));
      });
      ws.current = inst;

      // 3-band energy strip: low / mid / high rows
      const c = strip.current;
      if (c) {
        const ctx = c.getContext("2d")!;
        const W = (c.width = c.clientWidth * devicePixelRatio);
        const H = (c.height = 18 * devicePixelRatio);
        const n = w.bands[0].length;
        const colours = ["200,245,107", "232,235,229", "136,143,134"];
        ctx.clearRect(0, 0, W, H);
        for (let row = 0; row < 3; row++) {
          for (let x = 0; x < W; x++) {
            const a = Math.floor((x / W) * n);
            const b = Math.max(a + 1, Math.floor(((x + 1) / W) * n));
            let m = 0;
            for (let i = a; i < b; i++) m = Math.max(m, w.bands[row][i]);
            ctx.fillStyle = `rgba(${colours[row]},${(m / 255) ** 1.3})`;
            ctx.fillRect(x, (row * H) / 3, 1, H / 3 - 1);
          }
        }
      }
    }).catch((e) => setError(e.message));
    return () => {
      destroyed = true;
      ws.current?.destroy();
      ws.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [trackId, api]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "BUTTON") return;
      if (e.code === "Space") { e.preventDefault(); ws.current?.playPause(); }
      if (e.key === "ArrowRight" && e.shiftKey) ws.current?.skip(8);
      if (e.key === "ArrowLeft" && e.shiftKey) ws.current?.skip(-8);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div>
      <div className="wave" ref={host} aria-label="Waveform. Space plays or pauses; Shift+arrows seek." />
      <canvas ref={strip} style={{ width: "100%", height: 18, display: "block", marginTop: 4 }} aria-hidden />
      <div className="wave-controls">
        <button className="btn primary sm" onClick={() => ws.current?.playPause()} aria-pressed={playing}>{playing ? "Pause" : "Play"}</button>
        <span>{fmt(time)} / {fmt(durationS)}</span>
        {intro != null && <button className="btn ghost sm" onClick={() => ws.current?.setTime(intro)}>Mix-in ≈ {fmt(intro)}</button>}
        {outro != null && <button className="btn ghost sm" onClick={() => ws.current?.setTime(Math.max(0, outro - 30))}>Mix-out ≈ {fmt(outro)}</button>}
        <span className="spacer" />
        <span className="wave-legend" aria-hidden>
          <span><i style={{ background: "var(--signal)" }} />low</span>
          <span><i style={{ background: "var(--chalk)" }} />mid</span>
          <span><i style={{ background: "var(--ash)" }} />high</span>
        </span>
      </div>
      {error && <div className="banner error" style={{ marginTop: 8 }}>Playback unavailable: {error}</div>}
    </div>
  );
}
