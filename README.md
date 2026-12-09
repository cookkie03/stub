# Spotify Curator

Gestore personale di playlist Spotify: sincronizza libreria e playlist, mantiene
una tassonomia liberamente modificabile e propone una ricollocazione delle tracce.

## Obiettivo del primo rilascio

Il prodotto non e un generatore di playlist "Composer". Il suo nucleo e la
gestione continua della libreria:

1. legge playlist, Brani piaciuti e nuove tracce dell'account Spotify;
2. mostra quali playlist sono **destinazioni** e quali sono **temporanee**;
3. assegna o propone tag e playlist di destinazione;
4. presenta le modifiche come una coda revisionabile;
5. applica solo le modifiche che l'utente conferma.

La tassonomia non e codificata nel prodotto. E' una lista modificabile di tag e
playlist-destinazione. Il set iniziale e soltanto un punto di partenza:

- `mākę mɜ fēəl`: festival mainstage / Golden Era, circa 2013-2019;
- `mainstage 2.0`: mainstage moderno, dal 2022 in poi;
- `groove club`: tech house, bass house, deep house e club groove;
- `slow burn`: elettronica emotiva, vocale o a ritmo piu basso;
- `golden hour`: elettronica atmosferica, dreamy, da tramonto o aperitivo.

## Principi operativi

- **Nessuna mutazione invisibile**: aggiunte, rimozioni e spostamenti restano
  proposte finche non vengono approvati.
- **Sincronizzazione incrementale**: si memorizzano snapshot e cursori per
  elaborare solo playlist e brani cambiati dall'ultima esecuzione.
- **Tracciabilita**: per ogni proposta vengono conservati motivazione, tag,
  sorgente e decisione dell'utente.
- **Personal first**: una sola installazione, un solo account Spotify, nessun
  requisito multiutente nel primo rilascio.

## Integrazione Spotify

La base tecnica e Python con chiamate dirette alla Spotify Web API post-migrazione.
Hermes non diventa una dipendenza dell'app: la sua precedente integrazione
serve solo come riferimento per gli scope OAuth gia dimostrati necessari.

Scope iniziali:

- `playlist-read-private`, `playlist-read-collaborative`;
- `playlist-modify-private`, `playlist-modify-public`;
- `user-library-read`, `user-library-modify`;
- `user-read-recently-played` solo se utile alla classificazione personale.

Il codice deve usare le API Spotify post-migrazione 2026:

- `GET/POST/PUT/DELETE /playlists/{id}/items`, non i precedenti endpoint
  `/tracks`;
- gestione della paginazione e del limite di ricerca ridotto;
- nessuna dipendenza da campi rimossi, come `popularity`;
- nessuna dipendenza da batch fetch rimossi.

## Classificazione e Zero-Storage Audio

La classificazione segue il principio **Zero-Storage** (D018, D028):
1. `yt-dlp -j` risolve solo metadati e URL del video più affidabile (durata ±7 s, niente cover, live o remix non richiesti);
2. `ffmpeg` legge tre finestre da 30 s (20/50/75%) con richieste range e scrive PCM in una pipe verso la RAM;
3. **Essentia** misura BPM, chiave Camelot, LUFS e LRA e, con EffNet Discogs, generi, mood, voce/strumentale;
4. **CLAP** (checkpoint musicale LAION, D027) produce l'embedding a 512 dimensioni per la similarità e i tag zero-shot del vocabolario;
5. i buffer vengono liberati subito: nessun file audio tocca il disco, verificato dal test `test_zero_storage_end_to_end`.

MERT e PENN restano fuori dalla v1 (D021). Benchmark: `docs/eval/audio-benchmark.md`.

## Documentazione e Specifiche
- `docs/ARCHITECTURE.md`: Architettura complessiva e specifiche dettagliate delle 3 pipeline.
- `docs/AUTH.md`: Specifiche di autenticazione Spotify PKCE unificate (web flow e headless manual flow).
- `docs/AUDIO_MODELS_STUDY.md`: Studio comparativo sui modelli di classificazione audio (Essentia, CLAP, MERT, PENN).
- `docs/SCHEMA.md`: Schema relazionale del database SQLite.
- `docs/DECISIONS.md`: Registro delle decisioni architetturali (ADR).
- `docs/DEPLOYMENT.md`: Deploy, operazioni, sviluppo locale.
- `docs/PRODUCTION_PLAN.md`: Piano di produzione e Definition of Done.
- `CONTEXT.md`: Glossario del dominio e linguaggio comune (*Ubiquitous Language*).

## Architettura proposta

```text
Spotify Web API -> sync service -> database locale
                                  |-> motore di classificazione
                                  |-> coda proposte
web app <-------------------------|-> revisione e conferma utente
                                      -> applicatore modifiche Spotify
```

La web app puo iniziare come applicazione locale. Un deploy pubblico non e un
requisito dell'MVP: prima servono OAuth, persistenza e un ciclo di revisione
affidabile.

## Esecuzione locale e Docker

Vedi [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) per deploy, rete e sviluppo locale.

## Stato

Branch di rilascio `prod/v1` (piano: `docs/PRODUCTION_PLAN.md`).

- [x] M0 — Fondamenta: moduli, fake Spotify in-process, ruff, CI (backend, audio, frontend), pre-commit.
- [x] M1 — Auth PKCE completa (web, manuale, `auth_cli.py`), refresh centralizzato, Compose su loopback, script Serve.
- [x] M2 — Schema v1 congelato con migrazioni; campioni yt-dlp e output dei modelli. Campioni Spotify reali dopo H2.
- [x] M3 — Sync incrementale (snapshot, cursore dei piaciuti) e apply sicuro con log dei conflitti.
- [x] M4 — Pipeline audio zero-storage con Essentia e CLAP, worker in processo figlio (RSS < 2 GB).
- [ ] M5 — Matching con profili Target, valutazione leave-one-out: gate superato sul dataset sintetico, **non ancora sui dati reali** (53,5% top-1, 74,0% top-3 con l'8% delle tracce delle Target analizzate). Fallback e criterio di rimisura in D035.
- [x] M6 — Curation Board e Libreria da tastiera, Impostazioni, e2e Playwright, screenshot in `docs/ui/`.
- [~] M7 — Go-live: container attivo su `debian` (healthy, solo `127.0.0.1:8090`), HTTPS via fallback `:8790` (D030). DoD in `docs/eval/go-live-2026-12-09.md`: 9/10 verificati, il punto 4 (sync reale nelle tabelle di run) attende H1/H2. Si chiude rieseguendo `scripts/verify-golive.sh`.
- In attesa dell'utente: H1 (Client ID Spotify in `.env`), H2 (consenso OAuth), H3 (approvazione `svc:curator`).

## Riferimenti

- [Spotify Web API](https://developer.spotify.com/documentation/web-api)
- [Spotify: playlist](https://developer.spotify.com/documentation/web-api/concepts/playlists)
- [Migrazione Development Mode febbraio 2026](https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide)
