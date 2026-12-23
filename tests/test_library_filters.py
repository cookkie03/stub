"""Library filters, orders, pages and facets (#6, D048)."""
from __future__ import annotations

import pytest

from backend.app.api.library_facets import FACETS
from backend.app.track_query import CURATION, SORTS
from tests.fakes.spotify import make_track

# id: (title, artists, album, ms, bpm, key, genres, moods, other tags)
LIBRARY = {
    "a": ("Kerala", ["Bonobo"], "Migration", 240_000, 120.0, "10A", ["house"], ["dreamy"], ["groove"]),
    "b": ("Kong", ["Bonobo", "Earth, Wind & Fire"], "Black Sands", 200_000, 120.0, "2A", ["house"], ["dark"], []),
    "c": ("Near Light", ["Ólafur Arnalds"], "Living, Room", 210_000, 90.0, "1B", ["ambient"], ["dreamy"], []),
    "d": ("100% Pure_Love", ["Crystal"], "Migration", 300_000, 128.0, "1A", ["techno"], ["dark"], ["groove"]),
    "e": ("Untouched", ["Nobody"], "", 180_000, None, None, [], [], []),
}


@pytest.fixture
def library(logged_in, fake, database):
    tracks = {i: make_track(i, t[0], t[1], duration_ms=t[3], album=t[2]) for i, t in LIBRARY.items()}
    fake.add_playlist("p1", "First", [tracks["a"], tracks["b"], tracks["c"]])
    fake.add_playlist("p2", "Second", [tracks["c"], tracks["d"]])
    fake.add_saved(tracks["e"])
    assert logged_in.post("/api/sync").status_code == 200
    with database.session() as db:
        ids = dict(db.execute("SELECT spotify_id, id FROM playlists").fetchall())
        uid = db.execute("SELECT spotify_id FROM spotify_users").fetchone()[0]
        db.execute("UPDATE playlists SET role='intake'")
        db.execute("UPDATE playlists SET role='target' WHERE id=?", (ids["p2"],))
        db.execute("DELETE FROM proposals")
        for i, (_, _, _, _, bpm, key, genres, moods, others) in LIBRARY.items():
            if bpm is None:
                continue
            db.execute("""INSERT INTO track_audio_features(track_id, bpm, camelot_key, analyzer_version, analyzed_at)
                          VALUES (?, ?, ?, 'test', '2026')""", (i, bpm, key))
            db.execute("UPDATE audio_analysis_runs SET status='analyzed' WHERE track_id=?", (i,))
            tags = [(g, "genre", "clap") for g in genres] + [(m, "mood", "clap") for m in moods]
            tags += [(o, "sensation", "clap") for o in others] + [(f"{bpm:.0f}bpm", "technical", "essentia")]
            db.executemany("""INSERT INTO track_tags(track_id, tag_name, category, model_source, created_at)
                              VALUES (?, ?, ?, ?, '2026')""", [(i, *t) for t in tags])
        db.execute("INSERT INTO spotify_users VALUES ('other', 'Other', NULL, NULL, 'x', NULL, '2030', '', '', '')")
        other = db.execute("""INSERT INTO playlists(spotify_user_id, spotify_id, name, role, created_at, updated_at)
                              VALUES ('other', 'x', 'Theirs', 'target', '', '')""").lastrowid
        db.execute("INSERT INTO tracks(id, title, artists, created_at, updated_at) VALUES ('z', 'Theirs only', 'Z', '', '')")
        db.executemany("INSERT INTO playlist_items(playlist_id, position, track_id, last_seen_sync) VALUES (?, ?, ?, '')",
                       [(other, 0, "z"), (other, 1, "a")])
        db.executemany("""INSERT INTO proposals(spotify_user_id, track_id, source_playlist_id, status, created_at, updated_at)
                          VALUES (?, ?, ?, ?, '', '')""",
                       [(uid, "c", ids["p1"], "applied"), (uid, "c", ids["p2"], "pending"), (uid, "b", ids["p1"], "rejected"),
                        ("other", "a", other, "approved")])
    return ids


@pytest.fixture
def find(logged_in, library):
    def go(**params) -> str:
        """Matching ids, in order, as one string; "p1"/"p2" stand for playlist ids."""
        if "playlist" in params:
            params["playlist"] = [library[p] for p in params["playlist"]]
        response = logged_in.get("/api/tracks", params=params)
        assert response.status_code == 200, response.text
        body = response.json()
        ids = "".join(t["id"] for t in body["tracks"])
        assert body["total"] == len(ids)
        return ids
    return go


@pytest.fixture
def facet(logged_in, library):
    def go(name, **params) -> dict:
        response = logged_in.get(f"/api/library/facets/{name}", params=params)
        assert response.status_code == 200, response.text
        return {o["label"]: o["count"] for o in response.json()["options"]}
    return go


@pytest.mark.parametrize("params, expected", [
    ({}, "abcde"),
    ({"artist": ["Bonobo", "Crystal"]}, "abd"),
    ({"artist": "Earth, Wind & Fire"}, "b"),
    ({"album": "Living, Room"}, "c"),
    ({"album": ["Migration"], "artist": ["Bonobo"]}, "a"),
    ({"genre": ["house", "ambient"], "mood": "dreamy"}, "ac"),
    ({"genre": "dreamy"}, ""),  # a mood is not a genre
    ({"tag": "dreamy"}, "ac"),  # but it is a tag
    ({"tag": "groove", "mood": "dark"}, "d"),
    ({"camelot": ["10A", "1B"]}, "ac"),
    ({"camelot": "10a, 1B"}, "ac"),
    ({"playlist": ["p1", "p2"]}, "abcd"),
    ({"playlist": ["p1"], "role": "target"}, "c"),
    ({"role": ["target", "intake"]}, "abcde"),
    ({"analysis": "queued"}, "e"),
    ({"analysis": ["queued", "analyzed"], "bpm_min": 100}, "abd"),
    ({"bpm_min": 90, "bpm_max": 120}, "abc"),
    ({"duration_min": 200_000, "duration_max": 240_000}, "abc"),
    ({"curation": "pending"}, "c"),  # the most open of its two proposals
    ({"curation": "applied"}, ""),
    ({"curation": "approved"}, ""),  # another user's
    ({"curation": ["none", "rejected"]}, "abde"),
    ({"q": "bonobo migration"}, "a"),
    ({"q": "%"}, "d"),
    ({"q": "e_l"}, "d"),
    ({"q": "Theirs"}, ""),
])
def test_filters(find, params, expected):
    assert "".join(sorted(find(**params))) == expected


@pytest.mark.parametrize("params, expected", [
    ({"sort": "camelot"}, "dcbae"),  # 1A 1B 2A 10A, then the one without a key
    ({"sort": "camelot", "dir": "desc"}, "abcde"),
    ({"sort": "bpm"}, "cabde"),  # ties by title
    ({"sort": "bpm", "then": "camelot"}, "cbade"),
    ({"sort": "bpm", "then": "camelot", "then_dir": "desc"}, "cabde"),
    ({"sort": "bpm", "dir": "desc", "then": "duration"}, "dbace"),
    ({"sort": "bpm", "then": "bpm", "then_dir": "desc"}, "cabde"),
    ({"sort": "album"}, "bcdae"),
    ({"sort": "duration", "dir": "desc"}, "dacbe"),
    ({"sort": "curation"}, "cbdae"),
    ({"sort": "analysis"}, "edabc"),
    ({"sort": "nonsense"}, "dabce"),
])
def test_orders(find, params, expected):
    assert find(**params) == expected


@pytest.mark.parametrize("sort", SORTS)
def test_every_order_works_both_ways_with_filters(find, sort):
    for direction in ("asc", "desc"):
        assert sorted(find(sort=sort, dir=direction, then="added", curation=["none", "pending"], playlist=["p1", "p2"])) == list("acd")


def test_pages_never_overlap(logged_in, fake):
    fake.add_playlist("p", "p", [make_track(f"t{i}", "Same title") for i in range(7)])
    logged_in.post("/api/sync")
    seen = []
    for offset in range(0, 8, 2):
        page = logged_in.get("/api/tracks", params={"sort": "bpm", "limit": 2, "offset": offset}).json()
        assert page["total"] == 7
        seen += [t["id"] for t in page["tracks"]]
    assert seen == [f"t{i}" for i in range(7)]


def test_rows_carry_what_they_can_be_sorted_by(logged_in, library):
    row = logged_in.get("/api/tracks", params={"curation": "pending"}).json()["tracks"][0]
    assert row["curation_status"] == "pending" and row["analyzed_at"] == "2026" and row["added_at"]


def test_empty_library(logged_in):
    assert logged_in.get("/api/tracks", params={"genre": "house"}).json() == {"total": 0, "tracks": []}
    for name in FACETS:
        assert logged_in.get(f"/api/library/facets/{name}").json() == {"total": 0, "options": []}


@pytest.mark.parametrize("path", ["/api/tracks?analysis=nope", "/api/tracks?curation=nope", "/api/tracks?limit=0",
                                  "/api/library/facets/energy"])
def test_unknown_criteria_are_refused(logged_in, path):
    assert logged_in.get(path).status_code == 422


def test_facets_need_an_account(client):
    assert client.get("/api/library/facets/artist").status_code == 401


def test_facets_list_what_the_library_holds(facet):
    assert facet("artist") == {"Bonobo": 2, "Crystal": 1, "Earth, Wind & Fire": 1, "Nobody": 1, "Ólafur Arnalds": 1}
    assert facet("genre") == {"house": 2, "ambient": 1, "techno": 1}
    assert facet("mood") == {"dark": 2, "dreamy": 2}
    assert facet("tag") == {"groove": 2}  # tempo tags have their own filter
    assert facet("playlist") == {"First": 3, "Second": 2, "Liked Songs": 1}
    assert facet("camelot") == {"10A": 1, "1A": 1, "1B": 1, "2A": 1}
    assert facet("analysis") == {"analyzed": 4, "queued": 1}
    assert facet("curation") == {"none": 3, "pending": 1, "rejected": 1}


def test_facets_count_under_the_other_filters_only(facet):
    assert facet("genre", mood="dark") == {"house": 1, "techno": 1}
    assert facet("genre", mood="dark", genre="house") == {"house": 1, "techno": 1}
    assert facet("curation", artist="Bonobo", curation="pending") == {"none": 1, "rejected": 1}


def test_facet_search_and_limit(facet, logged_in):
    assert facet("artist", find="olafur") == {"Ólafur Arnalds": 1}
    first = logged_in.get("/api/library/facets/album", params={"limit": 1}).json()
    assert first == {"total": 3, "options": [{"value": "Migration", "label": "Migration", "detail": "Several artists", "count": 2}]}


def test_the_curation_of_a_track_is_looked_up_by_track(database):
    """With an index on the user alone, each track reads every proposal: minutes on a real library."""
    with database.session() as db:
        plan = [r["detail"] for r in db.execute(f"EXPLAIN QUERY PLAN SELECT {CURATION} FROM tracks t", ("me",))]
    assert any("SEARCH c " in step and "track_id=?" in step for step in plan), plan
