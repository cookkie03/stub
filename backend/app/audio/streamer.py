"""Find a trustworthy YouTube rendition of a Spotify track and decode three 30 s windows in RAM.

Zero storage (D018): ``yt-dlp`` only resolves metadata and the media URL (``-j``,
``--no-cache-dir``); ``ffmpeg`` reads the URL with HTTP range seeks and writes raw
float32 PCM to its stdout pipe, which lands in a numpy buffer. Nothing is written
to disk, not even to /tmp.
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from urllib.parse import parse_qs, urlsplit

import numpy as np

YTDLP = os.getenv("CURATOR_YTDLP", "yt-dlp")
FFMPEG = os.getenv("CURATOR_FFMPEG", "ffmpeg")
SAMPLE_RATE = 48_000
WINDOW_SECONDS = 30
WINDOW_POSITIONS = (0.20, 0.50, 0.75)
DURATION_TOLERANCE = 7.0
MIN_SCORE = 0.55
TIMEOUT = 90
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
UNWANTED = ("cover", "live", "karaoke", "nightcore", "sped up", "slowed", "8d", "reverb", "remix", "bootleg",
            "mashup", "instrumental", "acoustic", "piano version", "1 hour", "loop", "reaction", "tutorial",
            "extended", "edit", "rework", "vip", "tiktok", "concert", "festival", "set")
NOISE = {"official", "audio", "video", "music", "lyrics", "lyric", "hd", "hq", "4k", "visualizer", "visualiser",
         "feat", "ft", "featuring", "topic", "the", "original", "mix", "radio", "version", "clip", "full", "premiere"}


class StreamError(Exception):
    pass


class StreamTimeout(StreamError):
    pass


class ManualVideoError(StreamError):
    """A message safe to display when a selected source cannot be used."""


@dataclass
class Match:
    video_id: str
    title: str
    duration: float
    score: float


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]+", " ", text)


def tokens(text: str) -> set[str]:
    return {t for t in normalize(text).split() if t not in NOISE and len(t) > 1 or t.isdigit()}


def score_candidate(title: str, artists: list[str], duration_ms: int | None, candidate: dict) -> float | None:
    """0..1 confidence that ``candidate`` is the studio recording, or None when it must be excluded."""
    video_title = candidate.get("title") or ""
    channel = candidate.get("channel") or candidate.get("uploader") or ""
    duration = candidate.get("duration")
    if duration_ms and duration and abs(duration - duration_ms / 1000) > DURATION_TOLERANCE:
        return None
    wanted, seen = normalize(title), normalize(video_title)
    for word in UNWANTED:
        if re.search(rf"\b{re.escape(word)}\b", seen) and not re.search(rf"\b{re.escape(word)}\b", wanted):
            return None
    want = tokens(title) | tokens(" ".join(artists[:1]))
    have = tokens(f"{video_title} {channel}")
    recall = len(want & have) / len(want) if want else 0.0
    seq = SequenceMatcher(None, normalize(f"{artists[0] if artists else ''} {title}"), seen).ratio()
    score = 0.65 * recall + 0.35 * seq
    if channel.endswith(" - Topic"):
        score += 0.15
    if artists and normalize(artists[0]).strip() and normalize(artists[0]).strip() in normalize(channel):
        score += 0.1
    if not duration_ms or not duration:
        score -= 0.15
    return min(score, 1.0)


def _run(args: list[str], timeout: float, binary: bool = False) -> bytes | str:
    try:
        done = subprocess.run(args, capture_output=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as error:
        raise StreamTimeout(f"timeout: {args[0]}") from error
    if done.returncode != 0:
        raise StreamError(f"{os.path.basename(args[0])} exit {done.returncode}: {done.stderr.decode(errors='ignore')[-300:]}")
    return done.stdout if binary else done.stdout.decode()


def search(query: str, limit: int = 6) -> list[dict]:
    out = _run([YTDLP, "--flat-playlist", "-J", "--no-cache-dir", "--no-warnings", "--ignore-config",
                f"ytsearch{limit}:{query}"], TIMEOUT / 2)
    return json.loads(out).get("entries") or []


def find_match(title: str, artists: list[str], duration_ms: int | None, isrc: str | None = None) -> Match | None:
    queries = [f"{artists[0] if artists else ''} - {title}".strip(" -")]
    if isrc:
        queries.append(f'"{isrc}"')
    best: Match | None = None
    for query in queries:
        for cand in search(query):
            score = score_candidate(title, artists, duration_ms, cand)
            if score is not None and score >= MIN_SCORE and (not best or score > best.score):
                best = Match(cand["id"], cand.get("title") or "", float(cand.get("duration") or 0), round(score, 3))
        if best and best.score >= 0.8:
            break
    return best


def youtube_video_id(value: str) -> str:
    value = value.strip()
    if VIDEO_ID.fullmatch(value):
        return value
    try:
        url = urlsplit(value)
        if url.scheme in {"http", "https"} and not any(c.isspace() or ord(c) < 32 for c in value):
            host = url.netloc.lower()
            if host in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"} and url.path == "/watch":
                ids = parse_qs(url.query, keep_blank_values=True).get("v", [])
                if len(ids) == 1 and VIDEO_ID.fullmatch(ids[0]):
                    return ids[0]
            if host == "youtu.be" and VIDEO_ID.fullmatch(url.path[1:]):
                return url.path[1:]
    except ValueError:
        pass
    raise ManualVideoError("Enter a YouTube watch link, youtu.be link, or 11-character video ID.")


def _youtube_info(video_id: str) -> dict:
    out = _run([YTDLP, "-j", "--simulate", "-f", "bestaudio/best", "--no-cache-dir", "--no-warnings",
                "--ignore-config", "--no-playlist",
                f"https://www.youtube.com/watch?v={video_id}"], TIMEOUT / 2)
    return json.loads(out.strip().splitlines()[-1])


def manual_video_info(video_id: str) -> dict:
    if not VIDEO_ID.fullmatch(video_id):
        raise ManualVideoError("The saved YouTube video ID is invalid.")
    try:
        info = _youtube_info(video_id)
        duration = float(info.get("duration") or 0)
    except StreamTimeout:
        raise ManualVideoError("YouTube took too long to respond. Try again.") from None
    except (StreamError, OSError, ValueError, TypeError, IndexError, AttributeError):
        raise ManualVideoError("YouTube could not open this video. It may be private, removed, or unavailable.") from None
    if (info.get("id") != video_id or not info.get("url") or info.get("acodec") in (None, "none")
            or info.get("is_live") or not math.isfinite(duration) or duration < 5):
        raise ManualVideoError("This video has no playable audio of at least five seconds.")
    return info


def resolve(video_id: str) -> tuple[str, dict, float]:
    """Media URL, HTTP headers and duration for the best audio-only format. No download."""
    info = _youtube_info(video_id)
    if not info.get("url"):
        raise StreamError("nessun URL audio")
    return info["url"], info.get("http_headers") or {}, float(info.get("duration") or 0)


def window_starts(duration: float) -> list[float]:
    if duration <= WINDOW_SECONDS:
        return [0.0]
    return [max(0.0, min(duration - WINDOW_SECONDS, duration * p - WINDOW_SECONDS / 2)) for p in WINDOW_POSITIONS]


def decode_window(url: str, headers: dict, start: float, seconds: float = WINDOW_SECONDS, rate: int = SAMPLE_RATE) -> np.ndarray:
    args = [FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error"]
    if headers:
        args += ["-headers", "".join(f"{k}: {v}\r\n" for k, v in headers.items())]
    args += ["-ss", f"{start:.2f}", "-t", f"{seconds:.2f}", "-i", url, "-vn", "-ac", "1", "-ar", str(rate), "-f", "f32le", "pipe:1"]
    pcm = _run(args, TIMEOUT, binary=True)
    samples = np.frombuffer(pcm, dtype="<f4").copy()
    if samples.size < rate * 5:
        raise StreamError("finestra audio troppo corta")
    return samples


def windows(url: str, headers: dict, duration: float) -> list[np.ndarray]:
    return [decode_window(url, headers, start) for start in window_starts(duration)]
