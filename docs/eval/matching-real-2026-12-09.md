# Matching — leave-one-out evaluation sulla libreria reale (2026-12-09)

Corrected evaluation (D035): the held-out track is hidden from every Target that contains it, and any Target it belongs to counts as right (59% of Target tracks sit in more than one Target). Artist score weighted by the artist's share in the Target (D035). Target audio coverage: 712 distinct tracks of 8466 (8%; 19% counting every appearance in more than one Target). History on the same sample: 54.3% / 66.3% with the biased evaluation; 47.2% / 70.7% corrected with the old artist score; 53.5% / 74.0% now.

Command: `python backend/scripts/eval_matching.py --db /app/data/curator.db --calibrate --out /tmp/code/eval`

| Metric | Value | Gate | Result |
|---|---|---|---|
| top-1 | 53.5% | ≥ 55% | ❌ |
| top-3 | 74.0% | ≥ 80% | ❌ |
| tracks evaluated | 5217 | | |
| Target | 59 | | |

**Gate NOT passed.**

## Per Target

| Target | n | top-1 | top-3 |
|---|---|---|---|
| Playlist 001 | 120 | 42% | 76% |
| Playlist 002 | 100 | 49% | 71% |
| Playlist 003 | 120 | 57% | 57% |
| Playlist 004 | 113 | 31% | 42% |
| Playlist 014 | 120 | 36% | 61% |
| Playlist 023 | 120 | 38% | 46% |
| Playlist 049 | 81 | 93% | 99% |
| Playlist 056 | 51 | 90% | 96% |
| Playlist 058 | 35 | 43% | 57% |
| Playlist 068 | 92 | 97% | 100% |
| Playlist 069 | 36 | 72% | 100% |
| Playlist 089 | 120 | 38% | 60% |
| Playlist 107 | 120 | 82% | 98% |
| Playlist 126 | 32 | 91% | 94% |
| This is my mix | 65 | 98% | 100% |
| Playlist 125 | 71 | 25% | 99% |
| Playlist 027 | 66 | 44% | 80% |
| Playlist 028 | 120 | 46% | 68% |
| Playlist 035 | 50 | 36% | 42% |
| Playlist 039 | 50 | 64% | 76% |
| Playlist 040 | 120 | 60% | 76% |
| Playlist 042 | 87 | 61% | 84% |
| Playlist 046 | 51 | 35% | 55% |
| gold coast | 120 | 59% | 86% |
| Playlist 048 | 120 | 56% | 82% |
| Playlist 050 | 120 | 40% | 68% |
| Playlist 055 | 120 | 61% | 82% |
| Playlist 065 | 89 | 76% | 80% |
| Playlist 070 | 50 | 36% | 54% |
| Playlist 074 | 50 | 36% | 64% |
| Playlist 075 | 50 | 26% | 44% |
| Playlist 080 | 60 | 42% | 63% |
| Playlist 081 | 240 | 54% | 82% |
| Playlist 082 | 120 | 57% | 82% |
| Playlist 083 | 120 | 42% | 61% |
| Playlist 087 | 50 | 44% | 78% |
| Playlist 096 | 41 | 56% | 80% |
| Playlist 097 | 120 | 17% | 28% |
| Playlist 109 | 120 | 31% | 50% |
| Playlist 110 | 40 | 75% | 85% |
| Playlist 112 | 120 | 36% | 62% |
| Playlist 114 | 120 | 88% | 95% |
| Playlist 116 | 120 | 57% | 76% |
| Playlist 127 | 120 | 30% | 66% |
| Playlist 128 | 120 | 53% | 74% |
| Playlist 130 | 74 | 36% | 62% |
| x Nico | 46 | 87% | 87% |
| Playlist 132 | 50 | 46% | 60% |
| Playlist 133 | 120 | 42% | 72% |
| Playlist 134 | 120 | 50% | 82% |
| Playlist 135 | 62 | 55% | 82% |
| Playlist 136 | 88 | 88% | 95% |
| Playlist 137 | 120 | 72% | 92% |
| Playlist 138 | 99 | 71% | 79% |
| Playlist 139 | 120 | 59% | 85% |
| Playlist 141 | 76 | 42% | 80% |
| Playlist 142 | 72 | 64% | 83% |

## Ablation (component at weight 0)

| Without | top-1 | top-3 | Δ top-1 |
|---|---|---|---|
| clap | 53.4% | 73.7% | -0.1% |
| artist | 7.4% | 13.2% | -46.1% |
| tags | 53.7% | 74.0% | +0.2% |
| bpm | 53.8% | 74.2% | +0.3% |
| key | 53.8% | 74.1% | +0.3% |

## Confidence calibration (D033)

Confidence is the probability that the proposed Target is right: logistic regression on softmax share, score, margin over the runner-up and evidence coverage. ECE measured out of sample (two folds).

- Sample top-1 accuracy: **53%**
- ECE: **0.039** calibrated, against 0.197 with the softmax share alone
- Proposals at 100%: 0% calibrated, against 10% before; maximum confidence 98%

Calibrated separately per evidence type (the two populations have very different accuracies):

| Evidence | n | top-1 accuracy |
|---|---|---|
| artist only | 4474 | 52% |
| with audio | 743 | 63% |

| Confidence | n | mean confidence | accuracy |
|---|---|---|---|
| 0.1-0.2 | 409 | 15% | 0% |
| 0.2-0.3 | 67 | 28% | 52% |
| 0.3-0.4 | 441 | 37% | 41% |
| 0.4-0.5 | 1087 | 45% | 50% |
| 0.5-0.6 | 1458 | 55% | 55% |
| 0.6-0.7 | 822 | 65% | 65% |
| 0.7-0.8 | 596 | 74% | 72% |
| 0.8-0.9 | 293 | 84% | 75% |
| 0.9-1.0 | 44 | 93% | 91% |

Before calibration (softmax share):

| Confidence | n | mean confidence | accuracy |
|---|---|---|---|
| 0.0-0.1 | 414 | 2% | 0% |
| 0.1-0.2 | 332 | 16% | 43% |
| 0.2-0.3 | 543 | 25% | 53% |
| 0.3-0.4 | 545 | 34% | 60% |
| 0.4-0.5 | 615 | 46% | 50% |
| 0.5-0.6 | 290 | 54% | 53% |
| 0.6-0.7 | 333 | 65% | 46% |
| 0.7-0.8 | 278 | 76% | 59% |
| 0.8-0.9 | 581 | 85% | 62% |
| 0.9-1.0 | 1286 | 98% | 69% |

## Weights

```json
{
  "clap": 0.4,
  "artist": 0.2,
  "tags": 0.12,
  "genre": 0.1,
  "bpm": 0.08,
  "key": 0.05,
  "history": 0.05,
  "temperature": 0.04,
  "calibration": {
    "groups": [
      {
        "max_coverage": 0.3,
        "n": 4474,
        "intercept": 0.171842,
        "coef": [
          0.478855,
          -0.053989,
          -6.356564,
          -0.0,
          -0.256446
        ],
        "lo": [
          -4.060443,
          0.0,
          0.0,
          0.210526,
          0.0
        ],
        "hi": [
          9.531523,
          1.0,
          0.466507,
          0.210526,
          0.210526
        ]
      },
      {
        "max_coverage": 1.01,
        "n": 743,
        "intercept": 0.336376,
        "coef": [
          0.713274,
          0.619882,
          -3.181338,
          0.0,
          0.619882
        ],
        "lo": [
          -2.175488,
          0.400577,
          0.000167,
          1.0,
          0.400577
        ],
        "hi": [
          3.696037,
          0.901537,
          0.20709,
          1.0,
          0.901537
        ]
      }
    ]
  }
}
```
