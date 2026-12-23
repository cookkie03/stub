"""Doubles API (D057): where to look, what leaves, and the audited removal. Writes to Spotify only in /runs."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import doubles, doubles_apply
from .deps import active_user_id, client_of, db_of

router = APIRouter(prefix="/api/doubles")


class ScopeBody(BaseModel):
    playlist_id: int
    mode: Literal["skip", "protect", "change"]


class Copy(BaseModel):
    playlist_id: int
    track_id: str
    occurrence: int = 0


class ChoiceBody(BaseModel):
    group: str
    leave: list[Copy]


class RuleBody(BaseModel):
    view: Literal["across", "inside"] = "across"
    set: str
    rule: Literal["only", "first", "last", "all", "clear"]
    playlist_id: int | None = None
    match: str | None = None
    copies: int = 2


class GroupBody(BaseModel):
    group: str


class StayBody(BaseModel):
    playlist_id: int
    track_id: str


class RunBody(BaseModel):
    plan_hash: str


def _levels(match: str | None) -> set[str] | None:
    return set(match.split(",")) if match else None


@contextmanager
def _exclusive(request: Request, uid: str):
    """The Deck's apply and a sync both rewrite what these lists are read from: never together."""
    locks = [request.app.state.jobs.lock(f"apply:{uid}"), request.app.state.jobs.lock(f"sync:{uid}")]
    taken = []
    try:
        for lock in locks:
            if not lock.acquire(blocking=False):
                raise HTTPException(409, "A sync or an apply is running. Try again when it is done.")
            taken.append(lock)
        yield
    finally:
        for lock in taken:
            lock.release()


@router.get("/sets")
def list_sets(request: Request, view: Literal["across", "inside"] = "across", match: str | None = None, copies: int = 2) -> dict:
    uid = active_user_id(request)
    with db_of(request).session() as db:
        return {**doubles.sets(db, uid, view, _levels(match), copies), "unfinished": doubles_apply.unfinished(db, uid)}


@router.get("/sets/{key}")
def one_set(key: str, request: Request, view: Literal["across", "inside"] = "across", match: str | None = None, copies: int = 2) -> dict:
    uid = active_user_id(request)
    with db_of(request).session() as db:
        return doubles.set_groups(db, uid, view, key, _levels(match), copies)


@router.put("/scope")
def put_scope(body: ScopeBody, request: Request) -> dict:
    uid = active_user_id(request)
    try:
        with db_of(request).session() as db:
            doubles.set_scope(db, uid, body.playlist_id, body.mode)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return {"ok": True}


@router.put("/choices")
def put_choices(body: ChoiceBody, request: Request) -> dict:
    uid = active_user_id(request)
    try:
        with db_of(request).session() as db:
            doubles.apply_choices(db, uid, body.group, [c.model_dump() for c in body.leave])
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return {"ok": True}


@router.put("/rule")
def put_rule(body: RuleBody, request: Request) -> dict:
    uid = active_user_id(request)
    if (body.rule == "only") != (body.playlist_id is not None):
        raise HTTPException(422, "Only the rule 'only' takes a playlist")
    with db_of(request).session() as db:
        return doubles.apply_rule(db, uid, body.view, body.set, body.rule, body.playlist_id, _levels(body.match), body.copies)


@router.put("/kept")
def put_kept(body: GroupBody, request: Request) -> dict:
    uid = active_user_id(request)
    try:
        with db_of(request).session() as db:
            doubles.keep_all(db, uid, body.group)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error
    return {"ok": True}


@router.put("/stay")
def put_stay(body: StayBody, request: Request) -> dict:
    """Take a track back out of the plan from the review."""
    uid = active_user_id(request)
    with db_of(request).session() as db:
        db.execute("DELETE FROM double_choices WHERE spotify_user_id=? AND playlist_id=? AND track_id=?", (uid, body.playlist_id, body.track_id))
    return {"ok": True}


@router.get("/preview")
def preview(request: Request) -> dict:
    uid = active_user_id(request)
    with db_of(request).session() as db:
        return doubles.plan(db, uid)


@router.post("/runs")
def start_run(body: RunBody, request: Request) -> dict:
    uid = active_user_id(request)
    with _exclusive(request, uid):
        with db_of(request).session() as db:
            if doubles_apply.unfinished(db, uid):
                raise HTTPException(409, "An earlier removal is not finished. Resume it first.")
            plan = doubles.plan(db, uid)
        if plan["plan_hash"] != body.plan_hash or not plan["playlists"]:
            raise HTTPException(409, "The doubles changed since the review. Review them again.")
        return doubles_apply.start(db_of(request), client_of(request, uid), uid, plan)


@router.get("/runs")
def runs(request: Request) -> dict:
    uid = active_user_id(request)
    return {"runs": doubles_apply.history(db_of(request), uid)}


@router.get("/runs/{run_id}")
def run(run_id: str, request: Request) -> dict:
    uid = active_user_id(request)
    try:
        return doubles_apply.report(db_of(request), uid, run_id)
    except LookupError as error:
        raise HTTPException(404, str(error)) from error


@router.post("/runs/{run_id}/resume")
def resume(run_id: str, request: Request) -> dict:
    uid = active_user_id(request)
    with _exclusive(request, uid):
        try:
            return doubles_apply.execute(db_of(request), client_of(request, uid), uid, run_id)
        except LookupError as error:
            raise HTTPException(404, str(error)) from error


@router.post("/runs/{run_id}/restore")
def restore(run_id: str, request: Request) -> dict:
    uid = active_user_id(request)
    with _exclusive(request, uid):
        try:
            return doubles_apply.restore(db_of(request), client_of(request, uid), uid, run_id)
        except LookupError as error:
            raise HTTPException(404, str(error)) from error
        except ValueError as error:
            raise HTTPException(409, str(error)) from error
