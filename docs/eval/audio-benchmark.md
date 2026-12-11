# Audio analysis benchmark (2026-12-09)

Real pipeline (D027–D029): yt-dlp search and match, three 30 s windows decoded in RAM with ffmpeg range seeks, Essentia DSP + EffNet Discogs, CLAP LAION music (audio branch), zero-shot tags. Worker in a child process, first track includes model loading. Host `debian`, CPU, 2 torch threads.

Command: `.venv-audio/bin/python backend/scripts/sample_audio.py benchmark`

| Track | Status | Wall s | Stream s | Inference s | Peak RSS MB | BPM | Camelot | LUFS | EffNet genres | CLAP tags |
|---|---|---|---|---|---|---|---|---|---|---|
| Avicii – Levels | analyzed | 31.1 | 5.72 | 25.0 | 1437.5 | 125.8 | 12B | -7.56 | House, Electro House, Hands Up | progressive-house, golden-era-edm, euphoric, hypnotic, groove |
| Fisher – Losing It | analyzed | 11.6 | 5.77 | 5.8 | 1784.6 | 125.0 | 6A | -5.59 | Bassline, House, Electro House | tech-house, golden-era-edm, euphoric, hypnotic, groove |
| Bonobo – Kerala | analyzed | 11.9 | 6.03 | 5.8 | 1784.6 | 125.0 | 6A | -13.36 | House, Deep House, Techno | downtempo, chill, deep-focus, sunset-session, instrumental |
| Tycho – Awake | analyzed | 11.7 | 5.92 | 5.7 | 1784.8 | 88.0 | 3B | -5.31 | Synth-pop, Chillwave, Downtempo | downtempo, indie-electronic, modern-mainstage, chill, sunset-session |
| Chris Lake – Turn Off The Lights | analyzed | 11.9 | 6.02 | 5.8 | 1815.4 | 125.0 | 9A | -5.96 | House, Bassline, Deep House | indie-electronic, golden-era-edm, hypnotic, groove, vocal-heavy |
| Dom Dolla – Rhyme Dust | analyzed | 12.2 | 5.82 | 6.3 | 1815.4 | 127.9 | 6A | -7.38 | House, Electro House, Techno | tech-house, house, progressive-house, golden-era-edm, aggressive |

- Analyzed: 6/6. Median time with models loaded: **11.9 s**; first track (cold start): 31.1 s.
- Worker peak RSS: **1815.4 MB** (budget 2048 MB, D021).
- With the 10 s throttle between tracks the queue moves at about 100–150 tracks an hour.
- Full outputs (without embeddings) are in `docs/samples/models/`.
