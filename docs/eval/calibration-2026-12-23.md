# Ranking, confidence and admission: discovery and calibration

Decision: D051. Data: `calibration-2026-12-23.json`. Reproduce on a private copy of the library:

```bash
OPENBLAS_NUM_THREADS=1 python backend/scripts/fit_matching.py --db /private/copy.db --out docs/eval/calibration.json
```

## What each number means

| Name | What it is | Where it is used |
|---|---|---|
| `affinity` | Weighted sum of the signals, in logits, against an average pair. **Not a probability.** | Orders the Targets |
| `confidence`, 0–100 | How often a pair that looks like this is a real member, over all Targets. Each pair on its own: two Targets can both read 80. Never contradicts the order. Stops at 83 | Shown on a proposal |
| `probability` | The same question for that Target, so its size counts too | Decides admission |
| `contributions` | What each signal added to the affinity | Reasons, `GET /api/tracks/{id}/matches` |

None of them says how much you will *like* a track, or how much variety it brings. Preference needs explicit feedback (#17).
Novelty and diversity are not in the score: nothing in the data could check them. The first choices do spread over all
26 Targets, the most frequent taking 13% (before: 9%).

## Evaluation

2920 recordings, up to 200 per Target, 26 Targets; each recording is in 2.88 Targets on average. A recording is hidden with its
twins from every Target, then ranked. Fits are 5-fold over recordings; the curves are fitted on affinities from the folds the ranker
did not see. Metrics are per Target first (D049). Probabilities are weighted back to the library's real proportions, because
sampling favours small Targets.

**Limits.** The label is membership. A track missing from a Target counts as wrong even if nobody ever considered it, so precision
is a lower bound. Every sampled recording belongs to at least one Target; an Inbox track may belong to none, so real numbers
will run lower. There are nine decisions in total: too few to fit or test anything, so none is used.

## Methods compared

| Approach | Needs | Outcome |
|---|---|---|
| Hand-set weighted mean, softmax share, leftovers to the alternatives | nothing | The baseline. Targets compete for one total, so two good answers cannot both score high |
| One-vs-rest logistic over all pairs | membership | Independent pairs, but it ranks worse than listwise |
| **Listwise logistic (learning to rank)** | membership | **Chosen for the order**. Relevance is yes or no: graded relevance needs feedback |
| Platt, one curve | affinities | Good on average, wrong for first choices: some tracks are close to every Target, others to none |
| Isotonic | many pairs | No better than Platt here, and it makes ties |
| Temperature scaling | affinities | A Platt curve without an offset: cannot fix the base rate. Not run |
| **Logistic on affinity and distance from the track's best three** | affinities | **Chosen for `confidence`** |
| **The same plus Target size** | sizes | **Chosen for `probability`**: a hierarchical model with no parameter per Target, so new Targets work at once |
| The same plus one offset per Target | tens of members per Target | A little better; needs weights stored per user and refitted when Targets change. Next step if admission needs it |
| Separate model or threshold per Target | hundreds of members | Several Targets are too small. Not run beyond the offset |
| Positive-unlabeled correction | a known share of unfiled true pairs | That share is unknown; assuming one would invent numbers. Rejections (#17) can estimate it |

## Ranking

| | hit@1 | hit@3 | MRR | NDCG@5 | MRR change, 95% |
|---|---|---|---|---|---|
| before (hand-set weighted mean) | 0.568 | 0.792 | 0.698 | 0.746 |  |
| same signals, one-vs-rest | 0.597 | 0.804 | 0.717 | 0.771 | +0.013 to +0.026 |
| same signals, listwise | 0.591 | 0.802 | 0.713 | 0.762 | +0.009 to +0.021 |
| new signals, one-vs-rest | 0.599 | 0.813 | 0.722 | 0.739 | +0.014 to +0.037 |
| new signals, listwise (chosen) | 0.630 | 0.834 | 0.745 | 0.801 | +0.037 to +0.059 |
| chosen plus genre and key | 0.631 | 0.830 | 0.744 | 0.800 | -0.003 to +0.002 |

The change column compares with the first row; "plus genre and key" compares with the chosen model. Musical key and the genre
vector add nothing on top, so they left the score.

Fitted only on older additions and tested on the 882 most recent: hit@1 0.595 → 0.646, MRR 0.715 → 0.751.
The profiles still contain later tracks, so this tests the weights over time, not a full replay.

Weights across folds (per standard deviation): sound_nearest +0.71 ± 0.06, sound_center +0.88 ± 0.04, artist_lead +0.49 ± 0.04, artist_guest +0.16 ± 0.03, artist_share +1.09 ± 0.03, tags +0.98 ± 0.06, tempo +0.19 ± 0.04, year +0.72 ± 0.05.

### Without one signal

| Without | hit@1 | hit@3 | MRR | NDCG@5 | MRR change, 95% |
|---|---|---|---|---|---|
| artist | 0.482 | 0.739 | 0.636 | 0.673 | -0.123 to -0.095 |
| sound | 0.619 | 0.816 | 0.734 | 0.780 | -0.017 to -0.001 |
| tags | 0.630 | 0.823 | 0.743 | 0.801 | -0.005 to +0.002 |
| tempo | 0.632 | 0.830 | 0.746 | 0.799 | -0.002 to +0.004 |
| year | 0.617 | 0.817 | 0.732 | 0.794 | -0.022 to -0.006 |

- **Artist** matters most. The lead artist weighs three times a guest, and the artist's share of the Target more than the count.
- **Time** helps. An exploratory run compared forms of it, adding one at a time to the other signals (MRR .733 without): how typical the
  recording year is for the Target .744, the release year .745, the decade .737, distance from the median year .737. The recording
  year is used because it does not move when an album is reissued; the ranking cannot tell the two apart. An unknown year adds
  nothing either way. The cultural era of a sound has no reliable source and is not used.
- **Tags** and **tempo** make no measurable difference alone. They stay with small weights because they carry evidence for tracks
  whose artist is new, and they make the reasons readable.

## Calibration

| | Brier | Log loss | ECE | ECE inside each Target | First choice: said / was |
|---|---|---|---|---|---|
| always the Target's base rate | 0.0460 | 0.179 | 0.000 | 0.000 | 0.230 / 0.664 |
| before: softmax share | 0.0610 | 0.206 | 0.046 | 0.061 | 0.407 / 0.537 |
| one curve on affinity (Platt) | 0.0564 | 0.194 | 0.006 | 0.071 | 0.392 / 0.664 |
| isotonic on affinity | 0.0562 | 0.193 | 0.002 | 0.071 | 0.401 / 0.664 |
| affinity and distance from the track's best | 0.0469 | 0.155 | 0.008 | 0.057 | 0.654 / 0.664 |
| the same with a ceiling (confidence) | 0.0467 | 0.154 | 0.007 | 0.057 | 0.641 / 0.664 |
| the same with Target size (probability) | 0.0305 | 0.104 | 0.010 | 0.023 | 0.625 / 0.664 |
| the same with one offset per Target | 0.0275 | 0.097 | 0.006 | 0.014 | 0.619 / 0.664 |

Reliability of `confidence`:

| From | Pairs | Said | Was |
|---|---|---|---|
| 0.0 | 59468 | 0.011 | 0.012 |
| 0.1 | 4688 | 0.144 | 0.110 |
| 0.2 | 3266 | 0.248 | 0.240 |
| 0.3 | 2775 | 0.349 | 0.331 |
| 0.4 | 2373 | 0.445 | 0.494 |
| 0.5 | 1469 | 0.545 | 0.607 |
| 0.6 | 714 | 0.648 | 0.699 |
| 0.7 | 431 | 0.745 | 0.733 |
| 0.8 | 736 | 0.823 | 0.826 |

Without the ceiling, pairs above 0.9 said 0.94 and were right 0.62 of the time. `confidence` is right on average but not
inside each Target: it reads low for the largest and high for the small ones. `probability` corrects most of that.

A track with no audio analysis is ranked on artist and year: hit@1 0.568, MRR 0.690. It has its own curve (ECE 0.007).

## Segments

| | Recordings | hit@1 | MRR | Confidence ECE |
|---|---|---|---|---|
| artist already in some Target | 2600 | 0.577 → 0.645 | 0.705 → 0.756 | 0.007 |
| artist in no Target | 320 | 0.374 → 0.387 | 0.534 → 0.560 | 0.017 |
| Targets under 100 tracks | 494 | 0.591 → 0.682 | 0.687 → 0.755 | 0.025 |
| Targets of 100 to 500 | 1429 | 0.471 → 0.476 | 0.629 → 0.644 | 0.049 |
| Targets over 500 | 2728 | 0.644 → 0.737 | 0.776 → 0.837 | 0.070 |
| Targets that sound alike inside | 1546 | 0.667 → 0.762 | 0.776 → 0.837 | 0.019 |
| Targets that sound mixed | 2611 | 0.469 → 0.498 | 0.620 → 0.652 | 0.018 |

Weak spots: tracks whose artist is in no Target yet, and middle-sized or mixed Targets, which barely improve.

## Admission: how many Targets to propose

`Engine.admitted(ranked, minimum=None, limit=None)` returns the Targets with enough `probability`, in order, possibly none.

| Rule | Precision | Recall | Precision per Target | Recall per Target | F1 per Target | Targets per track | None |
|---|---|---|---|---|---|---|---|
| before: first 3 | 0.446 | 0.624 | 0.341 | 0.651 | 0.406 | 3.00 | 0.0% |
| first 1 | 0.664 | 0.310 | 0.535 | 0.437 | 0.409 | 1.00 | 0.0% |
| first 2 | 0.587 | 0.547 | 0.437 | 0.573 | 0.449 | 2.00 | 0.0% |
| first 3 | 0.498 | 0.696 | 0.367 | 0.689 | 0.439 | 3.00 | 0.0% |
| probability >= 0.2 | 0.634 | 0.877 | 0.555 | 0.599 | 0.504 | 2.96 | 0.1% |
| probability >= 0.3 | 0.711 | 0.811 | 0.644 | 0.497 | 0.482 | 2.44 | 0.5% |
| probability >= 0.4 | 0.769 | 0.718 | 0.743 | 0.380 | 0.411 | 2.00 | 1.7% |
| probability >= 0.5 | 0.785 | 0.634 | 0.786 | 0.277 | 0.304 | 1.73 | 3.5% |
| probability >= 0.6 | 0.819 | 0.568 | 0.812 | 0.215 | 0.244 | 1.49 | 7.4% |
| confidence >= 0.3 | 0.522 | 0.685 | 0.408 | 0.712 | 0.487 | 2.81 | 0.7% |
| confidence >= 0.4 | 0.612 | 0.546 | 0.481 | 0.584 | 0.490 | 1.91 | 6.6% |
| confidence >= 0.5 | 0.690 | 0.370 | 0.559 | 0.446 | 0.434 | 1.15 | 18.6% |
| one offset per Target >= 0.3 | 0.712 | 0.838 | 0.580 | 0.557 | 0.520 | 2.52 | 0.4% |
| one offset per Target >= 0.5 | 0.823 | 0.703 | 0.676 | 0.386 | 0.431 | 1.83 | 2.2% |

The default is 0.2. It proposes as many Targets per track as "first 3" and is better on the rest except recall per Target (and one track in a thousand gets none): small Targets
are admitted less often, because a track is less likely to belong there. Raise it for fewer, surer proposals. A rule on
`confidence` treats small and large Targets alike and is less precise. The Deck uses the first N for now (#22).

### On real Inbox tracks

Held-out tracks are easier than the Inbox: 93% of them (weighted) have an artist some Target already knows. On 800 pending tracks that are in no
Target it is 41%. Where the artist is unknown, held-out precision at 0.2 drops from 0.65 to 0.50 and recall from 0.90 to 0.64; the
curves themselves stay true there (ECE 0.02).

The rule admits a median of 3 Targets for those Inbox tracks, but **6 or more for 35% of them**. Six large Targets overlap and
sound alike; held-out tracks admitted to six really are in four on average. So use `limit` wherever a person has to decide on
each one, and read this as a hint that those Targets could be merged or told apart better.
