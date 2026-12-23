"""Sets API (D058): briefs, versions and edits are local. Only /create and /resume write to Spotify."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .. import sets, sets_create, sets_text
from ..spotify_client import SpotifyError
from .deps import active_user_id, client_of, db_of

router = APIRouter(prefix="/api/sets")


class NewSet(BaseModel):
    name: str = Field("", max_length=100)
    brief: sets.Brief


class Sentence(BaseModel):
    text: str = Field(min_length=1, max_length=400)
    start: bool = True   # False only asks how far it is, so that a failed reading is not repeated by whoever is waiting


class Details(BaseModel):
    name: str | None = Field(None, max_length=100)
    description: str | None = Field(None, max_length=300)


class Item(BaseModel):
    track_id: str
    pinned: bool = False


class Edit(BaseModel):
    revision: int
    items: list[Item]
    leave_out: list[str] = Field(default_factory=list)


class NewVersion(BaseModel):
    revision: int
    base: int
    mode: Literal["rebuild", "restore"] = "rebuild"
    brief: sets.Brief | None = None


class Create(BaseModel):
    version: int
    hash: str
    name: str = Field(min_length=1, max_length=100)
    description: str = Field("", max_length=300)
    public: bool = False


class Resume(BaseModel):
    adopt: str | None = None
    anew: bool = False


class Rating(BaseModel):
    from_track: str
    to_track: str
    worked: bool | None


@contextmanager
def _errors() -> Iterator[None]:
    try:
        yield
    except sets.SetError as error:
        raise HTTPException(error.status, error.detail) from error


@contextmanager
def _exclusive(request: Request, uid: str) -> Iterator[None]:
    """One writer to Spotify at a time, and never during a sync."""
    taken = []
    try:
        for name in (f"apply:{uid}", f"sync:{uid}"):
            lock = request.app.state.jobs.lock(name)
            if not lock.acquire(blocking=False):
                raise HTTPException(409, "A sync or an apply is running. Try again when it is done.")
            taken.append(lock)
        yield
    finally:
        for lock in taken:
            lock.release()


def _view(request: Request, uid: str, set_id: int, number: int | None = None) -> dict:
    with db_of(request).session() as db:
        return sets.view(db, uid, set_id, number)


@router.get("")
def list_sets(request: Request) -> dict:
    uid = active_user_id(request)
    with db_of(request).session() as db:
        return sets.listing(db, uid)


@router.get("/options")
def brief_options(request: Request) -> dict:
    uid = active_user_id(request)
    with db_of(request).session() as db:
        return {"tags": sets.tag_options(db, uid), "sentence": sets_text.available()}


@router.post("/count")
def count(body: sets.Brief, request: Request) -> dict:
    uid = active_user_id(request)
    with _errors(), db_of(request).session() as db:
        return sets.count(db, uid, body)


@router.post("/sentence")
def read_sentence(body: Sentence, request: Request) -> dict:
    """Start reading a sentence. Ask again with ``start: false`` until it is no longer "reading"."""
    uid = active_user_id(request)
    state = sets_text.start(body.text) if body.start else sets_text.status(body.text)
    with db_of(request).session() as db:
        return {"text": sets_text.clean(body.text), "status": state, "closest": sets.closest(db, uid, body.text) if state == "ready" else []}


@router.post("")
def create_set(body: NewSet, request: Request) -> dict:
    uid = active_user_id(request)
    with _errors():
        return _view(request, uid, sets.create(db_of(request), uid, body.name, body.brief))


@router.get("/{set_id}")
def get_set(set_id: int, request: Request, version: int | None = None) -> dict:
    with _errors():
        return _view(request, active_user_id(request), set_id, version)


@router.patch("/{set_id}")
def rename_set(set_id: int, body: Details, request: Request) -> dict:
    uid = active_user_id(request)
    with _errors():
        with db_of(request).session() as db:
            sets.rename(db, uid, set_id, body.name, body.description)
        return _view(request, uid, set_id)


@router.delete("/{set_id}")
def delete_set(set_id: int, request: Request) -> dict:
    uid = active_user_id(request)
    with _errors(), db_of(request).session() as db:
        sets.delete(db, uid, set_id)
    return {"deleted": set_id}


@router.post("/{set_id}/versions")
def new_version(set_id: int, body: NewVersion, request: Request) -> dict:
    uid = active_user_id(request)
    with _errors():
        if body.mode == "restore":
            with db_of(request).session() as db:
                sets.restore(db, uid, set_id, body.base, body.revision)
        else:
            sets.rebuild(db_of(request), uid, set_id, body.base, body.revision, body.brief)
        return _view(request, uid, set_id)


@router.patch("/{set_id}/versions/{number}")
def edit_version(set_id: int, number: int, body: Edit, request: Request) -> dict:
    uid = active_user_id(request)
    with _errors():
        with db_of(request).session() as db:
            sets.edit(db, uid, set_id, number, body.revision, [i.model_dump() for i in body.items], body.leave_out)
        return _view(request, uid, set_id)


@router.get("/{set_id}/versions/{number}/options")
def version_options(set_id: int, number: int, at: int, request: Request, kind: Literal["instead", "between"] = "instead") -> dict:
    uid = active_user_id(request)
    with _errors(), db_of(request).session() as db:
        return {"options": sets.options(db, uid, set_id, number, at, kind)}


@router.put("/{set_id}/ratings")
def rate_join(set_id: int, body: Rating, request: Request) -> dict:
    uid = active_user_id(request)
    with _errors(), db_of(request).session() as db:
        sets.rate(db, uid, set_id, body.from_track, body.to_track, body.worked)
    return {"ok": True}


@router.post("/{set_id}/create")
def create_playlist(set_id: int, body: Create, request: Request) -> dict:
    uid = active_user_id(request)
    client, database = client_of(request, uid), db_of(request)
    with _errors(), _exclusive(request, uid):
        run_id = sets_create.start(database, uid, set_id, body.version, body.hash, body.name, body.description, body.public)
        sets_create.execute(database, client, uid, run_id)
        return _view(request, uid, set_id, body.version)


@router.get("/{set_id}/candidates")
def lost_playlists(set_id: int, request: Request) -> dict:
    """Spotify did not confirm the creation: which playlist could it be?"""
    uid = active_user_id(request)
    database = db_of(request)
    with _errors():
        with database.session() as db:
            run = sets_create.open_run(db, uid, set_id)
        try:
            return {"playlists": [] if run["spotify_id"] else sets_create.candidates(database, client_of(request, uid), uid, run)}
        except SpotifyError as error:
            raise HTTPException(error.status, error.detail) from error


@router.post("/{set_id}/resume")
def resume(set_id: int, body: Resume, request: Request) -> dict:
    uid = active_user_id(request)
    client, database = client_of(request, uid), db_of(request)
    with _errors(), _exclusive(request, uid):
        with database.session() as db:
            run = sets_create.open_run(db, uid, set_id)
        sets_create.execute(database, client, uid, run["id"], body.adopt, body.anew)
        return _view(request, uid, set_id)


@router.post("/{set_id}/abandon")
def abandon(set_id: int, request: Request) -> dict:
    uid = active_user_id(request)
    with _errors(), _exclusive(request, uid):
        sets_create.abandon(db_of(request), uid, set_id)
        return _view(request, uid, set_id)


@router.get("/{set_id}/remote")
def remote(set_id: int, request: Request) -> dict:
    uid = active_user_id(request)
    with _errors():
        try:
            return sets_create.remote(db_of(request), client_of(request, uid), uid, set_id)
        except SpotifyError as error:
            raise HTTPException(error.status, error.detail) from error
