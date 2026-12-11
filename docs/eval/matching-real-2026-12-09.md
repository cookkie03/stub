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
| (g)øld ãgē øf (t)ræp | 120 | 42% | 76% |
| 2026 is the new 2016 | 100 | 49% | 71% |
| 2026 ~ new music | 120 | 57% | 57% |
| 50 | 113 | 31% | 42% |
| Brani che non skippi | 120 | 36% | 61% |
| Chilled Dance Hits | 120 | 38% | 46% |
| GUE scaletta '25 | 81 | 93% | 99% |
| Kid Yugi Discografia | 51 | 90% | 96% |
| La mia playlist n. 44 | 35 | 43% | 57% |
| MAFIA SLIME 2 TOUR | 92 | 97% | 100% |
| Marracash Scaletta Live Milano 2022 | 36 | 72% | 100% |
| Playlist | 120 | 38% | 60% |
| Sfera Ebbasta Discografia | 120 | 82% | 98% |
| TRAVIS SCOTT  | 32 | 91% | 94% |
| This is my Avicii | 65 | 98% | 100% |
| Travis Scott | 71 | 25% | 99% |
| cºökkįə’s śęləčtïøn | 66 | 44% | 80% |
| da cantare | 120 | 46% | 68% |
| dj musica house | 50 | 36% | 42% |
| electric 2010s night | 50 | 64% | 76% |
| electric big room wednesday night | 120 | 60% | 76% |
| er chill | 87 | 61% | 84% |
| giovedì mattina rave remix | 51 | 35% | 55% |
| golden hour | 120 | 59% | 86% |
| grøōvę člüb | 120 | 56% | 82% |
| gõôd vībəś | 120 | 40% | 68% |
| international hits | 120 | 61% | 82% |
| lãtįn | 89 | 76% | 80% |
| martedì mattina fresh dance | 50 | 36% | 54% |
| mercoledì pomeriggio electro house beat | 50 | 36% | 64% |
| mercoledì pomeriggio remix beat (2) | 50 | 26% | 44% |
| mõvę ÿøûr bõdÿ | 60 | 42% | 63% |
| mākę mɜ fēəl (maīnstågë) | 240 | 54% | 82% |
| mākę mɜ fēəl 2.0 | 120 | 57% | 82% |
| məmēmørïęs | 120 | 42% | 61% |
| pier concerto tuesday morning | 50 | 44% | 78% |
| pəw pøw āh āh | 41 | 56% | 80% |
| quest'è strana | 120 | 17% | 28% |
| stręət ürbãn | 120 | 31% | 50% |
| stūrdy | 40 | 75% | 85% |
| sædnęsš | 120 | 36% | 62% |
| thasup Discografia | 120 | 88% | 95% |
| thrøwbãck :) | 120 | 57% | 76% |
| tōø müch | 120 | 30% | 66% |
| vam'a bailar | 120 | 53% | 74% |
| wõrkøūt | 74 | 36% | 62% |
| x Mati | 46 | 87% | 87% |
| äntīīdølø | 50 | 46% | 60% |
| çhīllîn | 120 | 42% | 72% |
| ünā j iñ çømpâgñįā | 120 | 50% | 82% |
| črâzy rågē | 62 | 55% | 82% |
| ē træp bïtçh | 88 | 88% | 95% |
| īntərtræptīønäl | 120 | 72% | 92% |
| ōld | 99 | 71% | 79% |
| ślºw bürn | 120 | 59% | 85% |
| šblãø | 76 | 42% | 80% |
| əxøtīç | 72 | 64% | 83% |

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
