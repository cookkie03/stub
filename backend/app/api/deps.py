"""Shared request helpers: settings, database and the active Spotify user."""
from __future__ import annotations

import sqlite3

from fastapi import HTTPException, Request

from .. import auth
from ..config import Settings
from ..db import Database


def settings_of(request: Request) -> Settings:
    return request.app.state.settings


def db_of(request: Request) -> Database:
    return request.app.state.db


def active_user(request: Request) -> sqlite3.Row:
    spotify_id = request.session.get("spotify_id")
    if not spotify_id:
        raise HTTPException(401, "Accedi con Spotify prima del sync")
    user = auth.load_user(db_of(request), spotify_id)
    if not user:
        raise HTTPException(401, "Profilo Spotify non trovato")
    return user


def active_token(request: Request, user: sqlite3.Row) -> str:
    return auth.access_token(settings_of(request), db_of(request), user)
