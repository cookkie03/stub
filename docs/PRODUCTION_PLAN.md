# Piano di produzione — Spotify Curator v1

Data: 2026-12-08. Questo documento sostituisce `docs/ROADMAP.md` e i ticket 1–7
proposti nella sessione del 2026-11-19. Le decisioni prese qui sono registrate in
`docs/DECISIONS.md` come D016–D026.

## 1. Fonti consultate

| Fonte | Cosa conteneva | Esito |
|---|---|---|
| Repo: README, CONTEXT, docs/* (ARCHITECTURE, AUTH, SCHEMA, AUDIO_MODELS_STUDY, DECISIONS, ROADMAP, DEPLOYMENT) | Visione, 3 pipeline, ADR D001–D015 | Base del piano; contengono molti duplicati (vedi §3) |
| Codice (`backend/app/main.py`, `src/main.jsx`, Docker) | Prototipo funzionante: PKCE web, sync manuale completo, proposte senza intelligenza, apply append-only, upload audio su disco | Stato reale, §2 |
| GitHub issue #1 (PRD, `ready-for-agent`) | 18 user story, decisioni di test, out of scope | Usata per DoD e test |
| Knowledge OS: sessione Claude Code 2026-11-19 | Ticket 1–7, richieste dell'utente: schema in bozza, UI Impeccable a 4 mani | Integrate, D024/D025 |
| Knowledge OS: chat 2026-05-17 "Organizzare playlist elettronica" | Origine della tassonomia (golden era vs 2022+), redirect HTTPS obbligatorio | Confermano README e D019 |
| Knowledge OS: nota 2026-06-29 "list curator app" | Studio Essentia (EffNet Discogs400, mood, voice/instrumental, TempoCNN) | Supporta D021 |
| Knowledge OS: sessione syncer 2026-11-19 | Spotify vieta HTTPS su localhost; per il loopback serve `http://127.0.0.1` | D019 |
| Notion | Solo skill generiche (spotipy, Spotify Automation); nessuna pagina di progetto | Nessuna informazione nuova |
| Todoist | Task "Spotify Curator" vuoto (p4); due task correlati ma esterni (festival mainstage, container NAS di syncer) | Fuori perimetro |
| Host `debian` | Tailscale `100.x.y.z`, servizi `svc:*` su Serve, 13 GB RAM (~3 liberi), 12 core, nessuna GPU, `.env` assente, porta 8080 occupata | Vincoli D019/D021 |

## 2. Stato reale (codice vs documenti)

Già fatto nel codice:
- PKCE web flow (`/auth/login`, `/auth/callback`), sessione `itsdangerous`, refresh token, profili multipli.
- Sync manuale completo di Brani piaciuti e playlist (`/api/sync`) nelle tabelle `spotify_*`.
- Coda proposte (tag `da classificare`, nessuna destinazione automatica) e apply append-only su Spotify.
- Docker multi-stage, Compose con volume `curator-data`, script Tailscale.

Non fatto, o in contrasto con i documenti:
- Nessun test, lint o CI. Dipendenze npm su `latest`.
- `main.py` è monolitico: 562 righe con DB, auth, client Spotify, API e audio insieme.
- Lo schema attuale non corrisponde a `SCHEMA.md` (nessun ruolo playlist, nessun snapshot incrementale).
- Upload audio salvato su disco (`data/audio/`), in violazione di D005: rimosso con D018.
- Compose espone HTTP sull'IP Tailscale, che non basta per il redirect Spotify: risolto con D019.
- Mancano flusso headless manuale, pipeline audio, matching, DB browser e Curation Board.

## 3. Pulizia dei duplicati: una fonte per argomento

| Argomento | Fonte unica | Gli altri documenti si limitano a rimandare |
|---|---|---|
| Visione e glossario | `CONTEXT.md` | README (sintesi breve) |
| Topologia e pipeline | `docs/ARCHITECTURE.md` | README, issue #1 |
| Auth | `docs/AUTH.md` + D019/D020 | ARCHITECTURE §2 (duplicato) |
| Modelli audio | `docs/AUDIO_MODELS_STUDY.md` + D021 | ARCHITECTURE §4, README, D012 |
| Schema | `docs/SCHEMA.md` (bozza fino a M2) | AUDIO_MODELS_STUDY §5 (duplicato, con nomi divergenti: `track_audio_embeddings` vs `track_embeddings`, `camelot` vs `camelot_key`) |
| Deploy | `docs/DEPLOYMENT.md` | README "Esecuzione locale e Docker" |
| Piano e avanzamento | questo file | ROADMAP (deprecato), ticket della sessione 19/11 |

La milestone M0 riduce i duplicati a un rimando di una riga. I nomi validi sono quelli di `SCHEMA.md`.

## 4. Conflitti risolti

| # | Conflitto | Risoluzione |
|---|---|---|
| 1 | Sync bidirezionale con push libero e riordino (D010) vs "nessuna mutazione invisibile" (D004) | D016: pull da Spotify; push solo di proposte approvate, con controllo dello snapshot prima di applicare |
| 2 | "Sposta" non definito: aggiungere soltanto, o anche rimuovere dalla sorgente? | D017: flag `remove_after_move` per ogni Intake, default off; le playlist di terzi non si toccano mai |
| 3 | Upload audio su disco vs zero storage | D018: endpoint e cartella rimossi; le clip demo diventano fixture |
| 4 | Redirect HTTPS vs Compose HTTP; endpoint Mac non più attuale | D019: loopback `127.0.0.1:8090` + `svc:curator` su Tailscale Serve |
| 5 | Token su file e su DB; scope divergenti tra README e AUTH | D020: solo DB, scope minimi, mai il token di syncer |
| 6 | Quattro modelli vs RAM disponibile e minimalismo | D021: Essentia + CLAP; MERT e PENN solo se il benchmark li giustifica |
| 7 | Preview da stream effimero vs out of scope della issue #1 vs `preview_url` rimosso | D022: embed Spotify |
| 8 | Profili Target da configurare a mano (ROADMAP F4) vs zero intervento | D023: profili appresi dalle tracce già presenti + valutazione leave-one-out |
| 9 | Ticket 2 "applica SCHEMA.md" vs D014 "prima campiona i dati" | D024: campionamento, poi congelamento con migrazioni versionate |
| 10 | Co-design UI a 4 mani (D015) vs esecuzione autonoma | D025: co-design asincrono dopo il go-live |
| 11 | "Senza intervento umano" vs approvazione obbligatoria | D026: automatico tutto tranne approvazione, Redirect URI e consenso iniziale |

## 5. Definizione di "in produzione" (DoD verificabile)

Il goal è raggiunto quando tutte queste condizioni sono vere e verificate da comando:

1. `pytest` verde, con copertura ≥ 80% su `sync`, `matching`, `audio`, `auth`. `ruff check` pulito, `npm run build` e i test Playwright verdi. CI GitHub Actions verde sul branch.
2. Il container `spotify-curator` gira su `debian` con `restart: unless-stopped`, healthcheck Docker `healthy` e porta pubblicata solo su `127.0.0.1:8090`. `ss -ltn` non mostra la porta su `0.0.0.0` né sull'IP LAN.
3. `https://curator.your-tailnet.ts.net/api/health` (o il fallback `:8790`) risponde 200 dalla tailnet. `tailscale funnel status` non include Curator.
4. Un job interno (scheduler in-process) esegue: sync incrementale ogni 30 minuti, worker di analisi audio in coda (concorrenza 1, RSS < 2 GB) e rigenerazione delle proposte dopo ogni sync. L'esito si vede in `sync_runs` e `audio_analysis_runs`.
5. Test zero-storage verde: dopo un'analisi reale nessun file audio resta su volume, `/tmp` o `/dev/shm`.
6. Valutazione del matching (leave-one-out sulle Target reali): top-3 ≥ 80% e top-1 ≥ 55%. Report in `docs/eval/matching-YYYY-MM-DD.md`. Se il consenso OAuth non è ancora arrivato, il gate si verifica su un dataset sintetico e resta segnato come "da confermare su dati reali".
7. Curation Board e DB Browser funzionanti: tastiera `1`–`9`, `Spazio`, `Invio`, `X`, frecce. Screenshot a 1440 px e 390 px in `docs/ui/`. Nessun errore in console.
8. Apply end-to-end testato contro il fake Spotify, inclusi i casi di conflitto: traccia rimossa nel frattempo, traccia già presente, snapshot cambiato.
9. Backup SQLite giornaliero (`.backup`, rotazione 7) nel volume, con un test di restore.
10. Documentazione allineata: README, DEPLOYMENT, SCHEMA congelato, `.env.example` completo.

## 6. Passi umani (minimi, una volta sola)

| Gate | Quando | Cosa fa l'utente | Cosa fa il goal mentre aspetta |
|---|---|---|---|
| H1 | Prima di avviare il goal (5 minuti) | Nella Spotify Developer Dashboard crea l'app, oppure riusa quella di syncer aggiungendo un Redirect URI, e registra `https://curator.your-tailnet.ts.net/auth/callback` e `http://127.0.0.1:8090/auth/callback`. Scrive `SPOTIFY_CLIENT_ID` in `.env` | Senza Client ID, M0–M1 procedono con il fake Spotify |
| H2 | Dopo M1 (deploy dello scheletro) | Apre l'URL di login e clicca "Accetta" (1 click). Il goal lo avvisa con una notifica | Continua M3–M6 sui fake. Ogni 10 minuti controlla se `spotify_users` è popolata, poi esegue il campionamento reale (M2) |
| H3 (eventuale) | M1 | Se `tailscale serve --service=svc:curator` richiede l'approvazione del servizio nella console admin, la concede | Usa subito il fallback `https://debian.your-tailnet.ts.net:8790` |

Nessun altro passo è bloccante. Il co-design della UI avviene dopo il go-live (D025).

## 7. Milestone

Ogni milestone si chiude con commit atomici, test verdi e `graphify update .`.
L'ordine rispetta le dipendenze. M3, M4 e M6 possono procedere in parallelo dopo M2
su file distinti.

### M0 — Fondamenta di qualità
- Spezzare `main.py` in moduli: `db.py`, `auth.py`, `spotify_client.py`, `sync.py`, `audio/`, `matching.py`, `scheduler.py`, `api/`. Il comportamento resta identico, verificato dai test scritti prima (characterization test).
- `pytest` + `httpx`/TestClient. Fake Spotify in-process (`tests/fakes/spotify.py`) che simula paginazione, `snapshot_id`, `/playlists/{id}/items`, `/me/library`, 429 con `Retry-After` e 401 seguito da refresh.
- `ruff`; dipendenze npm con versioni fissate; GitHub Actions (lint, test, build); hook pre-commit.
- Pulizia dei duplicati (§3): ROADMAP diventa un rimando; i nomi di AUDIO_MODELS_STUDY §5 si allineano a SCHEMA.
- **Fatto quando**: CI verde, `main.py` ≤ 50 righe (solo wiring), test di caratterizzazione su tutti gli endpoint esistenti.

### M1 — Auth completa e scheletro in produzione
- PKCE conforme ad AUTH.md: verifier di 128 caratteri, `state` validato, flusso manuale `POST /auth/manual/start|complete` e `backend/scripts/auth_cli.py` con estrazione tollerante di code e state.
- Refresh centralizzato a 120 s dalla scadenza; gestione di 401, 429 e 5xx con backoff. Scope come in D020.
- Rimozione di upload audio, `audio_assets` e cartella `audio/` (D018).
- Rete secondo D019: Compose su `127.0.0.1:8090`, script `scripts/serve-tailscale.sh` idempotente, healthcheck Docker, `APP_SESSION_SECRET` generato se assente (salvato nel volume, mai nel repo).
- Deploy su `debian` e notifica all'utente per H2 (PushNotification o Telegram).
- **Fatto quando**: health HTTPS 200 dalla tailnet; test auth verdi (state errato, code scaduto, refresh ruotato, paste di un URL incompleto).

### M2 — Campionamento dati e congelamento dello schema
- `backend/scripts/sample_payloads.py`: salva in `docs/samples/spotify/` un esempio per endpoint usato, senza token e senza email. `yt-dlp --dump-json --skip-download` su 20 tracce, in `docs/samples/ytdlp/`: campi disponibili, presenza di sottotitoli e testi, capitoli. L'output dei modelli si aggiunge in M4.
- Aggiornare `SCHEMA.md` con i campi reali; migrazioni `001_initial.sql`, `002_migrate_legacy.sql` (dati attuali conservati), WAL, foreign key, `PRAGMA user_version`.
- Prima del token reale si lavora su payload ricavati dalla documentazione Spotify. Lo schema si congela quando arrivano quelli reali e, se servono campi nuovi, si aggiunge una migrazione `00N`.
- **Fatto quando**: test di migrazione da un DB legacy di fixture a v1 senza perdita di righe; SCHEMA non più in stato WIP.

### M3 — Pipeline 1: sync incrementale e apply sicuro
- Pull incrementale: si rileggono gli item solo se `snapshot_id` è cambiato. Brani piaciuti via cursore `added_at`. `last_seen_sync` serve per le rimozioni remote.
- Ruoli playlist (`target`/`intake`/`archive`). Default euristico: playlist di terzi e Brani piaciuti diventano `intake`, playlist proprie con più di 30 brani diventano `target`, il resto `intake`. Modificabili da UI e API.
- Apply (D016/D017): l'outbox è la coda delle approvate. Prima di scrivere rilegge lo snapshot, deduplica, scrive in batch da 100, registra conflitti e `applied_at`; rimuove dalla sorgente solo con `remove_after_move`.
- Test di tutte le permutazioni: solo remoto, solo locale, aggiunta concorrente, rimozione remota prima dell'apply, traccia già nella Target, snapshot cambiato a metà batch, 429 a metà batch (ripresa idempotente).
- **Fatto quando**: tutte le permutazioni sono verdi e un secondo apply non produce duplicati (idempotenza).

### M4 — Pipeline 2: audio effimero, Essentia e CLAP
- Spike iniziale (massimo 1 ora): verificare le wheel `essentia-tensorflow` e CLAP (`laion-clap` o `msclap`, con il modello music) su Python 3.12 nell'immagine. Se le wheel mancano, usare un'immagine worker dedicata o ONNX. Annotare l'esito in DECISIONS.
- `audio/streamer.py`: ricerca `ytsearch` con "artista – titolo" (ISRC se disponibile) e verifica del match (durata ±7 s, similarità del titolo, esclusione di cover, live e remix non richiesti). Poi `yt-dlp -o -` → `ffmpeg` → PCM float32 mono 16 kHz in memoria: tre finestre da 30 s (20/50/75%), nessun file. Se `ffmpeg` richiede seek, usare `--download-sections` verso stdout. Timeout 90 s; massimo 1 traccia ogni 10 s (throttle per YouTube).
- Tier 1 Essentia: BPM, key/scale/Camelot, LUFS e LRA, danceability, voice/instrumental, generi Discogs EffNet (top 5), mood. Tier 2 CLAP: embedding a 512 dimensioni + tag zero-shot sul vocabolario (tag delle Target + tassonomia CONTEXT §5), salvati sopra la soglia.
- Worker in coda (`audio_analysis_runs`): priorità alle tracce Intake, retry con backoff, stato `unmatched` quando yt-dlp non trova un match affidabile. In quel caso il matching ripiega su artista, genere e storico.
- Benchmark: secondi per traccia e RSS di picco, in `docs/eval/audio-benchmark.md`. Gli output reali vanno in `docs/samples/models/` per completare M2.
- **Fatto quando**: test zero-storage verde (fixture generate da `generate_demo_audio.py` con yt-dlp mockato); click track a 128 BPM stimata 128 ± 1; seno a 440 Hz in A; RSS del worker < 2 GB.

### M5 — Matching e proposte
- Profili Target (D023): centroide CLAP, istogramma BPM (p10–p90), distribuzione Camelot, frequenza di tag e generi, artisti ricorrenti. Override manuale facoltativo.
- Punteggio: combinazione pesata di similarità coseno al centroide, compatibilità BPM e chiave, overlap di tag e artisti, storico delle decisioni (approvazioni e rifiuti precedenti). Pesi calibrati sulla valutazione, motivazioni leggibili (`match_reasons`), confidenza 0–100.
- Generazione delle proposte dopo ogni sync o analisi; niente duplicati per coppie (traccia, Target) già rifiutate.
- Valutazione leave-one-out con report; gate in DoD §5.6. Rivalutare MERT e PENN solo se il gate fallisce (D021).
- **Fatto quando**: gate di valutazione superato e report salvato.

### M6 — Frontend: DB Browser e Curation Board
- Design brief (Impeccable/Taste) in `docs/ui/brief.md`: palette scura, tipografia ad alto contrasto, densità da strumento di lavoro. Due direzioni prototipate, scelta motivata (D025).
- Curation Board: Intake a sinistra con badge dei brani in attesa; al centro la traccia con tag e confidenza, BPM, Camelot e i motivi; a destra le Target con indicatori di coerenza. Tastiera: `1`–`9` Target, `Spazio` embed Spotify, `Invio` approva, `X` rifiuta, `↑/↓` naviga, `U` annulla. Applicazione in batch con riepilogo prima di scrivere.
- DB Browser: tabella virtualizzata con filtri per BPM, Camelot, tag, ruolo e stato di analisi; dettaglio traccia con feature e "simili" (k-NN CLAP).
- Impostazioni: ruoli playlist, `remove_after_move`, vocabolario dei tag, stato di sync e worker.
- Playwright: flussi di triage e apply sul fake; screenshot 1440/390; stati vuoto, errore e caricamento.
- **Fatto quando**: e2e verdi, nessun errore in console, screenshot salvati.

### M7 — Hardening e go-live
- Scheduler in-process (sync ogni 30 minuti, worker continuo, backup giornaliero alle 04:00) con lock per evitare sovrapposizioni.
- CSRF sugli endpoint che modificano dati, cookie `Secure`/`HttpOnly`/`SameSite=Lax`, rifiuto di richieste con `Host` diverso dai nomi tailnet.
- Log strutturati su stdout; `/api/health` con stato di DB, token, ultimo sync e coda di analisi.
- Backup e test di restore. Aggiornamento di README, DEPLOYMENT e `.env.example`.
- Verifica finale di tutta la DoD §5, con l'output dei comandi in `docs/eval/go-live-YYYY-MM-DD.md`.

### Dopo la v1 (fuori dal goal)
MERT e PENN (se D021 li sblocca), riordino delle playlist, testi e lyrics come
feature, co-design UI a 4 mani, cluster MERT per suggerire nuove playlist.

## 8. Regole per l'esecuzione autonoma

- Lavorare sul branch `prod/v1`, con commit atomici e messaggi convenzionali. Push solo su `prod/v1` del repo `cookkie03/spotify-curator`, mai force push, mai push diretto su `main`. Il merge su `main` lo fa l'utente.
- Mai scrivere su Spotify durante lo sviluppo, salvo nei test contro il fake. L'unica scrittura reale ammessa è l'apply di proposte approvate dall'utente in UI.
- Non leggere né riusare token o `.env` di `syncer`; non toccare altri container o servizi Tailscale sull'host oltre a `svc:curator` o alla porta 8790.
- Nessun file audio su disco, nemmeno temporaneo fuori dalla RAM. In caso di dubbio, il test zero-storage decide.
- Delegazione: questo repo è autorizzato per il modello free solo per esplorazione in sola lettura (vedi CLAUDE.md globale); mai segreti nei prompt delegati. Verifiche finali e decisioni architetturali restano al modello principale.
- Se una milestone è bloccata da H1 o H2, passare alla successiva indipendente invece di fermarsi.
- Dopo ogni milestone: `graphify update .` e aggiornare la sezione "Stato" del README.

## 9. Prompt per `/goal`

```text
/goal Porta Spotify Curator in produzione seguendo docs/PRODUCTION_PLAN.md (milestone M0→M7) e le decisioni D001–D026 in docs/DECISIONS.md. Il goal è completo solo quando ogni punto della DoD in §5 è verificato con comandi reali e l'output è salvato in docs/eval/go-live-<data>.md. Regole: §8 del piano (branch prod/v1, commit atomici, push solo su prod/v1, nessuna scrittura reale su Spotify, nessun file audio su disco, non toccare syncer né altri servizi). Gli unici passi umani sono H1/H2/H3 (§6): quando servono, avvisami con una notifica e prosegui sulle milestone indipendenti usando il fake Spotify, senza fermarti. Se un'ipotesi del piano si rivela falsa (wheel mancanti, Serve service non disponibile, gate di valutazione non raggiunto), applica il fallback previsto, registra una nuova ADR e continua.
```
