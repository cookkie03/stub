# Sets: building a playlist in a deliberate order

Design for issue #15. **Proposed on 2026-12-23, waiting for approval. Nothing is implemented.**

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

1. **Brief.** *Sounds like*: Targets as wristbands, and an optional sentence. *Shape*: Warm up, Full night, Peak time,
   Wind down, No shape. *Joins*: Seamless, Balanced, Adventurous. *Length*. *Limits* (a sheet): BPM range, tracks per
   artist, whole library or only those playlists, artists to leave out. The bar at the bottom counts what fits and what
   was left out because it is not analyzed.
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
3. **Tags** (proposed after the user's first review, replacing the free sentence). The brief offers every tag Stub knows:
   genres, moods, feel, context. Each can be wanted or excluded. Typed text first looks for existing tags, then offers a
   new one made of those words. A new tag is a CLAP text embedding compared with the stored track embeddings, so no audio
   is analyzed again. Before it is saved, the user sees the best matching tracks and can discard it. It is stored in
   `tag_vocabulary`, but its scores are ranks within the library, kept apart from the zero-shot tags: adding it to their
   per-category softmax would shift the tags already given. A new tag ranks and never filters, because CLAP is weak on
   some moods: on this library it agrees with the mood model on "aggressive" and "chill" (0.65 to 0.69) but not on
   "uplifting" against "happy" (-0.09).
4. **Reserve**: 1.5 times the tracks needed go on to the ordering step.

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
for a track in reserve. It keeps the best order seen and stops on a time budget. It uses only numpy.

- **Pins hold by construction.** The search orders the free tracks and the pinned ones are put back in their places. A
  first version charged a penalty for moving a pin; in the prototype that left 5 rough joins where this leaves 1, because
  most moves were rejected.
- The seed is stored, but a time budget makes results depend on the machine. The app will use a fixed number of steps, so
  the same brief gives the same set.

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

**Changing it later.** The set remembers the last snapshot and order it wrote. On reopening, if Spotify's differ, the
changes are listed first. The user brings them into the set or makes a new playlist. An update is written only against the
version just read, as removals, additions and range moves, after its own confirmation.

## 8. Data model and API

Migration number to be taken at implementation time.

| Table | Holds |
|---|---|
| `sets` | Name, description, status (draft, creating, paused, created), Spotify id, last snapshot |
| `set_versions` | Set, number, brief as JSON, seed, engine version, cost, time. Never changed after a newer one exists |
| `set_items` | Version, position, track, pinned, and how it got there (chosen, moved, swapped, added) |
| `set_runs` | Audit of each write: request, items done, snapshot, error, times |
| `set_join_ratings` | Two tracks, the version, worked or not, the cost parts at that moment |

Tracks left out of a set live in its brief. The items keep a copy of title and artist, so a set stays readable if a track
leaves the library.

| Endpoint | Purpose |
|---|---|
| `POST /api/sets/count` | How many tracks fit a brief, and what the limits remove |
| `POST /api/sets`, `GET /api/sets`, `GET /api/sets/{id}` | Build the first version; list; open with joins explained |
| `POST /api/sets/{id}/versions` | Rebuild around the pins |
| `PATCH /api/sets/{id}/versions/{n}` | Order, pins, swaps, exclusions. Guarded by a revision |
| `GET /api/sets/{id}/versions/{n}/joins/{i}` | Parts of a join, tracks to put in between or instead |
| `POST /api/sets/{id}/create`, `.../resume` | Write to Spotify; finish a paused run |
| `GET /api/sets/{id}/remote` | What changed on Spotify since |
| `PUT /api/sets/{id}/ratings` | Which joins worked |

Embeddings for 18,000 tracks take 37 MB in memory. They are loaded for a build and released. One build runs at a time.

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

## 11. Implementation order

1. Engine, `count` and build endpoints, tests. 2. Brief, set, editing and versions, with drafts only. 3. Creation, report
and resume. 4. Listening test. 5. Ratings, and updates of an edited playlist.

Existing tags are part of steps 1 and 2. New tags come right after step 2, once the text model has been timed.

### First review by the user (2026-12-23)

- Agreed: the name "Sets", Settings as an icon on the phone, tracks from the whole library by default, the listening test
  (creating its playlists still needs a separate yes).
- The aim is themed playlists first. The order is a best effort, and the result of Spotify's Mix is accepted as it is.
- Open: tags instead of a free sentence, as described in section 4. The prototype still shows the sentence.

## 12. Not known yet

- Whether Mix survives a later change through the API (section 1).
- How long the text model takes to read a new tag. It runs in a short-lived process with a 764 MB checkpoint. It must be
  measured first; if slow, the tag is read while the rest of the brief is filled in.
- Listening to a join itself. Stub's preview plays 30 seconds from the most energetic part, not the end of one track and
  the start of the next. The prototype offers one listen button per track, and only Spotify plays the real thing.
- In the prototype, listening is silent, earlier sets are fixed examples and ratings are not kept.
