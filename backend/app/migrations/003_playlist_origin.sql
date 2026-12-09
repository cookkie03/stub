-- Who made a playlist (D034): 'mine', 'spotify' (made for you, often saved as a copy you own) or 'others'.
-- origin_source 'manual' pins a user's correction against the sync heuristic, like role_source.
-- contributors: distinct users that added the current items; NULL until the items were read with added_by.
ALTER TABLE playlists ADD COLUMN origin TEXT NOT NULL DEFAULT 'mine' CHECK (origin IN ('mine', 'spotify', 'others'));
ALTER TABLE playlists ADD COLUMN origin_source TEXT NOT NULL DEFAULT 'auto' CHECK (origin_source IN ('auto', 'manual'));
ALTER TABLE playlists ADD COLUMN contributors INTEGER;
ALTER TABLE playlist_items ADD COLUMN added_by TEXT;
UPDATE playlists SET origin = CASE WHEN is_owned = 1 OR kind = 'liked' THEN 'mine' ELSE 'others' END;
UPDATE playlists SET contributors = 1 WHERE kind = 'liked';
