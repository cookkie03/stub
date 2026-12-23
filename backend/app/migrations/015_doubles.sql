-- Doubles (issue 14, D057): where to look, what the user chose, and an audit log that can put copies back.
CREATE TABLE double_scope (
    playlist_id  INTEGER PRIMARY KEY REFERENCES playlists(id) ON DELETE CASCADE,
    mode         TEXT NOT NULL CHECK (mode IN ('skip', 'protect', 'change'))
);

CREATE TABLE double_choices (          -- one row per copy the user marked to leave
    spotify_user_id  TEXT NOT NULL REFERENCES spotify_users(spotify_id) ON DELETE CASCADE,
    playlist_id      INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    track_id         TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    occurrence       INTEGER NOT NULL DEFAULT 0,   -- nth copy of this track in the playlist, not a Spotify position
    created_at       TEXT NOT NULL,
    PRIMARY KEY (spotify_user_id, playlist_id, track_id, occurrence)
);

CREATE TABLE double_kept (             -- "keep them all": the group does not come back until its playlists change
    spotify_user_id  TEXT NOT NULL REFERENCES spotify_users(spotify_id) ON DELETE CASCADE,
    group_key        TEXT NOT NULL,
    playlist_ids     TEXT NOT NULL,                -- sorted JSON
    created_at       TEXT NOT NULL,
    PRIMARY KEY (spotify_user_id, group_key)
);

CREATE TABLE double_runs (
    id               TEXT PRIMARY KEY,
    spotify_user_id  TEXT NOT NULL REFERENCES spotify_users(spotify_id) ON DELETE CASCADE,
    kind             TEXT NOT NULL CHECK (kind IN ('remove', 'restore')),
    restores         TEXT REFERENCES double_runs(id),
    status           TEXT NOT NULL CHECK (status IN ('running', 'paused', 'completed', 'failed')),
    note             TEXT,
    created_at       TEXT NOT NULL,
    completed_at     TEXT
);

CREATE TABLE double_run_items (        -- the audit log; no foreign keys, it outlives playlists and tracks
    id               INTEGER PRIMARY KEY,
    run_id           TEXT NOT NULL REFERENCES double_runs(id) ON DELETE CASCADE,
    playlist_id      INTEGER NOT NULL,
    playlist_name    TEXT NOT NULL,
    track_id         TEXT NOT NULL,
    title            TEXT NOT NULL,
    artists          TEXT NOT NULL,
    action           TEXT NOT NULL CHECK (action IN ('remove', 'readd', 'restore')),
    remote_position  INTEGER,
    added_at         TEXT,
    added_by         TEXT,
    detail           TEXT NOT NULL DEFAULT '{}',   -- JSON: copies_before, keepers
    status           TEXT NOT NULL CHECK (status IN ('planned', 'sent', 'done', 'skipped', 'failed')),
    reason           TEXT,
    updated_at       TEXT NOT NULL
);
CREATE INDEX idx_double_items_run ON double_run_items(run_id);
