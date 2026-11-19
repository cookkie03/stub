# Roadmap Interna di Sviluppo — Spotify Curator

## Fase 1 — Fondamenta & Autenticazione Unificata
- [x] Schema SQLite iniziale e sessioni locali.
- [x] Studio architetturale dell'autenticazione PKCE da `cookkie03/syncer`.
- [ ] Implementazione del flusso a due passi (CLI / Headless Manual Paste) per ambienti server/Docker.
- [ ] Migrazione del database al nuovo schema relazionale unificato (`docs/SCHEMA.md`).
- [ ] Auto-refresh trasparente dei token prima della scadenza a 120s.

## Fase 2 — Pipeline 1: Sync Bidirezionale & Riconciliazione Conflitti
- [ ] Ingestion incrementale dello stato remoto Spotify tramite `snapshot_id`.
- [ ] Tabella outbox locale `pending_mutations` per modifiche locali disconnesse.
- [ ] Motore di riconciliazione a 3 vie (3-Way Merge) per playlist, tracce e ordinamento.
- [ ] Risoluzione dei conflitti concorrenti non distruttiva e scrittura su `sync_conflicts_log`.
- [ ] Test di integrazione su scenari di concorrenza locale/remota.

## Fase 3 — Pipeline 2: Audio Effimero Zero-Storage & Multi-Modello
- [ ] Modulo `audio_streamer.py`: streaming da `yt-dlp` a pipe in-memory `ffmpeg` su `/dev/shm` senza persistenza su disco.
- [ ] Tier 1 (Essentia Core): Estrazione deterministica di BPM, Chiave Camelot (es. 8A), LUFS e dinamica in `track_audio_features`.
- [ ] Tier 2 (CLAP Zero-Shot): Interrogazione semantica audio-testo per generazione dinamica di tag di mood, genere e sensazioni in `track_tags`.
- [ ] Tier 3 (MERT): Generazione di embeddings densi a 768d in `track_embeddings` per similarità tra brani.
- [ ] Tier 4 (PENN): Stima neurale del pitch ($f_0$) e quantificazione del rapporto vocale/strumentale.
- [ ] Benchmark di prestazioni, tempo di elaborazione per brano e consumo di memoria RAM.

## Fase 4 — Pipeline 3: Frontend DB Browser & Curation Board
- [ ] Ruoli playlist: categorizzazione esplicita in `target` ("da tenere") e `intake` ("da riorganizzare").
- [ ] Configurazione dei profili di tag e range di BPM/tonalità per ciascuna playlist Target.
- [ ] Motore di matching e generazione automatica delle Proposte di smistamento con confidence score e match reasons.
- [ ] DB Browser: esplorazione a griglia/tabella della libreria con filtri multifattoriali (BPM, Camelot, tag, audio features).
- [ ] Curation Board rapida con preview audio da stream effimero e scorciatoie da tastiera (`1`-`5`, `Spazio`, `Invio`).
- [ ] Applicazione atomica a Spotify delle sole decisioni approvate.
