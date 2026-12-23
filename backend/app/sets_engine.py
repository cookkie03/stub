"""Sets engine (D058, docs/SETS.md): choose tracks for a brief and put them in an order. numpy only, no database writes.

The weights are a starting point chosen by hand. Nothing but docs/eval/sequencing supports them yet.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass

import numpy as np

from . import feedback
from .matching import EMBEDDING_MODEL

VERSION = "sets-1"
SIGNALS = ("tempo", "key", "sound", "mood", "genre")
JOINS = {  # weights in the order of SIGNALS, then how much the shape counts
    "smooth": ((0.35, 0.25, 0.20, 0.10, 0.10), 0.30),
    "even": ((0.27, 0.20, 0.25, 0.13, 0.15), 0.45),
    "loose": ((0.12, 0.08, 0.40, 0.15, 0.25), 0.60),
}
SHAPES = {  # intensity asked for at 0, 25, 50, 75 and 100% of the set
    "warm": (0.05, 0.25, 0.5, 0.75, 0.95), "night": (0.1, 0.4, 0.75, 1, 0.35), "peak": (0.6, 0.95, 0.65, 1, 0.8),
    "down": (0.9, 0.7, 0.5, 0.25, 0.05), "free": None,
}
SAME_ARTIST = 0.5     # added to a join between two tracks that share an artist
TWO_APART = 0.15      # the same, with one track in between
DOUBLE_TIME = 0.25    # added when the tempos only meet at half or double time
FIT = 0.4             # weight of how far a track is from the brief
TWIN = 0.97           # sound similarity above which two tracks count as the same thing
RESERVE = 1.5
MAX_TRACKS = 150
ROUGH = 0.44
UNKNOWN = 0.5


def rank(values) -> np.ndarray:
    v = np.asarray(values, float)
    if not len(v):
        return v
    known = v[~np.isnan(v)]
    filled = np.where(np.isnan(v), np.median(known) if len(known) else 0, v)
    order = np.empty(len(v))
    order[np.argsort(filled, kind="stable")] = np.arange(len(v))
    _, inverse, counts = np.unique(filled, return_inverse=True, return_counts=True)
    return (np.bincount(inverse, order) / counts)[inverse] / max(1, len(v) - 1)  # equal values share a rank


@dataclass
class Library:
    """Every track of the user's playlists, column by column. Unknown figures are NaN, or 0 for key numbers."""
    ids: list[str]
    titles: list[str]
    artists: list[str]
    names: list[tuple[str, ...]]        # artist names, for limits and spacing
    recordings: list[str]
    durations: np.ndarray
    bpm: np.ndarray
    key: np.ndarray                     # 1..12, 0 unknown
    minor: np.ndarray
    trust: np.ndarray                   # of the key, 0..1
    intensity: np.ndarray               # rank in the library
    genre: np.ndarray
    embedding: np.ndarray               # zero rows when missing
    heard: np.ndarray                   # analyzed, with a tempo and a sound
    tags: list[dict[str, float]]
    scale: tuple[float, float]          # sound similarity at the 5th and 99th percentile

    def __post_init__(self):
        self.at = {t: i for i, t in enumerate(self.ids)}


def load(db: sqlite3.Connection, user_id: str) -> Library:
    rows = db.execute("""SELECT t.id, t.title, t.artists, t.artists_json, t.isrc, t.duration_ms, f.bpm, f.camelot_key, f.key_strength,
            f.loudness_lufs, f.genres_json, f.moods_json, e.embedding
        FROM tracks t LEFT JOIN track_audio_features f ON f.track_id=t.id
        LEFT JOIN track_embeddings e ON e.track_id=t.id AND e.model_name=?
        WHERE EXISTS (SELECT 1 FROM playlist_items i JOIN playlists p ON p.id=i.playlist_id WHERE i.track_id=t.id AND p.spotify_user_id=?)
        ORDER BY t.id""", (EMBEDDING_MODEL, user_id)).fetchall()
    n = len(rows)
    at = {r["id"]: i for i, r in enumerate(rows)}
    moods = [json.loads(r["moods_json"] or "{}") for r in rows]

    def mood(name: str) -> list[float]:
        return [m.get(name, np.nan) for m in moods]

    raw = (rank([np.nan if r["loudness_lufs"] is None else r["loudness_lufs"] for r in rows]) + rank(mood("aggressive"))
           + rank(mood("party")) + 1 - rank(mood("relaxed")))
    scores = [json.loads(r["genres_json"] or "[]") for r in rows]
    index = {g: i for i, g in enumerate(sorted({g["label"] for s in scores for g in s}))}
    genre = np.zeros((n, max(1, len(index))), np.float32)
    for i, s in enumerate(scores):
        for g in s:
            genre[i, index[g["label"]]] = g["score"]
    genre /= np.maximum(np.linalg.norm(genre, axis=1, keepdims=True), 1e-9)
    dim = next((len(r["embedding"]) // 4 for r in rows if r["embedding"]), 1)
    embedding = np.zeros((n, dim), np.float32)
    for i, r in enumerate(rows):
        if r["embedding"] and len(r["embedding"]) == dim * 4:
            embedding[i] = np.frombuffer(r["embedding"], "<f4")
    bpm = np.array([r["bpm"] or np.nan for r in rows], float)
    sounds = np.flatnonzero(embedding.any(axis=1))
    scale = (0.0, 1.0)
    if len(sounds) > 1:
        pairs = np.random.default_rng(15).choice(sounds, (20_000, 2))
        pairs = pairs[pairs[:, 0] != pairs[:, 1]]
        low, high = np.percentile((embedding[pairs[:, 0]] * embedding[pairs[:, 1]]).sum(1), [5, 99])
        scale = (float(low), float(max(high, low + 1e-3)))
    recordings = [(r["isrc"] or "").upper() or r["id"] for r in rows]
    tags: list[dict[str, float]] = [{} for _ in rows]
    for track_id, tag, confidence in db.execute("""SELECT track_id, tag_name, MAX(confidence) FROM track_tags
            WHERE model_source != 'essentia' GROUP BY track_id, tag_name"""):
        if track_id in at:
            tags[at[track_id]][tag] = float(confidence)
    said = feedback.current(db, user_id).tags  # a tag the user called wrong stops counting, here as in the matching
    for i, recording in enumerate(recordings) if said else ():
        for tag, verdict in said.get(recording, {}).items():
            if verdict == "right":
                tags[i][tag] = 1.0
            else:
                tags[i].pop(tag, None)
    keys = [r["camelot_key"] or "" for r in rows]
    return Library(
        ids=[r["id"] for r in rows], titles=[r["title"] for r in rows], artists=[r["artists"] or "" for r in rows],
        names=[tuple(a.get("name") or "" for a in json.loads(r["artists_json"] or "[]")) for r in rows], recordings=recordings,
        durations=np.array([r["duration_ms"] or 0 for r in rows], float), bpm=bpm,
        key=np.array([int(k[:-1]) if k[:-1].isdigit() else 0 for k in keys], int), minor=np.array([k.endswith("A") for k in keys], bool),
        trust=np.clip((np.array([r["key_strength"] or 0 for r in rows], float) - 0.2) / 0.5, 0.3, 1),
        intensity=rank(raw), genre=genre, embedding=embedding, heard=~np.isnan(bpm) & embedding.any(axis=1), tags=tags, scale=scale)


def parts(lib: Library, a, b) -> dict[str, np.ndarray]:
    """Every pair of ``a`` by ``b``, one matrix per signal, each from 0 (easy) to 1 (hard). A part nobody knows costs 0.5."""
    a, b = np.asarray(a, int), np.asarray(b, int)

    def ramp(gap):  # free up to 1%, worst from 8%
        return np.clip((2 ** np.abs(gap) - 1.01) / 0.07, 0, 1)

    lg = np.log2(lib.bpm)
    gap = lg[b][None] - lg[a][:, None]
    straight, folded = ramp(gap), np.minimum(ramp(gap - 1), ramp(gap + 1)) + DOUBLE_TIME
    tempo = np.nan_to_num(np.minimum(straight, folded).clip(0, 1), nan=UNKNOWN)
    step = np.abs(lib.key[a][:, None] - lib.key[b][None])
    step = np.minimum(step, 12 - step)
    same = lib.minor[a][:, None] == lib.minor[b][None]
    clash = np.where(same, np.select([step == 0, step == 1, step == 2], [0, 0.2, 0.6], 1),
                     np.select([step == 0, step == 1], [0.2, 0.6], 1))
    trust = np.minimum(lib.trust[a][:, None], lib.trust[b][None])
    known = (lib.key[a] > 0)[:, None] & (lib.key[b] > 0)[None]
    key = np.where(known, clash * trust + UNKNOWN * (1 - trust), UNKNOWN)
    both = lib.embedding[a].any(axis=1)[:, None] & lib.embedding[b].any(axis=1)[None]
    cos = lib.embedding[a] @ lib.embedding[b].T
    sound = np.where(both, np.clip((lib.scale[1] - cos) / (lib.scale[1] - lib.scale[0]), 0, 1), UNKNOWN)
    measured = lib.heard[a][:, None] & lib.heard[b][None]
    mood = np.where(measured, np.clip(np.abs(lib.intensity[a][:, None] - lib.intensity[b][None]) / 0.5, 0, 1), UNKNOWN)
    styled = lib.genre[a].any(axis=1)[:, None] & lib.genre[b].any(axis=1)[None]
    genre = np.where(styled, 1 - np.clip(lib.genre[a] @ lib.genre[b].T, 0, 1), UNKNOWN)
    who = [set(n for n in lib.names[i] if n) for i in b]
    artist = np.array([[bool(set(lib.names[i]) & w) for w in who] for i in a], bool).reshape(len(a), len(b))
    return {"tempo": tempo, "key": key, "sound": sound, "mood": mood, "genre": genre, "artist": artist,
            "half": np.nan_to_num(folded, nan=9) < np.nan_to_num(straight, nan=9), "sure": known & (trust > 0.5), "measured": measured}


def weigh(p: dict[str, np.ndarray], joins: str) -> np.ndarray:
    return sum(w * p[k] for w, k in zip(JOINS[joins][0], SIGNALS, strict=True))


def asked(shape: str, n: int) -> np.ndarray | None:
    points = SHAPES[shape]
    return None if points is None else np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(points)), points)


class Problem:
    """A pool of candidates, ``n`` places and the pinned tracks. Orders list only the free tracks: the first ones fill the
    open places and the rest wait in reserve, so no move of the search can shift a pin."""

    def __init__(self, lib: Library, pool: list[int], n: int, brief: dict, off: np.ndarray, pins: dict[int, int] | None = None):
        p = parts(lib, pool, pool)
        raw = weigh(p, brief["joins"])
        self.n, self.pins = n, pins or {}  # place -> index in the pool
        self.pair = raw + raw * raw / 2 + SAME_ARTIST * p["artist"]  # one rough join costs more than two half-rough ones
        self.pair2 = TWO_APART * p["artist"]
        want = asked(brief["shape"], n)
        self.place = np.repeat(FIT * np.asarray(off, float)[:, None], n, 1)
        if want is not None:
            self.place += JOINS[brief["joins"]][1] * np.abs(rank(lib.intensity[pool])[:, None] - want[None])
        taken = set(self.pins.values())
        self.free = np.array([i for i in range(len(pool)) if i not in taken], int)
        self.open = np.array([i for i in range(n) if i not in self.pins], int)

    def whole(self, orders: np.ndarray) -> np.ndarray:
        orders = np.atleast_2d(orders)
        out = np.empty((len(orders), self.n), int)
        out[:, self.open] = orders[:, :len(self.open)]
        for place, track in self.pins.items():
            out[:, place] = track
        return out

    def cost(self, orders: np.ndarray) -> np.ndarray:
        o = self.whole(orders)
        joins = self.pair[o[:, :-1], o[:, 1:]].sum(1) + self.pair2[o[:, :-2], o[:, 2:]].sum(1)
        return joins / max(1, self.n - 1) + self.place[o, np.arange(self.n)].mean(1)

    def greedy(self) -> np.ndarray:
        left, order, before = set(self.free.tolist()), [], None
        for place in range(self.n):
            if place in self.pins:
                before = self.pins[place]
                continue
            best = min(left, key=lambda j: self.place[j, place] + (self.pair[before, j] if before is not None else 0))
            left.discard(best)
            order.append(best)
            before = best
        return np.array([*order, *sorted(left)], int)


def _neighbours(o: np.ndarray, m: int, rng: np.random.Generator, count: int) -> np.ndarray:
    """``count`` small changes of an order whose first ``m`` entries are in the set."""
    out = np.repeat(o[None], count, 0)
    kinds = rng.integers(0, 4 if len(o) > m else 3, count) if m > 1 else np.full(count, 3)
    picks = rng.random((count, 3))
    for k, kind in enumerate(kinds):
        i, j = int(picks[k, 0] * m), int(picks[k, 1] * m)
        if kind == 0:
            i, j = min(i, j), max(i, j)
            out[k, i:j + 1] = o[i:j + 1][::-1]
        elif kind == 1:
            size = min(1 + int(picks[k, 2] * 3), m - 1)
            i = int(picks[k, 0] * (m - size + 1))
            rest = np.concatenate([o[:i], o[i + size:m]])
            to = int(picks[k, 1] * (len(rest) + 1))
            out[k, :m] = np.concatenate([rest[:to], o[i:i + size], rest[to:]])
        elif kind == 2:
            out[k, i], out[k, j] = o[j], o[i]
        else:
            r = m + int(picks[k, 1] * (len(o) - m))
            out[k, i], out[k, r] = o[r], o[i]
    return out


def steps_for(n: int) -> int:
    """A fixed number of steps, not a time budget: the same brief and seed give the same set on any machine."""
    return 500 + 12 * n


def search(problem: Problem, seed: int, steps: int | None = None, batch: int = 40) -> np.ndarray:
    """Simulated annealing over reversals, moved blocks, swaps and trades with the reserve. Keeps the best order seen."""
    rng = np.random.default_rng(seed)
    m, steps = len(problem.open), steps or steps_for(problem.n)
    current = problem.greedy()
    if m == 0 or (m == 1 and len(current) == 1):
        return problem.whole(current)[0]
    cost = float(problem.cost(current)[0])
    best, low = current, cost
    for k in range(steps):
        done = k / steps
        heat = 0.02 * (1 - done / 0.85) ** 2 if done < 0.85 else 0
        tries = _neighbours(current, m, rng, batch)
        costs = problem.cost(tries)
        i = int(np.argmin(costs))
        if costs[i] < cost or (heat and rng.random() < np.exp((cost - costs[i]) / heat)):
            current, cost = tries[i], float(costs[i])
            if cost < low:
                best, low = current, cost
    return problem.whole(best)[0]


# ----- choosing -----------------------------------------------------------------------------------------------------------

@dataclass
class Limit:
    key: str        # field of the brief to loosen
    label: str
    keep: np.ndarray


def limits(lib: Library, brief: dict, categories: dict[str, str], inside: set[str] | None) -> list[Limit]:
    """The hard limits of a brief as masks over the library. They are counted, and never relaxed."""
    out = [Limit("heard", "Not analyzed yet", lib.heard)]
    if inside is not None:
        out.append(Limit("only", "Outside the chosen playlists", np.array([t in inside for t in lib.ids], bool)))
    if brief["bpm_min"] or brief["bpm_max"]:
        low, high = brief["bpm_min"] or 0, brief["bpm_max"] or 999
        with np.errstate(invalid="ignore"):
            out.append(Limit("bpm", "Outside the tempo range", (lib.bpm >= low) & (lib.bpm <= high)))
    groups: dict[str, set[str]] = {}
    for tag in brief["want"]:
        groups.setdefault(categories.get(tag, "tag"), set()).add(tag)
    if groups:  # like the Library filters: any of the genres, and any of the moods
        out.append(Limit("want", "Without the tags you want", np.array([all(g & t.keys() for g in groups.values()) for t in lib.tags], bool)))
    if brief["avoid"]:
        avoid = set(brief["avoid"])
        out.append(Limit("avoid", "With a tag you leave out", np.array([not avoid & t.keys() for t in lib.tags], bool)))
    if brief["out_artists"] or brief["out_tracks"]:
        names = {n.casefold() for n in brief["out_artists"]}
        gone = {lib.recordings[lib.at[t]] for t in brief["out_tracks"] if t in lib.at}
        out.append(Limit("out", "Artists and tracks you left out", np.array(
            [r not in gone and not any(n.casefold() in names for n in who) for r, who in zip(lib.recordings, lib.names, strict=True)], bool)))
    return out


def fit(lib: Library, brief: dict, members: dict[int, list[int]], sentence: np.ndarray | None) -> np.ndarray:
    """How far each track is from the brief: 0 the closest of the library, 1 the furthest. Ranks, so parts can be averaged."""
    found = []
    if members:  # with several Targets a track has to suit one of them, not their average
        close = []
        for ix in members.values():
            ix = np.array([i for i in ix if lib.heard[i]], int)
            if not len(ix):
                continue
            own = np.zeros(len(lib.ids), bool)
            own[ix] = True
            centre = lib.embedding[ix].mean(0)
            near = lib.embedding @ lib.embedding[ix].T
            near[ix, np.arange(len(ix))] = -1  # a member is not its own neighbour
            k = min(5, len(ix))
            nearest = np.partition(near, -k, axis=1)[:, -k:].mean(1)
            style = lib.genre @ lib.genre[ix].mean(0)
            score = 0.4 * rank(lib.embedding @ centre) + 0.4 * rank(nearest) + 0.2 * rank(style) + 0.05 * own
            close.append(score)
        if close:
            found.append(rank(np.max(close, axis=0)))
    if sentence is not None:
        found.append(rank(lib.embedding @ sentence))
    if brief["want"]:
        found.append(rank([sum(t.get(w, 0) for w in brief["want"]) for t in lib.tags]))
    return 1 - np.mean(found, axis=0) if found else np.zeros(len(lib.ids))


def choose(lib: Library, brief: dict, allowed: np.ndarray, off: np.ndarray, wanted: int, pins: list[int]) -> list[int]:
    """Pinned tracks first, then the closest to the brief: one per recording, no near-twins, at most N per artist."""
    chosen, count, seen = [], {}, set()
    sounds = np.zeros((wanted + len(pins), lib.embedding.shape[1]), np.float32)

    def take(i: int) -> None:
        sounds[len(chosen)] = lib.embedding[i]
        chosen.append(i)
        seen.add(lib.recordings[i])
        for name in lib.names[i]:
            count[name] = count.get(name, 0) + 1

    for i in pins:
        take(i)
    for i in np.lexsort((np.arange(len(off)), off)):
        if len(chosen) >= wanted:
            break
        if not allowed[i] or lib.recordings[i] in seen or any(count.get(n, 0) >= brief["per_artist"] for n in lib.names[i]):
            continue
        if chosen and float((sounds[:len(chosen)] @ lib.embedding[i]).max()) > TWIN:
            continue
        take(int(i))
    return chosen


def places(pins: list[tuple[int, int]], n: int) -> dict[int, int]:
    """Where pinned tracks stay when the length changes: in order, and as close as possible to where they were."""
    out, last = {}, n
    for place, track in sorted(pins, reverse=True):
        last = min(place, last - 1)
        out[last] = track
    return out


@dataclass
class Built:
    order: list[int]
    cost: float
    wanted: int


def track_count(lib: Library, minutes: int, near: list[int]) -> int:
    lengths = lib.durations[near][lib.durations[near] > 0] if near else np.array([])
    each = float(lengths.mean()) if len(lengths) else 270_000.0
    return int(np.clip(round(minutes * 60_000 / each), 2, MAX_TRACKS))


def build(lib: Library, brief: dict, allowed: np.ndarray, off: np.ndarray, seed: int, pins: list[tuple[int, int]]) -> Built:
    pinned = [t for _, t in sorted(pins)]
    near = [int(i) for i in np.argsort(np.where(allowed, off, 9), kind="stable")[:100] if allowed[i]]
    wanted = max(track_count(lib, brief["minutes"], near), len(pinned))
    pool = choose(lib, brief, allowed, off, max(int(np.ceil(wanted * RESERVE)), len(pinned)), pinned)
    n = min(wanted, len(pool))
    if n == 0:
        return Built([], 0.0, wanted)
    if n == 1:
        return Built(pool, 0.0, wanted)
    index = {t: i for i, t in enumerate(pool)}
    local = off[pool]
    problem = Problem(lib, pool, n, brief, local, {p: index[t] for p, t in places(pins, n).items()})
    order = search(problem, seed)
    o = order[None]
    joins = problem.pair[o[:, :-1], o[:, 1:]].sum() + problem.pair2[o[:, :-2], o[:, 2:]].sum()
    return Built([pool[i] for i in order], float(joins / (n - 1) + problem.place[order, np.arange(n)].mean()), wanted)
