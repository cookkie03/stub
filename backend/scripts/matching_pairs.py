"""Held-out track x Target pairs as arrays, so rankings can be re-scored without rebuilding profiles.

Each distinct recording sampled from the Targets is hidden (with its twins) from every profile, then compared with
every Target through ``Engine.components``: the numbers are the ones production computes, not a reimplementation.
Nothing here keeps names: Targets are labelled T01, T02... from the largest to the smallest.

    OPENBLAS_NUM_THREADS=1 python backend/scripts/matching_pairs.py --db /private/copy.db --out docs/eval/signals.json
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.app.matching import (  # noqa: E402
    KNN,
    SIGNALS,
    Engine,
    Profile,
    TrackData,
    _cos,
    build_profile,
)

# The hand-set weights in use until D051, on the measures they were set for: what every later ranking is compared with.
BASELINE_WEIGHTS = {"clap": 0.40, "artist": 0.20, "tags": 0.12, "genre": 0.10, "bpm": 0.08, "key": 0.05}
BASELINE = tuple(BASELINE_WEIGHTS)


@dataclass
class Pairs:
    signals: list[str]
    x: np.ndarray           # (tracks, Targets, signals), NaN where the signal has no data on one side
    y: np.ndarray           # (tracks, Targets) bool: the recording belongs to that Target
    sizes: np.ndarray       # tracks per Target
    spread: np.ndarray      # 1 - mean cosine to the centroid: how heterogeneous a Target sounds
    drawn_from: np.ndarray  # index of the Target each recording was sampled from
    recordings: list[str]
    sample: int | None = None  # most recordings drawn per Target
    filed: int = 1             # recordings in at least one Target

    @property
    def labels(self) -> list[str]:
        order = np.argsort(-self.sizes, kind="stable")
        rank = {int(t): i for i, t in enumerate(order)}
        return [f"T{rank[i] + 1:02d}" for i in range(len(self.sizes))]


def _diagnostics(track: TrackData, profile: Profile, category: dict[str, str]) -> dict[str, float]:
    """Parts of the production signals, to see which half carries them. Never used for ranking in the app."""
    out: dict[str, float] = {}
    if track.embedding is not None and profile.matrix is not None and profile.centroid is not None:
        sims = profile.matrix @ track.embedding
        out["clap_nearest"] = float(np.sort(sims)[-KNN:].mean())
        out["clap_centroid"] = float(profile.centroid @ track.embedding)
    for group in ("genre", "mood", "sensation", "era", "technical"):
        mine = {k: v for k, v in track.tags.items() if category.get(k) == group}
        theirs = {k: v for k, v in profile.tags.items() if category.get(k) == group}
        if mine and theirs:
            out[f"tags_{group}"] = _cos(mine, theirs)
    return out


def build_pairs(engine: Engine, sample: int | None = 120, seed: int = 0, hide_twins: bool = True,
                category: dict[str, str] | None = None, cap: int | None = None) -> Pairs:
    """``cap`` keeps at most that many random members per profile: how the ranking degrades when Targets are young."""
    rng = np.random.default_rng(seed)
    targets = engine.targets
    members = [[engine.tracks[m] for m in p.members if m in engine.tracks] for p in targets]
    owners: dict[str, set[int]] = defaultdict(set)
    for t, tracks in enumerate(members):
        for m in tracks:
            owners[m.recording].add(t)
    drawn: dict[str, tuple[TrackData, int]] = {}
    for t, tracks in enumerate(members):
        if len(tracks) < 3:
            continue
        pick = range(len(tracks)) if not sample or len(tracks) <= sample else sorted(rng.choice(len(tracks), sample, replace=False))
        for i in pick:
            drawn.setdefault(tracks[i].recording, (tracks[i], t))
    learned = members
    if cap:
        learned = [m if len(m) <= cap else [m[i] for i in rng.choice(len(m), cap, replace=False)] for m in members]
    full = [build_profile(p.playlist_id, p.name, m) for p, m in zip(targets, learned, strict=True)] if cap else targets
    signals = list(dict.fromkeys([*BASELINE, *SIGNALS])) + ["clap_nearest", "clap_centroid"] + [f"tags_{g}" for g in ("genre", "mood", "sensation", "era", "technical")]
    column = {s: i for i, s in enumerate(signals)}
    x = np.full((len(drawn), len(targets), len(signals)), np.nan, dtype=np.float32)
    y = np.zeros((len(drawn), len(targets)), dtype=bool)
    for n, (recording, (track, _)) in enumerate(drawn.items()):
        for t, profile in enumerate(full):
            y[n, t] = t in owners[recording]
            if y[n, t]:
                kept = [m for m in learned[t] if (m.recording != recording if hide_twins else m.id != track.id)]
                profile = build_profile(profile.playlist_id, profile.name, kept)
            comp = engine.components(track, profile)
            for name, value in {**comp, **_diagnostics(track, profile, category or {})}.items():
                if name in column:
                    x[n, t, column[name]] = value
    spread = []
    for p in targets:
        spread.append(1 - float((p.matrix @ p.centroid).mean()) if p.matrix is not None and p.centroid is not None else np.nan)
    return Pairs(signals, x, y, np.array([len(m) for m in members]), np.array(spread),
                 np.array([t for _, t in drawn.values()]), list(drawn), sample, len(owners))


def score(pairs: Pairs, weights: dict[str, float]) -> np.ndarray:
    """The scoring used before D051 over the whole table: weighted mean of the signals that have data; 0 when none has."""
    w = np.array([weights.get(s, 0.0) for s in pairs.signals])
    present = ~np.isnan(pairs.x)
    total = (present * w).sum(axis=2)
    return np.where(total > 0, (np.nan_to_num(pairs.x) * w).sum(axis=2) / np.where(total > 0, total, 1), 0.0)


def affinity(pairs: Pairs, weights: dict) -> np.ndarray:
    """``Ranked.affinity`` over the whole table, without history."""
    out = np.zeros(pairs.y.shape)
    for name, w in weights["affinity"].items():
        value = pairs.x[:, :, pairs.signals.index(name)]
        out += np.nan_to_num(w["coef"] * (np.clip(value, w["lo"], w["hi"]) - w["mean"]) / w["sd"])
    return out


def ranking_metrics(scores: np.ndarray, y: np.ndarray, rows: np.ndarray | None = None) -> dict[str, float]:
    """top-1 and top-3 hit rate, MRR, and NDCG@5 and recall@3 over every Target the recording belongs to."""
    if rows is not None:
        scores, y = scores[rows], y[rows]
    if not len(scores):
        return {"n": 0}
    order = np.argsort(-scores, axis=1, kind="stable")
    hits = np.take_along_axis(y, order, axis=1)
    first = hits.argmax(axis=1)
    gain = 1 / np.log2(np.arange(2, 7))
    k = min(5, hits.shape[1])
    ideal = np.array([gain[:min(k, m)].sum() for m in y.sum(axis=1)])
    return {"n": len(scores), "top1": float(hits[:, 0].mean()), "top3": float((first < 3).mean()),
            "mrr": float((1 / (first + 1)).mean()), "ndcg5": float(((hits[:, :k] * gain[:k]).sum(axis=1) / ideal).mean()),
            "recall3": float((hits[:, :3].sum(axis=1) / y.sum(axis=1)).mean())}


def owner_ranks(scores: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Rank of every owner among the Targets that are *not* owners (1 = ahead of all of them; ties count half).

    NaN elsewhere. The other owners are left out: being behind another right answer is not an error, and one Target
    that holds most of the library must not turn into a free hit.
    """
    ranks = np.full(scores.shape, np.nan)
    for n, t in zip(*np.nonzero(y), strict=True):
        others = scores[n][~y[n]]
        ranks[n, t] = 1 + (others > scores[n, t]).sum() + 0.5 * (others == scores[n, t]).sum()
    return ranks


def macro_metrics(scores: np.ndarray, y: np.ndarray, rows: np.ndarray | None = None) -> dict[str, float]:
    """hit@1, hit@3 and MRR of each owner against the non-owners, averaged per Target first: every Target weighs the same."""
    if rows is not None:
        scores, y = scores[rows], y[rows]
    ranks = owner_ranks(scores, y)
    has = y.any(axis=0)
    r = ranks[:, has]

    def mean(values):
        return float(np.nanmean(np.nanmean(np.where(np.isnan(r), np.nan, values), axis=0)))

    return {"pairs": int(y.sum()), "hit1": mean(r <= 1.0), "hit3": mean(r <= 3.0), "macro_mrr": mean(1 / r)}


def bootstrap_delta(a: np.ndarray, b: np.ndarray, y: np.ndarray, rounds: int = 500) -> tuple[float, float]:
    """95% interval of macro MRR(b) - macro MRR(a), resampling recordings (the same ones for both rankings)."""
    diff = 1 / owner_ranks(b, y) - 1 / owner_ranks(a, y)
    known, diff = ~np.isnan(diff), np.nan_to_num(diff)
    rng = np.random.default_rng(0)
    deltas = []
    for _ in range(rounds):
        pick = rng.integers(len(y), size=len(y))
        count = known[pick].sum(axis=0)
        deltas.append((diff[pick].sum(axis=0)[count > 0] / count[count > 0]).mean())
    return float(np.percentile(deltas, 2.5)), float(np.percentile(deltas, 97.5))


def study(engine: Engine, category: dict[str, str], sample: int) -> dict:
    """What each signal of the baseline is worth and where it is weak, as aggregates (#7)."""
    weights = BASELINE_WEIGHTS
    pairs = build_pairs(engine, sample, category=category)
    base = score(pairs, weights)

    def result(scores, rows=None):
        return {k: round(v, 3) for k, v in {**ranking_metrics(scores, pairs.y, rows), **macro_metrics(scores, pairs.y, rows)}.items()}

    column = {s: pairs.x[:, :, i] for i, s in enumerate(pairs.signals)}
    known = np.nan_to_num(column["artist"]) > 0
    audio = ~np.isnan(column["clap"]).all(axis=1)
    out = {"targets": len(pairs.sizes), "sizes": sorted((int(s) for s in pairs.sizes), reverse=True),
           "recordings": len(pairs.y), "targets_per_recording": round(float(pairs.y.sum(axis=1).mean()), 2),
           "in_the_largest_target": round(float(pairs.y[:, pairs.sizes.argmax()].mean()), 3),
           "current": result(base), "size_only": result(np.tile(pairs.sizes.astype(float), (len(pairs.y), 1)))}
    out["alone"] = {s: result(score(pairs, {s: 1.0})) for s in pairs.signals}
    out["without"] = {}
    for s in BASELINE:
        other = score(pairs, {**weights, s: 0.0})
        out["without"][s] = {**result(other), "mrr_delta_95": [round(v, 4) for v in bootstrap_delta(base, other, pairs.y)]}
    halves = {"tight": pairs.spread <= np.nanmedian(pairs.spread), "loose": pairs.spread > np.nanmedian(pairs.spread)}
    out["segments"] = {
        "audio analyzed": result(base, audio), "not analyzed": result(base, ~audio),
        "artist already in one of its Targets": result(base, (known & pairs.y).any(axis=1)),
        "artist only in wrong Targets": result(base, known.any(axis=1) & ~(known & pairs.y).any(axis=1)),
        "artist unseen": result(base, ~known.any(axis=1)),
        **{f"from a {k} Target": result(base, np.isin(pairs.drawn_from, np.flatnonzero(m))) for k, m in halves.items()}}
    leaky = build_pairs(engine, sample, hide_twins=False)
    out["twins_left_in_profiles"] = {k: round(v, 3) for k, v in macro_metrics(score(leaky, weights), leaky.y).items()}
    out["profile_size"] = {}
    for cap in (3, 10, 30, 100):
        small = build_pairs(engine, min(sample, 60), cap=cap)
        out["profile_size"][cap] = {k: round(v, 3) for k, v in macro_metrics(score(small, weights), small.y).items()}
    return out


def main() -> None:
    from backend.scripts.eval_matching import real_engine, synthetic_engine

    parser = argparse.ArgumentParser()
    parser.add_argument("--db", help="a private copy of the library; default: the synthetic one")
    parser.add_argument("--sample", type=int, default=120)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    category: dict[str, str] = {}
    if args.db:
        with sqlite3.connect(f"file:{args.db}?mode=ro", uri=True) as db:
            category = dict(db.execute("SELECT tag_name, MAX(category) FROM track_tags GROUP BY tag_name"))
    engine = real_engine(args.db, None) if args.db else synthetic_engine()
    text = json.dumps(study(engine, category, args.sample), indent=2) + "\n"
    if args.out:
        args.out.write_text(text)
    print(text)


if __name__ == "__main__":
    main()
