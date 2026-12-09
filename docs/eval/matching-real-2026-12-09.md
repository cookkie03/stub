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
| (g)øld ãgē øf (t)ræp | 120 | 88% | 94% |
| 2026 is the new 2016 | 100 | 14% | 30% |
| 2026 ~ new music | 120 | 88% | 94% |
| 50 | 113 | 58% | 81% |
| ANNA - Club Tour | 51 | 82% | 86% |
| Brani che non skippi | 120 | 59% | 62% |
| Chilled Dance Hits | 120 | 47% | 54% |
| Daily Mix 1 | 49 | 12% | 14% |
| GUE scaletta '25 | 81 | 79% | 91% |
| Kid Yugi Discografia | 51 | 88% | 90% |
| La mia playlist n. 44 | 35 | 34% | 34% |
| MAFIA SLIME 2 TOUR | 92 | 93% | 97% |
| Marracash Scaletta Live Milano 2022 | 36 | 75% | 75% |
| Playlist | 120 | 82% | 93% |
| Sfera Ebbasta Discografia | 120 | 92% | 94% |
| TRAVIS SCOTT  | 32 | 66% | 91% |
| This is my Avicii | 65 | 83% | 83% |
| Travis Scott | 71 | 89% | 96% |
| cºökkįə’s śęləčtïøn | 66 | 53% | 53% |
| da cantare | 120 | 56% | 69% |
| dj musica house | 50 | 34% | 38% |
| electric 2010s night | 50 | 10% | 12% |
| electric big room wednesday night | 120 | 74% | 78% |
| er chill | 87 | 34% | 37% |
| giovedì mattina rave remix | 51 | 22% | 43% |
| golden hour | 120 | 60% | 60% |
| grøōvę člüb | 120 | 52% | 52% |
| gõôd vībəś | 120 | 31% | 47% |
| international hits | 120 | 18% | 57% |
| lãtįn | 89 | 40% | 82% |
| martedì mattina fresh dance | 50 | 30% | 44% |
| mercoledì pomeriggio electro house beat | 50 | 20% | 26% |
| mercoledì pomeriggio remix beat (2) | 50 | 12% | 18% |
| mõvę ÿøûr bõdÿ | 60 | 10% | 58% |
| mākę mɜ fēəl (maīnstågë) | 240 | 69% | 71% |
| mākę mɜ fēəl 2.0 | 120 | 66% | 66% |
| məmēmørïęs | 120 | 11% | 66% |
| pier concerto tuesday morning | 50 | 60% | 66% |
| pəw pøw āh āh | 41 | 20% | 22% |
| quest'è strana | 120 | 40% | 72% |
| stręət ürbãn | 120 | 84% | 94% |
| stūrdy | 40 | 48% | 48% |
| sædnęsš | 120 | 43% | 48% |
| thasup Discografia | 120 | 88% | 97% |
| thrøwbãck :) | 120 | 45% | 75% |
| tōø müch | 120 | 72% | 80% |
| vam'a bailar | 120 | 18% | 44% |
| wõrkøūt | 74 | 9% | 24% |
| x Mati | 46 | 85% | 89% |
| äntīīdølø | 50 | 24% | 28% |
| çhīllîn | 120 | 62% | 68% |
| ünā j iñ çømpâgñįā | 120 | 65% | 66% |
| črâzy rågē | 62 | 42% | 48% |
| ē træp bïtçh | 88 | 61% | 62% |
| īntərtræptīønäl | 120 | 68% | 91% |
| ōld | 99 | 30% | 84% |
| ślºw bürn | 120 | 58% | 58% |
| šblãø | 76 | 80% | 80% |
| əxøtīç | 72 | 21% | 40% |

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
