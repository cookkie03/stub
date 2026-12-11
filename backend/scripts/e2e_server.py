"""Run the real app against the in-process fake Spotify, for Playwright and demos.

Never talks to Spotify: ``spotify_client.urlopen`` is replaced by the fake before the
app starts. ``GET /__e2e/login`` logs the browser in through the real PKCE callback.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import uvicorn  # noqa: E402
from fastapi import APIRouter, Request  # noqa: E402
from fastapi.responses import RedirectResponse  # noqa: E402

from backend.app import auth, spotify_client  # noqa: E402
from backend.app.audio import snippet, streamer  # noqa: E402
from backend.app.config import Settings  # noqa: E402
from backend.app.main import create_app  # noqa: E402
from tests.fakes.scenario import seeded_fake  # noqa: E402


def _offline(video_id: str):
    raise streamer.StreamError("offline e2e server")


def build(port: int):
    fake = seeded_fake()
    spotify_client.urlopen = fake.urlopen
    data_dir = Path(tempfile.mkdtemp(prefix="curator-e2e-"))
    settings = Settings(data_dir=data_dir, static_dir=ROOT / "dist", spotify_client_id="e2e-client",
                        spotify_redirect_uri=f"http://127.0.0.1:{port}/auth/callback", session_secret="e2e")  # noqa: S106
    app = create_app(settings)
    snippet.cache = snippet.UrlCache(_offline)  # never reach YouTube from the e2e; the browser stubs snippets
    e2e = APIRouter()

    @e2e.get("/__e2e/login", include_in_schema=False)
    def e2e_login(request: Request):
        # Reuse the real flow: start PKCE, approve the authorize URL on the fake, hit the callback.
        state, url = auth.start(settings, app.state.db, settings.spotify_redirect_uri, "web")
        request.session["spotify_oauth_state"] = state
        code = fake.approve(url)
        return RedirectResponse(f"/auth/callback?code={code}&state={state}")

    @e2e.post("/__e2e/analyze", include_in_schema=False)
    def e2e_analyze():
        # Synthetic audio features for every queued track, through the real worker store path.
        from backend.app import proposals
        from backend.app.audio import worker

        counts = worker.drain(settings, app.state.db, runner=synthetic_result_for_job, throttle=0)
        with app.state.db.session() as db:
            users = [r[0] for r in db.execute("SELECT spotify_id FROM spotify_users")]
        created = sum(proposals.regenerate(app.state.db, u) or 0 for u in users)
        return {"analysis": counts, "proposals": created}

    def synthetic_result_for_job(job):
        from tests.fakes.scenario import synthetic_result

        return synthetic_result(job["track"])

    @e2e.post("/__e2e/remote-add", include_in_schema=False)
    async def e2e_remote_add(request: Request):
        # Someone adds the proposal's track to its target from the Spotify app (apply conflict).
        body = await request.json()
        with app.state.db.session() as db:
            row = db.execute("""SELECT p.spotify_id, q.track_id FROM proposals q JOIN playlists p ON p.id=q.target_playlist_id
                                WHERE q.id=?""", (body["proposal_id"],)).fetchone()
        entries = [*fake.saved, *(e for pl in fake.playlists.values() for e in pl.items)]
        track = next(e["track"] for e in entries if e["track"]["id"] == row["track_id"])
        fake.remote_add(row["spotify_id"], track)
        return {"ok": True}

    @e2e.get("/__e2e/state", include_in_schema=False)
    def e2e_state():
        with app.state.db.session() as db:
            ids = dict(db.execute("SELECT spotify_id, id FROM playlists WHERE kind='playlist'").fetchall())
        return {"playlists": {ids[pid]: fake.playlist_track_ids(pid) for pid in fake.playlists if pid in ids}}

    app.router.routes[0:0] = e2e.routes  # ahead of the SPA static mount at "/"
    app.state.fake = fake
    return app


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    uvicorn.run(build(port), host="127.0.0.1", port=port, log_level="warning")
