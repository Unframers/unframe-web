# Database schema

Source of truth: `engine/strata_engine/migrations/001_init.sql`, applied in order
by `Database.migrate()` and recorded in `schema_migrations`. SQLite, WAL mode,
foreign keys on. Location: the OS app-data directory
(`~/Library/Application Support/audio.strata.app/strata.db` on macOS when run
from the desktop shell).

```
library_roots 1───* tracks 1───1 analysis        (measured values, replaced on re-analysis)
                          │ 1───1 waveforms
                          │ 1───* profiles       (estimates: value, confidence, source, explanation)
                          │ 1───* overrides      (user corrections, never touched by analysis)
                          │ *───* sets via set_items (position, locked, note)
jobs 1───* job_errors                             settings (key → JSON)
```

## Design rules

1. **Measured ≠ estimated ≠ user.** Three tables, three provenances.
   The API composes an *effective* value (`override ?? estimate/measurement`)
   and always returns the provenance alongside it.
2. **Identity is content, not path.** `content_hash = blake2b(size ‖ first 256 KiB ‖ last 256 KiB)`.
   A file found at a new path with a known hash whose old path is gone is a move.
   Caveat: tag edits change the head bytes, so a re-tagged file is treated as
   changed and re-analysed (overrides are kept because the row is updated, not replaced).
3. **Analysis is reproducible.** `analysis.analyzer_version` and
   `feature_schema` identify the code that produced each row; a version bump
   re-queues tracks.
4. **Nothing is deleted implicitly.** Missing files get `missing = 1`; removing
   a library folder keeps its tracks unless the user chooses to forget them.

## Tables (summary)

| Table | Purpose | Notable columns |
|---|---|---|
| `library_roots` | user-selected folders | `path` (unique, resolved), `enabled`, `last_scan_at` |
| `tracks` | file identity + read-only tags | `content_hash`, `mtime_ns`, `format`, `codec`, `tag_bpm`, `tag_key`, `missing`, `analysis_status` |
| `analysis` | measured features | `bpm`, `bpm_raw`, `bpm_confidence`, `bpm_stability`, `key_*`, `lufs_integrated`, `loudness_range_lu`, `true_peak_dbtp`, `spectral_json`, `rhythm_json`, `structure_json`, `feature_vector` (float32 BLOB) |
| `waveforms` | display data | `peaks` int8 min/max pairs, `bands` uint8 low/mid/high |
| `profiles` | estimates | `(track_id, dimension)`, `value` (nullable), `confidence`, `source`, `explanation` |
| `overrides` | corrections | `(track_id, field)` e.g. `bpm`, `key`, `profile.darkness`; `value_json` |
| `jobs`, `job_errors` | background work + per-file failures | |
| `sets`, `set_items` | saved sets | `params_json` (composer parameters), `locked`, `note` |
| `settings` | preferences | JSON values |

## Planned migrations

* `002_embeddings`: `embeddings(track_id, model, dim, vector BLOB)` (M3).
* `003_override_history`: keep the estimate an override replaced, for calibration (M4).
* `004_segments`: phrase/segment boundaries and per-segment features (M3).
