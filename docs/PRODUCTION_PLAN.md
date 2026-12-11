# Production plan — Spotify Curator v1

Date: 2026-12-08. This document replaces `docs/ROADMAP.md` and tickets 1–7
proposed in the 2026-11-19 session. The decisions made here are recorded in
`docs/DECISIONS.md` as D016–D026.

## 1. Sources consulted

| Source | What it contained | Outcome |
|---|---|---|
| Repo: README, CONTEXT, docs/* (ARCHITECTURE, AUTH, SCHEMA, AUDIO_MODELS_STUDY, DECISIONS, ROADMAP, DEPLOYMENT) | Vision, 3 pipelines, ADRs D001–D015 | Basis of the plan; full of duplicates (see §3) |
| Code (`backend/app/main.py`, `src/main.jsx`, Docker) | Working prototype: PKCE web, full manual sync, proposals with no intelligence, append-only apply, audio upload to disk | Real state, §2 |
| GitHub issue #1 (PRD, `ready-for-agent`) | 18 user stories, testing decisions, out of scope | Used for the DoD and tests |
| Knowledge OS: Claude Code session 2026-11-19 | Tickets 1–7, user requests: draft schema, co-designed Impeccable UI | Folded in, D024/D025 |
| Knowledge OS: chat 2026-05-17 "Organizing an electronic playlist" | Origin of the taxonomy (golden era vs 2022+), HTTPS redirect required | Confirm README and D019 |
| Knowledge OS: note 2026-06-29 "list curator app" | Essentia study (EffNet Discogs400, mood, voice/instrumental, TempoCNN) | Supports D021 |
| Knowledge OS: syncer session 2026-11-19 | Spotify forbids HTTPS on localhost; loopback needs `http://127.0.0.1` | D019 |
| Notion | Only generic skills (spotipy, Spotify Automation); no project page | Nothing new |
| Todoist | Empty "Spotify Curator" task (p4); two related but external tasks (festival mainstage, syncer's NAS container) | Out of scope |
| Host `debian` | Tailscale `100.x.y.z`, `svc:*` services on Serve, 13 GB RAM (~3 free), 12 cores, no GPU, no `.env`, port 8080 taken | Constraints for D019/D021 |

## 2. Real state (code vs documents)

Already done in the code:
- PKCE web flow (`/auth/login`, `/auth/callback`), `itsdangerous` session, refresh token, multiple profiles.
- Full manual sync of Liked Songs and playlists (`/api/sync`) into the `spotify_*` tables.
- Proposal queue (tag `da classificare`, no automatic destination) and append-only apply on Spotify.
- Multi-stage Docker, Compose with the `curator-data` volume, Tailscale script.

Not done, or at odds with the documents:
- No tests, lint or CI. npm dependencies on `latest`.
- `main.py` is monolithic: 562 lines with DB, auth, Spotify client, API and audio together.
- The current schema doesn't match `SCHEMA.md` (no playlist roles, no incremental snapshots).
- Audio uploads saved to disk (`data/audio/`), violating D005: removed with D018.
- Compose exposes HTTP on the Tailscale IP, which isn't enough for the Spotify redirect: solved with D019.
- Missing: headless manual flow, audio pipeline, matching, DB browser and Curation Board.

## 3. Removing duplicates: one source per topic

| Topic | Single source | The other documents only point to it |
|---|---|---|
| Vision and glossary | `CONTEXT.md` | README (short summary) |
| Topology and pipelines | `docs/ARCHITECTURE.md` | README, issue #1 |
| Auth | `docs/AUTH.md` + D019/D020 | ARCHITECTURE §2 (duplicate) |
| Audio models | `docs/AUDIO_MODELS_STUDY.md` + D021 | ARCHITECTURE §4, README, D012 |
| Schema | `docs/SCHEMA.md` (draft until M2) | AUDIO_MODELS_STUDY §5 (duplicate, with diverging names: `track_audio_embeddings` vs `track_embeddings`, `camelot` vs `camelot_key`) |
| Deployment | `docs/DEPLOYMENT.md` | README "Running locally and with Docker" |
| Plan and progress | this file | ROADMAP (deprecated), tickets from the 19/11 session |

Milestone M0 cuts the duplicates down to a one-line pointer. The valid names are those in `SCHEMA.md`.

## 4. Conflicts resolved

| # | Conflict | Resolution |
|---|---|---|
| 1 | Bidirectional sync with free push and reordering (D010) vs "no invisible mutations" (D004) | D016: pull from Spotify; push only approved proposals, checking the snapshot before applying |
| 2 | "Move" undefined: add only, or also remove from the source? | D017: a `remove_after_move` flag per Intake, off by default; other people's playlists are never touched |
| 3 | Audio upload to disk vs zero storage | D018: endpoint and folder removed; demo clips become fixtures |
| 4 | HTTPS redirect vs HTTP Compose; Mac endpoint no longer current | D019: loopback `127.0.0.1:8090` + `svc:curator` on Tailscale Serve |
| 5 | Token on file and in the DB; scopes diverging between README and AUTH | D020: DB only, minimal scopes, never syncer's token |
| 6 | Four models vs available RAM and minimalism | D021: Essentia + CLAP; MERT and PENN only if the benchmark justifies them |
| 7 | Preview from the ephemeral stream vs out of scope in issue #1 vs `preview_url` removed | D022: Spotify embed |
| 8 | Target profiles configured by hand (ROADMAP F4) vs zero intervention | D023: profiles learned from the tracks already there + leave-one-out evaluation |
| 9 | Ticket 2 "apply SCHEMA.md" vs D014 "sample the data first" | D024: sampling, then freezing with versioned migrations |
| 10 | Co-designed UI (D015) vs autonomous execution | D025: asynchronous co-design after go-live |
| 11 | "Without human intervention" vs mandatory approval | D026: everything automatic except approval, Redirect URI and initial consent |

## 5. Definition of "in production" (verifiable DoD)

The goal is reached when all these conditions are true and verified by command:

1. `pytest` green, with ≥ 80% coverage on `sync`, `matching`, `audio`, `auth`. `ruff check` clean, `npm run build` and the Playwright tests green. GitHub Actions CI green on the branch.
2. The `stub` container (named `spotify-curator` until the rename) runs on `debian` with `restart: unless-stopped`, Docker healthcheck `healthy` and the port published only on `127.0.0.1:8090`. `ss -ltn` doesn't show the port on `0.0.0.0` or the LAN IP.
3. `https://curator.your-tailnet.ts.net/api/health` (or the `:8790` fallback) answers 200 from the tailnet. `tailscale funnel status` doesn't include Curator.
4. An internal job (in-process scheduler) runs: incremental sync every 30 minutes, the queued audio analysis worker (concurrency 1, RSS < 2 GB) and proposal regeneration after each sync. The outcome shows in `sync_runs` and `audio_analysis_runs`.
5. Zero-storage test green: after a real analysis no audio file is left on the volume, `/tmp` or `/dev/shm`.
6. Matching evaluation (leave-one-out on the real Targets): top-3 ≥ 80% and top-1 ≥ 55%. Report in `docs/eval/matching-YYYY-MM-DD.md`. If the OAuth consent hasn't arrived yet, the gate is checked on a synthetic dataset and stays marked "to be confirmed on real data".
7. Curation Board and DB Browser working: keys `1`–`9`, `Space`, `Enter`, `X`, arrows. Screenshots at 1440 px and 390 px in `docs/ui/`. No console errors.
8. Apply tested end to end against the Spotify fake, including the conflict cases: track removed meanwhile, track already there, snapshot changed.
9. Daily SQLite backup (`.backup`, keeping 7) in the volume, with a restore test.
10. Documentation aligned: README, DEPLOYMENT, frozen SCHEMA, complete `.env.example`.

## 6. Human steps (minimal, once only)

| Gate | When | What the user does | What the goal does meanwhile |
|---|---|---|---|
| H1 | Before starting the goal (5 minutes) | In the Spotify Developer Dashboard creates the app, or reuses syncer's adding a Redirect URI, and registers `https://curator.your-tailnet.ts.net/auth/callback` and `http://127.0.0.1:8090/auth/callback`. Writes `SPOTIFY_CLIENT_ID` into `.env` | Without a Client ID, M0–M1 proceed with the Spotify fake |
| H2 | After M1 (skeleton deployed) | Opens the login URL and clicks "Accept" (1 click). The goal sends a notification | Continues M3–M6 on the fakes. Every 10 minutes checks whether `spotify_users` is populated, then runs the real sampling (M2) |
| H3 (if needed) | M1 | If `tailscale serve --service=svc:curator` needs the service approved in the admin console, grants it | Uses the `https://debian.your-tailnet.ts.net:8790` fallback right away |

No other step is blocking. UI co-design happens after go-live (D025).

## 7. Milestones

Each milestone closes with atomic commits, green tests and `graphify update .`.
The order follows the dependencies. M3, M4 and M6 can proceed in parallel after M2
on separate files.

### M0 — Quality foundations
- Split `main.py` into modules: `db.py`, `auth.py`, `spotify_client.py`, `sync.py`, `audio/`, `matching.py`, `scheduler.py`, `api/`. Behaviour stays identical, checked by tests written first (characterization tests).
- `pytest` + `httpx`/TestClient. An in-process Spotify fake (`tests/fakes/spotify.py`) that simulates pagination, `snapshot_id`, `/playlists/{id}/items`, `/me/library`, 429 with `Retry-After` and 401 followed by refresh.
- `ruff`; pinned npm dependency versions; GitHub Actions (lint, test, build); pre-commit hook.
- Duplicate cleanup (§3): ROADMAP becomes a pointer; the names in AUDIO_MODELS_STUDY §5 align with SCHEMA.
- **Done when**: CI green, `main.py` ≤ 50 lines (wiring only), characterization tests on every existing endpoint.

### M1 — Full auth and a skeleton in production
- PKCE per AUTH.md: 128-character verifier, validated `state`, manual flow `POST /auth/manual/start|complete` and `backend/scripts/auth_cli.py` with lenient extraction of code and state.
- Central refresh 120 s before expiry; handling of 401, 429 and 5xx with backoff. Scopes as in D020.
- Removal of audio upload, `audio_assets` and the `audio/` folder (D018).
- Network per D019: Compose on `127.0.0.1:8090`, idempotent `scripts/serve-tailscale.sh`, Docker healthcheck, `APP_SESSION_SECRET` generated when missing (saved in the volume, never in the repo).
- Deploy on `debian` and notify the user for H2 (PushNotification or Telegram).
- **Done when**: HTTPS health 200 from the tailnet; auth tests green (wrong state, expired code, rotated refresh, pasting an incomplete URL).

### M2 — Data sampling and schema freeze
- `backend/scripts/sample_payloads.py`: saves one example per endpoint used into `docs/samples/spotify/`, without token or email. `yt-dlp --dump-json --skip-download` on 20 tracks, into `docs/samples/ytdlp/`: available fields, presence of subtitles and lyrics, chapters. Model output is added in M4.
- Update `SCHEMA.md` with the real fields; migrations `001_initial.sql`, `002_migrate_legacy.sql` (current data kept), WAL, foreign keys, `PRAGMA user_version`.
- Before the real token, work from payloads derived from the Spotify documentation. The schema freezes when the real ones arrive and, if new fields are needed, a `00N` migration is added.
- **Done when**: migration test from a legacy fixture DB to v1 without losing rows; SCHEMA no longer WIP.

### M3 — Pipeline 1: incremental sync and safe apply
- Incremental pull: items are re-read only if `snapshot_id` changed. Liked Songs through an `added_at` cursor. `last_seen_sync` handles remote removals.
- Playlist roles (`target`/`intake`/`archive`). Heuristic default: other people's playlists and Liked Songs become `intake`, own playlists with more than 30 tracks become `target`, the rest `intake`. Editable from UI and API.
- Apply (D016/D017): the outbox is the queue of approved proposals. Before writing it re-reads the snapshot, dedupes, writes in batches of 100, logs conflicts and `applied_at`; removes from the source only with `remove_after_move`.
- Tests for every permutation: remote only, local only, concurrent addition, remote removal before apply, track already in the Target, snapshot changed mid-batch, 429 mid-batch (idempotent resume).
- **Done when**: every permutation is green and a second apply produces no duplicates (idempotency).

### M4 — Pipeline 2: ephemeral audio, Essentia and CLAP
- Initial spike (1 hour at most): check the `essentia-tensorflow` and CLAP wheels (`laion-clap` or `msclap`, with the music model) on Python 3.12 in the image. If wheels are missing, use a dedicated worker image or ONNX. Record the outcome in DECISIONS.
- `audio/streamer.py`: `ytsearch` with "artist – title" (ISRC when available) and match verification (duration ±7 s, title similarity, excluding covers, lives and remixes that weren't asked for). Then `yt-dlp -o -` → `ffmpeg` → float32 mono 16 kHz PCM in memory: three 30 s windows (20/50/75%), no files. If `ffmpeg` needs to seek, use `--download-sections` to stdout. 90 s timeout; at most 1 track every 10 s (throttle for YouTube).
- Tier 1 Essentia: BPM, key/scale/Camelot, LUFS and LRA, danceability, voice/instrumental, Discogs EffNet genres (top 5), moods. Tier 2 CLAP: 512-dimension embedding + zero-shot tags on the vocabulary (Target tags + the CONTEXT §5 taxonomy), saved above the threshold.
- Queued worker (`audio_analysis_runs`): Intake tracks first, retry with backoff, `unmatched` status when yt-dlp finds no reliable match. Then matching falls back to artist, genre and history.
- Benchmark: seconds per track and peak RSS, in `docs/eval/audio-benchmark.md`. Real outputs go in `docs/samples/models/` to complete M2.
- **Done when**: zero-storage test green (fixtures generated by `generate_demo_audio.py` with yt-dlp mocked); a 128 BPM click track estimated at 128 ± 1; a 440 Hz sine in A; worker RSS < 2 GB.

### M5 — Matching and proposals
- Target profiles (D023): CLAP centroid, BPM histogram (p10–p90), Camelot distribution, tag and genre frequency, recurring artists. Optional manual override.
- Score: a weighted combination of cosine similarity to the centroid, BPM and key compatibility, tag and artist overlap, decision history (earlier approvals and rejections). Weights calibrated on the evaluation, readable reasons (`match_reasons`), confidence 0–100.
- Proposals generated after every sync or analysis; no duplicates for (track, Target) pairs already rejected.
- Leave-one-out evaluation with a report; gate in DoD §5.6. Revisit MERT and PENN only if the gate fails (D021).
- **Done when**: evaluation gate passed and report saved.

### M6 — Frontend: DB Browser and Curation Board
- Design brief (Impeccable/Taste) in `docs/ui/brief.md`: dark palette, high-contrast type, work-tool density. Two prototyped directions, a reasoned choice (D025).
- Curation Board: Intake on the left with badges for waiting tracks; in the middle the track with tags and confidence, BPM, Camelot and reasons; on the right the Targets with coherence indicators. Keyboard: `1`–`9` Target, `Space` Spotify embed, `Enter` approve, `X` reject, `↑/↓` navigate, `U` undo. Batch apply with a summary before writing.
- DB Browser: virtualized table with filters for BPM, Camelot, tag, role and analysis status; track detail with features and "similar" (CLAP k-NN).
- Settings: playlist roles, `remove_after_move`, tag vocabulary, sync and worker status.
- Playwright: triage and apply flows on the fake; 1440/390 screenshots; empty, error and loading states.
- **Done when**: e2e green, no console errors, screenshots saved.

### M7 — Hardening and go-live
- In-process scheduler (sync every 30 minutes, continuous worker, daily backup at 04:00) with locks to avoid overlaps.
- CSRF on endpoints that change data, `Secure`/`HttpOnly`/`SameSite=Lax` cookies, rejection of requests whose `Host` isn't a tailnet name.
- Structured logs on stdout; `/api/health` with DB, token, last sync and analysis queue status.
- Backup and restore test. Update README, DEPLOYMENT and `.env.example`.
- Final check of the whole DoD §5, with the commands' output in `docs/eval/go-live-YYYY-MM-DD.md`.

### After v1 (outside the goal)
MERT and PENN (if D021 unlocks them), playlist reordering, lyrics as a
feature, co-designed UI, MERT clusters to suggest new playlists.

## 8. Rules for autonomous execution

- Work on the `prod/v1` branch, with atomic commits and conventional messages. Push only to `prod/v1` of the `cookkie03/stub` repo (formerly `spotify-curator`), never force push, never push directly to `main`. The user merges into `main`.
- Never write to Spotify during development, except in tests against the fake. The only real write allowed is the apply of proposals the user approved in the UI.
- Don't read or reuse syncer's tokens or `.env`; don't touch other containers or Tailscale services on the host beyond `svc:curator` or port 8790.
- No audio files on disk, not even temporary ones outside RAM. When in doubt, the zero-storage test decides.
- Delegation: this repo is cleared for the free model only for read-only exploration (see the global CLAUDE.md); never secrets in delegated prompts. Final checks and architectural decisions stay with the main model.
- If a milestone is blocked by H1 or H2, move to the next independent one instead of stopping.
- After each milestone: `graphify update .` and update the README "Status" section.

## 9. Prompt for `/goal`

```text
/goal Take Spotify Curator to production following docs/PRODUCTION_PLAN.md (milestones M0→M7) and decisions D001–D026 in docs/DECISIONS.md. The goal is complete only when every DoD point in §5 is verified with real commands and the output is saved in docs/eval/go-live-<date>.md. Rules: §8 of the plan (branch prod/v1, atomic commits, push only to prod/v1, no real writes to Spotify, no audio files on disk, don't touch syncer or other services). The only human steps are H1/H2/H3 (§6): when they're needed, notify me and carry on with the independent milestones using the Spotify fake, without stopping. If an assumption of the plan turns out false (missing wheels, Serve service unavailable, evaluation gate not reached), apply the planned fallback, record a new ADR and continue.
```
