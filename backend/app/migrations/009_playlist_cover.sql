-- #10: the playlist's cover, as Spotify returns it with the playlist list (nothing extra to fetch). Liked Songs has none.
ALTER TABLE playlists ADD COLUMN image_url TEXT;
