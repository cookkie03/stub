"""Indicators, tag taxonomy, artists and dates (#8, D050)."""
from __future__ import annotations

import sqlite3

import pytest

from backend.app import catalog, taxonomy
from backend.app.db import Database, migrations
from tests.fakes.spotify import make_track

ARTISTS = [{"id": "1", "name": "Lead"}, {"id": "2", "name": "Guest"}, {"id": "3", "name": "Mate"}]


@pytest.mark.parametrize("title, roles", [
    ("Song (feat. Guest)", ["primary", "featured", "contributor"]),
    ("Song ft. Guest & Mate", ["primary", "featured", "featured"]),
    ("Guest List", ["primary", "contributor", "contributor"]),
    ("Song (with Guests)", ["primary", "contributor", "contributor"]),
])
def test_artist_roles(title, roles):
    assert [r[3] for r in catalog.artist_roles(title, ARTISTS)] == roles


def test_same_name_is_two_artists_and_a_repeat_is_one():
    rows = catalog.artist_roles("Song", [{"id": "1", "name": "Nova"}, {"id": "2", "name": "Nova"}, {"id": "1", "name": "Nova"}, {"name": " local  ACT "}])
    assert [r[0] for r in rows] == ["1", "2", "name:local act"]


@pytest.mark.parametrize("released, isrc, expected", [
    ("2014-06-01", "GBAYE1400001", ("day", 2014, 2014, "release_date")),
    ("2014-06", None, ("month", 2014, 2014, "release_date")),
    ("1977", None, ("year", 1977, 1977, "release_date")),
    ("2011-09-26", "GBAYE9700001", ("day", 2011, 1997, "isrc")),  # reissue, remaster or compilation
    ("1969-09-26", "GBAYE0900001", ("day", 1969, 1969, "release_date")),  # code assigned late
    (None, "GB-AYE-97-00001", (None, None, 1997, "isrc")),
    ("0000", None, (None, None, None, None)),
    ("", "nonsense", (None, None, None, None)),
])
def test_dates(released, isrc, expected):
    d = catalog.dates(released, isrc)
    assert (d["release_precision"], d["release_year"], d["recording_year"], d["recording_source"]) == expected


@pytest.mark.parametrize("title, kind", [
    ("Song", None), ("Alive", None), ("Live Forever", None), ("Credit", None), ("Song - Live at Wembley", "live"),
    ("Song (Someone Remix)", "remix"), ("Song - 2011 Remaster", "remaster"), ("Song - Radio Edit", "edit"),
    ("Song (Extended Mix)", "extended"), ("Song (Acoustic)", "acoustic"), ("Song (Re-Recorded)", "re-recording"),
    ("Song - Live / Remastered", "live"),
])
def test_version_kind(title, kind):
    assert catalog.version_kind(title) == kind


@pytest.fixture
def track(logged_in, fake, database):
    fake.add_playlist("p1", "First", [
        make_track("a", "Song (feat. Guest) - 2011 Remaster", ["Lead", "Guest"], isrc="GBAYE9700001"), make_track("b", "Other", ["Lead"])])
    assert logged_in.post("/api/sync").status_code == 200
    with database.session() as db:
        db.execute("UPDATE playlists SET role='target'")
        db.execute("""INSERT INTO track_audio_features(track_id, bpm, danceability, moods_json, analyzer_version, analyzed_at)
                      VALUES ('a', 124, 0.9, '{"happy": 0.2}', 'test', '2026')""")
        db.executemany("""INSERT INTO track_tags(track_id, tag_name, category, confidence, model_source, is_manual, created_at)
                          VALUES ('a', ?, ?, ?, ?, ?, '2026')""",
                       [("dreamy", "mood", .4, "clap_zero_shot", 0), ("dark", "mood", .2, "clap_zero_shot", 0),
                        ("house", "genre", .8, "essentia_effnet", 0), ("house", "genre", 1, "manual", 1), ("124bpm", "technical", 1, "essentia", 0)])
    return "a"


def test_track_classification_keeps_kinds_and_sources_apart(logged_in, track):
    body = logged_in.get(f"/api/tracks/{track}/classification").json()
    groups = {g["category"]: {t["name"]: t for t in g["tags"]} for g in body["tags"]}
    assert set(groups["mood"]) == {"dreamy", "dark"} and "technical" not in groups  # a tempo is a number, not a tag
    assert {s["model"] for s in groups["genre"]["house"]["sources"]} == {"essentia_effnet", "manual"}
    assert groups["genre"]["house"]["parent"] == "electronic"
    assert {i["key"]: (i["value"], i["kind"]) for i in body["indicators"]} == {
        "bpm": (124, "measured"), "danceability": (.9, "estimated"), "happy": (.2, "estimated")}
    assert [(a["name"], a["role"]) for a in body["artists"]["items"]] == [("Lead", "primary"), ("Guest", "featured")]
    release = body["release"]
    assert (release["year"], release["recording_year"], release["decade"], release["version"]) == (2014, 1997, 1990, "remaster")
    assert logged_in.get("/api/tracks/nope/classification").status_code == 404


def test_target_profile_reports_spread(logged_in, track, database):
    with database.session() as db:
        target = db.execute("SELECT id FROM playlists WHERE spotify_id='p1'").fetchone()[0]
    body = logged_in.get(f"/api/targets/{target}/profile").json()
    assert (body["tracks"], body["analyzed"], body["years"]["decades"]) == (2, 1, {"1990": 1, "2010": 1})
    assert {t["name"]: t["share"] for t in body["tags"]["genre"]} == {"house": .5}  # two sources, one track
    assert body["artists"][0] | {"id": ""} == {"id": "", "name": "Lead", "tracks": 2, "as_primary": 2}
    assert logged_in.get("/api/targets/9999/profile").status_code == 404


def test_library_filters_by_year_and_decade(logged_in, track):
    find = lambda query: [t["id"] for t in logged_in.get(f"/api/tracks?{query}").json()["tracks"]]  # noqa: E731
    assert find("decade=1990") == ["a"] and find("year_min=2000") == ["b"] and find("sort=year&dir=asc") == ["a", "b"]
    options = logged_in.get("/api/library/facets/decade").json()["options"]
    assert {(o["value"], o["label"], o["count"]) for o in options} == {("1990", "1990s", 1), ("2010", "2010s", 1)}


def test_sync_follows_a_renamed_artist_and_keeps_manual_tags(logged_in, fake, database, track):
    fake.playlists["p1"].items[0]["track"]["artists"][1]["name"] = "Guest Renamed"
    fake.playlists["p1"].version += 1
    assert logged_in.post("/api/sync").status_code == 200
    with database.session() as db:
        assert db.execute("SELECT name FROM artists WHERE artist_id='art-guest'").fetchall()[0][0] == "Guest Renamed"
        assert db.execute("SELECT COUNT(*) FROM track_artists WHERE track_id='a'").fetchone()[0] == 2
        assert db.execute("SELECT COUNT(*) FROM track_tags WHERE track_id='a' AND is_manual").fetchone()[0] == 1


def put(client, name, **body):
    return client.put(f"/api/taxonomy/tags/{name}", json=body)


def test_taxonomy_edit_merges_and_refuses_cycles(logged_in, track, database):
    assert put(logged_in, "dreamy", aliases=["dark", "hazy"]).status_code == 200
    tags = {t["tag_name"]: t for t in logged_in.get("/api/taxonomy").json()["tags"]}
    assert "dark" not in tags and {"dark", "hazy"} <= set(tags["dreamy"]["aliases"])
    with database.session() as db:
        assert db.execute("SELECT COUNT(*) FROM track_tags WHERE tag_name='dark'").fetchone()[0] == 0
        taxonomy.seed(db)  # the next start does not bring it back
        assert not db.execute("SELECT 1 FROM tags WHERE tag_name='dark'").fetchone()
    assert put(logged_in, "electronic", parent="deep-house").status_code == 422
    assert put(logged_in, "house", parent="nope").status_code == 422
    assert put(logged_in, "house", category="nope").status_code == 422
    assert put(logged_in, "nope", category="mood").status_code == 404
    assert put(logged_in, "house", parent=None).status_code == 200
    assert {t["tag_name"]: t for t in logged_in.get("/api/taxonomy").json()["tags"]}["house"]["parent"] is None


def test_migration_keeps_analyzed_data(tmp_path):
    path = tmp_path / "old.db"
    db = sqlite3.connect(path)
    for number, script in migrations():
        if "classification" in script.name:
            break
        if number != 2:  # the import of the prototype, skipped on a fresh database
            db.executescript(script.read_text())
        db.execute(f"PRAGMA user_version={number}")
    db.execute("""INSERT INTO tracks(id, title, artists, artists_json, isrc, release_date, created_at, updated_at)
                  VALUES ('a', 'Song - Live', 'Lead', '[{"id": "1", "name": "Lead"}]', 'GBAYE9700001', '2011', '', '')""")
    db.execute("""INSERT INTO track_audio_features(track_id, genres_json, analyzer_version, analyzed_at)
                  VALUES ('a', '[{"label": "Electronic---Drum n Bass", "score": 0.7}]', 'x', '2026')""")
    db.executemany("""INSERT INTO track_tags(track_id, tag_name, category, confidence, model_source, is_manual, created_at)
                      VALUES ('a', ?, ?, ?, ?, ?, '2026')""",
                   [("drum-n-bass", "genre", .7, "essentia_effnet", 0), ("mine", "custom", 1, "manual", 1)])
    db.commit()
    db.close()
    database = Database(path)
    assert database.initialize() == migrations()[-1][0]
    with database.session() as db:
        assert [tuple(r) for r in db.execute("SELECT tag_name, confidence, is_manual FROM track_tags ORDER BY 1")] == [("drum-and-bass", .7, 0), ("mine", 1, 1)]
        assert db.execute("SELECT parent FROM tags WHERE tag_name='drum-and-bass'").fetchone()[0] == "electronic"
        assert db.execute("SELECT source FROM tags WHERE tag_name='mine'").fetchone()[0] == "user"
        assert tuple(db.execute("SELECT recording_year, version_kind FROM tracks").fetchone()) == (1997, "live")
        assert db.execute("SELECT COUNT(*) FROM track_artists").fetchone()[0] == 1
