"""Library API: overview, playlists and roles, sync, tracks browser, vocabulary."""
from __future__ import annotations

import json
import re
from typing import Annotated, Literal

import numpy as np
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from pydantic import BaseModel

from .. import prefs, reviews, taxonomy
from .. import proposals as proposals_mod
from .. import sync as sync_mod
from ..db import now
from ..matching import EMBEDDING_MODEL
from ..track_query import ADDED_AT, BASE, CURATION, TrackQuery, order_by
from . import contract
from .deps import active_user_id, client_of, db_of

router = APIRouter(prefix="/api")


class PlaylistPatch(BaseModel):
    role: Literal["target", "intake", "archive"] | None = None
    remove_after_move: bool | None = None
    profile_override: dict | None = None
    origin: Literal["mine", "spotify", "others"] | None = None
    # Only Undo sends these, to hand a role or a credit back to what it was: "auto" lets later syncs decide again.
    role_source: Literal["auto", "manual"] | None = None
    origin_source: Literal["auto", "manual"] | None = None


class VocabularyItem(BaseModel):
    tag_name: str
    category: str = "custom"
    prompt: str | None = None
    enabled: bool = True


# The ids Spotify generates for an account. Old usernames are ids too, but read as names.
OPAQUE_ID = re.compile(r"31[a-z0-9]{26}|[a-z0-9]{25}")


def credited(people: list[tuple[str | None, str | None]]) -> list[str]:
    """Names for (id, name) pairs. Somebody Spotify gives no name for is counted, never shown as an opaque id."""
    names, unnamed = [], {}
    for person, name in people:
        label = name or person
        if not label:
            continue
        if label == person and OPAQUE_ID.fullmatch(person):
            unnamed.setdefault(person, len(names))  # where the first of them would have stood
        else:
            names.append(label)
    names = list(dict.fromkeys(names))
    if unnamed:
        count = len(unnamed)
        names.insert(min(unnamed.values()), "Unnamed user" if count == 1 else f"{count} unnamed users")
    return names


def track_row(row) -> dict:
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
            "SELECT status, COUNT(*) FROM proposals WHERE spotify_user_id=? AND kind='intake' GROUP BY status", (uid,))}
        tracks = db.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
    return {"last_sync": dict(last) if last else None, "audio_queue": queue, "proposals": counts, "tracks": tracks}


@router.get("/playlists", response_model=contract.Playlists, response_model_exclude_unset=True)
def playlists(request: Request) -> dict:
    uid = active_user_id(request)
    with db_of(request).session() as db:
        rows = db.execute(
            """SELECT p.id, p.spotify_id, p.kind, p.name, p.owner_id, p.owner_name, p.is_owned, p.collaborative, p.role, p.role_source,
                      p.origin, p.origin_source, p.contributors, p.image_url,
                      p.remove_after_move, p.profile_override, p.item_total, p.removed_remotely_at,
                      (SELECT COUNT(DISTINCT q.track_id) FROM proposals q WHERE q.source_playlist_id=p.id AND q.status='pending') AS pending,
                      (SELECT COUNT(*) FROM proposals q WHERE q.source_playlist_id=p.id AND q.status='pending') AS pending_cards,
                      (SELECT COUNT(*) FROM proposals q WHERE q.target_playlist_id=p.id AND (q.status='approved' OR (q.status='pending' AND q.kind='intake'))) AS incoming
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
        me = r["is_owned"] or r["kind"] == "liked"
        owner = (uid, user_name) if me else (r["owner_id"], names.get(r["owner_id"]) or r["owner_name"])
        # The people behind it, named as Spotify names them: the owner first, then everyone else who added tracks.
        authors = credited([owner] + [(i, names.get(i)) for i in adders.get(r["id"], []) if i != r["owner_id"] and not (r["is_owned"] and i == uid)])
        out.append({**{k: v for k, v in dict(r).items() if k != "owner_id"},
                    "profile_override": json.loads(r["profile_override"] or "null"),
                    "owner": next(iter(credited([owner])), None), "authors": authors,
                    "made_for_you": bool(sync_mod.MADE_FOR_YOU_ONLY.match((r["name"] or "").strip()))})
    return {"user_name": user_name, "playlists": out}


@router.patch("/playlists/{playlist_id}")
def patch_playlist(playlist_id: int, body: PlaylistPatch, request: Request, background: BackgroundTasks) -> dict:
    uid = active_user_id(request)
    with db_of(request).session() as db:
        row = db.execute("SELECT * FROM playlists WHERE id=? AND spotify_user_id=?", (playlist_id, uid)).fetchone()
        if not row:
            raise HTTPException(404, "Playlist not found")
        if body.role == "target" and row["kind"] == "liked":
            raise HTTPException(422, "Liked Songs cannot be a Target")
        # Leaving the Targets dropped the open questions about their tracks: an Undo that brings one back asks them again.
        ask_again = (body.role_source is not None and body.role == "target" and row["role"] != "target"
                     and prefs.get(db, reviews.SUMMARY, "") != "")
        if body.origin:
            if row["kind"] == "liked" and body.origin != "mine":
                raise HTTPException(422, "Liked Songs is always yours")
            db.execute("UPDATE playlists SET origin=?, origin_source=?, updated_at=? WHERE id=?", (body.origin, body.origin_source or "manual", now(), playlist_id))
            sync_mod.classify(db, playlist_id)  # an automatic role follows: made for you / others never become Targets
        if body.role:  # after the credit, so that a role sent with it is the one that stays
            db.execute("UPDATE playlists SET role=?, role_source=?, updated_at=? WHERE id=?",
                       (body.role, body.role_source or "manual", now(), playlist_id))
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
    if ask_again:
        background.add_task(reviews.refresh, db_of(request), uid)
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


@router.get("/conflicts")
def conflicts(request: Request, limit: int = 100) -> dict:
    uid = active_user_id(request)
    with db_of(request).session() as db:
        rows = db.execute("""SELECT c.*, t.title, t.artists, p.name AS playlist_name FROM sync_conflicts_log c
                             LEFT JOIN tracks t ON t.id = c.track_id LEFT JOIN playlists p ON p.id = c.playlist_id
                             WHERE c.spotify_user_id=? ORDER BY c.id DESC LIMIT ?""", (uid, limit)).fetchall()
    return {"conflicts": [{**dict(r), "detail": json.loads(r["detail"])} for r in rows]}


@router.get("/tracks", response_model=contract.TrackPage, response_model_exclude_unset=True)
def tracks(query: Annotated[TrackQuery, Query()], request: Request) -> dict:
    uid = active_user_id(request)
    where, params = query.where(uid)
    order, order_params = order_by(uid, (query.sort, query.dir), (query.then, query.then_dir))
    with db_of(request).session() as db:
        total = db.execute(f"SELECT COUNT(*) {BASE} {where}", params).fetchone()[0]
        # Order first, describe after: a deep page must not pay for the rows before it.
        page = [r[0] for r in db.execute(f"SELECT t.id {BASE} {where} ORDER BY {order} LIMIT ? OFFSET ?",
                                         (*params, *order_params, query.limit, query.offset))]
        rows = db.execute(
            f"""SELECT t.id, t.title, t.artists, t.album_name, t.album_artwork_url, t.duration_ms, t.release_date, t.recording_year,
                      f.bpm, f.camelot_key, f.loudness_lufs, f.loudness_range_lra, f.danceability, f.instrumentalness, f.analyzed_at,
                      r.status AS analysis_status, t.ytdlp_video_id IS NOT NULL AS has_snippet,
                      {ADDED_AT} AS added_at, {CURATION} AS curation_status,
                      (SELECT group_concat(p.name, ' · ') FROM playlist_items i JOIN playlists p ON p.id=i.playlist_id
                        WHERE i.track_id=t.id AND p.spotify_user_id=?) AS playlists,
                      (SELECT json_group_array(p.id) FROM playlist_items i JOIN playlists p ON p.id=i.playlist_id
                        WHERE i.track_id=t.id AND p.spotify_user_id=? AND p.role='target') AS target_ids_json,
                      (SELECT json_group_array(tag_name) FROM (SELECT tag_name FROM track_tags g WHERE g.track_id=t.id AND g.model_source != 'essentia'
                        GROUP BY tag_name ORDER BY MAX(confidence) DESC LIMIT 5)) AS tags_json
                {BASE} WHERE t.id IN ({','.join('?' * len(page))})""", (uid, uid, uid, uid, *page)).fetchall()
    by_id = {r["id"]: r for r in rows}
    return {"total": total, "tracks": [track_row(by_id[i]) for i in page]}


@router.get("/tracks/{track_id}", response_model=contract.TrackDetail, response_model_exclude_unset=True)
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
    return {"track": track_row(track), "tags": tags, "playlists": playlists, "similar": similar}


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
        taxonomy.register(db, name, item.category, None, "user")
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


@router.get("/targets", response_model=contract.Targets, response_model_exclude_unset=True)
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
