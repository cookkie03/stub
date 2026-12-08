-- Schema v1 (D024). Times are ISO-8601 UTC strings. Lists are JSON text.

CREATE TABLE spotify_users (
    spotify_id     TEXT PRIMARY KEY,
    display_name   TEXT NOT NULL,
    email          TEXT,
    image_url      TEXT,
    access_token   TEXT NOT NULL,
    refresh_token  TEXT,
    expires_at     TEXT NOT NULL,
    scopes         TEXT NOT NULL DEFAULT '',
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE TABLE oauth_pending (
    state         TEXT PRIMARY KEY,
    verifier      TEXT NOT NULL,
    redirect_uri  TEXT NOT NULL,
    flow          TEXT NOT NULL CHECK (flow IN ('web', 'manual')),
    created_at    TEXT NOT NULL
);

CREATE TABLE tracks (
    id                 TEXT PRIMARY KEY,          -- Spotify track id
    isrc               TEXT,
    title              TEXT NOT NULL,
    artists            TEXT NOT NULL,             -- display string "A, B"
    artists_json       TEXT NOT NULL DEFAULT '[]',-- [{"id":..,"name":..}]
    album_name         TEXT,
    album_artwork_url  TEXT,
    release_date       TEXT,
    duration_ms        INTEGER,
    explicit           INTEGER NOT NULL DEFAULT 0,
    popularity         INTEGER,
    spotify_uri        TEXT,
    ytdlp_video_id     TEXT,
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL
);
CREATE INDEX idx_tracks_isrc ON tracks(isrc);

CREATE TABLE playlists (
    id                 INTEGER PRIMARY KEY,
    spotify_user_id    TEXT NOT NULL REFERENCES spotify_users(spotify_id) ON DELETE CASCADE,
    spotify_id         TEXT NOT NULL,             -- Spotify playlist id, or 'liked' for Liked Songs
    kind               TEXT NOT NULL DEFAULT 'playlist' CHECK (kind IN ('playlist', 'liked')),
    name               TEXT NOT NULL,
    description        TEXT,
    owner_id           TEXT,
    owner_name         TEXT,
    is_owned           INTEGER NOT NULL DEFAULT 0,
    collaborative      INTEGER NOT NULL DEFAULT 0,
    role               TEXT NOT NULL DEFAULT 'intake' CHECK (role IN ('target', 'intake', 'archive')),
    role_source        TEXT NOT NULL DEFAULT 'auto' CHECK (role_source IN ('auto', 'manual')),
    remove_after_move  INTEGER NOT NULL DEFAULT 0,
    profile_override   TEXT,                      -- JSON, optional (D023)
    snapshot_id        TEXT,                      -- last snapshot whose items are stored
    item_total         INTEGER NOT NULL DEFAULT 0,
    last_seen_sync     TEXT,
    removed_remotely_at TEXT,
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL,
    UNIQUE (spotify_user_id, spotify_id)
);
CREATE INDEX idx_playlists_role ON playlists(spotify_user_id, role);

CREATE TABLE playlist_items (
    playlist_id     INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    position        INTEGER NOT NULL,
    track_id        TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    added_at        TEXT,
    last_seen_sync  TEXT NOT NULL,
    PRIMARY KEY (playlist_id, position)
);
CREATE INDEX idx_items_track ON playlist_items(track_id);

CREATE TABLE sync_runs (
    id                 TEXT PRIMARY KEY,
    spotify_user_id    TEXT NOT NULL,
    trigger            TEXT NOT NULL DEFAULT 'manual',  -- 'manual' | 'scheduler'
    started_at         TEXT NOT NULL,
    completed_at       TEXT,
    status             TEXT NOT NULL CHECK (status IN ('running', 'completed', 'failed')),
    saved_tracks       INTEGER NOT NULL DEFAULT 0,
    playlists          INTEGER NOT NULL DEFAULT 0,
    playlists_changed  INTEGER NOT NULL DEFAULT 0,
    playlist_items     INTEGER NOT NULL DEFAULT 0,
    new_tracks         INTEGER NOT NULL DEFAULT 0,
    removed_items      INTEGER NOT NULL DEFAULT 0,
    proposals_created  INTEGER NOT NULL DEFAULT 0,
    error              TEXT
);
CREATE INDEX idx_sync_runs_user ON sync_runs(spotify_user_id, started_at);

CREATE TABLE track_audio_features (
    track_id            TEXT PRIMARY KEY REFERENCES tracks(id) ON DELETE CASCADE,
    bpm                 REAL,
    bpm_confidence      REAL,
    musical_key         TEXT,       -- 'A', 'F#'
    scale               TEXT,       -- 'major' | 'minor'
    camelot_key         TEXT,       -- '8A'
    key_strength        REAL,
    loudness_lufs       REAL,
    loudness_range_lra  REAL,
    danceability        REAL,
    instrumentalness    REAL,       -- P(instrumental) 0..1
    genres_json         TEXT NOT NULL DEFAULT '[]',  -- [{"label":..,"score":..}] top 5
    moods_json          TEXT NOT NULL DEFAULT '{}',  -- {"happy":0.2,...}
    source_video_id     TEXT,
    source_title        TEXT,
    analyzer_version    TEXT NOT NULL,
    analyzed_at         TEXT NOT NULL
);
CREATE INDEX idx_audio_bpm ON track_audio_features(bpm);
CREATE INDEX idx_audio_camelot ON track_audio_features(camelot_key);

CREATE TABLE track_tags (
    id            INTEGER PRIMARY KEY,
    track_id      TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    tag_name      TEXT NOT NULL,
    category      TEXT NOT NULL,   -- technical | genre | mood | sensation | era | custom
    confidence    REAL NOT NULL DEFAULT 1.0,
    model_source  TEXT NOT NULL,   -- manual | clap_zero_shot | essentia_effnet | essentia
    is_manual     INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL,
    UNIQUE (track_id, tag_name, model_source)
);
CREATE INDEX idx_tags_name ON track_tags(tag_name);

CREATE TABLE track_embeddings (
    track_id       TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    model_name     TEXT NOT NULL,
    embedding_dim  INTEGER NOT NULL,
    embedding      BLOB NOT NULL,   -- little-endian float32, L2-normalised
    created_at     TEXT NOT NULL,
    PRIMARY KEY (track_id, model_name)
);

CREATE TABLE audio_analysis_runs (
    id                   TEXT PRIMARY KEY,
    track_id             TEXT NOT NULL UNIQUE REFERENCES tracks(id) ON DELETE CASCADE,
    status               TEXT NOT NULL CHECK (status IN ('queued', 'streaming', 'analyzed', 'failed', 'unmatched')),
    priority             INTEGER NOT NULL DEFAULT 0,   -- higher first; intake tracks get 10
    attempts             INTEGER NOT NULL DEFAULT 0,
    next_attempt_at      TEXT,
    matched_video_id     TEXT,
    match_score          REAL,
    stream_duration_sec  REAL,
    inference_time_ms    INTEGER,
    peak_rss_mb          REAL,
    error_message        TEXT,
    created_at           TEXT NOT NULL,
    updated_at           TEXT NOT NULL
);
CREATE INDEX idx_audio_runs_queue ON audio_analysis_runs(status, priority DESC, next_attempt_at);

CREATE TABLE tag_vocabulary (
    tag_name   TEXT PRIMARY KEY,
    category   TEXT NOT NULL,
    prompt     TEXT NOT NULL,   -- text sent to CLAP
    enabled    INTEGER NOT NULL DEFAULT 1,
    source     TEXT NOT NULL DEFAULT 'preset'
);

CREATE TABLE proposals (
    id                  INTEGER PRIMARY KEY,
    spotify_user_id     TEXT NOT NULL REFERENCES spotify_users(spotify_id) ON DELETE CASCADE,
    track_id            TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    source_playlist_id  INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    target_playlist_id  INTEGER REFERENCES playlists(id) ON DELETE SET NULL,
    confidence          INTEGER NOT NULL DEFAULT 0,
    match_reasons       TEXT NOT NULL DEFAULT '[]',
    alternatives        TEXT NOT NULL DEFAULT '[]',  -- [{"playlist_id":..,"confidence":..}]
    status              TEXT NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending', 'approved', 'rejected', 'applied', 'skipped')),
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    decided_at          TEXT,
    applied_at          TEXT,
    apply_note          TEXT,
    UNIQUE (spotify_user_id, track_id, source_playlist_id)
);
CREATE INDEX idx_proposals_status ON proposals(spotify_user_id, status);

CREATE TABLE decisions (
    id                  INTEGER PRIMARY KEY,
    spotify_user_id     TEXT NOT NULL,
    track_id            TEXT NOT NULL,
    target_playlist_id  INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    decision            TEXT NOT NULL CHECK (decision IN ('approved', 'rejected')),
    decided_at          TEXT NOT NULL,
    UNIQUE (spotify_user_id, track_id, target_playlist_id)
);

CREATE TABLE sync_conflicts_log (
    id               INTEGER PRIMARY KEY,
    spotify_user_id  TEXT NOT NULL,
    proposal_id      INTEGER,
    playlist_id      INTEGER,
    track_id         TEXT,
    conflict_type    TEXT NOT NULL,  -- ALREADY_IN_TARGET | REMOVED_FROM_SOURCE | SNAPSHOT_CHANGED | NOT_OWNED | REMOTE_ERROR
    detail           TEXT NOT NULL DEFAULT '{}',
    resolution       TEXT NOT NULL,  -- SKIPPED | APPLIED | RETRY
    created_at       TEXT NOT NULL
);

CREATE TABLE job_locks (
    name        TEXT PRIMARY KEY,
    owner       TEXT NOT NULL,
    acquired_at TEXT NOT NULL,
    expires_at  TEXT NOT NULL
);
