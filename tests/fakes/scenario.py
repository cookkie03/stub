"""A realistic seeded library for e2e runs and the synthetic matching evaluation."""
from __future__ import annotations

from tests.fakes.spotify import FakeSpotify, make_track

TARGETS = {
    "p-mainstage": ("mīdnįght røōm", ["Avicii", "Alesso", "Hardwell", "Nicky Romero"]),
    "p-groove": ("garage club", ["Fisher", "Chris Lake", "John Summit", "Dom Dolla"]),
    "p-slowburn": ("slow tide", ["Bonobo", "Tycho", "Ólafur Arnalds", "Rival Consoles"]),
}


def seeded_fake() -> FakeSpotify:
    fake = FakeSpotify(user_id="luca", display_name="Luca")
    n = 0
    for playlist_id, (name, artists) in TARGETS.items():
        tracks = []
        for i in range(36):
            n += 1
            tracks.append(make_track(f"tr{n:04d}", f"{name.title()} {i + 1}", [artists[i % len(artists)]],
                                     duration_ms=180_000 + 1000 * (i % 60)))
        fake.add_playlist(playlist_id, name, tracks)
    inbox = []
    for i in range(12):
        n += 1
        pool = list(TARGETS.values())[i % 3][1]
        inbox.append(make_track(f"tr{n:04d}", f"Inbox Song {i + 1}", [pool[i % len(pool)]]))
    fake.add_playlist("p-inbox", "Inbox", inbox)
    radar = []
    for i in range(6):
        n += 1
        radar.append(make_track(f"tr{n:04d}", f"Radar Song {i + 1}", ["Unknown Artist"]))
    fake.add_playlist("p-radar", "Release Radar", radar, owner_id="spotify", owner_name="Spotify")
    mix = []  # a made-for-you mix saved as a copy: owned, every item added the same day
    for i in range(5):
        n += 1
        mix.append(make_track(f"tr{n:04d}", f"Mix Song {i + 1}", ["Unknown Artist"]))
    fake.add_playlist("p-mix", "Daily Mix 1", mix)
    shared = []  # a playlist a friend adds to as well
    for i in range(4):
        n += 1
        shared.append(make_track(f"tr{n:04d}", f"Shared Song {i + 1}", [TARGETS["p-groove"][1][i % 4]]))
    fake.no_cover.add("p-shared")  # one playlist without a cover: the UI shows a fallback
    fake.people["mati"] = "Mati"
    fake.add_playlist("p-shared", "x Nico", shared, added_by=[fake.user_id, "mati"], days_apart=True)
    for i in range(8):
        n += 1
        fake.add_saved(make_track(f"tr{n:04d}", f"Liked Song {i + 1}", [list(TARGETS.values())[i % 3][1][0]]))
    return fake


# --- synthetic audio analysis -------------------------------------------------------------------
# Each target has a sonic identity (BPM band, Camelot neighbourhood, tags, an embedding direction).
# Tracks by an artist of that target get features drawn around it, with noise and some outliers,
# so the matching engine has a realistic, imperfect signal. Deterministic per track id.

import hashlib  # noqa: E402

import numpy as np  # noqa: E402

PROFILES = {
    "mainstage": {"bpm": (128.0, 1.5), "keys": ["8A", "9A", "10A", "8B"], "tags": ["progressive-house", "euphoric", "big-room", "anthemic"]},
    "groove": {"bpm": (125.0, 1.5), "keys": ["4A", "5A", "6A", "7A"], "tags": ["tech-house", "groove", "deep-house", "rolling-bass"]},
    "slowburn": {"bpm": (98.0, 9.0), "keys": ["1B", "2B", "3B", "11A"], "tags": ["downtempo", "ambient", "cinematic", "melancholic"]},
}
ARTIST_PROFILE = {a: key for key, (_, artists) in zip(PROFILES, TARGETS.values(), strict=True) for a in artists}
DIM = 512


def _rng(seed: str) -> np.random.Generator:
    return np.random.default_rng(int(hashlib.sha256(seed.encode()).hexdigest()[:16], 16))


def _axis(profile: str) -> np.ndarray:
    v = _rng(f"axis-{profile}").standard_normal(DIM)
    return v / np.linalg.norm(v)


def synthetic_result(track: dict, noise: float = 0.9, outlier_rate: float = 0.12) -> dict:
    """A worker result for ``track`` (as built by ``worker.next_job``)."""
    rng = _rng(track["id"])
    profile = ARTIST_PROFILE.get((track.get("artists") or [""])[0])
    if profile is None or rng.random() < outlier_rate:
        profile = list(PROFILES)[int(rng.integers(len(PROFILES)))]
    spec = PROFILES[profile]
    bpm = float(np.clip(rng.normal(*spec["bpm"]), 70, 180))
    key = spec["keys"][int(rng.integers(len(spec["keys"])))]
    emb = _axis(profile) + noise * rng.standard_normal(DIM) / np.sqrt(DIM) * 4
    emb = (emb / np.linalg.norm(emb)).astype("<f4")
    tags = [{"tag": t, "category": "genre" if i < 2 else "mood", "confidence": round(float(rng.uniform(0.2, 0.6)), 3)}
            for i, t in enumerate(spec["tags"]) if rng.random() < 0.7]
    return {"status": "analyzed", "video_id": f"yt-{track['id']}", "video_title": track.get("title"), "match_score": 0.9,
            "stream_duration_sec": 2.0, "analyzer_version": "synthetic", "inference_time_ms": 1200,
            "peak_rss_mb": 1400.0,
            "features": {"bpm": round(bpm, 1), "bpm_confidence": 3.0, "musical_key": None, "scale": None, "camelot_key": key,
                         "key_strength": 0.7, "loudness_lufs": round(float(rng.normal(-8 if profile != "slowburn" else -13, 1.2)), 1),
                         "loudness_range_lra": 5.0, "danceability_dfa": 1.2},
            "genres": [], "moods": {}, "instrumentalness": 0.8 if profile == "slowburn" else 0.4,
            "danceability": 0.3 if profile == "slowburn" else 0.85, "clap_tags": tags,
            "embedding": emb.tobytes(), "embedding_dim": DIM}
