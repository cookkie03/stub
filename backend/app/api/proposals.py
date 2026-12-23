"""Deck API: the proposal queue, decisions, their preferences, and the apply preview (D053)."""
from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from pydantic import BaseModel, Field

from .. import apply as apply_mod
from .. import decision_events, decisions, prefs, reviews, suppression
from .. import proposals as proposals_mod
from ..db import now
from .deps import active_user_id, client_of, db_of
from .library import track_row

router = APIRouter(prefix="/api")


class ProposalPatch(BaseModel):
    status: str | None = Field(None, pattern="^(pending|approved|rejected|confirmed)$")
    target_playlist_id: int | None = None
    keep_in_source: bool | None = None  # explicit null clears the override (D042)
    origin: Literal["deck", "history", "undo", "agent"] = "deck"  # agent: through the MCP server (D060)
    reject_scope: Literal["proposal", "track"] | None = None  # for a rejection; missing follows the default (D055)
    reject_source: Literal["keep", "remove"] | None = None
    revision: int | None = None  # the one on the card; a decision made elsewhere since then is not overwritten (D054)
    op_id: str | None = Field(None, min_length=8, max_length=64)  # sent again with the same id, a decision lands once (D061)


class ApplyDefault(BaseModel):
    move: bool


class RejectDefault(BaseModel):
    scope: Literal["proposal", "track"]
    source: Literal["keep", "remove"]


class ReviewAfter(BaseModel):
    months: Literal[0, 6, 12, 24]


class ChoicesDefault(BaseModel):
    choices: int = Field(ge=1, le=prefs.MAX_CHOICES)


CARD_SELECT = """
SELECT q.id, q.track_id, q.source_playlist_id, q.target_playlist_id, q.choice, q.confidence, q.match_reasons, q.alternatives,
       q.status, q.created_at, q.decided_at, q.applied_at, q.apply_note, q.keep_in_source, q.revision, q.removal, q.reject_scope, q.kind,
       t.title, t.artists, t.album_name, t.album_artwork_url, t.duration_ms, t.release_date,
       t.ytdlp_video_id IS NOT NULL AS has_snippet,
       f.bpm, f.camelot_key, f.musical_key, f.scale, f.loudness_lufs, f.danceability, f.instrumentalness,
       r.status AS analysis_status,
       (SELECT json_group_array(json_object('tag', tag_name, 'confidence', confidence, 'category', category))
          FROM (SELECT tag_name, category, MAX(confidence) confidence FROM track_tags g WHERE g.track_id = q.track_id
                GROUP BY tag_name ORDER BY confidence DESC LIMIT 8)) AS tags_json,
       s.name AS source_name, s.kind AS source_kind, s.is_owned, s.remove_after_move,
       (SELECT json_group_array(json_object('target_playlist_id', d.target_playlist_id, 'status', d.status))
          FROM proposals d WHERE d.spotify_user_id = q.spotify_user_id AND d.track_id = q.track_id
           AND d.source_playlist_id = q.source_playlist_id AND d.id != q.id
           AND d.status != 'ignored') AS siblings
FROM proposals q JOIN tracks t ON t.id = q.track_id JOIN playlists s ON s.id = q.source_playlist_id
LEFT JOIN track_audio_features f ON f.track_id = q.track_id
LEFT JOIN audio_analysis_runs r ON r.track_id = q.track_id
"""

# The Deck's own order: every track's first choice, best first, then the second choices, then the third. The same song
# waiting in two Inboxes comes up twice in a row rather than at two random moments.
DECK_ORDER = "q.choice ASC NULLS LAST, q.confidence DESC, q.track_id"
SORTS = {"confidence": ("q.confidence", "desc"), "title": ("t.title COLLATE NOCASE", "asc"),
         "artists": ("t.artists COLLATE NOCASE", "asc"), "bpm": ("f.bpm", "asc"), "camelot": ("f.camelot_key", "asc"),
         "added": ("q.created_at", "desc"),
         "target": ("(SELECT name FROM playlists WHERE id=q.target_playlist_id) COLLATE NOCASE", "asc")}


def source_of(row, moves: bool | None = None) -> dict:
    """The one Inbox a proposal comes from, and whether applying it takes the track out of there."""
    return {"playlist_id": row["source_playlist_id"],
            "name": "Liked Songs" if row["source_kind"] == "liked" else row["source_name"],
            "editable": prefs.editable_source({"kind": row["source_kind"], "is_owned": row["is_owned"]}),
            "moves": prefs.moves(row["keep_in_source"], {"kind": row["source_kind"], "is_owned": row["is_owned"],
                                 "remove_after_move": row["remove_after_move"]}) if moves is None else moves,
            "keep_in_source": None if row["keep_in_source"] is None else bool(row["keep_in_source"])}


def card(row) -> dict:
    data = track_row(row)
    data["siblings"] = json.loads(data["siblings"])
    data["source"] = source_of(row)
    data["locked"] = decision_events.locked(row["status"], row["removal"])
    for key in ("source_name", "source_kind", "is_owned", "remove_after_move"):
        del data[key]
    return data


def cards(db, ids: list[int]) -> list[dict]:
    """Full cards for these proposals, in this order."""
    rows = {}
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        rows.update({r["id"]: card(r) for r in db.execute(
            CARD_SELECT + f" WHERE q.id IN ({','.join('?' * len(chunk))})", chunk)})
    return [rows[i] for i in ids if i in rows]


@router.get("/proposals")
def list_proposals(request: Request, status: str = "pending", source: int | None = None, q: str = "",
                   kind: Literal["intake", "review"] = "intake", target: int | None = None, min_confidence: int | None = Query(None, ge=0, le=100),
                   sort: str = "deck", dir: str | None = None, limit: int = Query(200, ge=1, le=1000),
                   recent: str = Query("", max_length=4000)) -> dict:
    """One card per (track, source, Target): the same track can show up more than once, each time as its own decision."""
    uid = active_user_id(request)
    where, params = ["q.spotify_user_id=?", "q.kind=?"], [uid, kind]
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
    if sort == "shuffle":
        # Shuffle (#11): a weighted draw, not a plain shuffle. A strong match still tends to come up early,
        # but the order differs every time, so the pool is explored rather than replayed.
        order = "q.choice ASC NULLS LAST, q.confidence * (0.4 + 0.6 * (abs(random()) / 9223372036854775807.0)) DESC"
    elif sort in SORTS:
        expr, default = SORTS[sort]
        order = f"{expr} {'DESC' if (dir or default) == 'desc' else 'ASC'} NULLS LAST, q.choice"
    else:
        order = DECK_ORDER
    # Tracks the deck just showed go behind everything else (never dropped: a small pool must still be reachable).
    shown = [t for t in recent.split(",") if t][:200]
    lead = f"CASE WHEN q.track_id IN ({','.join('?' * len(shown))}) THEN 1 ELSE 0 END, " if shown else ""
    # The page is picked on the queue alone and only then dressed: tags and features for 200 cards, not for all of them.
    base = """FROM proposals q {} LEFT JOIN track_audio_features f ON f.track_id = q.track_id WHERE """.format(
        "JOIN tracks t ON t.id = q.track_id" if q or sort in SORTS else "") + " AND ".join(where)
    with db_of(request).session() as db:
        total = db.execute("SELECT COUNT(*) " + base, params).fetchone()[0]
        ids = [r[0] for r in db.execute(f"SELECT q.id {base} ORDER BY {lead}{order}, q.id LIMIT ?", (*params, *shown, limit))]
        return {"total": total, "proposals": cards(db, ids)}


@router.get("/proposals/{proposal_id}")
def one_proposal(proposal_id: int, request: Request) -> dict:
    """One card in any state, to review it from the history (D054)."""
    uid = active_user_id(request)
    with db_of(request).session() as db:
        if not db.execute("SELECT 1 FROM proposals WHERE id=? AND spotify_user_id=?", (proposal_id, uid)).fetchone():
            raise HTTPException(404, "This proposal is no longer there")
        return {"proposal": cards(db, [proposal_id])[0]}


@router.get("/decisions")
def list_decisions(request: Request, state: Literal["all", "approved", "rejected", "applied"] = "all", q: str = "",
                   source: int | None = None, target: int | None = None, before: int | None = None,
                   limit: int = Query(50, ge=1, le=200)) -> dict:
    """The decision history: one entry per pair with every change it went through (D054)."""
    uid = active_user_id(request)
    with db_of(request).session() as db:
        return decision_events.history(db, uid, state, q, source, target, before, limit)


def _ignored(db, uid: str, proposal_id: int) -> bool:
    return bool(db.execute("""SELECT 1 FROM proposals q JOIN track_suppressions x ON x.spotify_user_id=q.spotify_user_id AND x.track_id=q.track_id
                              WHERE q.id=? AND q.spotify_user_id=?""", (proposal_id, uid)).fetchone())


@router.delete("/tracks/{track_id}/ignore")
def stop_ignoring(track_id: str, request: Request, background: BackgroundTasks) -> dict:
    """Propose the track again, also when the rejection that ignored it is no longer there to be reopened (D055)."""
    uid = active_user_id(request)
    with db_of(request).session() as db:
        db.execute("UPDATE proposals SET reject_scope='proposal' WHERE spotify_user_id=? AND track_id=? AND reject_scope='track'", (uid, track_id))
        suppression.resume(db, uid, track_id)
    background.add_task(proposals_mod.regenerate_soon, db_of(request), uid)
    return {"ok": True}


@router.patch("/proposals/{proposal_id}")
def patch_proposal(proposal_id: int, body: ProposalPatch, request: Request, background: BackgroundTasks) -> dict:
    """Decide one pair. ``proposal_id`` in the answer is the pair that carries it: another one if the Target changed."""
    uid = active_user_id(request)
    keep = body.keep_in_source if "keep_in_source" in body.model_fields_set else decisions.UNSET
    try:
        with db_of(request).session() as db:
            if body.op_id and (landed := decisions.replay(db, uid, proposal_id, body.op_id)):
                return landed
            was_ignored = _ignored(db, uid, proposal_id)
            before = decisions.revisions(db, uid, proposal_id)
            decided = decisions.decide(db, uid, proposal_id, body.status, body.target_playlist_id, keep, body.origin, body.revision,
                                       decisions.Reject(body.reject_scope, body.reject_source),
                                       {"id": body.op_id, "was": before} if body.op_id else None)
            resumed = was_ignored and not _ignored(db, uid, proposal_id)
            revisions = decisions.revisions(db, uid, decided)
            moved = {i: [before[i], r] for i, r in revisions.items() if i in before and before[i] != r}
    except decisions.DecisionError as error:
        raise HTTPException(error.status, error.detail) from error
    if resumed:  # its Inboxes may have changed while it was ignored
        background.add_task(proposals_mod.regenerate_soon, db_of(request), uid)
    return {"ok": True, "proposal_id": decided, "revisions": revisions, "moved": moved}


@router.get("/proposals/apply/preview")
def apply_preview(request: Request) -> dict:
    """What the next apply writes: approved pairs by Target, each with what happens to its Inbox.

    ``approvals`` counts decisions, ``tracks`` what lands: the same song approved from two Inboxes is added once.
    """
    uid = active_user_id(request)
    with db_of(request).session() as db:
        plan = apply_mod.plan(db, uid)
        rows = db.execute(
            """SELECT q.id, q.track_id, q.source_playlist_id, q.target_playlist_id, q.keep_in_source, q.kind, t.name AS target,
                      tr.title, tr.artists, s.name AS source_name, s.kind AS source_kind, s.is_owned, s.remove_after_move,
                      (SELECT COUNT(*) FROM proposals w WHERE w.spotify_user_id=q.spotify_user_id AND w.track_id=q.track_id
                         AND w.source_playlist_id=q.source_playlist_id AND w.status='pending') AS waiting
               FROM proposals q JOIN playlists t ON t.id=q.target_playlist_id JOIN tracks tr ON tr.id=q.track_id
               JOIN playlists s ON s.id=q.source_playlist_id
               WHERE q.spotify_user_id=? AND q.status='approved' ORDER BY t.name, q.id""", (uid,)).fetchall()
        doomed = {(r["track_id"], r["source_playlist_id"]) for r in plan.rejects} - plan.staying
        rejects = [{"proposal_id": c["id"], "track_id": c["track_id"], "title": c["title"], "artists": c["artists"],
                    "source": c["source"]["name"], "target_playlist_id": c["target_playlist_id"], "kind": c["kind"], "revision": c["revision"],
                    "stays": (c["track_id"], c["source_playlist_id"]) not in doomed}
                   for c in cards(db, [r["id"] for r in plan.rejects])]
        unfinished = [{"proposal_id": c["id"], "track_id": c["track_id"], "title": c["title"], "artists": c["artists"],
                       "source": c["source"]["name"]} for c in cards(db, [r["id"] for r in plan.unfinished])]
        waiting = {(r["track_id"], r["source_playlist_id"]): r["n"] for r in db.execute(
            """SELECT track_id, source_playlist_id, COUNT(*) AS n FROM proposals WHERE spotify_user_id=? AND status='pending'
               AND (track_id, source_playlist_id) IN (SELECT track_id, source_playlist_id FROM proposals
                                                      WHERE spotify_user_id=? AND status='rejected' AND removal='queued')
               GROUP BY 1, 2""", (uid, uid))}
    groups: dict[int, dict] = {}
    closing: dict[tuple, int] = {place: n for place, n in waiting.items() if place in doomed}
    for r in rows:
        place = (r["track_id"], r["source_playlist_id"])
        moves = place in plan.leaving
        group = groups.setdefault(r["target_playlist_id"], {"target_id": r["target_playlist_id"], "target": r["target"], "items": []})
        group["items"].append({"proposal_id": r["id"], "track_id": r["track_id"], "title": r["title"], "artists": r["artists"],
                               "kind": r["kind"], "source": source_of(r, moves)})
        if moves and r["waiting"]:
            closing[place] = r["waiting"]
    out = [{**g, "approvals": len(g["items"]), "tracks": len({i["track_id"] for i in g["items"]}),
            "removals": sum(1 for i in g["items"] if i["source"]["moves"])} for g in groups.values()]
    return {"groups": out, "total": len(rows), "unfinished_removals": len(plan.unfinished), "unfinished": unfinished,
            "rejects": rejects, "plan": apply_mod.fingerprint(plan),
            "closing": {"tracks": len(closing), "choices": sum(closing.values())}}


@router.post("/proposals/apply")
def apply(request: Request, plan: str | None = None) -> dict:
    """``plan`` is the one a preview returned: the apply is refused if the plan is another one by now (D060)."""
    uid = active_user_id(request)
    lock = request.app.state.jobs.lock(f"apply:{uid}")
    if not lock.acquire(blocking=False):
        raise HTTPException(409, "An apply is already running")
    try:
        return apply_mod.apply_approved(db_of(request), client_of(request, uid), uid, plan)
    except apply_mod.PlanChanged as error:
        raise HTTPException(409, "The plan has changed since the preview: nothing was written. Preview it again") from error
    finally:
        lock.release()


@router.get("/preferences")
def preferences(request: Request) -> dict:
    active_user_id(request)
    with db_of(request).session() as db:
        return {"move_by_default": prefs.move_by_default(db), "choices_per_track": prefs.choices_per_track(db),
                "max_choices": prefs.MAX_CHOICES, "review_after_months": prefs.review_after_months(db), **prefs.reject_defaults(db)}


@router.put("/preferences/apply")
def set_apply_default(body: ApplyDefault, request: Request) -> dict:
    """Move or copy for every Inbox Stub can edit, now and for the ones a sync finds later (D042).
    A playlist's own switch and a card's override still change it afterwards."""
    uid = active_user_id(request)
    with db_of(request).session() as db:
        prefs.put(db, prefs.MOVE_BY_DEFAULT, "1" if body.move else "0")
        changed = db.execute("""UPDATE playlists SET remove_after_move=?, updated_at=? WHERE spotify_user_id=? AND role='intake'
                                AND (is_owned=1 OR kind='liked')""", (int(body.move), now(), uid)).rowcount
    return {"move_by_default": body.move, "playlists": changed}


@router.put("/preferences/choices")
def set_choices(body: ChoicesDefault, request: Request, background: BackgroundTasks) -> dict:
    """How many Targets each track is proposed for. Only undecided cards come and go: a decision is never touched."""
    uid = active_user_id(request)
    with db_of(request).session() as db:
        prefs.put(db, prefs.CHOICES, str(body.choices))
    background.add_task(proposals_mod.regenerate_soon, db_of(request), uid)
    return {"choices_per_track": body.choices}


@router.put("/preferences/reject")
def set_reject_default(body: RejectDefault, request: Request) -> dict:
    """What the next rejections do. Those already made keep what they were made with."""
    active_user_id(request)
    with db_of(request).session() as db:
        prefs.put(db, prefs.REJECT_SCOPE, body.scope)
        prefs.put(db, prefs.REJECT_SOURCE, body.source)
        return prefs.reject_defaults(db)


@router.put("/preferences/review-after")
def set_review_after(body: ReviewAfter, request: Request) -> dict:
    """When a decision about a Target's track is old enough to be looked at again. It never changes the decision."""
    active_user_id(request)
    with db_of(request).session() as db:
        prefs.put(db, prefs.REVIEW_AFTER, str(body.months))
    return {"review_after_months": body.months}


@router.get("/reviews")
def review_status(request: Request) -> dict:
    uid = active_user_id(request)
    with db_of(request).session() as db:
        return reviews.status(db, uid)


@router.post("/reviews/refresh", status_code=202)
def refresh_reviews(request: Request, background: BackgroundTasks) -> dict:
    """Look through the Targets again. It takes seconds on a real library, so the answer does not wait for it."""
    uid = active_user_id(request)
    background.add_task(reviews.refresh, db_of(request), uid)
    return {"ok": True}
