"""Application wiring only: settings, middleware, routers, static files."""
from __future__ import annotations

import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from .api import auth_routes, legacy_audio, library
from .auth import AuthError
from .config import Settings, load_settings
from .db import Database
from .spotify_client import SpotifyError


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.db.initialize()
        yield

    app = FastAPI(title="Spotify Curator", version="0.3.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.db = Database(settings.db_path)
    app.add_middleware(SessionMiddleware, secret_key=settings.session_secret or secrets.token_urlsafe(32), https_only=False, same_site="lax")
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_methods=["*"], allow_headers=["*"])

    @app.exception_handler(SpotifyError)
    @app.exception_handler(AuthError)
    async def upstream_error(_: Request, error: SpotifyError | AuthError) -> JSONResponse:
        return JSONResponse({"detail": error.detail}, status_code=error.status)

    for module in (auth_routes, library, legacy_audio):
        app.include_router(module.router)
    if settings.static_dir.exists():
        app.mount("/", StaticFiles(directory=settings.static_dir, html=True), name="web")
    return app


app = create_app()
