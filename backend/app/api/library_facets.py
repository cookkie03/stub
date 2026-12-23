"""Facets of the Library (D048): the values each filter can take right now, with how many tracks each would show."""
from __future__ import annotations

import unicodedata
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import Field

from ..track_query import BASE, CURATION, JOINS, TrackFilters
from . import contract
from .deps import active_user_id, db_of

router = APIRouter(prefix="/api/library")

Facet = Literal["artist", "album", "genre", "mood", "tag", "playlist", "camelot", "analysis", "curation", "decade"]
TAGS = "JOIN track_tags g ON g.track_id=t.id"

# facet -> (value, label, detail, extra join, extra condition). CURATION takes the user id, and so does the playlist join.
FACETS: dict[str, tuple[str, str, str, str, str]] = {
    "artist": ("json_extract(a.value, '$.name')", "NULL", "NULL", "JOIN json_each(t.artists_json) a", ""),
    "album": ("t.album_name", "NULL", "CASE WHEN COUNT(DISTINCT t.artists)=1 THEN MIN(t.artists) ELSE 'Several artists' END", "", ""),
    "genre": ("g.tag_name", "NULL", "NULL", TAGS, "g.category='genre'"),
    "mood": ("g.tag_name", "NULL", "NULL", TAGS, "g.category='mood'"),
    # The rest of the taxonomy. "126bpm" tags are left out: tempo has its own range.
    "tag": ("g.tag_name", "NULL", "NULL", TAGS, "g.category NOT IN ('genre', 'mood') AND g.model_source != 'essentia'"),
    "playlist": ("p.id", "CASE p.kind WHEN 'liked' THEN 'Liked Songs' ELSE p.name END", "NULL",
                 "JOIN playlist_items i ON i.track_id=t.id JOIN playlists p ON p.id=i.playlist_id AND p.spotify_user_id=?", ""),
    "decade": ("t.recording_year / 10 * 10", "(t.recording_year / 10 * 10) || 's'", "NULL", "", ""),
    "camelot": ("f.camelot_key", "NULL", "NULL", "", ""),
    "analysis": ("COALESCE(r.status, 'none')", "NULL", "NULL", "", ""),
    "curation": (CURATION, "NULL", "NULL", "", ""),
}


class FacetQuery(TrackFilters):
    find: str = ""
    limit: int = Field(60, ge=1, le=500)


def _fold(text: str) -> str:
    """Case and accents aside, so "olafur" finds "Ólafur"."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()


@router.get("/facets/{facet}", response_model=contract.FacetOptions, response_model_exclude_unset=True)
def facet_options(facet: Facet, query: Annotated[FacetQuery, Query()], request: Request) -> dict:
    """Options most used first, counted under every other active filter: picking one never leads to an empty list."""
    uid = active_user_id(request)
    value, label, detail, join, condition = FACETS[facet]
    where, params = query.where(uid, skip=facet)
    # The filters run once per track, before a join multiplies the rows.
    sql = f"""WITH hits AS MATERIALIZED (SELECT t.id AS hit {BASE} {where})
              SELECT {value} AS value, {label} AS label, {detail} AS detail, COUNT(DISTINCT t.id) AS tracks
              FROM hits CROSS JOIN tracks t ON t.id=hits.hit {JOINS} {join}
              {f'WHERE {condition}' if condition else ''} GROUP BY 1"""
    with db_of(request).session() as db:
        rows = db.execute(sql, [*params, *[uid] * (value.count("?") + join.count("?"))]).fetchall()
    options = [{"value": str(r["value"]), "label": r["label"] or str(r["value"]), "detail": r["detail"], "count": r["tracks"]}
               for r in rows if r["value"] not in (None, "")]
    terms = _fold(query.find).split()
    if terms:
        options = [o for o in options if all(t in _fold(f"{o['label']} {o['detail'] or ''}") for t in terms)]
    options.sort(key=lambda o: (-o["count"], _fold(o["label"])))
    return {"total": len(options), "options": options[:query.limit]}
