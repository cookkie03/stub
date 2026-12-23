"""Reviewing tracks that already sit in a Target (D056).

A Target can hold tracks that do not represent it. Each imported membership is scored with the track itself left out of
every profile, and one of three things follows:

- at home: nothing else fits clearly better, so nothing is asked;
- move: one Target the track is not in fits clearly better, and the engine is confident about it;
- doubt: something fits clearly better but the engine is not sure of it, so the advice is to keep the track.

A membership the user decided (approved into the Target, or confirmed there) is stable and never asked about again, unless
the setting says old decisions may be looked at again. Even then only a clear move is proposed, and nothing moves by itself.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from collections import Counter
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

import numpy as np

from . import decision_events, matching, prefs, suppression
from .db import Database, now

MARGIN = 0.10          # how much better, in score, another Target has to fit before anything is asked
MOVE_CONFIDENCE = 60   # below this the advice is to keep the track where it is
STALE_AFTER = timedelta(hours=24)
SUMMARY = "review_summary"


@dataclass(frozen=True)
class Advice:
    kind: str                     # home | move | doubt
    best: matching.Ranked
    here: matching.Ranked
    ranked: list[matching.Ranked]


def without(profile: matching.Profile, track: matching.TrackData) -> matching.Profile:
    """The Target as it would be without this track, so a member cannot vouch for itself.

    The BPM band is left alone: one track barely moves a 10th to 90th percentile.
    """
    n = len(profile.members)
    if n < 2:
        return replace(profile, members=[], centroid=None, matrix=None, bpm_band=None, camelot=Counter(), tags={}, genres={}, artists=Counter())
    artists = profile.artists.copy()
    for artist, _ in track.artists:
        artists[artist] -= 1
    camelot = profile.camelot.copy()
    if camelot.get(track.camelot, 0) > 0:
        camelot[track.camelot] -= 1
    matrix, centroid = profile.matrix, profile.centroid
    if track.embedding is not None and matrix is not None:
        rest = matrix[~(matrix == track.embedding).all(axis=1)]
        matrix = rest if len(rest) else None
        total = rest.sum(axis=0) if len(rest) >= 2 else None
        centroid = None if total is None else total / (np.linalg.norm(total) or 1.0)
    return replace(profile, members=[m for m in profile.members if m != track.id], matrix=matrix, centroid=centroid,
                   artists=+artists, camelot=+camelot,
                   tags={k: max(0.0, (v * n - track.tags.get(k, 0.0)) / (n - 1)) for k, v in profile.tags.items()},
                   genres={k: max(0.0, (v * n - track.genres.get(k, 0.0)) / (n - 1)) for k, v in profile.genres.items()})


def advise(engine: matching.Engine, track_id: str, homes: set[int], margin: float = MARGIN,
           confidence: int = MOVE_CONFIDENCE) -> dict[int, Advice]:
    """What to do with one track in each Target it sits in."""
    track = engine.tracks[track_id]
    profiles = [without(p, track) if p.playlist_id in homes else p for p in engine.targets]
    ranked = engine.rank(track_id, profiles)
    if not ranked or ranked[0].score <= 0:
        return {}
    best = ranked[0]
    out = {}
    for here in (r for r in ranked if r.playlist_id in homes):
        if best.playlist_id in homes or best.score - here.score < margin:
            kind = "home"  # including a copy elsewhere: being in two Targets is not a mistake
        else:
            kind = "move" if best.confidence >= confidence else "doubt"
        out[here.playlist_id] = Advice(kind, best, here, ranked)
    return out


_guard = threading.Lock()
_running: set[str] = set()


def refresh(database: Database, user_id: str) -> dict | None:
    """Look through every Target once. Like the Inbox queue, it ranks on a snapshot and writes only what changed."""
    with _guard:
        if user_id in _running:
            return None
        _running.add(user_id)
    try:
        return _refresh(database, user_id)
    finally:
        with _guard:
            _running.discard(user_id)


def _refresh(database: Database, user_id: str) -> dict:
    with database.session() as db:
        engine = matching.Engine.load(db, user_id)
        engine.rejected = set()  # rejections are per source, as in proposals.regenerate
        targets = {r["id"]: r for r in db.execute("SELECT * FROM playlists WHERE spotify_user_id=? AND role='target'", (user_id,))}
        homes: dict[str, dict[int, sqlite3.Row]] = {}
        for r in db.execute("SELECT * FROM target_memberships WHERE spotify_user_id=?", (user_id,)):
            homes.setdefault(r["track_id"], {})[r["target_playlist_id"]] = r
        existing = {(r["track_id"], r["source_playlist_id"], r["target_playlist_id"]): r for r in db.execute(
            "SELECT * FROM proposals WHERE spotify_user_id=?", (user_id,))}
        ignored = {r[0] for r in db.execute("SELECT track_id FROM track_suppressions WHERE spotify_user_id=?", (user_id,))}
        months = prefs.review_after_months(db)
    leaving = {(t, s) for (t, s, _), r in existing.items() if r["status"] == "approved"}  # already on its way somewhere
    old_before = (datetime.now(UTC) - timedelta(days=30.44 * months)).isoformat() if months else ""
    summary = {"home": 0, "stable": 0, "move": 0, "doubt": 0}
    live, inserts, updates, reopened = set(), [], [], []
    for track_id, places in homes.items():
        asked = {}
        for target_id, member in places.items():
            old = member["state"] != "imported" and member["decided_at"] < old_before
            if member["state"] != "imported" and not old:
                summary["stable"] += 1
            elif track_id not in ignored and (track_id, target_id) not in leaving and prefs.editable_source(targets[target_id]):
                asked[target_id] = member["decided_at"] if old else None
        if not asked or track_id not in engine.tracks:
            continue
        advice = advise(engine, track_id, set(places), MARGIN, MOVE_CONFIDENCE)
        for target_id, decided_at in asked.items():
            a = advice.get(target_id)
            if a is None:
                continue  # nothing to judge it by
            if a.kind == "home" or (decided_at and a.kind == "doubt"):
                summary["home"] += 1
                continue
            goes = a.best if a.kind == "move" else a.here
            key = (track_id, target_id, goes.playlist_id)
            row = existing.get(key)
            if row and row["status"] != "pending":
                if not (decided_at and row["status"] == "replaced"):
                    continue  # answered already
                reopened.append(row)  # closed by the old confirmation, which stays on record
            summary[a.kind] += 1
            live.add(key)
            values = (1 if a.kind == "move" else 2, goes.confidence, json.dumps(_reasons(a, targets[target_id]["name"], decided_at), ensure_ascii=False),
                      json.dumps(_others(a, goes)))
            if not row:
                inserts.append((*key, *values))
            elif (row["choice"], row["confidence"], row["match_reasons"], row["alternatives"]) != values:
                updates.append((*values, row["id"]))
    deletes = [(r["id"],) for key, r in existing.items() if r["kind"] == "review" and r["status"] == "pending" and key not in live]
    stamp = now()
    summary["refreshed_at"] = stamp
    with database.session() as db:
        db.executemany("DELETE FROM proposals WHERE id=? AND status='pending'", deletes)
        for row in reopened:
            decision_events.record(db, row, "pending", "age")
            db.execute("UPDATE proposals SET status='pending', decided_at=NULL, replaced_by=NULL, replaced_was=NULL WHERE id=? AND status='replaced'",
                       (row["id"],))
        db.executemany("""UPDATE proposals SET choice=?, confidence=?, match_reasons=?, alternatives=?, updated_at=?
                          WHERE id=? AND status='pending'""", [(*u[:4], stamp, u[4]) for u in updates])
        db.executemany(
            """INSERT OR IGNORE INTO proposals(spotify_user_id, track_id, source_playlist_id, target_playlist_id, choice, confidence,
                 match_reasons, alternatives, kind, keep_in_source, status, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'review', 0, 'pending', ?, ?)""", [(user_id, *i, stamp, stamp) for i in inserts])
        drop_departed(db, user_id)
        suppression.enforce(db, user_id)
        prefs.put(db, SUMMARY, json.dumps(summary))
    return summary


def _reasons(a: Advice, here: str, decided_at: str | None) -> list[str]:
    if a.kind == "doubt":
        out = [f"Keep it: “{a.best.name}” may fit better, but not surely enough to move it"]
    else:
        out = list(a.best.reasons)
    return [f"You last decided on it in “{here}” on {decided_at[:10]}", *out] if decided_at else out


def _others(a: Advice, goes: matching.Ranked) -> list[dict]:
    """The Target it is in now always comes along, so the card can show both figures."""
    first = [] if goes is a.here else [a.here]
    rest = [r for r in a.ranked if r is not goes and r is not a.here and r.score > 0]
    return [{"playlist_id": r.playlist_id, "confidence": r.confidence} for r in (first + rest)[:4]]


def drop_departed(db: sqlite3.Connection, user_id: str) -> None:
    """A sync or a role change can end a membership: its open question goes with it. Decisions stay."""
    db.execute("""DELETE FROM proposals WHERE spotify_user_id=? AND kind='review' AND status IN ('pending', 'ignored') AND (
                    source_playlist_id NOT IN (SELECT id FROM playlists WHERE role='target' AND removed_remotely_at IS NULL)
                    OR target_playlist_id NOT IN (SELECT id FROM playlists WHERE role='target' AND removed_remotely_at IS NULL)
                    OR NOT EXISTS (SELECT 1 FROM playlist_items i WHERE i.playlist_id=proposals.source_playlist_id
                                   AND i.track_id=proposals.track_id))""", (user_id,))


def status(db: sqlite3.Connection, user_id: str) -> dict:
    saved = json.loads(prefs.get(db, SUMMARY, "null"))
    due = not saved or datetime.fromisoformat(saved["refreshed_at"]) < datetime.now(UTC) - STALE_AFTER
    return {"running": user_id in _running, "due": due, "summary": saved,
            "waiting": db.execute("SELECT COUNT(*) FROM proposals WHERE spotify_user_id=? AND kind='review' AND status='pending'",
                                  (user_id,)).fetchone()[0]}
