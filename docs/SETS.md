# Sets: building a playlist in a deliberate order

Issue #15, decision D058. Approved and implemented on 2026-12-23. The weights are a starting point: the listening test in
section 10 has not been done.

Prototype: open `docs/ui/prototypes/sets/index.html` in a browser (invented data, no server needed).
Experiment: `docs/eval/sequencing/` (script and aggregate results).

## Summary

- A new tab, **Sets**, picks tracks from the analyzed library and puts them in an order. The user says what the set should
  sound like, which shape it follows and how smooth the joins must be, then edits the result by hand.
- Spotify's Web API can create and order a normal playlist. It offers nothing to switch on Mix, set a transition or run
  Smart Reorder. Those stay a manual step in the Spotify app.
- The order is found by searching over whole sequences. On real tracks, compared with ordering by BPM and key only, the
  joins are **not** smoother with the same tracks. What improves is the shape. Joins improve once the search may also
  swap a track for one in reserve, so choosing and ordering happen together.
- No number here proves that a join sounds good. A listening test is part of the plan, before any weight is tuned.
- Nothing is written to Spotify until the user confirms, and an edited playlist is never overwritten.

## 1. What Spotify allows

Checked on 2026-12-23 against the official documentation.

| Topic | Documented | Consequence |
|---|---|---|
| Create | `POST /me/playlists` with name, description, `public`, `collaborative`. `public` **defaults to true**; the name need not be unique | Always send `public` explicitly. A lost reply can leave a duplicate, see section 7 |
| Add | `POST /playlists/{id}/items`, up to 100 URIs, kept in the order given. Returns a snapshot | Batches of 100, one after the other, each with its `position` |
| Reorder or replace | `PUT /playlists/{id}/items`, either a range move or up to 100 URIs that overwrite everything | Range moves only for an update the user reviewed. Never replace |
| Read back | `GET /playlists/{id}/items` and the playlist's `snapshot_id` | The final order is verified, not assumed |
| Scopes | `playlist-modify-private`, `playlist-modify-public` | Already granted, no new login |
| Quota | Per developer account, limits unpublished. `QUOTA_EXCEEDED` must not be retried automatically | A 25-track set costs about 4 requests: create, add, read items, read snapshot |
| **Mix, transitions, Smart Reorder, Automix** | **No endpoint, field or scope** in the reference or in the February to December 2026 changelogs | Manual, in the app |
| Audio | The Developer Policy forbids letting a system "segue, mix, re-mix, or overlap" Spotify content | Stub must not play its own transitions |

What the Spotify app does, from its own pages:

- **Mix** is for Premium, on a playlist the user created. It applies Auto transitions, then volume, EQ and effects can be
  edited per transition. BPM and key are shown per track. With Spotify Connect the playlist plays without the mix.
- **Smart Reorder** rearranges a mixed playlist by BPM and key. Used on a set from Stub it would replace its order, so
  the final screen says to leave it alone.
- **Automix** is a different setting, for select Spotify playlists.

Sources: [Create Playlist](https://developer.spotify.com/documentation/web-api/reference/create-playlist),
[Add Items](https://developer.spotify.com/documentation/web-api/reference/add-items-to-playlist),
[Update Items](https://developer.spotify.com/documentation/web-api/reference/reorder-or-replace-playlists-items),
[Quotas & Rate Limits](https://developer.spotify.com/documentation/web-api/concepts/rate-limits),
[Developer Policy](https://developer.spotify.com/policy),
[Mix](https://newsroom.spotify.com/2025-08-19/mix-your-favorite-playlists-seamlessly-by-adding-your-own-transitions/),
[Smart Reorder](https://newsroom.spotify.com/2026-02-25/smart-reorder-playlist-mixing/),
[Mixed Playlists](https://support.spotify.com/article/mixed-playlists/),
[Transitions](https://support.spotify.com/article/tracks-transitions/).

**Not verified:** whether a mixed playlist keeps its transitions when the API later moves its tracks. That needs writes to
a real account. Until it is tried, an update warns that custom transitions may be lost.

## 2. What the library knows

Measured on a private copy of the production database (tokens removed, counts only, deleted afterwards).

- 18,664 tracks, 18,096 analyzed (97%). Every analyzed track has BPM, key, loudness, moods, genres and an embedding.
- The same recording analyzed from two different videos (191 pairs) shows how far each signal can be trusted:

| Signal | Agreement | Use |
|---|---|---|
| BPM | 91% within 2%, 94% counting half and double time | Strong |
| Key | 88% identical; 78% when `key_strength` is under 0.6, 97% above 0.75 | Weighted by its own strength |
| Danceability | Median 0.99, saturated | Not used |

What it does **not** know: how a track begins and ends. Features come from a few windows and describe the track as a
whole, so nothing can be said about intros, outros, a vocal over a vocal, or the best point to cross. The UI never claims it.

**Intensity.** There is no energy field. Intensity is the average library rank of loudness, "aggressive", "party" and the
opposite of "relaxed". It is an estimate and is always labelled so.

## 3. The flow

1. **Brief.** *Sounds like*: Targets as wristbands, tags to include or leave out, and an optional sentence. *Shape*: Warm up, Full night, Peak time,
   Wind down, No shape. *Joins*: Seamless, Balanced, Adventurous. *Length*. *Limits* (a sheet): BPM range, tracks per
   artist, whole library or only those playlists, artists to leave out. The bar at the bottom counts what fits and what
   was left out because it is not analyzed. If too few fit, it names the limit that removes the most.
2. **Set.** The tracks are one strip of tickets, still attached along the perforation. Where a join is rough the strip is
   torn and says why ("Keys clash, 4A into 1A"). Above it, estimated intensity against the shape that was asked for.
3. **Fix a join.** Put a track in between, replace the second one, or keep it: a jump can be on purpose.
4. **Edit.** Drag, or move with buttons and arrow keys; pin, swap, leave out. Anything placed by hand is pinned.
   *Rebuild the rest* keeps every pin and makes a new version; earlier versions stay and can be compared.
5. **Create.** Name, description, profile visibility (off by default), one confirmation.
6. **Report.** What was read back from Spotify, the two taps that switch on Mix, and later "which joins worked?".

Not the same as its neighbours: Reshuffle (#11) renews the Deck's queue, matching files a track into a Target, Doubles
removes copies. A set creates a new playlist and changes nothing else. A finished set is an ordinary playlist with role
`archive`, so it never becomes a Target or an Inbox by itself and does not teach the matching engine.

**Navigation.** Sets is the fifth section. At 390 px the four tabs fit as text and Settings becomes an icon beside the
sync button. Under 376 px the logo goes too. The prototype was checked at 390, 320 and 1440 px.

## 4. Choosing the tracks

Two questions are kept apart: does a track suit the brief, and does it follow the one before it.

1. **Hard limits first**: analyzed, inside the BPM range, not excluded, one track per recording (same ISRC), an embedding
   similarity under 0.97 with those already chosen, at most N per artist. Limits are never relaxed silently: if too few
   tracks fit, the bar says how many and which limit removes the most.
2. **Fit**: the similarity the matching engine already computes for a Target (CLAP centroid and nearest members, tags,
   genres). With several Targets a track needs to suit one of them, not their average, which may be a sound nobody chose.
3. **Reserve**: 1.5 times the tracks needed go on to the ordering step.

### Targets, tags and the sentence

A brief needs at least one of the three. They add up, and each does what it is good at.

| | Limits which tracks may enter | Ranks them |
|---|---|---|
| Targets | Only with "Only those playlists" | Yes, by the best of those chosen |
| Tags to include | Yes: one of the chosen genres, one of the chosen moods, one of the other tags | Yes |
| Tags to leave out | Yes | No |
| Sentence | **Never** | Yes |

The fit is the mean of the parts in use. A tag the user corrected on a track counts as corrected (D052).

- **Tags are the Library's own**, with the same rules as its filters, so a choice means the same in both places.
- **The sentence is a CLAP text embedding** compared with the stored track embeddings. It does not filter because CLAP is
  weak on some moods: on this library it agrees with the mood model on "aggressive" and "chill" (0.65 to 0.69) but not on
  "uplifting" against "happy" (-0.09). The brief names the closest tracks, so the user can judge what was understood. The
  model was trained on English captions, and the screen asks for English.
- **It does not become a tag.** In `tag_vocabulary` it would enter a per-category softmax and shift the tags already
  given. It is kept instead: the same sentence is instant the next time, and recent ones are offered again.

**How long it takes.** Measured on the production host in a throwaway container with the production image and no network,
with the machine under heavy load (18 on 12 cores): 44 s for the first sentence, 18 s for another, nothing for a repeated
one. The model runs in a child process that goes away, and peaked at 1.5 GB (D029 noted about 1.1). A quiet machine is
probably faster; that was not measured. So the sentence is read in the background, one at a time, only when the user
leaves the field or asks. The screen says "20 to 45 s, once", counts the seconds, and offers to build without it.

## 5. Ordering them

### The cost of a join

Each part runs from 0 (easy) to 1 (hard).

| Part | Rule | Seamless | Balanced | Adventurous |
|---|---|---|---|---|
| Tempo | Free up to 1% apart, 1 from 8%. Half and double time allowed, at a cost of 0.25 | 0.35 | 0.27 | 0.12 |
| Key | Camelot: same 0; one step or relative 0.2; two steps or diagonal 0.6; else 1. Pulled towards 0.5 when a key is weak | 0.25 | 0.20 | 0.08 |
| Sound | CLAP similarity, scaled between the library's 5th and 99th percentile | 0.20 | 0.25 | 0.40 |
| Intensity step | Difference in rank, 1 from half the scale | 0.10 | 0.13 | 0.15 |
| Genre | One minus the similarity of the genre scores | 0.10 | 0.15 | 0.25 |

The weighted sum `c` is counted as `c + c²/2`, so one bad join costs more than two halfway ones. The same artist twice in
a row adds 0.5, with one track between them 0.15.

Loudness is left out of the join: Spotify has a volume normalization setting, assumed to be on. The weights are a starting point chosen by
hand. No evidence supports them beyond section 6.

### The cost of a set

Average join, plus the average distance from the shape, plus how far each track is from the brief. The shape is compared
with ranks inside the set, so a quiet library can still build up.

### The search

Simulated annealing from a greedy start: reverse a stretch, move a block of one to three tracks, swap two, or trade one
for a track in reserve. It keeps the best order seen. It uses only numpy.

- **Pins hold by construction.** The search orders the free tracks and the pinned ones are put back in their places. A
  first version charged a penalty for moving a pin; in the prototype that left 5 rough joins where this leaves 1, because
  most moves were rejected.
- The app uses a fixed number of steps and stores the seed, so a result does not depend on the machine. The experiment
  below used a time budget.

### Missing signals

| Case | What happens |
|---|---|
| Not analyzed | Never chosen. Counted in the brief |
| Added by hand anyway | Its joins cost 0.5 per unknown part and are shown as "not analyzed", neither good nor rough |
| Weak key | Counts less, shown with a question mark |
| No ISRC | Duplicates are caught by title and artist, as in Doubles |

## 6. The experiment

Pools were built around random tracks of the real library, then ordered in different ways. Averages; the "Seamless"
objective, then a "journey" one with a heavier shape. Lower is better except for shape.

**25 tracks, 40 pools, Seamless**

| Order | Total cost | Average join | Worst join | Tempo jumps over 6% | Key clashes | Follows the shape | Time |
|---|---|---|---|---|---|---|---|
| Random | 0.815 | 0.492 | 0.688 | 65% | 65% | 0.01 | 0 |
| BPM ascending | 0.559 | 0.306 | 0.587 | 12% | 67% | -0.07 | 0 |
| BPM and key, searched | 0.483 | 0.262 | 0.498 | 13% | 31% | 0.00 | 0.5 s |
| Greedy | 0.497 | 0.275 | 0.590 | 19% | 33% | 0.15 | 0.1 ms |
| **Search** | **0.453** | 0.267 | 0.508 | 17% | 30% | 0.60 | 0.5 s |
| **Search with reserve** | **0.395** | **0.218** | **0.456** | **11%** | **24%** | **0.68** | 0.5 s |

**Larger sets, total cost** (Seamless / journey)

| Order | 50 tracks, 25 pools | 100 tracks, 15 pools |
|---|---|---|
| Random | 0.840 / 0.740 | 0.837 / 0.766 |
| BPM ascending | 0.512 / 0.569 | 0.476 / 0.555 |
| BPM and key, searched | 0.435 / 0.511 | 0.399 / 0.506 |
| Greedy | 0.447 / 0.483 | 0.398 / 0.477 |
| Search | 0.414 / 0.389 | 0.376 / 0.383 |
| Search with reserve | 0.366 / 0.340 | 0.336 / 0.333 |

The time budget was 1 s for 50 tracks and 2 s for 100.

What it shows:

- **With the same tracks, joins are not smoother than BPM and key.** 0.267 against 0.262 at 25 tracks, 0.206 against
  0.199 at 100. The total cost is 6% lower for Seamless and 24% for the journey, and that comes from the shape.
- **Letting the search trade tracks is what improves the joins**, by about 17% over BPM and key at 25 tracks. It is not a
  like-for-like comparison: it draws on half as many tracks again. That is the point of the design.
- **Sorting by BPM alone** leaves as many key clashes as random order.
- **The search is close to the best possible.** On 20 problems of 12 tracks solved exactly it is 0.3% off on average and
  1.9% at worst; greedy is 6.7% off. At 100 tracks, 16 s instead of 2 s gains another 4%.

What it does not show:

- The search minimizes the same cost it is judged by, so winning on total cost is expected. The fairer columns are
  tempo jumps, key clashes and shape.
- "BPM and key, searched" imitates what Spotify says about Smart Reorder. It is not Spotify's algorithm, which is not public.
- **Weak outside evidence.** In 61 playlists made by others, neighbours cost 3% less than random pairs of the same
  playlist, and less in 67% of them. Sound (-7%) and genre (-6%) carry that; tempo (-4%) and key (0%) hardly do. Most of
  those playlists are not DJ mixes, so this neither confirms nor refutes the weights.

## 7. Creating the playlist safely

A creation holds the existing `apply:{user}` lock. Generating and editing never call Spotify.

1. **Freeze.** The confirmation carries the version id and a hash of its order. A different order gives 409.
2. **Record, then create.** The run is stored as `creating` before the request. If the reply is lost, Stub does not try
   again: it lists the user's playlists, and shows any new, empty one with that name for the user to confirm or discard.
   The API has no idempotency key, so a blind retry could make a second playlist.
3. **Add in batches of 100**, storing progress and snapshot after each. After an interruption the playlist is read, and
   only the missing tail is added, provided what is there is exactly the start of the plan. Otherwise it stops and asks.
4. **Read back** items and order. A track Spotify did not accept is reported by name, never replaced.
5. **Limits and outages** pause the run, which can be resumed. A quota error is not retried automatically. A half-made
   playlist is kept and can be finished; Stub does not delete it by itself.

The items are always read, never inferred from a matching `snapshot_id`, which can lag behind (see `docs/DOUBLES.md`).

If the connection between the phone and Stub drops during a creation, the set is read again before anything else can be
pressed, so a second tap cannot make a second playlist.

**Changing it later.** A created playlist is never written again. A change in Stub makes a new version, which can become
another playlist. "See if it changed on Spotify" compares the items and says how many were added, removed or moved.

## 8. Data model and API

Migration 018.

| Table | Holds |
|---|---|
| `sets` | Name, description, status (draft, creating, paused, created), Spotify id, last snapshot |
| `set_versions` | Set, number, brief as JSON, seed, engine version, cost, time. Never changed after a newer one exists |
| `set_items` | Version, position, track, pinned, and how it got there (chosen, swapped, added) |
| `set_runs` | Audit of each write: request, items done, snapshot, error, times |
| `set_join_ratings` | Two tracks, the version, worked or not, the cost parts at that moment |

Tracks left out of a set live in its brief. The items keep a copy of title and artist, so a set stays readable if a track
leaves the library.

| Endpoint | Purpose |
|---|---|
| `GET /api/sets/options` | The tags that exist, with counts, and whether sentences can be read |
| `POST /api/sets/sentence` | Start reading a sentence, or ask how far it is |
| `POST /api/sets/count` | How many tracks fit a brief, and what the limits remove |
| `POST /api/sets`, `GET /api/sets`, `GET /api/sets/{id}` | Build the first version; list; open with joins explained |
| `POST /api/sets/{id}/versions` | Rebuild around the pins |
| `PATCH /api/sets/{id}/versions/{n}` | Order, pins, swaps, exclusions. Guarded by a revision |
| `GET /api/sets/{id}/versions/{n}/options` | Tracks to put instead of one, or between two |
| `POST /api/sets/{id}/create`, `.../resume`, `.../abandon` | Write to Spotify; finish a paused run; stop and leave Spotify as it is |
| `GET /api/sets/{id}/candidates` | After a lost answer: the new, empty playlists with that name |
| `GET /api/sets/{id}/remote` | What changed on Spotify since |
| `PUT /api/sets/{id}/ratings` | Which joins worked |

Embeddings for 18,000 tracks take 37 MB in memory. They are kept for 10 minutes after the last use. One build runs at a
time. On a synthetic library of 17,500 tracks, 34,700 playlist items and 210,000 tags, through the API on a busy machine,
loading the library took about 2.5 s, then a build 1.5 s for 26 tracks and 2 to 3 s for 144. Real data was not timed here.

## 9. How D001 changes

D001 kept the generator out of the initial scope because keeping the library in order came first. That order now exists:
the library is analyzed, sorted into Targets and reviewed. D058 lifts the exclusion for this case only: sets are built
from tracks already in the library, and never at the expense of the Deck. Finding music outside the library stays out.

## 10. Tests and evaluation

**Automatic**

- Engine: pins stay put, hard limits hold, no recording twice, artist spacing, same seed gives the same set, unknown
  signals, too few tracks, every track pinned, one and two tracks, 100 tracks inside the time budget.
- Regression: on a synthetic library, the search must beat greedy and stay within 3% of the exact order at 12 tracks, on average.
- Creation against the fake Spotify: lost reply on create, rate limit and quota between batches, a refused track, an edit
  halfway, resume, a stale hash, 101 tracks.
- End to end at 390, 320 and 1440 px: brief, fix, pin, rebuild, create, report; the same by keyboard only.

**By ear.** The part that matters, and it needs the user.

1. **Blind comparison.** For 6 briefs, three playlists: BPM and key, Stub, and a random order of the same tracks. Names
   hidden. The user listens in Spotify with Mix on and rates five joins each and the whole, in about 15 minutes a brief.
   This writes playlists to the account, so it needs explicit approval.
2. **Success:** Stub's joins rated at least as good as BPM and key, and its sets preferred overall in 4 briefs of 6. If
   not, the default becomes BPM and key with a shape, and the extra signals go.
3. **Then the weights.** With about 150 rated joins, check which parts predict "worked" and adjust. Not before.

## 11. What the user settled (2026-12-23)

- The name "Sets", Settings as an icon, tracks from the whole library by default.
- Themed playlists first. The order is a best effort, and the result of Spotify's Mix is accepted as it is.
- Both tags and the free sentence.
- The listening test, in principle. Creating its playlists still needs a separate yes.

## 12. Not done, or not known

- **The listening test.** Nothing shows yet that the joins sound good.
- **Ratings change nothing yet.** They are stored for the day there are enough to check the weights against.
- **Updating a created playlist**, or bringing changes made on Spotify back into a set.
- Whether Mix survives a later change through the API (section 1).
- Listening to a join itself. Stub's preview plays 30 seconds from the most energetic part, not the end of one track and
  the start of the next. Only Spotify plays the real thing.
