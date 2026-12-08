"""Tier 1 deterministic features with Essentia DSP: BPM, key/Camelot, loudness, danceability (DFA)."""
from __future__ import annotations

from collections import defaultdict

import numpy as np

DSP_RATE = 44_100
ENHARMONIC = {"Db": "C#", "D#": "Eb", "Gb": "F#", "G#": "Ab", "A#": "Bb", "Cb": "B", "Fb": "E", "E#": "F", "B#": "C"}
CAMELOT_MAJOR = {"B": "1B", "F#": "2B", "C#": "3B", "Ab": "4B", "Eb": "5B", "Bb": "6B", "F": "7B", "C": "8B", "G": "9B",
                 "D": "10B", "A": "11B", "E": "12B"}
CAMELOT_MINOR = {"Ab": "1A", "Eb": "2A", "Bb": "3A", "F": "4A", "C": "5A", "G": "6A", "D": "7A", "A": "8A", "E": "9A",
                 "B": "10A", "F#": "11A", "C#": "12A"}


def canonical_key(key: str | None) -> str | None:
    return ENHARMONIC.get(key, key) if key else None


def camelot(key: str | None, scale: str | None) -> str | None:
    table = {"major": CAMELOT_MAJOR, "minor": CAMELOT_MINOR}.get(scale or "")
    return table.get(canonical_key(key)) if table and key else None


def fold_tempo(bpm: float) -> float:
    while bpm and bpm < 70:
        bpm *= 2
    while bpm >= 200:
        bpm /= 2
    return bpm


def resample(signal: np.ndarray, src: int, dst: int) -> np.ndarray:
    import essentia.standard as es

    if src == dst:
        return signal.astype(np.float32)
    return es.Resample(inputSampleRate=src, outputSampleRate=dst, quality=1)(signal.astype(np.float32))


def features(windows44: list[np.ndarray]) -> dict:
    """Aggregate per-window estimates; windows are mono float32 at 44.1 kHz."""
    import essentia.standard as es

    rhythm = es.RhythmExtractor2013(method="multifeature")
    key_extractor = es.KeyExtractor(profileType="edma", sampleRate=DSP_RATE)
    tempos, confs = [], []
    votes: dict[tuple[str, str], float] = defaultdict(float)
    for w in windows44:
        bpm, _beats, conf, _, _ = rhythm(w)
        if bpm > 0:
            tempos.append(fold_tempo(float(bpm)))
            confs.append(float(conf))
        key, scale, strength = key_extractor(w)
        votes[(key, scale)] += float(strength)
    joined = np.concatenate(windows44).astype(np.float32)
    stereo = es.StereoMuxer()(joined, joined)
    _m, _s, integrated, lra = es.LoudnessEBUR128(sampleRate=DSP_RATE)(stereo)
    dfa, _ = es.Danceability(sampleRate=DSP_RATE)(joined)
    (key, scale), strength = max(votes.items(), key=lambda kv: kv[1]) if votes else ((None, None), 0.0)
    bpm = float(np.median(tempos)) if tempos else None
    return {
        "bpm": round(bpm, 1) if bpm else None,
        "bpm_confidence": round(float(np.mean(confs)), 3) if confs else None,
        "musical_key": canonical_key(key),
        "scale": scale,
        "camelot_key": camelot(key, scale),
        "key_strength": round(strength / max(1, len(windows44)), 3),
        "loudness_lufs": round(float(integrated), 2),
        "loudness_range_lra": round(float(lra), 2),
        "danceability_dfa": round(min(1.0, float(dfa) / 3.0), 3),
    }
