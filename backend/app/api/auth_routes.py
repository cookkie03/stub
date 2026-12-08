"""OAuth endpoints (docs/AUTH.md): web PKCE flow, manual paste flow, profiles, logout."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from .. import auth
from .deps import db_of, settings_of

router = APIRouter()


class ManualComplete(BaseModel):
    session_token: str
    callback_url_or_code: str


@router.get("/auth/login")
def login(request: Request):
    settings = settings_of(request)
    if not settings.spotify_ready:
        raise HTTPException(503, "Configura SPOTIFY_CLIENT_ID nel file .env")
    state, url = auth.start(settings, db_of(request), settings.spotify_redirect_uri, "web")
    request.session["spotify_oauth_state"] = state
    return RedirectResponse(url)


@router.get("/auth/callback")
def callback(request: Request, code: str | None = None, state: str | None = None, error: str | None = None):
    if error:
        return RedirectResponse(f"/?spotify_error={'access_denied' if error == 'access_denied' else 'error'}")
    expected = request.session.pop("spotify_oauth_state", None)
    if not code or not state:
        raise HTTPException(400, "Callback OAuth incompleta: mancano code o state")
    # Web flow: state must match this browser's session. A state created by the manual
    # flow is also accepted (the loopback redirect may land here on the host itself).
    if state != expected and not _is_manual_state(request, state):
        raise HTTPException(400, "Stato OAuth non valido")
    request.session["spotify_id"] = auth.complete(settings_of(request), db_of(request), state, code)
    return RedirectResponse("/")


def _is_manual_state(request: Request, state: str) -> bool:
    with db_of(request).session() as db:
        return db.execute("SELECT 1 FROM oauth_pending WHERE state=? AND flow='manual'", (state,)).fetchone() is not None


@router.post("/auth/manual/start")
def manual_start(request: Request) -> dict:
    settings = settings_of(request)
    state, url = auth.start(settings, db_of(request), settings.manual_redirect_uri, "manual")
    return {"auth_url": url, "session_token": state, "redirect_uri": settings.manual_redirect_uri,
            "expires_in": int(auth.PENDING_TTL.total_seconds())}


@router.post("/auth/manual/complete")
def manual_complete(body: ManualComplete, request: Request) -> dict:
    code, state, error = auth.extract_callback(body.callback_url_or_code)
    if error:
        raise HTTPException(400, f"Spotify ha negato l'accesso: {error}")
    if not code:
        raise HTTPException(422, "Non trovo il parametro code: incolla l'URL completo della barra degli indirizzi")
    if state and state != body.session_token:
        raise HTTPException(400, "L'URL incollato appartiene a un'altra richiesta di accesso")
    spotify_id = auth.complete(settings_of(request), db_of(request), body.session_token, code)
    request.session["spotify_id"] = spotify_id
    return {"ok": True, "spotify_id": spotify_id}


@router.post("/auth/logout")
def logout(request: Request) -> dict:
    request.session.clear()
    return {"ok": True}


@router.get("/api/session")
def session(request: Request) -> dict:
    user = auth.load_user(db_of(request), request.session.get("spotify_id"))
    public = {k: user[k] for k in ("spotify_id", "display_name", "image_url", "updated_at")} if user else None
    return {"configured": settings_of(request).spotify_ready, "user": public}


@router.get("/api/profiles")
def profiles(request: Request) -> dict:
    with db_of(request).session() as db:
        users = [dict(row) for row in db.execute(
            "SELECT spotify_id, display_name, image_url, updated_at FROM spotify_users ORDER BY updated_at DESC")]
    return {"active": request.session.get("spotify_id"), "profiles": users}


@router.post("/api/profiles/{spotify_id}/activate")
def activate_profile(spotify_id: str, request: Request) -> dict:
    if not auth.load_user(db_of(request), spotify_id):
        raise HTTPException(404, "Profilo Spotify non trovato")
    request.session["spotify_id"] = spotify_id
    return {"ok": True}
