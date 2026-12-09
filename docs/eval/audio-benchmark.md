# Benchmark analisi audio (2026-12-09)

Pipeline reale (D027–D029): ricerca e match yt-dlp, tre finestre da 30 s decodificate in RAM con range seek ffmpeg, Essentia DSP + EffNet Discogs, CLAP LAION music (ramo audio), tag zero-shot. Worker in processo figlio, prima traccia comprensiva del caricamento dei modelli. Host `debian`, CPU, 2 thread torch.

Comando: `.venv-audio/bin/python backend/scripts/sample_audio.py benchmark`

| Brano | Stato | Wall s | Stream s | Inferenza s | RSS picco MB | BPM | Camelot | LUFS | Generi EffNet | Tag CLAP |
|---|---|---|---|---|---|---|---|---|---|---|
| Avicii – Levels | analyzed | 31.1 | 5.72 | 25.0 | 1437.5 | 125.8 | 12B | -7.56 | House, Electro House, Hands Up | progressive-house, golden-era-edm, euphoric, hypnotic, groove |
| Fisher – Losing It | analyzed | 11.6 | 5.77 | 5.8 | 1784.6 | 125.0 | 6A | -5.59 | Bassline, House, Electro House | tech-house, golden-era-edm, euphoric, hypnotic, groove |
| Bonobo – Kerala | analyzed | 11.9 | 6.03 | 5.8 | 1784.6 | 125.0 | 6A | -13.36 | House, Deep House, Techno | downtempo, chill, deep-focus, sunset-session, instrumental |
| Tycho – Awake | analyzed | 11.7 | 5.92 | 5.7 | 1784.8 | 88.0 | 3B | -5.31 | Synth-pop, Chillwave, Downtempo | downtempo, indie-electronic, modern-mainstage, chill, sunset-session |
| Chris Lake – Turn Off The Lights | analyzed | 11.9 | 6.02 | 5.8 | 1815.4 | 125.0 | 9A | -5.96 | House, Bassline, Deep House | indie-electronic, golden-era-edm, hypnotic, groove, vocal-heavy |
| Dom Dolla – Rhyme Dust | analyzed | 12.2 | 5.82 | 6.3 | 1815.4 | 127.9 | 6A | -7.38 | House, Electro House, Techno | tech-house, house, progressive-house, golden-era-edm, aggressive |

- Analizzate: 6/6. Tempo mediano a modelli caricati: **11.9 s**; prima traccia (cold start): 31.1 s.
- RSS di picco del worker: **1815.4 MB** (budget 2048 MB, D021).
- Con il throttle di 10 s tra tracce la coda procede a circa 100–150 brani l'ora.
- Gli output completi (senza embedding) sono in `docs/samples/models/`.
