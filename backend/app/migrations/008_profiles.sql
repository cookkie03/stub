-- Display names of the people behind a playlist (owners, collaborators), as Spotify shows them. A NULL name
-- is a lookup that failed: it is retried after a week instead of on every sync.
CREATE TABLE spotify_profiles (
  spotify_id   TEXT PRIMARY KEY,
  display_name TEXT,
  fetched_at   TEXT NOT NULL
);
