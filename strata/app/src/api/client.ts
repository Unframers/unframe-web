import type {
  Compat, ComposeParams, ComposeResult, JobState, PoolSpec, Root, SavedSet, SavedSetSummary,
  Settings, Stats, TrackDetail, TrackSummary,
} from "./types";

/**
 * Engine discovery.
 * - Desktop (Tauri): the Rust shell spawns the engine and returns { baseUrl, token }.
 * - Browser dev: ?engine=http://127.0.0.1:8765&token=... or VITE_ENGINE_URL / VITE_ENGINE_TOKEN.
 */
export interface EngineInfo { baseUrl: string; token: string }

export const isTauri = (): boolean => typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

export async function discoverEngine(): Promise<EngineInfo> {
  if (isTauri()) {
    const { invoke } = await import("@tauri-apps/api/core");
    for (let attempt = 0; attempt < 600; attempt++) {
      const info = await invoke<EngineInfo | null>("engine_info");
      if (info) return info;
      await new Promise((r) => setTimeout(r, 150));
    }
    throw new Error("The analysis engine did not start. Its log is engine.log in ~/Library/Application Support/audio.strata.app/.");
  }
  const qs = new URLSearchParams(window.location.search);
  const baseUrl = qs.get("engine") ?? import.meta.env.VITE_ENGINE_URL ?? "http://127.0.0.1:8765";
  const token = qs.get("token") ?? import.meta.env.VITE_ENGINE_TOKEN ?? "dev";
  return { baseUrl, token };
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export class Api {
  constructor(private info: EngineInfo) {}

  url(path: string, params?: Record<string, unknown>, withToken = false): string {
    const u = new URL(path, this.info.baseUrl);
    for (const [k, v] of Object.entries(params ?? {})) {
      if (v !== undefined && v !== null && v !== "") u.searchParams.set(k, String(v));
    }
    if (withToken) u.searchParams.set("token", this.info.token);
    return u.toString();
  }

  private async req<T>(method: string, path: string, body?: unknown, params?: Record<string, unknown>): Promise<T> {
    const res = await fetch(this.url(path, params), {
      method,
      headers: {
        Authorization: `Bearer ${this.info.token}`,
        ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
    if (!res.ok) {
      let msg = res.statusText;
      try {
        const j = await res.json();
        msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
      } catch { /* not json */ }
      throw new ApiError(res.status, msg);
    }
    return res.json() as Promise<T>;
  }

  // meta
  health = () => this.req<{ ok: boolean; version: string; analyzer: string }>("GET", "/api/health");
  stats = () => this.req<Stats>("GET", "/api/stats");

  // roots & jobs
  roots = () => this.req<Root[]>("GET", "/api/roots");
  addRoot = (path: string) => this.req<{ id: number }>("POST", "/api/roots", { path });
  removeRoot = (id: number, purge = false) => this.req("DELETE", `/api/roots/${id}`, undefined, { purge });
  scan = () => this.req<{ job_id: number }>("POST", "/api/jobs/scan", {});
  analyze = (track_ids?: number[]) => this.req<{ job_id: number }>("POST", "/api/jobs/analyze", { track_ids });
  jobAction = (action: "pause" | "resume" | "cancel") => this.req<JobState>("POST", `/api/jobs/${action}`);
  jobCurrent = () => this.req<JobState>("GET", "/api/jobs/current");
  jobErrors = (id: number) => this.req<{ path: string; message: string; at: string }[]>("GET", `/api/jobs/${id}/errors`);
  eventsUrl = () => this.url("/api/events", undefined, true);

  // tracks
  tracks = (p: Record<string, unknown>) => this.req<{ total: number; items: TrackSummary[] }>("GET", "/api/tracks", undefined, p);
  track = (id: number) => this.req<TrackDetail>("GET", `/api/tracks/${id}`);
  setOverrides = (id: number, changes: Record<string, unknown>) => this.req<TrackDetail>("PATCH", `/api/tracks/${id}/overrides`, changes);
  waveform = (id: number) => this.req<{ points_per_s: number; peaks: number[]; bands: number[][] }>("GET", `/api/tracks/${id}/waveform`);
  audioUrl = (id: number, transcode = false) => this.url(`/api/tracks/${id}/audio`, transcode ? { transcode: 1 } : undefined, true);
  similar = (id: number, limit = 25) =>
    this.req<{ items: { track: TrackSummary; similarity: number; compat: Compat }[]; method: string }>("GET", `/api/tracks/${id}/similar`, undefined, { limit });
  compat = (a: number, b: number) =>
    this.req<{ a: TrackDetail; b: TrackDetail; similarity: number | null; a_to_b: Compat; b_to_a: Compat }>("GET", "/api/compat", undefined, { a, b });

  // settings
  settings = () => this.req<Settings>("GET", "/api/settings");
  saveSettings = (s: Partial<Settings>) => this.req<Settings>("PUT", "/api/settings", s);

  // composer & sets
  generate = (params: ComposeParams, pool: PoolSpec) => this.req<ComposeResult>("POST", "/api/composer/generate", { params, pool });
  regenerate = (params: ComposeParams, pool: PoolSpec, current: number[], start: number, end: number) =>
    this.req<ComposeResult>("POST", "/api/composer/regenerate", { params, pool, current, start, end });
  evaluate = (track_ids: number[]) => this.req<ComposeResult>("POST", "/api/composer/evaluate", { track_ids });
  sets = () => this.req<SavedSetSummary[]>("GET", "/api/sets");
  set = (id: number) => this.req<SavedSet>("GET", `/api/sets/${id}`);
  createSet = (body: { name: string; notes?: string; params?: unknown; items: { track_id: number; locked?: boolean; note?: string }[] }) =>
    this.req<SavedSet>("POST", "/api/sets", body);
  updateSet = (id: number, body: Partial<{ name: string; notes: string; params: unknown; items: { track_id: number; locked?: boolean; note?: string }[] }>) =>
    this.req<SavedSet>("PUT", `/api/sets/${id}`, body);
  deleteSet = (id: number) => this.req("DELETE", `/api/sets/${id}`);

  async exportSet(id: number, format: "m3u8" | "csv"): Promise<{ filename: string; body: string }> {
    const res = await fetch(this.url(`/api/sets/${id}/export`, { format }), {
      headers: { Authorization: `Bearer ${this.info.token}` },
    });
    if (!res.ok) throw new ApiError(res.status, res.statusText);
    const cd = res.headers.get("content-disposition") ?? "";
    const filename = /filename="([^"]+)"/.exec(cd)?.[1] ?? `set.${format}`;
    return { filename, body: await res.text() };
  }
}
