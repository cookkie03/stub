"""Library endpoints: health, bootstrap, inventory, sync, playlists, proposals, apply."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import apply as apply_mod
from .. import sync as sync_mod
from ..db import now
from .deps import active_token, active_user, db_of, settings_of

router = APIRouter()


class PlaylistPatch(BaseModel):
    enabled: bool


class PlaylistCreate(BaseModel):
    name: str
    detail: str = "Categoria personale"


class ProposalPatch(BaseModel):
    status: str | None = None
    destination: str | None = None


@router.get("/api/health")
def health(request: Request) -> dict:
    settings = settings_of(request)
    return {"status": "ok", "storage": str(settings.db_path), "spotify": "configured" if settings.spotify_ready else "not_configured"}


@router.get("/api/bootstrap")
def bootstrap(request: Request) -> dict:
    spotify_id = request.session.get("spotify_id")
    with db_of(request).session() as db:
        playlists = [dict(row) for row in db.execute("SELECT id, name, enabled, detail FROM playlists ORDER BY id")]
        if spotify_id:
            proposals = [dict(r) for r in db.execute("SELECT * FROM proposals WHERE spotify_user_id=? ORDER BY created_at DESC", (spotify_id,))]
        else:
            proposals = [dict(r) for r in db.execute("SELECT * FROM proposals WHERE reason='seed' ORDER BY id")]
    return {"playlists": playlists, "proposals": proposals, "mode": "spotify" if spotify_id else "demo"}


@router.get("/api/inventory")
def inventory(request: Request) -> dict:
    user = active_user(request)
    uid = user["spotify_id"]
    with db_of(request).session() as db:
        latest = db.execute("SELECT * FROM sync_runs WHERE spotify_user_id = ? ORDER BY started_at DESC LIMIT 1", (uid,)).fetchone()
        return {
            "last_sync": dict(latest) if latest else None,
            "saved_tracks": db.execute("SELECT COUNT(*) FROM spotify_tracks WHERE spotify_user_id = ?", (uid,)).fetchone()[0],
            "playlists": db.execute("SELECT COUNT(*) FROM spotify_playlists WHERE spotify_user_id = ?", (uid,)).fetchone()[0],
        }


@router.post("/api/sync")
def sync(request: Request) -> dict:
    user = active_user(request)
    return sync_mod.run_sync(db_of(request), user["spotify_id"], active_token(request, user))


@router.patch("/api/playlists/{playlist_id}")
def patch_playlist(playlist_id: int, body: PlaylistPatch, request: Request) -> dict:
    with db_of(request).session() as db:
        result = db.execute("UPDATE playlists SET enabled = ? WHERE id = ?", (body.enabled, playlist_id))
    if not result.rowcount:
        raise HTTPException(404, "Playlist non trovata")
    return {"ok": True}


@router.post("/api/playlists")
def create_playlist(body: PlaylistCreate, request: Request) -> dict:
    name = body.name.strip()
    if not name:
        raise HTTPException(422, "Il nome della categoria è obbligatorio")
    try:
        with db_of(request).session() as db:
            cursor = db.execute("INSERT INTO playlists(name, enabled, detail, created_at) VALUES (?, 1, ?, ?)",
                                (name, body.detail.strip() or "Categoria personale", now()))
    except sqlite3.IntegrityError as error:
        raise HTTPException(409, "Questa categoria esiste già") from error
    return {"id": cursor.lastrowid, "name": name}


@router.patch("/api/proposals/{proposal_id}")
def patch_proposal(proposal_id: int, body: ProposalPatch, request: Request) -> dict:
    if body.status and body.status not in {"pending", "approved", "rejected"}:
        raise HTTPException(422, "Stato non valido")
    with db_of(request).session() as db:
        if not db.execute("SELECT id FROM proposals WHERE id = ?", (proposal_id,)).fetchone():
            raise HTTPException(404, "Proposta non trovata")
        if body.status is not None:
            db.execute("UPDATE proposals SET status = ? WHERE id = ?", (body.status, proposal_id))
        if body.destination is not None:
            db.execute("UPDATE proposals SET destination = ? WHERE id = ?", (body.destination or None, proposal_id))
    return {"ok": True}


@router.post("/api/proposals/apply")
def apply(request: Request) -> dict:
    user = active_user(request)
    return apply_mod.apply_approved(db_of(request), user, active_token(request, user))
