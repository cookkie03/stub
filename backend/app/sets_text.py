"""The free sentence of a set (D058): read once by the CLAP text model, then kept.

A new sentence takes 20 to 45 s on the production host, because the model is loaded in a child process that goes away
afterwards (D029). So it is read in the background, one at a time, and the screen says so. It only ranks tracks.
"""
from __future__ import annotations

import logging
import threading

import numpy as np

from .audio import models

log = logging.getLogger(__name__)
MAX_LENGTH = 200
_lock = threading.Lock()        # one child process at a time: each needs about 1.5 GB
_guard = threading.Lock()
_state: dict[str, str] = {}     # sentence -> reading | failed


def clean(text: str) -> str:
    return " ".join(text.split())[:MAX_LENGTH]


# The two seams tests and the e2e server replace.
def available() -> bool:
    return models.clap_enabled() and models.CLAP_CKPT.exists()


def read(text: str) -> np.ndarray:
    return models.clap_text([text])[0]


def is_kept(text: str) -> bool:
    return models._text_cache_path([text]).exists()


def status(text: str) -> str:
    """ready, reading, failed, unavailable, or new (nobody asked for it yet)."""
    text = clean(text)
    if is_kept(text):
        return "ready"
    if not available():
        return "unavailable"
    with _guard:
        return _state.get(text, "new")


def start(text: str) -> str:
    text = clean(text)
    state = status(text)
    if state not in ("new", "failed"):
        return state
    with _guard:
        if _state.get(text) == "reading":
            return "reading"
        _state[text] = "reading"
    threading.Thread(target=_run, args=(text,), daemon=True, name="set-sentence").start()
    return "reading"


def _run(text: str) -> None:
    try:
        with _lock:
            read(text)
        with _guard:
            _state.pop(text, None)
    except Exception:  # the child can die of anything, memory included: the brief says it failed and offers to go on without
        log.exception("reading the sentence of a set failed")
        with _guard:
            _state[text] = "failed"


def vector(text: str) -> np.ndarray | None:
    text = clean(text)
    return read(text) if text and status(text) == "ready" else None
