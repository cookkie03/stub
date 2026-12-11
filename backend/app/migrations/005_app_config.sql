-- Configuration set from the UI (D040): the Spotify app Client ID, so no .env is needed.
CREATE TABLE IF NOT EXISTS app_config (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
