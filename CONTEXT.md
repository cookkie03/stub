# Context & Ubiquitous Language — Spotify Curator

## Domain Vision
Spotify Curator is a personal assistant for the ongoing organization of a Spotify music library. It categorizes, analyzes and triages the tracks in temporary playlists so they can be sorted into the permanent playlists, using acoustic and semantic metadata extracted with AI.

---

## Glossary (Ubiquitous Language)

### 1. Playlists
- **Target Playlist ("destination / keeper playlist")**: one of the user's main, curated, permanent playlists (e.g. *mīdnįght røōm*, *garage club*, *slow tide*). Each has a tag profile and expected harmonic or BPM constraints.
- **Intake Playlist ("ingestion / temporary / to-sort playlist")**: a transient source playlist (e.g. *Liked Songs*, *Release Radar*, *Discover Weekly*, "Inbox" folders). Its tracks are meant to be sorted into Target playlists and then archived.
- **Archived Playlist**: a retired playlist, or one no longer actively synced.

### 2. Tracks and Curation
- **Track**: a musical entity tracked by Spotify ID, ISRC, title, artists and duration.
- **Proposal**: a suggestion from the matching engine recommending that a track move from an Intake playlist to a specific Target playlist, with a confidence score (0–100: how often pairs like this are real members, judged separately for each Target, D051) and an explanation of why it matches (*match reasons*). It is one (track, Intake, Target) and is decided on its own: the same track can have several.
- **Choice**: the place of a proposal's Target in the engine's ranking for that track (first, second, third). Settings holds the most that are proposed; a track gets fewer when fewer Targets are likely enough (D051).
- **Approved Proposal**: a proposal the user has explicitly validated, ready to be sent to Spotify.
- **Ignored Track**: a track the user told Stub to stop proposing anywhere, until taken back. Not the same as a rejected proposal, which covers one Inbox and one Target.
- **Membership**: a track being in a Target. *Imported* if Spotify simply has it there, *assigned* if the user approved it into it, *confirmed* if the user was asked and kept it. The last two are stable.
- **Review**: a proposal about a track already in a Target: move it to one that fits better, or keep it.
- **Applied Proposal**: an approved proposal that has actually been written to Spotify through the API.

- **Set**: a playlist Stub builds from the analyzed library in a deliberate order (D058). It lives in Stub until the user creates it on Spotify. _Avoid_: mix (Spotify's own feature), generated playlist.
- **Brief**: what a set is asked to be: Targets, tags, a sentence, shape, joins, length and limits.
- **Join**: the passage from one track of a set to the next. It is *rough* when tempo, key, sound, intensity or genre are too far apart. _Avoid_: transition (what Spotify plays).
- **Pin**: a track of a set the user fixed in its place. Rebuilding never moves it.

### 3. Sync and Reconciliation (Pipeline 1)
- **Snapshot ID**: an opaque, sequential identifier Spotify provides that pins the immutable state of a given remote playlist.
- **Bidirectional Sync**: the process that aligns changes made on Spotify with changes made in the local DB.
- **3-Way Reconciliation**: the algorithm that compares the common base snapshot with the current remote state and the current local state, merging changes without overwriting them.
- **Conflict Ledger**: the log of events where both Spotify and the local DB changed the same entity in the same sync cycle.

### 4. Audio and Classification (Pipeline 2)
- **Zero-Storage Audio Pipeline**: ephemeral streaming audio processing: `yt-dlp` streams the audio straight into memory (stdout piped to an in-RAM decoder); features are extracted and the audio buffer is freed without writing files to disk.
- **Acoustic Features**: deterministic attributes extracted with Essentia (BPM, Camelot key, scale, LUFS loudness, danceability, energy, acousticness, valence).
- **Feedback**: what the user says about a track, one of its tags, or how it fits one Target (D052). Taste ("I like it") and fit ("it belongs here") are separate, and *not rated* is not neutral. Different from a **decision**, which is about one proposal in the Deck.
- **Zero-Shot Audio Tagging**: semantic classification enabled by multimodal models (CLAP) that map text and audio into the same embedding space, so free-text tags can be assigned by *cosine similarity*.
- **Vector Embedding**: a dense numeric vector (512 or 768 dimensions) produced by CLAP or MERT that represents a track's timbral and harmonic identity, for similarity search and clustering.
- **PENN Pitch / Voicing**: high-rate neural measurement of the fundamental pitch ($f_0$) to quantify the vocal component and the melody.

### 5. Tags
- **Technical Tag**: BPM, scale, key (`128bpm`, `8A-aminor`, `vocal-heavy`, `instrumental`).
- **Genre Tag**: fine-grained genre or subgenre (`melodic-techno`, `bass-house`, `golden-era-edm-2014`, `synthwave`).
- **Mood Tag**: mood or emotional feel (`euphoric`, `dark`, `melancholic`, `uplifting`, `hypnotic`).
- **Context/Sensation Tag**: moment of use or setting (`sunset-session`, `peak-time-festival`, `night-drive`, `deep-focus`, `afterhours`).
