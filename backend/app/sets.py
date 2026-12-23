"""Sets (D058, docs/SETS.md): briefs, versions and edits. Nothing here calls Spotify: that is ``sets_create``."""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import threading
import time
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field, field_validator

from . import sets_engine as engine
from . import sets_text
from .db import Database, now

KEEP_SECONDS = 600
UNSURE = "Spotify did not confirm the playlist. It may exist."


class SetError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


class Brief(BaseModel):
    """What the user asks for. Limits (tempo, tags, artists) are hard; Targets, wanted tags and the sentence also rank."""
    minutes: int = Field(90, ge=10, le=600)
    targets: list[int] = Field(default_factory=list, max_length=30)
    only: bool = False                       # only tracks that already sit in those playlists
    sentence: str = Field("", max_length=400)
    want: list[str] = Field(default_factory=list, max_length=40)
    avoid: list[str] = Field(default_factory=list, max_length=40)
    bpm_min: float | None = Field(None, ge=0, le=400)
    bpm_max: float | None = Field(None, ge=0, le=400)
    per_artist: int = Field(2, ge=1, le=20)
    shape: Literal["warm", "night", "peak", "down", "free"] = "night"
    joins: Literal["smooth", "even", "loose"] = "smooth"
    out_artists: list[str] = Field(default_factory=list, max_length=200)
    out_tracks: list[str] = Field(default_factory=list, max_length=500)

    @field_validator("sentence")
    @classmethod
    def _clean(cls, value: str) -> str:
        return sets_text.clean(value)

    def has_theme(self) -> bool:
        return bool(self.targets or self.want or self.sentence)


# ----- the library in memory ----------------------------------------------------------------------------------------------

_cache: dict[str, tuple[tuple, engine.Library]] = {}
_cache_lock = threading.Lock()
_timer: threading.Timer | None = None
building = threading.Lock()  # one build at a time


def _stamp(db: sqlite3.Connection) -> tuple:
    return tuple(db.execute("""SELECT (SELECT COUNT(*) FROM tracks), (SELECT MAX(updated_at) FROM playlists),
        (SELECT COUNT(*) FROM playlist_items), (SELECT MAX(analyzed_at) FROM track_audio_features), (SELECT COUNT(*) FROM track_embeddings),
        (SELECT MAX(id) FROM track_tags), (SELECT COUNT(*) FROM track_tags), (SELECT MAX(id) FROM feedback_events)""").fetchone())


def _forget() -> None:
    with _cache_lock:
        _cache.clear()


def library(db: sqlite3.Connection, user_id: str) -> engine.Library:
    """The library as arrays, kept for ten minutes after the last use so that edits answer at once."""
    global _timer
    path = db.execute("PRAGMA database_list").fetchone()[2]
    key, stamp = f"{path}:{user_id}", _stamp(db)
    with _cache_lock:
        held = _cache.get(key)
        if held is None or held[0] != stamp:
            held = (stamp, engine.load(db, user_id))
            _cache[key] = held
        if _timer:
            _timer.cancel()
        _timer = threading.Timer(KEEP_SECONDS, _forget)
        _timer.daemon = True
        _timer.start()
    return held[1]


def tag_options(db: sqlite3.Connection, user_id: str) -> list[dict]:
    """Every tag a set can want or leave out, most used first. Tempo tags stay out: tempo has its own range."""
    lib = library(db, user_id)
    counts: dict[str, int] = {}
    for i in np.flatnonzero(lib.heard):
        for tag in lib.tags[i]:
            counts[tag] = counts.get(tag, 0) + 1
    known = categories(db)
    return [{"tag": t, "category": known.get(t, "tag"), "count": c} for t, c in sorted(counts.items(), key=lambda x: (-x[1], x[0]))]


def categories(db: sqlite3.Connection) -> dict[str, str]:
    """genre, mood, or tag for all the others, as the Library groups them."""
    return {r[0]: r[1] if r[1] in ("genre", "mood") else "tag"
            for r in db.execute("SELECT tag_name, MIN(category) FROM track_tags WHERE model_source != 'essentia' GROUP BY tag_name")}


def _members(db: sqlite3.Connection, user_id: str, brief: Brief) -> dict[int, list[str]]:
    out = {}
    for pid in brief.targets:
        if not db.execute("SELECT 1 FROM playlists WHERE id=? AND spotify_user_id=?", (pid, user_id)).fetchone():
            raise SetError(404, "One of the chosen playlists is gone")
        out[pid] = [r[0] for r in db.execute("SELECT DISTINCT track_id FROM playlist_items WHERE playlist_id=?", (pid,))]
    return out


def _limits(db: sqlite3.Connection, lib: engine.Library, brief: Brief, members: dict[int, list[str]]) -> list[engine.Limit]:
    inside = {t for ids in members.values() for t in ids} if brief.only and members else None
    return engine.limits(lib, brief.model_dump(), categories(db), inside)


def _allowed(lib: engine.Library, limits: list[engine.Limit]) -> np.ndarray:
    return np.logical_and.reduce([np.ones(len(lib.ids), bool), *[limit.keep for limit in limits]])


def count(db: sqlite3.Connection, user_id: str, brief: Brief) -> dict:
    """How many tracks a brief can draw on, and how many each limit alone keeps out."""
    lib = library(db, user_id)
    limits = _limits(db, lib, brief, _members(db, user_id, brief))
    allowed = _allowed(lib, limits)
    seen, artists, fits = set(), {}, 0
    for i in np.flatnonzero(allowed):
        if lib.recordings[i] in seen:
            continue
        seen.add(lib.recordings[i])
        if any(artists.get(n, 0) >= brief.per_artist for n in lib.names[i]):
            continue
        for n in lib.names[i]:
            artists[n] = artists.get(n, 0) + 1
        fits += 1
    removed = []
    for limit in limits:
        others = _allowed(lib, [x for x in limits if x is not limit])
        removed.append({"key": limit.key, "label": limit.label, "tracks": int((others & ~limit.keep).sum())})
    if len(seen) > fits:
        removed.append({"key": "per_artist", "label": f"More than {brief.per_artist} by one artist", "tracks": len(seen) - fits})
    return {"library": len(lib.ids), "fits": fits, "needed": engine.track_count(lib, brief.minutes, np.flatnonzero(allowed).tolist()),
            "removed": sorted((r for r in removed if r["tracks"]), key=lambda r: -r["tracks"])}


def closest(db: sqlite3.Connection, user_id: str, sentence: str, size: int = 5) -> list[dict]:
    """The tracks nearest to a sentence, so the user can judge what the model understood."""
    vector = sets_text.vector(sentence)
    if vector is None:
        return []
    lib = library(db, user_id)
    if len(vector) != lib.embedding.shape[1]:
        return []
    score = np.where(lib.heard, lib.embedding @ vector, -2)
    out, seen = [], set()
    for i in np.argsort(-score, kind="stable"):
        if len(out) == size or not lib.heard[i]:
            break
        if lib.recordings[i] not in seen:
            seen.add(lib.recordings[i])
            out.append({"track_id": lib.ids[i], "title": lib.titles[i], "artists": lib.artists[i]})
    return out


# ----- building -----------------------------------------------------------------------------------------------------------

def _off(lib: engine.Library, brief: Brief, members: dict[int, list[str]]) -> np.ndarray:
    vector = None
    if brief.sentence:
        vector = sets_text.vector(brief.sentence)
        if vector is None:
            raise SetError(409, "Your sentence has not been read yet. Wait for it, or build without it.")
        if len(vector) != lib.embedding.shape[1]:
            raise SetError(409, "Your sentence cannot be compared with this library. Build without it.")
    return engine.fit(lib, brief.model_dump(), {p: [lib.at[t] for t in ids if t in lib.at] for p, ids in members.items()}, vector)


def _build(db: sqlite3.Connection, user_id: str, brief: Brief, pins: list[tuple[int, str]], seed: int) -> tuple[engine.Library, engine.Built, int]:
    if not brief.has_theme():
        raise SetError(400, "Choose a playlist, a tag or a sentence to start from")
    if not building.acquire(timeout=30):
        raise SetError(409, "Another set is being built. Try again in a moment.")
    try:
        started = time.perf_counter()
        lib = library(db, user_id)
        members = _members(db, user_id, brief)
        allowed = _allowed(lib, _limits(db, lib, brief, members))
        built = engine.build(lib, brief.model_dump(), allowed, _off(lib, brief, members), seed,
                             [(place, lib.at[t]) for place, t in pins if t in lib.at])
    finally:
        building.release()
    if len(built.order) < 2:
        raise SetError(409, "Fewer than two tracks fit this brief. Loosen a limit.")
    return lib, built, int((time.perf_counter() - started) * 1000)


def _add_version(db: sqlite3.Connection, set_id: int, brief: dict, seed: int, cost: float | None, ms: int | None, items: list[tuple]) -> int:
    """items: (track_id, pinned, how, title, artists) in order."""
    number = (db.execute("SELECT MAX(number) FROM set_versions WHERE set_id=?", (set_id,)).fetchone()[0] or 0) + 1
    version_id = db.execute("""INSERT INTO set_versions(set_id, number, brief, seed, engine, cost, build_ms, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", (set_id, number, json.dumps(brief), seed, engine.VERSION, cost, ms, now())).lastrowid
    _write_items(db, version_id, items)
    return number


def _write_items(db: sqlite3.Connection, version_id: int, items: list[tuple]) -> None:
    db.execute("DELETE FROM set_items WHERE version_id=?", (version_id,))
    db.executemany("INSERT INTO set_items(version_id, position, track_id, pinned, how, title, artists) VALUES (?, ?, ?, ?, ?, ?, ?)",
                   [(version_id, i, *item) for i, item in enumerate(items)])


def _touch(db: sqlite3.Connection, set_id: int) -> None:
    db.execute("UPDATE sets SET revision=revision+1, updated_at=? WHERE id=?", (now(), set_id))


def _rows(lib: engine.Library, order: list[int], before: dict[str, sqlite3.Row] | None = None) -> list[tuple]:
    before = before or {}
    out = []
    for i in order:
        old = before.get(lib.ids[i])
        out.append((lib.ids[i], int(bool(old and old["pinned"])), old["how"] if old and old["pinned"] else "chosen", lib.titles[i], lib.artists[i]))
    return out


def create(database: Database, user_id: str, name: str, brief: Brief) -> int:
    seed = secrets.randbelow(2**31)
    with database.session() as db:
        lib, built, ms = _build(db, user_id, brief, [], seed)
    stamp = now()
    with database.session() as db:
        set_id = db.execute("INSERT INTO sets(spotify_user_id, name, created_at, updated_at) VALUES (?, ?, ?, ?)",
                            (user_id, name.strip()[:100] or "New set", stamp, stamp)).lastrowid
        _add_version(db, set_id, brief.model_dump(), seed, built.cost, ms, _rows(lib, built.order))
    return set_id


# ----- reading ------------------------------------------------------------------------------------------------------------

def get(db: sqlite3.Connection, user_id: str, set_id: int) -> sqlite3.Row:
    row = db.execute("SELECT * FROM sets WHERE id=? AND spotify_user_id=?", (set_id, user_id)).fetchone()
    if row is None:
        raise SetError(404, "This set is gone")
    return row


def version(db: sqlite3.Connection, set_id: int, number: int | None = None) -> sqlite3.Row:
    row = db.execute("""SELECT * FROM set_versions WHERE set_id=? AND number=COALESCE(?, (SELECT MAX(number) FROM set_versions WHERE set_id=?))""",
                     (set_id, number, set_id)).fetchone()
    if row is None:
        raise SetError(404, "This version is gone")
    return row


def items(db: sqlite3.Connection, version_id: int) -> list[sqlite3.Row]:
    return db.execute("SELECT * FROM set_items WHERE version_id=? ORDER BY position", (version_id,)).fetchall()


def order_hash(version_id: int, ids: list[str]) -> str:
    return hashlib.sha256(json.dumps([version_id, ids]).encode()).hexdigest()[:16]


def listing(db: sqlite3.Connection, user_id: str) -> dict:
    rows = db.execute("""SELECT s.id, s.name, s.status, s.spotify_id, s.updated_at, v.number, v.brief,
            (SELECT COUNT(*) FROM set_items i WHERE i.version_id=v.id) tracks,
            (SELECT SUM(t.duration_ms) FROM set_items i JOIN tracks t ON t.id=i.track_id WHERE i.version_id=v.id) duration_ms
        FROM sets s JOIN set_versions v ON v.set_id=s.id AND v.number=(SELECT MAX(number) FROM set_versions WHERE set_id=s.id)
        WHERE s.spotify_user_id=? ORDER BY s.updated_at DESC, s.id DESC""", (user_id,)).fetchall()
    sentences: list[str] = []
    for r in db.execute("""SELECT v.brief FROM set_versions v JOIN sets s ON s.id=v.set_id WHERE s.spotify_user_id=? ORDER BY v.id DESC LIMIT 100""", (user_id,)):
        text = json.loads(r[0]).get("sentence")
        if text and text not in sentences:
            sentences.append(text)
    return {"sets": [{**{k: v for k, v in dict(r).items() if k != "brief"}, "targets": json.loads(r["brief"])["targets"]} for r in rows],
            "sentences": sentences[:6]}


def _figures(p: dict[str, np.ndarray], joins: str, at: tuple) -> dict:
    raw = float(engine.weigh(p, joins)[at])
    tempo = float(p["tempo"][at])
    measured = bool(p["measured"][at])
    rough = raw > engine.ROUGH or (joins != "loose" and tempo > 0.75)
    return {**{k: round(float(p[k][at]), 3) for k in engine.SIGNALS}, "raw": round(raw, 3), "half": bool(p["half"][at]),
            "sure": bool(p["sure"][at]), "artist": bool(p["artist"][at]), "verdict": "unknown" if not measured else "rough" if rough else "smooth"}


def _joins(lib: engine.Library, ids: list[str], joins: str) -> list[dict]:
    known = [lib.at.get(t) for t in ids]
    have = [i for i in known if i is not None]
    p = engine.parts(lib, have, have) if have else {}
    place = {i: n for n, i in enumerate(have)}
    blank = {**dict.fromkeys(engine.SIGNALS, 0.5), "raw": 0.5, "half": False, "sure": False, "artist": False, "verdict": "unknown"}
    return [blank if a is None or b is None else _figures(p, joins, (place[a], place[b])) for a, b in zip(known, known[1:], strict=False)]


def view(db: sqlite3.Connection, user_id: str, set_id: int, number: int | None = None) -> dict:
    row = get(db, user_id, set_id)
    v = version(db, set_id, number)
    rows = items(db, v["id"])
    lib, brief = library(db, user_id), json.loads(v["brief"])
    ids = [r["track_id"] for r in rows]
    facts = {r["id"]: r for r in db.execute(f"""SELECT t.id, t.duration_ms, t.album_artwork_url image_url, f.bpm, f.camelot_key FROM tracks t
        LEFT JOIN track_audio_features f ON f.track_id=t.id WHERE t.id IN ({','.join('?' * len(ids))})""", ids)}  # noqa: S608 (placeholders)
    joins = _joins(lib, ids, brief["joins"])
    levels = engine.rank([lib.intensity[lib.at[t]] if t in lib.at and lib.heard[lib.at[t]] else np.nan for t in ids])
    shape = engine.asked(brief["shape"], len(ids))
    out = []
    for r, level in zip(rows, levels, strict=True):
        t, fact = r["track_id"], facts.get(r["track_id"])
        out.append({"track_id": t, "title": r["title"], "artists": r["artists"], "pinned": bool(r["pinned"]), "how": r["how"],
                    "bpm": fact["bpm"] if fact else None, "camelot": fact["camelot_key"] if fact else None,
                    "duration_ms": fact["duration_ms"] if fact else None, "image_url": fact["image_url"] if fact else None,
                    "level": round(float(level), 3), "heard": t in lib.at and bool(lib.heard[lib.at[t]]), "in_library": t in lib.at,
                    "sure": t in lib.at and bool(lib.trust[lib.at[t]] > 0.5)})
    runs = db.execute("SELECT * FROM set_runs WHERE set_id=? ORDER BY created_at DESC, rowid DESC", (set_id,)).fetchall()
    written = {r["version_id"] for r in runs if r["status"] == "completed"}
    versions = [{"number": x["number"], "created_at": x["created_at"], "tracks": x["tracks"], "on_spotify": x["id"] in written}
                for x in db.execute("""SELECT v.id, v.number, v.created_at, COUNT(i.position) tracks FROM set_versions v
                    LEFT JOIN set_items i ON i.version_id=v.id WHERE v.set_id=? GROUP BY v.id ORDER BY v.number DESC""", (set_id,))]
    ratings = {(r[0], r[1]): bool(r[2]) for r in db.execute("SELECT from_track, to_track, worked FROM set_join_ratings WHERE set_id=? AND spotify_user_id=?", (set_id, user_id))}
    for a, b, join in zip(ids, ids[1:], joins, strict=False):
        join["worked"] = ratings.get((a, b))
    return {"id": row["id"], "name": row["name"], "description": row["description"], "status": row["status"], "revision": row["revision"],
            "spotify_id": row["spotify_id"], "versions": versions,
            "version": {"number": v["number"], "latest": v["number"] == versions[0]["number"], "brief": brief, "hash": order_hash(v["id"], ids),
                        "items": out, "joins": joins, "shape": [round(float(x), 3) for x in shape] if shape is not None else None,
                        "duration_ms": sum(i["duration_ms"] or 0 for i in out)},
            "run": run_view(db, runs[0]) if runs else None}


def run_view(db: sqlite3.Connection, run: sqlite3.Row) -> dict:
    request = json.loads(run["request"])
    refused = json.loads(run["refused"])
    names = {r["track_id"]: {"track_id": r["track_id"], "title": r["title"], "artists": r["artists"]} for r in items(db, run["version_id"])}
    number = db.execute("SELECT number FROM set_versions WHERE id=?", (run["version_id"],)).fetchone()[0]
    return {"id": run["id"], "status": run["status"], "name": request["name"], "version": number, "total": len(request["plan"]),
            "done": run["items_done"], "refused": [names[t] for t in refused if t in names], "note": run["note"], "unsure": run["spotify_id"] is None and run["note"] == UNSURE, "spotify_id": run["spotify_id"],
            "created_at": run["created_at"], "completed_at": run["completed_at"]}


# ----- changing -----------------------------------------------------------------------------------------------------------

def _guard(row: sqlite3.Row, revision: int) -> None:
    if row["status"] in ("creating", "paused"):
        raise SetError(409, "This set is being created on Spotify. Finish that first.")
    if row["revision"] != revision:
        raise SetError(409, "This set changed in another window. Reload it.")


def rename(db: sqlite3.Connection, user_id: str, set_id: int, name: str | None, description: str | None) -> None:
    get(db, user_id, set_id)
    db.execute("UPDATE sets SET name=COALESCE(?, name), description=COALESCE(?, description), updated_at=? WHERE id=?",
               (name.strip()[:100] or None if name is not None else None, description[:300] if description is not None else None, now(), set_id))


def delete(db: sqlite3.Connection, user_id: str, set_id: int) -> None:
    """Forgets the set in Stub. A playlist already made from it stays on Spotify."""
    if get(db, user_id, set_id)["status"] in ("creating", "paused"):
        raise SetError(409, "This set is being created on Spotify. Finish that first.")
    db.execute("DELETE FROM sets WHERE id=?", (set_id,))


def edit(db: sqlite3.Connection, user_id: str, set_id: int, number: int, revision: int, wanted: list[dict], leave_out: list[str]) -> None:
    """The whole order after a hand change: moves, pins, swaps, removals. A version already on Spotify, or older than
    another, is never rewritten: the change goes into a new version."""
    row = get(db, user_id, set_id)
    _guard(row, revision)
    v = version(db, set_id, number)
    old = {r["track_id"]: r for r in items(db, v["id"])}
    ids = [w["track_id"] for w in wanted]
    if len(set(ids)) != len(ids):
        raise SetError(400, "The same track is in the set twice")
    if not 1 <= len(ids) <= engine.MAX_TRACKS:
        raise SetError(400, f"A set holds 1 to {engine.MAX_TRACKS} tracks")
    lib = library(db, user_id)
    fresh = [t for t in ids if t not in old]
    if any(t not in lib.at for t in fresh):
        raise SetError(404, "One of those tracks is not in your library")
    how = "swapped" if len(ids) == len(old) else "added"
    rows = []
    for w in wanted:
        r, t = old.get(w["track_id"]), w["track_id"]
        rows.append((t, int(w["pinned"]), r["how"] if r else how, r["title"] if r else lib.titles[lib.at[t]], r["artists"] if r else lib.artists[lib.at[t]]))
    brief = json.loads(v["brief"])
    brief["out_tracks"] = list(dict.fromkeys(t for t in [*brief["out_tracks"], *leave_out] if t not in ids))[-500:]
    latest = version(db, set_id)["id"] == v["id"]
    written = db.execute("SELECT 1 FROM set_runs WHERE version_id=?", (v["id"],)).fetchone()
    if latest and not written:
        _write_items(db, v["id"], rows)
        db.execute("UPDATE set_versions SET brief=?, cost=NULL WHERE id=?", (json.dumps(brief), v["id"]))
    else:
        _add_version(db, set_id, brief, v["seed"], None, None, rows)
    _touch(db, set_id)


def rebuild(database: Database, user_id: str, set_id: int, number: int, revision: int, brief: Brief | None) -> None:
    """A new version around the pinned tracks. The versions before it stay as they are."""
    seed = secrets.randbelow(2**31)
    with database.session() as db:
        _guard(get(db, user_id, set_id), revision)
        v = version(db, set_id, number)
        before = {r["track_id"]: r for r in items(db, v["id"])}
        brief = brief or Brief(**json.loads(v["brief"]))
        pins = [(r["position"], t) for t, r in before.items() if r["pinned"]]
        lib, built, ms = _build(db, user_id, brief, pins, seed)
    with database.session() as db:
        _guard(get(db, user_id, set_id), revision)  # someone may have edited it meanwhile
        _add_version(db, set_id, brief.model_dump(), seed, built.cost, ms, _rows(lib, built.order, before))
        _touch(db, set_id)


def restore(db: sqlite3.Connection, user_id: str, set_id: int, number: int, revision: int) -> None:
    """Go back: the older version comes back as the newest one."""
    _guard(get(db, user_id, set_id), revision)
    v = version(db, set_id, number)
    rows = [(r["track_id"], r["pinned"], r["how"], r["title"], r["artists"]) for r in items(db, v["id"])]
    _add_version(db, set_id, json.loads(v["brief"]), v["seed"], v["cost"], None, rows)
    _touch(db, set_id)


def options(db: sqlite3.Connection, user_id: str, set_id: int, number: int, at: int, kind: str, size: int = 5) -> list[dict]:
    """Tracks to put in the place of number ``at`` (instead), or between it and the next (between)."""
    get(db, user_id, set_id)
    v = version(db, set_id, number)
    ids = [r["track_id"] for r in items(db, v["id"])]
    if not 0 <= at < len(ids):
        raise SetError(404, "There is no such place in this set")
    lib, brief = library(db, user_id), Brief(**json.loads(v["brief"]))
    before = ids[at - 1] if kind == "instead" and at else ids[at] if kind == "between" else None
    after = ids[at + 1] if at + 1 < len(ids) else None
    members = _members(db, user_id, brief.model_copy(update={"targets": [t for t in brief.targets if db.execute("SELECT 1 FROM playlists WHERE id=?", (t,)).fetchone()]}))
    allowed = _allowed(lib, _limits(db, lib, brief, members))
    try:
        off = _off(lib, brief, members)
    except SetError:  # the sentence can no longer be read: rank by the rest
        off = _off(lib, brief.model_copy(update={"sentence": ""}), members)
    stay = [lib.at[t] for n, t in enumerate(ids) if t in lib.at and not (kind == "instead" and n == at)]
    taken = {lib.recordings[lib.at[t]] for t in ids if t in lib.at}
    names: dict[str, int] = {}
    for i in stay:
        for n in lib.names[i]:
            names[n] = names.get(n, 0) + 1
    pool = [int(i) for i in np.argsort(np.where(allowed, off, 9), kind="stable")[:1500]
            if allowed[i] and lib.recordings[i] not in taken and all(names.get(n, 0) < brief.per_artist for n in lib.names[i])][:400]
    if not pool:
        return []
    sides = [lib.at[t] for t in (before, after) if t in lib.at]
    cost = engine.FIT * off[pool]
    p = engine.parts(lib, sides, pool) if sides else None
    if p:
        cost = cost + engine.weigh(p, brief.joins).mean(0) + engine.SAME_ARTIST * p["artist"].any(0)
    out, seen = [], set()
    for k in np.argsort(cost, kind="stable"):
        i = pool[int(k)]
        if lib.recordings[i] in seen:
            continue
        seen.add(lib.recordings[i])
        image = db.execute("SELECT album_artwork_url FROM tracks WHERE id=?", (lib.ids[i],)).fetchone()[0]
        verdicts = [_figures(p, brief.joins, (s, int(k)))["verdict"] for s in range(len(sides))] if p else []
        out.append({"track_id": lib.ids[i], "title": lib.titles[i], "artists": lib.artists[i], "bpm": round(float(lib.bpm[i]), 1),
                    "camelot": f"{lib.key[i]}{'A' if lib.minor[i] else 'B'}" if lib.key[i] else None, "image_url": image, "joins": verdicts})
        if len(out) == size:
            break
    return out


def rate(db: sqlite3.Connection, user_id: str, set_id: int, a: str, b: str, worked: bool | None) -> None:
    """Whether a join worked by ear, kept with what the engine thought of it. ``None`` takes it back."""
    get(db, user_id, set_id)
    if worked is None:
        db.execute("DELETE FROM set_join_ratings WHERE spotify_user_id=? AND set_id=? AND from_track=? AND to_track=?", (user_id, set_id, a, b))
        return
    row = db.execute("""SELECT v.brief FROM set_items x JOIN set_items y ON y.version_id=x.version_id AND y.position=x.position+1
        JOIN set_versions v ON v.id=x.version_id WHERE v.set_id=? AND x.track_id=? AND y.track_id=? ORDER BY v.number DESC""", (set_id, a, b)).fetchone()
    if row is None:
        raise SetError(404, "Those tracks do not follow each other in this set")
    parts = _joins(library(db, user_id), [a, b], json.loads(row[0])["joins"])[0]
    db.execute("""INSERT OR REPLACE INTO set_join_ratings(spotify_user_id, set_id, from_track, to_track, worked, parts, engine, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", (user_id, set_id, a, b, int(worked), json.dumps(parts), engine.VERSION, now()))
