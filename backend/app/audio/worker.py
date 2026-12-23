"""Audio queue worker: concurrency 1, intake first, retry with backoff, throttle for YouTube.

Analysis runs in a long-lived child process so models load once and a crash or an
out-of-memory kill never takes the web app down. Peak RSS of the child is stored on
every run (budget: < 2 GB, D021).
"""
from __future__ import annotations

import json
import logging
import multiprocessing as mp
import time
from datetime import UTC, datetime, timedelta

from .. import taxonomy
from ..config import Settings
from ..db import Database, now

log = logging.getLogger("curator.audio")
THROTTLE_SECONDS = 10.0
JOB_TIMEOUT = 300.0
MAX_ATTEMPTS = 4
RECYCLE_RSS_MB = 1900.0  # restart the child before it can drift past the 2 GB budget (D029)
_last_start = 0.0


def _child(conn) -> None:
    from . import analyzer, streamer

    while True:
        job = conn.recv()
        if job is None:
            return
        first = not getattr(_child, "warm", False)
        if not first:
            analyzer.reset_peak_rss()  # the first job's peak includes model loading; later ones measure the job alone
        _child.warm = True
        try:
            result = analyzer.analyze(job["track"], job["vocabulary"])
        except streamer.ManualVideoError as error:
            result = {"status": "failed", "error": str(error)}
        except Exception as error:
            message = "Audio analysis failed. Try again." if job["track"].get("manual_video_id") else f"{type(error).__name__}: {error}"[:500]
            result = {"status": "failed", "error": message}
        result["peak_rss_mb"] = analyzer.peak_rss_mb()
        conn.send(result)


class AnalyzerProcess:
    def __init__(self):
        self.proc = None
        self.conn = None

    def run(self, job: dict, timeout: float = JOB_TIMEOUT) -> dict:
        if not self.proc or not self.proc.is_alive():
            ctx = mp.get_context("spawn")
            self.conn, child = ctx.Pipe()
            self.proc = ctx.Process(target=_child, args=(child,), name="curator-audio", daemon=True)
            self.proc.start()
        self.conn.send(job)
        if not self.conn.poll(timeout):
            self.kill()
            return {"status": "failed", "error": f"timed out after {int(timeout)} s"}
        try:
            result = self.conn.recv()
        except EOFError:
            self.kill()
            return {"status": "failed", "error": "analysis process died (out of memory?)"}
        if (result.get("peak_rss_mb") or 0) > RECYCLE_RSS_MB:
            log.info("recycling audio worker", extra={"duration_ms": int(result["peak_rss_mb"])})
            self.kill()
        return result

    def kill(self) -> None:
        if self.proc and self.proc.is_alive():
            self.proc.kill()
        self.proc = None


_process = AnalyzerProcess()


def _prepare_text_cache(vocabulary: list[dict]) -> None:
    """CLAP text embeddings are computed in a child of *this* process: the analysis child is a
    daemon and daemons cannot start processes. Cached on disk, so this is a no-op after the first job."""
    from . import models

    if not vocabulary or not models.clap_enabled():
        return
    try:
        models.clap_text([v["prompt"] for v in vocabulary])
    except Exception as error:  # the analysis still runs, without CLAP tags
        log.warning("clap text embeddings unavailable", extra={"error": str(error)[:200]})


def next_job(database: Database) -> dict | None:
    with database.session() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            """SELECT r.id, r.track_id, r.attempts, t.title, t.artists_json, t.duration_ms, t.isrc,
                      m.video_id AS manual_video_id, m.title AS manual_video_title
               FROM audio_analysis_runs r JOIN tracks t ON t.id = r.track_id
               LEFT JOIN track_manual_audio_sources m ON m.track_id = t.id
               WHERE r.status = 'queued' OR (r.status = 'failed' AND r.next_attempt_at IS NOT NULL AND r.next_attempt_at <= ?)
               ORDER BY r.priority DESC, r.created_at LIMIT 1""", (now(),)).fetchone()
        if not row:
            return None
        db.execute("UPDATE audio_analysis_runs SET status='streaming', attempts=attempts+1, updated_at=? WHERE id=?", (now(), row["id"]))
        vocabulary = [dict(r) for r in db.execute("SELECT tag_name, category, prompt FROM tag_vocabulary WHERE enabled=1 ORDER BY tag_name")]
    artists = [a["name"] for a in json.loads(row["artists_json"] or "[]")]
    return {"run_id": row["id"], "attempts": row["attempts"] + 1,
            "track": {"id": row["track_id"], "title": row["title"], "artists": artists,
                      "duration_ms": row["duration_ms"], "isrc": row["isrc"], "manual_video_id": row["manual_video_id"],
                      "manual_video_title": row["manual_video_title"]},
            "vocabulary": vocabulary}


def store(database: Database, job: dict, result: dict) -> str:
    track_id, run_id, stamp = job["track"]["id"], job["run_id"], now()
    status = result.get("status", "failed")
    with database.session() as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM audio_analysis_runs WHERE id=? AND status='streaming' AND attempts=?",
                          (run_id, job["attempts"])).fetchone():
            return "superseded"
        if status == "analyzed":
            f = result["features"]
            db.execute(
                """INSERT OR REPLACE INTO track_audio_features(track_id, bpm, bpm_confidence, musical_key, scale, camelot_key,
                     key_strength, loudness_lufs, loudness_range_lra, danceability, instrumentalness, genres_json, moods_json,
                     source_video_id, source_title, analyzer_version, analyzed_at, source_mode)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (track_id, f["bpm"], f["bpm_confidence"], f["musical_key"], f["scale"], f["camelot_key"], f["key_strength"],
                 f["loudness_lufs"], f["loudness_range_lra"], result.get("danceability", f.get("danceability_dfa")),
                 result.get("instrumentalness"), json.dumps(result.get("genres", [])), json.dumps(result.get("moods", {})),
                 result.get("video_id"), result.get("video_title"), result.get("analyzer_version", "test"), stamp,
                 "manual" if job["track"].get("manual_video_id") else "automatic"))
            db.execute("DELETE FROM track_tags WHERE track_id=? AND is_manual=0", (track_id,))
            known, version = taxonomy.aliases(db), result.get("analyzer_version", "test")
            tags = [(t["tag"], t["category"], t["confidence"], "clap_zero_shot", t.get("similarity")) for t in result.get("clap_tags", [])]
            for g in result.get("genres", []):
                if g["score"] >= 0.1:
                    name, parent = taxonomy.split_genre(g["label"])
                    taxonomy.register(db, known.get(name, name), "genre", parent)
                    tags.append((name, "genre", g["score"], "essentia_effnet", None))
            for m, p in result.get("moods", {}).items():
                if p >= 0.6:
                    taxonomy.register(db, m, "mood")
                    tags.append((m, "mood", p, "essentia_effnet", None))
            inst = result.get("instrumentalness")
            if inst is not None and (inst >= 0.7 or inst <= 0.3):
                tags.append(("instrumental" if inst >= 0.7 else "vocal-heavy", "technical", max(inst, 1 - inst), "essentia_effnet", None))
            if f.get("bpm"):
                tags.append((f"{int(round(f['bpm']))}bpm", "technical", 1.0, "essentia", None))
            category = {r[0]: r[1] for r in db.execute("SELECT tag_name, category FROM tags")}  # the user may have moved a tag
            db.executemany(
                """INSERT OR IGNORE INTO track_tags(track_id, tag_name, category, confidence, model_source, similarity, model_version, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                [(track_id, known.get(n, n), category.get(known.get(n, n), c), conf, src, sim, version, stamp) for n, c, conf, src, sim in tags])
            from ..matching import EMBEDDING_MODEL

            if result.get("embedding"):
                db.execute("INSERT OR REPLACE INTO track_embeddings VALUES (?, ?, ?, ?, ?)",
                           (track_id, EMBEDDING_MODEL, result["embedding_dim"], result["embedding"], stamp))
            else:
                db.execute("DELETE FROM track_embeddings WHERE track_id=? AND model_name=?", (track_id, EMBEDDING_MODEL))
            db.execute("UPDATE tracks SET ytdlp_video_id=?, updated_at=? WHERE id=?", (result.get("video_id"), stamp, track_id))
            next_at = None
        elif status == "unmatched":
            next_at = None
        else:
            delay = timedelta(minutes=5 * 2 ** (job["attempts"] - 1))
            next_at = (datetime.now(UTC) + delay).isoformat() if job["attempts"] < MAX_ATTEMPTS else None
        db.execute(
            """UPDATE audio_analysis_runs SET status=?, next_attempt_at=?, matched_video_id=?, match_score=?, stream_duration_sec=?,
                 inference_time_ms=?, peak_rss_mb=?, error_message=?, updated_at=? WHERE id=?""",
            (status, next_at, result.get("video_id"), result.get("match_score"), result.get("stream_duration_sec"),
             result.get("inference_time_ms"), result.get("peak_rss_mb"), result.get("error"), stamp, run_id))
    log.info("audio analysis", extra={"track": track_id, "status": status, "duration_ms": result.get("inference_time_ms")})
    return status


def run_one(database: Database, runner=None, throttle: float = THROTTLE_SECONDS) -> str | None:
    global _last_start
    job = next_job(database)
    if not job:
        return None
    wait = throttle - (time.monotonic() - _last_start)
    if wait > 0:
        time.sleep(wait)
    _last_start = time.monotonic()
    if runner is None:
        _prepare_text_cache(job["vocabulary"])
    result = (runner or _process.run)(job)
    return store(database, job, result)


def drain(settings: Settings, database: Database, after=None, max_tracks: int | None = None, runner=None,
          throttle: float = THROTTLE_SECONDS) -> dict:
    counts: dict[str, int] = {}
    while max_tracks is None or sum(counts.values()) < max_tracks:
        status = run_one(database, runner, throttle)
        if status is None:
            break
        counts[status] = counts.get(status, 0) + 1
        if status == "analyzed" and after and counts["analyzed"] % 10 == 0:
            after()
    if counts.get("analyzed") and after:
        after()
    return counts


def recover_stale(database: Database) -> None:
    """Runs left in 'streaming' by a crash go back to the queue."""
    with database.session() as db:
        db.execute("UPDATE audio_analysis_runs SET status='queued', updated_at=? WHERE status='streaming'", (now(),))
