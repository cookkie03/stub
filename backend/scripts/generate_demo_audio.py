"""Genera tre brevi clip originali per verificare upload, storage e classificazione locale."""
from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

SAMPLE_RATE = 22_050
DURATION = 8
OUTPUT = Path(__file__).resolve().parents[2] / "fixtures" / "audio"


def write_clip(filename: str, frequencies: list[float]) -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    frames = []
    for index in range(SAMPLE_RATE * DURATION):
        time = index / SAMPLE_RATE
        envelope = min(1, time * 3, (DURATION - time) * 3)
        value = sum(math.sin(2 * math.pi * frequency * time) for frequency in frequencies) / len(frequencies)
        frames.append(struct.pack("<h", int(value * envelope * 10_000)))
    with wave.open(str(OUTPUT / filename), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(SAMPLE_RATE)
        stream.writeframes(b"".join(frames))


for name, frequencies in {
    "golden-sunset-demo.wav": [220, 277.18, 329.63],
    "club-groove-demo.wav": [55, 110, 220],
    "slow-emotive-night-demo.wav": [174.61, 220, 261.63],
}.items():
    write_clip(name, frequencies)
