"""Prototype audio upload (stored on disk). Removed by D018 in M1."""
from __future__ import annotations

import shutil
import uuid
import wave
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Request, UploadFile

from ..db import now
from .deps import db_of, settings_of

router = APIRouter()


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


@router.post("/api/audio")
async def upload_audio(request: Request, file: UploadFile = File(...)) -> dict:  # noqa: B008
    suffix = Path(file.filename or "audio").suffix.lower()
    if suffix not in {".wav", ".mp3", ".flac", ".m4a", ".ogg"}:
        raise HTTPException(415, "Formato audio non supportato")
    audio_dir = settings_of(request).data_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    destination = audio_dir / f"{uuid.uuid4().hex}{suffix}"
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
    with db_of(request).session() as db:
        cursor = db.execute(
            "INSERT INTO audio_assets(filename, stored_path, duration_seconds, classification, confidence, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (file.filename or destination.name, str(destination), duration, classification, confidence, now()))
        db.execute(
            """INSERT INTO proposals(title, artist, source, tags, destination, confidence, reason, created_at)
               VALUES (?, ?, 'File audio locale', ?, ?, ?, 'audio-fixture', ?)""",
            (Path(file.filename or destination.name).stem, "File locale", f"audio,{classification}", classification, confidence, now()))
    return {"id": cursor.lastrowid, "classification": classification, "confidence": confidence, "duration_seconds": duration}
