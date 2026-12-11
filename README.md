# Spotify Curator — "Stub"

Stub is the app; `spotify-curator` is the repository. A personal Spotify playlist manager: it syncs your library and playlists, keeps a
freely editable taxonomy and proposes where each track should go.

## Goal of the first release

The product is not a "Composer" playlist generator. Its core is the ongoing
management of the library:

1. it reads playlists, Liked Songs and new tracks from the Spotify account;
2. it shows which playlists are **destinations** and which are **temporary**;
3. it assigns or proposes tags and destination playlists;
4. it presents the changes as a reviewable queue;
5. it applies only the changes the user confirms.

The taxonomy is not hard-coded in the product. It is an editable list of tags and
destination playlists. The initial set is only a starting point:

- `mākę mɜ fēəl`: festival mainstage / Golden Era, roughly 2013–2019;
- `mainstage 2.0`: modern mainstage, 2022 onwards;
- `groove club`: tech house, bass house, deep house and club groove;
- `slow burn`: emotional, vocal or lower-tempo electronic music;
- `golden hour`: atmospheric, dreamy electronic music for sunsets or aperitivo.

## Operating principles

- **No invisible mutations**: additions, removals and moves stay proposals until
  they are approved.
- **Incremental sync**: snapshots and cursors are stored so only the playlists and
  tracks that changed since the last run are processed.
- **Traceability**: every proposal keeps its reasons, tags, source and the user's
  decision.
- **Personal first**: one installation, one Spotify account, no multi-user
  requirement in the first release.

## Spotify integration

The technical base is Python calling the post-migration Spotify Web API directly.
Hermes does not become a dependency of the app: its earlier integration only
serves as a reference for the OAuth scopes already shown to be necessary.

Initial scopes:

- `playlist-read-private`, `playlist-read-collaborative`;
- `playlist-modify-private`, `playlist-modify-public`;
- `user-library-read`, `user-library-modify`;
- `user-read-recently-played` only if it helps personal classification.

The code must use the post-2026-migration Spotify API:

- `GET/POST/PUT/DELETE /playlists/{id}/items`, not the former `/tracks`
  endpoints;
- handle pagination and the reduced search limit;
- no dependency on removed fields such as `popularity`;
- no dependency on removed batch fetches.

## Classification and zero-storage audio

Classification follows the **zero-storage** principle (D018, D028):
1. `yt-dlp -j` resolves only the metadata and URL of the most reliable video (duration ±7 s, no covers, lives or remixes that weren't asked for);
2. `ffmpeg` reads three 30 s windows (20/50/75%) with range requests and writes PCM into a pipe to RAM;
3. **Essentia** measures BPM, Camelot key, LUFS and LRA and, with EffNet Discogs, genres, moods and vocal/instrumental;
4. **CLAP** (LAION music checkpoint, D027) produces the 512-dimension embedding for similarity and the vocabulary's zero-shot tags;
5. buffers are freed at once: no audio file touches the disk, as the `test_zero_storage_end_to_end` test verifies.

MERT and PENN stay out of v1 (D021). Benchmark: `docs/eval/audio-benchmark.md`.

## Documentation and specs
- `docs/ARCHITECTURE.md`: overall architecture and detailed specs of the 3 pipelines.
- `docs/AUTH.md`: unified Spotify PKCE authentication (web flow and headless manual flow).
- `docs/AUDIO_MODELS_STUDY.md`: comparative study of the audio classification models (Essentia, CLAP, MERT, PENN).
- `docs/SCHEMA.md`: relational schema of the SQLite database.
- `docs/DECISIONS.md`: architecture decision record (ADR).
- `docs/DEPLOYMENT.md`: deployment, operations, local development.
- `docs/PRODUCTION_PLAN.md`: production plan and Definition of Done.
- `CONTEXT.md`: domain glossary and shared vocabulary (*Ubiquitous Language*).
- `PRODUCT.md`, `DESIGN.md`: product brief and the "Cloakroom" design system.

## Proposed architecture

```text
Spotify Web API -> sync service -> local database
                                  |-> classification engine
                                  |-> proposal queue
web app <-------------------------|-> user review and confirmation
                                      -> Spotify change applier
```

The web app can start as a local application. A public deployment is not an MVP
requirement: OAuth, persistence and a reliable review loop come first.

## Running locally and with Docker

See [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) for deployment, networking and local development.

## Status

Release branch `prod/v1` (plan: `docs/PRODUCTION_PLAN.md`).

- [x] M0 — Foundations: modules, in-process Spotify fake, ruff, CI (backend, audio, frontend), pre-commit.
- [x] M1 — Full PKCE auth (web, manual, `auth_cli.py`), centralized refresh, Compose on loopback, Serve script.
- [x] M2 — Schema v1 frozen with migrations; yt-dlp samples and model outputs. Real Spotify samples after H2.
- [x] M3 — Incremental sync (snapshots, Liked Songs cursor) and safe apply with a conflict log.
- [x] M4 — Zero-storage audio pipeline with Essentia and CLAP, worker in a child process (RSS < 2 GB).
- [x] M5 — Matching with Target profiles, leave-one-out evaluation: gate passed on the synthetic dataset and on real data (59.0% top-1, 81.1% top-3 with 80% of Target tracks analyzed). History of the measurement in D035.
- [x] M6 — Keyboard-driven curation and Library, Settings, Playwright e2e, screenshots in `docs/ui/`. Since then the curation board has become the mobile-first swipe deck (branch `feat/deck-guardaroba`).
- [~] M7 — Go-live: container running on `debian` (healthy, `127.0.0.1:8090` only), HTTPS through the `:8790` fallback (D030). DoD in `docs/eval/go-live-2026-12-09.md`: 9/10 verified; point 4 (a real sync in the run tables) waits for H1/H2. It closes by re-running `scripts/verify-golive.sh`.
- Waiting on the user: H1 (Spotify Client ID in `.env`), H2 (OAuth consent), H3 (`svc:curator` approval).

## References

- [Spotify Web API](https://developer.spotify.com/documentation/web-api)
- [Spotify: playlists](https://developer.spotify.com/documentation/web-api/concepts/playlists)
- [February 2026 Development Mode migration](https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide)
