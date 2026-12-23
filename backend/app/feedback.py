"""What the user says about tracks (D052), kept apart from what the models estimate and from Deck decisions.

``feedback_events`` is append-only: changing or withdrawing a statement adds an event, and the current state is the last
event of each subject. No event means *not rated*, which is neither neutral nor negative; nothing here is ever inferred
from a skip, a rejection or silence. Statements about a recording hold for its other Spotify ids too (same ISRC); a remix
has its own ISRC and is another track.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field

from . import prefs, taxonomy
from .db import now

VERSION = 1  # of the rules that turn feedback into a ranking
USE = "feedback_in_matching"

# kind -> (scope, allowed values, what it says). Scope "track": the song itself. "tag": one quality of it, named by
# ``subject``. "pair": the song in one Target, and nothing about the song elsewhere.
KINDS: dict[str, tuple[str, tuple[str, ...] | None, str]] = {
    "liking": ("track", ("like", "neutral", "dislike"), "Your taste. Never changes where a track fits."),
    "familiarity": ("track", ("known", "new"), "Whether you knew it. Not a judgement."),
    "tag": ("tag", ("right", "wrong"), "Whether a tag describes the track. A wrong one stops counting, a right one counts in full."),
    "quality": ("tag", ("like", "dislike"), "A quality you like or dislike in this track, whatever you think of the rest."),
    "fit": ("pair", ("yes", "unsure", "no"), "Whether it belongs in the Target, whatever you think of the track."),
    "reason": ("pair", ("for", "against"), "What makes it fit or not."),
    "note": ("track or pair", None, "Free text. Kept as written, never interpreted."),
}
REASONS = {"sound": "Sound", "energy": "Energy", "mood": "Mood", "genre": "Genre", "tempo": "Tempo", "era": "Era", "voice": "Voice",
           "intent": "What the Target is for", "variety": "Variety"}
NOTE_LENGTH = 1000


@dataclass
class Given:
    """The feedback in force that the ranking uses."""
    fits: dict[tuple[str, int], str] = field(default_factory=dict)        # (recording, Target) -> yes, no, unsure
    tags: dict[str, dict[str, str]] = field(default_factory=dict)         # recording -> tag -> right, wrong

    def correct_tags(self, tracks: dict) -> None:
        for track in tracks.values() if self.tags else ():
            for tag, verdict in self.tags.get(track.recording, {}).items():
                if verdict == "right":
                    track.tags[tag] = 1.0
                else:
                    track.tags.pop(tag, None)

    def teach(self, target_id: int, members: list, tracks: dict) -> list:
        """A track said to fit counts as a member of the profile, one said not to fit does not, member or not."""
        said = {recording: v for (recording, target), v in self.fits.items() if target == target_id}
        if not said:
            return members
        kept = [m for m in members if said.get(m.recording) != "no"]
        have = {m.recording for m in kept}
        for track in tracks.values():
            if said.get(track.recording) == "yes" and track.recording not in have:
                have.add(track.recording)
                kept.append(track)
        return kept


def used(db: sqlite3.Connection) -> bool:
    return prefs.get(db, USE, "1") == "1"


def recording_of(db: sqlite3.Connection, track_id: str) -> str | None:
    """Same rule as ``matching.TrackData.recording``."""
    row = db.execute("SELECT isrc FROM tracks WHERE id=?", (track_id,)).fetchone()
    return None if row is None else (row["isrc"] or "").upper() or track_id


def current(db: sqlite3.Connection, user_id: str) -> Given:
    given, renamed = Given(), taxonomy.aliases(db)  # a tag may have been merged since
    for r in db.execute("""SELECT recording, target_playlist_id, kind, subject, value FROM feedback
                           WHERE spotify_user_id=? AND kind IN ('fit', 'tag')""", (user_id,)):
        if r["kind"] == "fit":
            given.fits[r["recording"], r["target_playlist_id"]] = r["value"]
        else:
            given.tags.setdefault(r["recording"], {})[renamed.get(r["subject"], r["subject"])] = r["value"]
    return given


def add(db: sqlite3.Connection, user_id: str, track_id: str, kind: str, value: str | None, *, target_id: int | None = None,
        subject: str = "", origin: str = "library", context: dict | None = None) -> bool:
    """Record a statement, or its withdrawal (``value`` None). Repeating what already holds adds nothing."""
    recording = recording_of(db, track_id)
    row = db.execute("""SELECT value FROM feedback WHERE spotify_user_id=? AND recording=? AND target_playlist_id IS ?
                        AND kind=? AND subject=?""", (user_id, recording, target_id, kind, subject)).fetchone()
    if (row["value"] if row else None) == value:
        return False
    db.execute("""INSERT INTO feedback_events(spotify_user_id, track_id, recording, target_playlist_id, kind, subject, value,
                                              origin, context, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
               (user_id, track_id, recording, target_id, kind, subject, value, origin, json.dumps(context or {}), now()))
    return True
