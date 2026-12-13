# MVP acceptance criteria

Status legend: ✅ verified by an automated test · 🧪 verified manually / by E2E script ·
⏳ not yet verifiable (needs macOS hardware or real-music data) — tracked in ROADMAP M2.

Test locations: `engine/tests/*` (pytest, 39 tests), `app/src/lib/*.test.ts` (vitest),
E2E browser script described in README → "End-to-end check".

## 1. Library scanning
| # | Criterion | Status |
|---|---|---|
| 1.1 | Recursively finds FLAC, WAV, AIFF, MP3, AAC (.m4a), ALAC (.m4a) in nested folders; skips `._*` resource forks, hidden folders, non-audio files | ✅ `test_metadata_all_formats`, `test_scan_incremental_move_and_missing` |
| 1.2 | AAC vs ALAC distinguished inside .m4a containers | ✅ |
| 1.3 | A second scan of an unchanged library re-reads no tags and re-analyses nothing | ✅ `test_full_job_never_modifies_files` (second run total = 0) |
| 1.4 | Moved/renamed files keep identity, analysis and user overrides | ✅ |
| 1.5 | Deleted files are flagged missing, not deleted from the database | ✅ |
| 1.6 | Nested or duplicate library folders are rejected | ✅ `test_security` |

## 2. File safety & privacy
| # | Criterion | Status |
|---|---|---|
| 2.1 | Audio files are byte-identical (SHA-256) and mtime-identical after a full scan + analysis | ✅ |
| 2.2 | No network access other than the loopback API; API requires a per-launch token; foreign Host headers rejected | ✅ `test_security` |
| 2.3 | Audio endpoint serves only known tracks inside enabled library roots | ✅ (by construction; covered by `test_detail_waveform_audio`) |
| 2.4 | No DJ-software database is read or written | ✅ by design (no code path exists) |
| 2.5 | Engine token never appears in process arguments | 🧪 verified via `ps` with the Tauri shell |

## 3. Analysis
| # | Criterion | Status |
|---|---|---|
| 3.1 | Tempo within ±0.05 BPM on grid-based material 118–140 BPM incl. fractional | ✅ |
| 3.2 | Correct tempo across all six codecs | ✅ |
| 3.3 | Key correct with confidence > 0.5 on tonal progressions; < 0.5 on drums-only | ✅ |
| 3.4 | Integrated loudness within 0.1 LU of reference implementation | ✅ |
| 3.5 | Silence/no-pulse produces null values, never invented ones | ✅ |
| 3.6 | Corrupt files are recorded as errors; the job continues | ✅ |
| 3.7 | Real-music accuracy targets (tempo Acc1 ≥ 95 %, key ≥ 0.70) | ⏳ M2 |

## 4. Profiles & corrections
| # | Criterion | Status |
|---|---|---|
| 4.1 | Every estimate has value ∈ [0,1] or null, confidence ≤ 0.6, source and explanation | ✅ |
| 4.2 | Vocal intensity is null with a stated reason until a model exists | ✅ |
| 4.3 | BPM, key and all 8 dimensions are user-editable; invalid input rejected with a message | ✅ |
| 4.4 | Overrides take precedence everywhere and survive re-analysis; clearing restores the estimate | ✅ |
| 4.5 | UI distinguishes measured / estimated / user values by text label and shape, not colour only | 🧪 |

## 5. Similarity & compatibility
| # | Criterion | Status |
|---|---|---|
| 5.1 | Similar-track list excludes the query track, is sorted, values ∈ [−1, 1] | ✅ |
| 5.2 | Compatibility returns per-component breakdown; unknown components are listed, not imputed | ✅ |
| 5.3 | Camelot relations and half/double-time tempo handled | ✅ `test_key_relations` |
| 5.4 | Weights editable and validated | ✅ `test_settings_validation` |

## 6. Set composer
| # | Criterion | Status |
|---|---|---|
| 6.1 | Produces a set of ≈ target duration with no repeated tracks | ✅ |
| 6.2 | BPM rises when asked to; energy follows the selected curve | ✅ |
| 6.3 | Locked tracks stay at their positions (initial and regenerated) | ✅ |
| 6.4 | Artist gap respected; vocal preference shifts selection | ✅ |
| 6.5 | Regenerating a section keeps everything outside it and offers alternatives, also in small pools | ✅ |
| 6.6 | Tracks without a tempo are never placed automatically | ✅ |
| 6.7 | Manual reorder / insert / remove re-scores transitions | 🧪 E2E |

## 7. Export & sets
| # | Criterion | Status |
|---|---|---|
| 7.1 | M3U8 is UTF-8, starts `#EXTM3U`, one `#EXTINF` per track, absolute paths | ✅ |
| 7.2 | CSV has a header, one row per track, includes provenance columns | ✅ |
| 7.3 | Sets can be saved, renamed, reordered, deleted, re-opened in the composer | ✅ / 🧪 |
| 7.4 | Imports correctly into rekordbox 7 / Traktor 4 / Serato DJ Pro 3 | ⏳ M5 (format is standard; vendor import not yet verified) |

## 8. Jobs
| # | Criterion | Status |
|---|---|---|
| 8.1 | Progress is reported live; pause stops new work; resume continues; cancel stops | ✅ `test_pause_resume_cancel_and_recovery` |
| 8.2 | After a crash, interrupted tracks are re-queued and stale jobs closed | ✅ |
| 8.3 | Engine exits when the desktop shell exits (no orphan processes) | 🧪 |

## 9. UI
| # | Criterion | Status |
|---|---|---|
| 9.1 | All seven sections reachable by mouse and by `g`-chords; visible focus | 🧪 |
| 9.2 | Library table renders only visible rows (windowed) | ✅ by construction; 🧪 scroll |
| 9.3 | Playback works for every supported codec, including in Chromium-based webviews | 🧪 (FLAC transcode fallback) |
| 9.4 | Full E2E: add folder → analysis → library → analysis → correction → compare → compose → lock → regenerate → save → export, with zero console errors | 🧪 |

## 10. Packaging
| # | Criterion | Status |
|---|---|---|
| 10.1 | Engine freezes with PyInstaller and analyses a library when frozen | 🧪 Linux |
| 10.2 | Tauri shell compiles without warnings, spawns and supervises the engine | 🧪 Linux/WebKitGTK |
| 10.3 | Signed, notarized macOS DMG launches on a clean Mac (arm64 + x86_64) | ⏳ M2 |
