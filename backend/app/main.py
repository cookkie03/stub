from __future__ import annotations

import shutil
import sqlite3
import uuid
import wave
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
AUDIO_DIR = DATA_DIR / "audio"
DB_PATH = DATA_DIR / "curator.db"
STATIC_DIR = Path(__file__).resolve().parents[2] / "static"

INITIAL_PLAYLISTS = [
    ("mākę mɜ fēəl", 1, "Festival mainstage · Golden Era"),
    ("mainstage 2.0", 1, "Festival moderno"),
    ("groove club", 1, "Club, house e groove"),
    ("slow burn", 1, "Elettronica emotiva"),
    ("golden hour", 1, "Atmosferica · sunset"),
    ("archivio", 0, "Playlist temporanea"),
]

INITIAL_PROPOSALS = [
    ("Velvet Moon", "Lena Rivers", "Chill Vibes", "dreamy,indie,notte", "slow burn", 92),
    ("Echoes in Motion", "Kai Stone", "Discover Weekly", "electronic,uplifting,club", "mainstage 2.0", 88),
    ("Better Days", "Nora Fields", "Release Radar", "pop,feel good,mattina", "golden hour", 76),
    ("Midnight Again", "The Polar Lights", "On Repeat", "indie,melancholic,notte", "mākę mɜ fēəl", 90),
    ("City Rhythm", "Jules Carter", "Daily Mix 1", "house,groove,strumentale", "groove club", 82),
    ("Falling Further", "Elise Mono", "Chill Vibes", "ambient,chill,notte", "slow burn", 71),
]


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connection() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    return db


def initialize() -> None:
    with closing(connection()) as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS playlists (
              id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL,
              enabled INTEGER NOT NULL DEFAULT 1, detail TEXT NOT NULL,
              created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS proposals (
              id INTEGER PRIMARY KEY, title TEXT NOT NULL, artist TEXT NOT NULL,
              source TEXT NOT NULL, tags TEXT NOT NULL, destination TEXT,
              confidence INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
              reason TEXT NOT NULL DEFAULT 'seed', created_at TEXT NOT NULL,
              applied_at TEXT
            );
            CREATE TABLE IF NOT EXISTS audio_assets (
              id INTEGER PRIMARY KEY, filename TEXT NOT NULL, stored_path TEXT NOT NULL,
              duration_seconds REAL, classification TEXT NOT NULL,
              confidence INTEGER NOT NULL, created_at TEXT NOT NULL
            );
            """
        )
        if not db.execute("SELECT 1 FROM playlists LIMIT 1").fetchone():
            db.executemany(
                "INSERT INTO playlists(name, enabled, detail, created_at) VALUES (?, ?, ?, ?)",
                [(name, enabled, detail, now()) for name, enabled, detail in INITIAL_PLAYLISTS],
            )
        if not db.execute("SELECT 1 FROM proposals LIMIT 1").fetchone():
            db.executemany(
                """INSERT INTO proposals(title, artist, source, tags, destination, confidence, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                [(*proposal, now()) for proposal in INITIAL_PROPOSALS],
            )
        db.commit()


class PlaylistPatch(BaseModel):
    enabled: bool


class ProposalPatch(BaseModel):
    status: str | None = None
    destination: str | None = None


app = FastAPI(title="Spotify Curator", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup() -> None:
    initialize()


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "storage": str(DB_PATH), "spotify": "not_configured"}


@app.get("/api/bootstrap")
def bootstrap() -> dict:
    with closing(connection()) as db:
        playlists = [dict(row) for row in db.execute("SELECT id, name, enabled, detail FROM playlists ORDER BY id")]
        proposals = [dict(row) for row in db.execute("SELECT * FROM proposals ORDER BY id")]
        return {"playlists": playlists, "proposals": proposals}


@app.patch("/api/playlists/{playlist_id}")
def patch_playlist(playlist_id: int, body: PlaylistPatch) -> dict:
    with closing(connection()) as db:
        result = db.execute("UPDATE playlists SET enabled = ? WHERE id = ?", (body.enabled, playlist_id))
        db.commit()
    if not result.rowcount:
        raise HTTPException(404, "Playlist non trovata")
    return {"ok": True}


@app.patch("/api/proposals/{proposal_id}")
def patch_proposal(proposal_id: int, body: ProposalPatch) -> dict:
    if body.status and body.status not in {"pending", "approved", "rejected"}:
        raise HTTPException(422, "Stato non valido")
    with closing(connection()) as db:
        existing = db.execute("SELECT id FROM proposals WHERE id = ?", (proposal_id,)).fetchone()
        if not existing:
            raise HTTPException(404, "Proposta non trovata")
        if body.status is not None:
            db.execute("UPDATE proposals SET status = ? WHERE id = ?", (body.status, proposal_id))
        if body.destination is not None:
            db.execute("UPDATE proposals SET destination = ? WHERE id = ?", (body.destination or None, proposal_id))
        db.commit()
    return {"ok": True}


@app.post("/api/proposals/apply")
def apply_proposals() -> dict:
    """Registra l'approvazione locale. Spotify sarà chiamato solo con OAuth configurato."""
    with closing(connection()) as db:
        cursor = db.execute(
            "UPDATE proposals SET applied_at = ? WHERE status = 'approved' AND applied_at IS NULL",
            (now(),),
        )
        db.commit()
    return {"applied": cursor.rowcount, "mode": "local-review"}


def classify_audio(filename: str, duration: float | None) -> tuple[str, int]:
    name = filename.lower()
    if any(word in name for word in ("club", "house", "groove", "bass")):
        return "groove club", 78
    if any(word in name for word in ("sunset", "golden", "ambient", "dream")):
        return "golden hour", 76
    if any(word in name for word in ("slow", "emotive", "night", "vocal")):
        return "slow burn", 74
    if duration and duration > 300:
        return "mākę mɜ fēəl", 62
    return "mainstage 2.0", 58


@app.post("/api/audio")
async def upload_audio(file: UploadFile = File(...)) -> dict:
    suffix = Path(file.filename or "audio").suffix.lower()
    if suffix not in {".wav", ".mp3", ".flac", ".m4a", ".ogg"}:
        raise HTTPException(415, "Formato audio non supportato")
    stored_name = f"{uuid.uuid4().hex}{suffix}"
    destination = AUDIO_DIR / stored_name
    with destination.open("wb") as target:
        shutil.copyfileobj(file.file, target)
    duration = None
    if suffix == ".wav":
        try:
            with wave.open(str(destination), "rb") as audio:
                duration = audio.getnframes() / audio.getframerate()
        except wave.Error:
            pass
    classification, confidence = classify_audio(file.filename or "audio", duration)
    with closing(connection()) as db:
        cursor = db.execute(
            """INSERT INTO audio_assets(filename, stored_path, duration_seconds, classification, confidence, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (file.filename or stored_name, str(destination), duration, classification, confidence, now()),
        )
        db.execute(
            """INSERT INTO proposals(title, artist, source, tags, destination, confidence, reason, created_at)
               VALUES (?, ?, 'File audio locale', ?, ?, ?, 'audio-fixture', ?)""",
            (Path(file.filename or stored_name).stem, "File locale", f"audio,{classification}", classification, confidence, now()),
        )
        db.commit()
    return {"id": cursor.lastrowid, "classification": classification, "confidence": confidence, "duration_seconds": duration}


if STATIC_DIR.exists():
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="web")
