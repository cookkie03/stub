-- D042: per-track override of move vs copy. NULL follows the Inbox's remove_after_move; 1 keeps a copy; 0 moves.
ALTER TABLE proposals ADD COLUMN keep_in_source INTEGER;
