"""Runtime settings read once from the environment (and an optional repo ``.env``)."""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANUAL_REDIRECT = "http://127.0.0.1:8090/auth/callback"
# Loopback and any Tailscale name: the container publishes only on 127.0.0.1, Serve is the way in.
DEFAULT_ALLOWED_HOSTS = "*.ts.net,localhost,127.0.0.1"


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    static_dir: Path
    spotify_client_id: str = ""
    spotify_redirect_uri: str = ""  # empty = derived from the request
    manual_redirect_uri: str = DEFAULT_MANUAL_REDIRECT
    session_secret: str = ""
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")
    allowed_hosts: tuple[str, ...] = ()  # empty = no Host check (tests, dev)
    secure_cookies: bool = False
    scheduler_enabled: bool = False
    sync_interval_minutes: int = 30
    audio_enabled: bool = False

    @property
    def db_path(self) -> Path:
        return self.data_dir / "curator.db"

    @property
    def backup_dir(self) -> Path:
        return self.data_dir / "backups"


def _flag(name: str, default: bool) -> bool:
    return os.getenv(name, "1" if default else "0").strip().lower() in {"1", "true", "yes", "on"}


def persistent_secret(data_dir: Path) -> str:
    """Session secret kept in the data volume (0600), generated on first start."""
    path = data_dir / "session.secret"
    if path.exists():
        return path.read_text().strip()
    data_dir.mkdir(parents=True, exist_ok=True)
    value = secrets.token_urlsafe(48)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as handle:
        handle.write(value)
    return value


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")
    data_dir = Path(os.getenv("CURATOR_DATA_DIR", str(ROOT / "data")))
    # Nothing here is required (D040): the Client ID is set from the UI and stored in the database,
    # the web redirect URI follows the address the app is opened at. These variables only override.
    public_url = os.getenv("CURATOR_PUBLIC_URL", "").rstrip("/")
    hosts = os.getenv("CURATOR_ALLOWED_HOSTS", DEFAULT_ALLOWED_HOSTS)
    return Settings(
        data_dir=data_dir,
        static_dir=Path(os.getenv("CURATOR_STATIC_DIR", str(ROOT / "static"))),
        spotify_client_id=os.getenv("SPOTIFY_CLIENT_ID", ""),
        spotify_redirect_uri=os.getenv("SPOTIFY_REDIRECT_URI") or (f"{public_url}/auth/callback" if public_url else ""),
        manual_redirect_uri=os.getenv("SPOTIFY_MANUAL_REDIRECT_URI", DEFAULT_MANUAL_REDIRECT),
        session_secret=os.getenv("APP_SESSION_SECRET") or persistent_secret(data_dir),
        allowed_hosts=tuple(h.strip() for h in hosts.split(",") if h.strip()),
        secure_cookies=_flag("CURATOR_SECURE_COOKIES", public_url.startswith("https://")),
        scheduler_enabled=_flag("CURATOR_SCHEDULER", False),
        sync_interval_minutes=int(os.getenv("CURATOR_SYNC_MINUTES", "30")),
        audio_enabled=_flag("CURATOR_AUDIO", False),
    )
