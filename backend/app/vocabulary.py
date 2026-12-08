"""Preset tag vocabulary (CONTEXT.md §5 + README taxonomy). Editable from the UI (D002)."""
from __future__ import annotations

import sqlite3

PRESETS: list[tuple[str, str, str]] = [
    # genre
    ("big-room", "genre", "big room festival electro house with huge drops"),
    ("progressive-house", "genre", "progressive house with euphoric melodic synth leads"),
    ("golden-era-edm", "era", "2012-2016 golden era festival EDM mainstage anthem"),
    ("modern-mainstage", "era", "modern 2022 festival mainstage electronic dance music"),
    ("melodic-techno", "genre", "melodic techno with hypnotic arpeggios"),
    ("techno", "genre", "driving dark techno"),
    ("tech-house", "genre", "groovy tech house with punchy bass"),
    ("house", "genre", "house music four on the floor groove"),
    ("bass-house", "genre", "bass house with heavy wobbling bass"),
    ("afro-house", "genre", "afro house with organic percussion"),
    ("deep-house", "genre", "deep house warm chords"),
    ("future-bass", "genre", "future bass with lush supersaw chords"),
    ("dubstep", "genre", "dubstep with aggressive wobble bass"),
    ("drum-and-bass", "genre", "drum and bass fast breakbeats"),
    ("trance", "genre", "uplifting trance with soaring pads"),
    ("synthwave", "genre", "retro synthwave 80s synthesizers"),
    ("downtempo", "genre", "downtempo chill electronica"),
    ("ambient", "genre", "ambient atmospheric soundscape"),
    ("indie-electronic", "genre", "indie electronic with vocals"),
    ("pop", "genre", "pop song with catchy vocals"),
    ("hip-hop", "genre", "hip hop beat with rap vocals"),
    ("piano", "genre", "solo piano neoclassical"),
    # mood
    ("euphoric", "mood", "euphoric uplifting energetic music"),
    ("dark", "mood", "dark ominous moody music"),
    ("melancholic", "mood", "melancholic sad emotional music"),
    ("uplifting", "mood", "uplifting happy positive music"),
    ("hypnotic", "mood", "hypnotic repetitive trance-inducing music"),
    ("dreamy", "mood", "dreamy ethereal soft music"),
    ("aggressive", "mood", "aggressive intense hard-hitting music"),
    ("chill", "mood", "relaxed chill calm music"),
    # sensation / context
    ("peak-time-festival", "sensation", "peak time festival main stage crowd anthem"),
    ("sunset-session", "sensation", "warm sunset session music"),
    ("night-drive", "sensation", "night drive music"),
    ("deep-focus", "sensation", "music for deep focus and concentration"),
    ("afterhours", "sensation", "afterhours club music late night"),
    ("groove", "sensation", "groovy danceable club rhythm"),
    # technical
    ("vocal-heavy", "technical", "song with prominent singing vocals"),
    ("instrumental", "technical", "instrumental music without vocals"),
]


def seed_vocabulary(db: sqlite3.Connection) -> None:
    db.executemany(
        "INSERT OR IGNORE INTO tag_vocabulary(tag_name, category, prompt, enabled, source) VALUES (?, ?, ?, 1, 'preset')",
        PRESETS,
    )
