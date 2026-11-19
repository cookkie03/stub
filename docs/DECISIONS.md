# Decisioni di Architettura e Design (ADR)

## D001 — Il playlist manager viene prima del Composer
Il generatore estemporaneo di playlist e' fuori dal perimetro iniziale. Il valore principale e' tenere ordinata una libreria musicale che cresce continuamente nel tempo.

## D002 — Tassonomia libera, con preset modificabili
Le categorie iniziali sono suggerimenti. L'utente puo' creare, rinominare, abilitare e disabilitare tag e playlist di destinazione tramite l'interfaccia.

## D003 — Python nativo con chiamate dirette, non runtime Hermes
L'app usa un client Python proprio con le API ufficiali Spotify 2026 e conserva autonomamente le credenziali OAuth, evitando dipendenze da runtime esterni.

## D004 — Revisione prima della scrittura su Spotify
La classificazione genera proposte. Il servizio che modifica Spotify riceve solo proposte esplicitamente approvate dall'utente, garantendo un audit trail completo.

## D005 — Audio come estensione a Zero-Storage
Qualunque elaborazione audio avviene tramite streaming effimero in memoria, senza acquisizione o memorizzazione persistente di registrazioni musicali protette da copyright.

## D006 — Accesso privato su Tailscale
Sia in sviluppo che in produzione con Docker, l'app e' accessibile esclusivamente tramite l'interfaccia di rete privata Tailscale. Nessuna porta e' esposta su interfacce pubbliche.

## D007 — Identita' tramite Spotify OAuth
Non esistono credenziali separate per l'applicazione. L'identita' coincide con il profilo Spotify autorizzato.

## D008 — Documentazione interna e specifiche strutturate
L'architettura, le decisioni e le specifiche precedono il codice e sono versionate nella cartella `docs/` e tracciate con gli agent skills.

## D009 — Autenticazione Spotify PKCE Unificata con Headless Manual Paste (da `syncer`)
- **Contesto**: In ambienti headless, server remoti o container Docker su Tailscale, l'intercettazione automatica del callback via browser locale puo' risultare complessa o inaccessibile.
- **Decisione**: Adottare il pattern implementato in `cookkie03/syncer` (`spotify-backup/auth_helper.py`):
  1. OAuth 2.0 PKCE puro (`code_verifier` a 128 char + SHA256 base64url `code_challenge`), senza `CLIENT_SECRET`.
  2. Duplice modalita': flusso web automatico (`/auth/login`) e flusso headless a due passi in cui l'utente visita il link di autorizzazione e incolla l'URL di redirect nel terminale o nella UI.
  3. Token cache persistente con permessi `0600` e auto-refresh trasparente.

## D010 — Pipeline 1: Sincronizzazione Bidirezionale con Riconciliazione a 3 Vie (3-Way Merge)
- **Contesto**: Sia l'app mobile Spotify che la dashboard di Curator possono modificare playlist, item e ordinamento contemporaneamente nello stesso intervallo di tempo.
- **Decisione**: Implementare un motore di sincronizzazione bidirezionale basato su:
  1. Snapshot base comune memorizzato in SQLite (`last_synced_snapshot_id`).
  2. Rilevamento modifiche remote tramite `snapshot_id` e modifiche locali tramite tabella outbox `pending_mutations`.
  3. Algoritmo di risoluzione dei conflitti non distruttivo (LWW-Element-Set): unione delle nuove aggiunte da entrambi i lati; le cancellazioni locali hanno precedenza sulle tracce pregresse ma non su quelle appena aggiunte da Spotify; registrazione puntuale di ogni conflitto in `sync_conflicts_log`.

## D011 — Pipeline 2: Audio Streaming Effimero via yt-dlp con "Zero Disk Storage"
- **Contesto**: Conservare file musicali su disco comporta saturazione di storage (centinaia di GB) e implicazioni legali/copyright.
- **Decisione**: Streaming audio effimero a ciclo chiuso:
  1. `yt-dlp` risolve l'audio della traccia e lo invia direttamente sullo `stdout` (`-o -`).
  2. `ffmpeg` riceve lo stream in memoria tramite pipe e decodifica solo finestre strategiche (3 segmenti da 30s) in buffer RAM / `/dev/shm`.
  3. I modelli estraggono feature, tag ed embeddings direttamente dal buffer in RAM.
  4. Il buffer viene distrutto immediatamente nel blocco `try...finally`. Nessun file `.mp3`, `.wav` o `.m4a` rimane memorizzato sul disco.

## D012 — Classificazione Audio Multi-Modello (Essentia, CLAP Zero-Shot, MERT, PENN)
- **Contesto**: Un solo modello non copre contemporaneamente la precisione ritmica, l'armonia, la classificazione aperta per mood/sensazioni e l'analisi vocale.
- **Decisione**: Architettura multi-modello a livelli (*tiered execution*):
  1. *Tier 1 (Essentia Core)*: Estrazione ultra-rapida su CPU di BPM, Camelot Key (es. 8A), LUFS e dinamica.
  2. *Tier 2 (CLAP LAION/MS)*: Zero-shot audio tagging mediante calcolo della *cosine similarity* tra l'audio embedding e prompt testuali liberi di genere/mood/sensazione.
  3. *Tier 3 (MERT)*: Embeddings musicali densi (768d) per similarity search k-NN e clustering automatico di libreria.
  4. *Tier 4 (PENN)*: Analisi neurale ad alta frequenza del pitch ($f_0$) e stima del rapporto vocale/strumentale.

## D013 — Modello Asimmetrico Playlist: Target ("Da tenere") vs Intake ("Da riorganizzare")
- **Contesto**: Le playlist personali hanno scopi diversi: alcune sono collezioni definitive tematiche, altre sono raccoglitori temporanei (Release Radar, Discover Weekly, Inbox).
- **Decisione**: Classificare esplicitamente ogni playlist nel database con il campo `role`:
  1. `target`: Playlist di destinazione stabili, provviste di profilo di tag e parametri attesi.
  2. `intake`: Playlist temporanee di cattura brani; le loro tracce vengono analizzate e proposte per lo smistamento nelle Target.
  3. `archive`: Playlist dismesse o escluse dalla scansione attiva.
  Tassonomia dei tag ortogonale: Tecnici, Generi, Mood emotivo, Sensazione/Contesto d'uso.

## D014 — Schemi SQL in Bozza Evolutiva guidata dai Metadati Reali
- **Contesto**: Fissare colonne statiche prima di aver visto l'intera estensione dei payload remoti porta a continue migrazioni distruttive.
- **Decisione**: `docs/SCHEMA.md` resta in stato di **bozza architetturale (WIP)** finché non verranno campionati e documentati sul campo:
  1. Tutti i metadati disponibili da Spotify Web API;
  2. Tutti i metadati estratti da `yt-dlp` (inclusi testo brano/lyrics se presenti, descrizioni, capitoli e tag video);
  3. L'esatto dizionario di output della pipeline multi-modello (Essentia, CLAP, MERT, PENN).

## D015 — Qualità della UI/UX: Standard Impeccable & Taste (Co-Design a 4 Mani)
- **Contesto**: Un tool di curation musicale richiede un'esperienza visiva e tattile impeccabile; le interfacce generiche "AI-scaffolded" falliscono sul piano del piacere d'uso e dell'efficienza.
- **Decisione**: Per il frontend si applicano le skill e linee guida di **Taste** e **Impeccable**:
  1. Nessuna UI frettolosa o generica; design curato nei dettagli (spaziature, tipografia ad alto contrasto, feedback tattile, palette elegante scura coerente con l'ascolto musicale).
  2. Progettazione e iterazione del prodotto a 4 mani insieme all'utente prima dell'implementazione definitiva.
