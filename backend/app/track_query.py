"""One reading of the Library's criteria (D048): the track list and its facet counts share these filters and orders."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

AnalysisState = Literal["analyzed", "queued", "streaming", "failed", "unmatched", "none"]
CurationState = Literal["pending", "approved", "rejected", "applied", "skipped", "none"]

JOINS = """LEFT JOIN track_audio_features f ON f.track_id=t.id LEFT JOIN audio_analysis_runs r ON r.track_id=t.id"""
BASE = f"FROM tracks t {JOINS}"

# A track waiting in several Inboxes has several proposals: the most open one is its curation state.
# Expects the user id as its only parameter, like ADDED_AT below. The "+" keeps SQLite off idx_proposals_kind, which would
# read every proposal of the user for each track: minutes on a real library.
CURATION = """COALESCE((SELECT c.status FROM proposals c WHERE c.track_id=t.id AND c.spotify_user_id=? AND +c.kind='intake'
    ORDER BY CASE c.status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 WHEN 'rejected' THEN 2 WHEN 'applied' THEN 3 ELSE 4 END
    LIMIT 1), 'none')"""
ADDED_AT = """(SELECT MAX(i.added_at) FROM playlist_items i JOIN playlists p ON p.id=i.playlist_id
    WHERE i.track_id=t.id AND p.spotify_user_id=?)"""


def _rank(expr: str, *states: str) -> str:
    return f"CASE {expr} " + " ".join(f"WHEN '{s}' THEN {i}" for i, s in enumerate(states)) + " END"


# key -> (expression, default direction). Expressions with a "?" take the user id.
SORTS: dict[str, tuple[str, str]] = {
    "title": ("t.title COLLATE NOCASE", "asc"),
    "artists": ("t.artists COLLATE NOCASE", "asc"),
    "album": ("NULLIF(t.album_name, '') COLLATE NOCASE", "asc"),
    "bpm": ("f.bpm", "asc"),
    # Around the Camelot wheel: 1A 1B 2A … 12B, not 10A before 1A.
    "camelot": ("CAST(f.camelot_key AS INTEGER) * 2 + (f.camelot_key LIKE '%B')", "asc"),
    "loudness": ("f.loudness_lufs", "asc"),
    "range": ("f.loudness_range_lra", "asc"),
    "danceability": ("f.danceability", "desc"),
    "duration": ("t.duration_ms", "asc"),
    "year": ("t.recording_year", "desc"),
    "added": (ADDED_AT, "desc"),
    "analyzed": ("f.analyzed_at", "desc"),
    # What needs attention comes first.
    "analysis": (_rank("COALESCE(r.status, 'none')", "failed", "unmatched", "streaming", "queued", "none", "analyzed"), "asc"),
    "curation": (_rank(CURATION, "pending", "approved", "rejected", "applied", "skipped"), "asc"),
}


def order_by(uid: str, *criteria: tuple[str | None, str | None]) -> tuple[str, list]:
    """ORDER BY terms for (sort, direction) pairs, most important first. Empty values stay last in both directions;
    title and id settle what is left, so pages never overlap."""
    terms, params, used = [], [], set()
    for key, direction in criteria:
        if key not in SORTS or key in used:
            continue
        used.add(key)
        expr, default = SORTS[key]
        terms.append(f"{expr} {'DESC' if (direction or default) == 'desc' else 'ASC'} NULLS LAST")
        params += [uid] * expr.count("?")
    if "title" not in used:
        terms.append("t.title COLLATE NOCASE")
    return ", ".join([*terms, "t.id"]), params


def _like(term: str) -> str:
    return "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


class TrackFilters(BaseModel):
    """Values of one filter are alternatives (OR); different filters narrow each other (AND).
    Lists arrive as repeated parameters, because artist and album names contain commas."""

    q: str = ""
    bpm_min: float | None = None
    bpm_max: float | None = None
    duration_min: int | None = None  # milliseconds
    duration_max: int | None = None
    year_min: int | None = None  # best known year of the recording (D050); unknown years match no range
    year_max: int | None = None
    decade: list[int] = Field(default_factory=list)
    camelot: list[str] = Field(default_factory=list)
    genre: list[str] = Field(default_factory=list)
    mood: list[str] = Field(default_factory=list)
    tag: list[str] = Field(default_factory=list)  # any category
    artist: list[str] = Field(default_factory=list)
    album: list[str] = Field(default_factory=list)
    role: list[Literal["target", "intake", "archive"]] = Field(default_factory=list)
    playlist: list[int] = Field(default_factory=list)
    analysis: list[AnalysisState] = Field(default_factory=list)
    curation: list[CurationState] = Field(default_factory=list)

    def where(self, uid: str, skip: str | None = None) -> tuple[str, list]:
        """WHERE clause and parameters over BASE. ``skip`` leaves one filter out, to count its own options."""
        in_library = """EXISTS (SELECT 1 FROM playlist_items i JOIN playlists p ON p.id=i.playlist_id
                                WHERE i.track_id=t.id AND p.spotify_user_id=?{})"""
        clauses, params = [in_library.format("")], [uid]

        def one_of(name: str, sql: str, values: list, *before) -> None:
            if values and name != skip:
                clauses.append(sql.format(f"IN ({','.join('?' * len(values))})"))
                params.extend([*before, *values])

        for term in self.q.split():
            clauses.append("(t.title LIKE ? ESCAPE '\\' OR t.artists LIKE ? ESCAPE '\\' OR t.album_name LIKE ? ESCAPE '\\')")
            params += [_like(term)] * 3
        for sql, value in (("f.bpm >= ?", self.bpm_min), ("f.bpm <= ?", self.bpm_max),
                           ("t.duration_ms >= ?", self.duration_min), ("t.duration_ms <= ?", self.duration_max),
                           ("t.recording_year >= ?", self.year_min), ("t.recording_year <= ?", self.year_max)):
            if value is not None:
                clauses.append(sql)
                params.append(value)
        one_of("camelot", "f.camelot_key {}", [k.strip().upper() for part in self.camelot for k in part.split(",") if k.strip()])
        for name in ("genre", "mood", "tag"):
            category = "" if name == "tag" else f" AND g.category='{name}'"
            one_of(name, f"EXISTS (SELECT 1 FROM track_tags g WHERE g.track_id=t.id{category} AND g.tag_name {{}})", getattr(self, name))
        one_of("artist", "EXISTS (SELECT 1 FROM json_each(t.artists_json) a WHERE json_extract(a.value, '$.name') {})", self.artist)
        one_of("decade", "t.recording_year / 10 * 10 {}", self.decade)
        one_of("album", "t.album_name {}", self.album)
        one_of("role", in_library.format(" AND p.role {}"), self.role, uid)
        one_of("playlist", in_library.format(" AND p.id {}"), self.playlist, uid)
        one_of("analysis", "COALESCE(r.status, 'none') {}", self.analysis)
        one_of("curation", CURATION + " {}", self.curation, uid)
        return "WHERE " + " AND ".join(clauses), params


class TrackQuery(TrackFilters):
    sort: str = "title"
    dir: Literal["asc", "desc"] | None = None
    then: str | None = None  # secondary order
    then_dir: Literal["asc", "desc"] | None = None
    limit: int = Field(100, ge=1, le=500)
    offset: int = Field(0, ge=0)
