-- D041: an apply moves, not copies. Inboxes Stub can edit (yours, and Liked Songs) remove a track once it lands
-- in its Target. Playlists you don't own can only be copied from; Spotify refuses the removal.
UPDATE playlists SET remove_after_move = 1 WHERE role = 'intake' AND (is_owned = 1 OR kind = 'liked');
