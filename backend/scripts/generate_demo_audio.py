"""Synthetic test signals, generated in memory (D018: they are fixtures, never stored).

``python backend/scripts/generate_demo_audio.py OUTDIR`` still writes WAVs for manual checks,
but tests only use the in-memory functions.
"""
from __future__ import annotations

import io
import sys
import wave
from pathlib import Path

import numpy as np


def click_track(bpm: float = 128.0, seconds: float = 30.0, rate: int = 48_000) -> np.ndarray:
    n = int(seconds * rate)
    out = np.zeros(n, dtype=np.float32)
    click = (np.sin(2 * np.pi * 1000 * np.arange(int(0.03 * rate)) / rate) * np.exp(-np.linspace(0, 8, int(0.03 * rate)))).astype(np.float32)
    kick = (np.sin(2 * np.pi * 60 * np.arange(int(0.12 * rate)) / rate) * np.exp(-np.linspace(0, 6, int(0.12 * rate)))).astype(np.float32)
    period = 60.0 / bpm
    t = 0.0
    while t < seconds - 0.2:
        i = int(t * rate)
        out[i:i + kick.size] += 0.8 * kick[: n - i]
        out[i:i + click.size] += 0.4 * click[: n - i]
        t += period
    return np.clip(out, -1, 1)


def tone(freqs: list[float], seconds: float = 30.0, rate: int = 48_000) -> np.ndarray:
    t = np.arange(int(seconds * rate)) / rate
    signal = sum(np.sin(2 * np.pi * f * t) for f in freqs) / len(freqs)
    envelope = np.minimum(1, np.minimum(t * 4, (seconds - t) * 4))
    return (0.5 * signal * envelope).astype(np.float32)


def a_minor_groove(seconds: float = 30.0, rate: int = 48_000) -> np.ndarray:
    return np.clip(0.6 * tone([220.0, 261.63, 329.63], seconds, rate) + click_track(124.0, seconds, rate), -1, 1)


def wav_bytes(signal: np.ndarray, rate: int = 48_000) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(rate)
        stream.writeframes((np.clip(signal, -1, 1) * 32767).astype("<i2").tobytes())
    return buffer.getvalue()


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    for name, sig in {"click-128.wav": click_track(), "sine-440.wav": tone([440.0]), "a-minor-groove.wav": a_minor_groove()}.items():
        (out / name).write_bytes(wav_bytes(sig))
