-- STRATA schema v1. Applied by strata_engine.db.migrate(); see docs/SCHEMA.md.

CREATE TABLE library_roots (
    id            INTEGER PRIMARY KEY,
    path          TEXT NOT NULL UNIQUE,          -- absolute, resolved
    enabled       INTEGER NOT NULL DEFAULT 1,
    added_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    last_scan_at  TEXT
);

CREATE TABLE tracks (
    id               INTEGER PRIMARY KEY,
    root_id          INTEGER REFERENCES library_roots(id) ON DELETE SET NULL,
    path             TEXT NOT NULL UNIQUE,
    file_size        INTEGER NOT NULL,
    mtime_ns         INTEGER NOT NULL,
    content_hash     TEXT NOT NULL,              -- blake2b(size|head|tail), survives moves
    format           TEXT NOT NULL,              -- flac|wav|aiff|mp3|aac|alac
    codec            TEXT,
    sample_rate      INTEGER,
    bit_depth        INTEGER,
    bitrate_kbps     REAL,
    channels         INTEGER,
    duration_s       REAL,
    -- read-only tag metadata (never written back to the file)
    title            TEXT,
    artist           TEXT,
    album            TEXT,
    album_artist     TEXT,
    genre            TEXT,
    label            TEXT,
    year             INTEGER,
    comment          TEXT,
    tag_bpm          REAL,
    tag_key          TEXT,
    -- lifecycle
    missing          INTEGER NOT NULL DEFAULT 0, -- file disappeared since last scan
    analysis_status  TEXT NOT NULL DEFAULT 'pending'
                     CHECK (analysis_status IN ('pending','queued','running','done','error')),
    analysis_error   TEXT,
    added_at         TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX idx_tracks_hash   ON tracks(content_hash);
CREATE INDEX idx_tracks_status ON tracks(analysis_status);
CREATE INDEX idx_tracks_artist ON tracks(artist);

-- MEASURED values only. One row per track; replaced on re-analysis.
CREATE TABLE analysis (
    track_id              INTEGER PRIMARY KEY REFERENCES tracks(id) ON DELETE CASCADE,
    analyzer_version      TEXT NOT NULL,
    analyzed_at           TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    elapsed_ms            INTEGER,
    decoded_duration_s    REAL NOT NULL,
    bpm                   REAL,
    bpm_raw               REAL,
    bpm_confidence        REAL,
    bpm_stability         REAL,                  -- 0..1, local tempo agreement across segments
    beat_offset_s         REAL,                  -- first beat phase
    key_tonic             TEXT,                  -- C, C#, ... B
    key_mode              TEXT,                  -- major|minor
    key_camelot           TEXT,                  -- 1A..12B
    key_confidence        REAL,
    key_runner_up         TEXT,                  -- e.g. "C major"
    lufs_integrated       REAL,
    loudness_range_lu     REAL,
    sample_peak_dbfs      REAL,
    true_peak_dbtp        REAL,
    crest_factor_db       REAL,
    plr_db                REAL,
    spectral_json         TEXT NOT NULL,         -- centroid, rolloff, flatness, band ratios...
    rhythm_json           TEXT NOT NULL,         -- onset rate, percussive ratio, offbeat ratio...
    structure_json        TEXT NOT NULL,         -- energy curve, repetition score...
    feature_vector        BLOB NOT NULL,         -- float32 little-endian
    feature_schema        TEXT NOT NULL
);

CREATE TABLE waveforms (
    track_id     INTEGER PRIMARY KEY REFERENCES tracks(id) ON DELETE CASCADE,
    points_per_s REAL NOT NULL,
    peaks        BLOB NOT NULL,                  -- int8 interleaved [min,max] pairs, mono
    bands        BLOB NOT NULL                   -- uint8 interleaved [low,mid,high] RMS
);

-- ESTIMATED values. Never shown without confidence and source.
CREATE TABLE profiles (
    track_id     INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    dimension    TEXT NOT NULL,                  -- energy|drive|darkness|emotion|groove|percussion|hypnosis|vocal
    value        REAL,                           -- 0..1, NULL = not estimable by current method
    confidence   REAL NOT NULL,                  -- 0..1
    source       TEXT NOT NULL,                  -- e.g. heuristic-v0
    explanation  TEXT NOT NULL,                  -- JSON: inputs and their contributions / reason for NULL
    PRIMARY KEY (track_id, dimension)
);

-- USER corrections. Survive re-analysis. field examples: bpm, key, profile.darkness
CREATE TABLE overrides (
    track_id    INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    field       TEXT NOT NULL,
    value_json  TEXT NOT NULL,
    updated_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY (track_id, field)
);

CREATE TABLE jobs (
    id           INTEGER PRIMARY KEY,
    kind         TEXT NOT NULL CHECK (kind IN ('scan','analyze')),
    status       TEXT NOT NULL CHECK (status IN ('running','paused','done','cancelled','failed')),
    total        INTEGER NOT NULL DEFAULT 0,
    done         INTEGER NOT NULL DEFAULT 0,
    failed       INTEGER NOT NULL DEFAULT 0,
    params_json  TEXT NOT NULL DEFAULT '{}',
    error        TEXT,
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    finished_at  TEXT
);

CREATE TABLE job_errors (
    id        INTEGER PRIMARY KEY,
    job_id    INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    track_id  INTEGER REFERENCES tracks(id) ON DELETE CASCADE,
    path      TEXT,
    message   TEXT NOT NULL,
    at        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE sets (
    id           INTEGER PRIMARY KEY,
    name         TEXT NOT NULL,
    notes        TEXT NOT NULL DEFAULT '',
    params_json  TEXT NOT NULL DEFAULT '{}',     -- composer parameters used to generate it
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE set_items (
    set_id      INTEGER NOT NULL REFERENCES sets(id) ON DELETE CASCADE,
    position    INTEGER NOT NULL,
    track_id    INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    locked      INTEGER NOT NULL DEFAULT 0,
    note        TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (set_id, position)
);

CREATE TABLE settings (
    key         TEXT PRIMARY KEY,
    value_json  TEXT NOT NULL
);
