# Ex-Ante Study: Multi-Model Audio Classification & Ephemeral Pipeline

> **v1 decision: D021** (Essentia + CLAP; MERT and PENN only after the matching benchmark).

Research, comparative analysis and architecture design for **Pipeline 2** of **Spotify Curator**: acoustic and semantic enrichment without storing audio files on disk.

---

## 1. The "Zero Storage" Paradigm (Ephemeral Audio Streaming)

### 1.1 Why "zero storage"?
Storing music files locally has critical drawbacks:
- **Disk use**: 10,000 tracks in a compressed format (MP3/AAC at 320 kbps) would need over 100 GB; uncompressed WAV/FLAC, over 500 GB.
- **Copyright and privacy**: downloading and keeping permanent copies of music files from third-party platforms raises legal and regulatory issues.
- **Maintainability**: managing the files' lifecycle (cleanup, redundancy, filesystem corruption) adds needless complexity.

### 1.2 Ephemeral pipeline architecture (`yt-dlp` -> RAM -> models -> discard)
The audio track never touches permanent storage (SSD/HDD):
1. **URL resolution**: from Spotify metadata (`ISRC`, artist, title, duration), `yt-dlp` finds the most reliable match on YouTube Music or YouTube.
2. **Streaming through a UNIX pipe**: `yt-dlp` sends the compressed audio stream to `stdout` (`-o -`).
3. **In-memory decoding (FFmpeg)**: an `ffmpeg` process receives the stream through the pipe and decodes it to raw PCM (16-bit or float32, mono, resampled to 16,000 Hz or 22,050 Hz, standard sample rates for deep learning models).
4. **Smart windowing**: to avoid processing 5–8 minutes of track, the pipe extracts **3 segments of 30 seconds**:
   - intro/build (at ~20% of the duration);
   - central drop/climax (at ~50% of the duration, or at the point of maximum RMS intensity);
   - final development (at ~75% of the duration).
5. **In-memory buffer / shm**: the data lives only in a NumPy buffer, or briefly on a POSIX ramdisk (`/dev/shm` or `tempfile.TemporaryDirectory` with cleanup guaranteed in a `try...finally` block).
6. **Feature extraction & destruction**: as soon as the models have produced the scalar features, classification tags and vector embeddings, the memory is freed immediately.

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
                      (buffer destroyed immediately)    
```

---

## 2. Comparative Study of Classification Models and Algorithms

To find as many tags relevant to curation as possible (technical, mood, genre, feel), these systems were analyzed:

### 2.1 Essentia & Essentia-TensorFlow (MTG Barcelona)
- **Role**: the deterministic backbone for acoustic features and standard classification.
- **Characteristics**: a C++ library with Python bindings, highly optimized for CPU.
- **Metrics extracted**:
  - `BPM & Beat Position`: the `RhythmExtractor2013` algorithm (accurate tempo estimate and rhythmic confidence).
  - `Key & Scale`: `KeyExtractor` with standard notation and the Camelot wheel (e.g. *8A / A minor*), essential for harmonic mixing.
  - `Loudness EBU R128`: integrated loudness in LUFS and Loudness Range (LRA), an indicator of dynamic compression.
  - `Spectral Energy & Danceability`: danceability, acousticness, valence and frequency distribution.
- **Pretrained models (TensorFlow / ONNX)**:
  - *discogs-effnet*: over 400 Discogs genre and style tags.
  - *mood_happy, mood_sad, mood_relaxed, mood_aggressive, mood_party*: a probability per affective dimension.
  - *danceability & voice_instrumental*: robust binary classification.
- **Fit**: **Indispensable (Tier 1)**. Very low CPU use, sub-second per track, no GPU dependency.

### 2.2 CLAP (Contrastive Language-Audio Pretraining — LAION / Microsoft)
- **Role**: zero-shot semantic audio tagging (the key model for arbitrary tags, moods and feel).
- **How it works**: a dual-encoder architecture trained with a contrastive loss. It maps audio and natural language into one 512-dimension embedding space.
- **Why it changes things for Spotify Curator**:
  - No network has to be trained for each new tag.
  - A track can be queried with arbitrary descriptive text, for example:
    - *"melodic techno with dark emotional synth lead"*
    - *"2014 golden era progressive house festival anthem"*
    - *"warm ambient sunset chillout with organic percussion"*
    - *"peak-time club bass house groove"*
  - It computes the *cosine similarity* between the track's audio embedding and the text embedding of the tags defined on the Target playlists.
- **Fit**: **Cornerstone (Tier 2)**. Any feel or context tag can be defined freely in the web app and its affinity with the track computed instantly.

### 2.3 MERT (Music Understanding and Representation with Transformers)
- **Role**: dense acoustic embeddings for clustering and deep musical similarity.
- **Characteristics**: an autoregressive acoustic model and masked-language transformer (95M to 330M parameters) trained on millions of music tracks.
- **Output**: a 768- or 1024-dimension embedding vector per track.
- **Use in Curator**:
  - Find the most similar tracks by vector proximity (*k-NN* with Euclidean or cosine distance).
  - Detect natural clusters of tracks in the personal library to propose new playlists or coherent groupings.
- **Fit**: **Complementary (Tier 3)**. Ideal for a "find tracks similar in timbre and structure" feature.

### 2.4 PENN (Pitch Estimating Neural Networks)
- **Role**: neural pitch estimation ($f_0$) and very high-resolution vocal analysis.
- **Characteristics**: a neural network specialized in detecting the fundamental frequency over time and harmonic periodicity (voicing).
- **Use in Curator**:
  - Clearly separate purely instrumental tracks, tracks with sporadic vocal samples (vocal chops) and tracks with a dominant vocal line / continuous singing.
  - Identify the vocal register profile (melodic tessitura) and pitch stability.
- **Fit**: **Specialist (Tier 4)**. To run together with vocal analysis to enrich tags such as `vocal-heavy`, `instrumental-drop`, `melodic-lead`.

### 2.5 MusicNN / Musly
- **Role**: fast, lightweight auto-tagging for low-resource setups.
- **Use**: a good fallback when a Debian container is limited to 1 CPU core and 1 GB of RAM.

---

## 3. Model Comparison Matrix

| Model | Primary specialization | Output type | RAM use | Inference time (CPU, 30 s) | Role in the system |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Essentia Core** | BPM, musical key, LUFS, dynamics | Numeric / categorical values | < 50 MB | ~0.1 - 0.3 s | **Essential base (Tier 1)** |
| **Essentia TF (EffNet)** | Music genres, standard moods | Probabilities for 400+ tags | ~200 MB | ~0.5 - 1.0 s | **Standard tagging (Tier 1)** |
| **CLAP (LAION/MS)** | Zero-shot tagging from free prompts | Similarity score on text / 512d vector | ~400 MB | ~1.5 - 3.0 s | **Semantic & mood tagging (Tier 2)** |
| **MERT (v1-95M)** | Musical representation and affinity | 768d embedding vector | ~600 MB | ~2.0 - 4.0 s | **Clustering & similarity (Tier 3)** |
| **PENN** | Pitch $f_0$, voicing, vocal melody | $f_0$ curve, vocal presence | ~150 MB | ~0.8 - 1.5 s | **Vocal / melodic analysis (Tier 4)** |

---

## 4. Tiered Extraction Architecture

To keep the interface responsive and the background processing scalable:

1. **Tier 1 — Immediate analysis (Essentia Core + EffNet)**:
   - Duration: < 1.5 seconds per track.
   - Provides BPM, Camelot key, loudness, energy and macro-genres right away.
   - Makes the track sortable and filterable in the database immediately.
2. **Tier 2 — Semantic classification (CLAP zero-shot)**:
   - The audio's similarity with the specific tags defined on the user's Target playlists is computed (e.g. `festival-mainstage`, `groove-club`, `slow-burn`, `sunset-vibes`, `dark-hypnotic`).
   - Tags above the confidence threshold (e.g. > 0.65) are saved in the `track_tags` table.
3. **Tier 3 — Global embedding (MERT / CLAP audio vector)**:
   - The compressed embedding is generated and stored as an SQLite BLOB to power the internal recommendation engine and similarity search.
4. **Tier 4 — Vocal/melodic profile (PENN, on demand or for tracks with detected vocals)**:
   - Accurate detection of the melodic line and quantification of the vocal component.

---

## 5. Feature Persistence Schema (Zero Audio Files)

Single source: [`docs/SCHEMA.md`](SCHEMA.md). Features go in `track_audio_features` (column `camelot_key`), tags in `track_tags`, embeddings in `track_embeddings`. No `.mp3`, `.wav` or `.m4a` file stays on the filesystem.

---

## 6. Gradual Implementation Plan

1. **Phase 2.1 — yt-dlp stream ingestion**:
   - Build the Python module `audio_streamer.py` with direct in-memory `yt-dlp` -> `ffmpeg` piping.
   - Benchmark acquisition time and RAM use.
2. **Phase 2.2 — Essentia Core module**:
   - Integrate BPM, Camelot key, LUFS and energy extraction.
   - Store in `track_audio_features`.
3. **Phase 2.3 — Zero-shot CLAP tagging**:
   - Implement the CLAP scoring interface with quantized ONNX models for very fast CPU inference.
   - Automatic matching against the tags of the configured Target playlists.
4. **Phase 2.4 — MERT & PENN integration**:
   - Compute dense embeddings for clustering and specialist vocal enrichment.
