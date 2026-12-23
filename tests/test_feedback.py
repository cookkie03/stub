"""Feedback on tracks, tags and track-Target pairs (#17, D052)."""
from __future__ import annotations

import sqlite3

import numpy as np
import pytest

from backend.app import feedback, proposals
from backend.app.feedback import Given
from backend.app.matching import Engine, TrackData, build_profile
from backend.scripts.eval_feedback import agreement, simulate
from backend.scripts.eval_matching import HARD, synthetic_engine
from tests.fakes.spotify import make_track
from tests.test_matching import two_targets


def ranked(said: dict, track="new"):
    tracks, profiles = two_targets()
    return Engine(tracks, profiles, said=said).rank(track)


def test_unrated_is_not_a_judgement():
    plain = ranked({})
    assert [r.said for r in plain] == [None, None]
    assert [(r.playlist_id, r.affinity) for r in ranked({("other", 1): "no"})] == [(r.playlist_id, r.affinity) for r in plain]


def test_what_the_user_says_of_a_pair_is_followed_and_explained():
    yes = ranked({("new", 2): "yes"})
    assert (yes[0].playlist_id, yes[0].confidence, yes[0].reasons[0]) == (2, 100, "You said it fits here")
    assert (yes[1].confidence, yes[1].affinity) == (ranked({})[0].confidence, ranked({})[0].affinity)  # the other Target is judged as before
    no = ranked({("new", 1): "no"})
    assert [r.playlist_id for r in no] == [2, 1]
    assert (no[1].confidence, no[1].score, no[1].reasons) == (0, 0.0, ["You said it does not fit here"])


def test_unsure_only_takes_a_little_away():
    plain, unsure = ranked({})[0], ranked({("new", 1): "unsure"})[0]
    assert unsure.playlist_id == 1 and unsure.affinity == plain.affinity - 1 and unsure.confidence <= plain.confidence


def test_admission_follows_the_user():
    tracks, profiles = two_targets()
    engine = Engine(tracks, profiles, said={("new", 1): "no", ("new", 2): "yes"})
    assert [r.playlist_id for r in engine.admitted(engine.rank("new"))] == [2]


def test_fit_teaches_the_profile_one_track_at_a_time():
    tracks, (groove, slow) = two_targets()
    members = [tracks[m] for m in groove.members]
    tracks["new"].isrc = tracks["c0"].isrc = "SAME"  # one recording under two ids is taught once
    taught = Given(fits={("SAME", 1): "yes", ("h0", 1): "no", ("h1", 1): "unsure", ("c1", 2): "yes"}).teach(1, members, tracks)
    assert len(taught) == 5 and "h0" not in {t.id for t in taught} and {t.recording for t in taught} >= {"SAME", "h1"}


def test_tag_verdicts_correct_the_analysis():
    tracks, profiles = two_targets()
    Given(tags={"new": {"house": "wrong", "chill": "right"}}).correct_tags(tracks)
    assert tracks["new"].tags == {"chill": 1.0}
    assert Engine(tracks, profiles).rank("new")[1].components["tags"] == pytest.approx(1.0)


def test_variety_is_low_in_the_middle_and_high_outside():
    rng = np.random.default_rng(0)
    tracks, _ = two_targets()
    base = tracks["h0"].embedding
    crowd = [TrackData(f"m{i}", embedding=(v := base + rng.normal(0, .2, 4).astype("<f4")) / np.linalg.norm(v)) for i in range(40)]
    pool = {t.id: t for t in crowd} | {"in": TrackData("in", embedding=base), "out": tracks["c0"]}
    profile = build_profile(1, "t", crowd)
    engine = Engine(pool, [profile])
    assert engine.variety("in", profile) < 0.5 < engine.variety("out", profile) == 1.0
    assert engine.variety("nope", profile) is None


def test_feedback_improves_the_hard_synthetic_library_and_noise_does_not_break_it():
    arms = simulate(synthetic_engine(HARD), 300)["arms"]
    assert arms["all judged"]["mrr"] >= arms["no feedback"]["mrr"]
    assert arms["1 judged"]["first_changed"] <= 0.02
    assert arms["all judged, 15% of answers wrong"]["mrr"] >= arms["no feedback"]["mrr"] - 0.02


def test_agreement_compares_answers_with_the_ranking_that_ignored_them():
    tracks, profiles = two_targets()
    result = agreement(Engine(tracks, profiles), {("new", 1): "yes", ("new", 2): "no", ("gone", 1): "yes"})
    assert result["yes_scored_above_no"] == 1.0 and result["answers"]["yes"] == {"n": 1, "median_place": 1.0, "mean_confidence": 83.0}
    assert agreement(Engine(tracks, profiles), {})["yes_scored_above_no"] is None


# ----- storage and API ------------------------------------------------------

@pytest.fixture
def library(logged_in, fake, database, monkeypatch):
    monkeypatch.setattr(proposals, "regenerate_soon", lambda *a: None)
    fake.add_playlist("p1", "First", [make_track("a", artists=["X"]), make_track("b", artists=["X"]), make_track("c", artists=["X"])])
    fake.add_playlist("p2", "Second", [make_track("d", artists=["Y"]), make_track("e", artists=["Y"])])
    fake.add_playlist("p3", "Waiting", [make_track("x", artists=["X"], isrc="TWIN"), make_track("x2", artists=["X"], isrc="TWIN")])
    assert logged_in.post("/api/sync").status_code == 200
    with database.session() as db:
        db.execute("UPDATE playlists SET role='target' WHERE spotify_id IN ('p1', 'p2')")
        db.execute("INSERT OR IGNORE INTO tags(tag_name, category, source) VALUES ('dreamy', 'mood', 'preset')")
        return dict(db.execute("SELECT spotify_id, id FROM playlists").fetchall())


def say(client, track="x", **body):
    return client.post(f"/api/tracks/{track}/feedback", json=body)


def current(client, track="x"):
    return {(f["kind"], f["subject"], f["playlist"]): f["value"] for f in client.get(f"/api/tracks/{track}/feedback").json()["current"]}


def test_state_changes_and_history_stays(logged_in, library, database):
    assert current(logged_in) == {}
    for value in ("like", "like", "dislike", None):
        assert say(logged_in, kind="liking", value=value).status_code == 200
    assert current(logged_in) == {}  # withdrawn: not rated again, which is not neutral
    history = logged_in.get("/api/tracks/x/feedback").json()["history"]
    assert [h["value"] for h in history] == [None, "dislike", "like"]  # repeating adds nothing
    assert history[0]["context"]["rules"] == feedback.VERSION and history[0]["origin"] == "library"
    with database.session() as db:
        for sql in ("UPDATE feedback_events SET value='like'", "DELETE FROM feedback_events"):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                db.execute(sql)


def test_taste_and_fit_are_separate_and_follow_the_recording(logged_in, library):
    first, second = library["p1"], library["p2"]
    say(logged_in, kind="liking", value="like")
    before = logged_in.get("/api/tracks/x/matches").json()
    assert before["preference"] == {"liking": "like", "familiarity": None}
    assert [m["name"] for m in before["matches"]] == ["First", "Second"]
    assert all(m["before"]["confidence"] == m["confidence"] for m in before["matches"])  # taste moves nothing
    say(logged_in, kind="fit", value="no", playlist_id=first)
    say(logged_in, kind="fit", value="yes", playlist_id=second)
    after = logged_in.get("/api/tracks/x2/matches").json()  # the same recording under another id
    assert [(m["name"], m["said"], m["before"]["place"]) for m in after["matches"]] == [("Second", "yes", 2), ("First", "no", 1)]
    assert after["feedback_used"] == {"fits": 2, "tags": 0} and "sound_nearest" in after["matches"][0]["missing"]
    assert current(logged_in, "x2")["liking", "", None] == "like"
    assert not any(m["member"] for m in after["matches"])


def test_what_if_saves_nothing(logged_in, library):
    body = {"statements": [{"kind": "fit", "value": "no", "playlist_id": library["p1"]}]}
    result = logged_in.post("/api/tracks/x/matches/what-if", json=body).json()["matches"]
    assert [m["name"] for m in result] == ["Second", "First"] and result[1]["before"]["place"] == 1
    assert current(logged_in) == {}
    body["statements"][0] = {"kind": "liking", "value": "like"}
    assert logged_in.post("/api/tracks/x/matches/what-if", json=body).status_code == 422


@pytest.mark.parametrize("body, status", [
    ({"kind": "stars", "value": "5"}, 422), ({"kind": "liking", "value": "yes"}, 422), ({"kind": "fit", "value": "yes"}, 422),
    ({"kind": "liking", "value": "like", "playlist_id": 1}, 422), ({"kind": "fit", "value": "yes", "playlist_id": 9999}, 404),
    ({"kind": "tag", "value": "wrong", "subject": "nope"}, 422), ({"kind": "reason", "value": "for", "subject": "nope", "playlist_id": 1}, 422),
    ({"kind": "note", "value": "x" * 1001}, 422), ({"kind": "tag", "value": "wrong", "subject": "Dreamy"}, 200),
])
def test_statements_are_checked(logged_in, library, body, status):
    if body.get("playlist_id") == 1:
        body = {**body, "playlist_id": library["p1"]}
    assert say(logged_in, **body).status_code == status


def test_switch_turns_feedback_off_without_losing_it(logged_in, library):
    say(logged_in, kind="fit", value="no", playlist_id=library["p1"])
    say(logged_in, kind="reason", value="against", subject="tempo", playlist_id=library["p1"])
    assert logged_in.put("/api/feedback/use", json={"use": False}).json()["use"] is False
    assert logged_in.get("/api/tracks/x/matches").json()["matches"][0]["name"] == "First"
    body = logged_in.get("/api/feedback").json()
    assert body["use"] is False and body["counts"] == {"fit": 1, "reason": 1}
    assert body["targets"][0] | {"playlist_id": 0} == {"playlist_id": 0, "name": "First", "yes": 0, "unsure": 0, "no": 1,
                                                      "reasons": [{"reason": "Tempo", "value": "against", "count": 1}]}
    assert len(logged_in.get("/api/feedback/export").json()["events"]) == 2


def test_feedback_writes_nothing_to_spotify_or_to_decisions(logged_in, library, fake, database):
    before = {k: fake.playlist_track_ids(k) for k in ("p1", "p2", "p3")}
    say(logged_in, kind="fit", value="yes", playlist_id=library["p2"])
    assert {k: fake.playlist_track_ids(k) for k in before} == before
    with database.session() as db:
        assert db.execute("SELECT COUNT(*) FROM decisions").fetchone()[0] == 0
