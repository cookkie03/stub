# System Architecture — Spotify Curator

## Vision and Goal
**Spotify Curator** is a system for cataloguing, enriching and continuously curating a personal Spotify music library.

It moves past the "random playlist generator" paradigm: its core is the **ongoing upkeep of order in the library**, combining:
1. Bidirectional sync with Spotify (with advanced conflict handling).
2. A high-precision acoustic and semantic enrichment pipeline built on ephemeral audio streaming (`yt-dlp`) and multi-model classification (Essentia, CLAP, MERT, PENN).
3. A local/private web dashboard (on the Tailscale network) for AI-assisted sorting: tracks from temporary playlists (*Intake*) are moved into the permanent playlists (*Target*) through a rich taxonomy of technical, mood and feel tags.

---

## 1. Topology and Components

```text
                                  +---------------------------------------+
                                  |         Spotify Web API (2026)        |
                                  +---------------------------------------+
                                             ^                 |
                     (OAuth PKCE Token       |                 | (Playlists, Saved Tracks,
                      + Push Mutations)      |                 |  Snapshots, Items)
                                             v                 v
+------------------+             +---------------------------------------+
|  YouTube / Web   |             |            FASTAPI BACKEND            |
+------------------+             |                                       |
         | (yt-dlp stream)       |  +---------------------------------+  |
         v                       |  |   Spotify Auth & Token Manager  |  |
+------------------+             |  +---------------------------------+  |
|  RAM / shm Pipe  |             |  |   Bidirectional Sync Engine     |  |
| (ephemeral, no disk)|             |  +---------------------------------+  |
+------------------+             |  |   Ephemeral yt-dlp Audio Pipe   |  |
         |                       |  +---------------------------------+  |
         v                       |  |   Multi-Model Audio Classifier  |  |
+------------------+             |  |   (Essentia / CLAP / MERT/ PENN)|  |
| Feature & Embed. |             |  +---------------------------------+  |
|    Extractor     |             |  |   Curation & Matching Engine    |  |
+------------------+             |  +---------------------------------+  |
         |                       +---------------------------------------+
         | (Tags, Features,                          |
         |  Vector Embeddings)                       v
         +---------------------------->  +-----------------------+
                                         |     SQLite Database   |
                                         |     (curator.db)      |
                                         +-----------------------+
                                                     ^
                                                     | (REST / SSE)
                                                     v
                                         +-----------------------+
                                         |    REACT DASHBOARD    |
                                         |  (Target vs Intake)   |
                                         +-----------------------+
```

Agents such as Claude Code are a second client of the same HTTP API, through the MCP server at `/mcp`
(`backend/app/mcp_server.py`, D060, `docs/MCP.md`).

---

## 2. Spotify Authentication (pattern unified from `syncer`)

Single source: [`docs/AUTH.md`](AUTH.md), with the refinements of D019/D020 in `docs/DECISIONS.md`: tokens only in SQLite (no cache file), minimal scopes, redirect `https://stub.your-tailnet.ts.net/auth/callback` (web) and `http://127.0.0.1:8090/auth/callback` (manual flow).

---

## 3. Pipeline 1: Bidirectional Sync Spotify <-> Local Database

> **Changed by D016**: incremental pull from Spotify; push only of approved proposals, re-reading the snapshot before writing. The 3-way merge and reordering described below are out of v1 and stay as reference.

### Goal
Allow changes both from Spotify (desktop app, phone) and from the local curation dashboard, syncing state in both directions without data loss and resolving concurrent conflicts.

### Data Tracking & Snapshots
Spotify tracks playlists through:
- `snapshot_id`: an opaque alphanumeric string updated on every remote mutation.
- `added_at`: the UTC timestamp at which each track was added.
- The ordered list of tracks (`items`).

For each playlist the local database keeps:
- `last_synced_snapshot_id`: the `snapshot_id` at the time of the last completed sync.
- `local_version`: an integer counter incremented on every local mutation.
- `local_updated_at`: the UTC timestamp of the last local change.
- `pending_mutations`: an outbox table recording pending local actions (`ADD_TRACK`, `REMOVE_TRACK`, `REORDER_TRACK`, `UPDATE_METADATA`).

### 3-Way Reconciliation Algorithm (3-Way Merge)
On every sync cycle (started manually or by cron):

```text
[Base Snapshot (DB)] <------- Compare --------> [Current Remote (Spotify)]
         ^                                                  ^
         |                                                  |
      Compare                                           Resolve
         |                                                  |
         v                                                  v
[Local Working Copy (DB)] <--- Merge / LWW-Set ------> [Unified State]
```

1. **Change detection**:
   - **Has Spotify changed?** `remote_snapshot_id != last_synced_snapshot_id`.
   - **Has the local DB changed?** Rows in `pending_mutations`, or `local_version > last_synced_version`.

2. **Resolution scenarios**:
   - **Case A (remote changes only)**: `remote_snapshot_id` differs, no pending local mutations.
     * Action: fast-forward. The local DB updates the playlist's contents, picks up new tracks and updates `last_synced_snapshot_id`.
   - **Case B (local changes only)**: `remote_snapshot_id == last_synced_snapshot_id`, pending mutations present.
     * Action: push. Local changes are sent to Spotify (`POST /playlists/{id}/items` for additions, `DELETE /playlists/{id}/items` for removals). Spotify returns the new `snapshot_id`, which is saved in the DB.
   - **Case C (concurrent changes on both sides in the same cycle)**:
     * **Set membership**: an **LWW-Element-Set / 3-way set reconciliation** algorithm applies:
       - *New tracks added on Spotify*: imported into the local DB (never deleted).
       - *New tracks added locally*: inserted on Spotify.
       - *Tracks removed locally*: the local removal wins if the Spotify addition predates the last base sync; if instead the track was added on Spotify *during* the current interval (`added_at > last_sync_time`), it is kept to avoid accidental deletions.
     * **Track ordering**: if the order changed both remotely and locally, new additions are appended keeping their relative order; the reorder conflict event is saved in `sync_conflicts_log`.
     * **Audit trail**: every resolved conflict is logged with a detailed payload in `sync_conflicts_log`.

---

## 4. Pipeline 2: Extended Metadata, Ephemeral yt-dlp Audio & Multi-Model Classification

Requirement: zero storage. Audio flows from `yt-dlp` to `ffmpeg` through a pipe and stays only in RAM; features, tags and embeddings are persisted, never audio files (D005, D011, D018).

The same match feeds the deck's listening snippets (D038): `GET /api/tracks/{id}/snippet` resolves the signed URL into an in-memory TTL cache and pipes a 30 s `ffmpeg` window, encoded to MP3, straight to the HTTP response. No file, no `/tmp`.

Models and strategy: single source [`docs/AUDIO_MODELS_STUDY.md`](AUDIO_MODELS_STUDY.md). v1 uses Essentia + CLAP; MERT and PENN stay behind a feature flag until the benchmark justifies them (D021).

---

## 5. Frontend & Curation Engine: Target vs Intake

### Curation Workflow Philosophy
A library isn't put in order by looking at a flat list of tracks; it's put in order by keeping the **destinations** clear.

### Asymmetric Playlist Classification
The system makes every playlist's role explicit:
- **TARGET playlists ("keepers / destinations")**:
  - The official, curated playlists of the personal library (e.g. *mīdnįght røōm*, *main room 2.0*, *garage club*, *slow tide*, *gold coast*).
  - Each has a semantic profile and a taxonomy of expected tags (with weights and confidence thresholds).
  - `GET /api/targets/{id}/profile` gives its spread: indicators as percentiles, tag and artist shares, decades (D050).
  - A track is judged against each Target on its own: `affinity` orders, `confidence` is shown, `probability` admits (D051). `GET /api/tracks/{id}/matches` explains all three.
  - Feedback (D052, `docs/FEEDBACK.md`) is an append-only log. What is said of a pair is followed as it is; `POST /api/tracks/{id}/matches/what-if` shows the effect without saving.
- **INTAKE playlists ("to reorganize / temporary / to discard")**:
  - Ingestion playlists: *Liked Songs*, *Release Radar*, *Discover Weekly*, playlists saved from other people, or "Inbox" folders.
  - Tracks in these playlists are candidates for sorting into Target playlists.
  - Once the tracks have been sorted and applied, the user can choose to empty or archive the Intake playlist.

### Multidimensional Tag Taxonomy
Numbers are indicators, not tags, and artists and dates are metadata (D050). Tags on tracks and playlists are organized into orthogonal categories:
1. **Technical**: BPM (`126-128`), key (`8A / A minor`), harmonic density, vocal level (instrumental vs vocal).
2. **Genre & subgenre**: `melodic-techno`, `tech-house`, `progressive-house-golden-era`, `afro-house`, `synthwave`.
3. **Mood & atmosphere**: `euphoric`, `dark`, `hypnotic`, `melancholic`, `uplifting`, `driving`.
4. **Context & feel**: `peak-time-festival`, `sunset-session`, `night-drive`, `deep-focus`, `afterhours`.

### User Interface (React SPA)
- **DB browser view (Library)**: a table/grid of every synced track, sorted and filtered on the server (D048): a main and a secondary order, combinable multi-choice filters, and `GET /api/library/facets/{facet}` for the options that exist and their counts.
- **Doubles**: tracks that sit in more than one playlist or twice in one (D057, `docs/DOUBLES.md`). `doubles.py` finds and plans from the local database; `doubles_apply.py` is the only part that writes to Spotify.
- **Sets**: playlists built from the analyzed library in a searched order (D058, `docs/SETS.md`). `sets_engine.py` chooses and orders with numpy only, `sets.py` holds versions and edits, `sets_text.py` reads the free sentence in the background, and `sets_create.py` is the only part that writes to Spotify.
- **Curation deck** (mobile-first; it replaced the three-column curation board, see `PRODUCT.md` and `DESIGN.md`):
  - One proposal (track, Intake, Target) at a time as a card: cover art, the suggested Target with its fit, two alternative Targets. A track has up to N cards, first choices first (D053).
  - Gestures: right approves into the suggested Target, left rejects, up opens every Target ranked by fit, down postpones to the end of the deck; undo is always available.
  - Keyboard on desktop: arrows, `1`–`9` to send to a Target, `Space` for the preview, `U` to undo, `A` to apply.
  - Approved tracks pile up as numbered stubs; one confirmed summary per Target writes them to Spotify.
  - The source selector narrows the deck to one Intake playlist.
- **Offline** (D061, `docs/OFFLINE.md`): the service worker opens the app, IndexedDB holds the last answers and the Deck decisions still to send. `src/offline/` is the only place that knows about it. Nothing that writes to Spotify is ever queued.
