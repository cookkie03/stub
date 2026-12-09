# Matching — valutazione leave-one-out (2026-12-09)

Comando: `python backend/scripts/eval_matching.py --db /app/data/curator.db --calibrate --out /tmp/code/eval`

| Metrica | Valore | Gate | Esito |
|---|---|---|---|
| top-1 | 54.5% | ≥ 55% | ❌ |
| top-3 | 66.5% | ≥ 80% | ❌ |
| tracce valutate | 5317 | | |
| Target | 61 | | |

**Gate NON superato.**

## Per Target

| Target | n | top-1 | top-3 |
|---|---|---|---|
| Playlist 001 | 120 | 88% | 94% |
| Playlist 002 | 100 | 14% | 30% |
| Playlist 003 | 120 | 88% | 94% |
| Playlist 004 | 113 | 58% | 81% |
| Playlist 006 | 51 | 82% | 86% |
| Playlist 014 | 120 | 59% | 62% |
| Playlist 023 | 120 | 47% | 54% |
| Playlist 030 | 49 | 12% | 14% |
| Playlist 049 | 81 | 79% | 91% |
| Playlist 056 | 51 | 88% | 90% |
| Playlist 058 | 35 | 34% | 34% |
| Playlist 068 | 92 | 93% | 97% |
| Playlist 069 | 36 | 75% | 75% |
| Playlist 089 | 120 | 82% | 93% |
| Playlist 107 | 120 | 92% | 94% |
| Playlist 126 | 32 | 66% | 91% |
| This is my mix | 65 | 83% | 83% |
| Playlist 125 | 71 | 89% | 96% |
| Playlist 027 | 66 | 53% | 53% |
| Playlist 028 | 120 | 56% | 69% |
| Playlist 035 | 50 | 34% | 38% |
| Playlist 039 | 50 | 10% | 12% |
| Playlist 040 | 120 | 74% | 78% |
| Playlist 042 | 87 | 34% | 37% |
| Playlist 046 | 51 | 22% | 43% |
| gold coast | 120 | 60% | 60% |
| Playlist 048 | 120 | 52% | 52% |
| Playlist 050 | 120 | 31% | 47% |
| Playlist 055 | 120 | 18% | 57% |
| Playlist 065 | 89 | 40% | 82% |
| Playlist 070 | 50 | 30% | 44% |
| Playlist 074 | 50 | 20% | 26% |
| Playlist 075 | 50 | 12% | 18% |
| Playlist 080 | 60 | 10% | 58% |
| Playlist 081 | 240 | 69% | 71% |
| Playlist 082 | 120 | 66% | 66% |
| Playlist 083 | 120 | 11% | 66% |
| Playlist 087 | 50 | 60% | 66% |
| Playlist 096 | 41 | 20% | 22% |
| Playlist 097 | 120 | 40% | 72% |
| Playlist 109 | 120 | 84% | 94% |
| Playlist 110 | 40 | 48% | 48% |
| Playlist 112 | 120 | 43% | 48% |
| Playlist 114 | 120 | 88% | 97% |
| Playlist 116 | 120 | 45% | 75% |
| Playlist 127 | 120 | 72% | 80% |
| Playlist 128 | 120 | 18% | 44% |
| Playlist 130 | 74 | 9% | 24% |
| x Nico | 46 | 85% | 89% |
| Playlist 132 | 50 | 24% | 28% |
| Playlist 133 | 120 | 62% | 68% |
| Playlist 134 | 120 | 65% | 66% |
| Playlist 135 | 62 | 42% | 48% |
| Playlist 136 | 88 | 61% | 62% |
| Playlist 137 | 120 | 68% | 91% |
| Playlist 138 | 99 | 30% | 84% |
| Playlist 139 | 120 | 58% | 58% |
| Playlist 141 | 76 | 80% | 80% |
| Playlist 142 | 72 | 21% | 40% |

## Ablazione (componente a peso 0)

| Senza | top-1 | top-3 | Δ top-1 |
|---|---|---|---|
| clap | 54.3% | 66.3% | -0.2% |
| artist | 91.6% | 92.6% | +37.1% |
| tags | 54.5% | 66.5% | +0.0% |
| bpm | 54.5% | 66.6% | +0.0% |
| key | 54.5% | 66.5% | +0.0% |

## Calibrazione della fiducia (D033)

La fiducia è la probabilità che la Target proposta sia giusta: regressione logistica su quota softmax, punteggio, margine sulla seconda e copertura delle evidenze. ECE misurato fuori campione (due fold).

- Accuratezza top-1 del campione: **55%**
- ECE: **0.044** calibrata, contro 0.506 con la sola quota softmax
- Proposte al 100%: 0% calibrate, contro 5% prima

| Fiducia | n | fiducia media | accuratezza |
|---|---|---|---|
| 0.0-0.1 | 558 | 6% | 12% |
| 0.1-0.2 | 464 | 14% | 8% |
| 0.2-0.3 | 479 | 26% | 32% |
| 0.3-0.4 | 191 | 33% | 26% |
| 0.4-0.5 | 448 | 45% | 44% |
| 0.5-0.6 | 349 | 55% | 42% |
| 0.6-0.7 | 468 | 66% | 60% |
| 0.7-0.8 | 1091 | 76% | 76% |
| 0.8-0.9 | 1142 | 84% | 89% |
| 0.9-1.0 | 127 | 92% | 92% |

Prima della calibrazione (quota softmax):

| Fiducia | n | fiducia media | accuratezza |
|---|---|---|---|
| 0.0-0.1 | 1509 | 7% | 89% |
| 0.1-0.2 | 1599 | 15% | 57% |
| 0.2-0.3 | 393 | 24% | 38% |
| 0.3-0.4 | 434 | 33% | 40% |
| 0.4-0.5 | 602 | 49% | 29% |
| 0.5-0.6 | 27 | 54% | 26% |
| 0.6-0.7 | 25 | 64% | 8% |
| 0.7-0.8 | 35 | 74% | 9% |
| 0.8-0.9 | 93 | 85% | 5% |
| 0.9-1.0 | 600 | 99% | 21% |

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
    "intercept": -4.520586,
    "coef": [
      -1.073418,
      4.685741,
      20.408124,
      7.442998,
      -12.851794
    ]
  }
}
```
