"""Doubles, write side (D057). Removal is by URI with the snapshot just read; the API documents no way to remove one
of several identical copies, so keeping one means removing them all and adding it back (its date added becomes today).

Order of work, for a run: read every playlist involved, check every item, only then write. A keeper that disappeared
skips its group. The re-add is written to the log *before* the removal, so a crash or an outage between the two leaves
a paused run, and resuming it (``execute`` again) compares the log with Spotify and only does what is really missing.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass, field

from . import doubles
from .db import Database, now
from .spotify_client import SpotifyClient, SpotifyError

BATCH = 100
LIKED_BATCH = 40


@dataclass
class View:
    snapshot: str | None
    ids: list[str | None]                       # one entry per real position; None for local files and episodes
    entries: list[dict] = field(default_factory=list)
    full: bool = True

    def count(self, track_id: str) -> int:
        return sum(1 for i in self.ids if i == track_id)


def _entry_id(entry: dict) -> str | None:
    item = entry.get("item") or entry.get("track") or {}
    if entry.get("is_local") or item.get("is_local") or item.get("type", "track") != "track":
        return None
    return item.get("id")


def read_view(client: SpotifyClient, playlist: sqlite3.Row, stored: list[str] | None = None, need_full: bool = True) -> View:
    """The playlist as Spotify has it now. When its snapshot equals the stored one and positions aren't needed,
    the stored track list stands in for a full read."""
    if playlist["kind"] == "liked":
        return View(None, [], full=False)
    sid = playlist["spotify_id"]
    for _ in range(3):
        before = client.get(f"/playlists/{sid}").get("snapshot_id")
        if not need_full and stored is not None and before and before == playlist["snapshot_id"]:
            return View(before, list(stored), full=False)
        entries = list(client.pages(f"/playlists/{sid}/items"))
        after = client.get(f"/playlists/{sid}").get("snapshot_id")
        if before == after:
            return View(after, [_entry_id(e) for e in entries], entries)
    raise SpotifyError(409, "The playlist kept changing while it was read")


def _liked_has(client: SpotifyClient, track_ids: list[str]) -> set[str]:
    present: set[str] = set()
    for start in range(0, len(track_ids), LIKED_BATCH):
        chunk = track_ids[start:start + LIKED_BATCH]
        flags = client.get("/me/library/contains?uris=" + ",".join(f"spotify:track:{t}" for t in chunk))
        flags = flags if isinstance(flags, list) else flags.get("items", flags.get("result", []))
        present |= {t for t, ok in zip(chunk, flags, strict=False) if ok}
    return present


def _mark(db: sqlite3.Connection, ids: list[int], status: str, reason: str | None = None) -> None:
    db.executemany("UPDATE double_run_items SET status=?, reason=?, updated_at=? WHERE id=?", [(status, reason, now(), i) for i in ids])


# ---------------------------------------------------------------- start

def start(database: Database, client: SpotifyClient, user_id: str, plan: dict) -> dict:
    """Store the plan as a run and execute it."""
    run_id = uuid.uuid4().hex[:12]
    with database.session() as db:
        db.execute("INSERT INTO double_runs(id, spotify_user_id, kind, status, created_at) VALUES (?, ?, 'remove', 'running', ?)",
                   (run_id, user_id, now()))
        for p in plan["playlists"]:
            for op in p["removes"]:
                detail = json.dumps({"copies_before": op["total"], "keepers": op["keepers"], "readd": op["readd"], "leave": op["leave"]})
                for copy in op["copies"]:
                    db.execute("""INSERT INTO double_run_items(run_id, playlist_id, playlist_name, track_id, title, artists, action,
                                  remote_position, added_at, added_by, detail, status, updated_at)
                                  VALUES (?,?,?,?,?,?, 'remove', ?,?,?,?, 'planned', ?)""",
                               (run_id, p["id"], p["name"], op["track_id"], op["title"], op["artists"], copy["position"],
                                copy["added_at"], copy["added_by"], detail, now()))
    return execute(database, client, user_id, run_id)


def unfinished(db: sqlite3.Connection, user_id: str) -> str | None:
    """The run that stopped halfway (rate limit, outage or restart), if any. It has to be finished before a new one."""
    row = db.execute("SELECT id FROM double_runs WHERE spotify_user_id=? AND status IN ('running','paused') ORDER BY created_at LIMIT 1",
                     (user_id,)).fetchone()
    return row["id"] if row else None


# ---------------------------------------------------------------- execute (remove)

def execute(database: Database, client: SpotifyClient, user_id: str, run_id: str) -> dict:
    with database.session() as db:
        run = db.execute("SELECT * FROM double_runs WHERE id=? AND spotify_user_id=?", (run_id, user_id)).fetchone()
        if not run:
            raise LookupError("Run not found")
        items = db.execute("SELECT * FROM double_run_items WHERE run_id=? AND status IN ('planned','sent') ORDER BY id", (run_id,)).fetchall()
        playlists = {r["id"]: r for r in db.execute("SELECT * FROM playlists WHERE spotify_user_id=?", (user_id,))}
        _, going = doubles.deck_plans(db, user_id)  # a paused run may resume after new Deck decisions
    try:
        if run["kind"] == "restore":
            _put_back(database, client, items, playlists)
        else:
            _remove(database, client, user_id, run_id, items, playlists, going)
        status, note = "completed", None
    except SpotifyError as error:
        status = "paused"
        note = f"Spotify asked to wait {int(error.retry_after)} s" if error.status == 429 and error.retry_after else error.detail
    with database.session() as db:
        left = db.execute("SELECT 1 FROM double_run_items WHERE run_id=? AND status IN ('planned','sent')", (run_id,)).fetchone()
        if status == "completed" and left:
            status, note = "paused", "A copy still has to be added back"
        db.execute("UPDATE double_runs SET status=?, note=?, completed_at=? WHERE id=?",
                   (status, note, now() if status == "completed" else None, run_id))
    return report(database, user_id, run_id)


def _remove(database: Database, client: SpotifyClient, user_id: str, run_id: str, items: list[sqlite3.Row],
            playlists: dict[int, sqlite3.Row], going: set[tuple[int, str]]) -> None:
    ops: dict[tuple[int, str], list[sqlite3.Row]] = {}
    for it in items:
        if it["action"] == "remove":
            ops.setdefault((it["playlist_id"], it["track_id"]), []).append(it)
    pending_readds = {(r["playlist_id"], r["track_id"]) for r in items if r["action"] == "readd"}
    for pid in sorted({p for p, t in pending_readds if (p, t) not in ops}):
        _finish_readds(database, client, playlists[pid], run_id, fresh=set(), leave_out={t for p, t in ops if p == pid})

    details = {key: json.loads(rows[0]["detail"]) for key, rows in ops.items()}
    liked_id = next((p["id"] for p in playlists.values() if p["kind"] == "liked"), None)
    wanted = {t for p, t in ops if p == liked_id} | {k["track_id"] for d in details.values() for k in d["keepers"] if k["playlist_id"] == liked_id}
    liked = _liked_has(client, sorted(wanted)) if wanted else set()
    need_full = {key[0] for key, d in details.items() if d["readd"]}
    views: dict[int, View] = {}

    def count(track_id: str, pid: int) -> int:
        playlist = playlists.get(pid)
        if playlist is None:
            return 0
        if pid == liked_id:
            return int(track_id in liked)
        if pid not in views:
            with database.session() as db:
                stored = [r[0] for r in db.execute("SELECT track_id FROM playlist_items WHERE playlist_id=? ORDER BY position", (pid,))]
            try:
                views[pid] = read_view(client, playlist, stored, pid in need_full)
            except SpotifyError as error:
                if error.status not in (403, 404):
                    raise
                views[pid] = View(None, [])  # gone or closed to us: nothing there counts as a copy
        return views[pid].count(track_id)

    # Every check comes before the first write, and no transaction stays open while Spotify is read.
    outcome: list[tuple[list[int], str, str | None]] = []
    go: dict[int, list[tuple[tuple[int, str], list[sqlite3.Row]]]] = {}
    for (pid, tid), rows in ops.items():
        detail, ids = details[(pid, tid)], [r["id"] for r in rows]
        if pid not in playlists or not (playlists[pid]["is_owned"] or pid == liked_id):
            outcome.append((ids, "skipped", "NOT_OWNED"))
            continue
        found = count(tid, pid)
        if found == 0 and (pid, tid) in pending_readds:  # our own removal went through before a crash
            outcome.append((ids, "done", None))
        elif found == 0:
            outcome.append((ids, "skipped", "ALREADY_GONE"))
        elif found != detail["copies_before"]:
            outcome.append((ids, "skipped", "CHANGED_SINCE_REVIEW"))
        elif not detail["readd"] and not any(count(k["track_id"], k["playlist_id"]) for k in detail["keepers"]
                                             if k["owned"] and (k["playlist_id"], k["track_id"]) not in going):
            outcome.append((ids, "skipped", "KEEPER_GONE"))
        else:
            outcome.append((ids, "sent", None))
            go.setdefault(pid, []).append(((pid, tid), rows))
    with database.session() as db:
        for ids, status, reason in outcome:
            _mark(db, ids, status, reason)
            if status == "skipped":
                _forget_choices(db, user_id, ids)
    for pid in sorted({p for p, _ in pending_readds}):
        _finish_readds(database, client, playlists[pid], run_id, fresh=set(), leave_out={t for (_, t), _ in go.get(pid, [])})
    for pid, ops_here in go.items():
        try:
            _write_playlist(database, client, user_id, playlists[pid], views.get(pid), ops_here, run_id)
        except SpotifyError as error:
            if error.status not in (403, 404):
                raise  # rate limit or outage: nobody knows what went through, so the run pauses and checks again later
            with database.session() as db:  # a refusal fails that playlist only. A copy already taken out still waits to come back.
                db.execute("""UPDATE double_run_items AS i SET status='failed', reason=?, updated_at=? WHERE run_id=? AND playlist_id=?
                              AND status IN ('planned','sent') AND NOT (action='readd' AND EXISTS (SELECT 1 FROM double_run_items d
                                WHERE d.run_id=i.run_id AND d.playlist_id=i.playlist_id AND d.track_id=i.track_id AND d.action='remove' AND d.status='done'))""",
                           (f"SPOTIFY_{error.status}", now(), run_id, pid))


def _forget_choices(db: sqlite3.Connection, user_id: str, item_ids: list[int]) -> None:
    """The choice was carried out, or no longer fits what is on Spotify: either way it must not be proposed again."""
    for i in item_ids:
        db.execute("""DELETE FROM double_choices WHERE spotify_user_id=? AND (playlist_id, track_id) IN
                      (SELECT playlist_id, track_id FROM double_run_items WHERE id=?)""", (user_id, i))


def _store(db: sqlite3.Connection, playlist_id: int, entries: list[tuple]) -> None:
    """Keep the local list in step with what was just written; the next sync re-reads the playlist anyway."""
    db.execute("DELETE FROM playlist_items WHERE playlist_id=?", (playlist_id,))
    db.executemany("INSERT INTO playlist_items(playlist_id, position, track_id, added_at, added_by, last_seen_sync) VALUES (?,?,?,?,?,?)",
                   [(playlist_id, n, *e) for n, e in enumerate(entries)])
    db.execute("UPDATE playlists SET item_total=?, snapshot_id=CASE kind WHEN 'liked' THEN ? END WHERE id=?",
               (len(entries), f"liked-{len(entries)}", playlist_id))


def _entries(db: sqlite3.Connection, playlist_id: int) -> list[tuple]:
    return [tuple(r) for r in db.execute("SELECT track_id, added_at, added_by, last_seen_sync FROM playlist_items WHERE playlist_id=? ORDER BY position",
                                         (playlist_id,))]


def _settle(db: sqlite3.Connection, user_id: str, playlist_id: int, ops, done: set[str]) -> None:
    leave = {}
    for (_, tid), rows in ops:
        if tid in done:
            ids = [r["id"] for r in rows]
            _mark(db, ids, "done")
            _forget_choices(db, user_id, ids)
            leave[tid] = set(json.loads(rows[0]["detail"])["leave"])
    seen: dict[str, int] = {}
    keep = []
    for e in _entries(db, playlist_id):
        n = seen.get(e[0], 0)
        seen[e[0]] = n + 1
        if n not in leave.get(e[0], ()):
            keep.append(e)
    _store(db, playlist_id, keep)
    # Nothing is left to choose from a copy that is gone, as after a Deck apply. Decided proposals stay as history.
    gone = leave.keys() - {e[0] for e in keep}
    db.executemany("DELETE FROM proposals WHERE source_playlist_id=? AND track_id=? AND status IN ('pending', 'ignored')",
                   [(playlist_id, tid) for tid in gone])


def _write_playlist(database: Database, client: SpotifyClient, user_id: str, playlist: sqlite3.Row, view: View | None,
                    ops: list[tuple[tuple[int, str], list[sqlite3.Row]]], run_id: str) -> None:
    pid = playlist["id"]
    if playlist["kind"] == "liked":
        track_ids = [key[1] for key, _ in ops]
        for start in range(0, len(track_ids), LIKED_BATCH):
            chunk = track_ids[start:start + LIKED_BATCH]
            client.request("DELETE", "/me/library?uris=" + ",".join(f"spotify:track:{t}" for t in chunk))
            with database.session() as db:
                _settle(db, user_id, pid, ops, set(chunk))
        return
    uris = [f"spotify:track:{key[1]}" for key, _ in ops]
    readds = _plan_readds(view, ops)
    if view.full:  # the stored position skips local files; the real one is what putting back needs
        with database.session() as db:
            for (_, tid), rows in ops:
                real = [n for n, i in enumerate(view.ids) if i == tid]
                for row, nth in zip(rows, sorted(json.loads(rows[0]["detail"])["leave"]), strict=True):
                    db.execute("UPDATE double_run_items SET remote_position=? WHERE id=?", (real[nth], row["id"]))
    fresh: set[int] = set()
    if readds:
        with database.session() as db:
            for track_id in {t for t, _, _ in readds}:  # a crashed attempt may have left its own rows behind
                db.execute("DELETE FROM double_run_items WHERE run_id=? AND playlist_id=? AND track_id=? AND action='readd' AND status!='done'",
                           (run_id, pid, track_id))
            for tid, index, kept_copy in readds:
                cur = db.execute("""INSERT INTO double_run_items(run_id, playlist_id, playlist_name, track_id, title, artists, action,
                              remote_position, added_at, added_by, detail, status, updated_at)
                              VALUES (?,?,?,?,?,?, 'readd', ?,?,?, ?, 'planned', ?)""",
                           (run_id, pid, playlist["name"], tid, *_names(ops, tid), index, kept_copy["added_at"], kept_copy["added_by"],
                            json.dumps({"kept": sum(1 for t, _, _ in readds if t == tid)}), now()))
                fresh.add(cur.lastrowid)
    snapshot = view.snapshot
    for start in range(0, len(uris), BATCH):
        chunk = uris[start:start + BATCH]
        result = client.request("DELETE", f"/playlists/{playlist['spotify_id']}/items",
                                {"items": [{"uri": u} for u in chunk], "snapshot_id": snapshot})
        snapshot = result.get("snapshot_id") or snapshot
        done = {u.rsplit(":", 1)[-1] for u in chunk}
        with database.session() as db:
            _settle(db, user_id, pid, ops, done)
    _finish_readds(database, client, playlist, run_id, fresh)


def _names(ops, tid: str) -> tuple[str, str]:
    row = next(rows[0] for (_, t), rows in ops if t == tid)
    return row["title"], row["artists"]


def _plan_readds(view: View, ops) -> list[tuple[str, int, dict]]:
    """Where each kept copy of a removed track goes back: its index in the final list (everything else already in place)."""
    leaving: dict[str, set[int]] = {}
    for (_, tid), rows in ops:
        leaving[tid] = set(json.loads(rows[0]["detail"])["leave"])
    seen: dict[str, int] = {}
    final: list[tuple[str | None, dict | None]] = []
    for pos, tid in enumerate(view.ids):
        if tid in leaving:
            n = seen.get(tid, 0)
            seen[tid] = n + 1
            if n in leaving[tid]:
                continue
            final.append((tid, view.entries[pos] if view.entries else {}))
        else:
            final.append((None, None))
    out = []
    for index, (tid, entry) in enumerate(final):
        if tid is not None:
            out.append((tid, index, {"added_at": entry.get("added_at"), "added_by": (entry.get("added_by") or {}).get("id")}))
    return out


def _finish_readds(database: Database, client: SpotifyClient, playlist: sqlite3.Row, run_id: str, fresh: set[int],
                   leave_out: set[str] = frozenset()) -> None:
    """Add back the kept copies. Rows written in this very pass follow our own removal, so nothing is there yet; rows
    left over from an earlier attempt are checked against Spotify first, so a copy is only ever added when it is missing."""
    with database.session() as db:
        rows = db.execute("SELECT * FROM double_run_items WHERE run_id=? AND playlist_id=? AND action='readd' AND status IN ('planned','sent') "
                          "ORDER BY remote_position", (run_id, playlist["id"])).fetchall()
    rows = [r for r in rows if r["track_id"] not in leave_out]
    if not rows:
        return
    view = read_view(client, playlist, need_full=True) if any(r["id"] not in fresh for r in rows) else None
    length = len(view.ids) if view else None
    given: dict[str, int] = {}
    for row in rows:
        tid, kept = row["track_id"], json.loads(row["detail"])["kept"]
        have = (view.count(tid) if view and row["id"] not in fresh else 0) + given.get(tid, 0)
        if have >= kept:
            with database.session() as db:
                _mark(db, [row["id"]], "skipped", "ALREADY_BACK")
            continue
        at = row["remote_position"] if length is None else min(row["remote_position"], length)
        with database.session() as db:
            _mark(db, [row["id"]], "sent")
        client.request("POST", f"/playlists/{playlist['spotify_id']}/items", {"uris": [f"spotify:track:{tid}"], "position": at})
        given[tid] = given.get(tid, 0) + 1
        length = None if length is None else length + 1
        with database.session() as db:
            _mark(db, [row["id"]], "done")


# ---------------------------------------------------------------- report and restore

def report(database: Database, user_id: str, run_id: str) -> dict:
    with database.session() as db:
        run = db.execute("SELECT * FROM double_runs WHERE id=? AND spotify_user_id=?", (run_id, user_id)).fetchone()
        if not run:
            raise LookupError("Run not found")
        rows = db.execute("SELECT * FROM double_run_items WHERE run_id=? ORDER BY id", (run_id,)).fetchall()
        restored = db.execute("SELECT 1 FROM double_runs WHERE restores=? AND status!='failed'", (run_id,)).fetchone() is not None
    tally = {"done": 0, "skipped": 0, "failed": 0, "pending": 0, "readded": 0}
    items = []
    for r in rows:
        if r["action"] == "readd":
            tally["readded"] += r["status"] == "done"
            continue
        key = "done" if r["status"] == "done" else r["status"] if r["status"] in ("skipped", "failed") else "pending"
        tally[key] += 1
        items.append({"playlist": r["playlist_name"], "track_id": r["track_id"], "title": r["title"], "artists": r["artists"],
                      "status": r["status"], "reason": r["reason"]})
    return {"id": run["id"], "kind": run["kind"], "status": run["status"], "note": run["note"], "created_at": run["created_at"],
            "restores": run["restores"], "tally": tally, "items": items,
            "can_restore": run["kind"] == "remove" and run["status"] == "completed" and tally["done"] > 0 and not restored}


def history(database: Database, user_id: str) -> list[dict]:
    with database.session() as db:
        ids = [r[0] for r in db.execute("SELECT id FROM double_runs WHERE spotify_user_id=? ORDER BY created_at DESC LIMIT 30", (user_id,))]
    return [{k: v for k, v in report(database, user_id, i).items() if k != "items"} for i in ids]


def restore(database: Database, client: SpotifyClient, user_id: str, run_id: str) -> dict:
    with database.session() as db:
        src = db.execute("SELECT * FROM double_runs WHERE id=? AND spotify_user_id=? AND kind='remove'", (run_id, user_id)).fetchone()
        if not src:
            raise LookupError("Run not found")
        if db.execute("SELECT 1 FROM double_runs WHERE restores=? AND status!='failed'", (run_id,)).fetchone():
            raise ValueError("This removal was already put back")
        removed = db.execute("SELECT * FROM double_run_items WHERE run_id=? AND action='remove' AND status='done' ORDER BY playlist_id, remote_position",
                             (run_id,)).fetchall()
        new_id = uuid.uuid4().hex[:12]
        db.execute("INSERT INTO double_runs(id, spotify_user_id, kind, restores, status, created_at) VALUES (?,?, 'restore', ?, 'running', ?)",
                   (new_id, user_id, run_id, now()))
        for r in removed:
            db.execute("""INSERT INTO double_run_items(run_id, playlist_id, playlist_name, track_id, title, artists, action, remote_position,
                          added_at, added_by, detail, status, updated_at) VALUES (?,?,?,?,?,?, 'restore', ?,?,?,?, 'planned', ?)""",
                       (new_id, r["playlist_id"], r["playlist_name"], r["track_id"], r["title"], r["artists"], r["remote_position"],
                        r["added_at"], r["added_by"], r["detail"], now()))
    return execute(database, client, user_id, new_id)


def _put_back(database: Database, client: SpotifyClient, items: list[sqlite3.Row], playlists: dict[int, sqlite3.Row]) -> None:
    by_playlist: dict[int, list[sqlite3.Row]] = {}
    for it in items:
        by_playlist.setdefault(it["playlist_id"], []).append(it)
    for pid, rows in by_playlist.items():
        playlist = playlists.get(pid)
        if playlist is None or playlist["removed_remotely_at"] or not (playlist["is_owned"] or playlist["kind"] == "liked"):
            with database.session() as db:
                _mark(db, [r["id"] for r in rows], "skipped", "NOT_OWNED")
        elif playlist["kind"] == "liked":
            _like_again(database, client, pid, rows)
        else:
            view = read_view(client, playlist, need_full=True)
            length, added = len(view.ids), {}
            for r in sorted(rows, key=lambda r: r["remote_position"] or 0):
                tid = r["track_id"]
                if view.count(tid) + added.get(tid, 0) >= json.loads(r["detail"])["copies_before"]:
                    with database.session() as db:
                        _mark(db, [r["id"]], "skipped", "ALREADY_BACK")
                    continue
                at = min(r["remote_position"] if r["remote_position"] is not None else length, length)
                client.request("POST", f"/playlists/{playlist['spotify_id']}/items", {"uris": [f"spotify:track:{tid}"], "position": at})
                length += 1
                added[tid] = added.get(tid, 0) + 1
                with database.session() as db:
                    _mark(db, [r["id"]], "done")
                    _add_locally(db, pid, tid, at)


def _like_again(database: Database, client: SpotifyClient, pid: int, rows: list[sqlite3.Row]) -> None:
    have = _liked_has(client, [r["track_id"] for r in rows])
    todo = [r for r in rows if r["track_id"] not in have]
    with database.session() as db:
        _mark(db, [r["id"] for r in rows if r["track_id"] in have], "skipped", "ALREADY_BACK")
    for start in range(0, len(todo), LIKED_BATCH):
        chunk = todo[start:start + LIKED_BATCH]
        client.request("PUT", "/me/library?uris=" + ",".join(f"spotify:track:{r['track_id']}" for r in chunk))
        with database.session() as db:
            for r in chunk:
                _mark(db, [r["id"]], "done")
                _add_locally(db, pid, r["track_id"], 0)


def _add_locally(db: sqlite3.Connection, playlist_id: int, track_id: str, position: int) -> None:
    if not db.execute("SELECT 1 FROM tracks WHERE id=?", (track_id,)).fetchone():
        return
    entries = _entries(db, playlist_id)
    entries.insert(position, (track_id, now(), None, "doubles"))
    _store(db, playlist_id, entries)
