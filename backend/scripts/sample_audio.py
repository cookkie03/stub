"""M2/M4 samples: yt-dlp metadata (no audio) and a real analysis benchmark.

    .venv-audio/bin/python backend/scripts/sample_audio.py ytdlp       # docs/samples/ytdlp/*.json (20 tracks)
    .venv-audio/bin/python backend/scripts/sample_audio.py benchmark   # docs/eval/audio-benchmark.md + docs/samples/models/

Media URLs, HTTP headers and format lists are dropped: signed googlevideo URLs embed
the requesting IP. Analysis runs in the real worker child process (peak RSS per track).
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app.audio import streamer  # noqa: E402

TRACKS = [  # (artist, title) — public catalogue, varied genres and tempos
    ("Avicii", "Levels"), ("Fisher", "Losing It"), ("Bonobo", "Kerala"), ("Tycho", "Awake"),
    ("Chris Lake", "Turn Off The Lights"), ("Dom Dolla", "Rhyme Dust"), ("Ólafur Arnalds", "saman"),
    ("Rival Consoles", "Persona"), ("Swedish House Mafia", "Don't You Worry Child"), ("Martin Garrix", "Animals"),
    ("Disclosure", "Latch"), ("Bicep", "Glue"), ("Massive Attack", "Teardrop"), ("Aphex Twin", "Avril 14th"),
    ("Daft Punk", "One More Time"), ("Peggy Gou", "(It Goes Like) Nanana"), ("Billie Eilish", "bad guy"),
    ("The Weeknd", "Blinding Lights"), ("Kendrick Lamar", "HUMBLE."), ("Fred again..", "Delilah (pull me out of this)"),
]
KEEP = ["id", "title", "fulltitle", "channel", "channel_id", "uploader", "channel_is_verified", "duration", "upload_date",
        "release_date", "release_year", "artist", "artists", "creator", "track", "album", "categories", "tags", "view_count",
        "like_count", "age_limit", "live_status", "availability", "chapters", "language", "acodec", "abr", "asr",
        "audio_channels", "format_id", "ext"]


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", streamer.normalize(text)).strip("-")[:60]


def ytdlp_samples(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    summary = []
    for artist, title in TRACKS:
        match = streamer.find_match(title, [artist], None)
        if not match:
            summary.append({"query": f"{artist} - {title}", "match": None})
            continue
        raw = subprocess.run([streamer.YTDLP, "-j", "--skip-download", "-f", "bestaudio/best", "--no-cache-dir", "--no-warnings",
                              "--ignore-config", "--no-playlist", f"https://www.youtube.com/watch?v={match.video_id}"],
                             capture_output=True, text=True, timeout=90, check=True).stdout
        info = json.loads(raw.strip().splitlines()[-1])
        sample = {k: info.get(k) for k in KEEP if k in info}
        sample["description_head"] = (info.get("description") or "")[:300]
        sample["subtitles_languages"] = sorted((info.get("subtitles") or {}).keys())
        sample["automatic_captions_languages"] = len(info.get("automatic_captions") or {})
        sample["has_lyrics_in_description"] = bool(re.search(r"lyrics|testo", info.get("description") or "", re.I))
        sample["_match"] = {"query": f"{artist} - {title}", "score": match.score, "title": match.title}
        sample["_dropped"] = ["url", "http_headers", "formats", "requested_formats", "thumbnails", "manifest_url"]
        (out / f"{slug(artist + ' ' + title)}.json").write_text(json.dumps(sample, indent=2, ensure_ascii=False) + "\n")
        summary.append({"query": f"{artist} - {title}", "video": match.video_id, "score": match.score,
                        "duration": info.get("duration"), "chapters": len(info.get("chapters") or []),
                        "subtitles": len(sample["subtitles_languages"]), "music_metadata": bool(info.get("track") or info.get("artist"))})
        time.sleep(2)
    (out / "_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    found = [s for s in summary if s.get("video")]
    print(f"{len(found)}/{len(summary)} matched; with chapters {sum(1 for s in found if s['chapters'])}; "
          f"with subtitles {sum(1 for s in found if s['subtitles'])}; with music metadata {sum(1 for s in found if s['music_metadata'])}")


def benchmark(n: int, report: Path, samples: Path) -> None:
    from backend.app.audio import worker
    from backend.app.vocabulary import PRESETS

    vocabulary = [{"tag_name": t, "category": c, "prompt": p} for t, c, p in PRESETS]
    samples.mkdir(parents=True, exist_ok=True)
    proc = worker.AnalyzerProcess()
    rows = []
    try:
        for i, (artist, title) in enumerate(TRACKS[:n]):
            started = time.monotonic()
            result = proc.run({"track": {"id": f"bench{i}", "title": title, "artists": [artist], "duration_ms": None, "isrc": None},
                               "vocabulary": vocabulary}, timeout=600)
            wall = time.monotonic() - started
            result.pop("embedding", None)
            rows.append({"track": f"{artist} – {title}", "wall_s": round(wall, 1), **{k: result.get(k) for k in (
                "status", "stream_duration_sec", "inference_time_ms", "peak_rss_mb", "match_score", "error")},
                "bpm": (result.get("features") or {}).get("bpm"), "camelot": (result.get("features") or {}).get("camelot_key"),
                "lufs": (result.get("features") or {}).get("loudness_lufs"),
                "genres": [g["label"].split("---")[-1] for g in result.get("genres", [])[:3]],
                "clap": [t["tag"] for t in result.get("clap_tags", [])[:5]]})
            (samples / f"{slug(artist + ' ' + title)}.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
            print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
            time.sleep(worker.THROTTLE_SECONDS)
    finally:
        proc.kill()
    ok = [r for r in rows if r["status"] == "analyzed"]
    lines = [f"# Benchmark analisi audio ({date.today().isoformat()})", "",
             "Pipeline reale (D027–D029): ricerca e match yt-dlp, tre finestre da 30 s decodificate in RAM con range seek ffmpeg, "
             "Essentia DSP + EffNet Discogs, CLAP LAION music (ramo audio), tag zero-shot. Worker in processo figlio, "
             "prima traccia comprensiva del caricamento dei modelli. Host `debian`, CPU, 2 thread torch.", "",
             "Comando: `.venv-audio/bin/python backend/scripts/sample_audio.py benchmark`", "",
             "| Brano | Stato | Wall s | Stream s | Inferenza s | RSS picco MB | BPM | Camelot | LUFS | Generi EffNet | Tag CLAP |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['track']} | {r['status']} | {r['wall_s']} | {r['stream_duration_sec'] or '—'} | "
                     f"{(r['inference_time_ms'] or 0) / 1000:.1f} | {r['peak_rss_mb'] or '—'} | {r['bpm'] or '—'} | {r['camelot'] or '—'} | "
                     f"{r['lufs'] if r['lufs'] is not None else '—'} | {', '.join(r['genres'])} | {', '.join(r['clap'])} |")
    if ok:
        walls = sorted(r["wall_s"] for r in ok[1:]) or [ok[0]["wall_s"]]
        peak = max(r["peak_rss_mb"] or 0 for r in ok)
        lines += ["", f"- Analizzate: {len(ok)}/{len(rows)}. Tempo mediano a modelli caricati: **{walls[len(walls) // 2]} s**; "
                  f"prima traccia (cold start): {ok[0]['wall_s']} s.",
                  f"- RSS di picco del worker: **{peak} MB** (budget 2048 MB, D021).",
                  "- Con il throttle di 10 s tra tracce la coda procede a circa 100–150 brani l'ora.",
                  "- Gli output completi (senza embedding) sono in `docs/samples/models/`."]
    report.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "ytdlp"
    if mode == "ytdlp":
        ytdlp_samples(ROOT / "docs" / "samples" / "ytdlp")
    else:
        benchmark(int(sys.argv[2]) if len(sys.argv) > 2 else 6, ROOT / "docs" / "eval" / "audio-benchmark.md", ROOT / "docs" / "samples" / "models")
