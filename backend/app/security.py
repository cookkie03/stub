"""CSRF guard and error mapping.

Mutating requests must carry ``X-Curator-CSRF: 1``. Browsers cannot add a custom
header cross-site without a CORS preflight, and no cross-origin is allowed, so a
forged form post from another site is rejected. Together with ``SameSite=Lax``,
``HttpOnly`` and (in production) ``Secure`` session cookies.
"""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from .auth import AuthError
from .spotify_client import SpotifyError

SAFE = {"GET", "HEAD", "OPTIONS"}
BEARER_ONLY = "/mcp"  # never reads the session cookie: a bearer token no browser sends by itself guards it (D060)
HEADER = "x-curator-csrf"


class CsrfMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.method not in SAFE and request.url.path != BEARER_ONLY and request.headers.get(HEADER) != "1":
            return JSONResponse({"detail": "Richiesta rifiutata: header CSRF mancante"}, status_code=403)
        return await call_next(request)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(SpotifyError)
    @app.exception_handler(AuthError)
    async def upstream_error(_: Request, error: SpotifyError | AuthError) -> JSONResponse:
        headers = {"Retry-After": str(int(error.retry_after))} if getattr(error, "retry_after", None) else None
        return JSONResponse({"detail": error.detail}, status_code=error.status, headers=headers)
