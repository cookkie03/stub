# Matching — valutazione leave-one-out (2026-12-09)

Comando: `python backend/scripts/eval_matching.py --db /app/data/curator.db --calibrate --out /tmp/code/eval`

| Metrica | Valore | Gate | Esito |
|---|---|---|---|
| top-1 | 54.3% | ≥ 55% | ❌ |
| top-3 | 66.3% | ≥ 80% | ❌ |
| tracce valutate | 5317 | | |
| Target | 61 | | |

**Gate NON superato.**

## Per Target

| Target | n | top-1 | top-3 |
|---|---|---|---|
| Playlist 001 | 120 | 88% | 94% |
| Playlist 002 | 100 | 14% | 30% |
| Playlist 003 | 120 | 88% | 94% |
| Playlist 004 | 113 | 59% | 81% |
| Playlist 006 | 51 | 82% | 86% |
| Playlist 014 | 120 | 59% | 62% |
| Playlist 023 | 120 | 47% | 54% |
| Playlist 030 | 49 | 12% | 14% |
| Playlist 049 | 81 | 79% | 91% |
| Playlist 056 | 51 | 88% | 92% |
| Playlist 058 | 35 | 31% | 31% |
| Playlist 068 | 92 | 93% | 98% |
| Playlist 069 | 36 | 75% | 75% |
| Playlist 089 | 120 | 82% | 93% |
| Playlist 107 | 120 | 91% | 94% |
| Playlist 126 | 32 | 62% | 81% |
| This is my mix | 65 | 83% | 83% |
| Playlist 125 | 71 | 90% | 96% |
| Playlist 027 | 66 | 52% | 52% |
| Playlist 028 | 120 | 55% | 68% |
| Playlist 035 | 50 | 34% | 38% |
| Playlist 039 | 50 | 10% | 12% |
| Playlist 040 | 120 | 73% | 77% |
| Playlist 042 | 87 | 34% | 38% |
| Playlist 046 | 51 | 22% | 43% |
| gold coast | 120 | 60% | 60% |
| Playlist 048 | 120 | 52% | 52% |
| Playlist 050 | 120 | 31% | 47% |
| Playlist 055 | 120 | 18% | 57% |
| Playlist 065 | 89 | 40% | 82% |
| Playlist 070 | 50 | 30% | 44% |
| Playlist 074 | 50 | 20% | 26% |
| Playlist 075 | 50 | 12% | 18% |
| Playlist 080 | 60 | 8% | 58% |
| Playlist 081 | 240 | 69% | 70% |
| Playlist 082 | 120 | 66% | 66% |
| Playlist 083 | 120 | 11% | 66% |
| Playlist 087 | 50 | 60% | 66% |
| Playlist 096 | 41 | 20% | 22% |
| Playlist 097 | 120 | 40% | 72% |
| Playlist 109 | 120 | 84% | 94% |
| Playlist 110 | 40 | 45% | 45% |
| Playlist 112 | 120 | 42% | 48% |
| Playlist 114 | 120 | 88% | 97% |
| Playlist 116 | 120 | 45% | 75% |
| Playlist 127 | 120 | 72% | 80% |
| Playlist 128 | 120 | 18% | 44% |
| Playlist 130 | 74 | 9% | 24% |
| x Nico | 46 | 85% | 89% |
| Playlist 132 | 50 | 24% | 26% |
| Playlist 133 | 120 | 62% | 68% |
| Playlist 134 | 120 | 65% | 66% |
| Playlist 135 | 62 | 40% | 47% |
| Playlist 136 | 88 | 61% | 62% |
| Playlist 137 | 120 | 66% | 91% |
| Playlist 138 | 99 | 30% | 84% |
| Playlist 139 | 120 | 58% | 58% |
| Playlist 141 | 76 | 80% | 80% |
| Playlist 142 | 72 | 21% | 40% |

## Ablazione (componente a peso 0)

| Senza | top-1 | top-3 | Δ top-1 |
|---|---|---|---|
| clap | 54.2% | 66.1% | -0.1% |
| artist | 91.3% | 92.3% | +37.0% |
| tags | 54.3% | 66.3% | +0.0% |
| bpm | 54.3% | 66.4% | +0.0% |
| key | 54.4% | 66.3% | +0.0% |

## Calibrazione della fiducia (D033)

La fiducia è la probabilità che la Target proposta sia giusta: regressione logistica su quota softmax, punteggio, margine sulla seconda e copertura delle evidenze. ECE misurato fuori campione (due fold).

- Accuratezza top-1 del campione: **54%**
- ECE: **0.041** calibrata, contro 0.504 con la sola quota softmax
- Proposte al 100%: 0% calibrate, contro 5% prima; fiducia massima 94%

Calibrazione separata per tipo di evidenza (le due popolazioni hanno accuratezze molto diverse):

| Evidenza | n | accuratezza top-1 |
|---|---|---|
| solo artista | 4796 | 59% |
| con audio | 521 | 12% |

| Fiducia | n | fiducia media | accuratezza |
|---|---|---|---|
| 0.0-0.1 | 592 | 6% | 8% |
| 0.1-0.2 | 406 | 14% | 13% |
| 0.2-0.3 | 545 | 26% | 31% |
| 0.3-0.4 | 177 | 34% | 21% |
| 0.4-0.5 | 401 | 44% | 46% |
| 0.5-0.6 | 400 | 56% | 41% |
| 0.6-0.7 | 465 | 66% | 61% |
| 0.7-0.8 | 1042 | 76% | 76% |
| 0.8-0.9 | 1158 | 84% | 89% |
| 0.9-1.0 | 131 | 91% | 98% |

Prima della calibrazione (quota softmax):

| Fiducia | n | fiducia media | accuratezza |
|---|---|---|---|
| 0.0-0.1 | 1505 | 7% | 89% |
| 0.1-0.2 | 1600 | 15% | 57% |
| 0.2-0.3 | 392 | 24% | 38% |
| 0.3-0.4 | 436 | 33% | 39% |
| 0.4-0.5 | 606 | 49% | 30% |
| 0.5-0.6 | 24 | 55% | 12% |
| 0.6-0.7 | 26 | 65% | 19% |
| 0.7-0.8 | 33 | 74% | 6% |
| 0.8-0.9 | 96 | 85% | 5% |
| 0.9-1.0 | 599 | 99% | 21% |

## Pesi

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
        "n": 4796,
        "intercept": -3.328284,
        "coef": [
          -1.127843,
          1.138822,
          23.075573,
          -0.0,
          5.409404
        ],
        "lo": [
          -4.094345,
          0.0,
          0.0,
          0.210526,
          0.0
        ],
        "hi": [
          13.81551,
          1.0,
          0.666667,
          0.210526,
          0.210526
        ]
      },
      {
        "max_coverage": 1.01,
        "n": 521,
        "intercept": 1.732688,
        "coef": [
          0.646383,
          -2.102996,
          -3.141699,
          0.0,
          -2.102996
        ],
        "lo": [
          -2.303133,
          0.467741,
          0.0,
          1.0,
          0.467741
        ],
        "hi": [
          4.055893,
          0.916305,
          0.220324,
          1.0,
          0.916305
        ]
      }
    ]
  }
}
```
