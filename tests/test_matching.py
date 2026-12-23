"""Matching engine (D023): components, ranking, history, DB loading and the leave-one-out gate."""
from __future__ import annotations

import json

import numpy as np
import pytest

from backend.app import matching
from backend.app.db import now
from backend.app.matching import Engine, TrackData, build_profile, camelot_compat, leave_one_out
from backend.scripts.eval_matching import GATE, HARD, synthetic_engine
from backend.scripts.matching_pairs import BASELINE_WEIGHTS, affinity, build_pairs, macro_metrics, score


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
    engine = Engine(tracks, profiles)
    ranked = engine.rank("new")
    assert [r.name for r in ranked] == ["groove", "slow"]
    best = ranked[0]
    assert best.confidence >= 70 > 20 > ranked[1].confidence and best.audio
    assert set(best.components) >= set(matching.SIGNALS) - {"year"}
    text = " ".join(best.reasons)
    assert "Sounds like" in text and "Fisher" in text and "BPM 126" in text and "house" in text
    assert "6A" not in text  # the key adds nothing to the ranking, so it is not a reason
    assert engine.rank("missing") == []


def test_rejected_pairs_are_never_proposed_and_approvals_help():
    tracks, profiles = two_targets()
    engine = Engine(tracks, profiles, rejected={("new", 1)}, approvals={("fisher", 2): 3})
    ranked = engine.rank("new")
    assert [r.playlist_id for r in ranked] == [2]
    assert ranked[0].components["history"] == 1.0 and "approved" in " ".join(ranked[0].reasons)
    assert {r.playlist_id for r in engine.rank("new", ignore_history=True)} == {1, 2}


def test_profile_override_replaces_learned_values():
    tracks, _ = two_targets()
    profile = build_profile(1, "x", [tracks["h0"], tracks["h1"], tracks["h2"]],
                            {"bpm_min": 170, "bpm_max": 176, "camelot": ["9A"], "tags": {"dnb": 1.0}})
    assert profile.bpm_band == (170.0, 173.0, 176.0) and set(profile.camelot) == {"9A"} and profile.tags["dnb"] == 1.0


def test_no_signal_gives_zero_confidence():
    engine = Engine({"x": TrackData("x")}, [build_profile(1, "empty", [])])
    ranked = engine.rank("x")
    assert ranked[0].confidence == 0 and ranked[0].reasons == ["No strong signal"]
    assert engine.contributions({}) == {} and engine.admitted(ranked, minimum=0) == []


def test_synthetic_leave_one_out_meets_gate():
    """Regression guard for the release gate (D023); the report lives in docs/eval/."""
    result = leave_one_out(synthetic_engine())
    assert result["n"] == 480 and result["targets"] == 12
    assert result["top1"] >= GATE["top1"] and result["top3"] >= GATE["top3"]
    hard = leave_one_out(synthetic_engine(HARD))
    assert hard["top1"] >= GATE["top1"] and hard["top3"] >= GATE["top3"]


def test_ranking_does_not_fall_behind_the_previous_weights():
    """Regression guard for the ranking itself: per Target, against wrong Targets only (D049)."""
    weights = matching.load_weights()
    for engine, hit1 in ((synthetic_engine(), 0.80), (synthetic_engine(HARD), 0.70)):
        pairs = build_pairs(engine)
        fitted, before = (macro_metrics(a, pairs.y) for a in (affinity(pairs, weights), score(pairs, BASELINE_WEIGHTS)))
        assert fitted["hit1"] >= hit1 and fitted["macro_mrr"] >= before["macro_mrr"] - 0.02


def test_weights_say_where_they_come_from():
    weights = matching.load_weights()
    assert weights["version"] and weights["fitted_on"]["recordings"] > 1000
    assert tuple(weights["affinity"]) == matching.SIGNALS and all(w["coef"] > 0 for w in weights["affinity"].values())
    for curve in weights["curves"].values():
        assert min(curve["confidence"][1:]) > 0  # so the number shown always agrees with the order
    assert 0.5 < weights["ceiling"] < 1 and 0 < weights["admission"] < 1


def test_artist_only_match_is_not_certain_and_more_evidence_raises_confidence():
    """The real-library bug: one Target sharing an artist, the others empty, read as 100%."""
    artist_only = [TrackData(f"m{i}", artists=[("a", "A")]) for i in range(3)]
    other = [TrackData(f"e{i}", artists=[(f"z{i}", "Z")]) for i in range(3)]
    tracks = {t.id: t for t in artist_only + other}
    tracks["x"] = TrackData("x", artists=[("a", "A")])
    thin = Engine(tracks, [build_profile(1, "has-artist", artist_only), build_profile(2, "other", other)]).rank("x")[0]
    assert thin.playlist_id == 1 and not thin.audio and thin.confidence <= round(100 * matching.load_weights()["ceiling"])


def test_a_track_can_fit_several_targets_or_none():
    """Confidence is judged pair by pair: Targets do not share out 100 points (#4)."""
    a, b = unit([1, 0, 0]), unit([0, 1, 0])
    def crew(prefix, artist, sound):
        return [TrackData(f"{prefix}{i}", artists=[(artist, artist)], embedding=unit(sound + 0.02 * i)) for i in range(10)]
    groups = [crew("p", "x", a), crew("q", "x", a), *(crew(f"r{k}", f"y{k}", b) for k in range(6))]
    tracks = {t.id: t for g in groups for t in g}
    tracks["both"] = TrackData("both", artists=[("x", "x")], embedding=a)
    tracks["neither"] = TrackData("neither", artists=[("new", "new")], embedding=unit([0, 0, 1]))
    engine = Engine(tracks, [build_profile(i, f"T{i}", g) for i, g in enumerate(groups)])
    both, neither = engine.rank("both"), engine.rank("neither")
    assert {r.playlist_id for r in engine.admitted(both)} == {0, 1}
    assert both[0].confidence + both[1].confidence > 100 and both[2].confidence < 20
    assert len(engine.admitted(both, limit=1)) == 1 and engine.admitted(both, minimum=1.1) == []
    assert neither[0].confidence < both[1].confidence


def test_history_only_ever_helps():
    """A first approval used to enter the mean as 0.33 and pull a good match down (#7)."""
    tracks, profiles = two_targets()
    plain = Engine(tracks, profiles).rank("new")[0].affinity
    once = Engine(tracks, profiles, approvals={("fisher", 1): 1}).rank("new")[0].affinity
    often = Engine(tracks, profiles, approvals={("fisher", 1): 9}).rank("new")[0].affinity
    assert plain < once < often == pytest.approx(plain + matching.HISTORY_BONUS)


def test_year_counts_when_a_target_has_one_and_unknown_is_neutral():
    old = [TrackData(f"o{i}", artists=[(f"a{i}", "A")], year=1995 + i % 4) for i in range(20)]
    new = [TrackData(f"n{i}", artists=[(f"b{i}", "B")], year=2018 + i % 4) for i in range(20)]
    tracks = {t.id: t for t in old + new}
    tracks |= {"x": TrackData("x", artists=[("c", "C")], year=1996), "u": TrackData("u", artists=[("c", "C")])}
    engine = Engine(tracks, [build_profile(1, "nineties", old), build_profile(2, "recent", new)])
    ranked = engine.rank("x")
    assert ranked[0].name == "nineties" and any("1996" in r for r in ranked[0].reasons)
    unknown = engine.rank("u")
    assert "year" not in unknown[0].components and unknown[0].affinity == pytest.approx(unknown[1].affinity)


def test_a_declared_tempo_band_replaces_the_learned_one():
    tracks, _ = two_targets()
    house = [tracks[f"h{i}"] for i in range(5)]
    slow = build_profile(1, "slow", house, {"bpm_min": 80, "bpm_max": 90})
    fast = build_profile(1, "fast", house, {"bpm_min": 120, "bpm_max": 130})
    engine = Engine(tracks, [])
    assert engine.components(tracks["new"], slow)["tempo"] < 0 < engine.components(tracks["new"], fast)["tempo"]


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
    big = [TrackData(f"b{i}", artists=[("a", "A")]) for i in range(8)]
    small = [TrackData(f"s{i}", artists=[("a", "A") if i == 0 else (f"z{i}", "Z")]) for i in range(4)]
    tracks = {t.id: t for t in big + small}
    tracks["x"] = TrackData("x", artists=[("a", "A")])
    ranked = Engine(tracks, [build_profile(1, "big", big), build_profile(2, "small", small)]).rank("x")
    assert ranked[0].playlist_id == 1
    assert all(r.confidence <= ranked[0].confidence for r in ranked[1:])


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


def test_matches_endpoint_explains_every_target(logged_in, fake, database):
    from tests.fakes.spotify import make_track
    fake.add_playlist("p1", "First", [make_track("a", artists=["Lead"]), make_track("b", artists=["Lead"])])
    fake.add_playlist("p2", "Second", [make_track("c", artists=["Else"])])
    fake.add_saved(make_track("x", artists=["Lead"]))
    assert logged_in.post("/api/sync").status_code == 200
    with database.session() as db:
        db.execute("UPDATE playlists SET role='target' WHERE spotify_id IN ('p1', 'p2')")
    body = logged_in.get("/api/tracks/x/matches").json()
    assert body["model"] and [m["name"] for m in body["matches"]] == ["First", "Second"]
    best = body["matches"][0]
    assert best["evidence"] == "metadata" and not best["member"] and best["contributions"]["artist_share"] > 0
    assert best["affinity"] == pytest.approx(sum(best["contributions"].values()), abs=0.01)
    assert logged_in.get("/api/tracks/nope/matches").status_code == 404
