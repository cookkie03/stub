"""Give, change, withdraw and read feedback (D052). Nothing here writes to Spotify or decides a proposal."""
from __future__ import annotations

import json
import sqlite3

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel, Field

from .. import feedback, prefs, taxonomy
from ..matching import load_weights
from ..proposals import regenerate_soon
from .deps import active_user_id, db_of

router = APIRouter(prefix="/api")


class Statement(BaseModel):
    kind: str
    value: str | None = Field(None, max_length=feedback.NOTE_LENGTH)  # null withdraws it
    playlist_id: int | None = None
    subject: str = Field("", max_length=80)


class Said(Statement):
    origin: str = Field("library", pattern="^(library|deck|settings)$")


class Use(BaseModel):
    use: bool


def check(db: sqlite3.Connection, uid: str, body: Statement) -> tuple[str | None, str]:
    """The value and subject to store, or a readable refusal."""
    if body.kind not in feedback.KINDS:
        raise HTTPException(422, "Unknown kind of feedback")
    scope, values, _ = feedback.KINDS[body.kind]
    value = (body.value or "").strip() or None
    if value and values and value not in values:
        raise HTTPException(422, f"Use one of: {', '.join(values)}")
    if (body.playlist_id is None and scope == "pair") or (body.playlist_id is not None and scope in ("track", "tag")):
        raise HTTPException(422, "This feedback needs a Target" if scope == "pair" else "This feedback is about the track, not a Target")
    if body.playlist_id is not None and value and not db.execute(
            "SELECT 1 FROM playlists WHERE id=? AND spotify_user_id=? AND role='target'", (body.playlist_id, uid)).fetchone():
        raise HTTPException(404, "Target not found")
    subject = body.subject.strip()
    if scope == "tag":
        subject = taxonomy.slug(subject)
        subject = taxonomy.aliases(db).get(subject, subject)
        if value and not db.execute("SELECT 1 FROM tags WHERE tag_name=?", (subject,)).fetchone():
            raise HTTPException(422, "Tag not found")
    elif body.kind == "reason":
        if subject not in feedback.REASONS:
            raise HTTPException(422, f"Use one of: {', '.join(feedback.REASONS)}")
    elif subject:
        raise HTTPException(422, "This kind of feedback has no subject")
    return value, subject


def events(db: sqlite3.Connection, where: str, args: tuple, limit: int = -1) -> list[dict]:
    return [{**dict(r), "context": json.loads(r["context"])} for r in db.execute(
        f"""SELECT e.id, e.track_id, t.title, e.target_playlist_id AS playlist_id, p.name AS playlist, e.kind,
                   e.subject, e.value, e.origin, e.context, e.created_at
            FROM feedback_events e LEFT JOIN tracks t ON t.id = e.track_id LEFT JOIN playlists p ON p.id = e.target_playlist_id
            WHERE {where} ORDER BY e.id DESC LIMIT ?""", (*args, limit))]


@router.get("/tracks/{track_id}/feedback")
def of_track(track_id: str, request: Request) -> dict:
    """What holds now and everything said before. A kind that is missing from ``current`` was not rated."""
    uid = active_user_id(request)
    with db_of(request).session() as db:
        recording = feedback.recording_of(db, track_id)
        if recording is None:
            raise HTTPException(404, "Track not found")
        rows = db.execute("""SELECT f.kind, f.subject, f.value, f.target_playlist_id AS playlist_id, p.name AS playlist, f.context, f.created_at
                             FROM feedback f LEFT JOIN playlists p ON p.id = f.target_playlist_id
                             WHERE f.spotify_user_id=? AND f.recording=? ORDER BY f.id""", (uid, recording)).fetchall()
        analysis = _analysis(db, track_id)
        current = []
        for r in map(dict, rows):
            context = json.loads(r.pop("context"))
            current.append({**r,
                            # a tag was judged on an analysis that has been redone since: still in force, worth a look
                            "analysis_changed": r["kind"] in ("tag", "quality") and context.get("analysis") != analysis})
        return {"current": current, "history": events(db, "e.spotify_user_id=? AND e.recording=?", (uid, recording)),
                "reasons": [{"key": k, "label": v} for k, v in feedback.REASONS.items()]}


def _analysis(db: sqlite3.Connection, track_id: str) -> str | None:
    row = db.execute("SELECT analyzer_version, analyzed_at FROM track_audio_features WHERE track_id=?", (track_id,)).fetchone()
    return f"{row['analyzer_version']} {row['analyzed_at']}" if row else None


@router.post("/tracks/{track_id}/feedback")
def say(track_id: str, body: Said, request: Request) -> dict:
    """Proposals pick it up at the next sync, not at every tap."""
    uid = active_user_id(request)
    with db_of(request).session() as db:
        db.execute("BEGIN IMMEDIATE")
        if feedback.recording_of(db, track_id) is None:
            raise HTTPException(404, "Track not found")
        value, subject = check(db, uid, body)
        context = {"rules": feedback.VERSION, "weights": load_weights()["version"], "analysis": _analysis(db, track_id)}
        if body.playlist_id is not None:
            context["target_tracks"] = db.execute("SELECT COUNT(DISTINCT track_id) FROM playlist_items WHERE playlist_id=?",
                                                  (body.playlist_id,)).fetchone()[0]
        added = feedback.add(db, uid, track_id, body.kind, value, target_id=body.playlist_id, subject=subject,
                             origin=body.origin, context=context)
    return {"ok": True, "changed": added}


@router.get("/feedback")
def summary(request: Request) -> dict:
    uid = active_user_id(request)
    with db_of(request).session() as db:
        counts = {r[0]: r[1] for r in db.execute("SELECT kind, COUNT(*) FROM feedback WHERE spotify_user_id=? GROUP BY 1", (uid,))}
        targets: dict[int, dict] = {}
        for r in db.execute("""SELECT p.id, p.name, f.kind, f.subject, f.value, COUNT(*) n FROM feedback f JOIN playlists p ON p.id = f.target_playlist_id
                               WHERE f.spotify_user_id=? AND f.kind IN ('fit', 'reason') GROUP BY 1, 3, 4, 5 ORDER BY p.name""", (uid,)):
            t = targets.setdefault(r["id"], {"playlist_id": r["id"], "name": r["name"], "yes": 0, "unsure": 0, "no": 0, "reasons": []})
            if r["kind"] == "fit":
                t[r["value"]] = r["n"]
            else:
                t["reasons"].append({"reason": feedback.REASONS.get(r["subject"], r["subject"]), "value": r["value"], "count": r["n"]})
        return {"use": feedback.used(db), "rules": feedback.VERSION, "counts": counts, "targets": list(targets.values()),
                "recent": events(db, "e.spotify_user_id=?", (uid,), 50),
                "kinds": [{"key": k, "scope": s, "values": v, "means": m} for k, (s, v, m) in feedback.KINDS.items()]}


@router.get("/feedback/export")
def export(request: Request) -> dict:
    """Every event ever recorded, for the user to keep or to evaluate the ranking on."""
    uid = active_user_id(request)
    with db_of(request).session() as db:
        return {"rules": feedback.VERSION, "events": events(db, "e.spotify_user_id=?", (uid,))}


@router.put("/feedback/use")
def use(body: Use, request: Request, tasks: BackgroundTasks) -> dict:
    """Rank with or without feedback. Turning it off deletes nothing, so it can be turned back on."""
    uid = active_user_id(request)
    with db_of(request).session() as db:
        prefs.put(db, feedback.USE, "1" if body.use else "0")
    tasks.add_task(regenerate_soon, db_of(request), uid)
    return {"ok": True, "use": body.use}
