# Studio Ex-Ante: Classificazione Audio Multi-Modello & Pipeline Effimera

Documento di ricerca, analisi comparativa e progettazione architetturale per la **Pipeline 2** di **Spotify Curator**: arricchimento acustico e semantico senza memorizzazione dei file audio su disco.

---

## 1. Il Paradigma "Zero Storage" (Streaming Audio Effimero)

### 1.1 Perché "Zero Storage"?
La memorizzazione locale di file musicali presenta svantaggi critici:
- **Consumo disco**: 10.000 brani in formato compresso (MP3/AAC a 320 kbps) richiederebbero oltre 100 GB; in formato WAV/FLAC non compresso, oltre 500 GB.
- **Copyright e privacy**: scaricare e trattenere copie permanenti di file musicali da piattaforme terze solleva problematiche legali e normative.
- **Manutenibilità**: la gestione del ciclo di vita dei file (pulizia, ridondanza, corruzione del filesystem) introduce complessità non necessaria.

### 1.2 Architettura della Pipeline Effimera (`yt-dlp` -> RAM -> Modelli -> Scarto)
La traccia audio non tocca mai lo storage permanente (SSD/HDD):
1. **Risoluzione URL**: tramite metadati Spotify (`ISRC`, artista, titolo, durata), `yt-dlp` individua la corrispondenza più affidabile su YouTube Music o YouTube.
2. **Streaming in Pipe UNIX**: `yt-dlp` invia il flusso audio compresso sullo `stdout` (`-o -`).
3. **Decodifica in Memoria (FFmpeg)**: un processo `ffmpeg` riceve lo stream via pipe e decodifica l'audio in raw PCM (16-bit o float32, mono, ricampionato a 16.000 Hz o 22.050 Hz, sample rate standard per i modelli deep learning).
4. **Segmentazione Ottimizzata (Smart Windowing)**: per evitare di processare 5-8 minuti di brano, la pipe estrae **3 segmenti di 30 secondi**:
   - Intro/costruzione (a ~20% della durata);
   - Drop/climax centrale (a ~50% della durata o nel punto di massima intensità RMS);
   - Sviluppo finale (a ~75% della durata).
5. **In-Memory Buffer / shm**: i dati risiedono unicamente in un buffer NumPy o transitoriamente su un ramdisk POSIX (`/dev/shm` o `tempfile.TemporaryDirectory` con cleanup garantito in blocco `try...finally`).
6. **Estrazione Feature & Distruzione**: non appena i modelli hanno generato le feature scalari, i tag di classificazione e gli embeddings vettoriali, la memoria viene immediatamente deallocata.

```text
[Spotify Track Metadata] -> [yt-dlp (URL resolver)]
                                     |
                                     v (Stream pipe: -o -)
                            [ffmpeg (RAM Decoder)]
                                     |
                                     v (Buffer float32 @ 16kHz mono)
                     +---------------+---------------+
                     |                               |
                     v                               v
             [Essentia Core]                 [Deep Audio Models]
        (BPM, Key, LUFS, Energy)            (CLAP / MERT / PENN)
                     |                               |
                     +---------------+---------------+
                                     |
                       (Feature, Tags & Embeddings)
                                     v
                        [SQLite Database (curator.db)]
                                     |
                      (Distruzione immediata del buffer)
```

---

## 2. Studio Comparativo dei Modelli e Algoritmi di Classificazione

Per identificare il maggior numero di tag rilevanti per la curation (tecnici, mood, genere, sensazioni), sono stati analizzati i seguenti sistemi:

### 2.1 Essentia & Essentia-TensorFlow (MTG Barcelona)
- **Ruolo**: Spina dorsale deterministica per feature acustiche e classificazione standard.
- **Caratteristiche**: Libreria C++ con binding Python altamente ottimizzata per CPU.
- **Metriche estratte**:
  - `BPM & Beat Position`: Algoritmo `RhythmExtractor2013` (stima accurata di tempo e confidenza ritmica).
  - `Key & Scale`: `KeyExtractor` con notazione standard e Camelot Wheel (es. *8A / A minor*), essenziale per il mixing armonico.
  - `Loudness EBU R128`: Loudness integrata in LUFS e Loudness Range (LRA), indicatore di compressione dinamica.
  - `Spectral Energy & Danceability`: Calcolo di danceability, acousticness, valence, e distribuzione frequenziale.
- **Modelli Pre-Addestrati (TensorFlow / ONNX)**:
  - *discogs-effnet*: oltre 400 tag di generi e stili musicali da Discogs.
  - *mood_happy, mood_sad, mood_relaxed, mood_aggressive, mood_party*: probabilità per ciascuna dimensione affettiva.
  - *danceability & voice_instrumental*: classificazione binaria robusta.
- **Valutazione di Idoneità**: **Indispensabile (Tier 1)**. Bassissimo consumo di CPU, esecuzione sub-secondo per traccia, zero dipendenze da GPU.

### 2.2 CLAP (Contrastive Language-Audio Pretraining — LAION / Microsoft)
- **Ruolo**: Zero-Shot Semantic Audio Tagging (il modello chiave per tag arbitrari, mood e sensazioni).
- **Come funziona**: Architettura dual-encoder addestrata con loss contrastiva. Mappa l'audio e il linguaggio naturale in un unico spazio di embedding vettoriale a 512 dimensioni.
- **Perché è rivoluzionario per Spotify Curator**:
  - Non richiede di addestrare una rete per ogni nuovo tag.
  - Permette di interrogare il brano con stringhe testuali descrittive arbitrarie, ad esempio:
    - *"melodic techno with dark emotional synth lead"*
    - *"2014 golden era progressive house festival anthem"*
    - *"warm ambient sunset chillout with organic percussion"*
    - *"peak-time club bass house groove"*
  - Calcola la *cosine similarity* tra l'embedding audio della traccia e l'embedding testuale dei tag definiti nelle playlist Target.
- **Valutazione di Idoneità**: **Cardine (Tier 2)**. Consente di definire liberamente qualunque tag di sensazione o contesto nella web app e calcolare istantaneamente l'affinità con la traccia.

### 2.3 MERT (Music Understanding and Representation with Transformers)
- **Ruolo**: Embeddings acustici densi per clustering e similarità musicale profonda.
- **Caratteristiche**: Modello acustico autoregressivo e masked-language transformer (da 95M a 330M parametri) addestrato su milioni di tracce musicali.
- **Output**: Vettore di embedding da 768 o 1024 dimensioni per traccia.
- **Applicazione in Curator**:
  - Consente la ricerca dei brani più simili per vicinanza vettoriale (*k-NN* tramite Euclidean o Cosine distance).
  - Rileva cluster naturali di brani nella libreria personale per proporre nuove playlist o raggruppamenti coerenti.
- **Valutazione di Idoneità**: **Complementare (Tier 3)**. Ideale per la feature di "Trova brani simili per timbro e struttura".

### 2.4 PENN (Pitch Estimating Neural Networks)
- **Ruolo**: Stima neurale del pitch ($f_0$) e analisi vocale ad altissima risoluzione.
- **Caratteristiche**: Rete neurale specializzata nella rilevazione della frequenza fondamentale temporale e della periodicità armonica (voicing).
- **Applicazione in Curator**:
  - Distinzione netta tra brani puramente strumentali, brani con campionamenti vocali sporadici (vocal chops) e brani con linea vocale dominante/cantato continuo.
  - Identificazione del profilo di registro vocale (tessitura melodica) e stabilità dell'intonazione.
- **Valutazione di Idoneità**: **Specializzato (Tier 4)**. Da eseguire in combinazione con l'analisi vocale per arricchire i tag di tipo `vocal-heavy`, `instrumental-drop`, `melodic-lead`.

### 2.5 MusicNN / Musly
- **Ruolo**: Auto-tagging rapido e leggero per architetture a basso consumo di risorse.
- **Applicazione**: Ottimo fallback quando le risorse computazionali su un container Debian sono vincolate a 1 core CPU e 1 GB RAM.

---

## 3. Matrice Comparativa dei Modelli

| Modello | Specializzazione Primaria | Tipo di Output | Consumo RAM | Tempo Inferenza (CPU, 30s) | Ruolo nel Sistema |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Essentia Core** | BPM, Chiave musicale, LUFS, Dinamica | Valori numerici / categorici | < 50 MB | ~0.1 - 0.3 s | **Base imprescindibile (Tier 1)** |
| **Essentia TF (EffNet)** | Generi musicali, Mood standard | Probabilità per 400+ tag | ~200 MB | ~0.5 - 1.0 s | **Tagging standard (Tier 1)** |
| **CLAP (LAION/MS)** | Tagging zero-shot da prompt libero | Similarity score su testo / Vettore 512d | ~400 MB | ~1.5 - 3.0 s | **Tagging semantico & mood (Tier 2)** |
| **MERT (v1-95M)** | Rappresentazione e affinità musicale | Vettore embedding 768d | ~600 MB | ~2.0 - 4.0 s | **Clustering & similarità (Tier 3)** |
| **PENN** | Pitch $f_0$, Voicing, Melodia vocale | Curva $f_0$, presenza vocale | ~150 MB | ~0.8 - 1.5 s | **Analisi vocale / melodica (Tier 4)** |

---

## 4. Architettura di Estrazione Multilivello (Tiered Execution)

Per garantire reattività dell'interfaccia e scalabilità dell'elaborazione in background:

1. **Livello 1 — Analisi Immediata (Essentia Core + EffNet)**:
   - Durata: < 1.5 secondi per traccia.
   - Fornisce subito BPM, Camelot Key, Loudness, Energy e i macro-generi.
   - Rende la traccia immediatamente ordinabile e filtrabile nel database.
2. **Livello 2 — Classificazione Semantica (CLAP Zero-Shot)**:
   - Viene calcolata la similarità dell'audio con i tag specifici definiti nelle playlist Target dell'utente (es. `festival-mainstage`, `groove-club`, `slow-burn`, `sunset-vibes`, `dark-hypnotic`).
   - I tag che superano la soglia di confidenza (es. > 0.65) vengono salvati nella tabella `track_tags`.
3. **Livello 3 — Embedding Globale (MERT / CLAP Audio Vector)**:
   - Generazione dell'embedding compresso memorizzato come BLOB SQLite per abilitare il motore di raccomandazione interno e similarity search.
4. **Livello 4 — Profilo Vocale/Melodico (PENN, su richiesta o per tracce con voce rilevata)**:
   - Rilevazione accurata della linea melodica e quantificazione della componente vocale.

---

## 5. Schema di Persistenza delle Feature (Zero Audio Files)

Nel database locale SQLite vengono persistiti unicamente:
- **`track_audio_features`**: `bpm` (float), `musical_key` (text, es. 'Am'), `camelot` (text, es. '8A'), `loudness_lufs` (float), `energy` (float), `danceability` (float), `valence` (float), `acousticness` (float), `vocal_ratio` (float).
- **`track_tags`**: associazione `(track_id, tag_name, category, confidence, source)`.
- **`track_audio_embeddings`**: `(track_id, model_name, embedding_dim, embedding_blob)`.

Nessun file `.mp3`, `.wav` o `.m4a` rimane sul filesystem al termine dell'operazione.

---

## 6. Piano di Implementazione Graduale

1. **Fase 2.1 — Ingestion Stream yt-dlp**:
   - Creazione del modulo Python `audio_streamer.py` con piping diretto `yt-dlp` -> `ffmpeg` in memoria.
   - Benchmark di tempo di acquisizione e consumo di RAM.
2. **Fase 2.2 — Modulo Essentia Core**:
   - Integrazione di BPM, Camelot Key, LUFS ed Energy extraction.
   - Memorizzazione in `track_audio_features`.
3. **Fase 2.3 — Zero-Shot CLAP Tagging**:
   - Implementazione dell'interfaccia di scoring CLAP con modelli quantizzati ONNX per inferenza CPU ultra-veloce.
   - Matching automatico contro i tag delle playlist Target configurate.
4. **Fase 2.4 — Integrazione MERT & PENN**:
   - Calcolo embeddings densi per clustering e arricchimento vocale specialistico.
