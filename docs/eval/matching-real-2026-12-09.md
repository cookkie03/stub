# Matching — valutazione leave-one-out sulla libreria reale (2026-12-09)

Rifatta dopo la correzione della valutazione: la traccia esclusa ora è nascosta da tutte le Target che la contengono, e conta come giusta qualunque Target a cui appartiene. Il 59% delle tracce delle Target sta in più di una Target. La versione precedente (54,3% / 66,3%) lasciava la traccia nei profili delle altre Target e contava come errore una Target giusta. Copertura audio delle Target al momento della misura: 1616 tracce su 8587 (19%). Vedi D035.

Comando: `python backend/scripts/eval_matching.py --db /app/data/curator.db --calibrate --out /tmp/code/eval`

| Metrica | Valore | Gate | Esito |
|---|---|---|---|
| top-1 | 47.2% | ≥ 55% | ❌ |
| top-3 | 70.7% | ≥ 80% | ❌ |
| tracce valutate | 5217 | | |
| Target | 59 | | |

**Gate NON superato.**

## Per Target

| Target | n | top-1 | top-3 |
|---|---|---|---|
| (g)øld ãgē øf (t)ræp | 120 | 31% | 88% |
| 2026 is the new 2016 | 100 | 48% | 59% |
| 2026 ~ new music | 120 | 56% | 59% |
| 50 | 113 | 26% | 34% |
| Brani che non skippi | 120 | 49% | 74% |
| Chilled Dance Hits | 120 | 30% | 36% |
| GUE scaletta '25 | 81 | 46% | 64% |
| Kid Yugi Discografia | 51 | 53% | 57% |
| La mia playlist n. 44 | 35 | 51% | 80% |
| MAFIA SLIME 2 TOUR | 92 | 43% | 61% |
| Marracash Scaletta Live Milano 2022 | 36 | 11% | 50% |
| Playlist | 120 | 55% | 80% |
| Sfera Ebbasta Discografia | 120 | 38% | 53% |
| TRAVIS SCOTT  | 32 | 38% | 78% |
| This is my Avicii | 65 | 54% | 92% |
| Travis Scott | 71 | 10% | 37% |
| cºökkįə’s śęləčtïøn | 66 | 58% | 86% |
| da cantare | 120 | 37% | 69% |
| dj musica house | 50 | 28% | 44% |
| electric 2010s night | 50 | 48% | 64% |
| electric big room wednesday night | 120 | 22% | 51% |
| er chill | 87 | 48% | 74% |
| giovedì mattina rave remix | 51 | 31% | 53% |
| golden hour | 120 | 74% | 89% |
| grøōvę člüb | 120 | 60% | 82% |
| gõôd vībəś | 120 | 40% | 74% |
| international hits | 120 | 58% | 77% |
| lãtįn | 89 | 72% | 80% |
| martedì mattina fresh dance | 50 | 24% | 50% |
| mercoledì pomeriggio electro house beat | 50 | 28% | 62% |
| mercoledì pomeriggio remix beat (2) | 50 | 30% | 48% |
| mõvę ÿøûr bõdÿ | 60 | 42% | 63% |
| mākę mɜ fēəl (maīnstågë) | 240 | 57% | 85% |
| mākę mɜ fēəl 2.0 | 120 | 58% | 88% |
| məmēmørïęs | 120 | 47% | 58% |
| pier concerto tuesday morning | 50 | 54% | 86% |
| pəw pøw āh āh | 41 | 56% | 93% |
| quest'è strana | 120 | 18% | 25% |
| stręət ürbãn | 120 | 93% | 98% |
| stūrdy | 40 | 30% | 70% |
| sædnęsš | 120 | 34% | 78% |
| thasup Discografia | 120 | 36% | 63% |
| thrøwbãck :) | 120 | 68% | 76% |
| tōø müch | 120 | 28% | 63% |
| vam'a bailar | 120 | 51% | 72% |
| wõrkøūt | 74 | 50% | 70% |
| x Mati | 46 | 85% | 87% |
| äntīīdølø | 50 | 48% | 76% |
| çhīllîn | 120 | 35% | 70% |
| ünā j iñ çømpâgñįā | 120 | 50% | 70% |
| črâzy rågē | 62 | 32% | 92% |
| ē træp bïtçh | 88 | 49% | 81% |
| īntərtræptīønäl | 120 | 71% | 88% |
| ōld | 99 | 73% | 78% |
| ślºw bürn | 120 | 65% | 90% |
| šblãø | 76 | 36% | 95% |
| əxøtīç | 72 | 54% | 85% |

## Ablazione (componente a peso 0)

| Senza | top-1 | top-3 | Δ top-1 |
|---|---|---|---|
| clap | 46.3% | 70.0% | -1.0% |
| artist | 6.2% | 11.9% | -41.1% |
| tags | 47.5% | 70.8% | +0.2% |
| bpm | 47.6% | 70.9% | +0.3% |
| key | 47.6% | 70.9% | +0.3% |

## Calibrazione della fiducia (D033)

La fiducia è la probabilità che la Target proposta sia giusta: regressione logistica su quota softmax, punteggio, margine sulla seconda e copertura delle evidenze. ECE misurato fuori campione (due fold).

- Accuratezza top-1 del campione: **47%**
- ECE: **0.048** calibrata, contro 0.249 con la sola quota softmax
- Proposte al 100%: 0% calibrate, contro 5% prima; fiducia massima 95%

Calibrazione separata per tipo di evidenza (le due popolazioni hanno accuratezze molto diverse):

| Evidenza | n | accuratezza top-1 |
|---|---|---|
| solo artista | 4587 | 46% |
| con audio | 630 | 54% |

| Fiducia | n | fiducia media | accuratezza |
|---|---|---|---|
| 0.0-0.1 | 411 | 6% | 0% |
| 0.1-0.2 | 13 | 19% | 15% |
| 0.2-0.3 | 81 | 26% | 25% |
| 0.3-0.4 | 860 | 37% | 46% |
| 0.4-0.5 | 1943 | 45% | 45% |
| 0.5-0.6 | 869 | 55% | 45% |
| 0.6-0.7 | 559 | 65% | 73% |
| 0.7-0.8 | 227 | 75% | 78% |
| 0.8-0.9 | 191 | 85% | 84% |
| 0.9-1.0 | 63 | 92% | 76% |

Prima della calibrazione (quota softmax):

| Fiducia | n | fiducia media | accuratezza |
|---|---|---|---|
| 0.0-0.1 | 1583 | 6% | 32% |
| 0.1-0.2 | 1566 | 14% | 42% |
| 0.2-0.3 | 371 | 25% | 49% |
| 0.3-0.4 | 408 | 33% | 47% |
| 0.4-0.5 | 508 | 48% | 74% |
| 0.5-0.6 | 37 | 54% | 68% |
| 0.6-0.7 | 31 | 65% | 74% |
| 0.7-0.8 | 31 | 73% | 71% |
| 0.8-0.9 | 125 | 85% | 75% |
| 0.9-1.0 | 557 | 99% | 69% |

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
        "n": 4587,
        "intercept": -1.044122,
        "coef": [
          0.437125,
          0.849411,
          -6.081832,
          -0.0,
          4.034702
        ],
        "lo": [
          -4.060443,
          0.0,
          0.0,
          0.210526,
          0.0
        ],
        "hi": [
          12.606224,
          1.0,
          0.666667,
          0.210526,
          0.210526
        ]
      },
      {
        "max_coverage": 1.01,
        "n": 630,
        "intercept": 1.025814,
        "coef": [
          0.927301,
          0.25472,
          -12.731818,
          0.0,
          0.25472
        ],
        "lo": [
          -2.493025,
          0.42389,
          6.7e-05,
          1.0,
          0.42389
        ],
        "hi": [
          3.719105,
          0.907834,
          0.184251,
          1.0,
          0.907834
        ]
      }
    ]
  }
}
```
