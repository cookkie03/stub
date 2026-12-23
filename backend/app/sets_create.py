"""Sets, write side (D058): the only part that makes a playlist on Spotify.

Creating a playlist cannot be repeated safely (the API has no idempotency key), so the run is recorded before the request
and the request is sent once. A lost answer leaves the run paused with no playlist id, and the user says which playlist it
was. Tracks go in batches; resuming reads the playlist and adds only the missing tail, if what is there is what was sent.
"""
from __future__ import annotations

import json
import sqlite3
import uuid

from . import sets
from .auth import AuthError
from .db import Database, now
from .doubles_apply import read_view
from .spotify_client import SpotifyClient, SpotifyError
from .sync import upsert_track

BATCH = 100
UNSURE = sets.UNSURE  # as the note of a run without a playlist: the request left and no answer came
CHANGED = "The playlist was changed on Spotify before Stub finished. Stub left it as it is."


def start(database: Database, user_id: str, set_id: int, number: int, order: str, name: str, description: str, public: bool) -> str:
    """Freeze what was confirmed. A different order than the one on screen is refused."""
    run_id, stamp = uuid.uuid4().hex, now()
    with database.session() as db:
        row = sets.get(db, user_id, set_id)
        if row["status"] in ("creating", "paused"):
            raise sets.SetError(409, "This set is already being created. Finish that first.")
        v = sets.version(db, set_id, number)
        plan = [r["track_id"] for r in sets.items(db, v["id"])]
        if sets.order_hash(v["id"], plan) != order:
            raise sets.SetError(409, "The order changed since you looked at it. Check it again.")
        request = {"name": name.strip()[:100] or row["name"], "description": " ".join(description.split())[:300], "public": public, "plan": plan}
        db.execute("""INSERT INTO set_runs(id, set_id, version_id, spotify_user_id, status, request, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'creating', ?, ?, ?)""", (run_id, set_id, v["id"], user_id, json.dumps(request), stamp, stamp))
        db.execute("UPDATE sets SET status='creating', name=?, description=?, revision=revision+1, updated_at=? WHERE id=?",
                   (request["name"], request["description"], stamp, set_id))
    return run_id


def open_run(db: sqlite3.Connection, user_id: str, set_id: int) -> sqlite3.Row:
    sets.get(db, user_id, set_id)
    run = db.execute("SELECT * FROM set_runs WHERE set_id=? AND status IN ('creating', 'paused') ORDER BY created_at DESC", (set_id,)).fetchone()
    if run is None:
        raise sets.SetError(409, "There is nothing to finish")
    return run


def _save(database: Database, run_id: str, **fields) -> None:
    fields["updated_at"] = now()
    with database.session() as db:
        db.execute(f"UPDATE set_runs SET {', '.join(f'{k}=?' for k in fields)} WHERE id=?", (*fields.values(), run_id))  # noqa: S608 (our own names)
        if "status" in fields:
            state = {"creating": "creating", "paused": "paused", "completed": "created", "failed": "draft"}[fields["status"]]
            db.execute("""UPDATE sets SET status=CASE WHEN ?='draft' AND spotify_id IS NOT NULL THEN 'created' ELSE ? END, updated_at=?
                WHERE id=(SELECT set_id FROM set_runs WHERE id=?)""", (state, state, now(), run_id))


def _why(error: SpotifyError | AuthError) -> str:
    if error.status == 429 and getattr(error, "retry_after", None):
        return f"Spotify asked to wait {int(error.retry_after)} s"
    return "Spotify is not answering right now" if (getattr(error, "upstream", None) or 0) >= 500 or error.status == 502 else error.detail


def candidates(database: Database, client: SpotifyClient, user_id: str, run: sqlite3.Row) -> list[dict]:
    """After a lost answer: empty playlists of ours with that name that Stub does not know."""
    name = json.loads(run["request"])["name"]
    with database.session() as db:
        known = {r[0] for r in db.execute("SELECT spotify_id FROM playlists WHERE spotify_user_id=? AND created_at < ?", (user_id, run["created_at"]))}
        known |= {r[0] for r in db.execute("SELECT spotify_id FROM set_runs WHERE spotify_user_id=? AND spotify_id IS NOT NULL", (user_id,))}
    out = []
    for p in client.pages("/me/playlists"):
        total = (p.get("items") or p.get("tracks") or {}).get("total", 0)
        if p and p.get("name") == name and (p.get("owner") or {}).get("id") == user_id and not total and p["id"] not in known:
            out.append({"spotify_id": p["id"], "name": p["name"]})
    return out


def execute(database: Database, client: SpotifyClient, user_id: str, run_id: str, adopt: str | None = None, anew: bool = False) -> None:
    """Make the playlist, or go on from where it stopped. Never raises for Spotify's sake: the run says what happened."""
    with database.session() as db:
        run = db.execute("SELECT * FROM set_runs WHERE id=?", (run_id,)).fetchone()
    request, playlist_id = json.loads(run["request"]), run["spotify_id"]
    unsure = playlist_id is None and run["note"] == UNSURE
    if unsure and not adopt and not anew:
        _save(database, run_id, status="paused")
        return
    try:
        if unsure and adopt:
            if adopt not in {c["spotify_id"] for c in candidates(database, client, user_id, run)}:
                raise sets.SetError(409, "That playlist is no longer empty, or it is gone")
            playlist_id = adopt
        if playlist_id is None:
            client.get("/me")  # a session that needs a new login shows here, before the one request that is never repeated
    except (SpotifyError, AuthError) as error:
        _save(database, run_id, status="paused", note=UNSURE if unsure else _why(error))
        return
    if playlist_id is None:
        _save(database, run_id, status="creating", note=UNSURE)  # true until the answer comes, and what a crash leaves behind
        try:
            made = client.request("POST", "/me/playlists", {"name": request["name"], "description": request["description"],
                                                            "public": request["public"], "collaborative": False}, retry=False)
            playlist_id = made["id"]
        except SpotifyError as error:
            if error.upstream is None or error.upstream >= 500:
                _save(database, run_id, status="paused", note=UNSURE)
            elif error.status == 429:  # a clear no: nothing was made
                _save(database, run_id, status="paused", note=_why(error))
            else:
                _save(database, run_id, status="failed", note=_why(error), completed_at=now())
            return
        except (AuthError, KeyError, ValueError):
            _save(database, run_id, status="paused", note=UNSURE)
            return
    _save(database, run_id, status="creating", spotify_id=playlist_id, note=None)
    _register(database, user_id, playlist_id, request)
    try:
        _fill(database, client, run_id, playlist_id, request["plan"])
    except (SpotifyError, AuthError) as error:
        gone = error.status in (403, 404)
        _save(database, run_id, status="failed" if gone else "paused", note="The playlist is gone from Spotify" if error.status == 404 else _why(error),
              **({"completed_at": now()} if gone else {}))


def _register(database: Database, user_id: str, playlist_id: str, request: dict) -> None:
    """Known from the start as an archive by hand, so a sync never makes it a Target or an Inbox: a set teaches the matching nothing."""
    stamp = now()
    with database.session() as db:
        db.execute("""INSERT INTO playlists(spotify_user_id, spotify_id, name, description, owner_id, is_owned, role, role_source, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 1, 'archive', 'manual', ?, ?)
            ON CONFLICT(spotify_user_id, spotify_id) DO UPDATE SET role='archive', role_source='manual'""",
                   (user_id, playlist_id, request["name"], request["description"], user_id, stamp, stamp))


def _read(client: SpotifyClient, playlist_id: str) -> tuple[list[str | None], str | None, list[dict]]:
    view = read_view(client, {"kind": "playlist", "spotify_id": playlist_id, "snapshot_id": None})
    ids = []
    for own, entry in zip(view.ids, view.entries, strict=True):
        ids.append(((entry.get("item") or entry.get("track") or {}).get("linked_from") or {}).get("id") or own)  # as we asked for it
    return ids, view.snapshot, view.entries


def _fill(database: Database, client: SpotifyClient, run_id: str, playlist_id: str, plan: list[str]) -> None:
    with database.session() as db:
        refused = json.loads(db.execute("SELECT refused FROM set_runs WHERE id=?", (run_id,)).fetchone()[0])
    there, _, _ = _read(client, playlist_id)
    accepted = [t for t in plan if t not in refused]
    if there != accepted[:len(there)]:
        _save(database, run_id, status="failed", note=CHANGED, completed_at=now())
        return
    queue = [accepted[i:i + BATCH] for i in range(len(there), len(accepted), BATCH)]
    done = len(there)
    while queue:
        chunk = queue.pop(0)
        try:
            answer = client.request("POST", f"/playlists/{playlist_id}/items", {"uris": [f"spotify:track:{t}" for t in chunk]}, retry=False)
        except SpotifyError as error:
            if error.upstream not in (400, 404):
                raise
            if error.upstream == 404:
                client.get(f"/playlists/{playlist_id}")  # raises when it is the playlist that is missing, not a track
            if len(chunk) == 1:  # this one is not wanted there: say so, never replace it
                refused.append(chunk[0])
                _save(database, run_id, refused=json.dumps(refused))
                continue
            half = len(chunk) // 2
            queue[:0] = [chunk[:half], chunk[half:]]
            continue
        done += len(chunk)
        _save(database, run_id, items_done=done, snapshot_id=answer.get("snapshot_id"))
    there, snapshot, entries = _read(client, playlist_id)
    accepted = [t for t in plan if t not in refused]
    if there != accepted:
        missing = [t for t in accepted if t not in there]
        if there != [t for t in accepted if t in there]:
            _save(database, run_id, status="failed", note=CHANGED, completed_at=now())
            return
        refused += missing  # taken without a word, and not there: reported like the others
    _save(database, run_id, status="completed", items_done=len(there), snapshot_id=snapshot, refused=json.dumps(refused), completed_at=now())
    with database.session() as db:
        run = db.execute("SELECT set_id, spotify_user_id FROM set_runs WHERE id=?", (run_id,)).fetchone()
        db.execute("UPDATE sets SET spotify_id=?, snapshot_id=? WHERE id=?", (playlist_id, snapshot, run["set_id"]))
        local = db.execute("SELECT id FROM playlists WHERE spotify_user_id=? AND spotify_id=?", (run["spotify_user_id"], playlist_id)).fetchone()
        if local:
            db.execute("DELETE FROM playlist_items WHERE playlist_id=?", (local["id"],))
            for position, entry in enumerate(entries):
                track_id, _ = upsert_track(db, entry.get("item") or entry.get("track"))
                if track_id:
                    db.execute("INSERT INTO playlist_items(playlist_id, position, track_id, added_at, last_seen_sync) VALUES (?, ?, ?, ?, 'set')",
                               (local["id"], position, track_id, entry.get("added_at")))
            db.execute("UPDATE playlists SET snapshot_id=?, item_total=? WHERE id=?", (snapshot, len(entries), local["id"]))


def abandon(database: Database, user_id: str, set_id: int) -> None:
    """Stop here. Whatever is on Spotify stays there, for the user to keep or delete."""
    with database.session() as db:
        run = open_run(db, user_id, set_id)
    _save(database, run["id"], status="failed", note="Stopped by you. Anything already on Spotify is still there.", completed_at=now())


def remote(database: Database, client: SpotifyClient, user_id: str, set_id: int) -> dict:
    """What changed on Spotify since Stub made the playlist. Reads only."""
    with database.session() as db:
        row = sets.get(db, user_id, set_id)
        if not row["spotify_id"]:
            raise sets.SetError(409, "This set is not on Spotify")
        run = db.execute("SELECT * FROM set_runs WHERE set_id=? AND spotify_id=? AND status='completed' ORDER BY created_at DESC", (set_id, row["spotify_id"])).fetchone()
    refused = json.loads(run["refused"])
    plan = [t for t in json.loads(run["request"])["plan"] if t not in refused]
    try:
        there, _, _ = _read(client, row["spotify_id"])
    except SpotifyError as error:
        if error.status != 404:
            raise
        return {"state": "gone", "added": 0, "removed": 0, "moved": False}
    kept = [t for t in there if t in plan]
    return {"state": "same" if there == plan else "changed", "added": sum(t not in plan for t in there), "removed": sum(t not in there for t in plan),
            "moved": kept != [t for t in plan if t in there]}
