# Stub

A personal Spotify curator you swipe through. Stub syncs your Liked Songs and
playlists, listens to every track, proposes the playlist each one belongs in,
and lets you decide with a swipe. Nothing reaches Spotify until you approve it.

It is a mobile-first PWA: install it from the browser to the home screen, and
use it on desktop with the keyboard.

## Screenshots

Captured from the real app running against a fake Spotify library (`node scripts/screenshots.mjs`).

<p>
  <img src="docs/screenshots/deck-mobile.png" alt="Deck: one card per track with its proposed Target" width="240">
  <img src="docs/screenshots/targets-mobile.png" alt="Picking another Target for a track" width="240">
  <img src="docs/screenshots/library-mobile.png" alt="Library: track detail with audio figures and similar tracks" width="240">
</p>

| Deck | Apply |
| --- | --- |
| ![Deck on desktop](docs/screenshots/deck-desktop.png) | ![Reviewed apply sheet](docs/screenshots/apply-desktop.png) |
| **Library** | **Settings** |
| ![Library with track detail](docs/screenshots/library-desktop.png) | ![Playlist roles](docs/screenshots/settings-desktop.png) |

## What it does

- **Deck**: one card per track and proposed Target, in the Target's colour. Each track is proposed for its best
  three Targets (1 to 5, in Settings), and every card is decided on its own.
  Swipe right to accept, left to skip, up to pick another Target, down to keep
  it for later. With the sound on (speaker button, muted by default) a 30-second snippet
  plays as each card arrives. Keys: ← → ↑ ↓, Enter, X, 1–9, Space for sound, U to undo, A to apply, H for history.
- **Reject options**: after a rejection, choose whether it covers this match or the whole track, and whether the track
  leaves its Inbox on the next apply. The defaults are in Settings > Deck.
- **Review Targets**: pick it from the Deck's source menu to go through tracks that may be in the wrong Target. Keep them
  or move them; what you decide is not asked again until the time set in Settings > Deck.
- **Decision history**: every decision stays on record with its corrections. Reopen one in the deck to change it,
  until it has been written to Spotify.
- **Apply**: approved decisions are written to Spotify in one reviewed batch. By default a track moves: it is
  added to its Target and taken out of its Inbox when the Inbox is yours or Liked Songs (playlists you only follow
  can't be edited, so those are copied). Move or copy can be set globally in Settings, per Inbox, and per card on
  the deck (K) or in the Apply sheet. A track sitting in several Inboxes has its own cards for each. A conflict log records anything
  that changed meanwhile.
- **Sets**: build a playlist from your analyzed library, in an order meant to mix well. Say what it should sound like
  with Targets, tags or a sentence, pick a shape and a length, then pin, move and swap by hand. Creating it on Spotify
  asks first. Turning on Mix stays a tap in the Spotify app.
- **Doubles**: find tracks that sit in more than one playlist, or twice in the same one, choose which copies stay,
  review the removal and put copies back if you change your mind.
- **Library**: search every track, sort by one criterion and then another (BPM, then key), and combine
  filters: artist, album, genre, mood and other tags, tempo, length, Camelot key, playlist and role,
  curation and analysis state. Options come from your library, with a count each; the detail sheet shows figures, playlists and
  similar tracks, with the snippet on the artwork.
- **Settings**: playlist roles (Inbox, Target, Archive), the tag vocabulary,
  syncs, audio analyses and the account.
- **Agents**: Claude Code and other MCP clients can search, decide and prepare an apply. Writing to Spotify takes a
  preview and a confirmation of that exact plan. Off until you create a token: [`docs/MCP.md`](docs/MCP.md).

## How it works

```text
Spotify Web API -> incremental sync -> SQLite
                                      |-> zero-storage audio analysis (Essentia, CLAP)
                                      |-> matching against Target profiles -> proposals
PWA (deck, library, settings) <-------|-> reviewed apply -> Spotify
```

- **No invisible mutations**: additions, removals and moves stay proposals until approved.
- **Incremental sync**: snapshots and cursors mean only what changed is processed.
- **Zero-storage audio** (D018, D028, D038): `yt-dlp` resolves a URL, `ffmpeg`
  streams windows into RAM, Essentia measures BPM, key and loudness, CLAP gives
  the embedding and zero-shot tags. Snippets stream to the browser from memory.
  No audio file ever touches the disk; tests verify it.
- **Personal first**: one installation, one Spotify account, reached only over Tailscale.

The code targets the post-February-2026 Spotify Web API (`/playlists/{id}/items`,
no `popularity`, no batch fetches).

## Running it

```bash
docker compose up -d
```

That is all: no configuration file. Open `http://127.0.0.1:8090` (or run `scripts/serve-tailscale.sh` to reach it
from your phone over Tailscale) and the Connect screen walks you through creating the Spotify app and pasting its
Client ID. The first build downloads the audio models once. Details and optional overrides in
[`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

For development:

```bash
uv venv .venv -p 3.12 && uv pip install --python .venv/bin/python -r backend/requirements-dev.txt
npm install
npm run dev:api   # FastAPI on 127.0.0.1:8000
npm run dev       # Vite on 127.0.0.1
```

After changing `backend/app/api/contract.py`, run `npm run types`. Tests: `npm run typecheck`, `.venv/bin/python -m pytest`, `npx playwright test` (against a fake Spotify),
and `scripts/verify-golive.sh` on the server. To refresh the README screenshots:
`npm run build && node scripts/screenshots.mjs`.

## Documentation

- `PRODUCT.md`, `DESIGN.md`: product brief and the "Cloakroom" design system.
- `docs/ARCHITECTURE.md`: topology, data flow and the three pipelines.
- `docs/AUTH.md`: Spotify PKCE authentication, web and headless.
- `docs/SCHEMA.md`: the SQLite schema.
- `docs/OFFLINE.md`: what works without a connection, and how waiting decisions are sent.
- `docs/MCP.md`: connecting Claude Code and other agents.
- `docs/DECISIONS.md`: architecture decision record.
- `docs/AUDIO_MODELS_STUDY.md`: the audio model study (Essentia, CLAP, MERT, PENN).
- `docs/STACK_STUDY.md`: one language or two, compared and measured (#23).
- `docs/audio-intelligence-roadmap.md`: experimental directions (MERT-v2, MuQ,
  ensembles, temporal and emotional analysis). Nothing there is implemented or part of the MVP.
- `docs/REBRAND_PLAN.md`: how the curation board became Stub.
- `CONTEXT.md`: the domain glossary.

## References

- [Spotify Web API](https://developer.spotify.com/documentation/web-api)
- [Spotify: playlists](https://developer.spotify.com/documentation/web-api/concepts/playlists)
- [February 2026 Development Mode migration](https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide)

### Choose a YouTube recording for audio analysis

In Library, open a track with no successful analysis and choose **Add YouTube
link** or **Retry with YouTube link**. Paste a YouTube watch link, youtu.be
link, or 11-character video ID. Check the preview against the Spotify track.
Title, artist and duration warnings help identify a different recording.
**Use this video** queues analysis of the selected recording.

The detail shows when the track is queued, analyzing, analyzed, or failed.
After a failure, retry the same video or replace it. **Remove manual link**
returns the track to automatic matching. Sync and automatic retries keep the
saved selection. The detail labels the source of the last successful analysis
while a replacement runs. Video previews and analysis do not save audio files.
