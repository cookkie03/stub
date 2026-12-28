# Architecture and Design Decisions (ADR)

## D001 — The playlist manager comes before the Composer
The on-the-fly playlist generator is out of the initial scope. The main value is keeping a music library that keeps growing in order over time.

## D002 — Free taxonomy, with editable presets
The initial categories are suggestions. The user can create, rename, enable and disable tags and destination playlists from the interface.

## D003 — Native Python with direct calls, not the Hermes runtime
The app uses its own Python client against the official 2026 Spotify API and keeps the OAuth credentials itself, avoiding dependencies on external runtimes.

## D004 — Review before writing to Spotify
Classification produces proposals. The service that changes Spotify receives only proposals the user explicitly approved, which guarantees a full audit trail.

## D005 — Audio as a zero-storage extension
Any audio processing happens through ephemeral in-memory streaming, without acquiring or persistently storing copyrighted music recordings.

## D006 — Private access over Tailscale
Both in development and in production with Docker, the app is reachable only through the private Tailscale network interface. No port is exposed on public interfaces.

## D007 — Identity through Spotify OAuth
There are no separate credentials for the application. Identity is the authorized Spotify profile.

## D008 — Internal documentation and structured specs
Architecture, decisions and specs come before the code, are versioned in the `docs/` folder and tracked with the agent skills.

## D009 — Unified Spotify PKCE authentication with headless manual paste (from `syncer`)
- **Context**: in headless environments, remote servers or Docker containers on Tailscale, catching the callback automatically through a local browser can be complex or impossible.
- **Decision**: adopt the pattern implemented in `cookkie03/syncer` (`spotify-backup/auth_helper.py`):
  1. Pure OAuth 2.0 PKCE (128-char `code_verifier` + SHA256 base64url `code_challenge`), no `CLIENT_SECRET`.
  2. Two modes: an automatic web flow (`/auth/login`) and a two-step headless flow where the user visits the authorization link and pastes the redirect URL into the terminal or the UI.
  3. A persistent token cache with `0600` permissions and transparent auto-refresh.

## D010 — Pipeline 1: bidirectional sync with 3-way reconciliation (3-way merge)
- **Context**: both the Spotify mobile app and the Curator dashboard can change playlists, items and ordering at the same time within the same interval.
- **Decision**: build a bidirectional sync engine based on:
  1. A common base snapshot stored in SQLite (`last_synced_snapshot_id`).
  2. Remote change detection through `snapshot_id` and local change detection through a `pending_mutations` outbox table.
  3. A non-destructive conflict resolution algorithm (LWW-Element-Set): new additions from both sides are merged; local deletions win over older tracks but not over tracks Spotify just added; every conflict is logged in `sync_conflicts_log`.

## D011 — Pipeline 2: ephemeral audio streaming via yt-dlp with "zero disk storage"
- **Context**: keeping music files on disk fills storage (hundreds of GB) and has legal/copyright implications.
- **Decision**: closed-loop ephemeral audio streaming:
  1. `yt-dlp` resolves the track's audio and sends it straight to `stdout` (`-o -`).
  2. `ffmpeg` receives the stream in memory through a pipe and decodes only strategic windows (3 segments of 30 s) into a RAM buffer / `/dev/shm`.
  3. The models extract features, tags and embeddings directly from the RAM buffer.
  4. The buffer is destroyed immediately in a `try...finally` block. No `.mp3`, `.wav` or `.m4a` file stays on disk.

## D012 — Multi-model audio classification (Essentia, CLAP zero-shot, MERT, PENN)
- **Context**: no single model covers rhythmic precision, harmony, open classification of moods/feel and vocal analysis at the same time.
- **Decision**: a tiered multi-model architecture (*tiered execution*):
  1. *Tier 1 (Essentia Core)*: very fast CPU extraction of BPM, Camelot key (e.g. 8A), LUFS and dynamics.
  2. *Tier 2 (CLAP LAION/MS)*: zero-shot audio tagging through the *cosine similarity* between the audio embedding and free-text genre/mood/feel prompts.
  3. *Tier 3 (MERT)*: dense music embeddings (768d) for k-NN similarity search and automatic library clustering.
  4. *Tier 4 (PENN)*: high-rate neural pitch analysis ($f_0$) and an estimate of the vocal/instrumental ratio.

## D013 — Asymmetric playlist model: Target ("keepers") vs Intake ("to reorganize")
- **Context**: personal playlists serve different purposes: some are definitive themed collections, others are temporary catch-alls (Release Radar, Discover Weekly, Inbox).
- **Decision**: explicitly classify every playlist in the database with the `role` field:
  1. `target`: stable destination playlists, with a tag profile and expected parameters.
  2. `intake`: temporary playlists that capture tracks; their tracks are analyzed and proposed for sorting into the Targets.
  3. `archive`: retired playlists or ones excluded from active scanning.
  An orthogonal tag taxonomy: technical, genres, emotional mood, feel/context of use.

## D014 — SQL schemas as an evolving draft driven by real metadata
- **Context**: fixing static columns before seeing the full extent of the remote payloads leads to repeated destructive migrations.
- **Decision**: `docs/SCHEMA.md` stays an **architectural draft (WIP)** until these are sampled and documented in the field:
  1. All the metadata available from the Spotify Web API;
  2. All the metadata `yt-dlp` extracts (including lyrics when present, descriptions, chapters and video tags);
  3. The exact output dictionary of the multi-model pipeline (Essentia, CLAP, MERT, PENN).

## D015 — UI/UX quality: Impeccable & Taste standards (co-designed)
- **Context**: a music curation tool needs an impeccable visual and tactile experience; generic "AI-scaffolded" interfaces fail on pleasure of use and efficiency.
- **Decision**: the frontend follows the **Taste** and **Impeccable** skills and guidelines:
  1. No rushed or generic UI; design cared for down to the details (spacing, high-contrast type, tactile feedback, an elegant palette suited to listening to music).
  2. The product is designed and iterated together with the user before the final implementation.

---

## Consolidation 2026-12-08

The decisions below resolve the conflicts that surfaced between README, ARCHITECTURE, AUTH,
SCHEMA, AUDIO_MODELS_STUDY, DEPLOYMENT, issue #1 and the code. Where an earlier
decision is changed, the new one wins. Operating plan: `docs/PRODUCTION_PLAN.md`.

## D016 — Sync: full pull from Spotify, push only from approved proposals (changes D010)
- **Conflict**: D010 pushes any local mutation (reordering included); D004 and the "no invisible mutations" principle allow only approved writes.
- **Decision**: Spotify -> DB is an incremental pull based on `snapshot_id`. DB -> Spotify happens only through `approved` proposals, which are the outbox (`pending_mutations` is the apply queue). Before applying, the remote snapshot is re-read: if the track is no longer in the Intake playlist or is already in the Target, the mutation is skipped and logged in `sync_conflicts_log`. Remote additions are never deleted. Local reordering is out of v1.

## D017 — Configurable "move" semantics per Intake playlist
- **Decision**: an approved proposal always adds the track to the Target (`POST /playlists/{id}/items`). Removal from the source happens only if the Intake playlist has `remove_after_move=1` (default 0). For Liked Songs that's `DELETE /me/library`, which needs `user-library-modify`. Playlists owned by others (Release Radar, Discover Weekly) are never modified.

## D018 — Real zero storage: the audio upload to disk is removed (applies D005/D011)
- **Conflict**: the code saves uploads in `data/audio/` (`audio_assets`), the Compose volume declares `audio/`, the README mentions "local import of audio files". This contradicts D005 and D011.
- **Decision**: the `POST /api/audio` endpoint, the `audio_assets` table and the `data/audio/` folder are removed. The demo clips from `generate_demo_audio.py` become test fixtures, generated in a temporary directory. A test checks that no audio file is left after analysis, neither on the volume nor in `/tmp`.

## D019 — Production network: loopback + Tailscale Serve HTTPS (refines D006)
- **Conflict**: Compose publishes HTTP on the Tailscale IP, but Spotify accepts only HTTPS redirects or HTTP on the `127.0.0.1` loopback. DEPLOYMENT.md mentions a Mac endpoint that's no longer current.
- **Decision**: production host `debian` (tailnet `your-tailnet`). The container publishes only on `127.0.0.1:8090`. Tailscale Serve exposes `https://curator.your-tailnet.ts.net` as the `svc:curator` service, tailnet only and never Funnel, following the pattern of the services already running on the host. Fallback without the service: `https://debian.your-tailnet.ts.net:8790`. OAuth redirect: `https://curator.your-tailnet.ts.net/auth/callback`. The manual flow uses `http://127.0.0.1:8090/auth/callback` (loopback, which Spotify allows).

## D020 — Tokens only in SQLite, minimal scopes (refines D009)
- **Conflict**: AUTH.md has both a `0600` file cache and the DB, and broader scopes than the README (`user-read-email`, `user-top-read`).
- **Decision**: a single source, the `spotify_users` table in the volume, with a `0600` DB file. Scopes: `user-read-private`, `user-library-read`, `user-library-modify`, `playlist-read-private`, `playlist-read-collaborative`, `playlist-modify-private`, `playlist-modify-public`. More scopes are added only with a feature that uses them. The `syncer` token is never reused: a PKCE refresh would rotate it and break the backup.

## D021 — v1 audio models: Essentia + CLAP; MERT and PENN after a benchmark (changes D012)
- **Conflict**: D012 has four models. The host has 13 GB of RAM (about 3 free), no GPU, and is shared with other services. The "minimalism" principle asks not to add components without a measured need.
- **Decision**: v1 = Tier 1 Essentia (BPM, key/Camelot, LUFS, danceability, voice/instrumental, EffNet genres and moods) + Tier 2 CLAP (zero-shot tags and the 512-dimension embedding, also used for similarity). MERT (Tier 3) and PENN (Tier 4) stay behind a feature flag and are enabled only if the matching benchmark (D023) improves top-1 by at least 3 points within the same RAM budget (2 GB at most for the worker).

## D022 — Preview in the Curation Board through the Spotify embed
- **Conflict**: ARCHITECTURE has a "preview from the ephemeral stream", issue #1 excludes embedded playback, and Spotify no longer provides `preview_url` to new apps.
- **Decision**: `Space` opens the official `open.spotify.com/embed/track/{id}` embed. Audio obtained with yt-dlp is used only for analysis and is never played back or retransmitted.

## D023 — Target profiles learned from the tracks already there, with an objective metric
- **Decision**: a Target's profile is computed from its tracks: centroid of the CLAP embeddings, distribution of BPM, key and tags. The user can override it but doesn't have to configure it. Quality is measured with a leave-one-out evaluation on the existing Targets (top-1 and top-3), and that is the release gate of the matching engine.

## D024 — Schema frozen with versioned migrations (implements D014)
- **Decision**: the real payloads are sampled first (Spotify, `yt-dlp --dump-json` without audio, model outputs) into `docs/samples/`, cleaned of tokens and unnecessary personal data. Then the v1 schema is frozen with numbered SQL migrations (`backend/app/migrations/NNN_*.sql`, `PRAGMA user_version`), WAL and foreign keys. Migrating the current tables (`spotify_tracks`, `proposals`, ...) keeps the data.

## D025 — Asynchronous UI co-design (changes D015)
- **Conflict**: D015 asks for co-design before implementation; the production plan has to proceed without stopping.
- **Decision**: the agent applies the Impeccable/Taste guidelines. It produces a design brief and two visual directions as prototypes, picks the better one against written criteria, implements it and attaches desktop and mobile screenshots. Co-design with the user becomes an iteration after go-live and doesn't block the release.

## D026 — Human-in-the-loop stays only on approval
- **Decision**: "production without human intervention" means development, deployment, sync, analysis and proposal generation run on their own. Writes to Spotify always need the user's explicit approval (D004). The only mandatory human steps are two: registering the Redirect URI in the Spotify Developer Dashboard and granting the OAuth consent once.

## D027 — CLAP from the original LAION checkpoint, not the Hugging Face copy (refines D021)
- **Conflict**: the plan uses `transformers`' `laion/larger_clap_music`. The M4 spike showed near-identical embeddings for any audio: the Hugging Face weights aren't trained (pooler and projection biases at zero, `logit_scale` about 0.03; the repository discussion confirms it).
- **Decision**: use the original music checkpoint `music_audioset_epoch_15_esc_90.14.pt` (`lukewys/laion_clap`) with the `laion-clap` 1.1.7 package (HTSAT-base, 512-dimension embedding). `backend/scripts/slim_clap.py` slims it to a float32 state dict without optimizer state (from 2.35 GB to 764 MB), loaded with `mmap=True`; `fetch_models.sh` downloads and slims it. Each window contributes a central 10 s crop, so the output is deterministic. `laion-clap` needs `numpy<2`, so the whole app pins `numpy==1.26.4`. Checks: click → "a drum beat", sine → "a pure sine tone"; "Levels" → progressive-house, golden-era-edm, euphoric. The container runs offline: the image includes the three tokenizers `laion-clap` loads at import and RoBERTa's config. The text branch is built from the config, without downloading the 500 MB of pretrained weights the checkpoint would overwrite; a check on missing keys keeps any randomly initialized weight from slipping through.

## D028 — Ephemeral stream: `yt-dlp -j` + ffmpeg range seeks (implements D018)
- **Conflict**: ARCHITECTURE pipes `yt-dlp -o -` into ffmpeg. For three windows (20/50/75%) that means downloading almost the whole track just to read 90 s of it.
- **Decision**: `yt-dlp -j --no-cache-dir` resolves only the metadata and the URL of the audio format. Then ffmpeg opens the URL with the returned HTTP headers, uses `-ss/-t` (range requests) and writes float32 48 kHz mono PCM to `pipe:1`, which ends up in a numpy buffer. Nothing touches the disk. Video selection discards durations beyond ±7 s, covers, lives, remixes and versions that weren't asked for, and prefers "- Topic" channels. With no reliable candidate the status is `unmatched`, with no further attempts. The `test_zero_storage_end_to_end` test serves a WAV from an in-memory HTTP server and checks the data volume, `/tmp`, `/dev/shm` and a private `TMPDIR` before and after the analysis.

## D029 — Audio worker in a child process, CLAP text in a short-lived child
- **Conflict**: TensorFlow (Essentia) and PyTorch (CLAP) together exceeded the 2 GB budget (measured peak 2150 MB), and a crash or OOM must not stop the web app.
- **Decision**: analysis runs in a long-lived `spawn` process (models loaded once, 300 s timeout, kill and respawn if it dies); the app records `peak_rss_mb` for every run. Each process loads only the CLAP branch it uses. The worker keeps the audio branch. The vocabulary prompt embeddings are computed in a short-lived child with only the text branch (peak 1.1 GB) and cached in `data/cache/clap-text-<hash>.npy` (vectors, not audio). `malloc_trim` is called after loading and after each track; the image sets `MALLOC_ARENA_MAX=2`. If a job's peak exceeds 1900 MB, the worker is recycled. Container `mem_limit`: 4 GB (worker, transient text child, web). Measurements (`docs/eval/audio-benchmark.md`): worker peak 1815 MB over six real tracks (2150 MB before, with a single track), 11.9 s median per track. At startup, runs left in `streaming` go back to the queue. The peak is measured per job (`VmHWM` reset through `/proc/self/clear_refs` before each job); otherwise the model-loading peak (1.73 GB) would be attributed to every job and cause needless recycling. EffNet uses the `discogs-effnet-bs1` graph (same weights as `bs64`, identical embeddings within 7e-7), one 30 s window at a time. The `bs64` graph padded every window from 29 patches to 64: 55% wasted compute and a 356 MB transient, against 133 MB and 17% less time with `bs1`. The text child is started by the main process before handing over the job, because a daemon process (the worker) can't spawn children. If that computation fails, the analysis goes on without CLAP tags instead of failing.

## D030 — `:8790` fallback active until `svc:curator` is approved (implements D019)
- **Conflict**: `tailscale serve --service=svc:curator` configures the service on the host, but without approval in the admin console the service gets no VIP or DNS record (H3). So `https://curator.your-tailnet.ts.net` doesn't answer. Also, the host serving a service doesn't resolve the names of its own services, so it can't act as the checking client.
- **Decision**: `scripts/serve-tailscale.sh` configures both: `svc:curator`, ready to work as soon as it's approved, and the fallback `https://debian.your-tailnet.ts.net:8790`, active right away, tailnet only and never Funnel. The Funnel check considers only entries marked "Funnel on". Until H3 arrives, the web login needs `CURATOR_PUBLIC_URL=https://debian.your-tailnet.ts.net:8790` and the matching Redirect URI in the Spotify dashboard; the manual flow (`auth_cli.py`, loopback `127.0.0.1:8090`) works in any case.

## D031 — Audio queue: a sample of every Target first
- **Conflict**: with priority only for Inboxes, on the first real sync (17,363 tracks, 11,700 in Inboxes) the Target members would have been analyzed after about 40 hours. Until then the Target profiles have no centroid, BPM band or tags, and proposals rest on artists alone.
- **Decision**: `enqueue_audio` raises to priority 20 the first 25 tracks of every Target still queued (about 1,200 tracks, 4 hours). Inboxes (10) follow, then the rest. Recomputed on every sync; it doesn't touch runs already started.

## D032 — Honour Spotify's `Retry-After` even when it's long
- **Conflict**: after the first full sync (about 500 calls in 7 minutes) Spotify answered 429 with a `Retry-After` of 5389 s on the playlist endpoints. The scheduler retried every 30 minutes, logged a failure on each attempt and kept calling the API during the block.
- **Decision**: a 429 with a `Retry-After` above the client's retry threshold (60 s) pauses that account's sync until it expires. During the pause no request goes out and no failed run is logged; the manual sync answers 429 with the resume time. The state lives in memory: after a restart, at most one attempt before the pause kicks in again.

## D033 — Confidence calibrated on the user's library
*Superseded by D051.*
- **Conflict**: confidence was the softmax share of the best Target. The score averages only the signals available, so a track with just a shared artist scored 1.0. Against other Targets at zero, the share reached 100%. On the first real sync 5% of proposals were at 99–100% with 21% accuracy, while proposals at 7% were right 89% of the time (ECE 0.506).
- **Decision**: the best Target's confidence is a calibrated probability. A logistic regression on softmax share, score, margin over the runner-up, evidence coverage (share of the weights that have data) and score × coverage, fitted with leave-one-out on the user's Targets (`eval_matching.py --db … --calibrate`, 120 tracks per Target). The model is separate per evidence type (artist only: 59% accuracy; with audio: 12%) and the features are clamped to the p1–p99 range seen in training, so an unusual margin doesn't extrapolate to 100%. The alternatives share the rest in proportion to their score, capped at the best one's confidence. Out-of-sample ECE 0.041, maximum confidence 94%. It needs recalibrating as audio analysis advances, because coverage changes. Without a model in `matching_weights.json` it falls back to the softmax share.

## D034 — Playlist origin and multiple authors
- **Conflict**: the Web API no longer returns Spotify-owned playlists. The "made for you" ones the user sees in the library are copies saved to their account: the owner is the user and every track appears added by them. With `is_owned` alone, "Daily Mix 1" (49 tracks) became an automatic Target. Real payloads were sampled (read-only): no field marks a copy, except that all tracks share the same added date.
- **Decision**: `playlists.origin` is `mine`, `spotify` or `others`. It's `spotify` if the owner is `spotify`, or if the playlist is the user's, its name matches a personalized-mix pattern (Daily Mix N, Discover Weekly, Release Radar, This Is…, … Mix, … Radio, Blend, Time Capsule, La mia playlist futuristica…) and all its tracks were added on the same day. A `spotify` or `others` playlist never becomes a Target automatically. The user's correction (`origin_source='manual'`) wins over the heuristic on every sync. Write permissions stay tied to `is_owned` (a copy can still be edited). `contributors` counts the distinct `added_by` of the items. Playlists read before the migration are re-read 10 per sync (`CONTRIBUTOR_BACKFILL`), so as not to reopen D032's 429.

## D035 — Matching gate not reached on real data: fallback
- **Conflict**: DoD §5.6 asks for top-3 ≥ 80% and top-1 ≥ 55% in leave-one-out on the real Targets. The first measurement (54.3% / 66.3%) was biased: the held-out track stayed in the profiles of the other Targets containing it (59% of Target tracks sit in more than one Target, 30% in three or more), and a right Target other than the one under test counted as an error. With the corrected evaluation the result is 47.2% / 70.7% over 5217 tracks and 59 Targets. The artist score saturated around 7 tracks: a Target where the artist is 1 track out of 500 tied with one built around them. Multiplying it by the artist's share in the Target (constants fixed in advance, checked on two different samples, +8 points of top-1 on both) brings the result to 53.5% / 74.0%: the gate is still not reached. Only 8% of distinct Target tracks have audio analysis (712 of 8466; 19% counting every appearance in more than one Target), so 88% of the samples rest on the artist alone. With audio, top-1 rises to 54%; at this coverage CLAP is worth +1 point, tags, BPM and key about zero. Many Targets generated by the automatic rule (D029) overlap: for those, top-1 is ambiguous by construction.
- **Decision**: the engine stays in production with the fallback the plan already foresaw. No proposal is applied without explicit approval (D017), and confidence is calibrated on the corrected evaluation (ECE 0.048, no proposal at 100%; above 80% it's right 84% of the time), so the user can sort by confidence. The gate is re-measured when audio analysis covers at least 80% of distinct Target tracks. With the current queue order (Target seeds, then Inboxes, then the rest) and 163 tracks an hour that takes about 4–5 days; priority was given to all Target tracks instead (`TARGET_MEMBER_PRIORITY`, after the seeds and before the Inboxes), about 43 hours instead of 4–5 days, because without audio profiles of the Targets even the Inbox audio doesn't help sorting. It's undone by bringing the constant below `INTAKE_PRIORITY`. Merging overlapping Targets stays the user's call. If the gate fails even at full coverage, MERT and PENN are evaluated as per D021, subject to the user's consent to download the models. Until then DoD §5.6 stays open and the go-live report marks it as such.
- **Outcome (2026-12-10)**: re-measured when audio analysis reached 80% of distinct Target tracks, with the same corrected evaluation: **59.0% top-1, 81.1% top-3** over 4911 tracks and 56 Targets, gate passed (`docs/eval/matching-real-2026-12-10.md`). An intermediate measurement at 23% coverage gave 55.8% / 77.0%: the improvement comes from audio, not from a model change. Without CLAP top-1 drops 2.5 points; tags, BPM and key stay about zero. Calibration redone on the same samples: ECE 0.016, no proposal at 100%, maximum confidence 95%. MERT and PENN aren't needed and aren't downloaded. DoD §5.6 is closed.

## D036 — The curation board becomes a mobile-first swipe deck ("Cloakroom")
- **Context**: the main use is on a phone, on the move, one-handed with headphones. The three-column keyboard board (D025) doesn't fit that.
- **Decision**: curation is a deck of one card per proposal. Right approves into the suggested Target, left rejects, up opens every Target ranked by fit, down postpones to the end of the deck (client-side only); undo is always visible. Desktop keeps keyboard shortcuts. Approvals collect as numbered stubs and still reach Spotify only through the confirmed per-Target apply summary (D004, D016). Only the gesture is borrowed from dating apps: identity and vocabulary are musical. The visual world, "Cloakroom" (club ephemera: Tyvek ground, ink, one wristband hue per Target), is recorded in `PRODUCT.md`, `DESIGN.md` and `.impeccable/surfaces/src-board-jsx.md`. The app ships as a full-screen PWA. The old board's queue search, sort and confidence/Target filters are deferred until after the first deploy: no capability is lost, because every proposal stays reachable by swiping or postponing.

## D037 — English everywhere
- **Decision**: UI copy, the product name, documentation, code, comments, test names and commit messages are in English. Italian Spotify playlist names inside the editorial-playlist pattern stay, because they match real titles.

## D038 — Auto-listen snippets streamed from the analysis match (changes D022)
- **Conflict**: D022 kept yt-dlp audio for analysis only and used the Spotify embed to listen. On a phone the embed needs a second tap inside an iframe for every card, which breaks the swipe rhythm of the deck (D036); the user asked for the backend snippet as the next slice of the rebrand.
- **Decision**: `GET /api/tracks/{id}/snippet` streams 30 s of the YouTube rendition found during analysis (`tracks.ytdlp_video_id`), from 40% of the track, with a short fade in and out, as MP3 128 kbps. `yt-dlp -j` resolves the signed URL, kept only in an in-memory TTL cache (30 min, 64 entries); `ffmpeg` reads a range-seeked window and encodes to its stdout pipe, relayed chunk by chunk with `Cache-Control: no-store`. Nothing is written to disk (zero storage, D018), and swiping away kills `ffmpeg`. `POST …/snippet/prepare` warms the next card's URL, at most one resolution every 2 s. The deck's headphones button turns auto-listen on and off (remembered on the device); one shared `<audio>` element keeps playback unlocked on iOS; Media Session maps next to "later" and previous to "undo". A track without a match (`has_snippet: false`) still opens the Spotify embed. The stream reaches only the logged-in user over the tailnet; it is not a public endpoint. It needs the audio image (ffmpeg and yt-dlp come with `AUDIO=1`); in the light image every snippet answers 404 and the deck falls back to the embed.

## D039 — The tailnet name becomes `stub` (changes D019, D030)

**Context**: with the rebrand the user renamed the Tailscale service from `svc:curator` to `svc:stub`.
**Decision**: the app answers at `https://stub.your-tailnet.ts.net` (Tailscale Serve, `svc:stub`); `CURATOR_PUBLIC_URL`,
the allowed hosts and the web redirect URI follow it, and `svc:curator` is cleared. The `:8790` fallback stays.
The `CURATOR_*` environment variables keep their names: they are configuration, not product copy.
**Consequence**: the Spotify dashboard must list `https://stub.your-tailnet.ts.net/auth/callback`. A login must start and end
on the same host, since the OAuth state lives in a host-only session cookie.

## D040 — No configuration file: setup happens in the UI

**Context**: the user wants a one-command launch with every setting reachable from the interface.
**Decision**: `docker compose up -d` is the whole install. The image build downloads the audio models itself
(no `.models` context to prepare). The Spotify Client ID is entered on the Connect screen and stored in `app_config`;
Settings → Account → Spotify app changes it. The web redirect URI is derived from the request (Host, `X-Forwarded-*`;
any `*.ts.net` name is https because Tailscale Serve terminates TLS), and allowed hosts default to
`*.ts.net,localhost,127.0.0.1`. Environment variables still override, and `SPOTIFY_CLIENT_ID` in the environment pins
the value. Setting the Client ID is open until a first account connects (so a typo can be fixed), then needs a
logged-in session. Session cookies are Secure only when `CURATOR_PUBLIC_URL` is https or `CURATOR_SECURE_COOKIES=1`:
on the tailnet the transport is already encrypted end to end.
**Consequence**: the redirect URI registered in the Spotify dashboard must match the address Stub is opened at;
the Connect screen shows it with a copy button.

## D041 — An apply moves; the deck's sound is a mute switch, muted by default

**Context**: the user expects an apply to move a track, not copy it, and found the headphones button redundant once
snippets play on their own.
**Decision**: Inboxes Stub can edit (your own playlists and Liked Songs) have "Remove from source" on by default, for
existing ones (migration 006) and new ones found by a sync; it stays a per-playlist switch in Settings. Removing from
Liked Songs un-likes the track. Playlists you don't own can only be copied from: Spotify refuses the removal, and the
conflict log says so. On the deck the headphones become a sound switch: muted by default, persisted in the browser
(`deck.sound`) across cards, reloads and logins; while muted nothing streams. The Spotify-embed fallback for tracks
without a snippet is gone (changes D038).

## D042 — One card per track; move or copy at three levels

> **Changed by D053**: a card is one track, Inbox and Target, and a decision no longer spreads to the track's other
> proposals. The three levels of move or copy still hold; the narrowest one is now the card's.

**Context**: a track waiting in two Inboxes showed up twice on the deck, and the user wants to choose move or copy
both as a setting and for a single track.
**Decision**: the deck lists one card per track; the card names its Inboxes and a decision applies to every open
proposal of that track. The apply adds it to the Target once and takes it out of every Inbox it moves from. Move or copy
is decided at three levels, the narrowest winning: a track's override (`proposals.keep_in_source`, set on the card's
"Leaves / Stays in" switch, with K, or in the Apply sheet's per-Target track list), the Inbox's switch in Settings
("Move out on apply"), and the global default in Settings ("On apply, a track: Moves / Is copied", `app_config`), which
also resets every editable Inbox and applies to the ones a sync finds later. A track already in its Target still leaves
its Inbox when it moves. Playlists you don't own are only ever copied from.

## D043 — Shuffle: a weighted redraw, not a plain shuffle

**Context**: the deck is ordered by fit, so a sequence that does not convince is replayed in the same order every time.
**Decision**: the Shuffle button (or `S`) asks `GET /api/proposals` for `sort=shuffle`: only pending proposals, ordered
by `confidence × (0.4 + 0.6 × random)`, so strong matches still tend to come early but the order differs each pass.
`recent` carries the first 15 tracks on the deck; they go behind every other candidate and are never dropped, so a small
pool stays reachable. Decided tracks are not pending and never return, writes in flight are awaited first, and the undo
history is kept. If fewer than two cards are pending nothing changes; if every candidate was just shown the toast says it
was only a new order. Nothing is written: no playlist, role or proposal changes.

## D044 — People are named as Spotify names them

**Context**: Settings said "yours", "made by Spotify" and "2 authors": categories of ours, not what Spotify shows.
**Decision**: a playlist's credit is its people's display names. Yours: your name; collaborative: the owner first, then
everyone who added tracks ("Luca, Mati"); someone else's: the owner's name; Spotify's own lists: "Spotify"; the ones it
builds for you (Daily Mix, Discover Weekly, Release Radar…, a narrower list than the origin heuristic, so editorial
"This Is …" lists stay plain "Spotify"): "Made for <you> · Spotify". `added_by` is only an id, and Spotify removed
`GET /users/{id}` in February 2026: a person has a name only if they also own a playlist in the library. Public profile
pages are not read (Spotify's terms forbid scraping; the owner decided against it). An opaque account id is never
shown: it reads "Unnamed user". A collaborator who never added a track is not listed by any Spotify API. The origin
override (mine / Spotify / someone else) is the same select, its text drawn outside it so a long list of names wraps.

## D045 — Playlist covers where a name is a choice

**Context**: with 146 playlists, names alone are slow to tell apart (#10).
**Decision**: Spotify sends the images with `/me/playlists`, so a sync stores the smallest sharp one
(`playlists.image_url`, migration 009) at no extra request; Liked Songs and image-less playlists have none. One
`PlaylistCover` component draws it: fixed box (no layout shift), lazy, hidden from assistive tech because the name is the
label, a quiet icon when the image is missing or fails (a heart for Liked Songs). It sits where a name is something to
pick or manage: the Settings list (56 px, 48 on phones), the deck's Target sheet (44) and the Library's playlist filters
(26). It is left out where the Target's colour already is the identity: the card band, the alternatives, the apply
tickets.

## D046 — The Inbox switch says what it does

**Context**: "Move out on apply" did not tell a reader what would happen to their tracks, nor how it related to the global default.
**Decision**: in Settings an Inbox's switch reads as the outcome, not the setting: "Tracks are moved out on apply" /
"Tracks are copied: they stay here" ("unliked" for Liked Songs, "not your playlist" when Stub may not edit it). A second
line compares it with the global default ("Same as the default (moved)" / "Not the default (copied)"), and follows the
default when that changes, since changing it rewrites every editable Inbox (D042).

## D047 — Review suggested playlist roles and keep the Library in place

Settings owns playlist roles. The sync assigns an Inbox or Target role to owned playlists based on size. It
assigns an Inbox role to Liked Songs, Spotify mixes and third-party playlists by policy. The role provenance
is `auto` or `manual`. There is no confidence score.

The default Settings sort, **Needs role review**, starts with active, owned playlists of origin `mine` whose
role is still automatic. Each group is sorted by name and then playlist ID. The count covers the current library.
Confirming the suggested role saves it as manual through the same endpoint as choosing a different role.
The card stays in place after an edit. Changing the list controls, completing a later sync or reopening Settings
reapplies the order. The Name and Role options and any saved sort preference are still available.

In the Library at 1024 px and 390 px, typing into the Tag filter could lose characters because rendering
refocused the sheet heading. Opening the detail near the desktop breakpoint also squeezed fixed-width columns,
and a sync remounted the Library. The regression specs scroll into the catalog, open and close a track, type into
the filter and sync from the scrolled list. Changing search, filters or ordering scrolls to the top once per query.
Pagination and sync keep the list visible, and requests from previous queries are cancelled. Desktop detail and
mobile sheets scroll independently of the track list. The filter heading takes focus once when the sheet opens.

## D048 — The Library sorts and filters on the server, with options drawn from the library

**Context**: the Library had single-value filters typed by hand, one order at a time, and forgot them on leaving (#6).
**Decision**: `backend/app/track_query.py` is the one reading of the criteria, shared by `GET /api/tracks` and
`GET /api/library/facets/{facet}`.
- Values of one filter are alternatives; different filters narrow each other. Genre, mood and other tags are three
  filters, so "house or techno, and dark" can be asked. Lists are repeated parameters: names contain commas.
- A facet lists only values the library holds, counted under every *other* active filter. An option with no track is
  disabled unless it is chosen. `126bpm` tags are left out because tempo has its own range.
- A track has one curation state even with proposals from several Inboxes: the most open one (pending, approved,
  rejected, applied, skipped), or none.
- Two orders (`sort`, `then`), empty values last both ways, then title and id, so pages never overlap. Keys follow the
  Camelot wheel. The analysis does not produce an "energy" value, so none is offered: loudness, dynamic range and
  danceability are what it measures.
- Order and filters persist in the browser; the search text lasts as long as the tab.

**Measured** on a synthetic library of 20,000 tracks and 140,000 tags: 150–230 ms for a page in any order, deep pages
included, about 500 ms with 500 artists chosen, 110–310 ms per facet. An extra tag index saved roughly 100 ms on the tag facets
only, so there is no migration.

## D049 — The ranking is measured per Target, against the Targets that are wrong

**Context**: the gate of D023/D035 counts a hit when the first Target is any of the ones a track belongs to. The real library
now has a Target holding 84% of the sampled recordings, so always answering that one scores 84% top-1, above the engine (71%).
Held-out tracks also leaked through twins: the same ISRC under another Spotify id stayed in the profiles.
**Decision**: rankings are compared with macro hit@1, hit@3 and MRR (`backend/scripts/matching_pairs.py`): each right Target is
ranked against the wrong ones only, and the result is averaged per Target first. A held-out recording is hidden with all its
twins. Differences come with a bootstrap interval over recordings. The old top-1/top-3 stay in the reports for continuity and
as the synthetic regression gate. Reports on real data label Targets `T01`, `T02`…, never by name.
**Consequence**: the engine's baseline is macro hit@1 56.8%, hit@3 79.1%, MRR 0.697 (`docs/eval/matching-and-mood-2026-12-22.md`).
There are no human mood labels: `backend/scripts/mood_annotation.py` collects them, outside the repository.

## D050 — Numbers are indicators, words are tags, artists and dates are metadata

**Context**: everything known about a track was flattened into one tag list. A tempo was a tag (`126bpm`), danceability was shown
as a percentage, genres lost the parent the model gives, and every tag carried a number that looked like a probability although
its meaning changes with the source. Artists were matched by name, and only the album's release date was stored
(`docs/eval/classification-2026-12-23.md`).
**Decision**:
- *Indicators* are numbers with a scale, a unit, a kind (measured or estimated) and a model, described in `taxonomy.INDICATORS`.
- *Tags* have one category, an optional parent and aliases (`tags`, `tag_aliases`). A track can have any number of them. Users can
  move, nest and merge tags; the worker never overwrites that. The preset taxonomy is versioned in code (`taxonomy.VERSION`).
- `confidence` is how sure a source is, **not** how strongly a track has the quality, and is not comparable across sources. No
  intensity score is introduced: nothing validates one until there are human labels (#7). The UI shows tags without a number and
  estimates from 0 to 1, never as a percentage. The raw CLAP similarity is now stored, so a score can be studied later.
- *Artists* are identified by Spotify id. The first is `primary`, one the title credits as a guest is `featured`, the rest are
  `contributor`. They are derived on every sync, without audio, and are not tags of the sound.
- *Dates*: the original value and its precision are kept. `recording_year` is the ISRC year when that is earlier than the release,
  otherwise the release year; the source is stored and unknown stays unknown. A decade is computed, never stored. The `era` tag
  category means a sound that recalls a period, which is a different thing.
**Consequence**: migration `016` derives everything from stored data; no track needs a new analysis. Matching does not change
here: artist roles and years are weighed in #4. MusicBrainz and Discogs could give a first release date; that is left out until
#4 shows a signal that deserves a rate-limited external lookup.

## D051 — Affinity orders, confidence informs, probability admits

**Context**: one hand-set weighted mean did every job. The softmax made Targets compete for 100 points and gave alternatives the
leftovers, so a track could not fit two Targets; genre and tempo lowered the ranking; a first approval of an artist could lower a
score (D049).
**Decision** (measured in `docs/eval/calibration-2026-12-23.md`):
- Eight signals per pair: nearest members and centre of the sound, lead artist, guests, the artist's share of the Target, tags, tempo
  and year. Tempo and year ask whether the value is more typical of the Target than of the library. Key and genre vector are out,
  so a `camelot` profile override no longer affects the ranking.
- A listwise logistic model fitted on held-out membership turns them into an `affinity`, which only orders.
- `confidence` is calibrated for each pair on its own and replaces the "best Target is right" value of D033. `probability` adds the
  Target's size and decides admission through `Engine.admitted`.
- An approval adds up to 0.3 logits and can never subtract. The value is set by hand: nine decisions cannot fit it.
- Weights, curves and the date they were fitted live in `matching_weights.json`, written by `backend/scripts/fit_matching.py --write`.
**Consequence**: hit@1 per Target goes from 0.568 to 0.630, MRR from 0.698 to 0.745. The numbers on proposals change meaning:
alternatives can score as high as the first choice, and nothing reads above 83. Pending proposals are recomputed at the next regeneration.
**In the Deck** (changes D053): the first choice is always offered, so no track is silently left out. The other cards need a
`probability` of at least 0.20, so **a track can get fewer cards than the number in Settings**, which is now a maximum. On a copy of the real library, with a
maximum of 3, 66% of the track and Inbox pairs get 3 cards, 33% get 2 and 1% get one.
**In reviews** (changes D056): the margin is on `affinity` and both thresholds were measured again (`docs/eval/membership-review.md`). A
track's other Spotify ids are left out of the profiles too, and a Target that already holds the recording is never a better place.
Supersedes the scoring of D023 and the calibration of D033.

## D052 — Feedback is a separate, append-only record, and a judgement on a pair is followed, not weighed

**Context**: only Deck decisions existed. They cannot say "I like it, but not here", "wrong tag" or "not sure" (#17).
**Decision** (design and case matrix in `docs/FEEDBACK.md`, measures in `docs/eval/feedback-2026-12-23.md`):
- Seven kinds with three scopes: the track (`liking`, `familiarity`), one of its tags (`tag`, `quality`) and the track in one Target (`fit`,
  `reason`). A `note` goes with the track or the pair. Nothing is inferred from a skip, a rejection or silence.
- `feedback_events` only grows. The current state is the last event of each subject; withdrawing one returns it to *not rated*.
  Statements hold for the recording (ISRC), so the album and single versions share them and a remix does not.
- "It fits" puts the Target first at 100 and counts the track as a member of its profile. "It does not" puts it last at 0 and keeps
  the track out of the profile. "Not sure" takes one logit away. A wrong tag stops counting, a right one counts in full.
- Taste never changes the fit. `preference` and `variety` are separate outputs of `/matches`, for features that want them.
- Reasons, qualities and notes are collected and shown but do not rank: no data yet says how much they should weigh.
- Proposals pick feedback up at the next sync, not at every tap. A switch in Settings ranks without it and deletes nothing.
**Not done**: letting refused tracks count against others that sound like them. In the simulation it added at most 0.005 to hit@1 on the
real library, for two more constants set by hand.
**Consequence**: a single answer changes its own pair for sure and other tracks hardly ever. Migration `017`.
**In the Deck**: the reject slip has an optional "Why?" with the reasons, "I don't like it" and "Not sure it doesn't fit". A rejection
alone is still not feedback, and undoing it leaves what was said, which can be taken back in the Library.
**In reviews** (D056): a member said not to fit is asked about whatever the margin, and one said to fit is left alone.

## D053 — A proposal is one track, one source and one Target, decided on its own (changes D042)

> **Changed by D051**: N is a maximum, second and later choices must be likely enough, and percentages are no longer shared out.

**Context**: a track got a single proposal per Inbox and D042 spread one decision over all of them. A song that belongs
in two Targets could not be approved for both, and a rejection in one Inbox silently settled the others (#22).
**Decision**:
- `proposals` is unique per (user, track, source, Target). The engine's ranking is unchanged: its first N Targets each
  become a card, `choice` holding the place (1 to N). N is `choices_per_track` in Settings > Deck, 3 by default, 1 to 5.
  Admission thresholds and calibrated per-pair figures are left to #4 and #17, which can replace "first N" in
  `proposals._choices` without touching the rest.
- A decision touches its own card only. One gesture names two: sending a card to another Target approves that pair and
  closes the card as `replaced`; undo restores both.
- The deck shows every track's first choice before any second one. A later choice says so on its band and names the
  Targets the track is already approved for. The figure shown is the card's own share of the ranking, never copied from
  the first choice: second and third choices are often a few percent even when their raw match is nearly as good.
- Changing N, or regenerating, only adds and removes undecided cards. A decided pair keeps its place among the N.
- A track in a Target is settled there. Its other choices from the same Inbox stay open until it leaves that Inbox.
- Two cards may disagree on moving or copying out of the same Inbox. An explicit copy wins, then an explicit move, then
  the Inbox's switch. The apply adds to every Target first and removes from the source last, once, and only if the
  additions landed. A removal that fails is kept (`removal='queued'`) and finished by the next apply.
- The apply preview says how many undecided choices close because their track leaves its Inbox.
**Migration 011** rebuilds `proposals` and `decisions` keeping ids, statuses and dates. An old decision, which had no
source, is attached to the proposals it matches; with no match it keeps a NULL source and holds for every Inbox.

**Measured** on a synthetic library of 10,700 waiting tracks, 26 Targets and 32,100 cards: 0.1 s to open or shuffle the
deck, 6 ms per decision, 15 to 17 s to regenerate in the background, nearly all of it spent ranking each track once.

## D054 — Decisions are kept as an append-only history, and corrected in the Deck itself

**Context**: undo lived in the page and was gone after a reload, and `decisions` kept only the latest outcome (#21).
**Decision**:
- `decision_events` records every status change of a (track, source, Target): who made it (deck, history, undo, apply or
  migration), from what, to what and when. Database triggers refuse updates and deletes. `proposals.status` stays the
  current state and `decisions` stays what the engine reads. Undo is one more event, never a deletion.
- `proposals.revision` counts status changes. The client sends the one it was looking at; a stale correction gets a 409
  and the Deck reloads instead of overwriting the newer decision.
- History is a sheet in the Deck (`H`), one row per pair with its full trail. Review opens the pair as the usual card on
  top of the queue, which does not move. Closing it changes nothing; "Undecide" returns it to the deck.
- Undo restores the previous status, which for a reviewed card may be approved or rejected rather than undecided.
- Undeciding a pair that was picked from another card also reopens that card, so the track is not lost.
- Once Spotify has the outcome (applied, skipped, or a removal under way) the decision is locked and says so. Moving a
  track that is already in a Target is a new, separately confirmed review (#18), not an undo.
**Migration 012** fills the history from the decisions already made. Earlier corrections were overwritten and cannot be
recovered, so each of those pairs starts from its latest known outcome.

## D055 — A rejection says what it covers and what happens to the source

**Context**: every rejection meant the same thing, and never touched the source (#24).
**Decision**:
- Two independent choices, each with a default in Settings > Deck: `reject_scope` (this proposal only, or the whole track)
  and `reject_source` (keep the track in its source, or remove it on apply). Both start from the choice that loses nothing.
- After a rejection the Deck shows a slip with both, prefilled. It does not ask: the decision is already saved, and
  changing the slip edits that one decision. The defaults do not move.
- Ignoring a track is its own fact, `track_suppressions`, not a set of rejections. "Not here" is not "I dislike it", which
  matters for #17. Undecided cards of an ignored track become `ignored`: hidden, same ids, back when it is taken back.
  Approvals already made stay.
- A removal is only queued. It has its own section in the Apply summary, where it can be cancelled without cancelling the
  rejection. The apply reads the source again before removing, like every other write.
- An approval that explicitly keeps the track in the same source wins over the removal. If an approval of the track could
  not be written, the removal waits, because the source may be its only place.
- A source that is not yours offers no removal. If the default asks for one, the rejection keeps the track.
- A completed removal locks the decision (D054). Undo never claims to reverse something Spotify already did.
**Migration 013** adds `proposals.reject_scope` and `track_suppressions`. Rejections already made read as "this proposal
only, kept in source", which is what they did.

## D056 — A track in a Target can be reviewed, and what the user decided about it holds

**Context**: Targets were destinations and learning material only. A Target can grow tracks that do not represent it, and
nothing asked about them (#18). Until now every member counted the same, however it got there.

**What a membership is.** `target_memberships` (a view) derives one state per track and Target from Spotify and the
decisions. No second copy can drift from them:

| State | Meaning | Reviewed? |
|---|---|---|
| `imported` | Spotify has it there. Never read as a choice | Yes |
| `assigned` | The user approved it into this Target | No, it is stable |
| `confirmed` | The user was asked and kept it | No, it is stable |

**The advice.** `reviews.advise` scores each track with the track itself left out of every profile:
- *at home*: nothing fits better by at least 2 points of affinity, or the better Target already has it too. Nothing is asked.
- *move*: a Target it is not in fits better by that margin, with confidence of 30 or more.
- *doubt*: the margin is there, the confidence is not. The advice is to keep it, and the user can say so for good.

**The decisions.**
- A review is a proposal of `kind` `review` whose source is the Target. The Deck, history, undo, reject options and apply
  are the same ones. Keeping it is that proposal with the Target equal to the source: `confirmed`, nothing to write.
- A move takes the track out of the old Target, because that is what the card asks. One tap makes it a copy.
- Rejecting a move is not a confirmation. That move does not come back, and the state stays `imported`.
- Putting it off records nothing. Choosing another Target by hand is recorded with `instead_of`.
- The reject defaults of D055 are about Inboxes: a review always starts from "this match only, stays".
- Confirmations do not feed the matching engine yet. That is a choice for #17.
- After `review_after_months` (12, or never) a decision can be looked at again, only for a clear move. The old decision
  stays on record, the card shows its date, and nothing moves by itself.
- Two crossed moves never remove a track from both Targets: a track that is landing somewhere does not leave from there.
- Only Targets you own are reviewed, since Spotify lets Stub remove from no others.

**When it runs.** When "Review Targets" is opened and the last look is over 24 hours old, or on request. It runs in the
background without holding the write lock: 24 s for 7,200 synthetic memberships in 24 Targets.

**Profile strategies compared** in `docs/eval/membership-review.md`: learning a Target only from its undoubted members
found a few more misplaced tracks but roughly doubled the wrong moves, so profiles keep using every member.
**Migration 014** adds `proposals.kind` and the view. No existing row changes.

## D058 — Sets are built from the analyzed library, in a searched order (revises D001)
**Status: accepted on 2026-12-23.** Issue #15. Full design in `docs/SETS.md`, measurements in `docs/eval/sequencing/`.

- D001 kept the generator out until the library was in order. It is now, so D058 lifts that for sets made from tracks
  already in the library. Discovering new music stays out of scope.
- A brief starts from Targets, tags or a sentence, together or alone. Tags to include or leave out are limits, like the
  Library filters. A sentence only ranks: CLAP is too uneven on moods to throw tracks away on its word.
- A sentence is not a new tag in `tag_vocabulary`, where it would shift the tags already given. It is read once by the
  text model, in the background, and then kept.
- Choosing and ordering are one search. With the same tracks, a richer cost gave no smoother joins than BPM and key; it
  followed the requested shape. Joins improved only when the search could trade tracks for others in reserve.
- Tracks the user pins never move. Rebuilding makes a new version and keeps the old ones.
- Stub creates a normal playlist after a confirmation (D004) and reads it back. The request that creates it is sent once:
  if its answer is lost, the user says which playlist it was. Spotify's Web API has nothing for Mix, transitions or Smart
  Reorder, so those stay manual.
- A playlist already created is never written again, and a set does not feed the matching engine.
- Creating needs the connection and is never queued (D061).
- The weights are a starting point chosen by hand. The blind listening test needs its own go-ahead from the user.

**Migration 018** adds five tables (`sets`, `set_versions`, `set_items`, `set_runs`, `set_join_ratings`). No existing row changes.

## D057 — Doubles are a separate tab, and Stub never picks the copy

**Context**: tracks repeat inside playlists, mostly under different Spotify IDs, and are shared across Targets, often on
purpose (#14). Spotify documents removal by track only: every copy of it in the playlist goes.
**Decision**: a Doubles tab, designed in `docs/DOUBLES.md`.
- Finding doubles is local and computed on request; results are grouped by the set of playlists that share tracks, so one
  rule settles many. It looks in Targets only until told otherwise, and any playlist can be protected.
- A double is the same Spotify ID, or the same ISRC with matching artist, version words, length and explicit flag. Weaker
  matches are suggestions no rule touches; other versions, remasters included, are not doubles.
- Every copy stays until the user takes it out, and one always stays in a playlist they own.
- One of several identical copies is kept by removing them all and adding it back, so its date added changes.
- A run needs the plan that was reviewed, checks Spotify again before the first write, logs every item, pauses instead of
  guessing after an outage, and can be put back. It never overlaps a sync or a Deck apply.
- `proposals` and `decisions` are not written: removing a double says nothing about taste.
- The Deck and Doubles never take the last copy between them: a copy the Deck is about to remove (an approved move, or a
  rejection that also removes) does not count as the one that stays, and copies in a decision not yet applied wait.
  When a track leaves a playlist altogether, its undecided cards and reviews from there go too. Decisions stay.

## D059 — Keep Python and React, and type the contract between them

**Status**: accepted by the user on 2026-12-23.
**Context**: #23 asks whether Stub should converge on one language. The full study is in `docs/STACK_STUDY.md`. No API operation
declares what it returns, so nothing checks what the frontend reads. The history shows no bug caused by it so far.
**Decision**:
- The backend stays in Python and the frontend in React and JavaScript. No second backend runtime.
- FastAPI routes declare their answers. Types for the frontend are generated from that and checked in CI through JSDoc.
- It is done in four phases, each its own pull request with no change in behaviour. It can stop after the second.

**Why**: on one Library slice, declared answers caught the same renamed field and removed state as a TypeScript backend, with 45
lines instead of a rewrite. They also refused a missing column that the TypeScript version let through.

**Alternatives set aside**:
- *TypeScript backend*: about 3,170 lines to rewrite, including sync, apply and login, and Python stays for Essentia and CLAP.
  Its lists took about 30 to 50% less time, mostly thanks to a newer SQLite, which Python can use too.
- *Python frontend*: 6.3 MB of runtime in the browser, or a rebuild of the Deck on another UI framework.
- *Go, Rust, RPC layers*: one more language or protocol with no problem found that they would solve.

**Costs and risks**: a response model for each JSON route and 58 type errors to clear. A wrong model can turn a working answer into
an error or drop a field, so tests compare answers before and after. Rollback is removing the models or the CI step.
**Reconsider when**: the audio models run in JavaScript at the recorded accuracy, the audio worker becomes a separate service, or
contract bugs still reach `main` after the last phase.

## D060 — Agents use Stub through an MCP server inside the app

**Context**: Claude Code and other agents should be able to search, decide and apply (#2) without a second set of rules and
without a way around the reviewed apply (D004, D026).

**Shape.** `backend/app/mcp_server.py` serves `/mcp` from the same process. Its tools call Stub's own HTTP API in process,
so they are one more client next to the PWA: validation, decisions and errors stay where they were. The module only says
who may connect, how the tools are described and which fields an agent sees.

**The official Python SDK, not our own implementation.** Stub prefers the standard library, and a tools-only server looks
small. But revision 2026-07-28 replaced the handshake and sessions with per-request metadata, and clients of both kinds are
in use:

| | SDK (`mcp` 2.4) | Our own |
|---|---|---|
| Protocol revisions | Both eras, kept up to date upstream | Two code paths to write, and to follow by hand |
| Schemas and validation | From type hints, with the pydantic Stub already has | To write |
| Cost | New packages, among them `httpx2`, `pyjwt` with `cryptography`, `jsonschema`, `opentelemetry-api`, `sse-starlette` | None |
| Tests | The official client against the real endpoint | A client of ours would share our mistakes |

The versions of FastAPI, Starlette and pydantic in use did not change. Reconsider if the SDK ever forces one of them.

**Streamable HTTP, not stdio.** Stub is a running server, often on another machine than the agent. A stdio server would need
a copy of the code or `docker exec` on every client, and a second process on the same database. HTTP reuses the loopback
port, Tailscale Serve and the Host check already there. It keeps no sessions, so a restart loses nothing.

**A bearer token, not OAuth, and not the network alone.** The UI trusts the tailnet, but an agent reads titles and names
written by strangers and acts by itself, so it needs a door of its own that can be shut:
- No token exists until the user creates one, so the endpoint is closed by default.
- `full` and `read` are separate tokens. A `read` one reaches a server that does not have the other tools, so no tool has a
  permission check to forget.
- Tokens live in `0600` files next to the database, like the Spotify ones. They are read at each request: replacing or
  revoking one counts at once. The command that creates one prints its path only.
- OAuth would add an authorization server for one user on a private network.
- `/mcp` is exempt from the CSRF header because it never reads the cookie. Requests with an `Origin` are refused.

**Writing to Spotify takes two calls.** The preview returns a fingerprint of the plan: every addition with its source,
Target and whether the track leaves, and every removal. The apply compares it with the plan it is about to run, the same
object, and refuses if they differ. After an apply the plan is another one, so a token does not work twice.
What Spotify changed in the meantime is still handled by the apply itself, which only ever skips.
`apply_to_spotify` is marked destructive and as requiring the user, so Claude Code asks every time.

**Local decisions are ordinary tools**: they can be reopened and nothing leaves Stub. They need the proposal's `revision`
(D054) and are recorded with origin `agent`, which the history shows. Unknown arguments are refused, because a misspelt
`keep_in_source` would otherwise move the track.

**Long jobs**: clients give up on a silent answer after about a minute. A sync or apply still going after 45 seconds is left
to finish and answers `running`; `get_status` has the outcome. It is kept in memory: after a restart the history and the
last sync tell what happened.

**Left out**: resources and prompts (the tools and the server's instructions cover the same ground, and clients support them
unevenly), and accounts, the Spotify app, the vocabulary and audio sources, which are not curation.
No migration.

## D061 — Deck decisions wait on the device; everything that writes to Spotify needs the connection

**Context**: the app opened offline but could show nothing, and a decision made without a connection was put back (#13, F03).
"The network never blocks the next card" was true only online. The server is on a private network, so a phone with signal
can still be unable to reach it.

**Decision**: SQLite on the server stays the only authority. The browser keeps two things in IndexedDB, with no library:
- **Answers**: the last reply of the GETs that draw the Deck, Library and Settings. Network first; the copy is used when the
  server cannot be reached or stays silent for 5 seconds, and the page says how old it is.
- **Outbox**: every Deck decision is written there before it is sent and removed when the server has answered, online too.
  So one path is tested all the time, and closing the app in the middle of a request loses nothing.

**Each request has an id, kept in the decision history.** If the answer is lost, the same request is sent again and the
server returns the answer it already gave instead of deciding twice or refusing its own decision. The id lives in
`decision_events.detail`: no migration.

**A waiting decision follows only its own device.** Revisions (D054) refuse a decision made on an old view. Several waiting
decisions on one track move each other's revision, so the answer says from which revision to which (`moved`), and only a
decision that stood on exactly the first one is carried over. If someone else touched the card, it is refused.

**A refusal is never silent.** The newer decision stays. The refused one is kept on the device, with the reason, until the
user has read it. Only a clear "no" counts as a refusal: no connection, an expired login or a server error keep it waiting.

**Never queued**: Apply, Doubles, sync, and every setting. Coming back online sends decisions, and a decision writes nothing
to Spotify. The Apply summary is always read live and says if something on the device is not in it.

**The service worker only knows files.** Each build has its own cache, filled completely before it takes over. Opening the
app asks the server first, for 3 seconds. An open app looks for a new version when it returns to the foreground and offers to
reload. API answers, and so audio, never go through it.

**Rejected**: Background Sync (Chromium only, and it would put a second sender in the worker; the open app does the same on
every browser); answers in the worker's cache (no way to merge waiting decisions into them, and harder to clear); a sync
library or a full copy of the database (one user, one kind of write); queueing settings or feedback (rare, and nothing is
lost by asking again).

**Limits**: decisions are sent when the app is open. Logging out needs the connection, clears both stores, and asks first if
decisions would be lost.
No migration.

---

## D062 — Settings changes can be taken back from the toast

Every setting changed with one tap says what changed and offers Undo while the message is up; a newer message replaces it,
so only the latest change can be undone. Undo writes the previous value through the same endpoint that changed it. A
playlist's role and credit go back with their "automatic or set by you" mark (`role_source`, `origin_source` on
`PATCH /api/playlists/{id}`), so later syncs keep deciding the ones that were automatic. Deck decisions keep their own
history, and there is no redo or log of settings changes.
No migration.
