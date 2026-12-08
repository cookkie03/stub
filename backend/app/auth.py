"""Spotify OAuth (PKCE) and token lifecycle; tokens live only in ``spotify_users``."""
from __future__ import annotations

import base64
import hashlib
import secrets
import sqlite3
from datetime import UTC, datetime
from urllib.parse import urlencode

from . import spotify_client as spotify
from .config import Settings
from .db import Database, now

SCOPES = " ".join([
    "user-read-private", "user-read-email", "user-library-read",
    "playlist-read-private", "playlist-read-collaborative",
    "playlist-modify-private", "playlist-modify-public",
])


class AuthError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


def authorize_url(settings: Settings, redirect_uri: str, state: str, challenge: str) -> str:
    query = urlencode({
        "client_id": settings.spotify_client_id, "response_type": "code", "redirect_uri": redirect_uri,
        "scope": SCOPES, "state": state, "code_challenge_method": "S256", "code_challenge": challenge,
        "show_dialog": "true",
    })
    return f"{spotify.AUTHORIZE_URL}?{query}"


def _expiry(seconds: int) -> str:
    return datetime.fromtimestamp(datetime.now().timestamp() + seconds, UTC).isoformat()


def exchange_code(settings: Settings, db: Database, code: str, verifier: str, redirect_uri: str) -> str:
    """Trade an authorization code for tokens, store the user and return its Spotify id."""
    token = spotify.call(spotify.TOKEN_URL, form={
        "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
        "client_id": settings.spotify_client_id, "code_verifier": verifier,
    })
    profile = spotify.call(f"{spotify.API_BASE}/me", token=token["access_token"])
    image = next((item.get("url") for item in profile.get("images", []) if item.get("url")), None)
    with db.session() as conn:
        conn.execute(
            """INSERT INTO spotify_users(spotify_id, display_name, email, image_url, access_token, refresh_token, expires_at, scopes, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(spotify_id) DO UPDATE SET display_name=excluded.display_name, email=excluded.email,
                 image_url=excluded.image_url, access_token=excluded.access_token,
                 refresh_token=COALESCE(excluded.refresh_token, spotify_users.refresh_token),
                 expires_at=excluded.expires_at, scopes=excluded.scopes, updated_at=excluded.updated_at""",
            (profile["id"], profile.get("display_name") or profile["id"], profile.get("email"), image,
             token["access_token"], token.get("refresh_token"), _expiry(token.get("expires_in", 3600)),
             token.get("scope", ""), now()),
        )
    return profile["id"]


def load_user(db: Database, spotify_id: str | None) -> sqlite3.Row | None:
    if not spotify_id:
        return None
    with db.session() as conn:
        return conn.execute("SELECT * FROM spotify_users WHERE spotify_id = ?", (spotify_id,)).fetchone()


def access_token(settings: Settings, db: Database, user: sqlite3.Row) -> str:
    expires_at = datetime.fromisoformat(user["expires_at"])
    if expires_at > datetime.now(UTC).replace(microsecond=0):
        return user["access_token"]
    if not user["refresh_token"] or not settings.spotify_client_id:
        raise AuthError(401, "Token Spotify scaduto: accedi di nuovo")
    refreshed = spotify.call(spotify.TOKEN_URL, form={
        "grant_type": "refresh_token", "refresh_token": user["refresh_token"], "client_id": settings.spotify_client_id,
    })
    with db.session() as conn:
        conn.execute(
            "UPDATE spotify_users SET access_token=?, refresh_token=?, expires_at=?, updated_at=? WHERE spotify_id=?",
            (refreshed["access_token"], refreshed.get("refresh_token", user["refresh_token"]),
             _expiry(refreshed.get("expires_in", 3600)), now(), user["spotify_id"]),
        )
    return refreshed["access_token"]
