-- Sets (issue 15, D058): playlists built from the library, their versions, and an audit of every write to Spotify.
CREATE TABLE sets (
    id               INTEGER PRIMARY KEY,
    spotify_user_id  TEXT NOT NULL REFERENCES spotify_users(spotify_id) ON DELETE CASCADE,
    name             TEXT NOT NULL,
    description      TEXT NOT NULL DEFAULT '',
    status           TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'creating', 'paused', 'created')),
    spotify_id       TEXT,                         -- the last playlist made from it
    snapshot_id      TEXT,                         -- as Stub left that playlist
    revision         INTEGER NOT NULL DEFAULT 1,   -- guards against edits made on an older view
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);
CREATE INDEX idx_sets_user ON sets(spotify_user_id, updated_at);

CREATE TABLE set_versions (
    id          INTEGER PRIMARY KEY,
    set_id      INTEGER NOT NULL REFERENCES sets(id) ON DELETE CASCADE,
    number      INTEGER NOT NULL,
    brief       TEXT NOT NULL,                     -- JSON, everything needed to build it again
    seed        INTEGER NOT NULL,
    engine      TEXT NOT NULL,                     -- version of the rules and weights
    cost        REAL,
    build_ms    INTEGER,
    created_at  TEXT NOT NULL,
    UNIQUE (set_id, number)
);

CREATE TABLE set_items (                           -- no foreign key on the track: a set outlives it
    version_id  INTEGER NOT NULL REFERENCES set_versions(id) ON DELETE CASCADE,
    position    INTEGER NOT NULL,
    track_id    TEXT NOT NULL,
    pinned      INTEGER NOT NULL DEFAULT 0,
    how         TEXT NOT NULL DEFAULT 'chosen' CHECK (how IN ('chosen', 'swapped', 'added')),
    title       TEXT NOT NULL,
    artists     TEXT NOT NULL,
    PRIMARY KEY (version_id, position)
);

CREATE TABLE set_runs (                            -- the audit log: one row per playlist written
    id               TEXT PRIMARY KEY,
    set_id           INTEGER NOT NULL REFERENCES sets(id) ON DELETE CASCADE,
    version_id       INTEGER NOT NULL REFERENCES set_versions(id) ON DELETE CASCADE,
    spotify_user_id  TEXT NOT NULL,
    status           TEXT NOT NULL CHECK (status IN ('creating', 'paused', 'completed', 'failed')),
    request          TEXT NOT NULL,                -- JSON: name, description, public, plan (track ids in order)
    spotify_id       TEXT,                         -- NULL until Spotify confirms the playlist
    items_done       INTEGER NOT NULL DEFAULT 0,
    snapshot_id      TEXT,
    refused          TEXT NOT NULL DEFAULT '[]',   -- JSON: track ids Spotify did not take
    note             TEXT,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL,
    completed_at     TEXT
);
CREATE INDEX idx_set_runs_set ON set_runs(set_id, created_at);

CREATE TABLE set_join_ratings (                    -- what the user heard, kept with the figures of that moment
    spotify_user_id  TEXT NOT NULL REFERENCES spotify_users(spotify_id) ON DELETE CASCADE,
    set_id           INTEGER NOT NULL REFERENCES sets(id) ON DELETE CASCADE,
    from_track       TEXT NOT NULL,
    to_track         TEXT NOT NULL,
    worked           INTEGER NOT NULL CHECK (worked IN (0, 1)),
    parts            TEXT NOT NULL,                -- JSON: tempo, key, sound, mood, genre, raw
    engine           TEXT NOT NULL,
    created_at       TEXT NOT NULL,
    PRIMARY KEY (spotify_user_id, set_id, from_track, to_track)
);
