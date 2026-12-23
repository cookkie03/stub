-- D050: tags get a taxonomy (category, parent, aliases) and say what produced them; artists and dates become data of
-- their own. The rows derived from existing tracks are filled by catalog.refresh() right after the migration.
CREATE TABLE tags (
    tag_name  TEXT PRIMARY KEY,
    category  TEXT NOT NULL,
    parent    TEXT REFERENCES tags(tag_name) ON DELETE SET NULL,
    source    TEXT NOT NULL DEFAULT 'preset' CHECK (source IN ('preset', 'model', 'user'))
);
CREATE INDEX idx_tags_parent ON tags(parent);

CREATE TABLE tag_aliases (
    alias     TEXT PRIMARY KEY,
    tag_name  TEXT NOT NULL REFERENCES tags(tag_name) ON DELETE CASCADE,
    source    TEXT NOT NULL DEFAULT 'preset' CHECK (source IN ('preset', 'user'))
);

-- confidence keeps its meaning per source (see taxonomy.CONFIDENCE); similarity is CLAP's raw cosine. NULL = not recorded.
ALTER TABLE track_tags ADD COLUMN similarity REAL;
ALTER TABLE track_tags ADD COLUMN model_version TEXT;
UPDATE track_tags SET model_version = (SELECT analyzer_version FROM track_audio_features f WHERE f.track_id = track_tags.track_id)
WHERE is_manual = 0;

-- An artist is a Spotify id; the name is only its label. 'name:…' stands in when Spotify gives no id.
CREATE TABLE artists (
    artist_id   TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE track_artists (
    track_id   TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    artist_id  TEXT NOT NULL REFERENCES artists(artist_id) ON DELETE CASCADE,
    position   INTEGER NOT NULL,
    role       TEXT NOT NULL CHECK (role IN ('primary', 'featured', 'contributor')),
    PRIMARY KEY (track_id, artist_id)
);
CREATE INDEX idx_track_artists_artist ON track_artists(artist_id);

-- release_date stays as Spotify sent it: the date of this edition. The rest says how much it can be trusted.
ALTER TABLE tracks ADD COLUMN release_precision TEXT CHECK (release_precision IN ('year', 'month', 'day'));
ALTER TABLE tracks ADD COLUMN album_id TEXT;
ALTER TABLE tracks ADD COLUMN album_type TEXT;         -- album | single | compilation, NULL until re-read from Spotify
ALTER TABLE tracks ADD COLUMN release_year INTEGER;    -- of this edition
ALTER TABLE tracks ADD COLUMN recording_year INTEGER;  -- best known year of this recording, never later than release_year
ALTER TABLE tracks ADD COLUMN recording_source TEXT CHECK (recording_source IN ('release_date', 'isrc'));
ALTER TABLE tracks ADD COLUMN version_kind TEXT;       -- remix, live, remaster…: from the title, NULL when it says nothing
ALTER TABLE tracks ADD COLUMN catalog_version INTEGER NOT NULL DEFAULT 0;
CREATE INDEX idx_tracks_recording_year ON tracks(recording_year);
