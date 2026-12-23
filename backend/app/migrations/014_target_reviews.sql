-- D056: tracks already in a Target can be reviewed. A review is a proposal whose source is that Target; one whose Target
-- is the source itself means "keep it here" and ends as 'confirmed', which writes nothing to Spotify.
ALTER TABLE proposals ADD COLUMN kind TEXT NOT NULL DEFAULT 'intake' CHECK (kind IN ('intake', 'review'));
CREATE INDEX idx_proposals_kind ON proposals(spotify_user_id, kind, status);

-- What is known about each track in each Target. 'imported' only says Spotify has it there: it is never read as a choice.
CREATE VIEW target_memberships AS
SELECT p.spotify_user_id, m.track_id, m.playlist_id AS target_playlist_id,
       CASE WHEN d.status IS NULL THEN 'imported' WHEN d.status = 'confirmed' THEN 'confirmed' ELSE 'assigned' END AS state,
       d.decided_at
FROM (SELECT DISTINCT track_id, playlist_id FROM playlist_items) m
JOIN playlists p ON p.id = m.playlist_id AND p.role = 'target' AND p.removed_remotely_at IS NULL
LEFT JOIN (SELECT spotify_user_id, track_id, target_playlist_id, status, MAX(COALESCE(decided_at, updated_at)) AS decided_at
           FROM proposals
           WHERE status IN ('approved', 'applied', 'confirmed') OR (status = 'skipped' AND apply_note = 'ALREADY_IN_TARGET')
           GROUP BY spotify_user_id, track_id, target_playlist_id) d
  ON d.spotify_user_id = p.spotify_user_id AND d.track_id = m.track_id AND d.target_playlist_id = m.playlist_id;
