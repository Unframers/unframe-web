import csv
import io
import shutil
import time

import pytest
from fastapi.testclient import TestClient

from strata_engine.db import Database
from strata_engine.jobs import JobManager
from strata_engine.server import create_app

TOKEN = "test-token"


@pytest.fixture(scope="module")
def client(library_dir, tmp_path_factory):
    tmp = tmp_path_factory.mktemp("api")
    lib = tmp / "lib"
    shutil.copytree(library_dir, lib)
    db = Database(tmp / "s.db")
    app = create_app(db, TOKEN, jobs=JobManager(db, workers=3))
    c = TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"})
    assert c.post("/api/roots", json={"path": str(lib)}).status_code == 200
    assert c.post("/api/jobs/scan", json={}).status_code == 200
    t0 = time.time()
    while c.get("/api/jobs/current").json()["busy"]:
        assert time.time() - t0 < 300
        time.sleep(0.3)
    c.lib = lib  # type: ignore[attr-defined]
    return c


def ids_by_title(client):
    return {t["title"]: t["id"] for t in client.get("/api/tracks").json()["items"]}


def test_security(client, library_dir):
    anon = TestClient(client.app)
    assert anon.get("/api/health").status_code == 200
    assert anon.get("/api/tracks").status_code == 401
    assert anon.get("/api/tracks", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert anon.get(f"/api/tracks?token={TOKEN}").status_code == 200
    assert client.get("/api/tracks", headers={"host": "evil.example:80"}).status_code == 403
    # nested/duplicate roots are rejected; non-existent paths are rejected
    assert client.post("/api/roots", json={"path": str(client.lib / "sub")}).status_code == 409
    assert client.post("/api/roots", json={"path": "relative/path"}).status_code == 400


def test_library_listing_and_filters(client):
    r = client.get("/api/tracks").json()
    assert r["total"] == 8
    t = r["items"][0]
    assert t["bpm"]["origin"] == "measured" and t["key"]["origin"] == "measured"
    assert all(p["origin"] in ("estimated", "unknown") for p in t["profile"].values())
    r = client.get("/api/tracks", params={"bpm_min": 125, "bpm_max": 128}).json()
    assert {x["title"] for x in r["items"]} == {"Night Drive", "Sodium", "Glass Room", "Rising Damp"}
    r = client.get("/api/tracks", params={"q": "kessler"}).json()
    assert r["total"] == 2
    r = client.get("/api/tracks", params={"sort": "bpm", "dir": "desc"}).json()
    assert r["items"][0]["title"] == "Hollow Point"
    r = client.get("/api/tracks", params={"camelot": "8A"}).json()
    assert [x["title"] for x in r["items"]] == ["Basement Pressure"]


def test_detail_waveform_audio(client):
    tid = ids_by_title(client)["Basement Pressure"]
    d = client.get(f"/api/tracks/{tid}").json()
    assert d["analysis"]["bpm"] == 124 and d["key"]["camelot"] == "8A"
    assert d["profile"]["vocal"]["origin"] == "unknown"
    assert "reason" in d["profile"]["vocal"]["explanation"]
    w = client.get(f"/api/tracks/{tid}/waveform").json()
    assert len(w["peaks"]) > 1000 and len(w["bands"]) == 3
    a = client.get(f"/api/tracks/{tid}/audio", headers={"Range": "bytes=0-99"})
    assert a.status_code == 206 and len(a.content) == 100


def test_overrides_take_precedence_and_survive_reanalysis(client):
    tid = ids_by_title(client)["Low Orbit"]
    r = client.patch(f"/api/tracks/{tid}/overrides", json={"bpm": 122.5, "key": "9A", "profile.darkness": 0.9, "profile.vocal": 0.2})
    assert r.status_code == 200
    d = r.json()
    assert d["bpm"] == {"value": 122.5, "origin": "user", "confidence": None}
    assert d["key"]["camelot"] == "9A" and d["key"]["tonic"] == "E"
    assert d["profile"]["darkness"]["value"] == 0.9 and d["profile"]["darkness"]["origin"] == "user"
    assert d["profile"]["darkness"]["estimate"] is not None  # estimate kept alongside
    assert client.patch(f"/api/tracks/{tid}/overrides", json={"bpm": 999}).status_code == 422
    assert client.patch(f"/api/tracks/{tid}/overrides", json={"key": "nonsense"}).status_code == 422
    assert client.patch(f"/api/tracks/{tid}/overrides", json={"title": "x"}).status_code == 422

    client.post("/api/jobs/analyze", json={"track_ids": [tid]})
    while client.get("/api/jobs/current").json()["busy"]:
        time.sleep(0.2)
    d = client.get(f"/api/tracks/{tid}").json()
    assert d["bpm"]["value"] == 122.5 and d["analysis"]["bpm"] == 122
    # clear one override → measured value returns
    d = client.patch(f"/api/tracks/{tid}/overrides", json={"bpm": None}).json()
    assert d["bpm"]["origin"] == "measured"


def test_similarity_and_compat(client):
    ids = ids_by_title(client)
    r = client.get(f"/api/tracks/{ids['Basement Pressure']}/similar").json()
    assert len(r["items"]) == 7
    assert all(-1 <= it["similarity"] <= 1 for it in r["items"])
    assert r["items"] == sorted(r["items"], key=lambda x: -x["similarity"])
    c = client.get("/api/compat", params={"a": ids["Basement Pressure"], "b": ids["Night Drive"]}).json()
    names = {x["name"] for x in c["a_to_b"]["components"]}
    assert {"tempo", "key", "timbre"} <= names
    tempo = next(x for x in c["a_to_b"]["components"] if x["name"] == "tempo")
    assert "1.6% pitch change" in tempo["detail"]


def test_settings_validation(client):
    assert client.put("/api/settings", json={"compat_weights": {"tempo": -1}}).status_code == 422
    assert client.put("/api/settings", json={"bogus": 1}).status_code == 422
    s = client.put("/api/settings", json={"compat_weights": {"key": 0.4}}).json()
    assert s["compat_weights"]["key"] == 0.4 and s["compat_weights"]["tempo"] == 0.3
    client.put("/api/settings", json={"compat_weights": {"key": 0.25}})


def test_compose_lock_regenerate_save_export(client):
    ids = ids_by_title(client)
    lock_id = ids["Daybreak"]
    body = {"params": {"duration_min": 3, "bpm_start": 122, "bpm_end": 130, "curve": "warmup",
                       "locked": [{"position": 1, "track_id": lock_id}], "play_ratio": 1.0}}
    r = client.post("/api/composer/generate", json=body)
    assert r.status_code == 200, r.text
    res = r.json()
    seq = [it["track_id"] for it in res["items"]]
    assert seq[1] == lock_id and res["items"][1]["locked"]
    assert len(seq) == len(set(seq)) >= 4
    assert all("transition" in it for it in res["items"][1:])

    regen = client.post("/api/composer/regenerate", json={**body, "current": seq, "start": 2, "end": len(seq)}).json()
    new_seq = [it["track_id"] for it in regen["items"]]
    assert new_seq[:2] == seq[:2] and len(new_seq) == len(seq)

    s = client.post("/api/sets", json={"name": "Test / Set", "params": body["params"],
                                       "items": [{"track_id": t, "locked": i == 1} for i, t in enumerate(new_seq)]}).json()
    assert len(s["items"]) == len(new_seq) and s["items"][1]["locked"]
    assert client.get("/api/sets").json()[0]["track_count"] == len(new_seq)

    m3u = client.get(f"/api/sets/{s['id']}/export", params={"format": "m3u8"})
    assert m3u.status_code == 200 and 'filename="Test _ Set.m3u8"' in m3u.headers["content-disposition"]
    lines = m3u.text.splitlines()
    assert lines[0] == "#EXTM3U" and sum(1 for ln in lines if ln.startswith("#EXTINF")) == len(new_seq)
    assert all(ln.startswith("/") for ln in lines if not ln.startswith("#"))

    c = client.get(f"/api/sets/{s['id']}/export", params={"format": "csv"})
    rows = list(csv.DictReader(io.StringIO(c.text.lstrip("﻿"))))
    assert len(rows) == len(new_seq) and rows[0]["path"].startswith("/")

    upd = client.put(f"/api/sets/{s['id']}", json={"name": "Renamed", "items": [{"track_id": t} for t in reversed(new_seq)]}).json()
    assert upd["name"] == "Renamed" and upd["items"][0]["track_id"] == new_seq[-1]
    assert client.delete(f"/api/sets/{s['id']}").status_code == 200
    assert client.get(f"/api/sets/{s['id']}").status_code == 404


def test_stats(client):
    s = client.get("/api/stats").json()
    assert s["tracks"] == 8 and s["analysed"] == 8 and s["roots"] == 1
    assert sum(v for _, v in s["bpm_histogram"]) == 8


def test_transcoded_preview_for_unsupported_codecs(client):
    tid = ids_by_title(client)["Glass Room"]  # ALAC
    r = client.get(f"/api/tracks/{tid}/audio", params={"transcode": 1}, headers={"Range": "bytes=0-3"})
    assert r.status_code == 206 and r.content == b"fLaC"
