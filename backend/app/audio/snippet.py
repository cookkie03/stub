"""Listening snippets for the deck: 30 s of a track, streamed to the user's device and never stored (D038).

The YouTube rendition found during analysis (``tracks.ytdlp_video_id``) is resolved to a
signed media URL with ``yt-dlp -j`` and kept only in a small in-memory TTL cache. ``ffmpeg``
reads a window of it with an HTTP range seek and encodes MP3 to its stdout pipe, which is
relayed chunk by chunk to the HTTP response. No file is written, not even to /tmp.
"""
from __future__ import annotations

import subprocess
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator

from . import streamer

SNIPPET_SECONDS = 30
START_FRACTION = 0.40       # past the intro, usually inside the first drop or chorus
FADE_SECONDS = 0.6
URL_TTL = 30 * 60           # signed URLs last hours; refresh well before
CACHE_SIZE = 64
CHUNK = 16 * 1024
MIN_PREPARE_GAP = 2.0       # seconds between two yt-dlp resolutions started by prepare()


class SnippetUnavailable(Exception):
    pass


class UrlCache:
    """video id -> (url, headers, duration), expiring after ``ttl`` seconds. Thread-safe, RAM only."""

    def __init__(self, resolver: Callable[[str], tuple[str, dict, float]], ttl: float = URL_TTL,
                 size: int = CACHE_SIZE, clock: Callable[[], float] = time.monotonic):
        self.resolver, self.ttl, self.size, self.clock = resolver, ttl, size, clock
        self._items: OrderedDict[str, tuple[float, tuple[str, dict, float]]] = OrderedDict()
        self._lock = threading.Lock()
        self._last_prepare = 0.0

    def peek(self, video_id: str) -> tuple[str, dict, float] | None:
        with self._lock:
            hit = self._items.get(video_id)
            if hit and hit[0] > self.clock():
                self._items.move_to_end(video_id)
                return hit[1]
            self._items.pop(video_id, None)
            return None

    def forget(self, video_id: str) -> None:
        with self._lock:
            self._items.pop(video_id, None)

    def get(self, video_id: str) -> tuple[str, dict, float]:
        hit = self.peek(video_id)
        if hit:
            return hit
        try:
            value = self.resolver(video_id)
        except (streamer.StreamError, ValueError, KeyError) as exc:
            raise SnippetUnavailable(str(exc)) from exc
        with self._lock:
            self._items[video_id] = (self.clock() + self.ttl, value)
            self._items.move_to_end(video_id)
            while len(self._items) > self.size:
                self._items.popitem(last=False)
        return value

    def prepare(self, video_id: str) -> bool:
        """Warm the cache for an upcoming card. Rate-limited; returns whether the URL is ready."""
        if self.peek(video_id):
            return True
        with self._lock:
            now = self.clock()
            if now - self._last_prepare < MIN_PREPARE_GAP:
                return False
            self._last_prepare = now
        try:
            self.get(video_id)
        except SnippetUnavailable:
            return False
        return True


cache = UrlCache(lambda vid: streamer.resolve(vid))


def window(duration: float, seconds: int = SNIPPET_SECONDS) -> tuple[float, float]:
    """Start and length of the snippet inside a track of ``duration`` seconds."""
    if duration <= 0:
        return 0.0, float(seconds)
    length = min(float(seconds), duration)
    start = max(0.0, min(duration - length, duration * START_FRACTION))
    return round(start, 2), round(length, 2)


def ffmpeg_args(url: str, headers: dict, start: float, length: float) -> list[str]:
    args = [streamer.FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error"]
    if headers:
        args += ["-headers", "".join(f"{k}: {v}\r\n" for k, v in headers.items())]
    fade_out = max(0.0, length - FADE_SECONDS)
    args += ["-ss", f"{start:.2f}", "-t", f"{length:.2f}", "-i", url, "-vn",
             "-af", f"afade=t=in:d={FADE_SECONDS},afade=t=out:st={fade_out:.2f}:d={FADE_SECONDS}",
             "-ac", "2", "-ar", "44100", "-c:a", "libmp3lame", "-b:a", "128k", "-f", "mp3", "pipe:1"]
    return args


def stream(url: str, headers: dict, duration: float) -> Iterator[bytes]:
    """MP3 bytes of the snippet, straight from ffmpeg's stdout. The process dies with the generator."""
    start, length = window(duration)
    proc = subprocess.Popen(ffmpeg_args(url, headers, start, length), stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        while True:
            chunk = proc.stdout.read(CHUNK)
            if not chunk:
                break
            yield chunk
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.stdout.close()
        proc.wait(timeout=5)
