"""Why a track fits, or does not fit, each Target (D051, D052): separate scores, what each signal added, what feedback changed.

This is the contract other features can build on. Each number answers one question and none is a total:

- ``preference``: what the user said of the song itself. Null when not rated; nothing is guessed.
- ``affinity`` (logits), ``confidence`` (0-100), ``probability`` (0-1): how well it fits the Target, see ``matching``.
- ``variety`` (0-1): how far out it would sit in the Target. For the caller to use, it does not move the ranking.
- ``evidence`` and ``missing``: what the judgement rests on, and which signals had no data.
"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .. import feedback
from ..matching import SIGNALS, Engine, Ranked
from .deps import active_user_id, db_of
from .feedback import Statement, check

router = APIRouter(prefix="/api")


class WhatIf(BaseModel):
    statements: list[Statement] = Field(max_length=50)


def _short(ranked: list[Ranked]) -> dict[int, dict]:
    return {r.playlist_id: {"place": i, "confidence": r.confidence} for i, r in enumerate(ranked, 1)}


def _describe(engine: Engine, track_id: str, ranked: list[Ranked], before: list[Ranked], members: set[int]) -> dict:
    admitted = {r.playlist_id for r in engine.admitted(ranked)}
    earlier = _short(before)
    profiles = {p.playlist_id: p for p in engine.targets}

    def variety(r: Ranked) -> float | None:
        value = engine.variety(track_id, profiles[r.playlist_id])
        return None if value is None else round(value, 2)

    return {"model": engine.weights["version"], "rules": feedback.VERSION, "admission": engine.weights["admission"], "matches": [{
        "playlist_id": r.playlist_id, "name": r.name, "affinity": round(r.affinity, 3), "confidence": r.confidence,
        "probability": round(r.probability, 3), "variety": variety(r), "admitted": r.playlist_id in admitted,
        "member": r.playlist_id in members, "evidence": "audio" if r.audio else "metadata",
        "missing": [s for s in SIGNALS if s not in r.components], "said": r.said, "reasons": r.reasons,
        "before": earlier.get(r.playlist_id),
        "contributions": {k: round(v, 3) for k, v in sorted(r.contributions.items(), key=lambda kv: -abs(kv[1]))}} for r in ranked]}


def _members(db: sqlite3.Connection, uid: str, track_id: str) -> set[int]:
    return {r[0] for r in db.execute("""SELECT DISTINCT i.playlist_id FROM playlist_items i JOIN playlists p ON p.id = i.playlist_id
                                        WHERE p.spotify_user_id=? AND p.role='target' AND i.track_id=?""", (uid, track_id))}


@router.get("/tracks/{track_id}/matches")
def matches(track_id: str, request: Request) -> dict:
    """``before`` is each Target's place and confidence without any feedback."""
    uid = active_user_id(request)
    with db_of(request).session() as db:
        recording = feedback.recording_of(db, track_id)
        if recording is None:
            raise HTTPException(404, "Track not found")
        given = feedback.current(db, uid) if feedback.used(db) else feedback.Given()
        engine = Engine.load(db, uid, given=given)
        plain = Engine.load(db, uid, given=feedback.Given()) if given.fits or given.tags else engine
        members = _members(db, uid, track_id)
        said = {r["kind"]: r["value"] for r in db.execute(
            "SELECT kind, value FROM feedback WHERE spotify_user_id=? AND recording=? AND kind IN ('liking', 'familiarity')", (uid, recording))}
    return {"preference": {"liking": said.get("liking"), "familiarity": said.get("familiarity")},
            "feedback_used": {"fits": len(given.fits), "tags": sum(len(t) for t in given.tags.values())},
            **_describe(engine, track_id, engine.rank(track_id), plain.rank(track_id), members)}


@router.post("/tracks/{track_id}/matches/what-if")
def what_if(track_id: str, body: WhatIf, request: Request) -> dict:
    """The same answer as if these statements about the track were made; ``before`` is how things are now. Saves nothing."""
    uid = active_user_id(request)
    with db_of(request).session() as db:
        recording = feedback.recording_of(db, track_id)
        if recording is None:
            raise HTTPException(404, "Track not found")
        now = Engine.load(db, uid)
        given = feedback.current(db, uid) if feedback.used(db) else feedback.Given()
        for s in body.statements:
            value, subject = check(db, uid, s)
            place = given.fits if s.kind == "fit" else given.tags.setdefault(recording, {}) if s.kind == "tag" else None
            if place is None:
                raise HTTPException(422, "Only 'fit' and 'tag' change the ranking")
            key = (recording, s.playlist_id) if s.kind == "fit" else subject
            if value is None:
                place.pop(key, None)
            else:
                place[key] = value
        engine = Engine.load(db, uid, given=given)
        members = _members(db, uid, track_id)
    return _describe(engine, track_id, engine.rank(track_id), now.rank(track_id), members)
