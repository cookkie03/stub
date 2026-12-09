-- Per-playlist proposal counts (Inbox list, Settings, Board meta) scanned the whole table twice per playlist.
CREATE INDEX IF NOT EXISTS idx_proposals_source ON proposals(source_playlist_id, status);
CREATE INDEX IF NOT EXISTS idx_proposals_target ON proposals(target_playlist_id, status);
