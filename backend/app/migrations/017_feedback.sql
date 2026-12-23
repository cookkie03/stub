-- D052: what the user says about tracks, as events that are only ever added. No foreign keys on purpose: the history
-- outlives a track or a Target that goes away.
CREATE TABLE feedback_events (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    spotify_user_id     TEXT NOT NULL,
    track_id            TEXT NOT NULL,     -- the version it was said of
    recording           TEXT NOT NULL,     -- its ISRC, else its id: what it holds for
    target_playlist_id  INTEGER,           -- only for what is said of a track in one Target
    kind                TEXT NOT NULL,     -- feedback.KINDS
    subject             TEXT NOT NULL DEFAULT '',  -- the tag or the reason, when the kind has one
    value               TEXT,              -- NULL withdraws the statement: back to not rated
    origin              TEXT NOT NULL,     -- library, deck, settings
    context             TEXT NOT NULL DEFAULT '{}',  -- versions of the rules, the weights and the analysis at that time
    created_at          TEXT NOT NULL
);
CREATE INDEX idx_feedback_subject ON feedback_events(spotify_user_id, recording, target_playlist_id, kind, subject, id);

CREATE TRIGGER feedback_events_no_update BEFORE UPDATE ON feedback_events
BEGIN SELECT RAISE(ABORT, 'feedback_events is append-only'); END;
CREATE TRIGGER feedback_events_no_delete BEFORE DELETE ON feedback_events
BEGIN SELECT RAISE(ABORT, 'feedback_events is append-only'); END;

-- What holds now. A withdrawn statement is not here, so a missing row always means "not rated".
CREATE VIEW feedback AS
SELECT * FROM feedback_events
WHERE id IN (SELECT MAX(id) FROM feedback_events GROUP BY spotify_user_id, recording, target_playlist_id, kind, subject)
  AND value IS NOT NULL;
