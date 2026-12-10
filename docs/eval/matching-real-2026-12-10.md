# Matching — valutazione leave-one-out (2026-12-10)

Comando: `python backend/scripts/eval_matching.py --db /app/data/curator.db --calibrate --out /tmp/code/eval` (copertura audio Target: 80% dei brani distinti)

| Metrica | Valore | Gate | Esito |
|---|---|---|---|
| top-1 | 59.0% | ≥ 55% | ✅ |
| top-3 | 81.1% | ≥ 80% | ✅ |
| tracce valutate | 4911 | | |
| Target | 56 | | |

**Gate superato.**

## Per Target

| Target | n | top-1 | top-3 |
|---|---|---|---|
| Playlist 001 | 120 | 54% | 82% |
| Playlist 002 | 100 | 57% | 82% |
| Playlist 003 | 120 | 73% | 80% |
| Playlist 004 | 113 | 60% | 86% |
| Playlist 049 | 81 | 91% | 98% |
| Playlist 056 | 51 | 86% | 100% |
| Playlist 058 | 35 | 46% | 69% |
| Playlist 068 | 92 | 95% | 100% |
| Playlist 069 | 36 | 75% | 100% |
| Playlist 089 | 120 | 36% | 64% |
| Playlist 107 | 120 | 80% | 94% |
| Playlist 126 | 32 | 75% | 94% |
| This is my mix | 65 | 97% | 100% |
| Playlist 125 | 71 | 72% | 99% |
| Playlist 028 | 120 | 48% | 78% |
| Playlist 035 | 50 | 44% | 54% |
| Playlist 039 | 50 | 58% | 74% |
| Playlist 040 | 120 | 62% | 72% |
| Playlist 042 | 87 | 57% | 84% |
| Playlist 046 | 51 | 45% | 65% |
| gold coast | 120 | 63% | 91% |
| Playlist 048 | 120 | 62% | 88% |
| Playlist 050 | 120 | 34% | 63% |
| Playlist 055 | 120 | 63% | 86% |
| Playlist 065 | 89 | 81% | 89% |
| Playlist 070 | 50 | 40% | 54% |
| Playlist 074 | 50 | 46% | 66% |
| Playlist 075 | 50 | 24% | 38% |
| Playlist 080 | 60 | 53% | 80% |
| Playlist 081 | 240 | 63% | 93% |
| Playlist 082 | 120 | 68% | 92% |
| Playlist 083 | 120 | 38% | 64% |
| Playlist 087 | 50 | 38% | 74% |
| Playlist 096 | 41 | 54% | 83% |
| Playlist 097 | 120 | 31% | 62% |
| Playlist 109 | 120 | 41% | 65% |
| Playlist 110 | 40 | 75% | 85% |
| Playlist 112 | 120 | 39% | 65% |
| Playlist 114 | 120 | 85% | 92% |
| Playlist 116 | 120 | 54% | 75% |
| Playlist 127 | 120 | 28% | 67% |
| Playlist 128 | 120 | 55% | 78% |
| Playlist 130 | 74 | 46% | 77% |
| x Nico | 46 | 89% | 91% |
| Playlist 132 | 50 | 50% | 72% |
| Playlist 133 | 120 | 44% | 74% |
| Playlist 134 | 120 | 63% | 84% |
| Playlist 135 | 62 | 55% | 84% |
| Playlist 136 | 88 | 89% | 95% |
| Playlist 137 | 120 | 75% | 93% |
| Playlist 138 | 99 | 77% | 93% |
| Playlist 139 | 120 | 64% | 92% |
| Playlist 141 | 76 | 46% | 87% |
| Playlist 142 | 72 | 65% | 86% |

## Ablazione (componente a peso 0)

| Senza | top-1 | top-3 | Δ top-1 |
|---|---|---|---|
| clap | 56.5% | 78.4% | -2.5% |
| artist | 31.0% | 56.7% | -28.0% |
| tags | 59.2% | 81.5% | +0.2% |
| bpm | 59.2% | 81.6% | +0.2% |
| key | 59.0% | 81.2% | +0.0% |

## Calibrazione della fiducia (D033)

La fiducia è la probabilità che la Target proposta sia giusta: regressione logistica su quota softmax, punteggio, margine sulla seconda e copertura delle evidenze. ECE misurato fuori campione (due fold).

- Accuratezza top-1 del campione: **59%**
- ECE: **0.016** calibrata, contro 0.256 con la sola quota softmax
- Proposte al 100%: 0% calibrate, contro 2% prima; fiducia massima 95%

Calibrazione separata per tipo di evidenza (le due popolazioni hanno accuratezze molto diverse):

| Evidenza | n | accuratezza top-1 |
|---|---|---|
| solo artista | 817 | 48% |
| con audio | 4094 | 61% |

| Fiducia | n | fiducia media | accuratezza |
|---|---|---|---|
| 0.1-0.2 | 89 | 18% | 0% |
| 0.2-0.3 | 26 | 29% | 38% |
| 0.3-0.4 | 294 | 36% | 39% |
| 0.4-0.5 | 769 | 46% | 47% |
| 0.5-0.6 | 1446 | 55% | 55% |
| 0.6-0.7 | 1215 | 65% | 64% |
| 0.7-0.8 | 739 | 74% | 76% |
| 0.8-0.9 | 254 | 84% | 79% |
| 0.9-1.0 | 79 | 93% | 92% |

Prima della calibrazione (quota softmax):

| Fiducia | n | fiducia media | accuratezza |
|---|---|---|---|
| 0.0-0.1 | 222 | 6% | 18% |
| 0.1-0.2 | 1219 | 16% | 52% |
| 0.2-0.3 | 1022 | 24% | 55% |
| 0.3-0.4 | 725 | 35% | 65% |
| 0.4-0.5 | 551 | 45% | 65% |
| 0.5-0.6 | 328 | 54% | 67% |
| 0.6-0.7 | 255 | 65% | 71% |
| 0.7-0.8 | 148 | 75% | 75% |
| 0.8-0.9 | 156 | 85% | 69% |
| 0.9-1.0 | 285 | 97% | 74% |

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
        "n": 817,
        "intercept": 0.238453,
        "coef": [
          0.448297,
          -0.294112,
          -4.390566,
          -0.0,
          -1.397032
        ],
        "lo": [
          -4.007333,
          0.0,
          0.0,
          0.210526,
          0.0
        ],
        "hi": [
          9.337486,
          1.0,
          0.402197,
          0.210526,
          0.210526
        ]
      },
      {
        "max_coverage": 1.01,
        "n": 4094,
        "intercept": -0.195119,
        "coef": [
          0.522347,
          0.728713,
          0.928153,
          0.0,
          0.728713
        ],
        "lo": [
          -2.445101,
          0.444107,
          8.6e-05,
          1.0,
          0.444107
        ],
        "hi": [
          2.941543,
          0.905604,
          0.159758,
          1.0,
          0.905604
        ]
      }
    ]
  }
}
```
