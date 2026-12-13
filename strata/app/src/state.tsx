import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { Api } from "./api/client";
import type { ComposeParams, ComposeResult, JobState, PoolSpec } from "./api/types";

/* ---------- routing (hash based, desktop-friendly, no dependency) ---------- */
export type Route =
  | { name: "dashboard" }
  | { name: "library" }
  | { name: "track"; id: number | null }
  | { name: "compare"; a: number | null; b: number | null }
  | { name: "composer" }
  | { name: "sets"; id: number | null }
  | { name: "settings" };

export function parseHash(hash: string): Route {
  const parts = hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  const n = (s?: string) => (s && /^\d+$/.test(s) ? Number(s) : null);
  switch (parts[0]) {
    case "library": return { name: "library" };
    case "track": return { name: "track", id: n(parts[1]) };
    case "compare": return { name: "compare", a: n(parts[1]), b: n(parts[2]) };
    case "composer": return { name: "composer" };
    case "sets": return { name: "sets", id: n(parts[1]) };
    case "settings": return { name: "settings" };
    default: return { name: "dashboard" };
  }
}

export function href(r: Route): string {
  switch (r.name) {
    case "track": return `#/track${r.id ? "/" + r.id : ""}`;
    case "compare": return `#/compare${r.a ? "/" + r.a : r.b ? "/0" : ""}${r.b ? "/" + r.b : ""}`;
    case "sets": return `#/sets${r.id ? "/" + r.id : ""}`;
    default: return `#/${r.name}`;
  }
}

export function navigate(r: Route) {
  window.location.hash = href(r);
}

export function useRoute(): Route {
  const [route, setRoute] = useState(() => parseHash(window.location.hash));
  useEffect(() => {
    const on = () => setRoute(parseHash(window.location.hash));
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return route;
}

/* ---------- composer draft (survives navigation) ---------- */
export interface ComposerDraft {
  params: ComposeParams;
  pool: PoolSpec;
  result: ComposeResult | null;
  name: string;
  savedId: number | null;
}

export const defaultDraft = (): ComposerDraft => ({
  params: { duration_min: 90, bpm_start: 122, bpm_end: 128, curve: "journey", artist_gap: 3, vocal: "any", seed: 1, locked: [] },
  pool: {},
  result: null,
  name: "",
  savedId: null,
});

/* ---------- global context ---------- */
interface Ctx {
  api: Api;
  job: JobState;
  /** increments whenever library contents may have changed (job progress / completion) */
  libraryVersion: number;
  bumpLibrary: () => void;
  draft: ComposerDraft;
  setDraft: (u: (d: ComposerDraft) => ComposerDraft) => void;
  preview: { trackId: number | null; playing: boolean; toggle: (id: number) => void };
  toast: (msg: string, kind?: "info" | "error") => void;
}

const AppContext = createContext<Ctx | null>(null);

export function useApp(): Ctx {
  const c = useContext(AppContext);
  if (!c) throw new Error("AppContext missing");
  return c;
}

export function AppProvider({ api, children }: { api: Api; children: ReactNode }) {
  const [job, setJob] = useState<JobState>({ job: null, current: null, busy: false });
  const [libraryVersion, setLibraryVersion] = useState(0);
  const [draft, setDraftState] = useState<ComposerDraft>(defaultDraft);
  const [toastMsg, setToast] = useState<{ msg: string; kind: "info" | "error" } | null>(null);
  const lastKey = useRef<string | null>(null);

  // job progress via SSE, with reconnect
  useEffect(() => {
    let es: EventSource | null = null;
    let timer: number | undefined;
    const connect = () => {
      es = new EventSource(api.eventsUrl());
      es.onmessage = (ev) => {
        const s = JSON.parse(ev.data) as JobState;
        setJob(s);
        // refresh library views every 10 processed tracks, on phase change and at the end of a job
        const key = s.job ? `${s.job.id}:${s.job.phase}:${s.job.status}:${Math.floor(s.job.done / 10)}` : "";
        if (key !== lastKey.current) {
          if (lastKey.current !== null) setLibraryVersion((v) => v + 1);
          lastKey.current = key;
        }
      };
      es.onerror = () => {
        es?.close();
        timer = window.setTimeout(connect, 2000);
      };
    };
    connect();
    return () => { es?.close(); window.clearTimeout(timer); };
  }, [api]);

  // audio preview (library quick-listen)
  const audio = useRef<HTMLAudioElement | null>(null);
  const [preview, setPreview] = useState<{ trackId: number | null; playing: boolean }>({ trackId: null, playing: false });
  const toggle = useCallback((id: number) => {
    if (!audio.current) {
      audio.current = new Audio();
      audio.current.onended = () => setPreview((p) => ({ ...p, playing: false }));
    }
    const a = audio.current;
    if (preview.trackId === id && preview.playing) {
      a.pause();
      setPreview({ trackId: id, playing: false });
      return;
    }
    if (preview.trackId !== id) {
      a.src = api.audioUrl(id);
      a.currentTime = 0;
      // codec not supported by this web engine → engine-side FLAC preview
      a.onerror = () => {
        a.onerror = null;
        a.src = api.audioUrl(id, true);
        a.play().then(() => setPreview({ trackId: id, playing: true })).catch(() => setPreview({ trackId: id, playing: false }));
      };
    }
    a.play().then(() => setPreview({ trackId: id, playing: true })).catch(() => setPreview({ trackId: id, playing: false }));
  }, [api, preview]);

  const toast = useCallback((msg: string, kind: "info" | "error" = "info") => {
    setToast({ msg, kind });
    window.setTimeout(() => setToast((t) => (t?.msg === msg ? null : t)), kind === "error" ? 6000 : 3000);
  }, []);

  const value: Ctx = {
    api, job, libraryVersion,
    bumpLibrary: () => setLibraryVersion((v) => v + 1),
    draft, setDraft: (u) => setDraftState(u),
    preview: { ...preview, toggle },
    toast,
  };
  return (
    <AppContext.Provider value={value}>
      {children}
      {toastMsg && <div className={`toast ${toastMsg.kind}`} role={toastMsg.kind === "error" ? "alert" : "status"}>{toastMsg.msg}</div>}
    </AppContext.Provider>
  );
}

/* ---------- data hook ---------- */
export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]): { data: T | undefined; error: Error | null; loading: boolean; reload: () => void; setData: (d: T) => void } {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<Error | null>(null);
  const [loading, setLoading] = useState(true);
  const [nonce, setNonce] = useState(0);
  useEffect(() => {
    let alive = true;
    setLoading(true);
    fn().then(
      (d) => { if (alive) { setData(d); setError(null); setLoading(false); } },
      (e) => { if (alive) { setError(e); setLoading(false); } },
    );
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, nonce]);
  return { data, error, loading, reload: () => setNonce((n) => n + 1), setData };
}

export function isTyping(e: KeyboardEvent): boolean {
  const t = e.target as HTMLElement | null;
  return !!t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable);
}
