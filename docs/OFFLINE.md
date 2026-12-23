# Offline

What Stub can do without a connection, and how. The reasons are in D061 (`docs/DECISIONS.md`). "Offline" also means "the
phone has signal but cannot reach the server", for example outside the private network.

## What works

| Part | Offline | Notes |
|---|---|---|
| Opening the app | Yes, after one visit | All files of the build are on the device, also after a restart |
| Deck: the cards | As last read | Up to 200 cards per source. An Inbox never opened alone is picked out of "All Inboxes" |
| Approve, reject, pick a Target, move or copy, ignore a track | Waits on the device | Survives reload and restart. Sent in order when Stub can be reached |
| Undo | Waits on the device | For this session's decisions; after a restart, use **Show** > **Take back** |
| Shuffle, history, reopening an old decision, "Why?" | No | They ask the server |
| Library: list, filters, track detail | As last read | Only lists and tracks already opened; the last 60 answers are kept |
| Settings | Read only, as last read | Playlists, Deck and Tags. Changes are refused and shown as not saved |
| Sets: those already opened | As last read | The list, and each version seen |
| Sets: building, editing, rating, creating the playlist | No, and never queued | The buttons are off and the bar says why |
| Doubles | No | It plans removals on Spotify, so it always works on fresh data |
| Apply, sync | No, and never queued | They say so. Coming back online never starts them |
| Cover artwork | Sometimes | Only what the browser still has; a card without cover shows its placeholder |
| Snippets, Spotify preview | No | Audio is never stored (D005) |
| Audio analysis | Not affected | It runs on the server |
| Log in, log out | No | Logging out has to end the session on the server |

## What is stored

| Where | What | Until |
|---|---|---|
| Cache storage `stub-<build>` | HTML, scripts, styles, fonts, icons. No API answer | Two builds later |
| IndexedDB `stub`, `answers` | The replies listed in `KEPT` (`src/api.js`): account name, playlists, Targets, cards, tracks, counts | Replaced by the next reply; ignored after 30 days; deleted on logout or for another account |
| IndexedDB `stub`, `outbox` | Decisions to send, and refused ones not yet read | The server answered, or the user read the refusal; deleted on logout after a warning |

No token is stored: the session cookie is `HttpOnly`, and Spotify tokens never leave the server.

`SHAPE` in `src/offline/store.js` must go up when the screens can no longer read older answers. A new `DB_VERSION` may drop
`answers` but must carry `outbox` over.

## How a decision travels

1. The Deck writes it to `outbox` with an id, the revision it was made on, and what it does to the screen.
2. `flush()` sends the oldest first, one tab at a time: after each decision, on start, when the connection or the app comes
   back, and every 10 seconds while the server cannot be reached.
3. Answered: it leaves the outbox, and the saved deck is updated with it.
4. No connection, 401, 403, 408, 429 or 5xx: it stays, and the banner says so. Nothing behind it overtakes it.
5. Any other error (usually 409, decided elsewhere): nothing is changed on the server, and the user is told.

The same id sent twice lands once (`decisions.replay`).

## Limits of the browsers

- **iPhone and iPad**: no Background Sync, so waiting decisions go out when Stub is opened again. Safari deletes the data of
  sites not used for 7 days, but not of apps added to the Home Screen: install Stub to rely on it. The installed app and
  Safari have separate storage.
- **Quota**: the copies take a few MB. If the device is full they are deleted to make room for a decision. If even that
  fails, or storage is off (some private windows), a decision without a connection is put back and shown as not saved.
- **Eviction**: Stub asks for persistent storage at the first decision. The browser may refuse; then a device that runs out
  of space can delete everything, waiting decisions included.
- **HTTPS**: service workers need it. Over plain HTTP the app does not open offline, but decisions still wait.

## Tests

`e2e/pwa.spec.js` (opening, restart, update, what is cached, logout), `e2e/outbox.spec.js` (lost answers, refusals, server
errors, full storage) and `tests/test_offline_ops.py`. They also pass in Playwright's WebKit with an iPhone profile:
`npx playwright test pwa outbox --config e2e/webkit.config.js`. That is the engine, not iOS: installing, the app switcher and
eviction need a real phone.
