"""Fit the matching weights and curves on held-out playlist membership, and measure the alternatives (D051).

    OPENBLAS_NUM_THREADS=1 python backend/scripts/fit_matching.py --db /private/copy.db --out docs/eval/calibration.json [--write]

Each sampled recording is hidden, twins included, from every Target. A listwise logistic model learns to put its Targets
ahead of the others; a second logistic turns the affinity into probabilities. Every number reported is out of fold: folds
split recordings, and the curves are fitted on affinities the ranker had not seen. Sampling favours small Targets, so
probabilities are weighted back to the library's real proportions. ``--write`` updates ``matching_weights.json``.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import date
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.app.matching import AUDIO, SIGNALS, WEIGHTS_FILE, load_weights  # noqa: E402
from backend.scripts.matching_pairs import (  # noqa: E402
    BASELINE_WEIGHTS,
    Pairs,
    affinity,
    bootstrap_delta,
    build_pairs,
    macro_metrics,
    ranking_metrics,
    score,
)

FOLDS = 5
ADMISSION = 0.20  # proposes as many Targets as "first 3" does, with more right ones; see "admission" in the report
TOP = 0.8  # above this the curve is too sure of itself: a few lopsided pairs. What is shown stops at the rate observed there


def sigmoid(z):
    return 1 / (1 + np.exp(-np.clip(z, -30, 30)))


def newton(loss, step_at, size: int) -> np.ndarray:
    """Newton with step halving: a full step can overshoot, and on an uneven split it did, silently."""
    b, value = np.zeros(size), loss(np.zeros(size))
    for _ in range(100):
        step, scale = step_at(b), 1.0
        while (after := loss(b - scale * step)) > value and scale > 1e-8:
            scale /= 2
        if after > value:
            break
        b, moved, value = b - scale * step, np.abs(scale * step).max(), after
        if moved < 1e-8:
            break
    return b


def fit_logistic(x: np.ndarray, y: np.ndarray, weight: np.ndarray | None = None, ridge: np.ndarray | float = 1e-6) -> np.ndarray:
    """Weighted logistic regression; the caller supplies the intercept column."""
    weight = np.ones(len(y)) if weight is None else weight
    ridge = np.broadcast_to(ridge, x.shape[1])

    def loss(b):
        z = x @ b
        return float((weight * (np.logaddexp(0, z) - y * z)).sum() + 0.5 * (ridge * b * b).sum())

    def step(b):
        p = sigmoid(x @ b)
        hess = (x * (weight * p * (1 - p))[:, None]).T @ x + np.diag(ridge + 1e-9)
        return np.linalg.solve(hess, x.T @ (weight * (p - y)) + ridge * b)

    return newton(loss, step, x.shape[1])


def _standard(pairs: Pairs, names, rows) -> tuple[np.ndarray, dict]:
    x = pairs.x[:, :, [pairs.signals.index(s) for s in names]].astype(float)
    x[:, :, np.isnan(x[rows]).all(axis=(0, 1))] = 0.0  # a signal nobody has: constant, so it gets no weight
    flat = x[rows].reshape(-1, len(names))
    lo, hi = np.nanpercentile(flat, 0.5, axis=0), np.nanpercentile(flat, 99.5, axis=0)
    x = np.clip(x, lo, hi)
    mean, sd = np.nanmean(x[rows].reshape(-1, len(names)), axis=0), np.nanstd(x[rows].reshape(-1, len(names)), axis=0) + 1e-9
    return np.nan_to_num((x - mean) / sd), {"mean": mean, "sd": sd, "lo": lo, "hi": hi}


def fit_affinity(pairs: Pairs, rows: np.ndarray, names=SIGNALS, listwise: bool = True, ridge: float = 1.0) -> dict:
    """Weights that rank each owner above the non-owners, every Target counting the same whatever its size."""
    z, scale = _standard(pairs, names, rows)
    z, y = z[rows], pairs.y[rows]
    k = len(names)
    if listwise:
        r, c = np.nonzero(y)
        weight = 1 / y.sum(axis=0)[c]
        weight *= len(r) / weight.sum()
        allowed = ~y[r]
        allowed[np.arange(len(r)), c] = True
        x, owner = z[r], z[r, c]

        def shares(b):
            u = np.where(allowed, x @ b, -np.inf)
            top = u.max(axis=1, keepdims=True)
            p = np.exp(u - top)
            total = p.sum(axis=1, keepdims=True)
            return p / total, top[:, 0] + np.log(total[:, 0])

        def loss(b):
            return float((weight * (shares(b)[1] - owner @ b)).sum() + 0.5 * ridge * b @ b)

        def step(b):
            p, _ = shares(b)
            m = np.einsum("ij,ijk->ik", p, x)
            hess = np.einsum("ij,ijk,ijl->kl", p * weight[:, None], x, x, optimize=True) - (m * weight[:, None]).T @ m
            return np.linalg.solve(hess + ridge * np.eye(k), ((m - owner) * weight[:, None]).sum(axis=0) + ridge * b)

        b = newton(loss, step, k)
    else:  # one-vs-rest: independent pairs, positives and negatives balanced inside each Target
        positives = y.sum(axis=0)
        weight = np.where(y, 1 / np.maximum(positives, 1), 1 / np.maximum(len(y) - positives, 1))
        weight *= len(y) / weight.sum()
        b = fit_logistic(np.hstack([np.ones((y.size, 1)), z.reshape(-1, k)]), y.ravel().astype(float), weight.ravel(),
                         np.r_[0, np.full(k, ridge)])[1:]
    return {n: {"coef": float(b[i]), **{key: float(v[i]) for key, v in scale.items()}} for i, n in enumerate(names)}


def folds(pairs: Pairs, seed: int = 0):
    fold = np.random.default_rng(seed).integers(FOLDS, size=len(pairs.y))
    for f in range(FOLDS):
        yield fold != f, fold == f


def out_of_fold(pairs: Pairs, names=SIGNALS, listwise: bool = True, hide: tuple[str, ...] = ()) -> np.ndarray:
    """``hide`` removes signals only when scoring: a model fitted with audio, faced with a track that has none."""
    out = np.zeros(pairs.y.shape)
    for train, test in folds(pairs):
        model = fit_affinity(pairs, train, names, listwise)
        out[test] = affinity(pairs, {"affinity": {k: v for k, v in model.items() if k not in hide}})[test]
    return out


def importance(pairs: Pairs) -> np.ndarray:
    """1 / chance that a recording was sampled: undoes the preference for small Targets."""
    rate = np.minimum(1, pairs.sample / pairs.sizes) if pairs.sample else np.ones(len(pairs.sizes))
    return 1 / (1 - np.prod(np.where(pairs.y, 1 - rate, 1), axis=1))


def columns(a: np.ndarray, prior: np.ndarray | None = None, relative: bool = True, per_target: bool = False) -> np.ndarray:
    level = np.sort(a, axis=1)[:, -3:].mean(axis=1, keepdims=True)
    cols = [np.ones(a.size), *([(a - level).ravel()] if relative else []), a.ravel()]
    if prior is not None:
        cols.append(np.tile(prior, len(a)))
    if per_target:
        cols += list(np.tile(np.eye(a.shape[1]), (len(a), 1)).T)
    return np.stack(cols, axis=1)


def isotonic(x: np.ndarray, y: np.ndarray, w: np.ndarray, at: np.ndarray) -> np.ndarray:
    order = np.argsort(x)
    blocks: list[list[float]] = []
    for yi, wi in zip(y[order], w[order], strict=True):
        blocks.append([yi * wi, wi, 1])
        while len(blocks) > 1 and blocks[-2][0] * blocks[-1][1] >= blocks[-1][0] * blocks[-2][1]:
            last = blocks.pop()
            blocks[-1] = [u + v for u, v in zip(blocks[-1], last, strict=True)]
    return np.interp(at, x[order], np.repeat([s / t for s, t, _ in blocks], [int(n) for *_, n in blocks]))


def cross_calibrate(pairs: Pairs, x: np.ndarray, ridge: np.ndarray | float = 1e-6) -> np.ndarray:
    n, t = pairs.y.shape
    x, w = x.reshape(n, t, -1), np.repeat(importance(pairs)[:, None], t, axis=1)
    w = w / w.mean()
    out = np.zeros((n, t))
    for train, test in folds(pairs, seed=1):
        b = fit_logistic(x[train].reshape(-1, x.shape[2]), pairs.y[train].ravel().astype(float), w[train].ravel(), ridge)
        out[test] = sigmoid(x[test] @ b)
    return out


def ceiling(pairs: Pairs, p: np.ndarray, rows=slice(None)) -> float:
    w = np.repeat(importance(pairs)[:, None], pairs.y.shape[1], axis=1)[rows]
    sure = p[rows] >= TOP
    return float(np.average(pairs.y[rows][sure], weights=w[sure])) if sure.sum() >= 50 else TOP


def ece(p: np.ndarray, y: np.ndarray, w: np.ndarray, bins: int = 10) -> tuple[float, list[dict]]:
    where, error, table = np.minimum((p * bins).astype(int), bins - 1), 0.0, []
    for b in range(bins):
        m = where == b
        if m.any():
            said, was = float(np.average(p[m], weights=w[m])), float(np.average(y[m], weights=w[m]))
            error += w[m].sum() / w.sum() * abs(said - was)
            table.append({"from": b / bins, "pairs": int(m.sum()), "said": round(said, 3), "was": round(was, 3)})
    return float(error), table


def judge(pairs: Pairs, p: np.ndarray, order: np.ndarray, reliability: bool = False) -> dict:
    """Brier, log loss and calibration error over all pairs, inside each Target, and for the first choices only."""
    y, w = pairs.y.astype(float), np.repeat(importance(pairs)[:, None], pairs.y.shape[1], axis=1)
    q = np.clip(p, 1e-6, 1 - 1e-6)
    error, table = ece(p.ravel(), y.ravel(), w.ravel())
    first = np.argsort(np.argsort(-order, axis=1), axis=1) == 0
    out = {"brier": float(np.average((p - y) ** 2, weights=w)),
           "log_loss": float(-np.average(y * np.log(q) + (1 - y) * np.log(1 - q), weights=w)), "ece": error,
           "ece_per_target": float(np.mean([ece(p[:, t], y[:, t], w[:, t])[0] for t in range(y.shape[1])])),
           "first_choice_said": float(np.average(p[first], weights=w[first])),
           "first_choice_was": float(np.average(y[first], weights=w[first]))}
    return {**{k: round(v, 4) for k, v in out.items()}, **({"reliability": table} if reliability else {})}


def admission(pairs: Pairs, chosen: np.ndarray) -> dict:
    w = np.repeat(importance(pairs)[:, None], pairs.y.shape[1], axis=1)
    right, taken, real = ((w * m).sum(axis=0) for m in (chosen & pairs.y, chosen, pairs.y))
    precision, recall = right / np.maximum(taken, 1e-9), right / np.maximum(real, 1e-9)
    f1 = 2 * precision * recall / np.maximum(precision + recall, 1e-9)
    out = {"precision": right.sum() / max(taken.sum(), 1e-9), "recall": right.sum() / real.sum(),
           "precision_per_target": precision[taken > 0].mean(), "recall_per_target": recall.mean(), "f1_per_target": f1.mean(),
           "targets_per_track": np.average(chosen.sum(axis=1), weights=w[:, 0]), "no_target": np.average(~chosen.any(axis=1), weights=w[:, 0]),
           "targets_used": int((taken > 0).sum())}
    return {k: round(float(v), 3) for k, v in out.items()}


def log_odds(pairs: Pairs) -> np.ndarray:
    share = np.clip(pairs.sizes / pairs.filed, 0.001, 0.95)
    return np.log(share / (1 - share))


def curves(pairs: Pairs, a: np.ndarray) -> dict:
    w = np.repeat(importance(pairs), pairs.y.shape[1])
    y = pairs.y.ravel().astype(float)
    return {"confidence": [round(float(v), 4) for v in fit_logistic(columns(a), y, w / w.mean())],
            "probability": [round(float(v), 4) for v in fit_logistic(columns(a, log_odds(pairs)), y, w / w.mean())]}


def fit(pairs: Pairs) -> dict:
    """The file the engine reads. The curves come from out-of-fold affinities, or they would promise too much."""
    model = fit_affinity(pairs, np.ones(len(pairs.y), dtype=bool))
    return {"version": date.today().isoformat(), "fitted_on": {"recordings": len(pairs.y), "targets": pairs.y.shape[1]},
            "affinity": {n: {k: round(v, 5) for k, v in w.items()} for n, w in model.items()},
            "curves": {"audio": curves(pairs, out_of_fold(pairs)), "metadata": curves(pairs, out_of_fold(pairs, hide=AUDIO))},
            "ceiling": round(ceiling(pairs, cross_calibrate(pairs, columns(out_of_fold(pairs)))), 3), "admission": ADMISSION}


def study(pairs: Pairs, added: np.ndarray | None = None) -> dict:
    def ranking(a, rows=None):
        m = {**macro_metrics(a, pairs.y, rows), **{k: v for k, v in ranking_metrics(a, pairs.y, rows).items() if k in ("n", "ndcg5", "recall3")}}
        return {k: round(v, 3) for k, v in m.items() if k != "pairs"}

    def versus(a, b):
        return {**ranking(b), "mrr_delta_95": [round(v, 4) for v in bootstrap_delta(a, b, pairs.y)]}

    before, now_ = score(pairs, BASELINE_WEIGHTS), out_of_fold(pairs)
    artist = ("artist_lead", "artist_guest", "artist_share")
    without = {"artist": artist, "sound": ("sound_nearest", "sound_center"), "tags": ("tags",), "tempo": ("tempo",), "year": ("year",)}
    out = {"recordings": len(pairs.y), "targets": pairs.y.shape[1], "targets_per_recording": round(float(pairs.y.sum(axis=1).mean()), 2),
           "ranking": {
               "before (hand-set weighted mean)": ranking(before),
               "same signals, one-vs-rest": versus(before, out_of_fold(pairs, tuple(BASELINE_WEIGHTS), listwise=False)),
               "same signals, listwise": versus(before, out_of_fold(pairs, tuple(BASELINE_WEIGHTS))),
               "new signals, one-vs-rest": versus(before, out_of_fold(pairs, listwise=False)),
               "new signals, listwise (chosen)": versus(before, now_),
               "chosen plus genre and key": versus(now_, out_of_fold(pairs, (*SIGNALS, "genre", "key")))},
           "without": {k: versus(now_, out_of_fold(pairs, tuple(s for s in SIGNALS if s not in v))) for k, v in without.items()}}
    y, w = pairs.y.astype(float), np.repeat(importance(pairs)[:, None], pairs.y.shape[1], axis=1)
    share = np.exp((before - before.max(axis=1, keepdims=True)) / 0.04)
    prior, t = log_odds(pairs), pairs.y.shape[1]
    iso = np.zeros(y.shape)
    for train, test in folds(pairs, seed=1):
        iso[test] = isotonic(now_[train].ravel(), y[train].ravel(), w[train].ravel(), now_[test].ravel()).reshape(-1, t)
    confidence, probability = cross_calibrate(pairs, columns(now_)), cross_calibrate(pairs, columns(now_, prior))
    uncapped = confidence.copy()
    for train, test in folds(pairs, seed=2):
        confidence[test] = np.minimum(uncapped[test], ceiling(pairs, uncapped, train))
    per_target = cross_calibrate(pairs, columns(now_, per_target=True), np.r_[1e-6, 1e-6, 1e-6, np.full(t, 1.0)])
    base = np.tile(np.average(y, axis=0, weights=w[:, 0]), (len(y), 1))
    out["calibration"] = {
        "always the Target's base rate": judge(pairs, base, now_),
        "before: softmax share": judge(pairs, share / share.sum(axis=1, keepdims=True), before),
        "one curve on affinity (Platt)": judge(pairs, cross_calibrate(pairs, columns(now_, relative=False)), now_),
        "isotonic on affinity": judge(pairs, iso, now_),
        "affinity and distance from the track's best": judge(pairs, uncapped, now_, reliability=True),
        "the same with a ceiling (confidence)": judge(pairs, confidence, now_, reliability=True),
        "the same with Target size (probability)": judge(pairs, probability, now_, reliability=True),
        "the same with one offset per Target": judge(pairs, per_target, now_)}
    place = np.argsort(np.argsort(-now_, axis=1), axis=1)
    old_place = np.argsort(np.argsort(-before, axis=1, kind="stable"), axis=1)
    out["admission"] = {"before: first 3": admission(pairs, old_place < 3),
                        **{f"first {n}": admission(pairs, place < n) for n in (1, 2, 3)},
                        **{f"probability >= {c:.1f}": admission(pairs, probability >= c) for c in (0.2, 0.3, 0.4, 0.5, 0.6)},
                        **{f"confidence >= {c:.1f}": admission(pairs, confidence >= c) for c in (0.3, 0.4, 0.5)},
                        **{f"one offset per Target >= {c:.1f}": admission(pairs, per_target >= c) for c in (0.3, 0.5)}}
    # Segments: ranking before and after, and whether the number shown is still true there.
    column = {s: pairs.x[:, :, i] for i, s in enumerate(pairs.signals)}
    known = np.nan_to_num(column["artist"]).max(axis=1) > 0
    loose = pairs.spread > np.nanmedian(pairs.spread)
    own = np.arange(t)[None] * np.ones((len(y), 1), int)

    def segment(rows=None, targets=None):
        rows = np.ones(len(y), bool) if rows is None else rows
        cols = np.ones(t, bool) if targets is None else targets
        y_ = pairs.y[rows] & cols[own[rows]]
        keep = y_.any(axis=1)
        full = pairs.y[rows][keep]

        def only(a):  # rank against all the wrong Targets, count only the owners in the segment
            from backend.scripts.matching_pairs import owner_ranks
            r = np.where(y_[keep], owner_ranks(a[rows][keep], full), np.nan)[:, y_[keep].any(axis=0)]
            return round(float(np.nanmean(np.nanmean(np.where(np.isnan(r), np.nan, r <= 1), axis=0))), 3), round(float(np.nanmean(np.nanmean(1 / r, axis=0))), 3)
        c, w_ = confidence[rows][:, cols], w[rows][:, cols]
        (h0, m0), (h1, m1) = only(before), only(now_)
        return {"recordings": int(keep.sum()), "hit1_before": h0, "hit1": h1, "mrr_before": m0, "mrr": m1,
                "confidence_ece": round(ece(c.ravel(), y[rows][:, cols].ravel(), w_.ravel())[0], 4)}

    out["segments"] = {"artist already in some Target": segment(known), "artist in no Target": segment(~known),
                       "Targets under 100 tracks": segment(targets=pairs.sizes < 100), "Targets of 100 to 500": segment(targets=(pairs.sizes >= 100) & (pairs.sizes <= 500)),
                       "Targets over 500": segment(targets=pairs.sizes > 500),
                       "Targets that sound alike inside": segment(targets=~loose), "Targets that sound mixed": segment(targets=loose)}
    thin = out_of_fold(pairs, hide=AUDIO)
    out["metadata_only"] = {**ranking(thin), "confidence": judge(pairs, cross_calibrate(pairs, columns(thin)), thin)}
    # How the first choice spreads over the Targets: a ranking can look right and still only ever name a few.
    out["first_choices"] = {k: {"targets_ever_first": int(len(np.unique(a.argmax(axis=1)))),
                                "largest_share": round(float(np.bincount(a.argmax(axis=1)).max() / len(a)), 3)} for k, a in (("before", before), ("now", now_))}
    coef = [[w_["coef"] for w_ in fit_affinity(pairs, train).values()] for train, _ in folds(pairs)]
    out["weights_across_folds"] = {s: {"mean": round(float(m), 3), "sd": round(float(d), 3)}
                                   for s, m, d in zip(SIGNALS, np.mean(coef, axis=0), np.std(coef, axis=0), strict=True)}
    if added is not None and len({a for a in added if a}) > 1:
        cut = sorted(a for a in added if a)[int(0.7 * sum(1 for a in added if a))]
        late = np.array([bool(a) and a >= cut for a in added])
        if 50 < late.sum() < len(late) - 50:
            past = affinity(pairs, {"affinity": fit_affinity(pairs, ~late)})
            out["fitted_on_older_additions"] = {"tested_on": int(late.sum()), "before": ranking(before, late), "now": ranking(past, late)}
    return out


def main() -> None:
    from backend.scripts.eval_matching import real_engine

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", required=True, help="a private copy of the library")
    parser.add_argument("--sample", type=int, default=200, help="recordings per Target")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--write", action="store_true", help="update backend/app/matching_weights.json")
    args = parser.parse_args()
    engine = real_engine(args.db, None)
    pairs = build_pairs(engine, args.sample)
    first: dict[str, str] = {}
    with sqlite3.connect(f"file:{args.db}?mode=ro", uri=True) as db:
        for track_id, at in db.execute("""SELECT i.track_id, MIN(i.added_at) FROM playlist_items i JOIN playlists p ON p.id = i.playlist_id
                                          WHERE p.role='target' AND i.added_at IS NOT NULL GROUP BY 1"""):
            if track_id in engine.tracks:
                key = engine.tracks[track_id].recording
                first[key] = min(at, first.get(key, at))
    result = {"date": date.today().isoformat(), **study(pairs, np.array([first.get(r, "") for r in pairs.recordings]))}
    model = fit(pairs)
    if args.write:
        WEIGHTS_FILE.write_text(json.dumps(model, indent=2) + "\n")
        load_weights()
    text = json.dumps(result, indent=2) + "\n"
    if args.out:
        args.out.write_text(text)
    print(text)


if __name__ == "__main__":
    main()
