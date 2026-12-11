"""Deck snippets (D038): window maths, the RAM-only URL cache, the endpoint, and zero storage."""
from __future__ import annotations

import shutil
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import numpy as np
import pytest

from backend.app.audio import snippet, streamer
from backend.app.db import now
from backend.scripts.generate_demo_audio import a_minor_groove, click_track, wav_bytes
from tests.test_audio import _snapshot, _WavHandler

HAS_FFMPEG = shutil.which(streamer.FFMPEG) is not None


def seed(database, track_id="t1", video_id="vid1"):
    stamp = now()
    with database.session() as db:
        db.execute("INSERT INTO tracks(id, title, artists, duration_ms, ytdlp_video_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                   (track_id, "Levels", "Avicii", 200_000, video_id, stamp, stamp))


def test_window_starts_past_the_intro_and_fits_short_tracks():
    assert snippet.window(200.0) == (80.0, 30.0)
    assert snippet.window(20.0) == (0.0, 20.0)
    assert snippet.window(0.0) == (0.0, 30.0)
    start, length = snippet.window(40.0)
    assert start + length <= 40.0


def test_url_cache_expires_evicts_and_rate_limits_prepare():
    calls, clock = [], [0.0]
    cache = snippet.UrlCache(lambda vid: calls.append(vid) or (f"u-{vid}", {}, 100.0), ttl=10, size=2, clock=lambda: clock[0])
    assert cache.get("a")[0] == "u-a" and cache.get("a")[0] == "u-a" and calls == ["a"]
    clock[0] = 11
    cache.get("a")
    assert calls == ["a", "a"]
    cache.get("b"), cache.get("c")
    assert cache.peek("a") is None  # least recently used went first
    clock[0] = 20
    assert cache.prepare("d") is True
    clock[0] = 21
    assert cache.prepare("e") is False  # too soon after the last resolution
    assert cache.prepare("d") is True   # cached: no resolution needed


def test_url_cache_turns_resolver_errors_into_unavailable():
    def boom(vid):
        raise streamer.StreamError("gone")
    with pytest.raises(snippet.SnippetUnavailable):
        snippet.UrlCache(boom).get("x")


def test_ffmpeg_args_fade_and_encode_to_stdout():
    args = snippet.ffmpeg_args("http://x/a", {"User-Agent": "t"}, 80.0, 30.0)
    assert args[-1] == "pipe:1" and "libmp3lame" in args and "-ss" in args
    assert any(a.startswith("afade=t=in") and "st=29.40" in a for a in args)


def test_snippet_endpoint_needs_a_matched_track(logged_in, database):
    seed(database, "t1", None)
    assert logged_in.get("/api/tracks/nope/snippet").status_code == 404
    assert logged_in.get("/api/tracks/t1/snippet").status_code == 404
    assert logged_in.post("/api/tracks/t1/snippet/prepare").json() == {"ready": False, "available": False}


def test_snippet_endpoint_requires_login(client, database):
    seed(database)
    assert client.get("/api/tracks/t1/snippet").status_code == 401


def test_unresolvable_snippet_is_a_404(logged_in, database, monkeypatch):
    seed(database)
    def boom(vid):
        raise streamer.StreamError("gone")
    monkeypatch.setattr(snippet, "cache", snippet.UrlCache(boom))
    assert logged_in.get("/api/tracks/t1/snippet").status_code == 404


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg not installed")
def test_snippet_streams_mp3_and_writes_nothing(logged_in, database, settings, tmp_path, monkeypatch):
    signal = 0.6 * click_track(124.0, seconds=120.0) + 0.3 * a_minor_groove(seconds=120.0)
    _WavHandler.payload = wav_bytes(signal.astype(np.float32))
    server = ThreadingHTTPServer(("127.0.0.1", 0), _WavHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/audio.wav"
    private_tmp = tmp_path / "tmpdir"
    private_tmp.mkdir()
    monkeypatch.setenv("TMPDIR", str(private_tmp))
    resolved = []
    monkeypatch.setattr(snippet, "cache", snippet.UrlCache(lambda vid: resolved.append(vid) or (url, {"User-Agent": "test"}, 120.0)))
    seed(database)

    roots = [settings.data_dir, Path("/tmp"), Path("/dev/shm"), private_tmp]
    before = _snapshot(*roots)
    try:
        assert logged_in.post("/api/tracks/t1/snippet/prepare").json() == {"ready": True, "available": True}
        response = logged_in.get("/api/tracks/t1/snippet")
    finally:
        server.shutdown()
    after = _snapshot(*roots)

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "audio/mpeg" and response.headers["cache-control"] == "no-store"
    body = response.content
    assert body[:3] == b"ID3" or body[0] == 0xFF  # an MP3 stream
    assert 300_000 < len(body) < 700_000          # ~30 s at 128 kbps
    assert resolved == ["vid1"]                   # prepare warmed the cache; the stream reused it
    created = {p for p in after if p not in before or after[p] != before[p]}
    data_dir = str(settings.data_dir)
    assert [p for p in created if p.startswith(data_dir) and not Path(p).name.startswith("curator.db")] == []
    assert [p for p in created if not p.startswith(data_dir) and Path(p).suffix in {".mp3", ".wav", ".webm", ".m4a", ".part"}] == []
    assert not any(private_tmp.iterdir())
