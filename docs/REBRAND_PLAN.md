# Rebrand plan — "Stub"

Date: 2026-12-11. Scope: deliver the swipe-deck rebrand (D036) end to end, so the whole app is
the mobile-first "Cloakroom" product, named **Stub**. This plan is written so the agent can
carry every slice through on its own; the few points that need the user are listed as gates
and never block the slices that don't depend on them.

## Name

**Stub** (user's call delegated to the agent, 2026-12-11). The torn cloakroom ticket: it's the
logo, the numbered pile that grows with every approval, and the gesture itself (hand a track
in, keep the stub). Four letters fit under a phone icon. At first the repository kept
the technical name `spotify-curator`; at the user's request it was renamed `cookkie03/stub` on
GitHub and locally, with the image and container, once the rebrand shipped. The data volume
keeps its old name so the database carries over. "Cloakroom" stays the name of the visual world in `DESIGN.md`.

## Audit (2026-12-11)

| Area | State | Gap |
|---|---|---|
| Deck (curation) | Done, reviewed, e2e (slice 1) | Listening is the Spotify embed; no autoplay snippet |
| Logo, icons, PWA manifest | Done | Name still "Curator"; no service worker, so no offline shell |
| Copy | All English (D037) | — |
| Shell / navigation | Top pill tabs, sync button | Wordmark says Curator |
| Library | Old desktop table, only recoloured | On 390 px the filters take a third of the screen, the table is a cramped grid, the detail panel uses the old mono type |
| Settings + Connect | Old desktop tables, only recoloured | Playlist roles table doesn't fit a phone; tags/jobs/conflicts are desktop lists |
| Legacy CSS | ~70% of `styles.css` is board/library/settings CSS from the dark theme | JetBrains Mono, `--amber`, dead board rules |
| Motion & a11y | Deck reviewed | No motion review of the whole app, no screen-reader pass beyond the deck |
| Go-live check | `verify-golive.sh` section 7 still talks about the board keys | Needs the deck keys and screenshots |
| Production | Container on `debian` runs the old board build | Rebuild and redeploy after the slices |

## Slices

Each slice ends with: build, pytest, Playwright green; new or updated e2e for what changed;
screenshots at 390 and 1440 in `docs/ui/`; `graphify update .`; one or more commits on
`feat/deck-guardaroba`. UI slices also run the Impeccable flow for an extension of an existing
world: surface brief that inherits `DESIGN.md`, craft, `impeccable detect`, the finish reviewer
until it says ship, and the documenter when the system grows.

### S2 — Name and shell ✅ (802fa32)
- Wordmark, `<title>`, manifest `name`/`short_name`, apple title, README/PRODUCT/DESIGN product
  name → Stub.
- Navigation stays as top pills on the phone too (decided 2026-12-11): the deck's thumb row
  already owns the thumb zone, switching sections is rare, and a bottom bar would cost the card
  56 px on an iPhone SE. Revisit only if real use (G1) says otherwise.
- **Done when**: no "Curator" left in the UI, e2e green.

### S3 — Automatic audio snippet (the "headphones" promise) ✅
Changes D022 (ADR D038). Measured on `debian`: yt-dlp resolution 3.4 s, first MP3 byte 0.36 s once resolved, hence the prepare call: audio already resolved for analysis can
be streamed to the user's own device as a preview, never stored, tailnet only.
- `GET /api/tracks/{id}/snippet`: reuse the analysis match (`ytdlp_video_id`), resolve the
  signed URL with `yt-dlp -j` (kept only in an in-memory TTL cache, never written), and pipe a
  30 s window starting at ~40% of the track through `ffmpeg` to MP3 128 kbps on stdout, served
  as a `StreamingResponse`. No file, no `/tmp`. Tracks without a match answer 404 and the card
  falls back to the Spotify embed.
- `POST /api/tracks/{id}/snippet/prepare`: resolve ahead of time for the next card (warms the
  cache), rate-limited to one resolution every 2 s and never more than 3 ahead.
- Deck: one shared `<audio>` element (so autoplay keeps working after the first tap on iOS).
  The headphones button becomes an "auto-listen" toggle remembered in `localStorage`; when on,
  every new top card plays its snippet with a short fade in/out. Media Session metadata
  (title, artist, artwork) and actions: play/pause, next track = postpone, previous = undo.
  Space toggles on desktop.
- Tests: snippet endpoint against an in-memory HTTP WAV (like `test_zero_storage_end_to_end`),
  zero-storage assertion, 404 fallback, cache TTL; e2e with the endpoint stubbed.
- **Done when**: snippet starts in under ~1.5 s for a prepared card on the fake, zero-storage
  test green, embed fallback works.

### S4 — Library in Cloakroom ✅ (e557b04, 7e3e3c6, 86e125c)
- Phone: search field plus a "Filters" sheet (BPM range, Camelot, tag, role, analysis,
  playlist) instead of the inline row; list of track rows (artwork, title, artist, BPM/key in
  tabular Archivo, Target swatches) instead of the table; detail opens as a bottom sheet with
  play snippet, metrics, tags, playlists, similar tracks.
- Desktop: keeps the virtualized table and side detail, restyled to the system (no mono, no
  amber), keyboard unchanged (`/`, ↑↓, Enter, Esc).
- **Done when**: finish reviewer ships it, e2e covers filters sheet and detail sheet on 390.

### S5 — Settings and Connect in Cloakroom ✅ (7e3e3c6)
- Playlists & roles as cards on the phone: name, origin, track count, a segmented
  Target/Inbox/Archive control, "remove from source" switch; filters in a sheet. Desktop keeps
  a table.
- Tag vocabulary as wristband-style chips with an add form; background jobs, syncs, audio
  analyses and conflicts as compact status lists; account at the bottom.
- Connect screen as a Cloakroom welcome: logo, one ink button "Log in with Spotify", the
  manual flow folded below.
- **Done when**: finish reviewer ships it, e2e green on 390 and 1440.

### S6 — PWA and cleanup ✅ (9caf003)
- Minimal service worker: precache the app shell (HTML, JS, CSS, fonts, icons) so the PWA opens
  offline with a "you're offline" state; API calls always go to the network. Versioned by
  build hash, old caches deleted on activate.
- Remove dead CSS (board, old library/settings rules, JetBrains Mono import and package,
  `--amber`/`--cyan` aliases) once S4/S5 no longer use them.
- Haptics: `navigator.vibrate(8)` on commit where supported (Android); nothing on iOS.
- **Done when**: the offline shell e2e (`e2e/pwa.spec.js`) passes, CSS shrinks, e2e green.
- Filter-sheet facets (a count per option) are deferred: the sheet shows the live total in its button; per-option counts need a facets endpoint.

### S7 — Quality pass ✅ (finish reviews of S4/S5 closed; DESIGN.md merged)
- Impeccable motion reviewer on captured deck/sheet motion; `interrupt-ui` check on every
  sheet and the deck; reduced-motion pass.
- Accessibility: keyboard path through every screen, screen-reader labels, contrast on every
  token pair, 44 px targets.
- Bundle check; update `verify-golive.sh` section 7 to the deck keys and new screenshots.
- **Done when**: reviewers ship, `verify-golive.sh` runs clean locally.

### S8 — Deploy ✅ (approved by the user 2026-12-11)
- Rebuild the container on `debian` and run `scripts/verify-golive.sh`, saving a new
  `docs/eval/go-live-<date>.md`.
- **Gate G2**: deploying replaces what runs in production, so it waits for the user's OK.

## Gates (need the user, never block other slices)

| Gate | What | When |
|---|---|---|
| G1 | Try the deck and the snippet on the real phone (PWA from the home screen) and say what feels off | After S3 is deployed, or on a dev build over the tailnet |
| G2 | OK to redeploy the container | Before S8 |
| G3 | Re-propose the deck queue filters (D036) | After the first deploy with real use |
| G4 | Rename the branch away from "guardaroba" (optional) | Any time |

## Rules for autonomous execution
- Commit each coherent step on `feat/deck-guardaroba`; never push, never merge, never deploy
  without G2.
- No real write to Spotify; snippet audio never touches disk (the zero-storage test decides).
- English everywhere (D037). New decisions go into `docs/DECISIONS.md` as ADRs.
- Decisions taken on the user's behalf are listed in the end-of-slice report so they can be
  reversed asynchronously; the agent doesn't wait for answers.
