"""Pipeline 1, push side (D016/D017): approved proposals are the outbox.

Before writing, the target (and the source) are read again from Spotify:
- a track already in the target is skipped (ALREADY_IN_TARGET);
- a track no longer in its source is skipped (REMOVED_FROM_SOURCE);
- a target or source we may not modify is skipped (NOT_OWNED);
- a target whose snapshot moved since the last read is re-read (SNAPSHOT_CHANGED).
Additions go in batches of 100 and each batch is committed locally as soon as
Spotify confirms it, so a 429 halfway resumes without duplicates. Removal from the
source happens only when the Intake has ``remove_after_move`` and is ours.
"""
from __future__ import annotations

import json
import sqlite3
from collections import defaultdict

from . import prefs
from .db import Database, now
from .spotify_client import SpotifyClient, SpotifyError

BATCH = 100


def _log(db: sqlite3.Connection, user_id: str, proposal_id: int | None, playlist_id: int | None, track_id: str | None,
         kind: str, resolution: str, **detail) -> None:
    db.execute(
        """INSERT INTO sync_conflicts_log(spotify_user_id, proposal_id, playlist_id, track_id, conflict_type, detail, resolution, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (user_id, proposal_id, playlist_id, track_id, kind, json.dumps(detail), resolution, now()),
    )


def _skip(db: sqlite3.Connection, user_id: str, row: sqlite3.Row, kind: str, playlist_id: int, **detail) -> None:
    db.execute("UPDATE proposals SET status='skipped', apply_note=?, updated_at=? WHERE id=?", (kind, now(), row["id"]))
    _log(db, user_id, row["id"], playlist_id, row["track_id"], kind, "SKIPPED", **detail)


def remote_track_ids(client: SpotifyClient, playlist: sqlite3.Row) -> list[str]:
    return [(e.get("item") or e.get("track") or {}).get("id") for e in client.pages(f"/playlists/{playlist['spotify_id']}/items")]


def _in_source(client: SpotifyClient, source: sqlite3.Row, track_ids: list[str], cache: dict) -> set[str]:
    if source["kind"] == "liked":
        present: set[str] = set()
        for start in range(0, len(track_ids), 40):
            chunk = track_ids[start:start + 40]
            uris = ",".join(f"spotify:track:{t}" for t in chunk)
            flags = client.get(f"/me/library/contains?uris={uris}")
            flags = flags if isinstance(flags, list) else flags.get("items", flags.get("result", []))
            present |= {t for t, ok in zip(chunk, flags, strict=False) if ok}
        return present
    if source["id"] not in cache:
        cache[source["id"]] = set(remote_track_ids(client, source))
    return cache[source["id"]]


def _can_modify(playlist: sqlite3.Row) -> bool:
    return bool(playlist["is_owned"] or playlist["collaborative"])


def apply_approved(database: Database, client: SpotifyClient, user_id: str) -> dict:
    summary = {"applied": 0, "skipped": 0, "removed_from_source": 0, "conflicts": 0, "targets": 0}
    with database.session() as db:
        rows = db.execute(
            """SELECT p.*, t.spotify_id AS target_spotify_id FROM proposals p
               JOIN playlists t ON t.id = p.target_playlist_id
               WHERE p.spotify_user_id=? AND p.status='approved' ORDER BY p.target_playlist_id, p.id""",
            (user_id,),
        ).fetchall()
        playlists = {r["id"]: r for r in db.execute("SELECT * FROM playlists WHERE spotify_user_id=?", (user_id,))}
    by_target: dict[int, list[sqlite3.Row]] = defaultdict(list)
    for row in rows:
        by_target[row["target_playlist_id"]].append(row)
    source_cache: dict[int, set[str]] = {}
    for target_id, candidates in by_target.items():
        target = playlists[target_id]
        summary["targets"] += 1
        if not _can_modify(target) or target["kind"] != "playlist":
            with database.session() as db:
                for row in candidates:
                    _skip(db, user_id, row, "NOT_OWNED", target_id, target=target["name"])
            summary["skipped"] += len(candidates)
            continue
        # Validate sources first (one read per source playlist, batched contains for Liked Songs).
        pending: list[sqlite3.Row] = []
        by_source: dict[int, list[sqlite3.Row]] = defaultdict(list)
        for row in candidates:
            by_source[row["source_playlist_id"]].append(row)
        for source_id, group in by_source.items():
            present = _in_source(client, playlists[source_id], [r["track_id"] for r in group], source_cache)
            with database.session() as db:
                for row in group:
                    if row["track_id"] in present:
                        pending.append(row)
                    else:
                        _skip(db, user_id, row, "REMOVED_FROM_SOURCE", source_id, source=playlists[source_id]["name"])
                        summary["skipped"] += 1
        expected_snapshot = target["snapshot_id"]
        current: set[str] | None = None
        added: set[str] = set()
        for start in range(0, len(pending), BATCH):
            batch = pending[start:start + BATCH]
            remote_snapshot = client.get(f"/playlists/{target['spotify_id']}").get("snapshot_id")
            if current is None or remote_snapshot != expected_snapshot:
                if expected_snapshot and remote_snapshot != expected_snapshot:
                    with database.session() as db:
                        _log(db, user_id, None, target_id, None, "SNAPSHOT_CHANGED", "RETRY",
                             expected=expected_snapshot, remote=remote_snapshot)
                    summary["conflicts"] += 1
                current = set(remote_track_ids(client, target))
            to_add: list[sqlite3.Row] = []
            twins: list[sqlite3.Row] = []  # the same track from another Inbox (D042): one add, every source moves
            already: list[sqlite3.Row] = []
            with database.session() as db:
                for row in batch:
                    if row["track_id"] in added or row["track_id"] in {r["track_id"] for r in to_add}:
                        twins.append(row)
                    elif row["track_id"] in current:
                        _skip(db, user_id, row, "ALREADY_IN_TARGET", target_id, target=target["name"])
                        summary["skipped"] += 1
                        already.append(row)
                    else:
                        to_add.append(row)
            # Already in the Target is still a move: the Inbox lets go of it.
            summary["removed_from_source"] += _remove_from_sources(database, client, user_id, playlists, already)
            if not to_add:
                expected_snapshot = remote_snapshot
                _mark_applied(database, twins)
                summary["removed_from_source"] += _remove_from_sources(database, client, user_id, playlists, twins)
                continue
            result = client.request("POST", f"/playlists/{target['spotify_id']}/items",
                                    {"uris": [f"spotify:track:{r['track_id']}" for r in to_add]})
            expected_snapshot = result.get("snapshot_id") or remote_snapshot
            current |= {r["track_id"] for r in to_add}
            added |= {r["track_id"] for r in to_add}
            _mark_applied(database, to_add + twins)
            summary["applied"] += len(to_add)
            summary["removed_from_source"] += _remove_from_sources(database, client, user_id, playlists, to_add + twins)
    return summary


def _mark_applied(database: Database, rows: list[sqlite3.Row]) -> None:
    if not rows:
        return
    with database.session() as db:
        stamp = now()
        db.executemany("UPDATE proposals SET status='applied', applied_at=?, updated_at=?, apply_note=NULL WHERE id=?",
                       [(stamp, stamp, r["id"]) for r in rows])


def _remove_from_sources(database: Database, client: SpotifyClient, user_id: str, playlists: dict,
                         applied: list[sqlite3.Row]) -> int:
    removed = 0
    by_source: dict[int, list[sqlite3.Row]] = defaultdict(list)
    for row in applied:
        source = playlists[row["source_playlist_id"]]
        if prefs.moves(row["keep_in_source"], source) or (row["keep_in_source"] == 0 and not prefs.editable_source(source)):
            by_source[row["source_playlist_id"]].append(row)
    for source_id, group in by_source.items():
        source = playlists[source_id]
        uris = [f"spotify:track:{r['track_id']}" for r in group]
        try:
            if source["kind"] == "liked":
                for start in range(0, len(uris), 40):
                    client.request("DELETE", f"/me/library?uris={','.join(uris[start:start + 40])}")
            elif _can_modify(source) and source["is_owned"]:
                client.request("DELETE", f"/playlists/{source['spotify_id']}/items", {"items": [{"uri": u} for u in uris]})
            else:
                with database.session() as db:
                    for row in group:
                        _log(db, user_id, row["id"], source_id, row["track_id"], "NOT_OWNED", "SKIPPED", action="remove")
                continue
        except SpotifyError as error:
            with database.session() as db:
                for row in group:
                    _log(db, user_id, row["id"], source_id, row["track_id"], "REMOTE_ERROR", "SKIPPED",
                         action="remove", status=error.status)
            continue
        removed += len(group)
    return removed
