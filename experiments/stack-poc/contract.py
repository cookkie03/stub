"""Hybrid option: the response shapes FastAPI does not declare today, for one slice of the Library."""
from typing import Literal

from backend.app.track_query import CurationState
from pydantic import BaseModel


class TrackRow(BaseModel):
    id: str
    title: str
    artists: str
    album_name: str | None
    album_artwork_url: str | None
    duration_ms: int | None
    release_date: str | None
    bpm: float | None
    camelot_key: str | None
    loudness_lufs: float | None
    loudness_range_lra: float | None
    danceability: float | None
    instrumentalness: float | None
    analyzed_at: str | None
    analysis_status: Literal["analyzed", "queued", "streaming", "failed", "unmatched"] | None
    has_snippet: bool
    added_at: str | None
    curation_status: CurationState
    playlists: str | None
    target_ids: list[int]
    tags: list[str]


class TrackPage(BaseModel):
    total: int
    tracks: list[TrackRow]


class Similar(BaseModel):
    id: str
    title: str
    artists: str
    similarity: float


class SimilarPage(BaseModel):
    similar: list[Similar]
