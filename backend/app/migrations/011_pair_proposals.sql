-- D053: a proposal is one (track, source, Target) triple, decided on its own. SQLite cannot change a UNIQUE or a
-- CHECK in place, so both tables are rebuilt with every row and every id kept.
--
-- status: 'replaced' = the user picked another Target from this card (replaced_by); 'ignored' = pending, but its track
-- is suppressed (D055); 'confirmed' = the track stays where it is (D056). The last two are declared here so that
-- later migrations do not rebuild the table again.
CREATE TABLE proposals_v11 (
    id                  INTEGER PRIMARY KEY,
    spotify_user_id     TEXT NOT NULL REFERENCES spotify_users(spotify_id) ON DELETE CASCADE,
    track_id            TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    source_playlist_id  INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    target_playlist_id  INTEGER REFERENCES playlists(id) ON DELETE SET NULL,
    choice              INTEGER,           -- 1 = the engine's first choice for this track; NULL = picked by the user
    confidence          INTEGER,           -- this pair's own figure; NULL when the engine never scored it
    match_reasons       TEXT NOT NULL DEFAULT '[]',
    alternatives        TEXT NOT NULL DEFAULT '[]',  -- the next best Targets, [{"playlist_id":..,"confidence":..}]
    status              TEXT NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending', 'approved', 'rejected', 'applied', 'skipped', 'replaced', 'ignored', 'confirmed')),
    keep_in_source      INTEGER,           -- NULL follows the Inbox's switch; 1 keeps a copy; 0 moves
    replaced_by         INTEGER,           -- the proposal approved in place of this one
    replaced_was        TEXT,              -- what that proposal's status was before; NULL if this choice created it
    removal             TEXT CHECK (removal IN ('queued', 'done', 'skipped')),  -- taking the track out of its source
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    decided_at          TEXT,
    applied_at          TEXT,
    apply_note          TEXT,
    UNIQUE (spotify_user_id, track_id, source_playlist_id, target_playlist_id)
);
INSERT INTO proposals_v11(id, spotify_user_id, track_id, source_playlist_id, target_playlist_id, choice, confidence, match_reasons,
                          alternatives, status, keep_in_source, created_at, updated_at, decided_at, applied_at, apply_note)
SELECT id, spotify_user_id, track_id, source_playlist_id, target_playlist_id, 1, confidence, match_reasons,
       alternatives, status, keep_in_source, created_at, updated_at, decided_at, applied_at, apply_note
FROM proposals;
DROP TABLE proposals;
ALTER TABLE proposals_v11 RENAME TO proposals;
CREATE INDEX idx_proposals_queue ON proposals(spotify_user_id, status, choice, confidence DESC);
CREATE INDEX idx_proposals_source ON proposals(source_playlist_id, status, track_id);
CREATE INDEX idx_proposals_target ON proposals(target_playlist_id, status);

-- Decisions gain their source. One made before this migration covered every Inbox the track was in (D042), so it is
-- written once per matching proposal; without one the source stays NULL and the decision still holds for every source.
CREATE TABLE decisions_v11 (
    id                  INTEGER PRIMARY KEY,
    spotify_user_id     TEXT NOT NULL,
    track_id            TEXT NOT NULL,
    source_playlist_id  INTEGER REFERENCES playlists(id) ON DELETE CASCADE,
    target_playlist_id  INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    decision            TEXT NOT NULL CHECK (decision IN ('approved', 'rejected')),
    decided_at          TEXT NOT NULL
);
INSERT INTO decisions_v11(spotify_user_id, track_id, source_playlist_id, target_playlist_id, decision, decided_at)
SELECT d.spotify_user_id, d.track_id, p.source_playlist_id, d.target_playlist_id, d.decision, d.decided_at
FROM decisions d
LEFT JOIN proposals p ON p.spotify_user_id = d.spotify_user_id AND p.track_id = d.track_id
                     AND p.target_playlist_id = d.target_playlist_id
                     AND ((d.decision = 'rejected' AND p.status = 'rejected')
                       OR (d.decision = 'approved' AND p.status IN ('approved', 'applied', 'skipped')))
ORDER BY d.id, p.id;
DROP TABLE decisions;
ALTER TABLE decisions_v11 RENAME TO decisions;
CREATE UNIQUE INDEX idx_decisions_pair
    ON decisions(spotify_user_id, track_id, COALESCE(source_playlist_id, 0), target_playlist_id);
