"""What a track's Spotify metadata says without any audio: its artists with their part, its dates, its version (D050).

Deterministic and versioned: raise ``RULES`` when a rule changes and every track is derived again at the next start.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import UTC, datetime

from .db import now

RULES = 1
PRECISION = {4: "year", 7: "month", 10: "day"}
FEATURED = re.compile(r"[\(\[\s](?:feat\.?|ft\.?|featuring|with)\s+([^\)\]]+)", re.IGNORECASE)
# First match wins: a "Live Remastered" is a live recording first.
VERSIONS = [(kind, re.compile(pattern, re.IGNORECASE)) for kind, pattern in (
    ("re-recording", r"\bre-?record(?:ed|ing)\b|\b(?:my|his|her|their|\w+'s) version\b"),
    ("live", r"[\(\[-]\s*(?:recorded )?live\b|\blive (?:at|from|in|version|session)\b"),
    ("remix", r"\b(?:remix|rmx|rework|bootleg)\b"),
    ("acoustic", r"\b(?:acoustic|unplugged)\b"),
    ("remaster", r"\bremaster(?:ed)?\b"),
    ("edit", r"\bedit\b"),
    ("extended", r"\b(?:extended|club) (?:mix|version)\b"),
)]


def artist_key(artist: dict) -> str:
    return artist.get("id") or "name:" + " ".join((artist.get("name") or "").casefold().split())


def artist_roles(title: str, artists: list[dict]) -> list[tuple[str, str, int, str]]:
    """(id, name, position, role). Spotify credits a flat list: the first is the lead, one the title presents as a
    guest is featured, any other is a contributor (a duo, a remixer): the metadata does not say more."""
    found = FEATURED.search(title or "")
    guests = found.group(1).casefold() if found else ""
    out, seen = [], set()
    for position, artist in enumerate(artists):
        key, name = artist_key(artist), artist.get("name") or ""
        if key in seen or key == "name:":
            continue
        seen.add(key)
        named = bool(name) and re.search(rf"(?<!\w){re.escape(name.casefold())}(?!\w)", guests) is not None
        out.append((key, name, position, "primary" if position == 0 else "featured" if named else "contributor"))
    return out


def version_kind(title: str) -> str | None:
    return next((kind for kind, pattern in VERSIONS if pattern.search(title or "")), None)


def isrc_year(isrc: str | None) -> int | None:
    """Year in which the code was assigned (characters 6-7): near the first release for most recordings since 1990."""
    if not isrc or not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}\d{7}", isrc.replace("-", "").upper()):
        return None
    short = int(isrc.replace("-", "")[5:7])
    current = datetime.now(UTC).year
    return 2000 + short if 2000 + short <= current else 1900 + short


def dates(release_date: str | None, isrc: str | None) -> dict:
    """Unknown stays None. An ISRC can only move the recording back: a reissue carries the code of the original, while
    a code newer than the edition is an old recording registered late."""
    text = release_date or ""
    precision = PRECISION.get(len(text)) if re.fullmatch(r"[1-9]\d{3}(-\d\d){0,2}", text) else None
    released = int(text[:4]) if precision else None
    coded = isrc_year(isrc)
    if released is None:
        return {"release_precision": None, "release_year": None, "recording_year": coded, "recording_source": "isrc" if coded else None}
    earlier = coded is not None and coded < released
    return {"release_precision": precision, "release_year": released, "recording_year": coded if earlier else released,
            "recording_source": "isrc" if earlier else "release_date"}


def derive(db: sqlite3.Connection, track_id: str) -> None:
    """Rebuild what is derived from one track's stored metadata. Tags, manual ones included, are never touched."""
    row = db.execute("SELECT title, artists_json, isrc, release_date FROM tracks WHERE id=?", (track_id,)).fetchone()
    stamp = now()
    db.execute("DELETE FROM track_artists WHERE track_id=?", (track_id,))
    for key, name, position, role in artist_roles(row["title"], json.loads(row["artists_json"] or "[]")):
        db.execute("""INSERT INTO artists(artist_id, name, updated_at) VALUES (?, ?, ?) ON CONFLICT(artist_id) DO UPDATE
                      SET name=excluded.name, updated_at=excluded.updated_at WHERE artists.name != excluded.name""", (key, name, stamp))
        db.execute("INSERT INTO track_artists VALUES (?, ?, ?, ?)", (track_id, key, position, role))
    values = {**dates(row["release_date"], row["isrc"]), "version_kind": version_kind(row["title"]), "catalog_version": RULES}
    db.execute(f"UPDATE tracks SET {', '.join(f'{k}=?' for k in values)} WHERE id=?", (*values.values(), track_id))


def refresh(db: sqlite3.Connection) -> int:
    """Derive every track that predates the current rules; returns how many."""
    stale = [r[0] for r in db.execute("SELECT id FROM tracks WHERE catalog_version != ? ORDER BY updated_at", (RULES,))]
    for track_id in stale:
        derive(db, track_id)
    return len(stale)
