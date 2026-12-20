"""Audio pipeline: matching heuristics, worker queue, DSP sanity and the zero-storage guarantee (D018)."""
from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import pytest

from backend.app.audio import analyzer, streamer, worker
from backend.app.db import now
from backend.scripts.generate_demo_audio import a_minor_groove, click_track, tone, wav_bytes

HAS_ESSENTIA = importlib.util.find_spec("essentia") is not None
HAS_FFMPEG = any((Path(p) / "ffmpeg").exists() for p in os.environ.get("PATH", "").split(os.pathsep))
AUDIO_MAGIC = (b"RIFF", b"ID3", b"fLaC", b"OggS", b"\x1aE\xdf\xa3")  # wav, mp3, flac, ogg, webm/mkv


# --- matching heuristics -------------------------------------------------------------------------

def cand(title, duration=200, channel="Some Channel", vid="v1"):
    return {"id": vid, "title": title, "duration": duration, "channel": channel}


def test_score_prefers_topic_channel_and_rejects_versions():
    official = streamer.score_candidate("Levels", ["Avicii"], 200_000, cand("Levels", channel="Avicii - Topic"))
    video = streamer.score_candidate("Levels", ["Avicii"], 200_000, cand("Avicii - Levels (Official Video)", channel="AviciiOfficialVEVO"))
    assert official and video and official >= streamer.MIN_SCORE and video >= streamer.MIN_SCORE
    for bad in ("Avicii - Levels (Live at Ultra)", "Levels - Avicii (Nightcore)", "Avicii - Levels (Skrillex Remix)",
                "Levels (sped up)", "Avicii - Levels cover"):
        assert streamer.score_candidate("Levels", ["Avicii"], 200_000, cand(bad)) is None, bad


def test_score_keeps_version_words_present_in_spotify_title():
    score = streamer.score_candidate("Levels - Skrillex Remix", ["Avicii"], 200_000, cand("Avicii - Levels (Skrillex Remix)"))
    assert score is not None and score >= streamer.MIN_SCORE


def test_score_rejects_duration_mismatch_and_wrong_song():
    assert streamer.score_candidate("Levels", ["Avicii"], 200_000, cand("Avicii - Levels", duration=215)) is None
    wrong = streamer.score_candidate("Levels", ["Avicii"], 200_000, cand("Daft Punk - Around the World"))
    assert wrong is not None and wrong < streamer.MIN_SCORE


def test_find_match_uses_isrc_fallback(monkeypatch):
    queries = []

    def fake_search(query, limit=6):
        queries.append(query)
        return [cand("Avicii - Levels", vid="isrc-hit")] if query.startswith('"') else [cand("Something else")]

    monkeypatch.setattr(streamer, "search", fake_search)
    match = streamer.find_match("Levels", ["Avicii"], 200_000, "SE123")
    assert match and match.video_id == "isrc-hit"
    assert queries == ["Avicii - Levels", '"SE123"']
    monkeypatch.setattr(streamer, "search", lambda q, limit=6: [])
    assert streamer.find_match("Levels", ["Avicii"], 200_000) is None


def test_window_starts_cover_track_body():
    assert streamer.window_starts(20) == [0.0]
    starts = streamer.window_starts(200)
    assert starts == [25.0, 85.0, 135.0]
    assert all(0 <= s <= 200 - streamer.WINDOW_SECONDS for s in starts)


def test_normalize_strips_accents_and_noise():
    assert streamer.normalize("Beyoncé – Halo!").split() == ["beyonce", "halo"]
    assert streamer.tokens("Song (Official Video) feat. X") == {"song"}


# --- worker queue --------------------------------------------------------------------------------

def seed_track(database, track_id="t1", title="Levels", artist="Avicii"):
    stamp = now()
    with database.session() as db:
        db.execute("INSERT INTO tracks(id, title, artists, artists_json, duration_ms, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                   (track_id, title, artist, json.dumps([{"id": "a", "name": artist}]), 200_000, stamp, stamp))
        db.execute("INSERT INTO audio_analysis_runs(id, track_id, status, priority, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                   (f"run-{track_id}", track_id, "queued", 0, stamp, stamp))


def fake_result(bpm=124.0):
    return {"status": "analyzed", "video_id": "vid", "video_title": "Avicii - Levels", "match_score": 0.9,
            "stream_duration_sec": 3.2, "analyzer_version": "test", "inference_time_ms": 1500, "peak_rss_mb": 1500.0,
            "features": {"bpm": bpm, "bpm_confidence": 3.1, "musical_key": "A", "scale": "minor", "camelot_key": "8A",
                         "key_strength": 0.8, "loudness_lufs": -8.0, "loudness_range_lra": 4.0, "danceability_dfa": 1.2},
            "genres": [{"label": "Electronic---Progressive House", "score": 0.4}, {"label": "Electronic---Trance", "score": 0.05}],
            "moods": {"happy": 0.7, "sad": 0.1}, "instrumentalness": 0.85, "danceability": 0.9,
            "clap_tags": [{"tag": "euphoric", "category": "mood", "confidence": 0.5}],
            "embedding": np.ones(512, dtype="<f4").tobytes(), "embedding_dim": 512}


def test_worker_stores_features_tags_and_embedding(database, settings):
    seed_track(database)
    jobs = []
    counts = worker.drain(settings, database, runner=lambda job: jobs.append(job) or fake_result(), throttle=0)
    assert counts == {"analyzed": 1}
    assert jobs[0]["track"]["artists"] == ["Avicii"] and jobs[0]["vocabulary"]
    with database.session() as db:
        feat = db.execute("SELECT * FROM track_audio_features WHERE track_id='t1'").fetchone()
        tags = {r["tag_name"]: r["model_source"] for r in db.execute("SELECT * FROM track_tags WHERE track_id='t1'")}
        run = db.execute("SELECT * FROM audio_analysis_runs WHERE track_id='t1'").fetchone()
        emb = db.execute("SELECT embedding_dim FROM track_embeddings WHERE track_id='t1'").fetchone()
    assert feat["camelot_key"] == "8A" and feat["bpm"] == 124.0
    assert tags == {"euphoric": "clap_zero_shot", "progressive-house": "essentia_effnet", "happy": "essentia_effnet",
                    "instrumental": "essentia_effnet", "124bpm": "essentia"}
    assert run["status"] == "analyzed" and run["peak_rss_mb"] == 1500.0 and emb["embedding_dim"] == 512


def test_worker_retries_with_backoff_then_gives_up(database, settings):
    seed_track(database)
    failing = lambda job: {"status": "failed", "error": "boom"}  # noqa: E731
    assert worker.drain(settings, database, runner=failing, throttle=0) == {"failed": 1}
    with database.session() as db:
        run = db.execute("SELECT * FROM audio_analysis_runs").fetchone()
        assert run["next_attempt_at"] and run["attempts"] == 1 and run["error_message"] == "boom"
        db.execute("UPDATE audio_analysis_runs SET attempts=?, next_attempt_at=?", (worker.MAX_ATTEMPTS - 1, "2000-01-01"))
    assert worker.drain(settings, database, runner=failing, throttle=0) == {"failed": 1}
    with database.session() as db:
        assert db.execute("SELECT next_attempt_at FROM audio_analysis_runs").fetchone()[0] is None
    assert worker.run_one(database, runner=failing, throttle=0) is None


def test_worker_unmatched_is_final_and_stale_runs_recover(database, settings):
    seed_track(database, "t1")
    seed_track(database, "t2", "Other")
    after = []
    worker.drain(settings, database, runner=lambda job: {"status": "unmatched", "error": "x"}, max_tracks=1, throttle=0,
                 after=lambda: after.append(1))
    with database.session() as db:
        db.execute("UPDATE audio_analysis_runs SET status='streaming' WHERE status='queued'")
    worker.recover_stale(database)
    with database.session() as db:
        statuses = sorted(r[0] for r in db.execute("SELECT status FROM audio_analysis_runs"))
    assert statuses == ["queued", "unmatched"] and after == []


def test_analyzer_process_reports_timeouts():
    proc = worker.AnalyzerProcess()

    class Conn:
        def send(self, job): pass
        def poll(self, timeout): return False

    class Alive:
        def is_alive(self): return True
        def kill(self): self.killed = True

    proc.proc, proc.conn = Alive(), Conn()
    assert proc.run({"track": {}}, timeout=0.01)["status"] == "failed"
    assert proc.proc is None


# --- DSP sanity (needs the audio image / .venv-audio) --------------------------------------------

@pytest.mark.skipif(not HAS_ESSENTIA, reason="essentia not installed")
def test_dsp_click_tempo_and_tone_key():
    from backend.app.audio import dsp

    click = dsp.features([dsp.resample(click_track(128.0), 48_000, dsp.DSP_RATE)])
    assert abs(click["bpm"] - 128.0) <= 1.0
    sine = dsp.features([dsp.resample(tone([440.0]), 48_000, dsp.DSP_RATE)])
    assert sine["musical_key"] == "A"
    groove = dsp.features([dsp.resample(a_minor_groove(), 48_000, dsp.DSP_RATE)])
    assert groove["camelot_key"] == "8A"


def test_camelot_mapping():
    from backend.app.audio import dsp

    assert dsp.camelot("A", "minor") == "8A" and dsp.camelot("Db", "major") == "3B" and dsp.camelot(None, "minor") is None
    assert dsp.fold_tempo(62.0) == 124.0 and dsp.fold_tempo(250.0) == 125.0


# --- zero storage (D018) -------------------------------------------------------------------------

class _WavHandler(BaseHTTPRequestHandler):
    payload = b""

    def do_GET(self):  # noqa: N802 - http.server API; supports Range like a CDN
        data, status = self.payload, 200
        rng = self.headers.get("Range")
        start = 0
        if rng and rng.startswith("bytes="):
            start = int(rng[6:].split("-")[0] or 0)
            status = 206
        body = data[start:]
        self.send_response(status)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(len(body)))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
        self.end_headers()
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):  # ffmpeg hangs up once it has its window
            self.wfile.write(body)

    def log_message(self, *args):
        pass


def _snapshot(*roots: Path) -> dict[str, tuple[int, float]]:
    seen = {}
    for root in roots:
        if not root.exists():
            continue
        for dirpath, _dirs, files in os.walk(root):
            for name in files:
                path = Path(dirpath) / name
                try:
                    st = path.stat()
                except OSError:
                    continue
                seen[str(path)] = (st.st_size, st.st_mtime)
    return seen


def _is_audio(path: str) -> bool:
    try:
        with open(path, "rb") as handle:
            head = handle.read(12)
    except OSError:
        return False
    return head.startswith(AUDIO_MAGIC) or head[4:8] == b"ftyp"


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg not installed")
@pytest.mark.parametrize("manual", [False, True], ids=["automatic", "manual"])
def test_zero_storage_end_to_end(database, settings, tmp_path, monkeypatch, manual):
    """Both source modes use FFmpeg range seeks and leave no audio on disk."""
    signal = 0.6 * click_track(124.0, seconds=200.0) + 0.3 * a_minor_groove(seconds=200.0)
    _WavHandler.payload = wav_bytes(signal.astype(np.float32))
    server = ThreadingHTTPServer(("127.0.0.1", 0), _WavHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/audio.wav"

    private_tmp = tmp_path / "tmpdir"
    private_tmp.mkdir()
    monkeypatch.setenv("TMPDIR", str(private_tmp))
    video_id = "abcdefghijk"
    if manual:
        def unexpected(*args):
            pytest.fail("manual source used automatic search")

        monkeypatch.setattr(streamer, "search", unexpected)
        monkeypatch.setattr(streamer, "_youtube_info",
                            lambda vid: {"id": video_id, "title": "Avicii - Levels", "duration": 200,
                                         "url": url, "http_headers": {"User-Agent": "test"}, "acodec": "pcm_f32le"})
    else:
        monkeypatch.setattr(streamer, "search", lambda q, limit=6: [cand("Avicii - Levels", duration=200, channel="Avicii - Topic")])
        monkeypatch.setattr(streamer, "resolve", lambda vid: (url, {"User-Agent": "test"}, 200.0))
    ffmpeg_calls = []
    real_run = streamer._run
    monkeypatch.setattr(streamer, "_run", lambda args, *a, **k: ffmpeg_calls.append(args) or real_run(args, *a, **k))
    if not HAS_ESSENTIA:  # CI without the audio image: keep the real stream/decode path, stub the models only
        monkeypatch.setattr(analyzer, "analyze_pcm", lambda wins, vocab: {**{k: v for k, v in fake_result().items() if k != "status"},
                                                                           "windows": [len(w) for w in wins]})

    roots = [settings.data_dir, Path("/tmp"), Path("/dev/shm"), private_tmp]
    before = _snapshot(*roots)
    seed_track(database)
    if manual:
        with database.session() as db:
            db.execute("INSERT INTO track_manual_audio_sources VALUES ('t1', ?, 'Avicii - Levels', ?)", (video_id, now()))
    seen = {}

    def runner(job):
        result = analyzer.analyze(job["track"], job["vocabulary"])
        seen.update(result)
        return result

    try:
        assert worker.drain(settings, database, runner=runner, throttle=0) == {"analyzed": 1}
    finally:
        server.shutdown()
    after = _snapshot(*roots)

    created = {p for p in after if p not in before or after[p] != before[p]}
    data_dir = str(settings.data_dir)
    unexpected = [p for p in created if p.startswith(data_dir)
                  and not (Path(p).name.startswith("curator.db") or Path(p).name.startswith("clap-text-"))]
    assert unexpected == [], unexpected
    assert [p for p in created if _is_audio(p)] == []
    assert list(private_tmp.iterdir()) == []
    decode_calls = [c for c in ffmpeg_calls if os.path.basename(c[0]).startswith("ffmpeg")]
    assert len(decode_calls) == 3 and all(c[-1] == "pipe:1" and "-f" in c for c in decode_calls)
    if not HAS_ESSENTIA:
        assert seen["windows"] == [streamer.SAMPLE_RATE * streamer.WINDOW_SECONDS] * 3
    else:
        assert abs(seen["features"]["bpm"] - 124.0) <= 2


# --- model glue with stubbed backends (runs without essentia/torch) ------------------------------

def test_zero_shot_per_category_softmax(monkeypatch):
    from backend.app.audio import models

    vocab = [{"tag_name": "house", "category": "genre", "prompt": "house"},
             {"tag_name": "techno", "category": "genre", "prompt": "techno"},
             {"tag_name": "ambient", "category": "genre", "prompt": "ambient"},
             {"tag_name": "dark", "category": "mood", "prompt": "dark"},
             {"tag_name": "bright", "category": "mood", "prompt": "bright"}]
    text = np.eye(5, dtype=np.float32)
    monkeypatch.setattr(models, "clap_text", lambda prompts: text)
    audio = np.array([0.9, 0.1, 0.0, 0.0, 0.5], dtype=np.float32)
    tags = {t["tag"]: t for t in models.zero_shot(audio, vocab)}
    assert "house" in tags and "ambient" not in tags
    assert "bright" in tags and "dark" not in tags  # two-way category needs a clear winner
    assert models.zero_shot(audio, []) == []


def test_clap_crops_are_centred_and_padded():
    from backend.app.audio import models

    long = np.arange(models.CLAP_CROP + 1000, dtype=np.float32)
    short = np.ones(1000, dtype=np.float32)
    crops = models.clap_crops([long, short])
    assert [len(c) for c in crops] == [models.CLAP_CROP] * 2
    assert crops[0][0] == 500 and crops[1][999] == 1 and crops[1][1000] == 0


def test_clap_audio_averages_unit_embeddings(monkeypatch):
    from backend.app.audio import models

    torch = pytest.importorskip("torch")
    assert torch

    class FakeClap:
        def get_audio_embedding_from_data(self, x, use_tensor):
            return np.array([[float(x[0].sum() > 0), 1.0, 0.0]])

    monkeypatch.setattr(models, "_clap", lambda: FakeClap())
    emb = models.clap_audio([np.ones(100), np.zeros(100)])
    assert emb.dtype == np.dtype("<f4") and abs(np.linalg.norm(emb) - 1) < 1e-5


def test_clap_text_reads_cache_and_reports_failures(monkeypatch, tmp_path):
    from backend.app.audio import models

    monkeypatch.setenv("CURATOR_DATA_DIR", str(tmp_path))
    path = models._text_cache_path(["a", "b"])
    assert path.parent == tmp_path / "cache" and path != models._text_cache_path(["a", "c"])
    path.parent.mkdir(parents=True)
    np.save(path, np.eye(2, dtype="<f4"))
    assert models.clap_text(["a", "b"]).shape == (2, 2)

    class Dead:
        exitcode = 1
        def __init__(self, target, args): pass
        def start(self): pass
        def join(self, timeout): pass

    import multiprocessing
    monkeypatch.setattr(multiprocessing, "get_context", lambda kind: type("Ctx", (), {"Process": Dead}))
    with pytest.raises(RuntimeError):
        models.clap_text(["never", "computed"])


def test_effnet_aggregates_heads(monkeypatch):
    from backend.app.audio import models

    frames = 4
    monkeypatch.setattr(models, "_effnet", lambda: (lambda audio: np.zeros((frames, 1280), dtype=np.float32)))
    genre = np.zeros((frames, 3), dtype=np.float32)
    genre[:, 1] = 0.8
    monkeypatch.setattr(models, "_genre_head", lambda: ((lambda emb: genre), ["A---X", "Electronic---House", "B---Y"]))
    monkeypatch.setattr(models, "_head", lambda name: (lambda emb: np.tile([0.7, 0.3], (frames, 1))))
    out = models.effnet(np.zeros(16000, dtype=np.float32))
    assert out["genres"][0] == {"label": "Electronic---House", "score": 0.8}
    assert out["instrumentalness"] == 0.7 and out["danceability"] == 0.7
    assert out["moods"]["happy"] == 0.7 and out["moods"]["sad"] == 0.3


def test_analyze_pcm_and_unmatched_with_stubs(monkeypatch):
    from backend.app.audio import dsp, models

    monkeypatch.setattr(dsp, "resample", lambda s, a, b: s)
    monkeypatch.setattr(dsp, "features", lambda wins: {"bpm": 120.0})
    monkeypatch.setattr(models, "effnet", lambda a: {"genres": [], "moods": {}, "instrumentalness": 0.5, "danceability": 0.5})
    monkeypatch.setattr(models, "clap_audio", lambda w: np.ones(4, dtype="<f4") / 2)
    monkeypatch.setattr(models, "zero_shot", lambda e, v: [{"tag": "x"}])
    monkeypatch.setenv("CURATOR_CLAP", "1")
    out = analyzer.analyze_pcm([np.zeros(10, dtype=np.float32)], [])
    assert out["features"]["bpm"] == 120.0 and out["embedding_dim"] == 4 and out["clap_tags"] == [{"tag": "x"}]
    monkeypatch.setenv("CURATOR_CLAP", "0")
    assert analyzer.analyze_pcm([np.zeros(10, dtype=np.float32)], [])["embedding"] is None
    monkeypatch.setattr(streamer, "find_match", lambda *a: None)
    assert analyzer.analyze({"title": "x", "artists": ["y"]}, [])["status"] == "unmatched"
    assert analyzer.peak_rss_mb() > 0


def test_analyzer_process_recycles_above_rss_budget_and_on_crash():
    class Conn:
        def __init__(self, reply): self.reply = reply
        def send(self, job): pass
        def poll(self, timeout): return True
        def recv(self):
            if self.reply is None:
                raise EOFError
            return self.reply

    class Alive:
        killed = False
        def is_alive(self): return True
        def kill(self): Alive.killed = True

    proc = worker.AnalyzerProcess()
    proc.proc, proc.conn = Alive(), Conn({"status": "analyzed", "peak_rss_mb": worker.RECYCLE_RSS_MB + 1})
    assert proc.run({"track": {}})["status"] == "analyzed" and proc.proc is None and Alive.killed
    proc.proc, proc.conn = Alive(), Conn({"status": "analyzed", "peak_rss_mb": 1200.0})
    proc.run({"track": {}})
    assert proc.proc is not None
    proc.conn = Conn(None)
    assert "died" in proc.run({"track": {}})["error"] and proc.proc is None


def test_text_cache_is_prepared_in_the_parent_and_failures_degrade(database, monkeypatch):
    from backend.app.audio import models

    calls = []
    monkeypatch.setenv("CURATOR_CLAP", "1")
    monkeypatch.setattr(models, "clap_text", lambda prompts: calls.append(len(prompts)) or np.eye(2))
    seed_track(database)
    monkeypatch.setattr(worker._process, "run", lambda job: {"status": "unmatched"})
    assert worker.run_one(database, throttle=0) == "unmatched"
    assert calls and calls[0] > 0

    def boom(prompts):
        raise RuntimeError("no child")

    monkeypatch.setattr(models, "clap_text", boom)
    worker._prepare_text_cache([{"prompt": "x"}])  # logs, does not raise
    monkeypatch.setenv("CURATOR_CLAP", "0")
    worker._prepare_text_cache([{"prompt": "x"}])  # CLAP off: nothing to prepare
    assert models.zero_shot(np.ones(2), [{"tag_name": "a", "category": "c", "prompt": "x"}]) == []


def test_peak_rss_window_resets_between_jobs():
    import mmap

    from backend.app.audio import analyzer

    analyzer.reset_peak_rss()
    size = 200 * 1024 * 1024
    with mmap.mmap(-1, size) as big:  # fresh anonymous pages: always a real RSS spike
        for i in range(0, size, mmap.PAGESIZE):
            big[i] = 1
        high = analyzer.peak_rss_mb()
    analyzer.reset_peak_rss()
    assert analyzer.peak_rss_mb() < high - 100  # the 200 MB spike no longer counts
