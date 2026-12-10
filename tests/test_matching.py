"""Matching engine (D023): components, ranking, history, DB loading and the leave-one-out gate."""
from __future__ import annotations

import json

import numpy as np
import pytest

from backend.app import matching
from backend.app.db import now
from backend.app.matching import Engine, TrackData, build_profile, camelot_compat, leave_one_out
from backend.scripts.eval_matching import GATE, HARD, calibrate, ranked_samples, synthetic_engine


def unit(v):
    v = np.asarray(v, dtype="<f4")
    return v / np.linalg.norm(v)


def test_camelot_compatibility_rules():
    assert camelot_compat("8A", "8A") == 1.0
    assert camelot_compat("8A", "8B") == 0.8      # relative major/minor
    assert camelot_compat("8A", "9A") == 0.8      # neighbour
    assert camelot_compat("12A", "1A") == 0.8     # wheel wraps
    assert camelot_compat("8A", "10A") == 0.0
    assert camelot_compat(None, "8A") == 0.0


def test_bpm_band_accepts_half_and_double_time():
    assert matching._bpm_score(126, (124, 126, 128)) == 1.0
    assert matching._bpm_score(63, (124, 126, 128)) == 1.0
    assert 0 < matching._bpm_score(132, (124, 126, 128)) < 1.0


def two_targets():
    a, b = unit([1, 0, 0, 0]), unit([0, 1, 0, 0])
    house = [TrackData(f"h{i}", artists=[("fisher", "Fisher")], bpm=125 + i % 2, camelot="5A",
                       tags={"house": 0.5}, genres={"Electronic---House": 0.4}, embedding=unit(a + 0.05 * i)) for i in range(5)]
    chill = [TrackData(f"c{i}", artists=[("bonobo", "Bonobo")], bpm=95 + i, camelot="2B",
                       tags={"chill": 0.5}, embedding=unit(b + 0.05 * i)) for i in range(5)]
    tracks = {t.id: t for t in house + chill}
    tracks["new"] = TrackData("new", artists=[("fisher", "Fisher")], bpm=126, camelot="6A", tags={"house": 0.4},
                              genres={"Electronic---House": 0.3}, embedding=unit(a + 0.1))
    return tracks, [build_profile(1, "groove", house), build_profile(2, "slow", chill)]


def test_rank_explains_and_prefers_matching_target():
    tracks, profiles = two_targets()
    engine = Engine(tracks, profiles, {**matching.DEFAULT_WEIGHTS, "temperature": 0.04})
    ranked = engine.rank("new")
    assert [r.name for r in ranked] == ["groove", "slow"]
    best = ranked[0]
    assert best.confidence >= 90 and set(best.components) >= {"clap", "artist", "bpm", "key", "tags", "genre"}
    text = " ".join(best.reasons)
    assert "Suono simile" in text and "Fisher" in text and "BPM 126" in text and "6A" in text and "house" in text
    assert engine.rank("missing") == []


def test_rejected_pairs_are_never_proposed_and_approvals_help():
    tracks, profiles = two_targets()
    engine = Engine(tracks, profiles, rejected={("new", 1)}, approvals={("fisher", 2): 3})
    ranked = engine.rank("new")
    assert [r.playlist_id for r in ranked] == [2]
    assert ranked[0].components["history"] == 1.0 and "approvato" in " ".join(ranked[0].reasons)
    assert {r.playlist_id for r in engine.rank("new", ignore_history=True)} == {1, 2}


def test_profile_override_replaces_learned_values():
    tracks, _ = two_targets()
    profile = build_profile(1, "x", [tracks["h0"], tracks["h1"], tracks["h2"]],
                            {"bpm_min": 170, "bpm_max": 176, "camelot": ["9A"], "tags": {"dnb": 1.0}})
    assert profile.bpm_band == (170.0, 173.0, 176.0) and set(profile.camelot) == {"9A"} and profile.tags["dnb"] == 1.0


def test_no_signal_gives_zero_confidence():
    engine = Engine({"x": TrackData("x")}, [build_profile(1, "empty", [])])
    ranked = engine.rank("x")
    assert ranked[0].confidence == 0 and ranked[0].reasons == ["Nessun segnale forte"]
    assert engine.score({}) == 0.0


def test_weights_file_overrides_defaults(tmp_path, monkeypatch):
    path = tmp_path / "w.json"
    path.write_text(json.dumps({"clap": 0.9, "temperature": 0.05}))
    monkeypatch.setattr(matching, "WEIGHTS_FILE", path)
    weights = matching.load_weights()
    assert weights["clap"] == 0.9 and weights["artist"] == matching.DEFAULT_WEIGHTS["artist"] and weights["temperature"] == 0.05
    monkeypatch.setattr(matching, "WEIGHTS_FILE", tmp_path / "missing.json")
    assert matching.load_weights() == matching.DEFAULT_WEIGHTS


def test_synthetic_leave_one_out_meets_gate():
    """Regression guard for the release gate (D023); the report lives in docs/eval/."""
    result = leave_one_out(synthetic_engine())
    assert result["n"] == 480 and result["targets"] == 12
    assert result["top1"] >= GATE["top1"] and result["top3"] >= GATE["top3"]
    hard = leave_one_out(synthetic_engine(HARD))
    assert hard["top1"] >= GATE["top1"] and hard["top3"] >= GATE["top3"]


def test_calibration_is_fitted_out_of_fold_and_not_worse_than_the_share():
    calib = calibrate(ranked_samples(synthetic_engine(), sample=20))
    assert calib["ece"] <= calib["ece_before"] + 0.02
    assert all(len(g["coef"]) == 5 for g in calib["model"]["groups"])


def test_artist_only_match_is_not_certain_and_more_evidence_raises_confidence():
    """The real-library bug: one Target sharing an artist, the others empty, read as 100%."""
    weights = matching.load_weights()
    artist_only = [TrackData("m1", artists=[("a", "A")]), TrackData("m2", artists=[("a", "A")]), TrackData("m3", artists=[("a", "A")])]
    empty = [TrackData(f"e{i}", artists=[(f"z{i}", "Z")]) for i in range(3)]
    tracks = {t.id: t for t in artist_only + empty}
    tracks["x"] = TrackData("x", artists=[("a", "A")])
    engine = Engine(tracks, [build_profile(1, "has-artist", artist_only), build_profile(2, "other", empty)], weights)
    thin = engine.rank("x")[0]
    # Never certain: the real calibration tops out at 95% (docs/eval/matching-real-2026-12-10.md); an artist that
    # lives in one Target only (a "Discografia" playlist) is right 86-100% of the time on the real library.
    assert thin.playlist_id == 1 and thin.share > 0.99 and thin.confidence < 95

    emb = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    rich = [TrackData(f"r{i}", artists=[("a", "A")], bpm=124, camelot="8A", tags={"house": 1.0}, genres={"House": 1.0},
                      embedding=emb) for i in range(4)]
    other = [TrackData(f"o{i}", artists=[(f"z{i}", "Z")], bpm=80, camelot="3B", tags={"ambient": 1.0}, genres={"Ambient": 1.0},
                       embedding=np.array([0.0, 1.0, 0.0], dtype=np.float32)) for i in range(4)]
    tracks = {t.id: t for t in rich + other}
    tracks["y"] = TrackData("y", artists=[("a", "A")], bpm=124, camelot="8A", tags={"house": 1.0}, genres={"House": 1.0}, embedding=emb)
    full = Engine(tracks, [build_profile(1, "rich", rich), build_profile(2, "other", other)], weights).rank("y")[0]
    assert full.playlist_id == 1 and full.coverage > thin.coverage and full.confidence > thin.confidence
    assert sum(r.confidence for r in engine.rank("x")) <= 101  # alternatives share the rest; empty Targets get 0


@pytest.fixture
def seeded_db(database):
    stamp = now()
    emb = {"g": unit([1, 0, 0]), "s": unit([0, 1, 0])}
    with database.session() as db:
        db.execute("INSERT INTO spotify_users(spotify_id, display_name, access_token, refresh_token, expires_at, scopes, created_at, updated_at)"
                   " VALUES ('u', 'U', 'a', 'r', ?, '', ?, ?)", (stamp, stamp, stamp))
        for pid, (name, role) in enumerate([("groove", "target"), ("slow", "target"), ("Inbox", "intake")], start=1):
            db.execute("INSERT INTO playlists(id, spotify_user_id, spotify_id, kind, name, role, profile_override, created_at, updated_at)"
                       " VALUES (?, 'u', ?, 'playlist', ?, ?, ?, ?, ?)",
                       (pid, f"p{pid}", name, role, json.dumps({"bpm_min": 120, "bpm_max": 130}) if pid == 1 else None, stamp, stamp))
        rows = [("g1", "g", 1), ("g2", "g", 1), ("g3", "g", 1), ("s1", "s", 2), ("s2", "s", 2), ("s3", "s", 2), ("new", "g", 3)]
        for pos, (tid, kind, pid) in enumerate(rows):
            artist = {"g": "Fisher", "s": "Bonobo"}[kind]
            db.execute("INSERT INTO tracks(id, title, artists, artists_json, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                       (tid, tid, artist, json.dumps([{"id": artist.lower(), "name": artist}]), stamp, stamp))
            db.execute("INSERT INTO playlist_items(playlist_id, position, track_id, added_at, last_seen_sync) VALUES (?,?,?,?,?)", (pid, pos, tid, stamp, stamp))
            db.execute("INSERT INTO track_audio_features(track_id, bpm, camelot_key, genres_json, analyzer_version, analyzed_at) VALUES (?,?,?,?,'test',?)",
                       (tid, 125.0 if kind == "g" else 95.0, "5A" if kind == "g" else "2B", json.dumps([{"label": "X---Y", "score": 0.5}]), stamp))
            db.execute("INSERT INTO track_tags(track_id, tag_name, category, confidence, model_source, created_at) VALUES (?,?,?,?,?,?)",
                       (tid, kind, "genre", 0.5, "test", stamp))
            db.execute("INSERT INTO track_embeddings VALUES (?,?,?,?,?)", (tid, matching.EMBEDDING_MODEL, 3, emb[kind].tobytes(), stamp))
        db.execute("INSERT INTO decisions(spotify_user_id, track_id, target_playlist_id, decision, decided_at) VALUES ('u','g1',1,'approved',?)", (stamp,))
        db.execute("INSERT INTO decisions(spotify_user_id, track_id, target_playlist_id, decision, decided_at) VALUES ('u','new',2,'rejected',?)", (stamp,))
    return database


def test_engine_loads_profiles_history_and_overrides_from_db(seeded_db):
    with seeded_db.session() as db:
        engine = Engine.load(db, "u")
    assert sorted(p.name for p in engine.targets) == ["groove", "slow"]
    groove = next(p for p in engine.targets if p.name == "groove")
    assert groove.bpm_band == (120.0, 125.0, 130.0) and engine.tracks["new"].embedding is not None
    assert engine.rejected == {("new", 2)} and engine.approvals[("fisher", 1)] == 1
    ranked = engine.rank("new")
    assert [r.name for r in ranked] == ["groove"] and ranked[0].components["history"] > 0


def test_alternatives_never_outrank_the_best_target():
    """Calibrated 6% for the best Target must not hand 94% to the runner-up (peaky softmax shares)."""
    weights = matching.load_weights()
    big = [TrackData(f"b{i}", artists=[("a", "A")]) for i in range(8)]
    small = [TrackData(f"s{i}", artists=[("a", "A") if i == 0 else (f"z{i}", "Z")]) for i in range(4)]
    tracks = {t.id: t for t in big + small}
    tracks["x"] = TrackData("x", artists=[("a", "A")])
    ranked = Engine(tracks, [build_profile(1, "big", big), build_profile(2, "small", small)], weights).rank("x")
    assert ranked[0].playlist_id == 1
    assert all(r.confidence <= ranked[0].confidence for r in ranked[1:])
    assert sum(r.confidence for r in ranked) <= 101


def test_leave_one_out_hides_the_track_from_every_target_and_accepts_any_owner():
    from backend.app.matching import held_out
    a = [TrackData(f"a{i}", artists=[("x", "X")]) for i in range(4)]
    b = [TrackData(f"b{i}", artists=[("y", "Y")]) for i in range(4)]
    dup = TrackData("dup", artists=[("y", "Y")])  # in both A and B; sounds like B
    tracks = {t.id: t for t in [*a, *b, dup]}
    engine = Engine(tracks, [build_profile(1, "A", [*a, dup]), build_profile(2, "B", [*b, dup])])
    seen = []
    original = engine.rank
    engine.rank = lambda track_id, profiles, **kw: seen.append((track_id, profiles)) or original(track_id, profiles, **kw)
    for profile, held, ranked, owners in held_out(engine):
        if held.id == "dup":
            assert owners == {1, 2}
            assert ranked[0].playlist_id == 2  # counted as a hit: B is one of its Targets
    for track_id, profiles in seen:
        assert all(track_id not in p.members for p in profiles)
    assert leave_one_out(engine)["top1"] == 1.0


def test_artist_specific_to_a_target_beats_one_drowned_in_a_big_target():
    focused = [TrackData(f"f{i}", artists=[("z", "Z")] if i < 8 else [("o", "O")]) for i in range(12)]
    big = [TrackData(f"b{i}", artists=[("z", "Z")] if i < 8 else [(f"x{i}", "X")]) for i in range(400)]
    tracks = {t.id: t for t in [*focused, *big]}
    tracks["new"] = TrackData("new", artists=[("z", "Z")])
    engine = Engine(tracks, [build_profile(1, "focused", focused), build_profile(2, "big", big)])
    ranked = engine.rank("new", engine.targets)
    assert ranked[0].playlist_id == 1
