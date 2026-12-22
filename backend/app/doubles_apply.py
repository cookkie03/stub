"""Doubles, write side (D057). Removal is by URI with the snapshot just read; the API documents no way to remove one
of several identical copies, so keeping one means removing them all and adding it back (its date added becomes today).

Order of work, for a run: read every playlist involved, check every item, only then write. A keeper that disappeared
skips its group. The re-add is written to the log *before* the removal, so a crash between the two is finished by the
next run (``execute`` is idempotent: it only adds what is really missing).
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass, field

from .db import Database, now
from .spotify_client import SpotifyClient, SpotifyError

BATCH = 100
LIKED_BATCH = 40


class Paused(Exception):
    """Spotify asked us to stop (429 or quota): the run resumes later, nothing already done is repeated."""

    def __init__(self, retry_after: float | None):
        super().__init__("paused")
        self.retry_after = retry_after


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


def _paused(error: SpotifyError) -> Paused | None:
    return Paused(error.retry_after) if error.status == 429 else None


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


def resume_unfinished(database: Database, client: SpotifyClient, user_id: str) -> list[dict]:
    with database.session() as db:
        ids = [r[0] for r in db.execute("SELECT id FROM double_runs WHERE spotify_user_id=? AND kind='remove' AND status IN ('running','paused')",
                                        (user_id,))]
    return [execute(database, client, user_id, r) for r in ids]


# ---------------------------------------------------------------- execute (remove)

def execute(database: Database, client: SpotifyClient, user_id: str, run_id: str) -> dict:
    with database.session() as db:
        run = db.execute("SELECT * FROM double_runs WHERE id=? AND spotify_user_id=?", (run_id, user_id)).fetchone()
        items = db.execute("SELECT * FROM double_run_items WHERE run_id=? AND status IN ('planned','sent') ORDER BY id", (run_id,)).fetchall()
        pending_readds = {(r["playlist_id"], r["track_id"]) for r in items if r["action"] == "readd"}
        playlists = {r["id"]: r for r in db.execute("SELECT * FROM playlists WHERE spotify_user_id=?", (user_id,))}
        stored = {}
        for r in db.execute("SELECT playlist_id, track_id FROM playlist_items ORDER BY playlist_id, position"):
            stored.setdefault(r["playlist_id"], []).append(r["track_id"])
    if run["kind"] == "restore":
        return _execute_restore(database, client, user_id, run_id, items, playlists, stored)
    ops: dict[tuple[int, str], list[sqlite3.Row]] = {}
    for it in items:
        if it["action"] != "remove":
            continue
        ops.setdefault((it["playlist_id"], it["track_id"]), []).append(it)
    try:
        views: dict[int, View] = {}
        liked_has: dict[str, bool] = {}

        def view_of(pid: int, need_full: bool) -> View:
            have = views.get(pid)
            if have is None or (need_full and not have.full):
                views[pid] = read_view(client, playlists[pid], stored.get(pid), need_full)
            return views[pid]

        def holds(track_id: str, pid: int) -> int:
            p = playlists.get(pid)
            if p is None:
                return 0
            if p["kind"] == "liked":
                if track_id not in liked_has:
                    liked_has.update({track_id: track_id in _liked_has(client, [track_id])})
                return int(liked_has[track_id])
            return view_of(pid, False).count(track_id)

        go: dict[int, list[tuple[tuple[int, str], list[sqlite3.Row]]]] = {}
        with database.session() as db:
            for (pid, tid), rows in ops.items():
                detail = json.loads(rows[0]["detail"])
                ids = [r["id"] for r in rows]
                if pid not in playlists or not (playlists[pid]["is_owned"] or playlists[pid]["kind"] == "liked"):
                    _mark(db, ids, "skipped", "NOT_OWNED")
                    continue
                need_full = bool(detail["readd"])
                now_count = holds(tid, pid) if not need_full else view_of(pid, True).count(tid)
                if now_count == 0:
                    if (pid, tid) in pending_readds:  # our own removal went through before a crash: the re-add finishes below
                        _mark(db, ids, "done")
                    else:
                        _mark(db, ids, "skipped", "ALREADY_GONE")
                    continue
                if now_count != detail["copies_before"]:
                    _mark(db, ids, "skipped", "CHANGED_SINCE_REVIEW")
                    continue
                if not detail["readd"] and not any(holds(k["track_id"], k["playlist_id"]) for k in detail["keepers"] if k["owned"]):
                    _mark(db, ids, "skipped", "KEEPER_GONE")
                    continue
                go.setdefault(pid, []).append(((pid, tid), rows))
            for ops_here in go.values():
                for _key, rows in ops_here:
                    _mark(db, [r["id"] for r in rows], "sent")
        for pid, ops_here in go.items():
            try:
                _write_playlist(database, client, user_id, playlists[pid],
                                view_of(pid, False) if playlists[pid]["kind"] != "liked" else None, ops_here, run_id)
            except SpotifyError as error:
                if error.status == 429:
                    raise
                with database.session() as db:  # a refusal fails that playlist only; the others carry on
                    db.execute("UPDATE double_run_items SET status='failed', reason=?, updated_at=? "
                               "WHERE run_id=? AND playlist_id=? AND status IN ('planned','sent')", (str(error.status), now(), run_id, pid))
                pending_readds = {k for k in pending_readds if k[0] != pid}
        for pid in sorted({p for p, _ in pending_readds}):
            _finish_readds(database, client, playlists[pid], run_id, fresh=set())
    except SpotifyError as error:
        paused = _paused(error)
        with database.session() as db:
            if paused:
                db.execute("UPDATE double_runs SET status='paused', note=? WHERE id=?",
                           (f"retry after {int(paused.retry_after or 0)} s", run_id))
            else:
                db.execute("UPDATE double_runs SET status='failed', note=?, completed_at=? WHERE id=?", (error.detail, now(), run_id))
                db.execute("UPDATE double_run_items SET status='failed', reason=?, updated_at=? WHERE run_id=? AND status IN ('planned','sent')",
                           (str(error.status), now(), run_id))
        return report(database, user_id, run_id)
    with database.session() as db:
        db.execute("UPDATE double_runs SET status='completed', note=NULL, completed_at=? WHERE id=?", (now(), run_id))
    return report(database, user_id, run_id)


def _write_playlist(database: Database, client: SpotifyClient, user_id: str, playlist: sqlite3.Row, view: View | None,
                    ops: list[tuple[tuple[int, str], list[sqlite3.Row]]], run_id: str) -> None:
    pid = playlist["id"]
    if playlist["kind"] == "liked":
        track_ids = [key[1] for key, _ in ops]
        for start in range(0, len(track_ids), LIKED_BATCH):
            chunk = track_ids[start:start + LIKED_BATCH]
            client.request("DELETE", "/me/library?uris=" + ",".join(f"spotify:track:{t}" for t in chunk))
            with database.session() as db:
                for (_, tid), rows in ops:
                    if tid in chunk:
                        _mark(db, [r["id"] for r in rows], "done")
        return
    uris = [f"spotify:track:{key[1]}" for key, _ in ops]
    readds = _plan_readds(view, ops)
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
            for (_, tid), rows in ops:
                if tid in done:
                    _mark(db, [r["id"] for r in rows], "done")
    _finish_readds(database, client, playlist, run_id, fresh)
    with database.session() as db:
        db.execute("UPDATE playlists SET snapshot_id=NULL WHERE id=?", (pid,))  # next sync re-reads it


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


def _finish_readds(database: Database, client: SpotifyClient, playlist: sqlite3.Row, run_id: str, fresh: set[int]) -> None:
    """Add back the kept copies. Rows written in this very pass follow our own removal, so nothing is there yet; rows
    left over from an earlier attempt are checked against Spotify first, so a copy is only ever added when it is missing."""
    with database.session() as db:
        rows = db.execute("SELECT * FROM double_run_items WHERE run_id=? AND playlist_id=? AND action='readd' AND status IN ('planned','sent') "
                          "ORDER BY remote_position", (run_id, playlist["id"])).fetchall()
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
        restored = db.execute("SELECT 1 FROM double_runs WHERE restores=? AND status='completed'", (run_id,)).fetchone() is not None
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
            "can_restore": run["kind"] == "remove" and tally["done"] > 0 and not restored}


def history(database: Database, user_id: str) -> list[dict]:
    with database.session() as db:
        ids = [r[0] for r in db.execute("SELECT id FROM double_runs WHERE spotify_user_id=? ORDER BY created_at DESC LIMIT 30", (user_id,))]
    return [{k: v for k, v in report(database, user_id, i).items() if k != "items"} for i in ids]


def restore(database: Database, client: SpotifyClient, user_id: str, run_id: str) -> dict:
    with database.session() as db:
        src = db.execute("SELECT * FROM double_runs WHERE id=? AND spotify_user_id=? AND kind='remove'", (run_id, user_id)).fetchone()
        if not src:
            raise LookupError("Run not found")
        if db.execute("SELECT 1 FROM double_runs WHERE restores=? AND status IN ('running','paused','completed')", (run_id,)).fetchone():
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


def _execute_restore(database, client, user_id, run_id, items, playlists, stored) -> dict:
    by_playlist: dict[int, list[sqlite3.Row]] = {}
    for it in items:
        by_playlist.setdefault(it["playlist_id"], []).append(it)
    try:
        for pid, rows in by_playlist.items():
            playlist = playlists.get(pid)
            if playlist is None or playlist["removed_remotely_at"] or not (playlist["is_owned"] or playlist["kind"] == "liked"):
                with database.session() as db:
                    _mark(db, [r["id"] for r in rows], "skipped", "NOT_OWNED")
                continue
            if playlist["kind"] == "liked":
                have = _liked_has(client, [r["track_id"] for r in rows])
                todo = [r for r in rows if r["track_id"] not in have]
                with database.session() as db:
                    _mark(db, [r["id"] for r in rows if r["track_id"] in have], "skipped", "ALREADY_BACK")
                for start in range(0, len(todo), LIKED_BATCH):
                    chunk = todo[start:start + LIKED_BATCH]
                    client.request("PUT", "/me/library?uris=" + ",".join(f"spotify:track:{r['track_id']}" for r in chunk))
                    with database.session() as db:
                        _mark(db, [r["id"] for r in chunk], "done")
                continue
            view = read_view(client, playlist, need_full=True)
            length = len(view.ids)
            added: dict[str, int] = {}
            for r in sorted(rows, key=lambda r: r["remote_position"] or 0):
                before = json.loads(r["detail"])["copies_before"]
                if view.count(r["track_id"]) + added.get(r["track_id"], 0) >= before:
                    with database.session() as db:
                        _mark(db, [r["id"]], "skipped", "ALREADY_BACK")
                    continue
                at = min(r["remote_position"] if r["remote_position"] is not None else length, length)
                client.request("POST", f"/playlists/{playlist['spotify_id']}/items",
                               {"uris": [f"spotify:track:{r['track_id']}"], "position": at})
                length += 1
                added[r["track_id"]] = added.get(r["track_id"], 0) + 1
                with database.session() as db:
                    _mark(db, [r["id"]], "done")
            with database.session() as db:
                db.execute("UPDATE playlists SET snapshot_id=NULL WHERE id=?", (pid,))
    except SpotifyError as error:
        paused = _paused(error)
        with database.session() as db:
            db.execute("UPDATE double_runs SET status=?, note=? WHERE id=?", ("paused" if paused else "failed", error.detail, run_id))
        return report(database, user_id, run_id)
    with database.session() as db:
        db.execute("UPDATE double_runs SET status='completed', completed_at=? WHERE id=?", (now(), run_id))
    return report(database, user_id, run_id)
