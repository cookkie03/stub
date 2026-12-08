-- Copy the prototype tables (renamed legacy_* by the runner) into schema v1.
-- Runs only when legacy tables exist. legacy_* tables are kept for audit (no data loss).

INSERT INTO spotify_users(spotify_id, display_name, email, image_url, access_token, refresh_token, expires_at, scopes, created_at, updated_at)
SELECT spotify_id, display_name, NULL, image_url, access_token, refresh_token, expires_at, scopes, updated_at, updated_at
FROM legacy_spotify_users;

INSERT INTO tracks(id, title, artists, artists_json, album_name, album_artwork_url, duration_ms, spotify_uri, created_at, updated_at)
SELECT spotify_track_id, MAX(name), MAX(artists), '[]', MAX(album_name), MAX(artwork_url), MAX(duration_ms), MAX(uri),
       COALESCE(MIN(added_at), strftime('%Y-%m-%dT%H:%M:%SZ', 'now')), strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
FROM legacy_spotify_tracks GROUP BY spotify_track_id;

-- Liked Songs pseudo-playlist per user that had saved tracks.
INSERT INTO playlists(spotify_user_id, spotify_id, kind, name, owner_id, is_owned, role, item_total, created_at, updated_at)
SELECT u.spotify_id, 'liked', 'liked', 'Brani piaciuti', u.spotify_id, 1, 'intake', 0,
       strftime('%Y-%m-%dT%H:%M:%SZ', 'now'), strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
FROM legacy_spotify_users u;

-- snapshot_id is cleared so the first v1 sync re-reads every playlist.
INSERT INTO playlists(spotify_user_id, spotify_id, kind, name, owner_name, role, snapshot_id, item_total, last_seen_sync, created_at, updated_at)
SELECT spotify_user_id, spotify_playlist_id, 'playlist', name, owner_name, 'intake', NULL, item_total, last_seen_sync,
       strftime('%Y-%m-%dT%H:%M:%SZ', 'now'), strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
FROM legacy_spotify_playlists
WHERE spotify_user_id IN (SELECT spotify_id FROM spotify_users);

INSERT INTO playlist_items(playlist_id, position, track_id, added_at, last_seen_sync)
SELECT p.id, i.position, i.spotify_track_id, i.added_at, i.last_seen_sync
FROM legacy_spotify_playlist_items i
JOIN playlists p ON p.spotify_user_id = i.spotify_user_id AND p.spotify_id = i.spotify_playlist_id
WHERE i.spotify_track_id IN (SELECT id FROM tracks);

INSERT INTO sync_runs(id, spotify_user_id, started_at, completed_at, status, saved_tracks, playlists, playlist_items, error)
SELECT id, spotify_user_id, started_at, completed_at, CASE status WHEN 'running' THEN 'failed' ELSE status END,
       saved_tracks, playlists, playlist_items, error
FROM legacy_sync_runs;

-- Real (Spotify-backed) proposals keep their decision; demo seeds stay only in legacy_proposals.
INSERT INTO proposals(spotify_user_id, track_id, source_playlist_id, target_playlist_id, confidence, match_reasons,
                      status, created_at, updated_at, applied_at, apply_note)
SELECT lp.spotify_user_id, lp.spotify_track_id, liked.id,
       (SELECT t.id FROM playlists t WHERE t.spotify_user_id = lp.spotify_user_id AND t.name = lp.destination LIMIT 1),
       lp.confidence, '["migrato dal prototipo"]',
       CASE WHEN lp.applied_at IS NOT NULL THEN 'applied' ELSE lp.status END,
       lp.created_at, lp.created_at, lp.applied_at, 'legacy:' || lp.id
FROM legacy_proposals lp
JOIN playlists liked ON liked.spotify_user_id = lp.spotify_user_id AND liked.kind = 'liked'
WHERE lp.spotify_track_id IN (SELECT id FROM tracks);
