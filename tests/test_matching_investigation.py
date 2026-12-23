"""What #7 established about the matching engine, pinned: edge cases, leakage, and the evaluation tools."""
from __future__ import annotations

import csv
import json

import numpy as np
import pytest

from backend.app import matching
from backend.app.db import now
from backend.app.matching import Engine, TrackData, build_profile, held_out
from backend.scripts import matching_pairs as mp
from backend.scripts import mood_annotation as ann
from backend.scripts.eval_matching import synthetic_engine


def unit(*v):
    v = np.asarray(v, dtype="<f4")
    return v / np.linalg.norm(v)


def test_empty_and_tiny_targets_rank_without_inventing_evidence():
    seed = [TrackData(f"m{i}", artists=[("a", "A")], bpm=124, camelot="8A", embedding=unit(1, 0.01 * i)) for i in range(4)]
    track = TrackData("x", artists=[("a", "A")], bpm=124, camelot="8A", embedding=unit(1, 0))
    tracks = {t.id: t for t in [*seed, track]}
    engine = Engine(tracks, [build_profile(1, "empty", []), build_profile(2, "one", seed[:1]), build_profile(3, "four", seed)])
    ranked = {r.name: r for r in engine.rank("x")}
    assert ranked["empty"].score == 0 and ranked["empty"].confidence == 0 and ranked["empty"].components == {}
    assert "clap" not in ranked["one"].components and "bpm" not in ranked["one"].components  # sound needs 2 members, the band 3
    assert set(ranked["four"].components) >= {"clap", "bpm", "artist", "key", "sound_nearest", "tempo"}


def test_a_target_is_compared_by_its_centroid_and_by_its_nearest_members():
    """A two-sided Target keeps matching on its nearest members even though its centroid sits between the two sides."""
    sides = [TrackData(f"l{i}", embedding=unit(1, 0.01 * i)) for i in range(6)] + [TrackData(f"r{i}", embedding=unit(0.01 * i, 1)) for i in range(6)]
    track = TrackData("x", embedding=unit(1, 0))
    profile = build_profile(1, "mixed", sides)
    comp = Engine({"x": track}, [profile]).components(track, profile)
    centroid = float(profile.centroid @ track.embedding)
    assert centroid < 0.75 < comp["clap"] < 1.0


def test_a_twin_of_the_held_out_track_is_hidden_too():
    a = [TrackData(f"a{i}", artists=[("x", "X")]) for i in range(4)]
    album, single = TrackData("album", isrc="ITX", artists=[("y", "Y")]), TrackData("single", isrc="ITX", artists=[("y", "Y")])
    tracks = {t.id: t for t in [*a, album, single]}
    engine = Engine(tracks, [build_profile(1, "A", [*a, album]), build_profile(2, "B", [*a, single])])
    seen = {}
    original = engine.rank
    engine.rank = lambda track_id, profiles, **kw: seen.setdefault(track_id, profiles) and original(track_id, profiles, **kw)
    owners = {held.id: o for _, held, _, o in held_out(engine)}
    assert owners["album"] == {1, 2}
    assert not any({"album", "single"} & set(p.members) for p in seen["album"])
    list(held_out(engine, hide_twins=False))  # still available, to measure the leak


def test_pair_table_scores_like_the_engine():
    engine = synthetic_engine()
    pairs = mp.build_pairs(engine, sample=5)
    weights = matching.load_weights()
    scores = mp.affinity(pairs, weights)
    track = next(t for t in engine.tracks.values() if t.recording == pairs.recordings[0])
    owner = int(np.flatnonzero(pairs.y[0])[0])
    for i, profile in enumerate(engine.targets):
        if i != owner:
            assert scores[0, i] == pytest.approx(sum(engine.contributions(engine.components(track, profile)).values()), abs=1e-4)
    assert mp.macro_metrics(scores, pairs.y)["hit3"] >= 0.8
    assert pairs.labels[int(pairs.sizes.argmax())] == "T01"


def test_a_target_that_holds_everything_is_a_free_hit_only_for_the_plain_metric():
    y = np.array([[1, 1, 0], [1, 0, 1], [1, 1, 0]], dtype=bool)  # Target 0 owns every recording
    always_first = np.array([[9.0, 1, 2]] * 3)
    assert mp.ranking_metrics(always_first, y)["top1"] == 1.0
    assert mp.macro_metrics(always_first, y)["hit1"] == pytest.approx((1 + 0 + 1) / 3)
    lo, hi = mp.bootstrap_delta(always_first, y.astype(float), y, rounds=50)
    assert 0 <= lo <= hi


@pytest.fixture
def library(database):
    stamp = now()
    with database.session() as db:
        for i in range(24):
            genre = "Rock---Punk" if i < 4 else "Electronic---House"
            db.execute("INSERT INTO tracks(id, title, artists, created_at, updated_at) VALUES (?,?,?,?,?)", (f"t{i}", f"Song {i}", "Someone", stamp, stamp))
            db.execute("INSERT INTO track_audio_features(track_id, genres_json, moods_json, analyzer_version, analyzed_at) VALUES (?,?,?,'v',?)",
                       (f"t{i}", json.dumps([{"label": genre, "score": 0.5}]), json.dumps({"happy": 0.9 if i % 2 else 0.1}), stamp))
            if i % 3 == 0:
                db.execute("INSERT INTO track_tags(track_id, tag_name, category, confidence, model_source, created_at) VALUES (?, 'dark', 'mood', 0.5, 'clap_zero_shot', ?)", (f"t{i}", stamp))
    return database


def test_annotation_sheet_is_blind_balanced_and_stays_out_of_the_repository(library, tmp_path):
    db = ann.connect(str(library.path))
    rows = ann.sample(db, 8)
    assert len(rows) == 8 and sum(r["track_id"] in {"t0", "t1", "t2", "t3"} for r in rows) == 4  # half rock, though it is 1 in 6
    assert rows == ann.sample(db, 8)  # two people get the same tracks
    ann.write_sheet(rows, tmp_path / "me.csv")
    header = (tmp_path / "me.csv").read_text().splitlines()[0]
    assert "confidence" not in header and "dark" in header and "happy" in header
    with pytest.raises(SystemExit, match="outside the repository"):
        ann.write_sheet(rows, ann.ROOT / "docs" / "me.csv")


def test_annotation_scores_against_people_and_keeps_blanks_unjudged(library, tmp_path):
    def sheet(name, happy):
        with (tmp_path / name).open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["track_id", "happy", "dark"])
            writer.writerows([f"t{i}", happy(i), ""] for i in range(24))
        return ann.read_sheet(tmp_path / name)

    db = ann.connect(str(library.path))
    mine, yours = sheet("a.csv", lambda i: i % 2), sheet("b.csv", lambda i: i % 2 if i < 20 else 1 - i % 2)
    alone = ann.evaluate(db, [mine])
    assert alone["moods"]["effnet:happy"] == {"judged": 24, "people_said_yes": 12, "tagged": 12, "precision": 1.0, "recall": 1.0, "f1": 1.0, "auc": 1.0}
    assert alone["moods"]["clap:dark"] == {"judged": 0, "result": "too few judgements"}
    both = ann.evaluate(db, [mine, yours])
    assert both["ties_left_out"] == 4 and both["agreement"][0] == {"shared": 24, "kappa": pytest.approx(0.667, abs=0.001)}
    (tmp_path / "bad.csv").write_text("track_id,happy\nt1,yes\n")
    with pytest.raises(SystemExit, match="use 1, 0"):
        ann.read_sheet(tmp_path / "bad.csv")
