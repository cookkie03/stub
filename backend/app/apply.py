"""Pipeline 1, push side (D016/D017, D053): approved proposals are the outbox.

Before writing, every source and Target involved is read again from Spotify:
- a track already in the Target is skipped (ALREADY_IN_TARGET);
- a track no longer in its source is skipped (REMOVED_FROM_SOURCE);
- a Target we may not modify is skipped (NOT_OWNED);
- a Target whose snapshot moved since the last read is re-read (SNAPSHOT_CHANGED).
Additions go in batches of 100 and each batch is committed locally as soon as
Spotify confirms it, so a 429 halfway resumes without duplicates.

A track leaves its source only after every addition, because the same source can
feed several Targets. The removal is written down as ``queued`` together with the
addition that asks for it, so an apply cut short finishes it the next time.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import defaultdict
from dataclasses import dataclass

from . import decision_events, prefs
from .db import Database, now
from .spotify_client import SpotifyClient, SpotifyError

BATCH = 100
LIBRARY_BATCH = 40  # /me/library takes its ids in the URL


@dataclass
class Plan:
    approved: list[sqlite3.Row]
    unfinished: list[sqlite3.Row]     # removals an earlier apply wrote down and did not get to
    playlists: dict[int, sqlite3.Row]
    leaving: set[tuple[str, int]]     # (track, source) pairs the approved proposals take out of their source
    rejects: list[sqlite3.Row]        # rejections that also take their track out of its source (D055)
    staying: set[tuple[str, int]]     # places an approval explicitly keeps: it wins over such a rejection


def plan(db: sqlite3.Connection, user_id: str) -> Plan:
    """What an apply would do now. The preview and the apply read the same plan, so they cannot disagree."""
    approved = db.execute("""SELECT * FROM proposals WHERE spotify_user_id=? AND status='approved'
                             ORDER BY target_playlist_id, id""", (user_id,)).fetchall()
    unfinished = db.execute("SELECT * FROM proposals WHERE spotify_user_id=? AND removal='queued' ORDER BY id", (user_id,)).fetchall()
    rejects = [r for r in unfinished if r["status"] == "rejected"]
    unfinished = [r for r in unfinished if r["status"] != "rejected"]
    playlists = {r["id"]: r for r in db.execute("SELECT * FROM playlists WHERE spotify_user_id=?", (user_id,))}
    overrides: dict[tuple[str, int], list] = defaultdict(list)
    for row in approved:
        overrides[_place(row)].append(row["keep_in_source"])
    leaving = {place for place, keeps in overrides.items() if prefs.leaves(keeps, playlists[place[1]])}
    # A Target can be a source too (D056): a track being added somewhere does not leave from there in the same apply, or
    # two crossed moves would take it out of both.
    landing = {(r["track_id"], r["target_playlist_id"]) for r in approved}
    leaving -= landing
    staying = {place for place, keeps in overrides.items() if 1 in keeps} | landing
    return Plan(approved, unfinished, playlists, leaving, rejects, staying)


class PlanChanged(Exception):
    """The plan is no longer the one that was previewed: nothing has been written."""


def fingerprint(todo: Plan) -> str:
    """Names exactly what this plan writes (D060): the same additions and removals give the same value, anything else another."""
    writes = [[[r["id"], *_place(r), r["target_playlist_id"], _place(r) in todo.leaving] for r in todo.approved],
              [[r["id"], *_place(r)] for r in todo.unfinished],
              [[r["id"], *_place(r), _place(r) in todo.staying] for r in todo.rejects]]
    return hashlib.sha256(json.dumps(writes).encode()).hexdigest()[:32]


def _place(row: sqlite3.Row) -> tuple[str, int]:
    return row["track_id"], row["source_playlist_id"]


def _log(db: sqlite3.Connection, user_id: str, proposal_id: int | None, playlist_id: int | None, track_id: str | None,
         kind: str, resolution: str, **detail) -> None:
    db.execute(
        """INSERT INTO sync_conflicts_log(spotify_user_id, proposal_id, playlist_id, track_id, conflict_type, detail, resolution, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (user_id, proposal_id, playlist_id, track_id, kind, json.dumps(detail), resolution, now()),
    )


def _skip(db: sqlite3.Connection, user_id: str, row: sqlite3.Row, kind: str, playlist_id: int,
          leaving: set[tuple[str, int]] = frozenset(), **detail) -> None:
    decision_events.record(db, row, "skipped", "apply", note=kind)
    db.execute("UPDATE proposals SET status='skipped', apply_note=?, updated_at=?, removal=? WHERE id=?",
               (kind, now(), "queued" if _place(row) in leaving else None, row["id"]))
    _log(db, user_id, row["id"], playlist_id, row["track_id"], kind, "SKIPPED", **detail)


def remote_track_ids(client: SpotifyClient, playlist: sqlite3.Row) -> list[str]:
    return [(e.get("item") or e.get("track") or {}).get("id") for e in client.pages(f"/playlists/{playlist['spotify_id']}/items")]


def _in_source(client: SpotifyClient, source: sqlite3.Row, track_ids: list[str]) -> set[str]:
    if source["kind"] == "liked":
        present: set[str] = set()
        for start in range(0, len(track_ids), LIBRARY_BATCH):
            chunk = track_ids[start:start + LIBRARY_BATCH]
            uris = ",".join(f"spotify:track:{t}" for t in chunk)
            flags = client.get(f"/me/library/contains?uris={uris}")
            flags = flags if isinstance(flags, list) else flags.get("items", flags.get("result", []))
            present |= {t for t, ok in zip(chunk, flags, strict=False) if ok}
        return present
    return set(remote_track_ids(client, source))


def _can_modify(playlist: sqlite3.Row) -> bool:
    return bool(playlist["is_owned"] or playlist["collaborative"])


def apply_approved(database: Database, client: SpotifyClient, user_id: str, expected: str | None = None) -> dict:
    """``expected`` is the fingerprint of the previewed plan: with it, a plan that has changed since is refused."""
    summary = {"applied": 0, "skipped": 0, "removed_from_source": 0, "conflicts": 0, "targets": 0, "removals_waiting": 0}
    with database.session() as db:
        todo = plan(db, user_id)
    if expected is not None and expected != fingerprint(todo):
        raise PlanChanged
    playlists, leaving = todo.playlists, todo.leaving
    by_target: dict[int, list[sqlite3.Row]] = defaultdict(list)
    for row in todo.approved:
        by_target[row["target_playlist_id"]].append(row)
    summary["targets"] = len(by_target)
    held = {_place(r) for r in todo.rejects} & todo.staying
    kept = [r for r in todo.rejects if _place(r) in held]
    _settle_removals(database, user_id, kept, "skipped", "KEPT_BY_APPROVAL")
    unlanded: set[tuple[str, int]] = set()  # approved but not written: the source may be the track's only place
    for target_id in list(by_target):
        target = playlists[target_id]
        if not _can_modify(target) or target["kind"] != "playlist":
            with database.session() as db:
                for row in by_target[target_id]:
                    _skip(db, user_id, row, "NOT_OWNED", target_id, target=target["name"])
            unlanded |= {_place(r) for r in by_target[target_id]}
            summary["skipped"] += len(by_target.pop(target_id))
    present = _read_sources(client, playlists, [r for rows in by_target.values() for r in rows] + todo.unfinished + todo.rejects)
    for target_id, candidates in by_target.items():
        target = playlists[target_id]
        pending: list[sqlite3.Row] = []
        with database.session() as db:
            for row in candidates:
                if _place(row) in present:
                    pending.append(row)
                else:
                    _skip(db, user_id, row, "REMOVED_FROM_SOURCE", row["source_playlist_id"],
                          source=playlists[row["source_playlist_id"]]["name"])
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
            twins: list[sqlite3.Row] = []  # the same track approved from another Inbox: one addition lands both
            with database.session() as db:
                for row in batch:
                    if row["track_id"] in added or row["track_id"] in {r["track_id"] for r in to_add}:
                        twins.append(row)
                    elif row["track_id"] in current:  # already there is still a move: the Inbox lets go of it
                        _skip(db, user_id, row, "ALREADY_IN_TARGET", target_id, leaving, target=target["name"])
                        summary["skipped"] += 1
                    else:
                        to_add.append(row)
            expected_snapshot = remote_snapshot
            if to_add:
                result = client.request("POST", f"/playlists/{target['spotify_id']}/items",
                                        {"uris": [f"spotify:track:{r['track_id']}" for r in to_add]})
                expected_snapshot = result.get("snapshot_id") or remote_snapshot
                current |= {r["track_id"] for r in to_add}
                added |= {r["track_id"] for r in to_add}
                summary["applied"] += len(to_add)
            _mark_applied(database, to_add + twins, leaving)
    _remove_from_sources(database, client, user_id, playlists, present, unlanded, {r["id"] for r in todo.rejects}, summary)
    return summary


def _read_sources(client: SpotifyClient, playlists: dict, rows: list[sqlite3.Row]) -> set[tuple[str, int]]:
    """The (track, source) pairs that are still there on Spotify: one read per playlist, batched checks for Liked Songs."""
    wanted: dict[int, set[str]] = defaultdict(set)
    for row in rows:
        wanted[row["source_playlist_id"]].add(row["track_id"])
    present: set[tuple[str, int]] = set()
    for source_id, track_ids in wanted.items():
        present |= {(t, source_id) for t in track_ids & _in_source(client, playlists[source_id], sorted(track_ids))}
    return present


def _mark_applied(database: Database, rows: list[sqlite3.Row], leaving: set[tuple[str, int]]) -> None:
    if not rows:
        return
    with database.session() as db:
        stamp = now()
        for row in rows:
            decision_events.record(db, row, "applied", "apply")
        db.executemany("UPDATE proposals SET status='applied', applied_at=?, updated_at=?, apply_note=NULL, removal=? WHERE id=?",
                       [(stamp, stamp, "queued" if _place(r) in leaving else None, r["id"]) for r in rows])


def _remove_from_sources(database: Database, client: SpotifyClient, user_id: str, playlists: dict,
                         present: set[tuple[str, int]], unlanded: set[tuple[str, int]], planned: set[int], summary: dict) -> None:
    with database.session() as db:
        rows = db.execute("SELECT * FROM proposals WHERE spotify_user_id=? AND removal='queued' ORDER BY id", (user_id,)).fetchall()
    by_source: dict[int, dict[str, list[sqlite3.Row]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        if row["status"] == "rejected" and row["id"] not in planned:
            continue  # rejected while this apply was running: its source was never read, so the next apply takes it
        if row["status"] == "rejected" and _place(row) in unlanded:
            continue  # stays queued, and in the preview, until the user sorts out the approval
        by_source[row["source_playlist_id"]][row["track_id"]].append(row)
    for source_id, tracks in by_source.items():
        source = playlists[source_id]
        gone = [r for t, group in tracks.items() if (t, source_id) not in present for r in group]
        _settle_removals(database, user_id, gone, "skipped", "REMOVED_FROM_SOURCE")
        if not prefs.editable_source(source):
            _settle_removals(database, user_id, [r for g in tracks.values() for r in g if r not in gone], "skipped", "NOT_OWNED")
            continue
        ids = [t for t in tracks if (t, source_id) in present]
        size = LIBRARY_BATCH if source["kind"] == "liked" else BATCH
        for start in range(0, len(ids), size):
            chunk = ids[start:start + size]
            uris = [f"spotify:track:{t}" for t in chunk]
            group = [r for t in chunk for r in tracks[t]]
            try:
                if source["kind"] == "liked":
                    client.request("DELETE", f"/me/library?uris={','.join(uris)}")
                else:
                    client.request("DELETE", f"/playlists/{source['spotify_id']}/items", {"items": [{"uri": u} for u in uris]})
            except SpotifyError as error:
                final = error.upstream in (400, 403, 404)  # asking again would get the same answer
                _settle_removals(database, user_id, group, "skipped" if final else "queued", "REMOTE_ERROR", status=error.status)
                summary["conflicts"] += 1
                if not final:
                    summary["removals_waiting"] += len(ids) - start
                    break
                continue
            _settle_removals(database, user_id, group, "done")
            summary["removed_from_source"] += len(chunk)


def _settle_removals(database: Database, user_id: str, rows: list[sqlite3.Row], state: str, conflict: str | None = None,
                     **detail) -> None:
    if not rows:
        return
    with database.session() as db:
        stamp = now()
        db.executemany("UPDATE proposals SET removal=?, updated_at=? WHERE id=?", [(state, stamp, r["id"]) for r in rows])
        for row in rows:
            if row["status"] == "rejected" and state != "queued":
                decision_events.record(db, row, "rejected", "apply", removal=state, note=conflict)
        for row in rows if conflict else []:
            _log(db, user_id, row["id"], row["source_playlist_id"], row["track_id"], conflict,
                 "RETRY" if state == "queued" else "SKIPPED", action="remove", **detail)
        if conflict in (None, "REMOVED_FROM_SOURCE"):
            # Spotify confirmed the track is out of this source, so nothing is left to choose from there. The mirror
            # says so now instead of at the next sync, which re-reads the playlist anyway: its snapshot changed.
            places = list({(r["source_playlist_id"], r["track_id"]) for r in rows})
            db.executemany("DELETE FROM playlist_items WHERE playlist_id=? AND track_id=?", places)
            db.executemany("DELETE FROM proposals WHERE source_playlist_id=? AND track_id=? AND status IN ('pending', 'ignored')", places)
