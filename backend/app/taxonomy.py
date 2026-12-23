"""Categories, parents and aliases of the tags, and what each number about a track means (D050).

An *indicator* is a number on its own scale. A *tag* is a word that applies or not; its confidence says how sure its source
is, which is not how strongly the track has that quality. Artists and dates are metadata (``catalog``), never tags.
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter

VERSION = 1
CATEGORIES = {  # code -> (label, what it holds)
    "genre": ("Genre and style", "What kind of music it is; a style sits under its genre"),
    "mood": ("Mood", "The feeling the sound suggests: an opinion of the model, or yours"),
    "sensation": ("Context", "When or where it would fit"),
    "era": ("Era sound", "The production style it recalls, not when it came out"),
    "technical": ("Voice and technique", "What is in the recording"),
    "custom": ("Yours", "Tags you added"),
}
PARENTS = {"progressive-house": "house", "tech-house": "house", "bass-house": "house", "afro-house": "house", "deep-house": "house",
           "big-room": "house", "melodic-techno": "techno", "house": "electronic", "techno": "electronic", "future-bass": "electronic",
           "dubstep": "electronic", "drum-and-bass": "electronic", "trance": "electronic", "synthwave": "electronic",
           "downtempo": "electronic", "ambient": "electronic", "indie-electronic": "electronic"}
ALIASES = {"drum-n-bass": "drum-and-bass", "dnb": "drum-and-bass", "d-and-b": "drum-and-bass", "hiphop": "hip-hop",
           "bigroom": "big-room", "relaxing": "chill"}

# What ``track_tags.confidence`` is, by source. Values of different sources are not comparable.
CONFIDENCE = {
    "clap_zero_shot": "Share of the match among the tags of the same category. One tag always leads, even when none fits well.",
    "essentia_effnet": "Score of a classifier trained on labelled music, separately for each tag.",
    "essentia": "Measured from the signal.",
    "manual": "Added by you.",
}

# key, name, kind, unit, low, high, model, description. Bounds are the scale's, None when it is open.
INDICATORS = [
    ("bpm", "Tempo", "measured", "BPM", 70, 200, "essentia-rhythm2013", "Beats per minute, folded into 70–200: half and double time read the same."),
    ("loudness_lufs", "Loudness", "measured", "LUFS", None, 0, "essentia-ebur128", "Integrated loudness of the analyzed excerpts. Closer to 0 is louder."),
    ("loudness_range_lra", "Loudness range", "measured", "LU", 0, None, "essentia-ebur128", "Difference between the quiet and the loud parts."),
    ("danceability", "Danceability", "estimated", None, 0, 1, "effnet-discogs", "How sure the model is that you can dance to it. Most club music reads close to 1."),
    ("instrumentalness", "Instrumental", "estimated", None, 0, 1, "effnet-discogs", "How sure the model is that there is no voice."),
    ("happy", "Happy", "estimated", None, 0, 1, "effnet-discogs", "How sure the model is that it sounds happy."),
    ("sad", "Sad", "estimated", None, 0, 1, "effnet-discogs", "How sure the model is that it sounds sad. Calm music scores high too."),
    ("relaxed", "Relaxed", "estimated", None, 0, 1, "effnet-discogs", "How sure the model is that it sounds relaxed."),
    ("aggressive", "Aggressive", "estimated", None, 0, 1, "effnet-discogs", "How sure the model is that it sounds aggressive."),
    ("party", "Party", "estimated", None, 0, 1, "effnet-discogs", "How sure the model is that it suits a party. High on most of an electronic library."),
]
MOOD_KEYS = ("happy", "sad", "relaxed", "aggressive", "party")


def slug(name: str) -> str:
    return "-".join(name.strip().lower().replace("&", "and").replace("_", " ").split())


def split_genre(label: str) -> tuple[str, str | None]:
    """Discogs labels read ``Electronic---Deep House``: the style, and the genre it belongs to."""
    parent, _, style = label.rpartition("---")
    return slug(style), slug(parent) or None


def aliases(db: sqlite3.Connection) -> dict[str, str]:
    return {r[0]: r[1] for r in db.execute("SELECT alias, tag_name FROM tag_aliases")}


def register(db: sqlite3.Connection, name: str, category: str, parent: str | None = None, source: str = "model") -> None:
    """Make sure a tag exists. What is already known, a user's edit above all, is never overwritten."""
    if parent and parent != name:
        register(db, parent, category, PARENTS.get(parent), source)
    db.execute("INSERT OR IGNORE INTO tags(tag_name, category, parent, source) VALUES (?, ?, ?, ?)",
               (name, category, parent if parent != name else None, source))


def seed(db: sqlite3.Connection) -> None:
    """Presets, vocabulary and the genres already found. Safe to run at every start."""
    known = aliases(db)
    for r in db.execute("SELECT tag_name, category, source FROM tag_vocabulary").fetchall():
        if r["tag_name"] in known:  # merged into another tag
            continue
        register(db, r["tag_name"], r["category"], PARENTS.get(r["tag_name"]), "user" if r["source"] == "user" else "preset")
    for name, tag in ALIASES.items():
        if not db.execute("SELECT 1 FROM tags WHERE tag_name=? AND source='user'", (name,)).fetchone():
            db.execute("INSERT OR IGNORE INTO tag_aliases(alias, tag_name) SELECT ?, tag_name FROM tags WHERE tag_name=?", (name, tag))


def adopt_existing(db: sqlite3.Connection) -> None:
    """Once, after the migration: tags stored before the taxonomy get a category, a parent and their canonical name."""
    seed(db)
    known = aliases(db)
    labels: Counter = Counter()
    for (genres,) in db.execute("SELECT genres_json FROM track_audio_features"):
        labels.update(g["label"] for g in json.loads(genres or "[]"))
    for label, _ in sorted(labels.items(), key=lambda kv: (-kv[1], kv[0])):  # a style with two genres keeps the usual one
        name, parent = split_genre(label)
        register(db, known.get(name, name), "genre", parent)
    for r in db.execute("SELECT tag_name, MIN(category) category, MAX(is_manual) manual FROM track_tags WHERE model_source != 'essentia' GROUP BY 1").fetchall():
        if r["tag_name"] not in known:
            register(db, r["tag_name"], r["category"], None, "user" if r["manual"] else "model")
    for alias, name in known.items():
        rename(db, alias, name)


def rename(db: sqlite3.Connection, old: str, new: str) -> None:
    """Move the assignments of ``old`` to ``new``; where a track already has both from one source, one is enough."""
    db.execute("UPDATE OR IGNORE track_tags SET tag_name=? WHERE tag_name=?", (new, old))
    db.execute("DELETE FROM track_tags WHERE tag_name=?", (old,))


def indicators(features: dict) -> list[dict]:
    """Every indicator that has a value, with its scale and where it comes from."""
    moods = features.get("moods_json")
    moods = json.loads(moods) if isinstance(moods, str) else moods or {}
    out = []
    for key, name, kind, unit, low, high, model, text in INDICATORS:
        value = moods.get(key) if key in MOOD_KEYS else features.get(key)
        if value is not None:
            out.append({"key": key, "name": name, "kind": kind, "unit": unit, "min": low, "max": high, "model": model,
                        "description": text, "value": value, "group": "mood" if key in MOOD_KEYS else "sound"})
    return out
