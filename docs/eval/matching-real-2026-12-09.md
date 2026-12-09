# Matching — valutazione leave-one-out sulla libreria reale (2026-12-09)

Valutazione corretta (D035): la traccia esclusa è nascosta da tutte le Target che la contengono e conta come giusta qualunque Target a cui appartiene (il 59% delle tracce delle Target sta in più Target). Punteggio artista con la quota dell'artista nella Target (D035). Copertura audio delle Target: 712 tracce distinte su 8466 (8%; 19% contando ogni presenza in più Target). Storico sullo stesso campione: 54,3% / 66,3% con la valutazione distorta; 47,2% / 70,7% corretta col vecchio punteggio artista; 53,5% / 74,0% ora.

Comando: `python backend/scripts/eval_matching.py --db /app/data/curator.db --calibrate --out /tmp/code/eval`

| Metrica | Valore | Gate | Esito |
|---|---|---|---|
| top-1 | 53.5% | ≥ 55% | ❌ |
| top-3 | 74.0% | ≥ 80% | ❌ |
| tracce valutate | 5217 | | |
| Target | 59 | | |

**Gate NON superato.**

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

## Ablazione (componente a peso 0)

| Senza | top-1 | top-3 | Δ top-1 |
|---|---|---|---|
| clap | 53.4% | 73.7% | -0.1% |
| artist | 7.4% | 13.2% | -46.1% |
| tags | 53.7% | 74.0% | +0.2% |
| bpm | 53.8% | 74.2% | +0.3% |
| key | 53.8% | 74.1% | +0.3% |

## Calibrazione della fiducia (D033)

La fiducia è la probabilità che la Target proposta sia giusta: regressione logistica su quota softmax, punteggio, margine sulla seconda e copertura delle evidenze. ECE misurato fuori campione (due fold).

- Accuratezza top-1 del campione: **53%**
- ECE: **0.039** calibrata, contro 0.197 con la sola quota softmax
- Proposte al 100%: 0% calibrate, contro 10% prima; fiducia massima 98%

Calibrazione separata per tipo di evidenza (le due popolazioni hanno accuratezze molto diverse):

| Evidenza | n | accuratezza top-1 |
|---|---|---|
| solo artista | 4474 | 52% |
| con audio | 743 | 63% |

| Fiducia | n | fiducia media | accuratezza |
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

Prima della calibrazione (quota softmax):

| Fiducia | n | fiducia media | accuratezza |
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
