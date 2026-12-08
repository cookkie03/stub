"""OAuth endpoints: web PKCE flow, profiles and logout."""
from __future__ import annotations

import secrets

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

from .. import auth
from .deps import db_of, settings_of

router = APIRouter()


@router.get("/auth/login")
def login(request: Request):
    settings = settings_of(request)
    if not settings.spotify_ready:
        raise HTTPException(503, "Configura SPOTIFY_CLIENT_ID e SPOTIFY_REDIRECT_URI")
    state = secrets.token_urlsafe(32)
    verifier, challenge = auth.pkce_pair()
    request.session["spotify_oauth_state"] = state
    request.session["spotify_oauth_verifier"] = verifier
    return RedirectResponse(auth.authorize_url(settings, settings.spotify_redirect_uri, state, challenge))


@router.get("/auth/callback")
def callback(request: Request, code: str | None = None, state: str | None = None, error: str | None = None):
    if error:
        return RedirectResponse("/?spotify_error=access_denied")
    verifier = request.session.pop("spotify_oauth_verifier", None)
    if not code or not verifier or not state or state != request.session.pop("spotify_oauth_state", None):
        raise HTTPException(400, "Stato OAuth non valido")
    settings = settings_of(request)
    if not settings.spotify_redirect_uri:
        raise HTTPException(503, "Redirect URI Spotify non configurata")
    request.session["spotify_id"] = auth.exchange_code(settings, db_of(request), code, verifier, settings.spotify_redirect_uri)
    return RedirectResponse("/")


@router.post("/auth/logout")
def logout(request: Request) -> dict:
    request.session.clear()
    return {"ok": True}


@router.get("/api/session")
def session(request: Request) -> dict:
    user = auth.load_user(db_of(request), request.session.get("spotify_id"))
    public = {k: user[k] for k in ("spotify_id", "display_name", "email", "image_url", "updated_at")} if user else None
    return {"configured": settings_of(request).spotify_ready, "user": public}


@router.get("/api/profiles")
def profiles(request: Request) -> dict:
    with db_of(request).session() as db:
        users = [dict(row) for row in db.execute(
            "SELECT spotify_id, display_name, email, image_url, updated_at FROM spotify_users ORDER BY updated_at DESC")]
    return {"active": request.session.get("spotify_id"), "profiles": users}


@router.post("/api/profiles/{spotify_id}/activate")
def activate_profile(spotify_id: str, request: Request) -> dict:
    if not auth.load_user(db_of(request), spotify_id):
        raise HTTPException(404, "Profilo Spotify non trovato")
    request.session["spotify_id"] = spotify_id
    return {"ok": True}
