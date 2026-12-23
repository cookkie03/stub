"""Application wiring only: settings, middleware, routers, background jobs, static files."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import mcp_server, runtime
from .api import (
    audio_source,
    auth_routes,
    classification,
    doubles,
    feedback,
    health,
    library,
    library_facets,
    matches,
    proposals,
    sets,
    snippet,
)
from .config import Settings, load_settings
from .db import Database
from .scheduler import Jobs
from .security import CsrfMiddleware, install_error_handlers


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    runtime.configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.db.initialize()
        if settings.scheduler_enabled:
            runtime.start(settings, app.state.db, app.state.jobs)
        async with agents.run(app):
            yield
        app.state.jobs.stop()

    app = FastAPI(title="Spotify Curator", version="1.0.0", lifespan=lifespan)
    app.state.settings, app.state.db, app.state.jobs = settings, Database(settings.db_path), Jobs()
    app.add_middleware(CsrfMiddleware)
    app.add_middleware(SessionMiddleware, secret_key=settings.session_secret, https_only=settings.secure_cookies,
                       same_site="lax", session_cookie="curator_session", max_age=60 * 60 * 24 * 30)
    if settings.allowed_hosts:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts))
    install_error_handlers(app)
    for module in (health, auth_routes, library, library_facets, proposals, matches, feedback, classification, audio_source, snippet, doubles, sets):
        app.include_router(module.router)
    agents = mcp_server.install(app, settings.data_dir)
    if settings.static_dir.exists():
        app.mount("/", StaticFiles(directory=settings.static_dir, html=True), name="web")
    return app


app = create_app()
