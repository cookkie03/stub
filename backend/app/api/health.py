"""Health endpoint: database, token, last sync and audio queue."""
from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from .. import auth
from .deps import db_of, settings_of

router = APIRouter()


@router.get("/api/health")
def health(request: Request):
    settings = settings_of(request)
    body: dict = {"status": "ok"}
    try:
        body["spotify"] = "configured" if auth.client_id(settings, db_of(request)) else "not_configured"
        with db_of(request).session() as db:
            body["db"] = {"ok": True, "schema_version": db.execute("PRAGMA user_version").fetchone()[0]}
            users = db.execute("SELECT spotify_id, expires_at, refresh_token IS NOT NULL AS refreshable FROM spotify_users").fetchall()
            body["token"] = {"profiles": len(users),
                             "refreshable": all(u["refreshable"] for u in users) if users else None,
                             "access_valid": any(datetime.fromisoformat(u["expires_at"]) > datetime.now(UTC) for u in users)}
            last = db.execute("SELECT status, started_at, completed_at, error FROM sync_runs ORDER BY started_at DESC LIMIT 1").fetchone()
            body["last_sync"] = dict(last) if last else None
            body["audio_queue"] = {r[0]: r[1] for r in db.execute("SELECT status, COUNT(*) FROM audio_analysis_runs GROUP BY status")}
    except Exception as error:
        body.update(status="error", db={"ok": False, "error": str(error)})
        return JSONResponse(body, status_code=503)
    body["scheduler"] = request.app.state.jobs.describe()["threads"]
    return body
