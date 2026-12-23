"""Sets (D058): choosing, ordering, versions, and writing a playlist to Spotify without ever making two."""
from __future__ import annotations

import json
import sqlite3

import numpy as np
import pytest

from backend.app import sets, sets_engine, sets_text
from backend.app.db import Database, migrations
from backend.app.matching import EMBEDDING_MODEL
from tests.fakes.spotify import make_track

DIM = 8
BRIEF = {"minutes": 40, "shape": "free", "per_artist": 20}


def analyze(database, track_id: str, group: int, n: int, *, tags=()) -> None:
    """Tracks of a group sound alike; tempo, key and loudness vary with n."""
    rng = np.random.default_rng(group * 1000 + n)
    sound = np.eye(DIM)[group] * 2 + rng.standard_normal(DIM) * 0.6
    sound = (sound / np.linalg.norm(sound)).astype("<f4")
    with database.session() as db:
        db.execute("""INSERT INTO track_audio_features(track_id, bpm, camelot_key, key_strength, loudness_lufs, genres_json, moods_json,
            analyzer_version, analyzed_at) VALUES (?, ?, ?, 0.7, ?, ?, ?, 'test', '2026-01-01')""",
                   (track_id, 118 + n % 12, f"{1 + n % 12}{'AB'[n % 2]}", -14 + n % 9, json.dumps([{"label": f"g{group}", "score": 0.8}]),
                    json.dumps({"aggressive": (n % 7) / 7, "party": (n % 5) / 5, "relaxed": 1 - (n % 7) / 7})))
        db.execute("INSERT INTO track_embeddings VALUES (?, ?, ?, ?, 'x')", (track_id, EMBEDDING_MODEL, DIM, sound.tobytes()))
        for tag, category in tags:
            db.execute("""INSERT INTO track_tags(track_id, tag_name, category, confidence, model_source, created_at)
                VALUES (?, ?, ?, 0.8, 'clap_zero_shot', 'x')""", (track_id, tag, category))


class World:
    def __init__(self, client, fake, database):
        self.client, self.fake, self.database = client, fake, database
        for g, name in enumerate(("Harbour", "Lantern", "Orchard")):
            fake.add_playlist(f"p{g}", name, [make_track(f"g{g}n{n:02d}", f"Song {g}-{n}", [f"Artist {g}-{n % 15}"]) for n in range(40)])
        fake.add_playlist("raw", "Unheard", [make_track("quiet", "Quiet", ["Nobody"])])
        assert client.post("/api/sync").status_code == 200
        for g in range(3):
            for n in range(40):
                analyze(database, f"g{g}n{n:02d}", g, n, tags=[(("house", "techno", "ambient")[g], "genre"), (("dark", "warm")[n % 2], "mood")])
        self.ids = {p["name"]: p["id"] for p in client.get("/api/playlists").json()["playlists"]}

    def brief(self, *names, **more):
        return {**BRIEF, "targets": [self.ids[n] for n in names], **more}

    def build(self, *names, name="Evening walk", **more):
        r = self.client.post("/api/sets", json={"name": name, "brief": self.brief(*(names or ("Harbour",)), **more)})
        assert r.status_code == 200, r.text
        return r.json()

    def edit(self, s, items, **more):
        return self.client.patch(f"/api/sets/{s['id']}/versions/{s['version']['number']}",
                                 json={"revision": s["revision"], "items": items, **more})

    def rebuild(self, s, **more):
        return self.client.post(f"/api/sets/{s['id']}/versions", json={"revision": s["revision"], "base": s["version"]["number"], **more})

    def send(self, s, name="Evening walk", **more):
        return self.client.post(f"/api/sets/{s['id']}/create", json={"version": s["version"]["number"], "hash": s["version"]["hash"], "name": name, **more})

    def made(self):
        return [p for p in self.fake.playlists.values() if p.id.startswith("pl-")]


@pytest.fixture
def world(logged_in, fake, database):
    return World(logged_in, fake, database)


def ids(s):
    return [i["track_id"] for i in s["version"]["items"]]


def items(s):
    return [{"track_id": i["track_id"], "pinned": i["pinned"]} for i in s["version"]["items"]]


# ----- choosing and ordering ----------------------------------------------------------------------------------------------

def test_a_set_follows_its_target_and_explains_its_joins(world):
    s = world.build("Lantern")
    assert len(ids(s)) == 12 and len(set(ids(s))) == 12           # 40 minutes of 200 s tracks
    assert all(t.startswith("g1") for t in ids(s))
    assert len(s["version"]["joins"]) == 11
    assert {"tempo", "key", "sound", "mood", "genre", "raw", "verdict"} <= s["version"]["joins"][0].keys()
    assert world.fake.writes == []                                # building never touches Spotify


def test_with_two_targets_a_track_suits_one_of_them(world):
    groups = {t[:2] for t in ids(world.build("Harbour", "Orchard", minutes=100))}
    assert groups == {"g0", "g2"}


def test_limits_are_hard_and_counted(world):
    brief = world.brief("Harbour", want=["house", "dark"], avoid=["warm"], bpm_min=120, bpm_max=126, per_artist=1, out_artists=["artist 0-4"])
    count = world.client.post("/api/sets/count", json=brief).json()
    s = world.build("Harbour", **{k: v for k, v in brief.items() if k != "targets"})
    assert count["library"] == 121 and count["fits"] == len(ids(s))
    assert {r["key"] for r in count["removed"]} >= {"bpm", "want"}
    artists = [i["artists"] for i in s["version"]["items"]]
    assert len(set(artists)) == len(artists) and "Artist 0-4" not in artists
    assert all(120 <= i["bpm"] <= 126 for i in s["version"]["items"])
    assert all(int(t[3:]) % 2 == 0 and t.startswith("g0") for t in ids(s))


def test_only_from_the_chosen_playlists_and_unheard_tracks_never(world):
    s = world.build("Harbour", "Unheard", only=True, minutes=300)
    assert set(ids(s)) == {f"g0n{n:02d}" for n in range(40)}


def test_same_recording_once(world, database):
    with database.session() as db:
        db.execute("UPDATE tracks SET isrc='SAME' WHERE id IN ('g0n01', 'g0n02', 'g0n03')")
    s = world.build("Harbour", only=True, minutes=300)
    assert len({"g0n01", "g0n02", "g0n03"} & set(ids(s))) == 1


def test_a_tag_the_user_called_wrong_stops_counting(world, database):
    from backend.app import feedback
    with database.session() as db:
        feedback.add(db, "user-1", "g0n00", "tag", "wrong", subject="house", origin="library")
    assert "g0n00" not in ids(world.build("Harbour", want=["house"], minutes=300))


def test_nothing_to_go_by_or_too_few_tracks(world):
    post = lambda b: world.client.post("/api/sets", json={"brief": b})  # noqa: E731
    assert post(BRIEF).status_code == 400
    r = post(world.brief("Harbour", bpm_min=300))
    assert r.status_code == 409 and "Loosen" in r.json()["detail"]
    assert world.client.get("/api/sets").json()["sets"] == []


def _synthetic(n, seed=0):
    rng = np.random.default_rng(seed)
    e = rng.standard_normal((n, 16)).astype(np.float32)
    e /= np.linalg.norm(e, axis=1, keepdims=True)
    return sets_engine.Library([f"t{i}" for i in range(n)], ["T"] * n, ["A"] * n, [(f"a{i % (n // 3 + 1)}",) for i in range(n)], [f"r{i}" for i in range(n)],
                               np.full(n, 240_000.0), rng.normal(122, 6, n), rng.integers(1, 13, n), rng.random(n) < 0.6, np.full(n, 0.9),
                               rng.permutation(n) / (n - 1), np.eye(n, 5, dtype=np.float32), e, np.ones(n, bool), [{} for _ in range(n)], (-0.4, 0.6))


def _brief(**more):
    return sets.Brief(**{"minutes": 100, "targets": [1], **more}).model_dump()


def test_same_seed_same_set_and_pins_never_move():
    lib = _synthetic(300)
    off = np.arange(300) / 299
    pins = [(0, 200), (7, 150), (24, 3)]
    a = sets_engine.build(lib, _brief(), lib.heard, off, 5, pins)
    b = sets_engine.build(lib, _brief(), lib.heard, off, 5, pins)
    assert a.order == b.order and len(a.order) == 25 == len(set(a.order))
    assert [a.order[p] for p, _ in pins] == [200, 150, 3]
    short = sets_engine.build(lib, _brief(minutes=20), lib.heard, off, 5, pins)  # shorter: pins keep their order
    assert [t for t in short.order if t in (200, 150, 3)] == [200, 150, 3] and short.order[-1] == 3
    every = [(i, i + 40) for i in range(25)]
    assert sets_engine.build(lib, _brief(), lib.heard, off, 5, every).order == [t for _, t in every]


def test_search_beats_greedy_and_stays_near_the_best_order():
    lib, gaps, greedy = _synthetic(120), [], []
    for k in range(4):
        pool = np.random.default_rng(k).choice(120, 8, replace=False).tolist()
        problem = sets_engine.Problem(lib, pool, 8, _brief(), np.zeros(8))
        from itertools import permutations
        best = problem.cost(np.array(list(permutations(range(8))))).min()
        gaps.append(float(problem.cost(sets_engine.search(problem, k)[None])[0]) / best - 1)
        greedy.append(float(problem.cost(problem.greedy()[None])[0]) / best - 1)
    assert np.mean(gaps) < 0.03 and np.mean(gaps) < np.mean(greedy)


def test_the_shape_is_followed():
    lib = _synthetic(200)
    built = sets_engine.build(lib, _brief(shape="warm", joins="loose"), lib.heard, np.zeros(200), 1, [])
    assert np.corrcoef(lib.intensity[built.order], np.arange(len(built.order)))[0, 1] > 0.6


def test_unknown_parts_cost_half():
    lib = _synthetic(4)
    lib.bpm[0], lib.key[0], lib.embedding[0], lib.genre[0], lib.heard[0] = np.nan, 0, 0, 0, False
    p = sets_engine.parts(lib, [0], [1])
    assert {float(p[k][0, 0]) for k in sets_engine.SIGNALS} == {0.5}


# ----- the sentence -------------------------------------------------------------------------------------------------------

@pytest.fixture
def reader(monkeypatch):
    kept = {}
    monkeypatch.setattr(sets_text, "_state", {})
    monkeypatch.setattr(sets_text, "available", lambda: True)
    monkeypatch.setattr(sets_text, "is_kept", lambda text: text in kept)
    monkeypatch.setattr(sets_text, "read", lambda text: kept.setdefault(text, np.eye(DIM, dtype=np.float32)[2]))
    return kept


def test_a_sentence_ranks_and_never_excludes(world, reader):
    text = "Slow   rain on leaves"
    r = world.client.post("/api/sets", json={"brief": {**BRIEF, "sentence": text}})
    assert r.status_code == 409 and "not been read" in r.json()["detail"]
    for _ in range(100):
        answer = world.client.post("/api/sets/sentence", json={"text": text}).json()
        if answer["status"] == "ready":
            break
    assert answer["text"] == "Slow rain on leaves" and all(t["track_id"].startswith("g2") for t in answer["closest"])
    s = world.client.post("/api/sets", json={"brief": {**BRIEF, "sentence": text}}).json()
    assert all(t.startswith("g2") for t in ids(s))
    plain, said = (world.client.post("/api/sets/count", json={**BRIEF, "sentence": x}).json()["fits"] for x in ("", text))
    assert plain == said == 120
    assert world.client.get("/api/sets").json()["sentences"] == ["Slow rain on leaves"]


def test_a_sentence_that_cannot_be_read_says_so(world, reader, monkeypatch):
    def broken(text):
        raise RuntimeError("out of memory")
    monkeypatch.setattr(sets_text, "read", broken)
    sets_text._run("x y")
    assert sets_text.status("x y") == "failed"
    ask = {"text": "x y", "start": False}                          # waiting for the answer must not start it over
    assert world.client.post("/api/sets/sentence", json=ask).json()["status"] == "failed"
    monkeypatch.setattr(sets_text, "available", lambda: False)
    monkeypatch.setattr(sets_text, "_state", {})
    assert world.client.post("/api/sets/sentence", json={"text": "x y"}).json()["status"] == "unavailable"


# ----- versions and edits -------------------------------------------------------------------------------------------------

def test_edits_pins_and_rebuild(world):
    s = world.build("Harbour")
    order = items(s)
    order[0], order[3] = order[3], order[0]
    order[3]["pinned"] = True
    s2 = world.edit(s, order).json()
    assert ids(s2) == [i["track_id"] for i in order] and s2["version"]["number"] == 1
    assert world.edit(s, order).status_code == 409                 # an old window
    s3 = world.rebuild(s2).json()
    assert s3["version"]["number"] == 2 and ids(s3)[3] == order[3]["track_id"] and s3["version"]["items"][3]["pinned"]
    old = world.client.get(f"/api/sets/{s['id']}?version=1").json()
    assert ids(old) == ids(s2) and not old["version"]["latest"]
    back = world.client.post(f"/api/sets/{s['id']}/versions", json={"revision": s3["revision"], "base": 1, "mode": "restore"}).json()
    assert back["version"]["number"] == 3 and ids(back) == ids(s2)


def test_editing_an_older_version_makes_a_new_one(world):
    s = world.build("Harbour")
    s2 = world.rebuild(s).json()
    old = world.client.get(f"/api/sets/{s['id']}?version=1").json()
    s3 = world.edit(old, list(reversed(items(old)))).json()
    assert s3["version"]["number"] == 3 and ids(world.client.get(f"/api/sets/{s['id']}?version=1").json()) == ids(old)
    assert ids(world.client.get(f"/api/sets/{s['id']}?version=2").json()) == ids(s2)


def test_a_track_taken_out_stays_out(world):
    s = world.build("Harbour")
    gone = ids(s)[2]
    s = world.edit(s, [i for i in items(s) if i["track_id"] != gone], leave_out=[gone]).json()
    assert s["version"]["brief"]["out_tracks"] == [gone]
    assert gone not in ids(world.rebuild(s).json())


def test_options_fit_the_place(world):
    s = world.build("Harbour")
    url = f"/api/sets/{s['id']}/versions/1/options"
    for kind, sides in (("instead", 2), ("between", 2)):
        found = world.client.get(url, params={"at": 4, "kind": kind}).json()["options"]
        assert found and not {o["track_id"] for o in found} & set(ids(s)) and len(found[0]["joins"]) == sides
    new = items(s)
    new.insert(5, {"track_id": found[0]["track_id"], "pinned": False})
    assert world.edit(s, new).json()["version"]["items"][5]["how"] == "added"
    assert world.client.get(url, params={"at": 99}).status_code == 404


def test_bad_edits_are_refused(world):
    s = world.build("Harbour")
    assert world.edit(s, items(s) + items(s)[:1]).status_code == 400
    assert world.edit(s, [*items(s), {"track_id": "nowhere"}]).status_code == 404
    assert world.edit(s, []).status_code == 400
    assert world.client.get("/api/sets/999").status_code == 404


def test_rename_delete_and_ratings(world):
    s = world.build("Harbour")
    a, b = ids(s)[:2]
    url = f"/api/sets/{s['id']}"
    assert world.client.patch(url, json={"name": "Low tide"}).json()["name"] == "Low tide"
    assert world.client.put(f"{url}/ratings", json={"from_track": a, "to_track": b, "worked": True}).status_code == 200
    assert world.client.get(url).json()["version"]["joins"][0]["worked"] is True
    assert world.client.put(f"{url}/ratings", json={"from_track": b, "to_track": a, "worked": True}).status_code == 404
    world.client.put(f"{url}/ratings", json={"from_track": a, "to_track": b, "worked": None})
    assert world.client.get(url).json()["version"]["joins"][0]["worked"] is None
    assert world.client.delete(url).status_code == 200
    assert world.client.get("/api/sets").json()["sets"] == []


def test_a_set_outlives_a_track_that_leaves_the_library(world, database):
    s = world.build("Harbour")
    with database.session() as db:
        db.execute("DELETE FROM tracks WHERE id=?", (ids(s)[1],))
    after = world.client.get(f"/api/sets/{s['id']}").json()["version"]
    assert after["items"][1]["title"] and not after["items"][1]["in_library"] and after["joins"][0]["verdict"] == "unknown"


# ----- writing to Spotify -------------------------------------------------------------------------------------------------

def test_create_writes_once_reads_back_and_stays_out_of_the_matching(world):
    s = world.build("Harbour")
    done = world.send(s, description="For the walk home").json()
    [made] = world.made()
    assert (made.name, made.description, made.public) == ("Evening walk", "For the walk home", False)
    assert world.fake.playlist_track_ids(made.id) == ids(s)
    assert done["status"] == "created" and done["run"]["status"] == "completed" and done["run"]["done"] == 12
    world.client.post("/api/sync")
    local = next(p for p in world.client.get("/api/playlists").json()["playlists"] if p["name"] == "Evening walk")
    assert local["role"] == "archive"
    assert world.client.get(f"/api/sets/{s['id']}/remote").json()["state"] == "same"
    world.fake.remote_remove(made.id, ids(s)[0])
    assert world.client.get(f"/api/sets/{s['id']}/remote").json() == {"state": "changed", "added": 0, "removed": 1, "moved": False}


def test_a_stale_confirmation_writes_nothing(world):
    s = world.build("Harbour")
    world.edit(s, list(reversed(items(s))))
    assert world.send(s).status_code == 409 and world.made() == []


def test_two_clicks_make_one_playlist(world, app):
    s = world.build("Harbour")
    lock = app.state.jobs.lock("apply:user-1")
    with lock:
        assert world.send(s).status_code == 409
    assert world.send(s).status_code == 200 and len(world.made()) == 1


@pytest.mark.parametrize("found", [True, False])
def test_a_lost_answer_is_never_sent_again_by_itself(world, found):
    s = world.build("Harbour")
    if found:
        world.fake.lost = ["/me/playlists"]          # Spotify made it, the answer never came
    else:
        world.fake.fail(503, "/me/playlists", "POST")  # Spotify did nothing, but Stub cannot know
    paused = world.send(s).json()
    assert paused["status"] == "paused" and paused["run"]["unsure"] and len(world.made()) == int(found)
    url = f"/api/sets/{s['id']}"
    assert world.client.post(f"{url}/resume", json={}).json()["run"]["unsure"]  # still nobody knows
    assert len(world.made()) == int(found)
    assert world.edit(paused, items(paused)).status_code == 409
    candidates = world.client.get(f"{url}/candidates").json()["playlists"]
    assert len(candidates) == int(found)
    assert world.client.post(f"{url}/resume", json={"adopt": "p0"}).status_code == 409  # never an existing playlist
    body = {"adopt": candidates[0]["spotify_id"]} if found else {"anew": True}
    done = world.client.post(f"{url}/resume", json=body).json()
    [made] = world.made()
    assert done["status"] == "created" and world.fake.playlist_track_ids(made.id) == ids(s)


def big(world):
    s = world.build("Harbour")
    everything = [{"track_id": f"g{g}n{n:02d}"} for g in range(3) for n in range(40)]
    return world.edit(s, everything).json()


def test_over_a_hundred_tracks_pause_on_a_limit_and_resume_only_the_tail(world):
    s = big(world)
    world.fake.fail(429, "/items", "POST", retry_after=3600, after=1)
    paused = world.send(s).json()
    assert paused["run"]["status"] == "paused" and paused["run"]["done"] == 100 and "3600" in paused["run"]["note"]
    done = world.client.post(f"/api/sets/{s['id']}/resume", json={}).json()
    [made] = world.made()
    assert done["run"]["status"] == "completed" and world.fake.playlist_track_ids(made.id) == ids(s) and len(ids(s)) == 120


def test_a_lost_batch_is_not_added_twice(world):
    s = big(world)
    world.fake.lost = ["/items"]
    assert world.send(s).json()["run"]["status"] == "paused"
    world.client.post(f"/api/sets/{s['id']}/resume", json={})
    [made] = world.made()
    assert world.fake.playlist_track_ids(made.id) == ids(s)


def test_an_edit_halfway_stops_without_touching_it(world):
    s = big(world)
    world.fake.fail(503, "/items", "POST", after=1)
    world.send(s)
    [made] = world.made()
    world.fake.remote_remove(made.id, ids(s)[0])
    after = world.client.post(f"/api/sets/{s['id']}/resume", json={}).json()
    assert after["run"]["status"] == "failed" and "changed on Spotify" in after["run"]["note"] and len(made.items) == 99
    assert after["status"] == "draft"


def test_refused_tracks_are_named_and_the_rest_is_there(world):
    s = world.build("Harbour")
    world.fake.unavailable = {ids(s)[3], ids(s)[8]}
    done = world.send(s).json()
    [made] = world.made()
    assert done["run"]["status"] == "completed" and {t["track_id"] for t in done["run"]["refused"]} == world.fake.unavailable
    assert world.fake.playlist_track_ids(made.id) == [t for t in ids(s) if t not in world.fake.unavailable]


def test_stop_keeps_what_is_there_and_frees_the_set(world):
    s = big(world)
    world.fake.fail(503, "/items", "POST", after=1)
    world.send(s)
    after = world.client.post(f"/api/sets/{s['id']}/abandon").json()
    assert after["status"] == "draft" and len(world.made()[0].items) == 100
    assert world.client.post(f"/api/sets/{s['id']}/resume", json={}).status_code == 409


def test_a_change_after_creating_is_a_new_version(world):
    s = world.send(world.build("Harbour")).json()
    changed = world.edit(s, list(reversed(items(s)))).json()
    assert changed["version"]["number"] == 2 and [v["on_spotify"] for v in changed["versions"]] == [False, True]
    world.send(changed, name="Evening walk again")
    assert len(world.made()) == 2


def test_migration_adds_tables_and_changes_nothing_else(tmp_path, monkeypatch):
    from backend.app import db as module
    path = tmp_path / "curator.db"
    with monkeypatch.context() as patch:  # a database as it is in production today
        patch.setattr(module, "migrations", lambda: [m for m in migrations() if m[0] < 18])
        assert Database(path).initialize() == 17
    with sqlite3.connect(path) as db:
        before = dict(db.execute("SELECT name, sql FROM sqlite_master").fetchall())
    database = Database(path)
    assert database.initialize() >= 18
    with database.session() as db:
        after = dict(db.execute("SELECT name, sql FROM sqlite_master").fetchall())
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    assert before.items() <= {k: after[k] for k in after}.items()
    assert {"sets", "set_versions", "set_items", "set_runs", "set_join_ratings"} <= after.keys() - before.keys()


def test_the_library_is_read_by_track(world, database):
    """Per-track lookups must use an index that holds the track: one that does not took minutes on a real library."""
    asked = []
    with database.session() as db:
        db.set_trace_callback(asked.append)
        sets_engine.load(db, world.fake.user_id)
        db.set_trace_callback(None)
        query = next(q for q in asked if "FROM tracks t" in q)
        plan = [r[3] for r in db.execute("EXPLAIN QUERY PLAN " + query)]
    per_track = [p for p in plan if p.startswith("SEARCH") and "rowid=?" not in p]
    assert len(per_track) == 3 and all("track_id=?" in p for p in per_track), plan
