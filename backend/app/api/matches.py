"""Why a track fits, or does not fit, each Target (D051): the separate scores and what each signal added."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from ..matching import Engine
from .deps import active_user_id, db_of

router = APIRouter(prefix="/api")


@router.get("/tracks/{track_id}/matches")
def matches(track_id: str, request: Request) -> dict:
    uid = active_user_id(request)
    with db_of(request).session() as db:
        if not db.execute("SELECT 1 FROM tracks WHERE id=?", (track_id,)).fetchone():
            raise HTTPException(404, "Track not found")
        engine = Engine.load(db, uid)
    ranked = engine.rank(track_id)
    admitted = {r.playlist_id for r in engine.admitted(ranked)}
    members = {p.playlist_id for p in engine.targets if track_id in p.members}
    return {"model": engine.weights["version"], "admission": engine.weights["admission"], "matches": [{
        "playlist_id": r.playlist_id, "name": r.name, "affinity": round(r.affinity, 3), "confidence": r.confidence,
        "probability": round(r.probability, 3), "admitted": r.playlist_id in admitted, "member": r.playlist_id in members,
        "evidence": "audio" if r.audio else "metadata", "reasons": r.reasons,
        "contributions": {k: round(v, 3) for k, v in sorted(r.contributions.items(), key=lambda kv: -abs(kv[1]))}} for r in ranked]}
