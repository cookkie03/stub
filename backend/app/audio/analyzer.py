"""One track in, features out. Pure orchestration: no database, no files."""
from __future__ import annotations

import resource
import time

import numpy as np

from . import dsp, models, streamer

ANALYZER_VERSION = "v1-essentia-effnet-clap"


def reset_peak_rss() -> None:
    """Start a new peak-RSS window (Linux: VmHWM). Without it the model-loading peak would be
    reported by every later job and trigger needless recycles."""
    try:
        with open("/proc/self/clear_refs", "w") as f:
            f.write("5")
    except OSError:
        pass


def peak_rss_mb() -> float:
    """Peak RSS since the last reset_peak_rss(); lifetime peak where /proc is unavailable."""
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmHWM:"):
                    return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        pass
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)


def analyze_pcm(windows48: list[np.ndarray], vocabulary: list[dict]) -> dict:
    """Features from in-memory 48 kHz mono windows. The buffers are dropped before returning."""
    started = time.monotonic()
    wins44 = [dsp.resample(w, models.CLAP_RATE, dsp.DSP_RATE) for w in windows48]
    audio16 = dsp.resample(np.concatenate(windows48), models.CLAP_RATE, models.EFFNET_RATE)
    try:
        result = {"features": dsp.features(wins44)}
        models._trim()  # Essentia's DSP leaves ~200 MB of free heap; EffNet's transient would stack on top of it
        result.update(models.effnet(audio16))
        embedding = models.clap_audio(windows48) if models.clap_enabled() else None
        result["clap_tags"] = models.zero_shot(embedding, vocabulary) if embedding is not None else []
        result["embedding"] = embedding.tobytes() if embedding is not None else None
        result["embedding_dim"] = int(embedding.shape[0]) if embedding is not None else 0
    finally:
        del wins44, audio16
    result["inference_time_ms"] = int((time.monotonic() - started) * 1000)
    return result


def analyze(track: dict, vocabulary: list[dict]) -> dict:
    started = time.monotonic()
    match = streamer.find_match(track["title"], track["artists"], track.get("duration_ms"), track.get("isrc"))
    if not match:
        return {"status": "unmatched", "error": "nessun video affidabile (durata/titolo/versione)"}
    url, headers, duration = streamer.resolve(match.video_id)
    windows48 = streamer.windows(url, headers, duration or match.duration)
    stream_seconds = time.monotonic() - started
    try:
        result = analyze_pcm(windows48, vocabulary)
    finally:
        del windows48
        models._trim()  # hand fragmented heap pages back between tracks (RSS budget, D029)
    return {"status": "analyzed", "video_id": match.video_id, "video_title": match.title, "match_score": match.score,
            "stream_duration_sec": round(stream_seconds, 2), "analyzer_version": ANALYZER_VERSION, **result}
