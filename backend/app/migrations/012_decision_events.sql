-- D054: every decision and correction is an event that is only ever added. proposals.status stays the current state.
-- No foreign keys on purpose: the history outlives the proposal, and a cascade would have to delete from it.
CREATE TABLE decision_events (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    spotify_user_id     TEXT NOT NULL,
    proposal_id         INTEGER,           -- NULL when the proposal was already gone at migration time
    track_id            TEXT NOT NULL,
    source_playlist_id  INTEGER,           -- NULL for a decision older than D053 that matched no proposal
    target_playlist_id  INTEGER NOT NULL,
    origin              TEXT NOT NULL,     -- deck, history, undo: the user; apply, migration: the system
    previous_status     TEXT,
    status              TEXT NOT NULL,
    detail              TEXT NOT NULL DEFAULT '{}',
    created_at          TEXT NOT NULL
);
CREATE INDEX idx_decision_events_pair ON decision_events(spotify_user_id, track_id, source_playlist_id, target_playlist_id, id);

-- Counts the status changes of a proposal, so a correction made from a stale screen is refused.
ALTER TABLE proposals ADD COLUMN revision INTEGER NOT NULL DEFAULT 0;

INSERT INTO decision_events(spotify_user_id, proposal_id, track_id, source_playlist_id, target_playlist_id, origin,
                            previous_status, status, detail, created_at)
SELECT * FROM (
    -- An applied or skipped proposal was approved first: two events when the time of the decision is known.
    SELECT spotify_user_id, id, track_id, source_playlist_id, target_playlist_id, 'migration', NULL,
           CASE WHEN status IN ('applied', 'skipped') THEN 'approved' ELSE status END AS status, '{}', COALESCE(decided_at, updated_at) AS at
    FROM proposals WHERE status IN ('approved', 'rejected', 'replaced') AND target_playlist_id IS NOT NULL
                      OR status IN ('applied', 'skipped') AND decided_at IS NOT NULL AND target_playlist_id IS NOT NULL
    UNION ALL
    SELECT spotify_user_id, id, track_id, source_playlist_id, target_playlist_id, 'migration', 'approved',
           status, json_object('note', apply_note), COALESCE(applied_at, updated_at)
    FROM proposals WHERE status IN ('applied', 'skipped') AND target_playlist_id IS NOT NULL
    UNION ALL
    SELECT d.spotify_user_id, NULL, d.track_id, d.source_playlist_id, d.target_playlist_id, 'migration', NULL, d.decision, '{}', d.decided_at
    FROM decisions d WHERE NOT EXISTS (SELECT 1 FROM proposals p WHERE p.spotify_user_id = d.spotify_user_id
        AND p.track_id = d.track_id AND p.target_playlist_id = d.target_playlist_id AND p.status != 'pending'
        AND (d.source_playlist_id IS NULL OR p.source_playlist_id = d.source_playlist_id))
) ORDER BY at, status IN ('applied', 'skipped');

CREATE TRIGGER decision_events_no_update BEFORE UPDATE ON decision_events
BEGIN SELECT RAISE(ABORT, 'decision_events is append-only'); END;
CREATE TRIGGER decision_events_no_delete BEFORE DELETE ON decision_events
BEGIN SELECT RAISE(ABORT, 'decision_events is append-only'); END;
