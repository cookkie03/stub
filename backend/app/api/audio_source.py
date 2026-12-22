"""Preview and queue a manually selected YouTube recording from Library detail."""
from __future__ import annotations

import json
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from itsdangerous import BadData, URLSafeTimedSerializer
from pydantic import BaseModel, Field

from ..audio import streamer
from ..db import now
from .deps import active_user_id, db_of, settings_of

router = APIRouter(prefix="/api/tracks/{track_id}/audio-source")
PREVIEW_SECONDS = 600
MANUAL_PRIORITY = 30  # user-requested analysis before sync's Target seeds


class Link(BaseModel):
    link: str = Field(max_length=2048)


class Confirmation(BaseModel):
    preview: str = Field(max_length=4096)


class SourceEdit(BaseModel):
    run_id: str | None


def _track(db, track_id, user_id):
    track = db.execute(
        """SELECT t.title, t.artists, t.artists_json, t.duration_ms,
                  r.id AS run_id, r.status, m.video_id AS manual_video_id
           FROM tracks t LEFT JOIN audio_analysis_runs r ON r.track_id=t.id
           LEFT JOIN track_manual_audio_sources m ON m.track_id=t.id
           WHERE t.id=? AND EXISTS (
               SELECT 1 FROM playlist_items i JOIN playlists p ON p.id=i.playlist_id
               WHERE i.track_id=t.id AND p.spotify_user_id=?)""", (track_id, user_id)).fetchone()
    if not track:
        raise HTTPException(404, "Track not found in your Library")
    return track


def _can_select(track) -> None:
    if track["status"] == "analyzed" and not track["manual_video_id"]:
        raise HTTPException(409, "This track already has an automatic analysis")


def _signer(request):
    return URLSafeTimedSerializer(settings_of(request).session_secret, salt="stub-audio-preview")


def _requeue(db, track_id, stamp):
    run_id = uuid4().hex
    db.execute(
        """INSERT INTO audio_analysis_runs(id, track_id, status, priority, created_at, updated_at)
           VALUES (?, ?, 'queued', ?, ?, ?)
           ON CONFLICT(track_id) DO UPDATE SET id=excluded.id, status='queued', priority=excluded.priority,
             attempts=0, next_attempt_at=NULL, matched_video_id=NULL, match_score=NULL, stream_duration_sec=NULL,
             inference_time_ms=NULL, peak_rss_mb=NULL, error_message=NULL,
             created_at=excluded.created_at, updated_at=excluded.updated_at""",
        (run_id, track_id, MANUAL_PRIORITY, stamp, stamp))
    return {"run_id": run_id, "status": "queued"}


@router.post("/preview")
def preview(track_id: str, body: Link, request: Request) -> dict:
    uid = active_user_id(request)
    with db_of(request).session() as db:
        track = _track(db, track_id, uid)
        _can_select(track)
    try:
        video_id = streamer.youtube_video_id(body.link)
    except streamer.ManualVideoError as error:
        raise HTTPException(422, str(error)) from None
    lock = request.app.state.jobs.lock("youtube-source-preview")
    if not lock.acquire(blocking=False):
        raise HTTPException(429, "Another video is being checked. Try again shortly.")
    try:
        info = streamer.manual_video_info(video_id)
    except streamer.ManualVideoError as error:
        raise HTTPException(422, str(error)) from None
    finally:
        lock.release()

    title = str(info.get("title") or "YouTube video")[:300]
    channel = str(info.get("channel") or info.get("uploader") or "")[:300]
    duration_ms = round(float(info["duration"]) * 1000)
    artists = [a["name"] for a in json.loads(track["artists_json"] or "[]")]
    title_tokens = streamer.tokens(track["title"])
    artist_tokens = streamer.tokens(artists[0] if artists else track["artists"])
    warnings = []
    if title_tokens and not title_tokens <= streamer.tokens(title):
        warnings.append("The video title may differ from the Spotify track.")
    if artist_tokens and not artist_tokens <= streamer.tokens(f"{title} {channel}"):
        warnings.append("The Spotify artist is missing from the video title or channel.")
    if track["duration_ms"] and abs(duration_ms - track["duration_ms"]) > streamer.DURATION_TOLERANCE * 1000:
        warnings.append("The video and Spotify track differ in length by more than seven seconds.")
    return {
        "preview": _signer(request).dumps([uid, track_id, track["run_id"], video_id, title]),
        "title": title, "channel": channel, "duration_ms": duration_ms, "warnings": warnings,
        "thumbnail": f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg" if info.get("thumbnail") else None,
    }


@router.put("")
def select(track_id: str, body: Confirmation, request: Request) -> dict:
    uid = active_user_id(request)
    try:
        user, track, run_id, video_id, title = _signer(request).loads(body.preview, max_age=PREVIEW_SECONDS)
    except BadData:
        raise HTTPException(422, "This preview expired or is invalid. Check the link again.") from None
    if (user, track) != (uid, track_id):
        raise HTTPException(422, "Check the link for this track before confirming.")
    stamp = now()
    with db_of(request).session() as db:
        db.execute("BEGIN IMMEDIATE")
        row = _track(db, track_id, uid)
        _can_select(row)
        if row["run_id"] != run_id:
            raise HTTPException(409, "The analysis changed. Check the link again.")
        db.execute(
            """INSERT INTO track_manual_audio_sources(track_id, video_id, title, selected_at) VALUES (?, ?, ?, ?)
               ON CONFLICT(track_id) DO UPDATE SET video_id=excluded.video_id, title=excluded.title,
                 selected_at=excluded.selected_at""", (track_id, video_id, title, stamp))
        return _requeue(db, track_id, stamp)


@router.post("/{action}")
def edit(track_id: str, action: str, body: SourceEdit, request: Request) -> dict:
    if action not in {"remove", "retry"}:
        raise HTTPException(404)
    uid = active_user_id(request)
    with db_of(request).session() as db:
        db.execute("BEGIN IMMEDIATE")
        row = _track(db, track_id, uid)
        if not row["manual_video_id"] or row["run_id"] != body.run_id:
            raise HTTPException(409, "The selected source changed. Reopen the track and try again.")
        if action == "remove":
            db.execute("DELETE FROM track_manual_audio_sources WHERE track_id=?", (track_id,))
        elif row["status"] not in {"unmatched", "failed"}:
            raise HTTPException(409, "Only an unsuccessful analysis can be retried.")
        return _requeue(db, track_id, now())
