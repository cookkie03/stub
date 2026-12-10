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
| (g)øld ãgē øf (t)ræp | 120 | 54% | 82% |
| 2026 is the new 2016 | 100 | 57% | 82% |
| 2026 ~ new music | 120 | 73% | 80% |
| 50 | 113 | 60% | 86% |
| GUE scaletta '25 | 81 | 91% | 98% |
| Kid Yugi Discografia | 51 | 86% | 100% |
| La mia playlist n. 44 | 35 | 46% | 69% |
| MAFIA SLIME 2 TOUR | 92 | 95% | 100% |
| Marracash Scaletta Live Milano 2022 | 36 | 75% | 100% |
| Playlist | 120 | 36% | 64% |
| Sfera Ebbasta Discografia | 120 | 80% | 94% |
| TRAVIS SCOTT  | 32 | 75% | 94% |
| This is my Avicii | 65 | 97% | 100% |
| Travis Scott | 71 | 72% | 99% |
| da cantare | 120 | 48% | 78% |
| dj musica house | 50 | 44% | 54% |
| electric 2010s night | 50 | 58% | 74% |
| electric big room wednesday night | 120 | 62% | 72% |
| er chill | 87 | 57% | 84% |
| giovedì mattina rave remix | 51 | 45% | 65% |
| golden hour | 120 | 63% | 91% |
| grøōvę člüb | 120 | 62% | 88% |
| gõôd vībəś | 120 | 34% | 63% |
| international hits | 120 | 63% | 86% |
| lãtįn | 89 | 81% | 89% |
| martedì mattina fresh dance | 50 | 40% | 54% |
| mercoledì pomeriggio electro house beat | 50 | 46% | 66% |
| mercoledì pomeriggio remix beat (2) | 50 | 24% | 38% |
| mõvę ÿøûr bõdÿ | 60 | 53% | 80% |
| mākę mɜ fēəl (maīnstågë) | 240 | 63% | 93% |
| mākę mɜ fēəl 2.0 | 120 | 68% | 92% |
| məmēmørïęs | 120 | 38% | 64% |
| pier concerto tuesday morning | 50 | 38% | 74% |
| pəw pøw āh āh | 41 | 54% | 83% |
| quest'è strana | 120 | 31% | 62% |
| stręət ürbãn | 120 | 41% | 65% |
| stūrdy | 40 | 75% | 85% |
| sædnęsš | 120 | 39% | 65% |
| thasup Discografia | 120 | 85% | 92% |
| thrøwbãck :) | 120 | 54% | 75% |
| tōø müch | 120 | 28% | 67% |
| vam'a bailar | 120 | 55% | 78% |
| wõrkøūt | 74 | 46% | 77% |
| x Mati | 46 | 89% | 91% |
| äntīīdølø | 50 | 50% | 72% |
| çhīllîn | 120 | 44% | 74% |
| ünā j iñ çømpâgñįā | 120 | 63% | 84% |
| črâzy rågē | 62 | 55% | 84% |
| ē træp bïtçh | 88 | 89% | 95% |
| īntərtræptīønäl | 120 | 75% | 93% |
| ōld | 99 | 77% | 93% |
| ślºw bürn | 120 | 64% | 92% |
| šblãø | 76 | 46% | 87% |
| əxøtīç | 72 | 65% | 86% |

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
