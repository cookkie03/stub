# Architettura di Sistema — Spotify Curator

## Visione e Obiettivo
**Spotify Curator** è un sistema di catalogazione, arricchimento e curation continua per la libreria musicale Spotify personale.

Il sistema supera il paradigma del "playlist generator casuale": il suo nucleo è la **manutenzione continua dell'ordine della libreria**, combinando:
1. Sincronizzazione bidirezionale con Spotify (con gestione avanzata dei conflitti).
2. Pipeline di arricchimento acustico e semantico ad alta precisione tramite streaming audio effimero (`yt-dlp`) e classificazione multi-modello (Essentia, CLAP, MERT, PENN).
3. Dashboard web locale/privata (su rete Tailscale) per lo smistamento assistito da intelligenza artificiale: tracce provenienti da playlist temporanee (*Intake*) vengono ricollocate nelle playlist definitive (*Target*) attraverso una tassonomia ricca di tag tecnici, mood e sensazioni.

---

## 1. Topologia e Componenti

```text
                                  +---------------------------------------+
                                  |         Spotify Web API (2026)        |
                                  +---------------------------------------+
                                             ^                 |
                     (OAuth PKCE Token       |                 | (Playlists, Saved Tracks,
                      + Push Mutations)      |                 |  Snapshots, Items)
                                             v                 v
+------------------+             +---------------------------------------+
|  YouTube / Web   |             |            FASTAPI BACKEND            |
+------------------+             |                                       |
         | (yt-dlp stream)       |  +---------------------------------+  |
         v                       |  |   Spotify Auth & Token Manager  |  |
+------------------+             |  +---------------------------------+  |
|  RAM / shm Pipe  |             |  |   Bidirectional Sync Engine     |  |
| (Effimero, no HD)|             |  +---------------------------------+  |
+------------------+             |  |   Ephemeral yt-dlp Audio Pipe   |  |
         |                       |  +---------------------------------+  |
         v                       |  |   Multi-Model Audio Classifier  |  |
+------------------+             |  |   (Essentia / CLAP / MERT/ PENN)|  |
| Feature & Embed. |             |  +---------------------------------+  |
|    Extractor     |             |  |   Curation & Matching Engine    |  |
+------------------+             |  +---------------------------------+  |
         |                       +---------------------------------------+
         | (Tags, Features,                          |
         |  Vector Embeddings)                       v
         +---------------------------->  +-----------------------+
                                         |     SQLite Database   |
                                         |     (curator.db)      |
                                         +-----------------------+
                                                     ^
                                                     | (REST / SSE)
                                                     v
                                         +-----------------------+
                                         |    REACT DASHBOARD    |
                                         |  (Target vs Intake)   |
                                         +-----------------------+
```

---

## 2. Autenticazione Spotify (Pattern unificato da `syncer`)

Ispirandosi al modulo `auth_helper.py` e `backup.py` del progetto `cookkie03/syncer`, l'autenticazione adotta **OAuth 2.0 con PKCE (Proof Key for Code Exchange)** senza dipendere da `CLIENT_SECRET` (riservatezza lato client pura):

### Meccanismo Tecnico
1. **Generazione crittografica PKCE**:
   - `code_verifier`: stringa pseudocasuale sicura a 128 caratteri (`secrets.token_urlsafe(128)`).
   - `code_challenge`: SHA-256 del verifier codificato in `base64url` senza padding `=`.
   - `state`: token anti-CSRF random a 32 caratteri.
2. **Duplice Modalità di Flusso (Web Flow + Headless Manual Flow)**:
   - **Modalità Automatica (Web Browser)**: l'utente accede a `/auth/login` dalla web app su Tailscale, viene reindirizzato a Spotify, e Spotify richiama `/auth/callback` con `code` e `state`.
   - **Modalità Headless / Manual Paste (Terminal / CLI / Fallback UI)**: per installazioni su server headless senza browser locale o in assenza di tunnel HTTPS attivo, il backend o CLI genera l'URL di autorizzazione Spotify. L'utente apre il link su qualsiasi dispositivo (telefono, desktop), autorizza l'app, e copia l'URL di reindirizzamento finale (anche se il browser mostra "Impossibile connettersi"). Incollando tale URL o parametro `code` nel campo di input, il sistema estrae il codice ed effettua l'exchange del token.
3. **Persistenza e Permessi**:
   - Il token cache viene memorizzato nel database SQLite (`spotify_users`) e in un file token cache serializzato portabile con permessi restrittivi `0600`.
   - Campi memorizzati: `access_token`, `refresh_token`, `token_type`, `expires_in`, `expires_at`, `scopes`.
4. **Token Refresh Trasparente**:
   - Ad ogni chiamata alle API Spotify, un middleware/client wrapper verifica la scadenza: se `expires_at <= now() + 120s`, viene eseguita una richiesta `POST https://accounts.spotify.com/api/token` con `grant_type=refresh_token`, aggiornando atomicamente token e scadenza nel DB senza interrompere l'utente.

---

## 3. Pipeline 1: Sincronizzazione Bidirezionale Spotify <-> Database Locale

### Obiettivo
Permettere modifiche sia da Spotify (app desktop, smartphone) sia dalla dashboard di Curation locale, sincronizzando lo stato in entrambi i sensi senza perdita di dati e risolvendo i conflitti concorrenti.

### Monitoraggio Dati & Snapshot
Spotify traccia le playlist mediante:
- `snapshot_id`: stringa opaca alfanumerica aggiornata ad ogni mutazione remota.
- `added_at`: timestamp UTC di inserimento di ciascun brano.
- Lista ordinata di tracce (`items`).

Il database locale mantiene per ogni playlist:
- `last_synced_snapshot_id`: lo `snapshot_id` al momento dell'ultimo sync completato.
- `local_version`: contatore intero incrementato ad ogni mutazione locale.
- `local_updated_at`: timestamp UTC dell'ultima modifica locale.
- `pending_mutations`: tabella outbox che registra le azioni locali pendenti (`ADD_TRACK`, `REMOVE_TRACK`, `REORDER_TRACK`, `UPDATE_METADATA`).

### Algoritmo di Riconciliazione a 3 Vie (3-Way Merge)
A ogni ciclo di sincronizzazione (avviato manualmente o da cron):

```text
[Base Snapshot (DB)] <------- Confronto -------> [Current Remote (Spotify)]
         ^                                                  ^
         |                                                  |
     Confronto                                        Risoluzione
         |                                                  |
         v                                                  v
[Local Working Copy (DB)] <--- Merge / LWW-Set ------> [Stato Unificato]
```

1. **Rilevamento Modifiche**:
   - **Spotify è cambiato?** `remote_snapshot_id != last_synced_snapshot_id`.
   - **Il DB locale è cambiato?** Presenza di record in `pending_mutations` o `local_version > last_synced_version`.

2. **Scenari di Risoluzione**:
   - **Caso A (Solo modifiche remote)**: `remote_snapshot_id` diverso, zero mutazioni locali pendenti.
     * Azione: Fast-forward. Il DB locale aggiorna la composizione della playlist, acquisisce nuove tracce e aggiorna `last_synced_snapshot_id`.
   - **Caso B (Solo modifiche locali)**: `remote_snapshot_id == last_synced_snapshot_id`, mutazioni pendenti presenti.
     * Azione: Push. Le modifiche locali vengono inviate a Spotify (`POST /playlists/{id}/items` per aggiunte, `DELETE /playlists/{id}/items` per rimozioni). Spotify restituisce il nuovo `snapshot_id`, salvato nel DB.
   - **Caso C (Modifiche concorrenti su entrambi i lati nello stesso ciclo)**:
     * **Insieme delle tracce (Set Membership)**: si applica un algoritmo **LWW-Element-Set / 3-Way Set Reconciliation**:
       - *Nuove tracce aggiunte su Spotify*: vengono importate nel DB locale (non vengono cancellate).
       - *Nuove tracce aggiunte localmente*: vengono inserite su Spotify.
       - *Tracce rimosse localmente*: la rimozione locale prevale se l'aggiunta su Spotify era precedente all'ultimo sync base; se invece la traccia è stata aggiunta su Spotify *durante* l'intervallo corrente (`added_at > last_sync_time`), viene preservata per evitare cancellazioni involontarie.
     * **Ordinamento (Track Ordering)**: se l'ordine è mutato sia in remoto che in locale, le nuove aggiunte vengono accodate mantenendo l'ordine relativo; l'evento di conflitto di riordino viene salvato in `sync_conflicts_log`.
     * **Audit Trail**: ogni conflitto risolto viene registrato con payload dettagliato in `sync_conflicts_log`.

---

## 4. Pipeline 2: Metadati Estesi, Audio Effimero yt-dlp & Classificazione Multi-Modello

### Requisito Fondamentale: Zero Storage Audio su Disco
Non viene salvato alcun file audio su disco a lungo termine. L'audio viene trattato unicamente come flusso effimero di calcolo:
1. `yt-dlp` individua e trasmette lo stream audio tramite standard output (`-o -`).
2. Lo stream viene convogliato direttamente via pipe in-memory o memorizzato transitoriamente su un tmpfs in RAM (`/dev/shm` su Linux / ramfs temporaneo) con rimozione garantita nel blocco `try...finally`.
3. Il buffer PCM viene normalizzato (16kHz / 22.05kHz mono float32) e passato ai modelli di inferenza.
4. I vettori di feature, gli embeddings e i tag classificati vengono persistiti nel database SQLite.
5. Il buffer audio viene deallocato istantaneamente.

### Architettura Multi-Modello di Analisi Audio
La suite di classificazione impiega un approccio layered:

1. **Essentia & Essentia-TensorFlow**:
   - Estrazione di attributi acustici e fisici standardizzati: BPM preciso, chiave e scala musicale (Camelot Wheel / Circle of Fifths), Loudness integrata (LUFS EBU R128), danceability, energy, acousticness, valence.
   - Modelli pre-addestrati (*discogs-effnet*, *music_genre*, *mood_happy*, *mood_sad*, *mood_party*, *mood_relaxed*, *mood_aggressive*).
2. **CLAP (Contrastive Language-Audio Pretraining / LAION)**:
   - Modello di embedding multimodale testo-audio.
   - Consente il **Zero-Shot Audio Tagging**: proietta l'audio nello stesso spazio vettoriale delle descrizioni testuali.
   - Permette di interrogare la traccia con tag arbitrari e stilistici ("golden era progressive house 2014", "dark industrial techno", "dreamy sunset chillout") calcolando la *cosine similarity* tra l'embedding audio e i tag testuali.
3. **MERT (Music Understanding and Representation with Transformers)**:
   - Modello acustico autoregressivo/transformer pre-addestrato specificamente su musica.
   - Fornisce un embedding denso (768 o 1024 dimensioni) che cattura relazioni timbriche, armoniche e strutturali ad alto livello, ideale per clustering e similarity search tra brani.
4. **PENN (Pitch Estimating Neural Networks)**:
   - Rete neurale ad alta risoluzione per la stima accurata del pitch ($f_0$) e della periodicità.
   - Utilizzata per estrarre il profilo melodico/vocale del brano (presenza voce, tessitura, vocal range, stabilità melodica).

*(I dettagli tecnici, i benchmark e la strategia di adozione ex-ante sono approfonditi in `docs/AUDIO_MODELS_STUDY.md`)*.

---

## 5. Frontend & Curation Engine: Target vs Intake

### Filosofia del Curation Workflow
Una libreria non si ordina guardando una lista piatta di brani; si ordina avendo chiare le **destinazioni**.

### Classificazione Asimmetrica delle Playlist
Il sistema introduce il concetto esplicito di ruolo per ogni playlist:
- **Playlist TARGET ("Da tenere / Destinazioni")**:
  - Sono le playlist ufficiali e curate della libreria personale (es. *mākę mɜ fēəl*, *mainstage 2.0*, *groove club*, *slow burn*, *golden hour*).
  - Ciascuna possiede un profilo semantico e una tassonomia di tag attesi (con pesi e soglie di confidenza).
- **Playlist INTAKE ("Da riorganizzare / Temporanee / Da scartare")**:
  - Playlist di ingestione: *Brani piaciuti* (Liked Songs), *Release Radar*, *Discover Weekly*, playlist salvate da terzi o cartelle "Inbox".
  - Le tracce presenti in queste playlist sono candidate allo smistamento verso le playlist Target.
  - Una volta che le tracce sono state smistate e applicate, l'utente può decidere se svuotare o archiviare la playlist di Intake.

### Tassonomia dei Tag Multidimensionale
I tag associati a tracce e playlist sono organizzati per categorie ortogonali:
1. **Tecnici**: BPM (`126-128`), Tonalità (`8A / A minor`), Densità armonica, Livello vocale (Strumentale vs Vocale).
2. **Genere & Sub-genere**: `melodic-techno`, `tech-house`, `progressive-house-golden-era`, `afro-house`, `synthwave`.
3. **Mood & Atmosfera**: `euphoric`, `dark`, `hypnotic`, `melancholic`, `uplifting`, `driving`.
4. **Contesto & Sensazione**: `peak-time-festival`, `sunset-session`, `night-drive`, `deep-focus`, `afterhours`.

### Interfaccia Utente (SPA React)
- **Vista DB Browser**: esplorazione tabellare/a griglia di tutte le tracce sincronizzate, con filtri istantanei per tag, range BPM, tonalità, presenza di classificazione.
- **Curation Board**:
  - Colonna sinistra: Selettore Playlist Intake con badge di tracce pendenti.
  - Centro: Coda di brani da smistare con preview audio istantanea, tag rilevati dai modelli con score di confidenza percentuale e suggerimento della playlist Target raccomandata.
  - Scorciatoie da tastiera per triage rapido (`1`-`5` per assegnare Target, `Spazio` per preview, `Invio` per approvare, `X` per scartare/archiviare).
  - Colonna destra: Playlist Target attive con contatore brani e indicatori di coerenza di genere/mood.
