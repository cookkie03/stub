# Database Schema (SQLite) — Spotify Curator

> **STATUS: v1 FROZEN** (D024, `PRAGMA user_version = 2`).
> The source of truth is the DDL in `backend/app/migrations/`. This document explains it; it doesn't duplicate it column by column.
> Every future change is a new `00N_*.sql` migration, never an edit to an existing one.

## Runtime

- File: `data/curator.db` in the `curator-data` Docker volume, `0600` permissions (D020).
- `journal_mode=WAL`, `foreign_keys=ON`, `busy_timeout` 30 s; one connection per request (`Database.session()`: commit or rollback).
- Migrations are applied at startup by `Database.initialize()` in numeric order. `002_migrate_legacy.sql` runs only on a prototype DB (`user_version = 0` with `spotify_tracks`): the legacy tables are renamed `legacy_*`, copied into v1 and kept. Test: `tests/test_migrations.py`.
- Daily backup with SQLite's backup API into `data/backups/`, keeping the latest 3, `integrity_check` on restore (`backend/app/backup.py`).

## Entity map

```text
spotify_users ─1:N─ playlists ─1:N─ playlist_items ─N:1─ tracks ─1:1─ track_audio_features
      │                 │  (role: target|intake|archive)       ├─1:N─ track_tags        (manual + models)
      │                 │                                       ├─1:N─ track_embeddings  (CLAP, per model)
      │                 │                                       └─1:1─ audio_analysis_runs (worker queue)
      │                 └──────────────┐
      └─1:N─ proposals ─N:1─ tracks    │   proposals.source_playlist_id / target_playlist_id → playlists
      └─1:N─ decisions (history of approvals and rejections, used by matching)
      └─1:N─ sync_runs, sync_conflicts_log (audit trail of sync and apply)
oauth_pending (PKCE in progress)   tag_vocabulary (CLAP prompts)   job_locks
```

## Tables

| Table | Purpose | Keys and constraints | Written by |
|---|---|---|---|
| `spotify_users` | Profile and OAuth token (the only copy, D020) | PK `spotify_id`; `email` always NULL (scope not requested) | `auth.complete`, refresh |
| `oauth_pending` | `state` → PKCE `verifier`, `flow` web/manual, TTL 15 min | PK `state` | `auth.start` |
| `tracks` | Spotify metadata of the track | PK Spotify id; `isrc` index; `artists` string + `artists_json`; `release_date` as received with `release_precision`; `release_year`, `recording_year` with `recording_source`, `version_kind`, derived under `catalog_version` (D050); `album_id`, `album_type` | `sync.upsert_track` |
| `artists`, `track_artists` | Who is on a track: Spotify id, name, position, role (D050) | PK `artist_id` (`name:…` for local files without an id); role primary/featured/contributor | `catalog.derive`, on sync |
| `playlists` | Playlists and Liked Songs (`kind='liked'`, `spotify_id='liked'`) with a role | UNIQUE (`spotify_user_id`, `spotify_id`); `role`, `role_source` auto/manual, `remove_after_move`, `profile_override` JSON, `snapshot_id`, `removed_remotely_at`; `origin` mine/spotify/others with `origin_source` auto/manual and `contributors` (D034, migration 003) | sync, `PATCH /api/playlists` |
| `playlist_items` | Contents by position | PK (`playlist_id`, `position`); `last_seen_sync`; `added_by` (user id, `''` when Spotify doesn't say, NULL if read before 003) | sync (replaced per snapshot) |
| `sync_runs` | One row per sync: counters and error | `trigger` manual/scheduler, `status` | `sync.run_sync` |
| `track_audio_features` | Essentia: BPM, key, Camelot, LUFS, LRA, danceability, instrumentalness, top 5 genres and moods | PK `track_id`; BPM and Camelot indexes; `analyzer_version` | audio worker |
| `track_tags` | Tags with source and confidence | `model_source` manual / clap_zero_shot / essentia_effnet / essentia; UNIQUE (track, tag, source); `similarity` is the raw CLAP cosine, `model_version` the analyzer; what `confidence` means depends on the source (`taxonomy.CONFIDENCE`) | worker, user |
| `feedback_events`, view `feedback` | What the user says about tracks, tags and Target fit (D052) | append-only by trigger; the view holds the last event of each subject unless withdrawn; `recording` = ISRC or id | `POST /api/tracks/{id}/feedback` |
| `tags`, `tag_aliases` | Taxonomy: category, parent, other names (D050) | PK `tag_name`, PK `alias`; `source` preset/model/user, a user's edit wins | seed, worker, `PUT /api/taxonomy/tags/{name}` |
| `track_embeddings` | Normalized little-endian float32 embeddings | PK (`track_id`, `model_name`); v1: `clap-laion-music`, 512 dimensions | worker |
| `audio_analysis_runs` | Analysis queue and log | UNIQUE `track_id`; `status` queued/streaming/analyzed/failed/unmatched, `priority` (Intake 10), `attempts`, `next_attempt_at`, `peak_rss_mb` | sync (enqueues), worker |
| `tag_vocabulary` | Zero-shot vocabulary: tag, category, CLAP prompt | PK `tag_name`; `source` preset/user | seed, `PUT /api/vocabulary` |
| `proposals` | Triage queue | One row per track, source and Target (D053). UNIQUE (user, track, source, Target); `choice` place in the ranking, NULL if the user picked the Target; `status` pending/approved/rejected/applied/skipped/replaced (with `replaced_by`); `confidence` 0–100, `match_reasons`, `alternatives`; `removal` queued/done/skipped; `revision` guards against stale corrections; `reject_scope` proposal/track; `kind` intake/review | `proposals.regenerate`, UI, apply |
| `decisions` | Current decision per (track, source, Target): rejected pairs don't come back | UNIQUE (user, track, source, Target); a NULL source, from before migration 011, holds for every Inbox | `PATCH /api/proposals` |
| `decision_events` | Append-only decision history (D054): origin (`agent` through the MCP server, D060), previous and new status, time. `detail.op` holds the id the device gave the request and the revisions before it, so a request sent twice lands once (D061). No foreign keys; triggers refuse UPDATE and DELETE | index on (user, track, source, Target) | `decision_events.record` |
| `track_suppressions` | Tracks the user told Stub to stop proposing (D055) | PRIMARY KEY (user, track) | `suppression.py` |
| `target_memberships` | View: each track in each Target as `imported`, `assigned` or `confirmed`, with the decision date (D056) | derived from `playlist_items` and `proposals` | read by `reviews.py` |
| `sync_conflicts_log` | Apply audit: ALREADY_IN_TARGET, REMOVED_FROM_SOURCE, SNAPSHOT_CHANGED, NOT_OWNED, REMOTE_ERROR | `resolution` SKIPPED/APPLIED/RETRY, `detail` JSON | `apply.apply_approved` |
| `job_locks` | Cross-process locks with expiry | PK `name` | scheduler |

## Sets (v18, D058)

| Table | Contents |
|---|---|
| `sets` | One row per set: name, description, `status` draft/creating/paused/created, the playlist it became, `revision` against edits from two windows |
| `set_versions` | Number, brief as JSON, seed, engine version. A new one per rebuild, and per edit of an older or already created version |
| `set_items` | Position, track, pinned, `how` (chosen/swapped/added), and a copy of title and artist, so a set stays readable without its tracks |
| `set_runs` | The audit log of each creation: the frozen plan, items done, tracks Spotify refused, note, times |
| `set_join_ratings` | Two tracks, whether the join worked, and its cost parts at that moment |

## Doubles (v15, D057)

| Table | Contents |
|---|---|
| `double_scope` | Where to look, per playlist: skip, protect, change. No row means the default for its role |
| `double_choices` | Copies marked to leave: playlist, track and nth occurrence |
| `double_kept` | "Keep them all": group key and the playlists it was decided for; a new playlist reopens it |
| `double_runs` | One row per removal or restore: `status` running/paused/completed/failed, `restores` links back |
| `double_run_items` | The audit log: action remove/readd/restore, real position, former date and adder, status and reason. No foreign keys, so it outlives playlists and tracks |

## Evidence from the samples (D024)

- **yt-dlp** (`docs/samples/ytdlp/`, 20 tracks, metadata only): 20/20 matched; no track with chapters; subtitles on 7/20 (mostly official videos); structured music metadata (`artist`/`track`/`album`) on only 2/20. Lyrics and chapters therefore do **not** enter the v1 schema: they aren't a reliable source. Of the video only `ytdlp_video_id`, `source_title` and `match_score` are kept. Signed URLs and headers are never saved: they contain the host's IP.
- **Models** (`docs/samples/models/`, `docs/eval/audio-benchmark.md`): the real output matches the columns of `track_audio_features`. EffNet top 5 genres and moods as JSON, CLAP tags in `track_tags`, 512-dimension embeddings.
- **Spotify**: the shapes of the 2026 API (`/playlists/{id}/items` with an `item` field, `/me/library`) are covered by the fake and the tests. Sampling real payloads (`backend/scripts/sample_payloads.py` → `docs/samples/spotify/`) runs after the OAuth consent (H2). If needed fields turn up, they're added with migration `003`.

## Manual YouTube sources (v10)

`track_manual_audio_sources` holds the active per-track YouTube override (video ID,
previewed title and UTC selection time). Sync leaves it in place. The worker snapshots
the selection when it claims a run and uses it on automatic backoff retries. Selecting,
replacing, retrying or removing a source queues a new run ID so a superseded worker
cannot write results. Removing the override queues the usual automatic search.

`track_audio_features.source_mode` records which selection method produced the
stored features. Existing features default to `automatic`. The ID, title and
`analyzed_at` on those features describe the last successful analysis, which
remains available while a new attempt is queued or if it fails.
