"""Shared request helpers: settings, database and the active Spotify user."""
from __future__ import annotations

from fastapi import HTTPException, Request

from .. import auth
from ..config import Settings
from ..db import Database
from ..spotify_client import SpotifyClient


def settings_of(request: Request) -> Settings:
    return request.app.state.settings


def db_of(request: Request) -> Database:
    return request.app.state.db


def active_user_id(request: Request) -> str:
    """Session user; on a single-profile install the only profile is implied (tailnet-only app)."""
    spotify_id = request.session.get("spotify_id")
    if spotify_id and auth.load_user(db_of(request), spotify_id):
        return spotify_id
    with db_of(request).session() as db:
        users = db.execute("SELECT spotify_id FROM spotify_users LIMIT 2").fetchall()
    if len(users) == 1:
        return users[0][0]
    raise HTTPException(401, "Log in with Spotify")


def client_of(request: Request, user_id: str) -> SpotifyClient:
    return auth.client_for(settings_of(request), db_of(request), user_id)
