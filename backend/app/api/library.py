"""Library API: overview, playlists and roles, sync, proposals, apply, tracks browser, vocabulary."""
from __future__ import annotations

import json
from typing import Literal

import numpy as np
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from pydantic import BaseModel

from .. import apply as apply_mod
from .. import prefs
from .. import proposals as proposals_mod
from .. import sync as sync_mod
from ..db import now
from ..matching import EMBEDDING_MODEL
from .deps import active_user_id, client_of, db_of

router = APIRouter(prefix="/api")


class PlaylistPatch(BaseModel):
    role: Literal["target", "intake", "archive"] | None = None
    remove_after_move: bool | None = None
    profile_override: dict | None = None
    origin: Literal["mine", "spotify", "others"] | None = None


class ProposalPatch(BaseModel):
    status: Literal["pending", "approved", "rejected"] | None = None
    target_playlist_id: int | None = None
    keep_in_source: bool | None = None  # explicit null clears the override (D042)


class ApplyDefault(BaseModel):
    move: bool


class VocabularyItem(BaseModel):
    tag_name: str
    category: str = "custom"
    prompt: str | None = None
    enabled: bool = True


def _track_row(row) -> dict:
    data = dict(row)
    if isinstance(data.get("artists_json"), str):  # keep the display string in "artists"
        data["artist_list"] = json.loads(data.pop("artists_json") or "[]")
    for key in ("artists_json", "genres_json", "moods_json", "match_reasons", "alternatives", "tags_json", "target_ids_json"):
        if key in data and isinstance(data[key], str):
            data[key.removesuffix("_json")] = json.loads(data.pop(key) or "null")
    if "has_snippet" in data:
        data["has_snippet"] = bool(data["has_snippet"])
    return data


@router.get("/overview")
def overview(request: Request) -> dict:
    uid = active_user_id(request)
    with db_of(request).session() as db:
        last = db.execute("SELECT * FROM sync_runs WHERE spotify_user_id=? ORDER BY started_at DESC LIMIT 1", (uid,)).fetchone()
        queue = {r[0]: r[1] for r in db.execute("SELECT status, COUNT(*) FROM audio_analysis_runs GROUP BY status")}
        counts = {r[0]: r[1] for r in db.execute(
            "SELECT status, COUNT(*) FROM proposals WHERE spotify_user_id=? GROUP BY status", (uid,))}
        tracks = db.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
    return {"last_sync": dict(last) if last else None, "audio_queue": queue, "proposals": counts, "tracks": tracks}


@router.get("/playlists")
def playlists(request: Request) -> dict:
    uid = active_user_id(request)
    with db_of(request).session() as db:
        rows = db.execute(
            """SELECT p.id, p.spotify_id, p.kind, p.name, p.owner_id, p.owner_name, p.is_owned, p.collaborative, p.role, p.role_source,
                      p.origin, p.origin_source, p.contributors, p.image_url,
                      p.remove_after_move, p.profile_override, p.item_total, p.removed_remotely_at,
                      (SELECT COUNT(*) FROM proposals q WHERE q.source_playlist_id=p.id AND q.status='pending') AS pending,
                      (SELECT COUNT(*) FROM proposals q WHERE q.target_playlist_id=p.id AND q.status IN ('pending','approved')) AS incoming
               FROM playlists p WHERE p.spotify_user_id=? ORDER BY p.role, p.kind DESC, p.name COLLATE NOCASE""",
            (uid,)).fetchall()
        user = db.execute("SELECT display_name FROM spotify_users WHERE spotify_id=?", (uid,)).fetchone()
        user_name = (user["display_name"] if user else None) or uid
        names = {r[0]: r[1] for r in db.execute("SELECT spotify_id, display_name FROM spotify_profiles WHERE display_name IS NOT NULL")}
        names.update({uid: user_name, "spotify": "Spotify"})
        adders: dict[int, list[str]] = {}  # people who added tracks, most active first
        for r in db.execute(
                """SELECT i.playlist_id, i.added_by FROM playlist_items i JOIN playlists p ON p.id = i.playlist_id
                   WHERE p.spotify_user_id=? AND i.added_by != '' GROUP BY i.playlist_id, i.added_by
                   ORDER BY i.playlist_id, COUNT(*) DESC""", (uid,)):
            adders.setdefault(r[0], []).append(r[1])
    out = []
    for r in rows:
        owner = user_name if r["is_owned"] or r["kind"] == "liked" else (names.get(r["owner_id"]) or r["owner_name"] or r["owner_id"])
        # The people behind it, named as Spotify names them: the owner first, then everyone else who added tracks.
        people = [owner] + [names.get(i) or i for i in adders.get(r["id"], []) if i != r["owner_id"] and not (r["is_owned"] and i == uid)]
        out.append({**{k: v for k, v in dict(r).items() if k != "owner_id"},
                    "profile_override": json.loads(r["profile_override"] or "null"),
                    "owner": owner, "authors": list(dict.fromkeys(people)),
                    "made_for_you": bool(sync_mod.MADE_FOR_YOU_ONLY.match((r["name"] or "").strip()))})
    return {"user_name": user_name, "playlists": out}


@router.patch("/playlists/{playlist_id}")
def patch_playlist(playlist_id: int, body: PlaylistPatch, request: Request, background: BackgroundTasks) -> dict:
    uid = active_user_id(request)
    with db_of(request).session() as db:
        row = db.execute("SELECT * FROM playlists WHERE id=? AND spotify_user_id=?", (playlist_id, uid)).fetchone()
        if not row:
            raise HTTPException(404, "Playlist not found")
        if body.role:
            if body.role == "target" and row["kind"] == "liked":
                raise HTTPException(422, "Liked Songs cannot be a Target")
            db.execute("UPDATE playlists SET role=?, role_source='manual', updated_at=? WHERE id=?", (body.role, now(), playlist_id))
        if body.origin:
            if row["kind"] == "liked" and body.origin != "mine":
                raise HTTPException(422, "Liked Songs is always yours")
            db.execute("UPDATE playlists SET origin=?, origin_source='manual', updated_at=? WHERE id=?", (body.origin, now(), playlist_id))
            sync_mod.classify(db, playlist_id)  # an automatic role follows: made for you / others never become Targets
        if body.remove_after_move is not None:
            if body.remove_after_move and not (row["is_owned"] or row["kind"] == "liked"):
                raise HTTPException(422, "Other people's playlists are never modified (D017)")
            db.execute("UPDATE playlists SET remove_after_move=?, updated_at=? WHERE id=?",
                       (int(body.remove_after_move), now(), playlist_id))
        if body.profile_override is not None:
            db.execute("UPDATE playlists SET profile_override=?, updated_at=? WHERE id=?",
                       (json.dumps(body.profile_override) if body.profile_override else None, now(), playlist_id))
    # Ranking a real library takes seconds: answer now, rank after the response (and one pass at a time).
    background.add_task(proposals_mod.regenerate_soon, db_of(request), uid)
    return {"ok": True}


@router.post("/sync")
def sync(request: Request) -> dict:
    uid = active_user_id(request)
    database = db_of(request)
    lock = request.app.state.jobs.lock(f"sync:{uid}")
    if not lock.acquire(blocking=False):
        raise HTTPException(409, "A sync is already running")
    try:
        return sync_mod.run_sync(database, client_of(request, uid), uid, "manual",
                                 after=lambda u: proposals_mod.regenerate(database, u))
    finally:
        lock.release()


PROPOSAL_SELECT = """
SELECT q.id, q.track_id, q.source_playlist_id, q.target_playlist_id, q.confidence, q.match_reasons, q.alternatives,
       q.status, q.created_at, q.decided_at, q.applied_at, q.apply_note, q.keep_in_source,
       t.title, t.artists, t.album_name, t.album_artwork_url, t.duration_ms, t.release_date,
       t.ytdlp_video_id IS NOT NULL AS has_snippet,
       f.bpm, f.camelot_key, f.musical_key, f.scale, f.loudness_lufs, f.danceability, f.instrumentalness,
       r.status AS analysis_status,
       (SELECT json_group_array(json_object('tag', tag_name, 'confidence', confidence, 'category', category))
          FROM (SELECT tag_name, category, MAX(confidence) confidence FROM track_tags g WHERE g.track_id = q.track_id
                GROUP BY tag_name ORDER BY confidence DESC LIMIT 8)) AS tags_json
FROM proposals q JOIN tracks t ON t.id = q.track_id
LEFT JOIN track_audio_features f ON f.track_id = q.track_id
LEFT JOIN audio_analysis_runs r ON r.track_id = q.track_id
"""


PROPOSAL_SORTS = {"confidence": ("q.confidence", "desc"), "title": ("t.title COLLATE NOCASE", "asc"),
                  "artists": ("t.artists COLLATE NOCASE", "asc"), "bpm": ("f.bpm", "asc"), "camelot": ("f.camelot_key", "asc"),
                  "added": ("q.created_at", "desc"),
                  "target": ("(SELECT name FROM playlists WHERE id=q.target_playlist_id) COLLATE NOCASE", "asc")}


@router.get("/proposals")
def list_proposals(request: Request, status: str = "pending", source: int | None = None, q: str = "",
                   target: int | None = None, min_confidence: int | None = Query(None, ge=0, le=100),
                   sort: str = "confidence", dir: str | None = None, limit: int = Query(200, le=1000),
                   recent: str = Query("", max_length=4000)) -> dict:
    uid = active_user_id(request)
    where, params = ["q.spotify_user_id=?"], [uid]
    if status != "all":
        where.append("q.status IN ({})".format(",".join("?" * len(status.split(",")))))
        params += status.split(",")
    if source is not None:
        where.append("q.source_playlist_id=?")
        params.append(source)
    if q:
        where.append("(t.title LIKE ? OR t.artists LIKE ? OR t.album_name LIKE ?)")
        params += [f"%{q}%"] * 3
    if target is not None:
        where.append("q.target_playlist_id=?")
        params.append(target)
    if min_confidence is not None:
        where.append("q.confidence >= ?")
        params.append(min_confidence)
    expr, default = PROPOSAL_SORTS.get(sort, PROPOSAL_SORTS["confidence"])
    direction = "DESC" if (dir or default) == "desc" else "ASC"
    if sort == "shuffle":
        # Shuffle (#11): a weighted draw, not a plain shuffle. A strong match still tends to come up early,
        # but the order differs every time, so the pool is explored rather than replayed.
        expr, direction = "q.confidence * (0.4 + 0.6 * (abs(random()) / 9223372036854775807.0))", "DESC"
    # Tracks the deck just showed go behind everything else (never dropped: a small pool must still be reachable).
    shown = [t for t in recent.split(",") if t][:200]
    lead = f"CASE WHEN q.track_id IN ({','.join('?' * len(shown))}) THEN 1 ELSE 0 END, " if shown else ""
    clause = " WHERE " + " AND ".join(where)
    sql = PROPOSAL_SELECT + clause + f" ORDER BY {lead}{expr} {direction} NULLS LAST, q.id LIMIT ?"
    with db_of(request).session() as db:
        total = db.execute("SELECT COUNT(DISTINCT q.track_id) FROM proposals q JOIN tracks t ON t.id = q.track_id" + clause,
                           params).fetchone()[0]
        rows = db.execute(sql, (*params, *shown, limit)).fetchall()
        # One card per track (D042): a track waiting in several Inboxes shows once, naming them all.
        seen: set[str] = set()
        cards = []
        for r in rows:
            if r["track_id"] not in seen:
                seen.add(r["track_id"])
                cards.append(_track_row(r))
        siblings = _sources(db, uid, [c["track_id"] for c in cards], [c["status"] for c in cards], preferred_source_id=source)
    for card in cards:
        card["sources"] = siblings.get(card["track_id"], [])
    return {"total": total, "proposals": cards}


def _sources(db, uid: str, track_ids: list[str], statuses: list[str], preferred_source_id: int | None = None) -> dict[str, list[dict]]:
    """Every open proposal for these tracks, with whether applying it moves the track out of its Inbox."""
    out: dict[str, list[dict]] = {}
    if not track_ids:
        return out
    wanted = sorted(set(statuses) - {"applied"}) or ["pending"]
    for start in range(0, len(track_ids), 500):
        chunk = track_ids[start:start + 500]
        rows = db.execute(
            f"""SELECT q.id, q.track_id, q.keep_in_source, p.id AS playlist_id, p.name, p.kind, p.is_owned, p.remove_after_move
                FROM proposals q JOIN playlists p ON p.id = q.source_playlist_id
                WHERE q.spotify_user_id=? AND q.track_id IN ({",".join("?" * len(chunk))})
                  AND q.status IN ({",".join("?" * len(wanted))})
                ORDER BY CASE WHEN p.id=? THEN 0 ELSE 1 END, q.id""",
            (uid, *chunk, *wanted, preferred_source_id if preferred_source_id is not None else -1)).fetchall()
        for r in rows:
            out.setdefault(r["track_id"], []).append({
                "proposal_id": r["id"], "playlist_id": r["playlist_id"],
                "name": "Liked Songs" if r["kind"] == "liked" else r["name"],
                "editable": prefs.editable_source(r), "moves": prefs.moves(r["keep_in_source"], r),
                "keep_in_source": None if r["keep_in_source"] is None else bool(r["keep_in_source"])})
    return out


@router.patch("/proposals/{proposal_id}")
def patch_proposal(proposal_id: int, body: ProposalPatch, request: Request) -> dict:
    uid = active_user_id(request)
    with db_of(request).session() as db:
        row = db.execute("SELECT * FROM proposals WHERE id=? AND spotify_user_id=?", (proposal_id, uid)).fetchone()
        if not row:
            raise HTTPException(404, "Proposal not found")
        if row["status"] == "applied":
            raise HTTPException(409, "Proposal already applied on Spotify")
        target = body.target_playlist_id if body.target_playlist_id is not None else row["target_playlist_id"]
        if body.target_playlist_id is not None:
            ok = db.execute("SELECT 1 FROM playlists WHERE id=? AND spotify_user_id=? AND role='target'", (target, uid)).fetchone()
            if not ok:
                raise HTTPException(422, "The destination must be a Target playlist")
            db.execute("UPDATE proposals SET target_playlist_id=?, updated_at=? WHERE id=?", (target, now(), proposal_id))
        # The same track in other Inboxes follows the decision (D042): one card, one choice.
        twins = [r["id"] for r in db.execute(
            "SELECT id FROM proposals WHERE spotify_user_id=? AND track_id=? AND status != 'applied'", (uid, row["track_id"]))]
        marks = ",".join("?" * len(twins))
        if body.target_playlist_id is not None:
            db.execute(f"UPDATE proposals SET target_playlist_id=?, updated_at=? WHERE id IN ({marks})", (target, now(), *twins))
        if "keep_in_source" in body.model_fields_set:
            keep = None if body.keep_in_source is None else int(body.keep_in_source)
            db.execute(f"UPDATE proposals SET keep_in_source=?, updated_at=? WHERE id IN ({marks})", (keep, now(), *twins))
        if body.status:
            if body.status == "approved" and not target:
                raise HTTPException(422, "Pick a Target playlist before approving")
            db.execute(f"UPDATE proposals SET status=?, decided_at=?, updated_at=? WHERE id IN ({marks})",
                       (body.status, now() if body.status != "pending" else None, now(), *twins))
            if body.status == "pending":
                db.execute("DELETE FROM decisions WHERE spotify_user_id=? AND track_id=? AND target_playlist_id=?",
                           (uid, row["track_id"], target))
            elif target:
                db.execute(
                    """INSERT INTO decisions(spotify_user_id, track_id, target_playlist_id, decision, decided_at) VALUES (?, ?, ?, ?, ?)
                       ON CONFLICT(spotify_user_id, track_id, target_playlist_id) DO UPDATE SET decision=excluded.decision,
                         decided_at=excluded.decided_at""", (uid, row["track_id"], target, body.status, now()))
    return {"ok": True}


@router.get("/proposals/apply/preview")
def apply_preview(request: Request) -> dict:
    """Approved tracks by Target, one entry per track with every Inbox it leaves or stays in."""
    uid = active_user_id(request)
    with db_of(request).session() as db:
        rows = db.execute(
            """SELECT q.id, q.track_id, q.target_playlist_id AS target_id, t.name AS target, tr.title, tr.artists
               FROM proposals q JOIN playlists t ON t.id=q.target_playlist_id JOIN tracks tr ON tr.id=q.track_id
               WHERE q.spotify_user_id=? AND q.status='approved' ORDER BY t.name, q.id""", (uid,)).fetchall()
        sources = _sources(db, uid, list({r["track_id"] for r in rows}), ["approved"])
    groups: dict[int, dict] = {}
    seen: set[tuple] = set()
    for r in rows:
        if (r["target_id"], r["track_id"]) in seen:
            continue
        seen.add((r["target_id"], r["track_id"]))
        group = groups.setdefault(r["target_id"], {"target_id": r["target_id"], "target": r["target"], "items": []})
        group["items"].append({"proposal_id": r["id"], "track_id": r["track_id"], "title": r["title"], "artists": r["artists"],
                               "sources": sources.get(r["track_id"], [])})
    out = []
    for g in groups.values():
        g["tracks"] = len(g["items"])
        g["removals"] = sum(1 for i in g["items"] if any(s["moves"] for s in i["sources"]))
        out.append(g)
    return {"groups": out, "total": sum(g["tracks"] for g in out)}


@router.get("/preferences")
def preferences(request: Request) -> dict:
    active_user_id(request)
    with db_of(request).session() as db:
        return {"move_by_default": prefs.move_by_default(db)}


@router.put("/preferences/apply")
def set_apply_default(body: ApplyDefault, request: Request) -> dict:
    """Move or copy for every Inbox Stub can edit, now and for the ones a sync finds later (D042).
    A playlist's own switch and a track's override still change it afterwards."""
    uid = active_user_id(request)
    with db_of(request).session() as db:
        prefs.put(db, prefs.MOVE_BY_DEFAULT, "1" if body.move else "0")
        changed = db.execute("""UPDATE playlists SET remove_after_move=?, updated_at=? WHERE spotify_user_id=? AND role='intake'
                                AND (is_owned=1 OR kind='liked')""", (int(body.move), now(), uid)).rowcount
    return {"move_by_default": body.move, "playlists": changed}


@router.post("/proposals/apply")
def apply(request: Request) -> dict:
    uid = active_user_id(request)
    lock = request.app.state.jobs.lock(f"apply:{uid}")
    if not lock.acquire(blocking=False):
        raise HTTPException(409, "An apply is already running")
    try:
        return apply_mod.apply_approved(db_of(request), client_of(request, uid), uid)
    finally:
        lock.release()


@router.get("/conflicts")
def conflicts(request: Request, limit: int = 100) -> dict:
    uid = active_user_id(request)
    with db_of(request).session() as db:
        rows = db.execute("""SELECT c.*, t.title, t.artists, p.name AS playlist_name FROM sync_conflicts_log c
                             LEFT JOIN tracks t ON t.id = c.track_id LEFT JOIN playlists p ON p.id = c.playlist_id
                             WHERE c.spotify_user_id=? ORDER BY c.id DESC LIMIT ?""", (uid, limit)).fetchall()
    return {"conflicts": [{**dict(r), "detail": json.loads(r["detail"])} for r in rows]}


SORTS = {"title": ("t.title COLLATE NOCASE", "asc"), "artists": ("t.artists COLLATE NOCASE", "asc"), "bpm": ("f.bpm", "asc"),
         "camelot": ("f.camelot_key", "asc"), "added": ("t.created_at", "desc"), "loudness": ("f.loudness_lufs", "asc"),
         "duration": ("t.duration_ms", "asc"), "analysis": ("r.status", "asc")}


@router.get("/tracks")
def tracks(request: Request, q: str = "", bpm_min: float | None = None, bpm_max: float | None = None,
           camelot: str | None = None, tag: str | None = None, role: str | None = None, playlist: int | None = None,
           analysis: str | None = None, sort: str = "title", dir: str | None = None,
           limit: int = Query(100, le=500), offset: int = 0) -> dict:
    uid = active_user_id(request)
    where = ["EXISTS (SELECT 1 FROM playlist_items i JOIN playlists p ON p.id=i.playlist_id WHERE i.track_id=t.id AND p.spotify_user_id=?"
             + (" AND p.role=?" if role else "") + (" AND p.id=?" if playlist else "") + ")"]
    params: list = [uid] + ([role] if role else []) + ([playlist] if playlist else [])
    if q:
        where.append("(t.title LIKE ? OR t.artists LIKE ? OR t.album_name LIKE ?)")
        params += [f"%{q}%"] * 3
    if bpm_min is not None:
        where.append("f.bpm >= ?")
        params.append(bpm_min)
    if bpm_max is not None:
        where.append("f.bpm <= ?")
        params.append(bpm_max)
    if camelot:
        keys = camelot.split(",")
        where.append("f.camelot_key IN ({})".format(",".join("?" * len(keys))))
        params += keys
    if tag:
        where.append("EXISTS (SELECT 1 FROM track_tags g WHERE g.track_id=t.id AND g.tag_name=?)")
        params.append(tag)
    if analysis:
        where.append("COALESCE(r.status, 'none') = ?")
        params.append(analysis)
    base = """FROM tracks t LEFT JOIN track_audio_features f ON f.track_id=t.id LEFT JOIN audio_analysis_runs r ON r.track_id=t.id
              WHERE """ + " AND ".join(where)
    expr, default = SORTS.get(sort, SORTS["title"])
    order = f"{expr} {'DESC' if (dir or default) == 'desc' else 'ASC'}"
    with db_of(request).session() as db:
        total = db.execute("SELECT COUNT(*) " + base, params).fetchone()[0]
        rows = db.execute(
            """SELECT t.id, t.title, t.artists, t.album_name, t.album_artwork_url, t.duration_ms, t.release_date,
                      f.bpm, f.camelot_key, f.loudness_lufs, f.danceability, f.instrumentalness, r.status AS analysis_status,
                      t.ytdlp_video_id IS NOT NULL AS has_snippet,
                      (SELECT group_concat(p.name, ' · ') FROM playlist_items i JOIN playlists p ON p.id=i.playlist_id
                        WHERE i.track_id=t.id AND p.spotify_user_id=?) AS playlists,
                      (SELECT json_group_array(p.id) FROM playlist_items i JOIN playlists p ON p.id=i.playlist_id
                        WHERE i.track_id=t.id AND p.spotify_user_id=? AND p.role='target') AS target_ids_json,
                      (SELECT json_group_array(tag_name) FROM (SELECT tag_name FROM track_tags g WHERE g.track_id=t.id
                        GROUP BY tag_name ORDER BY MAX(confidence) DESC LIMIT 5)) AS tags_json """
            + base + f" ORDER BY {order} NULLS LAST, t.id LIMIT ? OFFSET ?", (uid, uid, *params, limit, offset)).fetchall()
    return {"total": total, "tracks": [_track_row(r) for r in rows]}


@router.get("/tracks/{track_id}")
def track_detail(track_id: str, request: Request) -> dict:
    uid = active_user_id(request)
    with db_of(request).session() as db:
        track = db.execute(
            """SELECT t.*, f.bpm, f.bpm_confidence, f.camelot_key, f.musical_key, f.scale, f.key_strength, f.loudness_lufs,
                      f.loudness_range_lra, f.danceability, f.instrumentalness, f.genres_json, f.moods_json, f.source_video_id,
                      f.source_title, f.analyzed_at, f.source_mode,
                      r.id AS analysis_run_id, r.status AS analysis_status, r.error_message AS analysis_error, r.next_attempt_at,
                      m.video_id AS manual_video_id, m.title AS manual_video_title, m.selected_at AS manual_selected_at
               FROM tracks t LEFT JOIN track_audio_features f ON f.track_id=t.id LEFT JOIN audio_analysis_runs r ON r.track_id=t.id
               LEFT JOIN track_manual_audio_sources m ON m.track_id=t.id
               WHERE t.id=?""", (track_id,)).fetchone()
        if not track:
            raise HTTPException(404, "Track not found")
        tags = [dict(r) for r in db.execute(
            "SELECT tag_name, category, confidence, model_source FROM track_tags WHERE track_id=? ORDER BY confidence DESC", (track_id,))]
        playlists = [dict(r) for r in db.execute(
            """SELECT DISTINCT p.id, p.name, p.role FROM playlist_items i JOIN playlists p ON p.id=i.playlist_id
               WHERE i.track_id=? AND p.spotify_user_id=?""", (track_id, uid))]
        similar = _similar(db, track_id, uid)
    return {"track": _track_row(track), "tags": tags, "playlists": playlists, "similar": similar}


def _similar(db, track_id: str, uid: str, k: int = 8) -> list[dict]:
    me = db.execute("SELECT embedding FROM track_embeddings WHERE track_id=? AND model_name=?", (track_id, EMBEDDING_MODEL)).fetchone()
    if not me:
        return []
    rows = db.execute(
        """SELECT e.track_id, e.embedding, t.title, t.artists FROM track_embeddings e JOIN tracks t ON t.id=e.track_id
           WHERE e.model_name=? AND e.track_id != ?""", (EMBEDDING_MODEL, track_id)).fetchall()
    if not rows:
        return []
    query = np.frombuffer(me[0], dtype="<f4")
    matrix = np.vstack([np.frombuffer(r["embedding"], dtype="<f4") for r in rows])
    sims = matrix @ query
    top = np.argsort(-sims)[:k]
    return [{"id": rows[i]["track_id"], "title": rows[i]["title"], "artists": rows[i]["artists"], "similarity": round(float(sims[i]), 3)}
            for i in top]


@router.get("/vocabulary")
def vocabulary(request: Request) -> dict:
    with db_of(request).session() as db:
        rows = db.execute("SELECT * FROM tag_vocabulary ORDER BY category, tag_name").fetchall()
    return {"tags": [dict(r) for r in rows]}


@router.put("/vocabulary")
def upsert_vocabulary(item: VocabularyItem, request: Request) -> dict:
    name = item.tag_name.strip().lower().replace(" ", "-")
    if not name:
        raise HTTPException(422, "Tag name is required")
    with db_of(request).session() as db:
        db.execute(
            """INSERT INTO tag_vocabulary(tag_name, category, prompt, enabled, source) VALUES (?, ?, ?, ?, 'user')
               ON CONFLICT(tag_name) DO UPDATE SET category=excluded.category, prompt=excluded.prompt, enabled=excluded.enabled""",
            (name, item.category, item.prompt or name.replace("-", " "), int(item.enabled)))
    return {"ok": True, "tag_name": name}


@router.get("/jobs")
def jobs(request: Request) -> dict:
    uid = active_user_id(request)
    with db_of(request).session() as db:
        syncs = [dict(r) for r in db.execute("SELECT * FROM sync_runs WHERE spotify_user_id=? ORDER BY started_at DESC LIMIT 50", (uid,))]
        audio = [dict(r) for r in db.execute(
            """SELECT r.track_id, r.status, r.attempts, r.matched_video_id, r.inference_time_ms, r.peak_rss_mb, r.error_message,
                      r.updated_at, t.title, t.artists FROM audio_analysis_runs r JOIN tracks t ON t.id=r.track_id
               WHERE r.status != 'queued' ORDER BY r.updated_at DESC LIMIT 200""")]
    return {"syncs": syncs, "audio": audio, "scheduler": request.app.state.jobs.describe()}


@router.get("/targets")
def targets(request: Request) -> dict:
    """Target profiles summarised for the board's coherence indicators (D023)."""
    from ..matching import Engine

    uid = active_user_id(request)
    with db_of(request).session() as db:
        engine = Engine.load(db, uid)
        info = {r[0]: (r[1], r[2]) for r in db.execute("SELECT id, item_total, image_url FROM playlists WHERE spotify_user_id=?", (uid,))}
    out = []
    for p in sorted(engine.targets, key=lambda p: p.name.lower()):
        out.append({
            "id": p.playlist_id, "name": p.name, "tracks": info.get(p.playlist_id, (len(p.members),))[0],
            "image_url": info.get(p.playlist_id, (0, None))[1],
            "bpm_band": [round(p.bpm_band[0]), round(p.bpm_band[2])] if p.bpm_band else None,
            "keys": [k for k, _ in p.camelot.most_common(3)],
            "tags": [k for k, _ in sorted(p.tags.items(), key=lambda kv: -kv[1])[:4]],
            "analyzed": sum(1 for m in p.members if engine.tracks.get(m) and engine.tracks[m].embedding is not None),
        })
    return {"targets": out}
