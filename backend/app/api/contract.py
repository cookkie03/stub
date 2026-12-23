"""What the Library routes answer (D059). The frontend's types are generated from this: `npm run types`.

A route declares its model with ``response_model_exclude_unset=True``, so a field that is absent from the answer stays absent.
A field missing from a model is an error, never dropped in silence. A column is a ``Literal`` only when the database checks
its values, or the code computes them: a value not listed here would turn a working answer into a 500.
"""
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Role = Literal["target", "intake", "archive"]
AnalysisStatus = Literal["analyzed", "queued", "streaming", "failed", "unmatched"]
# Every status an Inbox proposal can have, not only those the Library can filter by (track_query.CurationState).
CurationStatus = Literal["pending", "approved", "rejected", "applied", "skipped", "replaced", "ignored", "confirmed", "none"]


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TrackRow(Answer):
    id: str
    title: str
    artists: str
    album_name: str | None
    album_artwork_url: str | None
    duration_ms: int | None
    release_date: str | None
    recording_year: int | None
    bpm: float | None
    camelot_key: str | None
    loudness_lufs: float | None
    loudness_range_lra: float | None
    danceability: float | None
    instrumentalness: float | None
    analyzed_at: str | None
    analysis_status: AnalysisStatus | None
    has_snippet: bool
    added_at: str | None
    curation_status: CurationStatus
    playlists: str | None
    tags: list[str]
    target_ids: list[int]


class TrackPage(Answer):
    total: int
    tracks: list[TrackRow]


class Track(Answer):
    """Every column of ``tracks``, then the audio features, the analysis run and the audio source chosen by hand."""

    id: str
    isrc: str | None
    title: str
    artists: str
    album_name: str | None
    album_artwork_url: str | None
    release_date: str | None
    duration_ms: int | None
    explicit: int
    popularity: int | None
    spotify_uri: str | None
    ytdlp_video_id: str | None
    created_at: str
    updated_at: str
    release_precision: Literal["year", "month", "day"] | None
    album_id: str | None
    album_type: str | None
    release_year: int | None
    recording_year: int | None
    recording_source: Literal["release_date", "isrc"] | None
    version_kind: str | None
    catalog_version: int
    bpm: float | None
    bpm_confidence: float | None
    camelot_key: str | None
    musical_key: str | None
    scale: str | None
    key_strength: float | None
    loudness_lufs: float | None
    loudness_range_lra: float | None
    danceability: float | None
    instrumentalness: float | None
    genres_json: None = Field(default_factory=lambda: None)  # only on a track without features, in place of ``genres``
    moods_json: None = Field(default_factory=lambda: None)
    source_video_id: str | None
    source_title: str | None
    analyzed_at: str | None
    source_mode: Literal["automatic", "manual"] | None
    analysis_run_id: str | None
    analysis_status: AnalysisStatus | None
    analysis_error: str | None
    next_attempt_at: str | None
    manual_video_id: str | None
    manual_video_title: str | None
    manual_selected_at: str | None
    artist_list: list[dict[str, Any]]
    genres: list[dict[str, Any]] = Field(default_factory=list)  # only on a track with features, like ``moods``
    moods: dict[str, Any] = Field(default_factory=dict)


class TrackTag(Answer):
    tag_name: str
    category: str
    confidence: float
    model_source: str


class TrackPlaylist(Answer):
    id: int
    name: str
    role: Role


class SimilarTrack(Answer):
    id: str
    title: str
    artists: str
    similarity: float


class TrackDetail(Answer):
    track: Track
    tags: list[TrackTag]
    playlists: list[TrackPlaylist]
    similar: list[SimilarTrack]


class FacetOption(Answer):
    value: str
    label: str
    detail: str | None
    count: int


class FacetOptions(Answer):
    total: int
    options: list[FacetOption]


class Playlist(Answer):
    id: int
    spotify_id: str
    kind: Literal["playlist", "liked"]
    name: str
    owner_name: str | None
    is_owned: int
    collaborative: int
    role: Role
    role_source: Literal["auto", "manual"]
    origin: Literal["mine", "spotify", "others"]
    origin_source: Literal["auto", "manual"]
    contributors: int | None
    image_url: str | None
    remove_after_move: int
    profile_override: dict[str, Any] | None
    item_total: int
    removed_remotely_at: str | None
    pending: int
    pending_cards: int
    incoming: int
    owner: str | None  # nobody, when Spotify gave neither a name nor an id
    authors: list[str | None]
    made_for_you: bool


class Playlists(Answer):
    user_name: str
    playlists: list[Playlist]


class Target(Answer):
    id: int
    name: str
    tracks: int
    image_url: str | None
    bpm_band: list[int] | None
    keys: list[str]
    tags: list[str]
    analyzed: int


class Targets(Answer):
    targets: list[Target]
