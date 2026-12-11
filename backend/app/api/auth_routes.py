"""OAuth endpoints (docs/AUTH.md): web PKCE flow, manual paste flow, profiles, logout."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from .. import auth
from .deps import db_of, settings_of

router = APIRouter()


class SpotifyApp(BaseModel):
    client_id: str


def web_redirect_uri(request: Request) -> str:
    """The callback at the address the app is opened at, unless the environment pins one (D040).
    Tailscale Serve terminates TLS and forwards plain HTTP, so *.ts.net is always https."""
    pinned = settings_of(request).spotify_redirect_uri
    if pinned:
        return pinned
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    if host.split(":")[0].endswith(".ts.net"):
        proto = "https"
    return f"{proto}://{host}/auth/callback"


class ManualComplete(BaseModel):
    session_token: str
    callback_url_or_code: str


@router.get("/auth/login")
def login(request: Request):
    settings = settings_of(request)
    if not auth.client_id(settings, db_of(request)):
        return RedirectResponse("/")  # the Connect screen asks for the Client ID
    state, url = auth.start(settings, db_of(request), web_redirect_uri(request), "web")
    request.session["spotify_oauth_state"] = state
    return RedirectResponse(url)


@router.get("/auth/callback")
def callback(request: Request, code: str | None = None, state: str | None = None, error: str | None = None):
    if error:
        return RedirectResponse(f"/?spotify_error={'access_denied' if error == 'access_denied' else 'error'}")
    expected = request.session.pop("spotify_oauth_state", None)
    if not code or not state:
        raise HTTPException(400, "Incomplete OAuth callback: code or state missing")
    # Web flow: state must match this browser's session. A state created by the manual
    # flow is also accepted (the loopback redirect may land here on the host itself).
    if state != expected and not _is_manual_state(request, state):
        raise HTTPException(400, "Invalid OAuth state")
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
        raise HTTPException(400, f"Spotify denied access: {error}")
    if not code:
        raise HTTPException(422, "No code parameter found: paste the full URL from the address bar")
    if state and state != body.session_token:
        raise HTTPException(400, "The pasted URL belongs to a different login request")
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
    settings, db = settings_of(request), db_of(request)
    source = auth.client_id_source(settings, db)
    return {"configured": source is not None, "user": public, "spotify_app": {
        "client_id": auth.client_id(settings, db) or None, "source": source,
        "redirect_uri": web_redirect_uri(request), "manual_redirect_uri": settings.manual_redirect_uri}}


def _anyone_connected(db) -> bool:
    with db.session() as conn:
        return conn.execute("SELECT 1 FROM spotify_users LIMIT 1").fetchone() is not None


@router.put("/api/spotify-app")
def set_spotify_app(body: SpotifyApp, request: Request) -> dict:
    """Store the Client ID from the UI. Open until a first account connects (so a typo can be fixed);
    afterwards only a logged-in session may change it."""
    settings, db = settings_of(request), db_of(request)
    source = auth.client_id_source(settings, db)
    if source == "env":
        raise HTTPException(409, "The Client ID is pinned by the SPOTIFY_CLIENT_ID environment variable")
    if source and _anyone_connected(db) and not auth.load_user(db, request.session.get("spotify_id")):
        raise HTTPException(401, "Log in to change the Client ID")
    return {"client_id": auth.save_client_id(db, body.client_id)}


@router.get("/api/profiles")
def profiles(request: Request) -> dict:
    with db_of(request).session() as db:
        users = [dict(row) for row in db.execute(
            "SELECT spotify_id, display_name, image_url, updated_at FROM spotify_users ORDER BY updated_at DESC")]
    return {"active": request.session.get("spotify_id"), "profiles": users}


@router.post("/api/profiles/{spotify_id}/activate")
def activate_profile(spotify_id: str, request: Request) -> dict:
    if not auth.load_user(db_of(request), spotify_id):
        raise HTTPException(404, "Spotify profile not found")
    request.session["spotify_id"] = spotify_id
    return {"ok": True}
