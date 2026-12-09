"""Tier 1 Essentia EffNet heads (genres, moods, voice/instrumental, danceability) and Tier 2 CLAP (D021).

Models load lazily, once per worker process. Paths come from ``CURATOR_MODELS_DIR``.
"""
from __future__ import annotations

import hashlib
import json
import os
from functools import cache
from pathlib import Path

import numpy as np

MODELS_DIR = Path(os.getenv("CURATOR_MODELS_DIR", str(Path(__file__).resolve().parents[3] / ".models")))
ESSENTIA_DIR = MODELS_DIR / "essentia"
CLAP_CKPT = Path(os.getenv("CURATOR_CLAP_CKPT", str(MODELS_DIR / "laion" / "clap-music-slim.pt")))
EFFNET_RATE = 16_000
CLAP_RATE = 48_000
HEADS = {  # name -> (positive class index)
    "voice_instrumental": 0,  # classes: instrumental, voice -> P(instrumental)
    "danceability": 0,        # danceable, not_danceable
    "mood_happy": 0, "mood_sad": 1, "mood_relaxed": 1, "mood_aggressive": 0, "mood_party": 1,
}


def clap_enabled() -> bool:
    return os.getenv("CURATOR_CLAP", "1") not in {"0", "false", "no"}


@cache
def _effnet():
    import essentia
    import essentia.standard as es

    essentia.log.warningActive = False  # "No network created" spam on every TF call
    essentia.log.infoActive = False  # one line per loaded graph, per process

    # bs1: same weights as bs64 without padding every window to 64 patches; 17% faster, 1/3 of the transient (D029)
    return es.TensorflowPredictEffnetDiscogs(graphFilename=str(ESSENTIA_DIR / "discogs-effnet-bs1-1.pb"),
                                             output="PartitionedCall:1", batchSize=1)


@cache
def _genre_head():
    import essentia.standard as es

    labels = json.loads((ESSENTIA_DIR / "genre_discogs400-discogs-effnet-1.json").read_text())["classes"]
    model = es.TensorflowPredict2D(graphFilename=str(ESSENTIA_DIR / "genre_discogs400-discogs-effnet-1.pb"),
                                   input="serving_default_model_Placeholder", output="PartitionedCall:0")
    return model, labels


@cache
def _head(name: str):
    import essentia.standard as es

    return es.TensorflowPredict2D(graphFilename=str(ESSENTIA_DIR / f"{name}-discogs-effnet-1.pb"), output="model/Softmax")


EFFNET_CHUNK = 30 * 16000  # one streamed window at a time, so no patch straddles two windows


def effnet(audio16: np.ndarray) -> dict:
    model = _effnet()
    chunks = [audio16[i:i + EFFNET_CHUNK].astype(np.float32) for i in range(0, len(audio16), EFFNET_CHUNK)]
    emb = np.vstack([np.asarray(model(c)) for c in chunks if len(c) >= 16000])  # patches never straddle two windows
    _trim()
    genre_model, labels = _genre_head()
    genre = np.asarray(genre_model(emb)).mean(axis=0)
    top = np.argsort(-genre)[:5]
    heads = {name: float(np.asarray(_head(name)(emb)).mean(axis=0)[idx]) for name, idx in HEADS.items()}
    return {
        "genres": [{"label": labels[i], "score": round(float(genre[i]), 4)} for i in top],
        "instrumentalness": round(heads.pop("voice_instrumental"), 4),
        "danceability": round(heads.pop("danceability"), 4),
        "moods": {k.removeprefix("mood_"): round(v, 4) for k, v in heads.items()},
    }


TEXT_PREFIXES = ("text_branch.", "text_transform.", "text_projection.")
AUDIO_PREFIXES = ("audio_branch.", "audio_transform.", "audio_projection.")


def _load_clap(text: bool):
    """Original LAION music checkpoint (D027): the HF port of larger_clap_music ships untrained weights.

    The analysis process never runs text inference, so it drops the RoBERTa branch before
    loading weights (about 500 MB less RSS, D029). Text embeddings come from :func:`clap_text`.
    """
    import laion_clap
    import torch

    torch.set_num_threads(max(1, min(2, os.cpu_count() or 1)))
    import clap_module.model as clap_model  # on sys.path once laion_clap is imported
    from transformers import RobertaConfig, RobertaModel

    class _ConfigOnly:  # laion-clap would download ~500 MB of RoBERTa weights that the checkpoint overwrites
        @staticmethod
        def from_pretrained(name, *args, **kwargs):
            return RobertaModel(RobertaConfig.from_pretrained(name))

    original, clap_model.RobertaModel = clap_model.RobertaModel, _ConfigOnly
    try:
        module = laion_clap.CLAP_Module(enable_fusion=False, amodel="HTSAT-base")
    finally:
        clap_model.RobertaModel = original
    state = torch.load(CLAP_CKPT, map_location="cpu", weights_only=True, mmap=True)
    state.pop("text_branch.embeddings.position_ids", None)
    # Each process keeps only the branch it uses: audio for the worker, text for the vocabulary child.
    drop = TEXT_PREFIXES if not text else AUDIO_PREFIXES
    for prefix in drop:
        name = prefix.rstrip(".")
        if hasattr(module.model, name):
            setattr(module.model, name, torch.nn.Identity())
    state = {k: v for k, v in state.items() if not k.startswith(drop)}
    missing = [k for k in module.model.load_state_dict(state, strict=False, assign=True).missing_keys
               if not k.startswith(drop) and not k.endswith("position_ids")]
    if missing:  # every weight we keep must come from the checkpoint, none left at random init
        raise RuntimeError(f"checkpoint CLAP incompleto: {missing[:5]}")
    del state
    module.model.eval()
    _trim()
    return module


def _trim() -> None:
    """Return freed heap pages (the discarded random-init text branch) to the OS. glibc only."""
    try:
        import ctypes

        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass


@cache
def _clap():
    return _load_clap(text=False)


def _unit(x: np.ndarray) -> np.ndarray:
    norm = np.linalg.norm(x, axis=-1, keepdims=True)
    return x / np.where(norm == 0, 1, norm)


CLAP_CROP = 10 * CLAP_RATE  # HTSAT-base sees 10 s; longer inputs would be cropped at random


def clap_crops(windows48: list[np.ndarray]) -> list[np.ndarray]:
    """Deterministic centred 10 s crop of each window (zero-padded when shorter)."""
    crops = []
    for w in windows48:
        if len(w) >= CLAP_CROP:
            start = (len(w) - CLAP_CROP) // 2
            crops.append(w[start:start + CLAP_CROP])
        else:
            crops.append(np.pad(w, (0, CLAP_CROP - len(w))))
    return [c.astype(np.float32) for c in crops]


def clap_audio(windows48: list[np.ndarray]) -> np.ndarray:
    """One crop at a time keeps activation memory low (RSS budget, D029)."""
    import torch

    module = _clap()
    feats = []
    with torch.inference_mode():
        for crop in clap_crops(windows48):
            feats.append(module.get_audio_embedding_from_data(x=crop[None, :], use_tensor=False)[0])
    return _unit(_unit(np.stack(feats)).mean(axis=0)).astype("<f4")


def _text_cache_path(prompts: list[str]) -> Path:
    digest = hashlib.sha256("\n".join([CLAP_CKPT.name, *prompts]).encode()).hexdigest()[:16]
    return Path(os.getenv("CURATOR_DATA_DIR", "data")) / "cache" / f"clap-text-{digest}.npy"


def _compute_text(prompts: list[str], out: str) -> None:
    """Runs in a short-lived child: the text branch never lives in the analysis process."""
    import torch

    module = _load_clap(text=True)
    with torch.inference_mode():
        parts = [module.get_text_embedding(prompts[i:i + 16], use_tensor=False) for i in range(0, len(prompts), 16)]
    target = Path(out)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp.npy")
    np.save(tmp, _unit(np.concatenate(parts)).astype("<f4"))
    tmp.replace(target)


def clap_text(prompts: list[str]) -> np.ndarray:
    """Unit text embeddings for the vocabulary, cached on disk by prompt hash (text vectors, not audio)."""
    path = _text_cache_path(list(prompts))
    if not path.exists():
        import multiprocessing

        proc = multiprocessing.get_context("spawn").Process(target=_compute_text, args=(list(prompts), str(path)))
        proc.start()
        proc.join(600)
        if proc.exitcode != 0 or not path.exists():
            raise RuntimeError(f"calcolo embedding testo CLAP fallito (exit {proc.exitcode})")
    return np.load(path)


def zero_shot(audio_embedding: np.ndarray, vocabulary: list[dict], scale: float = 30.0) -> list[dict]:
    """Per-category softmax over the vocabulary; keeps tags that clearly stand out in their category."""
    if not vocabulary:
        return []
    try:
        text = clap_text([v["prompt"] for v in vocabulary])
    except Exception:  # no text embeddings -> no zero-shot tags; features and embedding are still stored
        return []
    sims = text @ audio_embedding
    out = []
    by_cat: dict[str, list[int]] = {}
    for i, v in enumerate(vocabulary):
        by_cat.setdefault(v["category"], []).append(i)
    for category, idx in by_cat.items():
        logits = sims[idx] * scale
        probs = np.exp(logits - logits.max())
        probs /= probs.sum()
        floor = 0.6 if len(idx) <= 2 else max(0.15, 1.8 / len(idx))
        order = np.argsort(-probs)[:3]
        for j in order:
            if probs[j] >= floor:
                tag = vocabulary[idx[j]]
                out.append({"tag": tag["tag_name"], "category": category, "confidence": round(float(probs[j]), 4),
                            "similarity": round(float(sims[idx[j]]), 4)})
    return out
