"""Deck listening: a 30 s snippet of a track, streamed and never stored (D038)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from ..audio import snippet as snippet_mod
from .deps import active_user_id, db_of

router = APIRouter(prefix="/api")


def _video_id(request: Request, track_id: str) -> str:
    active_user_id(request)
    with db_of(request).session() as db:
        row = db.execute("SELECT ytdlp_video_id FROM tracks WHERE id=?", (track_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Track not found")
    if not row[0]:
        raise HTTPException(404, "No snippet for this track yet")
    return row[0]


def _relay(first: bytes, chunks):
    try:
        yield first
        yield from chunks
    finally:
        chunks.close()  # kills ffmpeg if the listener swiped away mid-snippet


def _open(video_id: str):
    """Resolve (cached) and start ffmpeg; an expired URL gets one fresh resolution."""
    for _ in range(2):
        url, headers, duration = snippet_mod.cache.get(video_id)
        chunks = snippet_mod.stream(url, headers, duration)
        first = next(chunks, b"")
        if first:
            return _relay(first, chunks)
        chunks.close()
        snippet_mod.cache.forget(video_id)
    raise snippet_mod.SnippetUnavailable("ffmpeg produced no audio")


@router.get("/tracks/{track_id}/snippet")
async def snippet(request: Request, track_id: str):
    video_id = _video_id(request, track_id)
    try:
        body = await run_in_threadpool(_open, video_id)
    except snippet_mod.SnippetUnavailable as exc:
        raise HTTPException(404, "Snippet unavailable") from exc
    return StreamingResponse(body, media_type="audio/mpeg",
                             headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/tracks/{track_id}/snippet/prepare")
async def prepare(request: Request, track_id: str) -> dict:
    try:
        video_id = _video_id(request, track_id)
    except HTTPException as exc:
        if exc.status_code == 404:
            return {"ready": False, "available": False}
        raise
    return {"ready": await run_in_threadpool(snippet_mod.cache.prepare, video_id), "available": True}
