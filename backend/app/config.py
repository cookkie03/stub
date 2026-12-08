"""Runtime settings read once from the environment (and an optional repo ``.env``)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    static_dir: Path
    spotify_client_id: str = ""
    spotify_redirect_uri: str = ""
    session_secret: str = ""
    cors_origins: tuple[str, ...] = field(default=("http://localhost:5173", "http://127.0.0.1:5173"))

    @property
    def db_path(self) -> Path:
        return self.data_dir / "curator.db"

    @property
    def spotify_ready(self) -> bool:
        return bool(self.spotify_client_id and self.spotify_redirect_uri)


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")
    return Settings(
        data_dir=Path(os.getenv("CURATOR_DATA_DIR", str(ROOT / "data"))),
        static_dir=Path(os.getenv("CURATOR_STATIC_DIR", str(ROOT / "static"))),
        spotify_client_id=os.getenv("SPOTIFY_CLIENT_ID", ""),
        spotify_redirect_uri=os.getenv("SPOTIFY_REDIRECT_URI", ""),
        session_secret=os.getenv("APP_SESSION_SECRET", ""),
    )
