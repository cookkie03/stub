-- D055: what a rejection covers and what it does to the source. Rejections made so far covered one pair and left the
-- track where it was, so NULL reads as "this proposal only".
ALTER TABLE proposals ADD COLUMN reject_scope TEXT CHECK (reject_scope IN ('proposal', 'track'));

-- Tracks the user told Stub to stop proposing. Separate from the rejections: "not here" is not "not at all".
CREATE TABLE track_suppressions (
    spotify_user_id  TEXT NOT NULL REFERENCES spotify_users(spotify_id) ON DELETE CASCADE,
    track_id         TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    created_at       TEXT NOT NULL,
    PRIMARY KEY (spotify_user_id, track_id)
);
