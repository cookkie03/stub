"""Spotify OAuth 2.0 with PKCE (docs/AUTH.md, D009/D019/D020).

Tokens live only in ``spotify_users`` (D020). Pending authorizations live in
``oauth_pending`` keyed by ``state`` so the web flow, the manual paste flow and the
CLI share the same code path.
"""
from __future__ import annotations

import base64
import hashlib
import re
import secrets
import sqlite3
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlencode, urlparse

from . import spotify_client as spotify
from .config import Settings
from .db import Database, now

SCOPES = " ".join([
    "user-read-private", "user-library-read", "user-library-modify",
    "playlist-read-private", "playlist-read-collaborative",
    "playlist-modify-private", "playlist-modify-public",
])
REFRESH_MARGIN = timedelta(seconds=120)
PENDING_TTL = timedelta(minutes=15)


CLIENT_ID_KEY = "spotify_client_id"
CLIENT_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")


def stored_client_id(db: Database) -> str:
    with db.session() as conn:
        row = conn.execute("SELECT value FROM app_config WHERE key = ?", (CLIENT_ID_KEY,)).fetchone()
    return row["value"] if row else ""


def client_id(settings: Settings, db: Database) -> str:
    """The Spotify app Client ID: the environment wins, else the one set from the UI (D040)."""
    return settings.spotify_client_id or stored_client_id(db)


def client_id_source(settings: Settings, db: Database) -> str | None:
    if settings.spotify_client_id:
        return "env"
    return "app" if stored_client_id(db) else None


def save_client_id(db: Database, value: str) -> str:
    value = value.strip().lower()
    if not CLIENT_ID_PATTERN.match(value):
        raise AuthError(400, "A Spotify Client ID is 32 characters, 0-9 and a-f")
    with db.session() as conn:
        conn.execute("""INSERT INTO app_config(key, value, updated_at) VALUES (?, ?, ?)
                        ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at""",
                     (CLIENT_ID_KEY, value, now()))
    return value


class AuthError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def pkce_pair() -> tuple[str, str]:
    """128-char verifier (RFC 7636 max) and its S256 challenge."""
    verifier = secrets.token_urlsafe(128)[:128]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
    return verifier, challenge


def authorize_url(client: str, redirect_uri: str, state: str, challenge: str) -> str:
    query = urlencode({
        "client_id": client, "response_type": "code", "redirect_uri": redirect_uri,
        "scope": SCOPES, "state": state, "code_challenge_method": "S256", "code_challenge": challenge,
        "show_dialog": "true",
    })
    return f"{spotify.AUTHORIZE_URL}?{query}"


def start(settings: Settings, db: Database, redirect_uri: str, flow: str) -> tuple[str, str]:
    """Create a pending authorization; returns ``(state, authorize_url)``."""
    client = client_id(settings, db)
    if not client:
        raise AuthError(503, "Add the Spotify app Client ID first")
    state = secrets.token_urlsafe(24)
    verifier, challenge = pkce_pair()
    with db.session() as conn:
        conn.execute("DELETE FROM oauth_pending WHERE created_at < ?", ((datetime.now(UTC) - PENDING_TTL).isoformat(),))
        conn.execute("INSERT INTO oauth_pending(state, verifier, redirect_uri, flow, created_at) VALUES (?, ?, ?, ?, ?)",
                     (state, verifier, redirect_uri, flow, now()))
    return state, authorize_url(client, redirect_uri, state, challenge)


def extract_callback(pasted: str) -> tuple[str | None, str | None, str | None]:
    """Tolerantly pull ``(code, state, error)`` from a pasted URL, query string or bare code."""
    text = (pasted or "").strip().strip("'\"<>")
    if not text:
        return None, None, None
    if "?" in text or "=" in text or "://" in text:
        query = urlparse(text).query if "://" in text or text.startswith("/") else text.lstrip("?")
        if "#" in query:
            query = query.split("#", 1)[0]
        params = {k: v[0].strip() for k, v in parse_qs(query).items() if v and v[0].strip()}
        return params.get("code"), params.get("state"), params.get("error")
    return (text if " " not in text else None), None, None


def complete(settings: Settings, db: Database, state: str, code: str) -> str:
    """Finish a pending authorization; returns the Spotify user id."""
    with db.session() as conn:
        pending = conn.execute("SELECT * FROM oauth_pending WHERE state = ?", (state,)).fetchone()
        if pending:
            conn.execute("DELETE FROM oauth_pending WHERE state = ?", (state,))
    if not pending:
        raise AuthError(400, "OAuth state invalid or already used: start the login again")
    if datetime.fromisoformat(pending["created_at"]) < datetime.now(UTC) - PENDING_TTL:
        raise AuthError(400, "Login request expired: start the login again")
    return exchange_code(settings, db, code, pending["verifier"], pending["redirect_uri"])


def _expiry(seconds: int) -> str:
    return (datetime.now(UTC) + timedelta(seconds=int(seconds))).isoformat()


def exchange_code(settings: Settings, db: Database, code: str, verifier: str, redirect_uri: str) -> str:
    token = spotify.call(spotify.TOKEN_URL, form={
        "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
        "client_id": client_id(settings, db), "code_verifier": verifier,
    })
    profile = spotify.call(f"{spotify.API_BASE}/me", token=token["access_token"])
    image = next((item.get("url") for item in profile.get("images", []) if item.get("url")), None)
    with db.session() as conn:
        conn.execute(
            """INSERT INTO spotify_users(spotify_id, display_name, email, image_url, access_token, refresh_token,
                 expires_at, scopes, created_at, updated_at)
               VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(spotify_id) DO UPDATE SET display_name=excluded.display_name, image_url=excluded.image_url,
                 access_token=excluded.access_token,
                 refresh_token=COALESCE(excluded.refresh_token, spotify_users.refresh_token),
                 expires_at=excluded.expires_at, scopes=excluded.scopes, updated_at=excluded.updated_at""",
            (profile["id"], profile.get("display_name") or profile["id"], image, token["access_token"],
             token.get("refresh_token"), _expiry(token.get("expires_in", 3600)), token.get("scope", ""), now(), now()),
        )
    return profile["id"]


def load_user(db: Database, spotify_id: str | None) -> sqlite3.Row | None:
    if not spotify_id:
        return None
    with db.session() as conn:
        return conn.execute("SELECT * FROM spotify_users WHERE spotify_id = ?", (spotify_id,)).fetchone()


def access_token(settings: Settings, db: Database, spotify_id: str, force_refresh: bool = False) -> str:
    """Current access token, refreshed when it expires within 120 s (or on demand after a 401)."""
    user = load_user(db, spotify_id)
    if not user:
        raise AuthError(401, "Spotify profile not found")
    if not force_refresh and datetime.fromisoformat(user["expires_at"]) > datetime.now(UTC) + REFRESH_MARGIN:
        return user["access_token"]
    client = client_id(settings, db)
    if not user["refresh_token"] or not client:
        raise AuthError(401, "Spotify token expired: log in again")
    try:
        refreshed = spotify.call(spotify.TOKEN_URL, form={
            "grant_type": "refresh_token", "refresh_token": user["refresh_token"], "client_id": client,
        })
    except spotify.SpotifyError as error:
        if error.upstream == 400:
            raise AuthError(401, "Spotify authorization revoked: log in again") from error
        raise
    with db.session() as conn:
        conn.execute(
            "UPDATE spotify_users SET access_token=?, refresh_token=?, expires_at=?, updated_at=? WHERE spotify_id=?",
            (refreshed["access_token"], refreshed.get("refresh_token") or user["refresh_token"],
             _expiry(refreshed.get("expires_in", 3600)), now(), spotify_id),
        )
    return refreshed["access_token"]


def client_for(settings: Settings, db: Database, spotify_id: str) -> spotify.SpotifyClient:
    return spotify.SpotifyClient(lambda force: access_token(settings, db, spotify_id, force))
