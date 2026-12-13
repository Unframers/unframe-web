export type Origin = "measured" | "estimated" | "user" | "unknown";

export type Dimension = "energy" | "drive" | "darkness" | "emotion" | "groove" | "percussion" | "hypnosis" | "vocal";
export const DIMENSIONS: Dimension[] = ["energy", "drive", "darkness", "emotion", "groove", "percussion", "hypnosis", "vocal"];

export const DIMENSION_LABELS: Record<Dimension, { label: string; low: string; high: string }> = {
  energy: { label: "Energy", low: "restrained", high: "intense" },
  drive: { label: "Drive", low: "floating", high: "propulsive" },
  darkness: { label: "Darkness", low: "bright", high: "dark" },
  emotion: { label: "Emotional character", low: "melancholic / tense", high: "euphoric / uplifting" },
  groove: { label: "Groove", low: "straight", high: "syncopated" },
  percussion: { label: "Percussion", low: "textural", high: "percussive" },
  hypnosis: { label: "Hypnosis", low: "eventful", high: "hypnotic" },
  vocal: { label: "Vocal intensity", low: "instrumental", high: "vocal-led" },
};

export interface ProfileValue {
  value: number | null;
  origin: Origin;
  confidence: number;
}

export interface ProfileDetail extends ProfileValue {
  estimate: number | null;
  override?: number;
  source: string | null;
  explanation: {
    method?: string;
    reason?: string;
    inputs?: { input: string; normalised: number; weight: number }[];
  };
}

export interface Bpm {
  value: number;
  origin: Origin;
  confidence: number | null;
}

export interface Key {
  tonic: string;
  mode: "major" | "minor";
  camelot: string;
  origin: Origin;
  confidence: number | null;
}

export interface TrackSummary {
  id: number;
  path: string;
  title: string | null;
  artist: string | null;
  album: string | null;
  genre: string | null;
  label: string | null;
  year: number | null;
  format: string;
  duration_s: number | null;
  missing: boolean;
  analysis_status: "pending" | "queued" | "running" | "done" | "error";
  analysis_error: string | null;
  tag_bpm: number | null;
  tag_key: string | null;
  bpm: Bpm | null;
  key: Key | null;
  lufs: number | null;
  profile: Partial<Record<Dimension, ProfileValue>>;
}

export interface Analysis {
  analyzer_version: string;
  analyzed_at: string;
  elapsed_ms: number;
  decoded_duration_s: number;
  bpm: number | null;
  bpm_raw: number | null;
  bpm_confidence: number | null;
  bpm_stability: number | null;
  beat_offset_s: number | null;
  key_tonic: string | null;
  key_mode: string | null;
  key_camelot: string | null;
  key_confidence: number | null;
  key_runner_up: string | null;
  lufs_integrated: number | null;
  loudness_range_lu: number | null;
  sample_peak_dbfs: number | null;
  true_peak_dbtp: number | null;
  crest_factor_db: number | null;
  plr_db: number | null;
  spectral: Record<string, number | number[] | null>;
  rhythm: Record<string, number | null>;
  structure: {
    intro_s?: number | null;
    outro_s?: number | null;
    breakdowns?: [number, number][];
    energy_curve?: number[];
    energy_curve_step_s?: number;
    repetition?: number;
    harmonic_change?: number;
  };
}

export interface TrackDetail extends Omit<TrackSummary, "profile"> {
  profile: Partial<Record<Dimension, ProfileDetail>>;
  analysis: Analysis | null;
  overrides: Record<string, unknown>;
  file: Record<string, string | number | null>;
}

export interface CompatComponent {
  name: string;
  score: number;
  weight: number;
  detail: string;
}

export interface Compat {
  score: number | null;
  components: CompatComponent[];
  unknown: string[];
}

export interface JobState {
  job: {
    id: number;
    phase: "scan" | "analyze";
    status: "running" | "paused" | "done" | "cancelled" | "failed";
    total: number;
    done: number;
    failed: number;
    started: number;
    scan?: Record<string, number>;
  } | null;
  current: string | null;
  busy: boolean;
}

export interface Root {
  id: number;
  path: string;
  enabled: number;
  added_at: string;
  last_scan_at: string | null;
  track_count: number;
}

export interface Stats {
  tracks: number;
  analysed: number;
  errors: number;
  pending: number;
  missing: number;
  total_duration_s: number;
  roots: number;
  sets: number;
  overrides: number;
  bpm_histogram: [number, number][];
  key_distribution: Record<string, number>;
  energy_histogram: number[];
  top_genres: [string, number][];
  recent_jobs: { id: number; kind: string; status: string; total: number; done: number; failed: number; created_at: string; finished_at: string | null }[];
}

export interface Settings {
  compat_weights: Record<"tempo" | "key" | "energy" | "timbre" | "groove", number>;
  max_pitch_pct: number;
  tempo_fold_min: number;
  composer_objective: Record<"transition" | "energy" | "bpm", number>;
  auto_analyze: boolean;
  play_ratio: number;
}

export type CurvePreset = "warmup" | "journey" | "peak" | "closing" | "flat" | "custom";

export interface ComposeParams {
  duration_min: number;
  bpm_start?: number | null;
  bpm_end?: number | null;
  curve: CurvePreset;
  curve_points?: [number, number][];
  artist_gap: number;
  vocal: "any" | "avoid" | "prefer";
  seed: number;
  locked: { position: number; track_id: number }[];
  play_ratio?: number;
}

export interface PoolSpec {
  track_ids?: number[];
  genres?: string[];
  bpm_min?: number | null;
  bpm_max?: number | null;
  exclude_ids?: number[];
}

export interface SetItem {
  position: number;
  track_id: number;
  track: TrackSummary;
  locked?: boolean;
  note?: string;
  start_s?: number;
  transition?: Compat;
  reason?: Record<string, number>;
}

export interface ComposeResult {
  items: SetItem[];
  summary?: { tracks: number; estimated_duration_s: number; mean_transition: number | null; weakest_transition: number | null };
  warnings: string[];
  pool_size?: number;
}

export interface SavedSetSummary {
  id: number;
  name: string;
  notes: string;
  created_at: string;
  updated_at: string;
  track_count: number;
  total_duration_s: number;
}

export interface SavedSet {
  id: number;
  name: string;
  notes: string;
  params: Partial<ComposeParams> & { pool?: PoolSpec };
  items: SetItem[];
  created_at: string;
  updated_at: string;
}
