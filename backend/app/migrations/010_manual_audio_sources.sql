CREATE TABLE track_manual_audio_sources (
    track_id    TEXT PRIMARY KEY NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    video_id    TEXT NOT NULL,
    title       TEXT NOT NULL,
    selected_at TEXT NOT NULL
);

ALTER TABLE track_audio_features ADD COLUMN source_mode TEXT NOT NULL DEFAULT 'automatic'
    CHECK (source_mode IN ('automatic', 'manual'));
