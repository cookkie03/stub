# Doubles: removing duplicate tracks from playlists

Design for issue #14. **Status: waiting for approval, nothing is implemented.** "Doubles" is the working name of the tab.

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
| One occurrence | The reference lists **only `uri`** in each item. The playlists guide still speaks of `positions`, and requires them for local files | Two official pages disagree. Stub does not rely on `positions` |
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

**Not verified:** what `positions` really does today. Testing it needs writes to a real account, which this phase
excludes. If it works, it would preserve the date added for the 25 identical repeats. It is an optional experiment on a
throwaway playlist, only with the user's go-ahead, and the design does not depend on it.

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
One new migration (next free number at the time), new tables only:

```sql
CREATE TABLE double_scope (            -- where to look; no row = the default for the playlist's role
    playlist_id  INTEGER PRIMARY KEY REFERENCES playlists(id) ON DELETE CASCADE,
    mode         TEXT NOT NULL CHECK (mode IN ('skip', 'protect', 'change'))
);

CREATE TABLE double_choices (          -- what the user decided, one row per copy marked to leave
    spotify_user_id  TEXT NOT NULL REFERENCES spotify_users(spotify_id) ON DELETE CASCADE,
    playlist_id      INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    track_id         TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    occurrence       INTEGER NOT NULL DEFAULT 0,   -- nth copy of this ID in the playlist, not a Spotify position
    group_key        TEXT NOT NULL,
    created_at       TEXT NOT NULL,
    PRIMARY KEY (spotify_user_id, playlist_id, track_id, occurrence)
);

CREATE TABLE double_kept (             -- "keep them all"
    spotify_user_id  TEXT NOT NULL REFERENCES spotify_users(spotify_id) ON DELETE CASCADE,
    group_key        TEXT NOT NULL,                -- hash of the sorted track IDs, stable across syncs
    playlist_ids     TEXT NOT NULL,                -- sorted JSON; a new playlist reopens the question
    created_at       TEXT NOT NULL,
    PRIMARY KEY (spotify_user_id, group_key)
);

CREATE TABLE double_runs (
    id               TEXT PRIMARY KEY,
    spotify_user_id  TEXT NOT NULL REFERENCES spotify_users(spotify_id) ON DELETE CASCADE,
    kind             TEXT NOT NULL CHECK (kind IN ('remove', 'restore')),
    restores         TEXT REFERENCES double_runs(id),
    status           TEXT NOT NULL CHECK (status IN ('running', 'paused', 'completed', 'failed')),
    created_at       TEXT NOT NULL,
    completed_at     TEXT
);

CREATE TABLE double_run_items (        -- the audit log and the source for putting copies back
    id               INTEGER PRIMARY KEY,
    run_id           TEXT NOT NULL REFERENCES double_runs(id) ON DELETE CASCADE,
    playlist_id      INTEGER NOT NULL,             -- no foreign keys: the log outlives playlists and tracks
    track_id         TEXT NOT NULL,
    remote_position  INTEGER,                      -- read from Spotify just before writing
    added_at         TEXT,
    added_by         TEXT,
    action           TEXT NOT NULL CHECK (action IN ('remove', 'readd')),
    keeper           TEXT NOT NULL,                -- JSON: the copies this removal relies on
    status           TEXT NOT NULL CHECK (status IN ('planned', 'sent', 'done', 'skipped', 'failed')),
    reason           TEXT,
    updated_at       TEXT NOT NULL
);
```

`sync_conflicts_log` stays as it is: it belongs to proposals, and its rows have no run to undo.

### API (new router `api/doubles.py`, logic in `doubles.py`)

| Endpoint | Purpose |
|---|---|
| `GET /api/doubles/sets?mode=&match=&copies=` | Sets with counts and progress |
| `GET /api/doubles/sets/{key}?cursor=` | Tracks of a set, paged |
| `PUT /api/doubles/scope` | Skip, protect or change, per playlist |
| `PUT /api/doubles/choices` | Choices for one group, or a rule for a set. The server refuses to drop the last copy |
| `GET /api/doubles/preview` | The full plan and a `plan_hash` |
| `POST /api/doubles/runs` | Starts a run. Needs the `plan_hash` that was previewed, else 409 |
| `GET /api/doubles/runs`, `GET /api/doubles/runs/{id}` | History, progress and report |
| `POST /api/doubles/runs/{id}/restore` | Puts copies back |

## 8. Applying safely

A run holds the existing `apply:{user}` lock, so it never overlaps a Deck apply, and the sync lock, so a sync cannot
rewrite rows halfway through.

1. **Freeze the plan.** `plan_hash` covers the choices, the scope and the stored snapshots. What runs is what was shown.
2. **Read again.** For every playlist involved, including those that only keep a copy, ask for its snapshot. If it
   matches the stored one, the stored contents are current. Otherwise read all its items, then the snapshot once more,
   and repeat if it moved during the read.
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
5. **Identical copies.** Read all real positions and record the kept one. Remove the URI, then add it back once per kept
   copy, in ascending order, at the position it has after the removal. The re-add is recorded **before** the removal,
   so a crash between the two calls is finished at the next start, before anything else.
6. **Report**, then sync the changed playlists.

**Order across playlists.** All keepers are checked before the first removal, and a keeper is by definition a copy the
plan does not remove. Stopping at any point therefore leaves at least one copy of every track. The one exception is the
moment between the two calls for identical copies, which step 5 covers.

**Repeating is harmless.** Removing an absent URI changes nothing. Items left in `sent` are compared with Spotify
before anything is sent again; a re-add happens only if the copy is really missing.

**Limits and errors.** After a rate limit the run becomes `paused` and shows when it can resume; what is done stays
done. On `QUOTA_EXCEEDED` it does not retry on its own. A 403 fails that playlist and the others continue.

**A remaining gap.** Between the check and the removal, someone could delete the kept copy in the Spotify app. It is
less than a second, Spotify offers no transaction across playlists, and the log allows putting the track back.

### Putting copies back

- Available from the report and from past removals, until used.
- Each copy goes back to its old position, or to the end if the playlist is now shorter. Copies that are already back
  are skipped.
- It cannot restore the date added or who added it. In Liked Songs the track returns to the top. The review says so
  before confirming.

## 9. Test plan

**Matching** (`tests/test_doubles_match.py`): each level and each failed check; missing ISRC; accents, punctuation,
"feat."; live, radio edit, remaster and two different remixes stay apart; "Original Mix" equals no label; deluxe album
equals standard; looks-alike links do not chain.

**Choices** (`tests/test_doubles_api.py`): last copy refused by the server; only a read-only copy left is refused;
protected playlists never enter a plan; a set rule skips looks-alike tracks; "keep them all" survives a sync and
reopens when a playlist joins; default scope; Deck hold; a stale `plan_hash` gets 409; preview writes nothing.

**Runs** (`tests/test_doubles_apply.py`, against the fake): the fake first needs snapshots on removal, a snapshot limit
of 20 changes, a `position` when adding, and a local file in a playlist.

| Case | Expected |
|---|---|
| Copies with different IDs in one playlist | Only the chosen one leaves, the order is unchanged |
| Two and three identical copies, keep a middle one | One left, in the right place |
| Local file before the double | Real position used, not the stored one |
| Kept copy removed remotely after the review | Skipped, nothing removed |
| Track added remotely during the run | Still there afterwards |
| 429 in the second batch | Paused, resumed, no repeated write |
| Crash between removal and re-add | Finished at the next start, exactly one copy |
| 403 on one of three playlists | The other two complete |
| 101 removals; 41 in Liked Songs | Two requests each |
| Run and Deck apply together | The second gets 409 |
| Restore, twice | Back in place, second time no change |

**Interface** (`e2e/doubles.spec.js`, 390 and 1440 px): choose a set, apply a rule, make an exception, review, confirm,
report, put back; no write request before the confirm button; protected and read-only stubs disabled; choices survive a
reload; keyboard only; reduced motion; 44 px targets; no sideways scroll at 320 px; error, offline and empty states.

**Scale**: 35,000 entries and 6,000 groups. Target: sets in under 300 ms.

## 10. Proposed decision record (D057, added to `DECISIONS.md` on approval)

> **D057: Doubles are a separate tab, and Stub never picks the copy.** Finding doubles is local and computed on
> request; results are grouped by the set of playlists that share tracks. A double is the same Spotify ID, or the same
> ISRC with matching artist, version words, length and explicit flag; weaker matches are suggestions and other versions
> are not doubles. At least one copy always stays in a playlist the user owns. Removal is by URI with a fresh snapshot;
> one of several identical copies is kept by removing all and re-adding it, because the documented API cannot target one
> occurrence. Every run is previewed, confirmed, logged and can be put back.

## 11. Choices for the user

| # | Question | Recommendation |
|---|---|---|
| 1 | Name of the tab | **Doubles**: short enough to leave room for issue #15. Alternative: Duplicates |
| 2 | Where to look at first | **Targets only**; Inboxes, Liked Songs and archives on request |
| 3 | Remasters | **Another version**, not a double. Alternative: show them under Looks alike |
| 4 | Two identical copies in one playlist | **Allow it**, with the date reset disclosed. Alternative: list them and leave them to the Spotify app |
| 5 | Try `positions` on a throwaway playlist first | **Yes, once, in phase 2**: if it works, dates are preserved |
