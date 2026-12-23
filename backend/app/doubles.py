"""Doubles (D057): find tracks that sit twice, let the user choose the copies that leave, and plan the removal.

Groups are computed from the stored playlists on request (no Spotify call); only the user's choices are saved.
Nothing here writes to Spotify: that is ``doubles_apply``.
"""
from __future__ import annotations

import functools
import hashlib
import json
import re
import sqlite3
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field

from . import apply
from .db import now

RECORDING_SECONDS = 3
LOOKS_ALIKE_SECONDS = 2
MODES = ("skip", "protect", "change")

_VERSION = re.compile(r"\b(live|remix|mix|edit|radio|extended|acoustic|unplugged|instrumental|demo|vip|dub|bootleg|rework|"
                      r"cover|karaoke|sped up|slowed|mono|stereo|remaster|remastered)\b")
_NEUTRAL = re.compile(r"\b(original mix|original version|album version)\b")
_SEGMENTS = re.compile(r"\s*[\(\[]([^\)\]]*)[\)\]]|\s+-\s+(.*)$")
_FEAT = re.compile(r"\b(feat|ft|featuring|with)\b.*$")


def norm(text: str | None) -> str:
    text = unicodedata.normalize("NFKD", (text or "").lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^\w]+", " ", text).strip()


@functools.lru_cache(maxsize=60_000)
def title_parts(title: str) -> tuple[str, tuple[str, ...]]:
    """(base title, version words). 'Song (Live at X)' and 'Song' share a base but differ in version.
    Remasters collapse to one word, a remix keeps its whole label so two different remixes never match."""
    base = norm(_SEGMENTS.split(title or "", maxsplit=1)[0])
    versions: set[str] = set()
    for match in _SEGMENTS.finditer(title or ""):
        segment = _NEUTRAL.sub(" ", norm(match.group(1) or match.group(2)))
        segment = _FEAT.sub("", segment).strip()
        if not _VERSION.search(segment):
            continue
        versions.add("remaster" if re.search(r"\bremaster(ed)?\b", segment) else segment)
    return base, tuple(sorted(versions))


def first_artist(row: sqlite3.Row) -> str:
    try:
        return norm(json.loads(row["artists_json"])[0]["name"])
    except (ValueError, IndexError, KeyError, TypeError):
        return norm((row["artists"] or "").split(",")[0])


@dataclass
class Track:
    id: str
    title: str
    artists: str
    isrc: str
    base: str
    versions: tuple[str, ...]
    artist: str
    duration: int
    explicit: int
    album: str


def load_track(row: sqlite3.Row) -> Track:
    base, versions = title_parts(row["title"])
    return Track(row["id"], row["title"], row["artists"], (row["isrc"] or "").upper(), base, versions, first_artist(row),
                 row["duration_ms"] or 0, row["explicit"] or 0, row["album_name"] or "")


def _same_recording(a: Track, b: Track) -> bool:
    return (a.versions == b.versions and a.artist == b.artist and a.explicit == b.explicit
            and abs(a.duration - b.duration) <= RECORDING_SECONDS * 1000)


@dataclass
class Group:
    level: str                          # 'id' | 'recording' | 'looks_alike'
    track_ids: list[str]
    key: str = ""
    kept: bool = False
    others: list[str] = field(default_factory=list)   # other versions of the song, never offered for removal
    copies: list[dict] = field(default_factory=list)


def group_tracks(tracks: dict[str, Track], doubled: set[str]) -> list[Group]:
    """Certain groups are the same Spotify ID or the same recording. Weaker matches are only offered between tracks
    that are not already part of a certain double, and never chain: a pair or a bucket, nothing transitive."""
    parent = {t: t for t in tracks}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    by_isrc: dict[str, list[str]] = defaultdict(list)
    for t in tracks.values():
        if t.isrc:
            by_isrc[t.isrc].append(t.id)
    weak_pairs: list[list[str]] = []
    for ids in by_isrc.values():
        if len(ids) < 2 or len(ids) > 25:
            continue
        failed = False
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                if _same_recording(tracks[a], tracks[b]):
                    parent[find(a)] = find(b)
                else:
                    failed = True
        if failed:
            weak_pairs.append(ids)
    comps: dict[str, list[str]] = defaultdict(list)
    for t in tracks:
        comps[find(t)].append(t)
    groups = [Group("recording" if len(ids) > 1 else "id", sorted(ids)) for ids in comps.values()
              if len(ids) > 1 or ids[0] in doubled]
    taken = {t for g in groups for t in g.track_ids}
    # Looks alike (1): same ISRC, the guard failed. (2): same title, artist and version, within 2 s, another ISRC.
    seen: set[str] = set()
    for ids in weak_pairs:
        members = sorted({find(i) for i in ids})
        flat = sorted(t for m in members for t in comps[m])
        if len(members) > 1 and not (set(flat) & taken) and not (set(flat) & seen):
            groups.append(Group("looks_alike", flat))
            seen |= set(flat)
    by_title: dict[tuple, list[Track]] = defaultdict(list)
    for t in tracks.values():
        if t.id not in taken and t.id not in seen and t.base:
            by_title[(t.base, t.versions, t.artist)].append(t)
    for bucket in by_title.values():
        bucket.sort(key=lambda t: t.duration)
        cluster = [bucket[0]]
        for t in [*bucket[1:], None]:
            if t is not None and t.duration - cluster[0].duration <= LOOKS_ALIKE_SECONDS * 1000:
                cluster.append(t)
                continue
            if len({(c.isrc or c.id) for c in cluster}) > 1:
                groups.append(Group("looks_alike", sorted(c.id for c in cluster)))
            cluster = [t] if t is not None else []
    for g in groups:
        g.key = hashlib.sha1(",".join(g.track_ids).encode()).hexdigest()[:16]  # noqa: S324 (a label, not security)
    return groups


# ---------------------------------------------------------------- scope and groups

def default_mode(p: sqlite3.Row) -> str:
    if p["kind"] == "liked" or p["role"] != "target":
        return "skip"
    return "change" if p["is_owned"] else "protect"


def can_change(p: sqlite3.Row) -> bool:
    return bool(p["is_owned"]) or p["kind"] == "liked"


def scope(db: sqlite3.Connection, user_id: str) -> dict[int, dict]:
    overrides = {r["playlist_id"]: r["mode"] for r in db.execute("SELECT playlist_id, mode FROM double_scope")}
    out = {}
    for p in db.execute("SELECT * FROM playlists WHERE spotify_user_id=? AND removed_remotely_at IS NULL ORDER BY name COLLATE NOCASE",
                        (user_id,)):
        mode = overrides.get(p["id"]) or default_mode(p)
        if mode == "change" and not can_change(p):
            mode = "protect"
        out[p["id"]] = {"id": p["id"], "name": p["name"], "role": p["role"], "kind": p["kind"], "owned": bool(p["is_owned"]),
                        "mode": mode, "default": default_mode(p), "tracks": p["item_total"],
                        "can_change": can_change(p)}
    return out


def set_scope(db: sqlite3.Connection, user_id: str, playlist_id: int, mode: str) -> None:
    p = db.execute("SELECT * FROM playlists WHERE id=? AND spotify_user_id=?", (playlist_id, user_id)).fetchone()
    if not p or mode not in MODES:
        raise ValueError("Unknown playlist or mode")
    if mode == "change" and not can_change(p):
        raise ValueError("Stub can only change playlists you own")
    if mode == default_mode(p):
        db.execute("DELETE FROM double_scope WHERE playlist_id=?", (playlist_id,))
    else:
        db.execute("INSERT INTO double_scope(playlist_id, mode) VALUES (?, ?) ON CONFLICT(playlist_id) DO UPDATE SET mode=excluded.mode",
                   (playlist_id, mode))


def compute(db: sqlite3.Connection, user_id: str) -> tuple[list[Group], dict[int, dict]]:
    """Every group with at least two copies in the playlists being looked at, with its copies and the user's choices."""
    sc = scope(db, user_id)
    active = [pid for pid, p in sc.items() if p["mode"] != "skip"]
    if not active:
        return [], sc
    marks = ",".join("?" * len(active))
    rows = db.execute(f"""SELECT i.playlist_id, i.position, i.track_id, i.added_at, i.added_by FROM playlist_items i
                          WHERE i.playlist_id IN ({marks}) ORDER BY i.playlist_id, i.position""", active).fetchall()  # noqa: S608
    per_track: dict[str, list[dict]] = defaultdict(list)
    count: dict[tuple[int, str], int] = defaultdict(int)
    for r in rows:
        n = count[(r["playlist_id"], r["track_id"])]
        count[(r["playlist_id"], r["track_id"])] = n + 1
        per_track[r["track_id"]].append({"playlist_id": r["playlist_id"], "track_id": r["track_id"], "occurrence": n,
                                         "position": r["position"], "added_at": r["added_at"], "added_by": r["added_by"]})
    doubled = {t for t, cs in per_track.items() if len(cs) > 1}
    tracks = {}
    for chunk in _chunks(list(per_track), 500):
        m = ",".join("?" * len(chunk))
        for r in db.execute(f"SELECT * FROM tracks WHERE id IN ({m})", chunk):  # noqa: S608
            tracks[r["id"]] = load_track(r)
    leaves = {(r["playlist_id"], r["track_id"], r["occurrence"])
              for r in db.execute("SELECT * FROM double_choices WHERE spotify_user_id=?", (user_id,))}
    kept = {r["group_key"]: r["playlist_ids"] for r in db.execute("SELECT * FROM double_kept WHERE spotify_user_id=?", (user_id,))}
    family: dict[tuple[str, str], list[Track]] = defaultdict(list)
    for t in tracks.values():
        family[(t.base, t.artist)].append(t)
    groups = []
    for g in group_tracks(tracks, doubled):
        g.copies = sorted((c for t in g.track_ids for c in per_track[t]),
                          key=lambda c: (sc[c["playlist_id"]]["name"].lower(), c["playlist_id"], c["position"]))
        if len(g.copies) < 2:
            continue
        pids = sorted({c["playlist_id"] for c in g.copies})
        g.kept = kept.get(g.key) == json.dumps(pids)
        for c in g.copies:
            c["leave"] = (c["playlist_id"], c["track_id"], c["occurrence"]) in leaves and not g.kept
        _lock(g, sc)
        mine = {tracks[t].versions for t in g.track_ids}
        first = tracks[g.track_ids[0]]
        g.others = sorted({t.title for t in family[(first.base, first.artist)] if first.base and t.versions not in mine})[:3]
        groups.append(g)
    return groups, sc


def _chunks(items: list, size: int):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def _lock(g: Group, sc: dict[int, dict]) -> None:
    """Why a copy cannot leave: its playlist is protected or read-only, or it is the last copy in a playlist you own."""
    standing = [c for c in g.copies if not c["leave"] and sc[c["playlist_id"]]["owned"]]
    for c in g.copies:
        p = sc[c["playlist_id"]]
        c["lock"] = None
        if p["mode"] != "change":
            c["lock"] = "protected" if p["can_change"] else "read_only"
        elif not c["leave"] and len(standing) <= 1 and c in standing:
            c["lock"] = "last"


def valid_leaves(g: Group, sc: dict[int, dict]) -> list[dict]:
    """The copies that really leave: changeable, and at least one copy standing in a playlist you own."""
    leaving = [c for c in g.copies if c["leave"] and sc[c["playlist_id"]]["mode"] == "change"]
    standing = [c for c in g.copies if c not in leaving and sc[c["playlist_id"]]["owned"]]
    return leaving if standing else []


def set_of(g: Group) -> tuple[int, ...]:
    return tuple(sorted({c["playlist_id"] for c in g.copies}))


def inside_playlists(g: Group) -> list[int]:
    counts: dict[int, int] = defaultdict(int)
    for c in g.copies:
        counts[c["playlist_id"]] += 1
    return sorted(p for p, n in counts.items() if n > 1)


# ---------------------------------------------------------------- choices

def apply_choices(db: sqlite3.Connection, user_id: str, key: str, leave: list[dict]) -> None:
    """Replace the copies that leave one group. Raises ValueError when no copy would stay in a playlist you own."""
    groups, sc = compute(db, user_id)
    g = next((x for x in groups if x.key == key), None)
    if g is None:
        raise LookupError("This group is gone")
    _write_choice(db, user_id, g, sc, leave)


def _write_choice(db: sqlite3.Connection, user_id: str, g: Group, sc: dict[int, dict], leave: list[dict]) -> None:
    wanted = {(c["playlist_id"], c["track_id"], c["occurrence"]) for c in leave}
    for c in g.copies:
        c["leave"] = (c["playlist_id"], c["track_id"], c["occurrence"]) in wanted
        if c["leave"] and sc[c["playlist_id"]]["mode"] != "change":
            raise ValueError("A protected or read-only playlist can't lose a copy")
    if g.copies and not any(not c["leave"] and sc[c["playlist_id"]]["owned"] for c in g.copies):
        raise ValueError("One copy must stay in a playlist you own")
    db.execute("DELETE FROM double_kept WHERE spotify_user_id=? AND group_key=?", (user_id, g.key))
    for pid, tid in {(c["playlist_id"], c["track_id"]) for c in g.copies}:
        db.execute("DELETE FROM double_choices WHERE spotify_user_id=? AND playlist_id=? AND track_id=?", (user_id, pid, tid))
    for c in g.copies:
        if c["leave"]:
            db.execute("INSERT INTO double_choices(spotify_user_id, playlist_id, track_id, occurrence, created_at) VALUES (?,?,?,?,?)",
                       (user_id, c["playlist_id"], c["track_id"], c["occurrence"], now()))


def wanted(g: Group, levels: set[str] | None, copies: int) -> bool:
    return (not levels or g.level in levels) and len(g.copies) >= copies


def apply_rule(db: sqlite3.Connection, user_id: str, view: str, skey: str, rule: str, playlist_id: int | None = None,
               levels: set[str] | None = None, copies: int = 2) -> dict:
    """One rule for the tracks of a set that the filters show. A look-alike is always left for the user to hear.
    'only' keeps the copies in ``playlist_id``; 'first'/'last' keep one copy inside the set's playlist and leave the
    other playlists alone; 'all' keeps every copy and remembers it; 'clear' goes back to undecided."""
    groups, sc = compute(db, user_id)
    done = skipped = 0
    for g in groups:
        if g.level == "looks_alike" or not _in_set(g, view, skey) or not wanted(g, levels, copies):
            continue
        if rule == "all":
            _keep(db, user_id, g)
        else:
            try:
                _write_choice(db, user_id, g, sc, _by_rule(g, sc, rule, playlist_id, int(skey) if view == "inside" else None))
            except ValueError:
                skipped += 1
                continue
        done += 1
    return {"decided": done, "skipped": skipped}


def _in_set(g: Group, view: str, skey: str) -> bool:
    if view == "across":
        return "-".join(map(str, set_of(g))) == skey and len(set_of(g)) > 1
    return skey.isdigit() and int(skey) in inside_playlists(g)


def _by_rule(g: Group, sc: dict[int, dict], rule: str, playlist_id: int | None, inside: int | None) -> list[dict]:
    if rule == "clear":
        return []
    free = [c for c in g.copies if sc[c["playlist_id"]]["mode"] == "change"]
    if rule == "only":
        return [c for c in free if c["playlist_id"] != playlist_id]
    here = [c for c in g.copies if c["playlist_id"] == inside]
    if rule not in ("first", "last") or not here:
        raise ValueError("Unknown rule")
    ordered = sorted(here, key=lambda c: (c["added_at"] or "", c["position"]))
    pick = ordered[0 if rule == "first" else -1]
    elsewhere = [c for c in free if c["playlist_id"] != inside and c["leave"]]
    return elsewhere + [c for c in free if c["playlist_id"] == inside and c is not pick]


def keep_all(db: sqlite3.Connection, user_id: str, key: str) -> None:
    groups, _ = compute(db, user_id)
    g = next((x for x in groups if x.key == key), None)
    if g is None:
        raise LookupError("This group is gone")
    _keep(db, user_id, g)


def _keep(db: sqlite3.Connection, user_id: str, g: Group) -> None:
    for pid, tid in {(c["playlist_id"], c["track_id"]) for c in g.copies}:
        db.execute("DELETE FROM double_choices WHERE spotify_user_id=? AND playlist_id=? AND track_id=?", (user_id, pid, tid))
    db.execute("""INSERT INTO double_kept(spotify_user_id, group_key, playlist_ids, created_at) VALUES (?,?,?,?)
                  ON CONFLICT(spotify_user_id, group_key) DO UPDATE SET playlist_ids=excluded.playlist_ids, created_at=excluded.created_at""",
               (user_id, g.key, json.dumps(sorted({c["playlist_id"] for c in g.copies})), now()))


# ---------------------------------------------------------------- serialisation

WHY = {
    "id": "The Spotify ID is identical.",
    "recording": "The recording code (ISRC), artist, version and length match.",
    "looks_alike": "The title or the recording code matches, but not everything else does. Listen before you decide.",
}


def describe(g: Group, sc: dict[int, dict], tracks: dict[str, sqlite3.Row], playlist: int | None = None) -> dict:
    """Every copy is listed, because a choice covers the whole group; ``here`` marks the ones this view shows."""
    return {
        "key": g.key, "level": g.level, "why": WHY[g.level], "kept": g.kept, "others": g.others,
        "tracks": [{"id": t, "title": tracks[t]["title"], "artists": tracks[t]["artists"], "album": tracks[t]["album_name"],
                    "duration_ms": tracks[t]["duration_ms"], "artwork": tracks[t]["album_artwork_url"]} for t in g.track_ids],
        "copies": [{**c, "playlist": sc[c["playlist_id"]]["name"], "owned": sc[c["playlist_id"]]["owned"],
                    "here": playlist is None or c["playlist_id"] == playlist} for c in g.copies],
    }


def track_rows(db: sqlite3.Connection, ids: list[str]) -> dict[str, sqlite3.Row]:
    out: dict[str, sqlite3.Row] = {}
    for chunk in _chunks(ids, 500):
        m = ",".join("?" * len(chunk))
        for r in db.execute(f"SELECT * FROM tracks WHERE id IN ({m})", chunk):  # noqa: S608
            out[r["id"]] = r
    return out


def sets(db: sqlite3.Connection, user_id: str, view: str, levels: set[str] | None = None, copies: int = 2) -> dict:
    groups, sc = compute(db, user_id)
    out: dict[str, dict] = {}
    for g in groups:
        if not wanted(g, levels, copies):
            continue
        if view == "across":
            if len({c["playlist_id"] for c in g.copies}) < 2:
                continue
            ids = set_of(g)
            skey = "-".join(map(str, ids))
        else:
            ids_in = inside_playlists(g)
            if not ids_in:
                continue
            for pid in ids_in:
                _add(out, str(pid), (pid,), g, sc)
            continue
        _add(out, skey, ids, g, sc)
    rows = sorted(out.values(), key=lambda s: (-s["open"], -s["groups"], s["key"]))
    leaving = [c for g in groups for c in valid_leaves(g, sc)]
    return {"sets": rows, "scope": list(sc.values()), "pending": {"copies": len(leaving), "playlists": len({c["playlist_id"] for c in leaving})},
            "totals": {"groups": sum(s["groups"] for s in rows), "open": sum(s["open"] for s in rows)}}


def _add(out: dict, skey: str, ids: tuple, g: Group, sc: dict) -> None:
    s = out.setdefault(skey, {"key": skey, "playlist_ids": list(ids), "playlists": [{"id": i, "name": sc[i]["name"], "mode": sc[i]["mode"]} for i in ids],
                              "groups": 0, "open": 0, "decided": 0, "looks_alike": 0})
    s["groups"] += 1
    s["looks_alike"] += g.level == "looks_alike"
    if g.kept or any(c["leave"] for c in g.copies):
        s["decided"] += 1
    else:
        s["open"] += 1


def set_groups(db: sqlite3.Connection, user_id: str, view: str, skey: str, levels: set[str] | None = None, copies: int = 2) -> dict:
    groups, sc = compute(db, user_id)
    picked, playlist = [], None
    for g in groups:
        if not wanted(g, levels, copies):
            continue
        if _in_set(g, view, skey):
            picked.append(g)
            playlist = int(skey) if view == "inside" else None
    rows = track_rows(db, sorted({t for g in picked for t in g.track_ids}))
    return {"key": skey, "view": view, "playlists": [sc[c]["name"] for c in sorted({c["playlist_id"] for g in picked for c in g.copies})],
            "groups": [describe(g, sc, rows, playlist) for g in picked]}


# ---------------------------------------------------------------- plan

def deck_plans(db: sqlite3.Connection, user_id: str) -> tuple[set[tuple[int, str]], set[tuple[int, str]]]:
    """(playlist, track) places the Deck's next apply touches, and those among them it takes the track out of."""
    todo = apply.plan(db, user_id)
    leaving = {(pid, tid) for tid, pid in todo.leaving} | {(r["source_playlist_id"], r["track_id"]) for r in [*todo.unfinished, *todo.rejects]}
    touched = {(r[k], r["track_id"]) for r in todo.approved for k in ("source_playlist_id", "target_playlist_id")}
    return touched | leaving, leaving


def plan(db: sqlite3.Connection, user_id: str) -> dict:
    """What would be written, grouped by playlist. Copies the Deck is about to touch are held back, and one it is about to
    take out does not count as the copy that stays."""
    groups, sc = compute(db, user_id)
    held, going = deck_plans(db, user_id)
    ops: dict[tuple[int, str], dict] = {}
    rows = track_rows(db, sorted({t for g in groups for t in g.track_ids}))
    holds = []
    for g in groups:
        leaving = valid_leaves(g, sc)
        if not leaving:
            continue
        pairs: dict[tuple[int, str], list[dict]] = defaultdict(list)
        for c in leaving:
            pairs[(c["playlist_id"], c["track_id"])].append(c)
        keepers = [c for c in g.copies if c not in leaving and (c["playlist_id"], c["track_id"]) not in going]
        safe = any(sc[c["playlist_id"]]["owned"] for c in keepers)
        for (pid, tid), cs in pairs.items():
            if (pid, tid) in held or not safe:
                holds.append({"playlist_id": pid, "playlist": sc[pid]["name"], "track_id": tid, "title": rows[tid]["title"]})
                continue
            total = sum(1 for c in g.copies if c["playlist_id"] == pid and c["track_id"] == tid)
            same = [c for c in keepers if c["playlist_id"] == pid and c["track_id"] == tid]
            outside = [c for c in keepers if not (c["playlist_id"] == pid and c["track_id"] == tid)]
            ops[(pid, tid)] = {
                "playlist_id": pid, "track_id": tid, "title": rows[tid]["title"], "artists": rows[tid]["artists"],
                "group": g.key, "leave": sorted(c["occurrence"] for c in cs), "total": total, "readd": len(same),
                "stays": sorted({f"#{c['position'] + 1} here" if c["playlist_id"] == pid else sc[c["playlist_id"]]["name"] for c in keepers}),
                "keepers": [{"playlist_id": c["playlist_id"], "track_id": c["track_id"], "owned": sc[c["playlist_id"]]["owned"]} for c in outside],
                "copies": [{"position": c["position"], "added_at": c["added_at"], "added_by": c["added_by"], "occurrence": c["occurrence"]} for c in cs],
            }
    by_playlist: dict[int, list[dict]] = defaultdict(list)
    for op in ops.values():
        by_playlist[op["playlist_id"]].append(op)
    playlists = []
    for pid, items in sorted(by_playlist.items(), key=lambda kv: sc[kv[0]]["name"].lower()):
        p = db.execute("SELECT snapshot_id, item_total FROM playlists WHERE id=?", (pid,)).fetchone()
        gone = sum(len(i["leave"]) for i in items)
        playlists.append({"id": pid, "name": sc[pid]["name"], "kind": sc[pid]["kind"], "before": p["item_total"], "after": p["item_total"] - gone,
                          "removes": sorted(items, key=lambda i: i["title"].lower()), "snapshot_id": p["snapshot_id"]})
    digest = hashlib.sha256(json.dumps([[p["id"], p["snapshot_id"], [[o["track_id"], o["leave"], o["total"]] for o in p["removes"]]]
                                        for p in playlists]).encode()).hexdigest()[:20]
    return {"playlists": playlists, "copies": sum(len(o["leave"]) for p in playlists for o in p["removes"]),
            "readds": sum(o["readd"] for p in playlists for o in p["removes"]), "held": holds, "plan_hash": digest,
            "untouched": [{"id": i, "name": p["name"], "mode": p["mode"]} for i, p in sc.items()
                          if i not in by_playlist and p["mode"] != "skip" and any(c["playlist_id"] == i for g in groups if valid_leaves(g, sc) for c in g.copies)]}
