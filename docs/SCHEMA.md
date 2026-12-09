# Schema del database (SQLite) — Spotify Curator

> **STATO: v1 CONGELATO** (D024, `PRAGMA user_version = 2`).
> La fonte di verità è la DDL in `backend/app/migrations/`. Questo documento la spiega; non la duplica colonna per colonna.
> Ogni modifica futura è una nuova migrazione `00N_*.sql`, mai una modifica di quelle esistenti.

## Runtime

- File: `data/curator.db` nel volume Docker `curator-data`, permessi `0600` (D020).
- `journal_mode=WAL`, `foreign_keys=ON`, `busy_timeout` 30 s; una connessione per richiesta (`Database.session()`: commit o rollback).
- Migrazioni applicate all'avvio da `Database.initialize()` in ordine numerico. `002_migrate_legacy.sql` gira solo su un DB del prototipo (`user_version = 0` con `spotify_tracks`): le tabelle legacy vengono rinominate `legacy_*`, copiate in v1 e conservate. Test: `tests/test_migrations.py`.
- Backup giornaliero con la backup API di SQLite in `data/backups/`, rotazione 7, `integrity_check` al restore (`backend/app/backup.py`).

## Mappa delle entità

```text
spotify_users ─1:N─ playlists ─1:N─ playlist_items ─N:1─ tracks ─1:1─ track_audio_features
      │                 │  (role: target|intake|archive)       ├─1:N─ track_tags        (manuali + modelli)
      │                 │                                       ├─1:N─ track_embeddings  (CLAP, per modello)
      │                 │                                       └─1:1─ audio_analysis_runs (coda del worker)
      │                 └──────────────┐
      └─1:N─ proposals ─N:1─ tracks    │   proposals.source_playlist_id / target_playlist_id → playlists
      └─1:N─ decisions (storico approvazioni e rifiuti, usato dal matching)
      └─1:N─ sync_runs, sync_conflicts_log (audit trail di sync e apply)
oauth_pending (PKCE in corso)   tag_vocabulary (prompt CLAP)   job_locks
```

## Tabelle

| Tabella | Scopo | Chiavi e vincoli | Scritta da |
|---|---|---|---|
| `spotify_users` | Profilo e token OAuth (unica copia, D020) | PK `spotify_id`; `email` sempre NULL (scope non richiesto) | `auth.complete`, refresh |
| `oauth_pending` | `state` → `verifier` PKCE, `flow` web/manual, TTL 15 min | PK `state` | `auth.start` |
| `tracks` | Metadati Spotify del brano | PK id Spotify; indice `isrc`; `artists` stringa + `artists_json` | `sync.upsert_track` |
| `playlists` | Playlist e Brani piaciuti (`kind='liked'`, `spotify_id='liked'`) con ruolo | UNIQUE (`spotify_user_id`, `spotify_id`); `role`, `role_source` auto/manual, `remove_after_move`, `profile_override` JSON, `snapshot_id`, `removed_remotely_at`; `origin` mine/spotify/others con `origin_source` auto/manual e `contributors` (D034, migrazione 003) | sync, `PATCH /api/playlists` |
| `playlist_items` | Contenuto per posizione | PK (`playlist_id`, `position`); `last_seen_sync`; `added_by` (id utente, `''` se Spotify non lo indica, NULL se letto prima della 003) | sync (sostituzione per snapshot) |
| `sync_runs` | Un record per sync: contatori ed errore | `trigger` manual/scheduler, `status` | `sync.run_sync` |
| `track_audio_features` | Essentia: BPM, chiave, Camelot, LUFS, LRA, danceability, instrumentalness, generi top 5 e mood | PK `track_id`; indici BPM e Camelot; `analyzer_version` | worker audio |
| `track_tags` | Tag con fonte e confidenza | `model_source` manual / clap_zero_shot / essentia_effnet / essentia; UNIQUE (traccia, tag, fonte) | worker, utente |
| `track_embeddings` | Embedding float32 little-endian normalizzati | PK (`track_id`, `model_name`); v1: `clap-laion-music`, 512 dimensioni | worker |
| `audio_analysis_runs` | Coda e log dell'analisi | UNIQUE `track_id`; `status` queued/streaming/analyzed/failed/unmatched, `priority` (Intake 10), `attempts`, `next_attempt_at`, `peak_rss_mb` | sync (accoda), worker |
| `tag_vocabulary` | Vocabolario zero-shot: tag, categoria, prompt CLAP | PK `tag_name`; `source` preset/user | seed, `PUT /api/vocabulary` |
| `proposals` | Coda di triage | UNIQUE (utente, traccia, sorgente); `status` pending/approved/rejected/applied/skipped; `confidence` 0–100, `match_reasons`, `alternatives` | `proposals.regenerate`, UI, apply |
| `decisions` | Storico per (traccia, Target): le coppie rifiutate non tornano | UNIQUE (utente, traccia, Target) | `PATCH /api/proposals` |
| `sync_conflicts_log` | Audit dell'apply: ALREADY_IN_TARGET, REMOVED_FROM_SOURCE, SNAPSHOT_CHANGED, NOT_OWNED, REMOTE_ERROR | `resolution` SKIPPED/APPLIED/RETRY, `detail` JSON | `apply.apply_approved` |
| `job_locks` | Lock con scadenza fra processi | PK `name` | scheduler |

## Evidenze dai campioni (D024)

- **yt-dlp** (`docs/samples/ytdlp/`, 20 brani, solo metadati): 20/20 match; nessun brano con capitoli; sottotitoli in 7/20 (perlopiù video ufficiali); metadati musicali strutturati (`artist`/`track`/`album`) solo in 2/20. Testi e capitoli quindi **non** entrano nello schema v1: non sono una fonte affidabile. Del video si conservano solo `ytdlp_video_id`, `source_title` e `match_score`. URL firmati e header non vengono mai salvati: contengono l'IP dell'host.
- **Modelli** (`docs/samples/models/`, `docs/eval/audio-benchmark.md`): l'output reale corrisponde alle colonne di `track_audio_features`. Generi EffNet top 5 e mood in JSON, tag CLAP in `track_tags`, embedding a 512 dimensioni.
- **Spotify**: le forme dell'API 2026 (`/playlists/{id}/items` con campo `item`, `/me/library`) sono coperte dal fake e dai test. Il campionamento dei payload reali (`backend/scripts/sample_payloads.py` → `docs/samples/spotify/`) gira dopo il consenso OAuth (H2). Se emergono campi necessari, si aggiungono con la migrazione `003`.
