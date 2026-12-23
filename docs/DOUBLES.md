# Doubles: removing duplicate tracks from playlists

Design for issue #14, approved on 2026-12-22 and implemented (D057).

Prototype: open `docs/ui/prototypes/doubles/index.html` in a browser (invented data, no server needed).

## Summary

- A new tab lists tracks that sit in more than one playlist, or more than once in the same one. The user chooses which
  copies stay. Stub never chooses on its own, and one copy always stays.
- Finding doubles reads only the local database, so it costs no Spotify request and needs no scan button.
- Results are grouped by **the set of playlists that share the tracks**. In the library this was measured on, 4,523
  tracks shared between Targets fall into 249 sets, and the 25 largest sets hold 80% of them. One choice per set, with
  exceptions per track, makes the job finite.
- Spotify's documented removal works by track, not by copy: it takes out every copy of that track in the playlist.
  Keeping one of two identical copies means removing both and adding one back, which resets its "date added".
- Every run is previewed, confirmed, checked again against Spotify, logged, and can be put back.

## 1. How big the problem is

Measured on 2026-12-22 on a private copy of the production database (tokens removed, read only, counts only):
34,703 playlist entries, 17,436 distinct tracks, 13 of them without an ISRC.

| Matching by | Repeated inside one playlist | Present in two or more playlists |
|---|---|---|
| Spotify ID | 25 tracks, 25 extra copies | 6,474 tracks |
| ISRC | 226 recordings, 289 extra copies | 6,296 recordings |
| Title and first artist | 231 titles, 319 extra copies | 6,312 titles |

What this means for the design:

- **Inside a playlist, most repeats have different Spotify IDs.** Matching by ID alone would miss about nine in ten.
  It also means most of them can be removed safely one by one, because each copy has its own URI.
- **Across playlists, sharing is mostly intended.** A track can belong to two Targets. The tab must not present
  thousands of errors to fix, and must remember "keep them all".
- **Grouping by set works.** For owned Targets: 4,523 recordings, 249 sets; the top 10 sets cover 63%, the top 25 cover
  80%, the top 50 cover 90%.
- The ISRC grouping query took 69 ms, so results can be computed on request.

## 2. References

| | Spotify Dedup | SpotifyFinder | Utilify | Stub (proposed) |
|---|---|---|---|---|
| Inside a playlist | Yes | Yes | Yes | Yes |
| Across chosen playlists | Yes, plus Liked Songs | Yes | Yes | Yes, plus Liked Songs |
| Matching | ID, or title + artist + length (±2 s by default); remasters optional | ID, or name + artist + length | URI, or normalised title + main artist | ID, ISRC, then title + artist + length as a suggestion |
| Says why two tracks match | Label (Same ID, Fuzzy, Remastered) | Not described | Internal kind (`uri` or `name`) | Label and a sentence, with album and length per copy |
| Who chooses the copy that stays | A strategy (first or last added, original, latest release); across playlists, the user per match | The user picks what to remove | The user picks what to remove | The user, per set or per track |
| Protected playlist | Not described | Not described | Not described | Yes: compared, never changed |
| One of two identical copies | Not described | Not described | Removes all, adds back the kept ones | Same method, disclosed before confirming |
| Undo | No, suggests a separate backup service | Backup button before removing | Not described | Put back, from the report or later |

Sources: the public pages of [Spotify Dedup](https://spotify-dedup.com/) (home, guide, changelog),
[SpotifyFinder](https://www.spotifyfinder.com/), and the README and `duplicates.rs` of
[Utilify](https://github.com/pmv1051/utilify). None was run on an account; "not described" means exactly that.

Worth taking: Dedup's visible match labels and duration tolerance, SpotifyFinder's "choose the playlists first",
Utilify's fresh read before writing. Worth avoiding: "remove all" across a whole library, and a strategy that decides
in the user's place.

## 3. What Spotify allows

Checked on 2026-12-22 against the official documentation.

| Topic | Documented behaviour | Consequence |
|---|---|---|
| Endpoint | `DELETE /playlists/{id}/items`, body `items: [{uri}]`, up to 100 per request. `/tracks` was removed in February 2026 | Same call `apply.py` already uses |
| One occurrence | The reference lists **only `uri`** in each item. The playlists guide still speaks of `positions`, and requires them for local files | Two official pages disagree. In practice it removed nothing (see the trial below). Stub does not use `positions` |
| Snapshot | Sent with a removal, the change is applied to that version and merged into the latest. Works up to 20 changes back, then the request fails | Always send the snapshot that was just read |
| Positions and snapshots | Positions are read from the **latest** version even when a snapshot is sent | Removing by position could hit the wrong track if the playlist changed. Another reason to avoid it |
| Adding | `POST /playlists/{id}/items` with `position`, up to 100. No field for the date added | A re-added copy gets today's date and the user as adder |
| Replacing | `PUT` overwrites the playlist, up to 100 items | Never used: it would reset every date |
| Liked Songs | `DELETE` and `PUT /me/library?uris=`, up to 40. No position or date | The same ID cannot repeat there. Putting back moves the track to the top |
| Permissions | Owner, or collaborator on a collaborative playlist. Current scopes are enough | No new login |
| Local files | No Spotify ID; removal by URI does not work | Ignored, and stated in the UI only if a playlist has them |
| ISRC | `external_ids` was withdrawn in February 2026 and restored in March | Matching has to survive a missing ISRC |
| Quota | Counted per developer account, limits unpublished. `QUOTA_EXCEEDED` must not be retried automatically | Read only the playlists the run touches |

Sources: [Remove Playlist Items](https://developer.spotify.com/documentation/web-api/reference/remove-items-playlist),
[Playlists guide](https://developer.spotify.com/documentation/web-api/concepts/playlists),
[Update Playlist Items](https://developer.spotify.com/documentation/web-api/reference/reorder-or-replace-playlists-items),
[Quotas & Rate Limits](https://developer.spotify.com/documentation/web-api/concepts/rate-limits), and the
[February](https://developer.spotify.com/documentation/web-api/references/changes/february-2026),
[March](https://developer.spotify.com/documentation/web-api/references/changes/march-2026) and
[December 2026](https://developer.spotify.com/documentation/web-api/references/changes/december-2026) changelogs.

Reported by others, not in Spotify's documentation: Utilify's source calls removal by URI "the only shape known to
work", and Spotify Dedup says apps cannot remove tracks past a playlist's first 10,000 positions. The largest playlist
measured has about 6,100.

### Tried on Spotify

On 2026-12-23, with the user's go-ahead, on a throwaway private playlist holding A, B, A, C, A. After each write the
playlist was read at growing intervals, for one or two minutes.

| Request | Items returned | `snapshot_id` returned |
|---|---|---|
| `DELETE` of A with `positions: [2]` | Accepted, but all five entries were still there after 120 s | Previous one at 35 s, new one at 60 s |
| `DELETE` of A by URI | B, C from the first read, 0.3 s later | Previous one at 35 s, new one at 60 s |
| `POST` of A with `position: 0` | A, B, C from the first read, 0.4 s later; A has a new date added | Previous one at 35 s, new one at 60 s |

- **The items are current at once, the snapshot is not.** A matching `snapshot_id` does not prove that a stored list is
  current, so a run always reads the items.
- **`positions` removed nothing**, in this trial and in a shorter one before it. Both sent the `snapshot_id` Spotify
  was reporting, which was probably an older one, so this does not prove that `positions` never works.
- This is one small playlist on one day, not a documented guarantee.

### Two facts about Stub's own data

- `sync._read_entries` skips local files and episodes, then numbers what is left. `playlist_items.position` is
  therefore **not** Spotify's position in a playlist that contains them. It is good for display order, never for a write.
- Liked Songs has a made-up snapshot (`liked-<count>`), so its state is checked with `/me/library/contains`.

## 4. What counts as a double

| Level | Rule | In the UI |
|---|---|---|
| **Same track** | Same Spotify ID | Certain. Set rules apply |
| **Same recording** | Different IDs, same ISRC, same first artist, same version words, lengths within 3 s, both explicit or both not | Certain enough. Set rules apply |
| **Looks alike** | Same ISRC but one of those checks fails; or same title, first artist and version words, lengths within 2 s, different or missing ISRC | A suggestion. Never touched by a set rule; has a listen button per copy |
| **Another version** | Same base title and artist, different version words | **Not a double.** Mentioned as a note, never offered for removal |

Why ISRC alone is not enough: of 1,438 ISRCs carried by several IDs, 1,421 have lengths within 3 s, but 36 differ in
version words, 37 in the explicit flag and 10 in the first artist. ISRCs are also reissued for identical audio, so a
different ISRC does not prove a different recording.

**Version words**: live, remix, mix, edit, radio, extended, acoustic, unplugged, instrumental, demo, VIP, dub, bootleg,
rework, cover, karaoke, sped up, slowed, mono, stereo, remaster(ed). For remixes and edits the name counts too, so two
remixes by different people never match. Labels that mean "the normal one" are dropped: original mix, original version,
album version. Deluxe and expanded describe the album, not the recording, so they never separate two tracks.

**Remasters** are another version by default. In the measured library 63 titles carry the word.

Titles are compared lowercase, without accents, punctuation or "feat." credits. Looks-alike links never chain: if A
looks like B and B looks like C, A and C are not joined unless they match directly.

## 5. Use cases and behaviour

1. **Same track in two Targets.** Open the set, choose "Keep all only in X", then adjust single tracks.
2. **It belongs in both.** "Keep them all" hides it from the to-do count and Stub does not ask again. If a new playlist
   later joins the group, the question comes back, because that is new information.
3. **Repeated in one playlist.** Keep the first or the last added, for the whole playlist or per track.
4. **One playlist is untouchable.** Set it to Protect. It is compared, its copies show a lock, and nothing leaves it.
   This covers the issue's "reference playlist" without a third mode.
5. **A playlist I don't own.** It can be compared, never changed. It cannot be the only place a track survives, because
   its owner can remove the track at any time.
6. **Some of each.** With three or more copies any combination can stay.

Rules that always hold:

- Every copy stays until the user takes it out. No default choice, no automatic run.
- At least one copy stays in a playlist the user owns. The last one cannot be taken out.
- Choosing where to look is separate from what will change; the review lists both.
- The default scope is Targets only. Inboxes are the Deck's job, and archives are off until asked for.
- A track with an approved Deck proposal is held back until that is applied or undone. Otherwise the two flows could
  cancel each other out.
- Removing a double is housekeeping, not taste: nothing is written to `decisions`, so matching does not learn from it.

## 6. The tab

1. **Sets.** Switch between "Across playlists" and "Inside one playlist". Each row shows the wristbands that share
   tracks and how many. Filters: match level and number of copies.
2. **Where to look** (sheet). Each playlist is Skip, Protect or Can change.
3. **Tracks of a set.** The set rule on top, then one block per track. Each copy is a ticket in its Target's colour;
   its stub says "Stays". Tapping it tears the stub off: "Leaves". On desktop, sets and tracks sit side by side, with
   keyboard control.
4. **Review.** Playlists that change, with counts before and after and every track listed; playlists that stay as they
   are; which tracks have to be re-added. One button writes to Spotify and names the number of copies.
5. **Report.** Removed, skipped with the reason, re-added, and "Put the copies back". Past removals stay reachable.

The tab follows `DESIGN.md`: a hue only ever names a Target, a torn stub is ink and never red, and "Stays / Leaves"
reuses the Deck's words. At 390 px four tabs fit. A fifth (issue #15) will not fit beside the sync button, so
Settings should then become an icon.

Not in the prototype: the sync button, real audio, sheet dragging, error and offline states, list virtualisation.

## 7. Data model

Groups are computed, not stored: they change with every sync and take milliseconds. Only choices and runs are saved.
The tables are in `backend/app/migrations/015_doubles.sql`, described in `SCHEMA.md`: `double_scope` (where to look),
`double_choices` (copies marked to leave), `double_kept` ("keep them all", with the playlists it was decided for),
`double_runs` and `double_run_items` (the audit log, and the source for putting copies back).
`sync_conflicts_log` is not used: it belongs to proposals, and its rows have no run to undo.

### API (`api/doubles.py`; finding and choosing in `doubles.py`, writing in `doubles_apply.py`)

| Endpoint | Purpose |
|---|---|
| `GET /api/doubles/sets?view=&match=&copies=` | Sets with counts, the scope, what is pending, any unfinished run |
| `GET /api/doubles/sets/{key}` | Tracks of a set, same filters |
| `PUT /api/doubles/scope` | Skip, protect or change, per playlist |
| `PUT /api/doubles/choices` | The copies that leave one group. The server refuses to drop the last copy |
| `PUT /api/doubles/rule` | One rule for the tracks of a set that the filters show; never touches look-alikes |
| `PUT /api/doubles/kept`, `PUT /api/doubles/stay` | Keep every copy for good; take a track out of the plan from the review |
| `GET /api/doubles/preview` | The full plan and a `plan_hash` |
| `POST /api/doubles/runs` | Starts a run. Needs the `plan_hash` that was previewed, else 409 |
| `GET /api/doubles/runs`, `GET /api/doubles/runs/{id}` | History and report |
| `POST /api/doubles/runs/{id}/resume`, `.../restore` | Finish a paused run; put its copies back |

## 8. Applying safely

A run holds the existing `apply:{user}` lock, so it never overlaps a Deck apply, and the sync lock, so a sync cannot
rewrite rows halfway through.

1. **Freeze the plan.** `plan_hash` covers the choices, the scope and the stored snapshots. What runs is what was shown.
2. **Read again.** For every playlist involved, including those that only keep a copy, read all its items, with the
   snapshot before and after, and repeat if it moved during the read. A snapshot that matches the stored one is not
   enough: Spotify can report the previous one for up to a minute (section 3).
3. **Check every item.**

   | Found | Result |
   |---|---|
   | The kept copy is gone | Skip `KEEPER_GONE`; the other copy is left alone |
   | The copy to remove is already gone | Skip `ALREADY_GONE` |
   | More copies of that ID than at review | Skip `CHANGED_SINCE_REVIEW`, ask again |
   | No longer owned, or now protected | Skip `NOT_OWNED` or `PROTECTED` |
   | Approved in the Deck meanwhile | Skip `HELD_BY_DECK` |

4. **Write, one playlist at a time.** Mark items `sent` with position, date and adder, commit, then send the removal
   with the snapshot just read, in batches of 100 (40 for Liked Songs). Mark them `done` and store the new snapshot.
5. **Identical copies.** Read all real positions, remove the URI, then add it back once per kept copy, in ascending
   order, at the position it has in the final list. The re-add is recorded **before** the removal, so a crash or an
   outage between the two leaves a paused run; resuming compares the log with Spotify and adds only what is missing.
6. **Report.** The local lists are updated in the same step, and the next sync reads the changed playlists again.

**Order across playlists.** All keepers are checked before the first removal, and a keeper is by definition a copy the
plan does not remove. Stopping at any point therefore leaves at least one copy of every track. The one exception is the
moment between the two calls for identical copies, which step 5 covers.

**Repeating is harmless.** Removing an absent URI changes nothing. Items left in `sent` are compared with Spotify
before anything is sent again; a re-add happens only if the copy is really missing.

**Limits and errors.** After a rate limit or an outage the run becomes `paused`; what is done stays done, nothing retries
on its own, and no other run can start before it is resumed. A 403 or 404 fails that playlist and the others continue.

**A remaining gap.** Between the check and the removal, someone could delete the kept copy in the Spotify app. It is
less than a second, Spotify offers no transaction across playlists, and the log allows putting the track back.

### Putting copies back

- Available from the report and from past removals, until used.
- Each copy goes back to its old position, or to the end if the playlist is now shorter. Copies that are already back
  are skipped.
- It cannot restore the date added or who added it. In Liked Songs the track returns to the top. The review says so
  before confirming.

## 9. Tests

- `tests/test_doubles.py`: matching levels and failed checks, choices and rules, and every row of the table in section 8,
  plus rate limits, outages before and after the removal, lost replies, batches, locks and restore, against the fake.
- `e2e/doubles.spec.js`: rule, exception, review, removal with a kept copy that disappears, put back, the same track
  twice by keyboard, protection, 320 px, a failed load.

On a synthetic library of 17,000 tracks and 35,000 entries, all of them in Targets, the list of sets takes about half a
second. Choices show at once and save in the background.

## 10. Not done yet

- Keeping one of two identical copies resets its date added: removing by `positions` had no effect when tried (section 3).
- A look-alike is only offered between tracks that are not already certain doubles of something else.
- Local files are ignored without a mention, because the sync does not record them. When a playlist holds one, a copy
  put back may land a few places off, since the stored position skips local files.
