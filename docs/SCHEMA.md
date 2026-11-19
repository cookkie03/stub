# Schema Relazionale del Database (SQLite) — Spotify Curator

> **STATO: BOZZA ARCHITETTURALE (WIP)**  
> Questo schema definisce la struttura concettuale di partenza. Verrà **raffinato ed esteso ex-post** solo dopo aver mappato sul campo i payload reali:
> 1. Tutti i metadati estratti da Spotify Web API (credits, release dates, market availability, audio descriptors);
> 2. Tutti i metadati estratti con `yt-dlp` (descrizioni complete, tag del video, sottotitoli/testo dei brani/lyrics, capitoli, view count);
> 3. La forma esatta degli output estratti dalla pipeline multi-modello (Essentia, CLAP, MERT, PENN).

---

## 1. Mappa delle Entità

```text
[spotify_users] 
       | (1:N)
       v
[playlists] <----------- (N:M via playlist_items) ----------> [tracks]
  (role: target/intake)                                          |
       |                                                         | (1:N)
       | (1:N)                                                   +---> [track_audio_features]
       v                                                         +---> [track_tags]
[pending_mutations]                                              +---> [track_embeddings]
[conflict_ledger]                                                +---> [audio_analysis_runs]
       ^                                                         |
       |                                                         v
       +----------------------- [proposals] <--------------------+
                                (coda triage)
```

---

## 2. Definizione DDL Dettagliata

### 2.1 Utenti e Sessione OAuth
```sql
CREATE TABLE IF NOT EXISTS spotify_users (
    spotify_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    email TEXT,
    image_url TEXT,
    access_token TEXT NOT NULL,
    refresh_token TEXT NOT NULL,
    expires_at TEXT NOT NULL,          -- ISO8601 UTC
    scopes TEXT NOT NULL,
    created_at TEXT NOT NULL,          -- ISO8601 UTC
    updated_at TEXT NOT NULL           -- ISO8601 UTC
);
```

### 2.2 Tracce, Artisti e Metadati Standard
```sql
CREATE TABLE IF NOT EXISTS tracks (
    id TEXT PRIMARY KEY,               -- spotify:track:id o UUID locale
    spotify_id TEXT UNIQUE,
    isrc TEXT,                         -- International Standard Recording Code per lookup YouTube
    title TEXT NOT NULL,
    artists TEXT NOT NULL,             -- Lista formattata o primo artista
    album_name TEXT,
    album_artwork_url TEXT,
    release_date TEXT,
    duration_ms INTEGER NOT NULL,
    spotify_uri TEXT,
    preview_url TEXT,                  -- URL preview Spotify da 30s se disponibile
    ytdlp_video_id TEXT,               -- Risoluzione memorizzata da yt-dlp
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tracks_spotify_id ON tracks(spotify_id);
CREATE INDEX IF NOT EXISTS idx_tracks_isrc ON tracks(isrc);
CREATE INDEX IF NOT EXISTS idx_tracks_ytdlp_id ON tracks(ytdlp_video_id);
```

### 2.3 Feature Audio Acustiche (Deterministica Essentia)
Nessun file audio viene memorizzato; qui si salvano le feature numeriche estratte:
```sql
CREATE TABLE IF NOT EXISTS track_audio_features (
    track_id TEXT PRIMARY KEY REFERENCES tracks(id) ON DELETE CASCADE,
    bpm REAL,                          -- Es: 126.4
    musical_key TEXT,                  -- Es: 'Am', 'C#', 'F'
    camelot_key TEXT,                  -- Es: '8A', '11B' per harmonic mixing
    scale TEXT,                        -- 'major' o 'minor'
    key_confidence REAL,               -- 0.0 - 1.0
    loudness_lufs REAL,                -- Integrated Loudness EBU R128 (es. -7.8)
    loudness_range_lra REAL,           -- Gamma dinamica in LU
    energy REAL,                       -- 0.0 - 1.0
    danceability REAL,                 -- 0.0 - 1.0
    valence REAL,                      -- 0.0 - 1.0 (positività musicale)
    acousticness REAL,                 -- 0.0 - 1.0
    instrumentalness REAL,             -- 0.0 - 1.0
    vocal_ratio REAL,                  -- Percentuale di presenza vocale (da PENN/Essentia)
    analyzed_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audio_bpm ON track_audio_features(bpm);
CREATE INDEX IF NOT EXISTS idx_audio_camelot ON track_audio_features(camelot_key);
CREATE INDEX IF NOT EXISTS idx_audio_energy ON track_audio_features(energy);
```

### 2.4 Tassonomia dei Tag Multi-Modello
Memorizza i tag semantici, tecnici e di mood generati da CLAP, Essentia EffNet o assegnati manualmente:
```sql
CREATE TABLE IF NOT EXISTS track_tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    track_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    tag_name TEXT NOT NULL,            -- Es: 'melodic-techno', 'peak-time', 'dark', 'golden-era-2014'
    category TEXT NOT NULL,            -- 'technical', 'genre', 'mood', 'sensation', 'era', 'custom'
    confidence REAL NOT NULL DEFAULT 1.0, -- Score da 0.0 a 1.0 (1.0 se manuale)
    model_source TEXT NOT NULL,        -- 'manual', 'clap_zero_shot', 'essentia_effnet', 'mert', 'penn'
    is_manual INTEGER NOT NULL DEFAULT 0, -- 1 se confermato/impostato dall'utente
    created_at TEXT NOT NULL,
    UNIQUE(track_id, tag_name, model_source)
);

CREATE INDEX IF NOT EXISTS idx_tags_track_id ON track_tags(track_id);
CREATE INDEX IF NOT EXISTS idx_tags_tag_name ON track_tags(tag_name);
CREATE INDEX IF NOT EXISTS idx_tags_category ON track_tags(category);
```

### 2.5 Embeddings Vettoriali e Log di Inferenza
```sql
CREATE TABLE IF NOT EXISTS track_embeddings (
    track_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    model_name TEXT NOT NULL,          -- 'clap-laion-music', 'mert-v1-95m'
    embedding_dim INTEGER NOT NULL,    -- 512 o 768
    embedding BLOB NOT NULL,           -- Vettore float32 compresso/serializzato
    created_at TEXT NOT NULL,
    PRIMARY KEY (track_id, model_name)
);

CREATE TABLE IF NOT EXISTS audio_analysis_runs (
    id TEXT PRIMARY KEY,
    track_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    status TEXT NOT NULL,              -- 'pending', 'streaming', 'analyzed', 'failed'
    stream_duration_sec REAL,
    inference_time_ms INTEGER,
    error_message TEXT,
    created_at TEXT NOT NULL
);
```

### 2.6 Playlist e Ruoli (Target vs Intake)
```sql
CREATE TABLE IF NOT EXISTS playlists (
    id TEXT PRIMARY KEY,               -- UUID locale o spotify_playlist_id
    spotify_user_id TEXT NOT NULL REFERENCES spotify_users(spotify_id),
    spotify_id TEXT UNIQUE,
    name TEXT NOT NULL,
    description TEXT,
    role TEXT NOT NULL DEFAULT 'intake', -- 'target' (da tenere/arricchire) | 'intake' (da riorganizzare/scartare) | 'archive'
    is_enabled INTEGER NOT NULL DEFAULT 1,
    target_tags_profile TEXT,          -- JSON con i tag desiderati e pesi: {"melodic-techno": 0.8, "dark": 0.7}
    target_bpm_min REAL,               -- Filtro facoltativo BPM minimo
    target_bpm_max REAL,               -- Filtro facoltativo BPM massimo
    target_camelot_keys TEXT,          -- Lista separata da virgole: "8A,8B,9A"
    last_synced_snapshot_id TEXT,      -- Snapshot Spotify dell'ultimo sync valido
    local_version INTEGER NOT NULL DEFAULT 1,
    is_dirty INTEGER NOT NULL DEFAULT 0, -- 1 se ci sono modifiche locali non ancora inviate a Spotify
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_playlists_role ON playlists(role);
CREATE INDEX IF NOT EXISTS idx_playlists_user ON playlists(spotify_user_id);
```

### 2.7 Elementi delle Playlist (Stato Locale e Tracciamento Modifiche)
```sql
CREATE TABLE IF NOT EXISTS playlist_items (
    playlist_id TEXT NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    track_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    added_at TEXT NOT NULL,            -- Timestamp di aggiunta su Spotify o locale
    is_deleted_locally INTEGER NOT NULL DEFAULT 0, -- Tombstone per rimozioni locali da propagare a Spotify
    is_new_locally INTEGER NOT NULL DEFAULT 0,     -- 1 se inserito in locale e non ancora committato a Spotify
    PRIMARY KEY (playlist_id, track_id)
);

CREATE INDEX IF NOT EXISTS idx_items_playlist ON playlist_items(playlist_id);
CREATE INDEX IF NOT EXISTS idx_items_track ON playlist_items(track_id);
```

### 2.8 Registro Mutazioni e Gestione Conflitti (Pipeline 1)
```sql
CREATE TABLE IF NOT EXISTS pending_mutations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    playlist_id TEXT NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    mutation_type TEXT NOT NULL,       -- 'ADD_TRACK', 'REMOVE_TRACK', 'REORDER'
    track_id TEXT REFERENCES tracks(id),
    position INTEGER,
    payload TEXT,                      -- Dettagli aggiuntivi JSON
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sync_conflicts_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    playlist_id TEXT NOT NULL REFERENCES playlists(id),
    conflict_type TEXT NOT NULL,       -- 'CONCURRENT_UPDATE', 'DELETED_REMOTELY', 'ADDED_BOTH'
    track_id TEXT REFERENCES tracks(id),
    remote_state TEXT NOT NULL,        -- JSON snapshot stato remoto
    local_state TEXT NOT NULL,         -- JSON snapshot stato locale
    resolution TEXT NOT NULL,          -- 'LOCAL_WINS', 'REMOTE_WINS', 'MERGED'
    resolved_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sync_runs (
    id TEXT PRIMARY KEY,
    spotify_user_id TEXT NOT NULL,
    started_at TEXT NOT NULL,
    completed_at TEXT,
    status TEXT NOT NULL,              -- 'running', 'success', 'failed'
    remote_changes_count INTEGER DEFAULT 0,
    local_changes_pushed INTEGER DEFAULT 0,
    conflicts_resolved INTEGER DEFAULT 0,
    error_summary TEXT
);
```

### 2.9 Coda Proposte & Curation Decision (Frontend)
```sql
CREATE TABLE IF NOT EXISTS proposals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    track_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    source_playlist_id TEXT REFERENCES playlists(id),
    target_playlist_id TEXT REFERENCES playlists(id),
    confidence INTEGER NOT NULL,       -- Punteggio di match 0-100 basato sui tag
    match_reasons TEXT NOT NULL,       -- Spiegazione JSON: ["BPM 126 compreso", "CLAP tag melodic-techno (0.84)"]
    status TEXT NOT NULL DEFAULT 'pending', -- 'pending', 'approved', 'rejected', 'applied'
    created_at TEXT NOT NULL,
    decided_at TEXT,
    applied_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_proposals_status ON proposals(status);
CREATE INDEX IF NOT EXISTS idx_proposals_target ON proposals(target_playlist_id);
```
