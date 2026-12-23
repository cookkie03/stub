# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

Mobile-first web app, installable as a PWA (Home screen, full screen, no browser chrome). Desktop stays supported, with keyboard shortcuts mirroring the gestures.

## Users

One person: the owner of a Spotify library of thousands of mostly electronic tracks. The primary scene is the phone, **on the move, one hand, headphones on**: commuting, walking, short breaks. Sessions last 2–5 minutes and get interrupted; lighting varies. Desktop sessions are longer and rarer.

## Product Purpose

Keep a Spotify library organised without effort. New tracks land in Intake playlists (Liked Songs, Release Radar, Inbox folders). The app analyses them (Essentia, CLAP: BPM, Camelot key, LUFS, tags) and proposes a Target playlist for each one, with a confidence score and match reasons. The user decides track by track. Approved decisions are written to Spotify in a confirmed batch.

Success: the Intake playlists drain in short sessions that feel quick and pleasant, and every track lands in the right Target.

## Positioning

A deck of real proposals backed by audio analysis of the user's own library, judged with a swipe: by ear first, data on demand. The decision mechanic is borrowed from swipe apps; the identity is a listening tool's. No dating-app vocabulary.

## Operating Context

- One card is one track, Inbox and Target. A track's second and third choices are cards of their own, shown after every first choice, and deciding one leaves the others (D053).
- Gestures on the proposal card: **right** = approve into the suggested Target · **left** = reject · **up** = pick another Target from a sheet ranked by fit · **down** = postpone to the end of the deck (stays `pending`, client-side only). Undo (rewind) is always available, and older decisions reopen as the same card from Decision history (D054).
- The source (all Inbox or one Intake playlist) is chosen with a compact selector, not a column.
- The front of the card shows artwork, title, artist and the suggested Target with its fit %. BPM, Camelot, LUFS, duration, tags and match reasons open on tap.
- Listening: an audio snippet (~30 s, from the most energetic part) plays automatically when a card reaches the top, after the one tap the browser requires. The backend streams it through yt-dlp in memory, with no file on disk (new endpoint, not built yet).
- Applying: a counter of approved tracks is always visible. At the end of the deck, or on tap, a per-Target summary opens and nothing is written to Spotify until the user confirms.
- The whole app is redesigned mobile-first: Board (deck), Library, Settings.
- Access only over Tailscale (HTTPS via `tailscale serve`).

## Capabilities and Constraints

- Stack: React 19 + Vite frontend, FastAPI + SQLite backend. Fonts are bundled, no CDN.
- Zero storage for audio: temporary audio lives only in RAM or tmpfs.
- No mutation reaches Spotify without explicit approval and a reconciliation log (D004, D016).
- Terminology from CONTEXT.md: Target, Intake/Inbox, Proposal, confidence, match reasons, Approved and Applied.
- Everything ships in English: UI copy, the product name, docs and code.
- Product name: **Stub** (2026-12-11), the torn cloakroom ticket. The repository is `cookkie03/stub` (renamed from `spotify-curator` the same day).

## Brand Commitments

- Distinct from Spotify's brand: no Spotify green, no imitation of its UI.
- No recreation of Tinder's look or vocabulary: the swipe gesture is the only borrowing.
- D015: no generic or boilerplate UI; design is co-designed with the user.

## Evidence on Hand

Real data from the user's library in the local SQLite DB: playlists, tracks, artwork URLs, audio features, tags, proposals. Earlier UI work: `docs/ui/brief.md`, prototypes in `docs/ui/prototypes/`, screenshots in `docs/ui/`. No testimonials or other users exist.

## Product Principles

1. **The ear decides, the data confirms.** Sound and artwork come first; numbers are one tap away.
2. **One thumb, zero waits.** Every decision is a gesture within thumb reach and is applied optimistically; the network never blocks the next card.
3. **Every swipe can be undone; every write is confirmed.** Decisions are cheap and reversible until the batch to Spotify is confirmed.
4. **Short sessions are first class.** The app resumes exactly where it was left and makes progress visible.

## Accessibility & Inclusion

Every gesture has an equivalent button and keyboard shortcut. Respect `prefers-reduced-motion`: tracking stays, flings and bounce go. Hit targets ≥ 44 px. Content must stay readable in direct sunlight.
