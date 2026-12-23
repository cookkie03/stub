# How Targets shape the matching, and what the models know about mood (2026-12-22)

Investigation for issue 7. It describes what the code does, measures it on a private copy of the real library, and ranks
what to change. Nothing in the ranking changes here: weights and calibration are issue 4, the tag model is issue 8.

Data: 18,584 tracks, 18,019 analyzed, 26 Targets (9 to 6,092 tracks). Aggregates only; Targets have no names here.
Raw numbers: [`signals-2026-12-22.json`](signals-2026-12-22.json), [`moods-2026-12-22.json`](moods-2026-12-22.json).

```bash
OPENBLAS_NUM_THREADS=1 python backend/scripts/matching_pairs.py --db /private/copy.db --out docs/eval/signals.json
python backend/scripts/eval_moods.py --db /private/copy.db --text-cache /private/cache --out docs/eval/moods.json
```

## In short

1. The tracks already in a Target **are** the ranking. There is no other description of a Target, except an optional
   `profile_override` that nothing in the UI sets.
2. The artist carries most of it, then CLAP. BPM, genre and tags, as they are combined today, make the ranking slightly worse.
3. The release gate (D035) no longer measures the engine: one Target now holds 84% of the sampled recordings, so always
   answering "that one" would score 84% top-1. A per-Target metric replaces it (D049).
4. EffNet's moods are stable but few, and `sad` and `relaxed` are nearly the same number. CLAP's moods describe sound:
   some follow EffNet, `uplifting` and `vocal-heavy` do not follow what they are named after. The CLAP era tag is not an era.
5. No human has labelled moods, so nothing here says a mood is *right*. The tool to collect labels exists; the labels do not.

## 1. What the engine does

| Step | Where | Behaviour |
|---|---|---|
| Profile | `matching.build_profile` | From the current members: CLAP centroid (2+ members) and every member embedding, BPM p10–p90 (3+), Camelot counts, mean tag and genre weight, artist counts |
| Loading | `Engine.load` | Rebuilt from `playlist_items` at every regeneration, so a sync or an apply changes the profile at once |
| Sound | `Engine.components` → `clap` | Half the mean similarity to the 5 nearest members, half the similarity to the centroid: both the single tracks and the aggregate count |
| Artist | `matching.artist_score` | Number of that artist's tracks in the Target (log, saturates near 7) scaled by their share of it (D035). Lead and featured artists count the same |
| Tags, genre | `matching._cos` | Cosine between the track and the profile. All tag categories share one vector; the BPM tag (`126bpm`) is in there too |
| BPM, key | `_bpm_score`, `camelot_compat` | Inside the band (half and double time allowed) or a decay; share of members in a compatible key |
| Total | `Engine.score` | Weighted mean over the signals that have data on both sides: 0.40 CLAP, 0.20 artist, 0.12 tags, 0.10 genre, 0.08 BPM, 0.05 key, 0.05 history |
| Confidence | `Engine.rank` | Calibrated chance that the *first* Target is right (D033). The others split the remainder, so they are not probabilities of anything |

Not used in the ranking: loudness, loudness range, danceability, instrumentalness (except as a tag), release date,
EffNet moods below 0.6.

### Decision history

- **Rejecting** a pair removes that Target for that track, for good. It says nothing about similar tracks.
- **Approving** adds a `history` signal for the same artists in the same Target, full after three approvals, weight 0.05.
- **Defect:** the total is a mean, so a new signal below the current mean pulls it down. A first approval enters as 0.33:
  if the other signals average 0.70, the score goes to 0.68. *Approving an artist once lowers that Target for the artist.*
  To fix with issue 4.
- There are 9 decisions in the library. No claim about their effect can be measured yet.

### Edge cases (pinned in `tests/test_matching_investigation.py`)

| Case | Today |
|---|---|
| Empty Target | Score 0, confidence 0, never proposed |
| 1 member | Artist, key, tags and genre only: no sound (2+) and no BPM band (3+) |
| Few members | Usable but weak, see the table below |
| Two sounds in one Target | The centroid falls in between, the nearest members keep the match alive |
| Artist present marginally | Scaled down by its share of the Target (D035) |
| Track already in a Target | Never a candidate (`proposals.intake_candidates`), so it cannot feed its own profile in production |
| **Same recording, other Spotify id** | **Not recognised.** Of 9,736 pending tracks, 856 (9%) are already in some Target under another id with the same ISRC, and 532 (5%) are proposed for a Target that already has them |

Profile size, keeping only N random members of every Target (macro, 60 recordings per Target):

| Members kept | hit@1 | hit@3 | MRR |
|---|---|---|---|
| 3 | 31% | 56% | 0.479 |
| 10 | 40% | 65% | 0.558 |
| 30 | 50% | 71% | 0.634 |
| 100 | 55% | 75% | 0.677 |

### Contamination

`held_out` already hid the evaluated track from every Target that contains it (D035). It missed twins: 1,410 ISRCs sit
under two or more analyzed ids. Hiding them moves hit@1 from 57.3% to 56.8%: a real leak, but a small one. It is now closed.

## 2. How the ranking is measured

A recording is hidden everywhere, scored against all Targets, and compared with the Targets it really belongs to (2.9 on
average). The old metric asked whether the first answer was *any* of them:

| | top-1 (any owner) | top-3 (any owner) | hit@1 (macro) | hit@3 (macro) | MRR (macro) |
|---|---|---|---|---|---|
| Current engine | 71.3% | 91.4% | 56.8% | 79.1% | 0.697 |
| Always the largest Target first | **84.4%** | **92.2%** | 7.6% | 24.8% | 0.212 |

With one Target holding most of the library, the old metric rewards an engine that has learned nothing. The macro metric
ranks each owner against the Targets that are *not* owners and averages per Target first, so every Target weighs the same.

### What each signal is worth (macro)

| Signal | Alone: hit@1 | Alone: MRR | Without it: Δ MRR (95% interval) |
|---|---|---|---|
| artist | 51.9% | 0.620 | −0.126 (−0.137 to −0.115) |
| CLAP | 44.3% | 0.603 | −0.020 (−0.031 to −0.009) |
| tags | 32.3% | 0.490 | +0.003 (0.000 to +0.005) |
| genre | 28.9% | 0.467 | +0.010 (+0.005 to +0.014) |
| BPM | 0.2% | 0.107 | +0.012 (+0.008 to +0.016) |
| key | 4.9% | 0.173 | +0.001 (−0.001 to +0.003) |

A plus means the ranking gets better without the signal. Tags and genre do carry information alone (MRR 0.49 and 0.47
against 0.21 for size alone); the fixed weighted mean is what wastes it. BPM alone is useless because the bands are wide (half
of them span more than 54 BPM), so most Targets tie. Of the two halves of CLAP, centroid (0.576) and nearest members (0.559) are
close, and together they do better than either.

Among tag categories alone: genre 0.456, **mood 0.367**, technical 0.264, sensation 0.195, era 0.192. So mood tags do say
something about where a track goes; sensation and era tags do not even match the size-only baseline.

### Where it is weak

| Segment | Recordings | hit@1 | MRR |
|---|---|---|---|
| Artist already in one of its Targets | 1,901 | 58.4% | 0.711 |
| Artist in no Target | 273 | 37.3% | 0.520 |
| Artist only in the wrong Targets | 19 | 18.5% | 0.363 |
| No audio analysis | 46 | 45.0% | 0.577 |

The errors concentrate on artists the Targets have never seen, where only sound is left. Coherent and mixed Targets
(split at the median distance from the centroid) score about the same: MRR 0.655 and 0.671.

## 3. What the models recognise

Three different things are stored, and today they end up in one list of tags:

| Kind | Output | Kept as |
|---|---|---|
| Measured from the signal (Essentia DSP) | BPM, key, LUFS, loudness range | Numbers |
| Estimated by a classifier (EffNet heads) | P(danceable), P(instrumental), P(happy), P(sad), P(relaxed), P(aggressive), P(party) | Numbers; also a tag above a threshold |
| Genre (EffNet, 400 Discogs styles) | Top 5 with a score | JSON; tags from 0.1 |
| Text match (CLAP zero-shot, 38 prompts) | Mood (8), genre, sensation, era, technical | Tags, with a softmax share as "confidence" |

There is no valence, arousal or energy output. MERT and PENN are not in the pipeline (D021).

**A CLAP confidence is not how much a track has something.** It is the share of a softmax *inside the category*: one
mood must win. Every analyzed track has a CLAP mood and genre tag, 99.8% have a sensation and 89.5% an era. With only
two eras to pick from, an acoustic ballad still becomes one kind of festival EDM or the other.

### EffNet heads

| Head | Median | 5th–95th percentile | Tagged (≥ 0.6) | Variance explained by genre | Second analysis (Spearman) |
|---|---|---|---|---|---|
| happy | 0.33 | 0.05–0.75 | 14% | 15% | 0.83 |
| sad | 0.10 | 0.02–0.52 | 3% | 16% | 0.89 |
| relaxed | 0.38 | 0.09–0.96 | 25% | 4% | 0.89 |
| aggressive | 0.17 | 0.01–0.69 | 9% | 7% | 0.93 |
| party | 0.88 | 0.04–0.99 | **79%** | 8% | 0.85 |
| danceability | **0.99** | 0.64–1.00 | – | 44% | 0.88 |
| instrumentalness | 0.10 | 0.00–0.96 | – | 33% | 0.86 |

- **Stable:** 205 pairs of the same recording analyzed from different videos agree.
- **Opposites hold:** `relaxed` and `aggressive` are never both tagged, `happy` and `sad` on 0.1% of tracks.
- **Neighbours do not separate:** `sad` and `relaxed` correlate at 0.84. A quiet track reads as both; "sad" is mostly "calm".
- **Saturated:** `party` and danceability say yes to nearly everything in this library, so they barely tell tracks apart.

### CLAP against EffNet

Two independent models, same idea. Spearman between the raw track–prompt similarity and the head:

| CLAP prompt | EffNet output | All | Electronic | Hip Hop | Latin | Pop |
|---|---|---|---|---|---|---|
| chill | relaxed | 0.69 | 0.69 | 0.64 | 0.59 | 0.71 |
| aggressive | aggressive | 0.65 | 0.69 | 0.58 | 0.38 | 0.47 |
| melancholic | sad | 0.64 | 0.75 | 0.57 | 0.55 | 0.70 |
| dark | not happy | 0.54 | 0.50 | 0.36 | 0.34 | 0.55 |
| euphoric | party | 0.29 | 0.26 | 0.10 | −0.03 | 0.25 |
| **uplifting** | happy | **−0.09** | −0.01 | 0.08 | 0.15 | −0.09 |
| instrumental | instrumental | 0.70 | 0.69 | 0.19 | 0.18 | 0.42 |
| **vocal-heavy** | not instrumental | **−0.02** | 0.07 | 0.40 | −0.07 | 0.04 |

- Calm, aggressive and sad ideas are shared by both models, best on electronic music and worse on Latin.
- `uplifting` correlates with `melancholic` (+0.51) more than with `happy`: the prompt "uplifting happy positive music"
  seems to pick up emotional, melodic sound rather than a positive mood.
- `euphoric` and `uplifting` overlap (0.71), as do `chill` and `dreamy` (0.83): eight moods, but fewer distinct ideas.
- `hypnotic` is largely a genre: 44% of its variance is explained by genre, against 2–3% for `chill` and `melancholic`.
- Agreement is not correctness. Both models could share a mistake.

### The era tag is a style tag

| Tag | Tracks | Released in the years it names | Library base rate | Not electronic music |
|---|---|---|---|---|
| `golden-era-edm` (2012–2016) | 11,349 | 14.6% | 10.2% | 47.8% |
| `modern-mainstage` (2020 on) | 4,773 | 87.6% | 70.1% | 57.3% |

85% of `golden-era-edm` tracks came out in other years. As a date it is wrong; as "sounds like" it is a forced choice.

### Typical errors

Kinds of errors, without naming private tracks (the numbers behind them are above):

- **False positive by forced choice:** any non-electronic track with an era tag; roughly half of all era tags.
- **False positive by saturation:** `party` on four tracks out of five.
- **Probable false negatives by threshold:** `sad` is tagged on 3% of the library and CLAP `melancholic` on 1.7%, in a library
  where half the tracks are not electronic. Low scores are dropped, not kept as "a little".
- **Disagreement:** a melodic, emotional track that CLAP calls `uplifting` and EffNet calls not happy. Both can be
  defended: one listens to the arrangement, the other to the mood. Mood is a judgement, not a fact to look up.

### Are moods used in the matching?

Yes, but diluted. Mood tags sit in the same vector as genre, sensation, era and BPM tags, with a total weight of 0.12,
and EffNet's continuous values are lost below 0.6. Alone they rank at MRR 0.367; in today's mix they add nothing.

## 4. Limits

- Playlist membership is the ground truth. A track that would fit a Target but was never added counts as an error, so
  the numbers are a floor, and they favour habits (the same artists) over fit.
- One user, one library: 48% electronic and 39% hip hop. Correlations on Latin, Pop and Rock rest on 500 to 750 tracks.
- Held-out tracks were *chosen* by the user. Inbox tracks are different: more of them belong nowhere.
- The largest Target got its role automatically and holds 41% of all Target entries. If it is an archive rather than a
  destination, giving it another role would change every number here.
- **Open: human judgements.** The issue asks to compare proposals and moods with people's opinions. There are 9 decisions and
  no mood labels, and none were made up. To collect them, blind and with more than one listener if possible:

  ```bash
  python backend/scripts/mood_annotation.py sample --db copy.db --out ~/moods-me.csv --n 60
  python backend/scripts/mood_annotation.py score --db copy.db ~/moods-me.csv ~/moods-friend.csv
  ```

  `score` gives precision, recall, F1 and AUC per mood and model, and Cohen's kappa between listeners.

## 5. Recommendations, by priority

| | What | Why | Where |
|---|---|---|---|
| 1 | **Fix:** refit the weights, and stop the mean from punishing a first approval | Three signals out of six cost accuracy today | issue 4 |
| 2 | **Fix:** recognise the same recording by ISRC before proposing it | 5% of the queue would add a duplicate | proposals (issue 22) and issue 14 |
| 3 | **Calibrate:** a score per track–Target pair instead of shares of one remainder | 90% of the sampled recordings belong to 2+ Targets | issue 4 |
| 4 | **Fix:** keep raw strength apart from confidence; stop using the CLAP era tag as an era and use the release year | The tag is wrong about dates 85% of the time | issue 8 |
| 5 | **Keep:** CLAP centroid plus nearest members; EffNet moods as numbers, not only as tags | Both halves help; the heads are stable | issues 4, 8 |
| 6 | **Collect:** about 60 blind mood labels before trusting or adding any mood | Nothing else can say whether a mood is right | user |
| 7 | **Experiment later:** better prompts for `uplifting` and `vocal-heavy`, new moods (nostalgic, romantic, tense) | Only worth it once labels can score them. No new model is justified by this evidence | after 6 |
