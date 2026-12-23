"""The answers the Library routes declare are the answers they gave before (D059): same fields, same order, same bytes."""
from __future__ import annotations

import pytest
from fastapi import APIRouter
from pydantic import BaseModel

from backend.app.api import contract
from backend.app.api.library_facets import FACETS
from backend.app.matching import EMBEDDING_MODEL
from backend.app.openapi import typed_routes
from tests.test_library_filters import library  # noqa: F401 -- fixtures


@pytest.fixture
def same(app, logged_in):
    """Ask a route, and the same function with nothing declared about its answer, and compare the text."""
    plain = APIRouter(prefix="/undeclared")
    for route in typed_routes():
        plain.add_api_route(route.path, route.endpoint, response_model=None)
    app.include_router(plain)

    def go(path: str) -> dict:
        declared, undeclared = logged_in.get(path), logged_in.get("/undeclared" + path)
        assert declared.status_code == undeclared.status_code == 200, declared.text
        assert declared.text == undeclared.text
        return declared.json()
    return go


def test_every_declared_route_answers_as_before(same, library, database):  # noqa: F811
    with database.session() as db:
        db.execute("UPDATE track_audio_features SET genres_json='[{\"label\": \"House\", \"score\": 1}]', moods_json='{\"happy\": 0}' WHERE track_id='a'")
        db.execute("INSERT INTO track_manual_audio_sources VALUES ('b', 'video', 'Kong', '2026')")
        db.execute("UPDATE playlists SET profile_override='{\"bpm\": [1, null]}', image_url='x' WHERE id=?", (library["p1"],))
        # Spotify gave no owner for this one: the answer names nobody.
        db.execute("UPDATE playlists SET is_owned=0, owner_id=NULL, owner_name=NULL WHERE id=?", (library["p2"],))
        db.execute("DELETE FROM audio_analysis_runs WHERE track_id='e'")
        vector = b"\x00\x00\x80\x3f" + bytes(2044)
        db.executemany("""INSERT INTO track_embeddings(track_id, model_name, embedding_dim, embedding, created_at)
                          VALUES (?, ?, 512, ?, '')""", [(i, EMBEDDING_MODEL, vector) for i in "abcd"])
    assert same("/api/tracks?limit=500")["total"] == 5
    assert same("/api/tracks?q=nothing-like-this")["tracks"] == []
    analyzed, bare = same("/api/tracks/a")["track"], same("/api/tracks/e")["track"]
    # A track without features says so with a null under another name: that stays, and nothing is added to either.
    assert "genres_json" not in analyzed and analyzed["genres"] and analyzed["moods"] == {"happy": 0}
    assert bare["genres_json"] is None and "genres" not in bare and bare["analysis_status"] is None
    assert same("/api/tracks/b")["track"]["manual_video_id"] == "video"
    assert same("/api/tracks/a")["similar"]
    for facet in FACETS:
        assert same(f"/api/library/facets/{facet}")["options"], facet
    playlists = {p["id"]: p for p in same("/api/playlists")["playlists"]}
    assert playlists[library["p2"]]["owner"] is None and playlists[library["p1"]]["profile_override"]
    assert same("/api/targets")["targets"]


def test_every_status_the_database_allows_can_be_answered(same, library, database):  # noqa: F811
    """The Library filters by fewer states than a proposal can have; the answer must not fail on the others."""
    for status in ("pending", "approved", "rejected", "applied", "skipped", "replaced", "ignored", "confirmed"):
        with database.session() as db:
            db.execute("UPDATE proposals SET status=? WHERE track_id='b'", (status,))
        assert {t["id"]: t for t in same("/api/tracks")["tracks"]}["b"]["curation_status"] == status
    for status in ("queued", "streaming", "analyzed", "failed", "unmatched"):
        with database.session() as db:
            db.execute("UPDATE audio_analysis_runs SET status=? WHERE track_id='b'", (status,))
        assert same("/api/tracks/b")["track"]["analysis_status"] == status
        same("/api/tracks")


def test_an_undeclared_field_is_an_error_and_not_dropped():
    models = [m for m in vars(contract).values() if isinstance(m, type) and issubclass(m, BaseModel) and m is not BaseModel]
    assert models and all(m.model_config.get("extra") == "forbid" for m in models)
    assert all(route.response_model_exclude_unset for route in typed_routes())
