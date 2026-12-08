# Design brief — Curation Board e DB Browser (D015, D025)

## Per chi e per cosa
Una persona sola, con una libreria di migliaia di brani elettronici, che smista decine di
brani per sessione. Il lavoro è ripetitivo e deve essere veloce: tastiera prima del mouse,
dati numerici (BPM, Camelot, LUFS) leggibili a colpo d'occhio, nessuna scrittura su Spotify
senza una conferma esplicita con riepilogo.

## Due direzioni prototipate
Prototipi statici in `docs/ui/prototypes/`, screenshot a 1440 px qui accanto.

| | A · Mixing desk (`prototype-a-mixing-desk.png`) | B · Liner notes (`prototype-b-liner-notes.png`) |
|---|---|---|
| Idea | Banco di regia: grafite quasi nera, filetti sottili, tre colonne Intake · brano · Target | Note di copertina: carbone caldo, serif editoriale, artwork enorme |
| Tipografia | Inter per l'interfaccia, JetBrains Mono tabellare per i numeri | Fraunces per titoli e numeri, Inter per il testo |
| Colore | Ambra `#ffb547` per focus e azione, ciano `#5cc8ff` per i dati | Terracotta `#e2725b` unico accento |
| Densità | Alta: coda, motivi e Target visibili insieme | Bassa: un brano alla volta |

## Criteri di scelta (pesati)

| Criterio | Peso | A | B |
|---|---|---|---|
| Velocità di triage su centinaia di brani (coda e Target sempre visibili) | 3 | 5 | 2 |
| Leggibilità dei numeri (cifre tabellari, colore dati distinto dall'azione) | 2 | 5 | 3 |
| Focus da tastiera evidente (tasto 1–9 accanto a ogni Target) | 2 | 5 | 3 |
| Adattamento a 390 px | 1 | 4 | 4 |
| Calore e piacere estetico | 1 | 3 | 5 |
| Distinto dal marchio Spotify (niente verde, niente imitazione) | 1 | 5 | 5 |
| **Totale** | | **47** | **32** |

**Scelta: A**, con due prestiti da B: artwork più grande e centrale nella card del brano, e
un velo di calore nel fondo (grafite leggermente calda invece di grigio neutro).

## Sistema visivo adottato
- Superfici: `--bg #0d0e10`, `--panel #15161a`, `--raise #1b1d22`, filetti `#25282e`.
- Testo: `#eceae6` primario, `#8d9099` secondario, `#5d6069` terziario. Contrasto ≥ 7:1 sul primario.
- Accenti: ambra `#ffb547` (focus, approvazione, CTA), ciano `#62c9ff` (dati), rosso `#ff6b5e` (rifiuto/errore), verde salvia `#7bd389` (applicato).
- Tipografia: Inter variabile 13/14 px per l'interfaccia, titoli brano 30 px con tracking −0.02em,
  JetBrains Mono con `tabular-nums` per BPM, chiave, LUFS e percentuali. Font inclusi nel bundle (nessun CDN).
- Griglia a 4 px; raggi 6/10 px; nessuna ombra decorativa, solo l'anello di focus ambra.
- Movimento: 120 ms ease-out su focus e selezione; `prefers-reduced-motion` lo azzera.

## Interazioni chiave
- Curation Board: `1`–`9` sceglie la Target, `Invio` approva, `X` rifiuta, `Spazio` apre l'embed
  Spotify (D022), `↑/↓` naviga, `U` annulla l'ultima decisione. Dopo una decisione il focus passa
  al brano successivo.
- Applicazione in batch: il pulsante «Applica» apre un riepilogo per Target (brani, rimozioni dalla
  sorgente) e scrive solo dopo «Conferma».
- DB Browser: tabella virtualizzata (righe fisse da 40 px), filtri BPM, Camelot, tag, ruolo e stato
  di analisi; pannello di dettaglio con feature, tag e brani simili (k-NN CLAP).
- Stati: vuoto (con la prossima azione), caricamento (scheletri), errore (banner con dettaglio).

## Dopo il go-live
Iterazione a quattro mani con l'utente (D025): questa è la base da discutere, non la versione finale.
