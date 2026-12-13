import hashlib
import shutil
import time
from pathlib import Path

import pytest

from strata_engine.db import Database
from strata_engine.jobs import JobManager
from strata_engine.metadata import read_metadata
from strata_engine.scanner import scan_roots


def file_digests(root: Path) -> dict[str, tuple[str, int]]:
    return {str(p): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in root.rglob("*") if p.is_file()}


def test_metadata_all_formats(library_dir):
    found = {p.name: read_metadata(p) for p in library_dir.rglob("*") if p.suffix in (".flac", ".wav", ".aiff", ".mp3", ".m4a") and not p.name.startswith("._")}
    assert len(found) == 8
    assert found["Glass Room.m4a"].format == "alac"
    assert found["Hollow Point.m4a"].format == "aac"
    assert found["Sodium.mp3"].format == "mp3"
    assert found["Basement Pressure.flac"].artist == "Kessler"
    assert found["Sodium.mp3"].tag_bpm == 128
    for m in found.values():
        assert m.duration_s == pytest.approx(45, abs=0.2)


def test_scan_incremental_move_and_missing(library_dir, tmp_path):
    lib = tmp_path / "lib"
    shutil.copytree(library_dir, lib)
    db = Database(tmp_path / "s.db")
    db.execute("INSERT INTO library_roots(path) VALUES (?)", (str(lib),))
    s1 = scan_roots(db)
    assert s1.added == 8 and not s1.errors
    s2 = scan_roots(db)
    assert s2.unchanged == 8 and s2.added == 0

    tid = db.scalar("SELECT id FROM tracks WHERE path LIKE '%Night Drive.wav'")
    db.execute("INSERT INTO overrides(track_id, field, value_json) VALUES (?, 'bpm', '126.5')", (tid,))
    (lib / "moved").mkdir()
    shutil.move(lib / "Night Drive.wav", lib / "moved" / "Night Drive (renamed).wav")
    (lib / "Sodium.mp3").unlink()
    s3 = scan_roots(db)
    assert s3.moved == 1 and s3.missing == 1 and s3.added == 0
    # identity, and therefore overrides, survived the move
    assert db.scalar("SELECT path FROM tracks WHERE id=?", (tid,)).endswith("Night Drive (renamed).wav")
    assert db.scalar("SELECT value_json FROM overrides WHERE track_id=?", (tid,)) == "126.5"
    assert db.scalar("SELECT missing FROM tracks WHERE path LIKE '%Sodium.mp3'") == 1


def wait_idle(jm: JobManager, timeout: float = 240) -> dict:
    t0 = time.time()
    while jm.busy:
        if time.time() - t0 > timeout:
            raise TimeoutError
        time.sleep(0.2)
    return jm.snapshot()[1]


def test_full_job_never_modifies_files(library_dir, tmp_path):
    lib = tmp_path / "lib"
    shutil.copytree(library_dir, lib)
    (lib / "Broken.flac").write_bytes(b"fLaC" + b"\x00" * 5000)  # corrupt file
    before = file_digests(lib)
    db = Database(tmp_path / "s.db")
    db.execute("INSERT INTO library_roots(path) VALUES (?)", (str(lib),))
    jm = JobManager(db, workers=3)
    jm.start(scan=True, analyze=True)
    state = wait_idle(jm)
    assert state["job"]["status"] == "done"
    assert state["job"]["total"] == 9 and state["job"]["failed"] == 1
    assert db.scalar("SELECT COUNT(*) FROM tracks WHERE analysis_status='done'") == 8
    err = db.one("SELECT analysis_error FROM tracks WHERE path LIKE '%Broken.flac'")
    assert err["analysis_error"]
    assert db.scalar("SELECT COUNT(*) FROM job_errors") == 1
    assert file_digests(lib) == before, "audio files must never be modified"

    # analysed tracks have correct tempo across all codecs
    for row in db.query("SELECT t.path, a.bpm FROM tracks t JOIN analysis a ON a.track_id=t.id"):
        expected = {"Basement Pressure": 124, "Night Drive": 126, "Low Orbit": 122, "Sodium": 128,
                    "Hollow Point": 130, "Glass Room": 125, "Rising Damp": 127, "Daybreak": 123}[Path(row["path"]).stem]
        assert row["bpm"] == pytest.approx(expected, abs=0.05), row["path"]

    # second run is incremental: nothing to analyse
    jm.start(scan=True, analyze=True)
    state = wait_idle(jm)
    assert state["job"]["total"] == 0


def test_pause_resume_cancel_and_recovery(library_dir, tmp_path):
    lib = tmp_path / "lib"
    shutil.copytree(library_dir, lib)
    db = Database(tmp_path / "s.db")
    db.execute("INSERT INTO library_roots(path) VALUES (?)", (str(lib),))
    scan_roots(db)
    jm = JobManager(db, workers=1)
    jm.start(scan=False, analyze=True)
    jm.pause()
    time.sleep(6)
    done_paused = jm.snapshot()[1]["job"]["done"]
    time.sleep(4)
    assert jm.snapshot()[1]["job"]["done"] == done_paused, "no progress while paused"
    assert jm.snapshot()[1]["job"]["status"] == "paused"
    jm.resume()
    t0 = time.time()
    while jm.snapshot()[1]["job"]["done"] <= done_paused and time.time() - t0 < 60:
        time.sleep(0.2)
    jm.cancel()
    state = wait_idle(jm)
    assert state["job"]["status"] == "cancelled"
    assert state["job"]["done"] < 8
    assert db.scalar("SELECT COUNT(*) FROM tracks WHERE analysis_status IN ('queued','running')") == 0

    # simulate a crash mid-job and check recovery on restart
    db.execute("UPDATE tracks SET analysis_status='running' WHERE analysis_status='pending'")
    db.execute("INSERT INTO jobs(kind, status) VALUES ('analyze', 'running')")
    JobManager(db, workers=1)
    assert db.scalar("SELECT COUNT(*) FROM tracks WHERE analysis_status='running'") == 0
    assert db.scalar("SELECT COUNT(*) FROM jobs WHERE status='running'") == 0
