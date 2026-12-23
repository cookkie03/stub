"""Fill a database with synthetic tracks, through Stub's own migrations. No real library data."""
import json
import random
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.app.db import Database, now  # noqa: E402
from backend.app.matching import EMBEDDING_MODEL  # noqa: E402

GENRES = ["house", "techno", "ambient", "disco", "breaks", "trance"]
STATES = ["analyzed", "analyzed", "analyzed", "queued", "failed", "unmatched"]


def insert(db, table: str, **values) -> None:
    db.execute(f"INSERT INTO {table}({', '.join(values)}) VALUES ({','.join('?' * len(values))})", tuple(values.values()))


def seed(path: Path, tracks: int = 10_000, playlists: int = 24) -> None:
    rnd, rng, t = random.Random(23), np.random.default_rng(23), now()
    stamp = {"created_at": t, "updated_at": t}
    database = Database(path)
    database.initialize()
    with database.session() as db:
        insert(db, "spotify_users", spotify_id="poc", display_name="PoC", access_token="x", expires_at=t, **stamp)
        for p in range(1, playlists + 1):
            insert(db, "playlists", id=p, spotify_user_id="poc", spotify_id=f"pl{p}", name=f"Playlist {p}", role="target" if p % 2 else "intake", **stamp)
        for i in range(tracks):
            tid, artist = f"t{i:05d}", f"Artist {rnd.randrange(900)}"
            insert(db, "tracks", id=tid, title=f"S\u00f3ng {rnd.randrange(4000)} 100%", artists=artist, artists_json=json.dumps([{"name": artist}]),
                   album_name=f"Album {rnd.randrange(2500)}", duration_ms=rnd.randrange(120_000, 480_000), release_date="2020-01-01", **stamp)
            for p in rnd.sample(range(1, playlists + 1), rnd.choice([1, 1, 2, 3])):
                insert(db, "playlist_items", playlist_id=p, track_id=tid, position=i, last_seen_sync="s",
                       added_at=f"2026-{rnd.randrange(1, 13):02d}-{rnd.randrange(1, 29):02d}T00:00:00Z")
            state = rnd.choice(STATES)
            insert(db, "audio_analysis_runs", id=f"r{i}", track_id=tid, status=state, **stamp)
            if state != "analyzed":
                continue
            insert(db, "track_audio_features", track_id=tid, bpm=round(rnd.uniform(80, 170), 2), camelot_key=f"{rnd.randrange(1, 13)}{rnd.choice('AB')}",
                   loudness_lufs=-rnd.uniform(5, 15), loudness_range_lra=rnd.uniform(2, 12), danceability=rnd.random(), instrumentalness=rnd.random(),
                   analyzer_version="poc", analyzed_at=t)
            for g in rnd.sample(GENRES, 3):
                insert(db, "track_tags", track_id=tid, tag_name=g, category="genre", confidence=rnd.random(), model_source="poc", created_at=t)
            v = rng.standard_normal(512).astype("<f4")
            insert(db, "track_embeddings", track_id=tid, model_name=EMBEDDING_MODEL, embedding_dim=512, embedding=(v / np.linalg.norm(v)).tobytes(), created_at=t)
