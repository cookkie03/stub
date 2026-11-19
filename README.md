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

La classificazione musicale opera secondo il principio **Zero-Storage**:
1. L'audio viene trasmesso in streaming effimero in memoria (pipe da `yt-dlp` a `ffmpeg` in RAM);
2. L'analisi multi-modello estrae feature e tag:
   - **Essentia Core**: BPM preciso, chiave Camelot (es. 8A), LUFS loudness, danceability, dinamica;
   - **CLAP (Zero-Shot)**: tagging semantico aperto per mood, generi e sensazioni via affinità testo-audio;
   - **MERT**: embeddings densi per clustering e similarità timbrica;
   - **PENN**: stima neurale del pitch e profilo vocale.
3. Il buffer audio viene deallocato istantaneamente. Nessuna registrazione musicale viene salvata su disco permanente.
4. I dettagli analitici e i benchmark sono documentati in `docs/AUDIO_MODELS_STUDY.md`.

## Documentazione e Specifiche
- `docs/ARCHITECTURE.md`: Architettura complessiva e specifiche dettagliate delle 3 pipeline.
- `docs/AUTH.md`: Specifiche di autenticazione Spotify PKCE unificate (web flow e headless manual flow).
- `docs/AUDIO_MODELS_STUDY.md`: Studio comparativo sui modelli di classificazione audio (Essentia, CLAP, MERT, PENN).
- `docs/SCHEMA.md`: Schema relazionale del database SQLite.
- `docs/DECISIONS.md`: Registro delle decisioni architetturali (ADR).
- `docs/ROADMAP.md`: Roadmap di sviluppo a vertical slices.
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

L'app è Docker-first: il container serve sia API sia interfaccia compilata. I
dati non sono nel layer dell'immagine: il Compose monta il volume nominato
`curator-data` in `/app/data`, che contiene `curator.db` e `audio/`.

```bash
git clone https://github.com/cookkie03/spotify-curator.git
cd spotify-curator
cp .env.example .env
npm run docker:up
```

Gli script rilevano l'IPv4 Tailscale dell'host automaticamente: l'app sarà
disponibile esclusivamente su `http://<IP-Tailscale>:8080`, mai sulla rete
pubblica o su tutte le interfacce. Il volume persiste fra
`restart`, `up --build` e `docker compose down`; viene eliminato soltanto da
`docker compose down -v` oppure con un comando esplicito di rimozione volume.

Per sviluppo Mac senza Docker:

```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
.venv/bin/uvicorn backend.app.main:app --reload --port 8000
npm install
npm run dev:tailscale
```

In sviluppo backend e Vite restano su loopback; Tailscale Serve e' l'unico
ingresso sulla rete Tailscale. In produzione Docker pubblica l'app direttamente e solo
sull'IP Tailscale dichiarato in `.env`. Questo è il contratto di rete su Mac,
Debian, npm e Docker: Tailscale già connesso sull'host; nessuna porta esposta
su Wi-Fi/LAN pubblica o `0.0.0.0`.

## Audio locale di prova

`backend/scripts/generate_demo_audio.py` crea tre clip WAV originali, senza
cataloghi o download esterni: una sunset/ambient, una club-groove e una
slow/emotive. Sono esclusi dal Git ma servono per testare upload, volume
persistente e creazione di proposte. L'euristica attuale è intenzionalmente
trasparente e sostituibile da un modello locale dopo una valutazione.

## Stato

- [x] Repository GitHub personale `cookkie03/spotify-curator` confermato.
- [x] Perimetro funzionale iniziale documentato.
- [x] Sync manuale live: inventario di Brani piaciuti e playlist, memorizzato
      localmente e trasformato in una coda revisionabile.
- [x] SQLite persistente, API locale e interfaccia di revisione.
- [x] Docker Compose con volume persistente per database e file audio.
- [x] Import locale di file audio con proposta classificata di test.
- [x] Client Spotify sulle API 2026: OAuth PKCE, sync e aggiunta append-only
      alle playlist, dopo il collegamento iniziale dell'account.
- [ ] Recupero e valutazione dei modelli di classificazione audio discussi in
      precedenza.

## Riferimenti

- [Spotify Web API](https://developer.spotify.com/documentation/web-api)
- [Spotify: playlist](https://developer.spotify.com/documentation/web-api/concepts/playlists)
- [Migrazione Development Mode febbraio 2026](https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide)
