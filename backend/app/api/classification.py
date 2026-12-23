"""How a track and a Target are described (D050): indicators, categorised tags, artists and dates, each with its source."""
from __future__ import annotations

from collections import Counter

import numpy as np
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .. import taxonomy
from .deps import active_user_id, db_of

router = APIRouter(prefix="/api")
FEATURES = "bpm, loudness_lufs, loudness_range_lra, danceability, instrumentalness, moods_json, analyzer_version, analyzed_at"


class TagEdit(BaseModel):
    category: str | None = None
    parent: str | None = None  # an explicit null moves the tag to the top of its category
    aliases: list[str] | None = Field(None, max_length=50)


@router.get("/tracks/{track_id}/classification")
def classification(track_id: str, request: Request) -> dict:
    active_user_id(request)
    with db_of(request).session() as db:
        track = db.execute("""SELECT release_date, release_precision, release_year, recording_year, recording_source, version_kind,
                                     album_type, isrc FROM tracks WHERE id=?""", (track_id,)).fetchone()
        if not track:
            raise HTTPException(404, "Track not found")
        features = db.execute(f"SELECT {FEATURES} FROM track_audio_features WHERE track_id=?", (track_id,)).fetchone()
        rows = db.execute("""SELECT g.tag_name, g.category, g.confidence, g.similarity, g.model_source, g.model_version, t.parent
                             FROM track_tags g LEFT JOIN tags t ON t.tag_name = g.tag_name
                             WHERE g.track_id=? AND g.model_source != 'essentia' ORDER BY g.confidence DESC, g.tag_name""", (track_id,)).fetchall()
        artists = [dict(r) for r in db.execute(
            """SELECT a.artist_id AS id, a.name, ta.role FROM track_artists ta JOIN artists a ON a.artist_id = ta.artist_id
               WHERE ta.track_id=? ORDER BY ta.position""", (track_id,))]
    groups: dict[str, dict[str, dict]] = {}
    for r in rows:
        tag = groups.setdefault(r["category"], {}).setdefault(r["tag_name"], {"name": r["tag_name"], "parent": r["parent"], "sources": []})
        tag["sources"].append({"model": r["model_source"], "version": r["model_version"], "confidence": r["confidence"],
                               "similarity": r["similarity"], "confidence_means": taxonomy.CONFIDENCE.get(r["model_source"])})
    order = [c for c in taxonomy.CATEGORIES if c in groups] + sorted(set(groups) - set(taxonomy.CATEGORIES))
    year = track["recording_year"]
    return {
        "taxonomy_version": taxonomy.VERSION,
        "indicators": taxonomy.indicators(dict(features)) if features else [],
        "analyzer": {"version": features["analyzer_version"], "at": features["analyzed_at"]} if features else None,
        "tags": [{"category": c, "label": taxonomy.CATEGORIES.get(c, (c, ""))[0], "description": taxonomy.CATEGORIES.get(c, ("", ""))[1],
                  "tags": list(groups[c].values())} for c in order],
        "artists": {"source": "spotify", "items": artists},
        "release": {"date": track["release_date"] if track["release_precision"] else None, "precision": track["release_precision"],
                    "year": track["release_year"], "recording_year": year, "recording_source": track["recording_source"],
                    "decade": year // 10 * 10 if year else None, "version": track["version_kind"], "album_type": track["album_type"]},
    }


@router.get("/targets/{playlist_id}/profile")
def target_profile(playlist_id: int, request: Request) -> dict:
    """The spread inside a Target, not one dominant label: every figure says how many tracks it rests on."""
    uid = active_user_id(request)
    with db_of(request).session() as db:
        if not db.execute("SELECT 1 FROM playlists WHERE id=? AND spotify_user_id=? AND role='target'", (playlist_id, uid)).fetchone():
            raise HTTPException(404, "Target not found")
        member = "SELECT DISTINCT track_id FROM playlist_items WHERE playlist_id=?"
        total = db.execute(f"SELECT COUNT(*) FROM ({member})", (playlist_id,)).fetchone()[0]
        features = [dict(r) for r in db.execute(f"SELECT {FEATURES} FROM track_audio_features WHERE track_id IN ({member})", (playlist_id,))]
        tags = db.execute(f"""SELECT category, tag_name, COUNT(DISTINCT track_id) tracks FROM track_tags
                              WHERE model_source != 'essentia' AND track_id IN ({member}) GROUP BY 1, 2 ORDER BY tracks DESC, tag_name""",
                          (playlist_id,)).fetchall()
        artists = db.execute(f"""SELECT a.artist_id AS id, a.name, COUNT(*) tracks, SUM(ta.role='primary') AS as_primary
                                 FROM track_artists ta JOIN artists a ON a.artist_id = ta.artist_id WHERE ta.track_id IN ({member})
                                 GROUP BY 1 ORDER BY tracks DESC, a.name LIMIT 20""", (playlist_id,)).fetchall()
        years = [r[0] for r in db.execute(f"SELECT recording_year FROM tracks WHERE recording_year IS NOT NULL AND id IN ({member})", (playlist_id,))]
    values: dict[str, list[float]] = {}
    for row in features:
        for item in taxonomy.indicators(row):
            values.setdefault(item["key"], []).append(item["value"])

    def spread(numbers: list) -> dict:
        low, mid, high = np.percentile(numbers, [10, 50, 90])
        return {"tracks": len(numbers), "p10": round(float(low), 3), "median": round(float(mid), 3), "p90": round(float(high), 3)}

    categories: dict[str, list[dict]] = {}
    for r in tags:
        categories.setdefault(r["category"], []).append({"name": r["tag_name"], "tracks": r["tracks"], "share": round(r["tracks"] / total, 3)})
    decades = Counter(y // 10 * 10 for y in years)
    return {"tracks": total, "analyzed": len(features), "indicators": {k: spread(v) for k, v in values.items()},
            "tags": {k: v[:12] for k, v in categories.items()}, "artists": [dict(r) for r in artists],
            "years": {**spread(years), "decades": {str(k): decades[k] for k in sorted(decades)}} if years else None}


@router.get("/taxonomy")
def taxonomy_tree(request: Request) -> dict:
    active_user_id(request)
    with db_of(request).session() as db:
        names: dict[str, list[str]] = {}
        for alias, name in taxonomy.aliases(db).items():
            names.setdefault(name, []).append(alias)
        tags = [{**dict(r), "aliases": sorted(names.get(r["tag_name"], []))} for r in db.execute(
            "SELECT tag_name, category, parent, source FROM tags ORDER BY category, COALESCE(parent, tag_name), parent IS NOT NULL, tag_name")]
    return {"version": taxonomy.VERSION, "tags": tags, "indicators": [
                dict(zip(("key", "name", "kind", "unit", "min", "max", "model", "description"), row, strict=True)) for row in taxonomy.INDICATORS],
            "categories": [{"key": k, "label": v[0], "description": v[1]} for k, v in taxonomy.CATEGORIES.items()],
            "confidence": taxonomy.CONFIDENCE}


@router.put("/taxonomy/tags/{name}")
def edit_tag(name: str, body: TagEdit, request: Request) -> dict:
    """Move a tag, or give it other names. Naming an existing tag as an alias merges it into this one."""
    active_user_id(request)
    name = taxonomy.slug(name)
    with db_of(request).session() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM tags WHERE tag_name=?", (name,)).fetchone()
        if not row:
            raise HTTPException(404, "Tag not found")
        category = body.category or row["category"]
        if category not in taxonomy.CATEGORIES:
            raise HTTPException(422, "Unknown category")
        parent = taxonomy.slug(body.parent) if body.parent else None if "parent" in body.model_fields_set else row["parent"]
        above, seen = parent, {name}
        while above:
            if above in seen:
                raise HTTPException(422, "A tag cannot sit under itself")
            seen.add(above)
            up = db.execute("SELECT parent FROM tags WHERE tag_name=?", (above,)).fetchone()
            if not up:
                raise HTTPException(422, "The parent tag does not exist")
            above = up["parent"]
        db.execute("UPDATE tags SET category=?, parent=?, source='user' WHERE tag_name=?", (category, parent, name))
        db.execute("UPDATE track_tags SET category=? WHERE tag_name=?", (category, name))
        db.execute("UPDATE tag_vocabulary SET category=? WHERE tag_name=?", (category, name))
        if body.aliases is not None:
            wanted = {taxonomy.slug(a) for a in body.aliases} - {"", name}
            if wanted & seen:
                raise HTTPException(422, "A parent cannot be an alias of its own tag")
            db.execute("DELETE FROM tag_aliases WHERE tag_name=?", (name,))
            for alias in sorted(wanted):
                db.execute("UPDATE tag_aliases SET tag_name=? WHERE tag_name=?", (name, alias))
                db.execute("UPDATE tags SET parent=? WHERE parent=?", (name, alias))
                db.execute("DELETE FROM tags WHERE tag_name=?", (alias,))
                db.execute("INSERT OR REPLACE INTO tag_aliases(alias, tag_name, source) VALUES (?, ?, 'user')", (alias, name))
                taxonomy.rename(db, alias, name)
    return {"ok": True, "tag_name": name}
