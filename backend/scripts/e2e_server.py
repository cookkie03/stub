"""Run the real app against the in-process fake Spotify, for Playwright and demos.

Never talks to Spotify: ``spotify_client.urlopen`` is replaced by the fake before the
app starts. ``GET /__e2e/login`` logs the browser in through the real PKCE callback.
"""
from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import uvicorn  # noqa: E402
from fastapi import APIRouter, Request  # noqa: E402
from fastapi.responses import RedirectResponse  # noqa: E402

from backend.app import auth, matching, sets_text, spotify_client  # noqa: E402
from backend.app.audio import snippet, streamer  # noqa: E402
from backend.app.config import Settings  # noqa: E402
from backend.app.main import create_app  # noqa: E402
from tests.fakes.scenario import seeded_fake  # noqa: E402
from tests.fakes.spotify import make_track  # noqa: E402


def _offline(video_id: str):
    raise streamer.StreamError("offline e2e server")


def build(port: int):
    fake = seeded_fake()
    spotify_client.urlopen = fake.urlopen
    data_dir = Path(tempfile.mkdtemp(prefix="curator-e2e-"))
    static_dir = data_dir / "dist"  # a copy, so that a test can publish a new version
    shutil.copytree(os.environ.get("CURATOR_STATIC_DIR", ROOT / "dist"), static_dir)
    settings = Settings(data_dir=data_dir, static_dir=static_dir, spotify_client_id="e2e-client",
                        spotify_redirect_uri=f"http://127.0.0.1:{port}/auth/callback", session_secret="e2e")  # noqa: S106
    # The seeded Targets sound nothing alike, so every track would get one card. The Deck specs need three: here any Target
    # is likely enough. The real rule is covered by tests/test_pairs.py.
    fitted = matching.load_weights()
    matching.load_weights = lambda: {**fitted, "admission": 0.0}
    app = create_app(settings)
    snippet.cache = snippet.UrlCache(_offline)  # never reach YouTube from the e2e; the browser stubs snippets
    e2e = APIRouter()
    claimed = {}

    def video_info(video_id):
        if video_id == "unavailable":
            raise streamer.StreamError("video removed")
        return {"id": video_id, "title": f"Fixture recording {video_id}", "channel": "Fixture channel",
                "duration": 300, "url": "https://media.example/audio", "acodec": "opus"}

    streamer._youtube_info = video_info

    # The sentence of a set, without the text model: a moment of "reading", then any fixed direction.
    said: dict[str, np.ndarray] = {}

    def read_sentence(text: str) -> np.ndarray:
        if text not in said:
            time.sleep(1.5)
            if "unreadable" in text:
                raise RuntimeError("no memory for the text model")
            vector = np.random.default_rng(len(text)).standard_normal(512).astype("<f4")
            said[text] = vector / np.linalg.norm(vector)
        return said[text]

    sets_text.available, sets_text.read, sets_text.is_kept = lambda: True, read_sentence, lambda text: text in said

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

    @e2e.post("/__e2e/audio-source/{track_id}/{action}", include_in_schema=False)
    def e2e_audio_source(track_id: str, action: str):
        from backend.app.audio import worker

        database = app.state.db
        if action in {"unmatched", "failed"}:
            with database.session() as db:
                db.execute("UPDATE audio_analysis_runs SET status=? WHERE track_id=?", (action, track_id))
        elif action == "claim":
            job = worker.next_job(database)
            assert job["track"]["id"] == track_id
            claimed[track_id] = job
        else:
            job = claimed.pop(track_id)
            if action == "finish":
                result = synthetic_result_for_job(job)
                if job["track"]["manual_video_id"]:
                    result.update(video_id=job["track"]["manual_video_id"], video_title=job["track"]["manual_video_title"])
            else:
                assert action == "unavailable"
                result = {"status": "failed", "error": "YouTube could not open this video."}
            worker.store(database, job, result)
        return {"ok": True}

    @e2e.post("/__e2e/strays/{action}", include_in_schema=False)
    def e2e_strays(action: str):
        # Tracks that sound like one Target, sitting in another: what a review of the Targets is meant to find.
        strays = [make_track(f"stray{i}", f"Stray Song {i}", ["Avicii"]) for i in range(1, 4)]
        for track in strays:
            for playlist_id in fake.playlists:
                fake.remote_remove(playlist_id, track["id"])
            if action == "add":
                fake.remote_add("p-groove", track)
        return {"ok": True}

    @e2e.post("/__e2e/release", include_in_schema=False)
    def e2e_release():
        """Publish a new build: the entry script has another name, and the old one is gone."""
        page, worker = static_dir / "index.html", static_dir / "sw.js"
        old = re.search(r"/assets/(index-[^\"]+\.js)", page.read_text())[1]
        new = f"index-next-{old.removeprefix('index-')}"
        (static_dir / "assets" / old).rename(static_dir / "assets" / new)
        for file in (page, *(static_dir / "assets").glob("*.js")):
            file.write_text(file.read_text().replace(old, new))
        worker.write_text(re.sub(r"'stub-(\w+)'", r"'stub-\1x'", worker.read_text(), count=1).replace(old, new))
        return {"entry": new}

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

    @e2e.post("/__e2e/doubles/{action}", include_in_schema=False)
    def e2e_doubles(action: str):
        """Two more playlists that share tracks, one with the same track twice; 'clear' takes them away again."""
        from tests.fakes.spotify import make_track

        if action == "clear":
            for pid in ("p-warm", "p-late"):
                fake.playlists.pop(pid, None)
        elif action == "lose":  # someone removes a track from the playlist that was going to keep it
            fake.remote_remove("p-warm", "tr0002")
        else:
            known = [e["track"] for e in fake.playlists["p-inbox"].items[:1] + fake.playlists["p-mainstage"].items[:5]]
            twins = [make_track("twin-a", "Paper Lanterns", ["Osei"], isrc="TWIN1", album="Corner Light", duration_ms=221_000),
                     make_track("twin-b", "Paper Lanterns", ["Osei"], isrc="TWIN2", album="Corner Light (Deluxe)", duration_ms=222_000)]
            fake.add_playlist("p-warm", "Warm-up", [*known, twins[0]])
            fake.add_playlist("p-late", "Late set", [known[5], *known[:5], twins[1], known[5]])
        return {"ok": True}

    @e2e.post("/__e2e/sets/{action}", include_in_schema=False)
    def e2e_sets(action: str):
        """What can go wrong while a set becomes a playlist."""
        if action == "lose-answer":  # the playlist is created, but Stub never hears about it
            fake.lost.append("/me/playlists")
        elif action == "break-filling":  # Spotify asks for a long pause once the playlist exists
            fake.fail(429, path_contains="/items", method="POST", retry_after=900)
        elif action == "heal":
            fake.faults.clear()
            fake.lost.clear()
        else:
            assert action == "clear"
            for pid in [p for p in fake.playlists if not p.startswith("p-")]:
                fake.playlists.pop(pid)
        return {"ok": True}

    @e2e.get("/__e2e/created", include_in_schema=False)
    def e2e_created():
        """The playlists made by the app itself, straight from the fake Spotify."""
        return {"playlists": [{"id": p.id, "name": p.name, "public": p.public, "tracks": fake.playlist_track_ids(p.id)}
                              for p in fake.playlists.values() if not p.id.startswith("p-")]}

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
