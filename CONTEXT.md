# Context & Ubiquitous Language — Spotify Curator

## Visione del Dominio
Spotify Curator è un assistente personale per l'organizzazione continua della libreria musicale Spotify. Il sistema categorizza, analizza ed effettua il triage intelligente delle tracce presenti in playlist temporanee per smistarle nelle playlist definitive tramite metadati acustici e semantici estratti via intelligenza artificiale.

---

## Glossario dei Termini (Ubiquitous Language)

### 1. Playlist
- **Target Playlist ("Playlist di Destinazione / Da tenere")**: Playlist principale, curata e permanente dell'utente (es. *mīdnįght røōm*, *garage club*, *slow tide*). Ciascuna possiede un profilo di tag, vincoli armonici o di BPM attesi.
- **Intake Playlist ("Playlist di Ingestione / Temporanea / Da riorganizzare")**: Playlist sorgente transitoria (es. *Brani piaciuti / Liked Songs*, *Release Radar*, *Discover Weekly*, cartelle "Inbox"). Le sue tracce sono destinate a essere smistate nelle playlist Target e poi archiviate.
- **Archived Playlist**: Playlist dismessa o non più sincronizzata attivamente.

### 2. Tracce e Curation
- **Track**: Entità musicale tracciata tramite ID Spotify, ISRC, titolo, artisti e durata.
- **Proposal (Proposta)**: Suggerimento generato dal motore di matching che raccomanda la ricollocazione di una traccia da una playlist Intake a una specifica playlist Target, con un punteggio di confidenza (0-100%) e una spiegazione dei motivi di corrispondenza (*match reasons*).
- **Approved Proposal**: Proposta validata esplicitamente dall'utente e pronta per essere inviata a Spotify.
- **Applied Proposal**: Proposta approvata che è stata materialmente scritta su Spotify tramite API.

### 3. Sincronizzazione e Conciliazione (Pipeline 1)
- **Snapshot ID**: Identificativo opaco e sequenziale fornito da Spotify che attesta lo stato immutabile di una specifica playlist remota.
- **Bidirectional Sync (Sync Bidirezionale)**: Processo che allinea le modifiche apportate su Spotify con quelle apportate nel DB locale.
- **3-Way Reconciliation**: Algoritmo che confronta lo snapshot base comune con lo stato corrente remoto e lo stato corrente locale per unire le modifiche senza sovrascriverle.
- **Conflict Ledger**: Registro degli eventi in cui sia Spotify che il DB locale hanno modificato la stessa entità nello stesso ciclo di sync.

### 4. Audio e Classificazione (Pipeline 2)
- **Zero-Storage Audio Pipeline**: Metodologia di elaborazione audio in streaming effimero: `yt-dlp` trasmette l'audio direttamente in memoria (pipe standard output a decoder RAM); le feature vengono estratte e il flusso audio viene deallocato senza salvare file su disco.
- **Acoustic Features (Feature Acustiche)**: Attributi deterministici estratti con Essentia (BPM, chiave Camelot, scala, LUFS loudness, danceability, energy, acousticness, valence).
- **Zero-Shot Audio Tagging**: Metodo di classificazione semantica abilitato da modelli multimodali (CLAP) che mappa testo e audio nello stesso spazio di embedding, consentendo l'assegnazione di tag testuali liberi basandosi sulla *cosine similarity*.
- **Vector Embedding**: Vettore numerico denso (512 o 768 dimensioni) generato da CLAP o MERT che rappresenta l'identità timbrica e armonica del brano per ricerche di similarità e clustering.
- **PENN Pitch / Voicing**: Misurazione neurale ad alta frequenza del pitch fondamentale ($f_0$) per quantificare la componente vocale e la melodia.

### 5. Tag
- **Technical Tag**: BPM, scala, chiave (`128bpm`, `8A-aminor`, `vocal-heavy`, `instrumental`).
- **Genre Tag**: Genere o sub-genere fine (`melodic-techno`, `bass-house`, `golden-era-edm-2014`, `synthwave`).
- **Mood Tag**: Stato d'animo o sensazione emotiva (`euphoric`, `dark`, `melancholic`, `uplifting`, `hypnotic`).
- **Context/Sensation Tag**: Momento d'uso o ambientazione (`sunset-session`, `peak-time-festival`, `night-drive`, `deep-focus`, `afterhours`).
