"""Leave-one-out evaluation of the matching engine (D023) and confidence calibration.

    python backend/scripts/eval_matching.py                      # synthetic library, writes docs/eval/
    python backend/scripts/eval_matching.py --db data/curator.db # real library (after OAuth consent)

Synthetic mode builds 12 Targets in 4 stylistic families with *fixed, a-priori* generator
parameters (see GENERATOR): siblings share BPM range, keys, tags and part of the embedding
direction, some artists appear in two sibling Targets, 10% of members are stylistic outliers,
tags are noisy. Its numbers are a regression check, not a substitute for real data.

``--calibrate`` picks the softmax temperature with the lowest expected calibration error and
writes it to ``backend/app/matching_weights.json`` (the weights themselves are left alone:
tuning them on synthetic data would only fit the generator).
"""
from __future__ import annotations

import argparse
import json
import math
import sqlite3
import sys
from datetime import date
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app import matching  # noqa: E402
from backend.app.matching import (  # noqa: E402
    COVERAGE_GROUPS,
    Engine,
    TrackData,
    build_profile,
    calibrated,
    calibration_features,
    held_out,
    leave_one_out,
)

GATE = {"top1": 0.55, "top3": 0.80}
GENERATOR = {
    "families": {  # bpm centre, bpm spread, keys, family tags
        "house": (125.0, 1.5, ["4A", "5A", "6A", "7A"], ["house", "groove"]),
        "techno": (132.0, 2.0, ["1A", "2A", "3A", "12A"], ["techno", "driving"]),
        "downtempo": (98.0, 8.0, ["1B", "2B", "3B", "11A"], ["downtempo", "chill"]),
        "dnb": (174.0, 1.5, ["8A", "9A", "10A", "9B"], ["drum-and-bass", "energetic"]),
    },
    "substyles": 3,              # Targets per family -> 12 Targets
    "members": 40,               # tracks per Target
    "artists_per_target": 8,
    "shared_artists": 2,         # artists also present in the next sibling Target
    "family_weight": 0.75,       # embedding direction = family axis * w + own axis * (1 - w)  (normalised)
    "embedding_noise": 1.2,      # per-track noise norm relative to the unit axis
    "bpm_substyle_step": 2.0,    # sibling BPM centres differ by this much
    "outlier_rate": 0.10,        # members whose sound comes from another Target
    "tag_recall": 0.6,
    "tag_noise": 0.15,           # chance of a random wrong tag
    "dim": 512,
    "seed": 7,
}

# Sensitivity check: noisier sound, twice the outliers, sparse tags, more artist overlap between siblings.
HARD = {**GENERATOR, "embedding_noise": 1.6, "outlier_rate": 0.20, "tag_recall": 0.4, "tag_noise": 0.3, "shared_artists": 4}


def synthetic_engine(gen: dict = GENERATOR, weights: dict | None = None) -> Engine:
    rng = np.random.default_rng(gen["seed"])
    dim = gen["dim"]

    def unit(v):
        return v / np.linalg.norm(v)

    specs = []
    for family, (bpm, spread, keys, ftags) in gen["families"].items():
        faxis = unit(rng.standard_normal(dim))
        for s in range(gen["substyles"]):
            own = unit(rng.standard_normal(dim))
            axis = unit(gen["family_weight"] * faxis + (1 - gen["family_weight"]) * own)
            specs.append({
                "name": f"{family}-{s + 1}", "family": family, "axis": axis,
                "bpm": bpm + (s - 1) * gen["bpm_substyle_step"], "spread": spread,
                "keys": [keys[(s + i) % len(keys)] for i in range(3)],
                "tags": [*ftags, f"{family}-style-{s + 1}", f"{family}-mood-{s + 1}"],
            })
    all_tags = sorted({t for sp in specs for t in sp["tags"]})
    for sp in specs:
        sp["artists"] = [f"{sp['name']}-artist-{k}" for k in range(gen["artists_per_target"])]
    for i, sp in enumerate(specs):  # share a few artists with the next sibling in the family
        sib = specs[i + 1] if (i + 1) % gen["substyles"] else specs[i + 1 - gen["substyles"]]
        sp["artists"][-gen["shared_artists"]:] = sib["artists"][:gen["shared_artists"]]

    tracks: dict[str, TrackData] = {}
    profiles = []
    sounds: dict[str, int] = {}  # track -> the Target it really sounds like
    n = 0
    for pid, sp in enumerate(specs, start=1):
        members = []
        for _ in range(gen["members"]):
            n += 1
            sound = sp if rng.random() >= gen["outlier_rate"] else specs[int(rng.integers(len(specs)))]
            emb = unit(sound["axis"] + gen["embedding_noise"] * rng.standard_normal(dim) / math.sqrt(dim)).astype("<f4")
            tags = {t: float(rng.uniform(0.2, 0.6)) for t in sound["tags"] if rng.random() < gen["tag_recall"]}
            if rng.random() < gen["tag_noise"]:
                tags[all_tags[int(rng.integers(len(all_tags)))]] = float(rng.uniform(0.2, 0.4))
            artist = sp["artists"][int(rng.integers(len(sp["artists"])))]
            track = TrackData(f"t{n:05d}", f"Track {n}", [(artist, artist)],
                              bpm=float(np.clip(rng.normal(sound["bpm"], sound["spread"]), 60, 200)),
                              camelot=sound["keys"][int(rng.integers(len(sound["keys"])))], tags=tags, embedding=emb)
            tracks[track.id] = track
            sounds[track.id] = specs.index(sound) + 1
            members.append(track)
        profiles.append(build_profile(pid, sp["name"], members))
    engine = Engine(tracks, profiles, weights or matching.load_weights())
    engine.sounds = sounds
    return engine


def real_engine(db_path: str, user: str | None) -> Engine:
    db = sqlite3.connect(db_path)
    db.row_factory = sqlite3.Row
    uid = user or db.execute("SELECT spotify_id FROM spotify_users ORDER BY updated_at DESC LIMIT 1").fetchone()[0]
    return Engine.load(db, uid)


def ranked_samples(engine: Engine, sample: int | None = None) -> list[tuple[list[float], float, bool]]:
    """(calibration features, uncalibrated share, top-1 correct) for each held-out member."""
    out = []
    for _, _, ranked, owners in held_out(engine, sample):
        if not ranked:
            continue
        best = ranked[0]
        margin = best.score - (ranked[1].score if len(ranked) > 1 else 0.0)
        out.append((calibration_features(best.share, best.score, margin, best.coverage), best.share,
                    best.playlist_id in owners))
    return out


def fit_logistic(x: np.ndarray, y: np.ndarray, l2: float = 1e-2, steps: int = 50) -> dict:
    """Newton-Raphson logistic regression with a small ridge; features standardised internally."""
    mu, sd = x.mean(axis=0), x.std(axis=0) + 1e-9
    z = np.hstack([np.ones((len(x), 1)), (x - mu) / sd])
    w = np.zeros(z.shape[1])
    for _ in range(steps):
        p = 1 / (1 + np.exp(-np.clip(z @ w, -30, 30)))
        grad = z.T @ (p - y) + l2 * np.r_[0, w[1:]]
        hess = (z * (p * (1 - p))[:, None]).T @ z + l2 * np.diag(np.r_[0, np.ones(len(w) - 1)])
        w -= np.linalg.solve(hess, grad)
    coef = w[1:] / sd
    return {"intercept": round(float(w[0] - (coef * mu).sum()), 6), "coef": [round(float(c), 6) for c in coef]}


def ece(conf: np.ndarray, hit: np.ndarray, bins: int = 10) -> tuple[float, list[dict]]:
    edges = np.linspace(0, 1, bins + 1)
    err, table = 0.0, []
    for lo, hi in zip(edges[:-1], edges[1:], strict=True):
        mask = (conf > lo) & (conf <= hi) if lo > 0 else (conf >= lo) & (conf <= hi)
        if mask.any():
            err += mask.mean() * abs(conf[mask].mean() - hit[mask].mean())
            table.append({"bin": f"{lo:.1f}-{hi:.1f}", "n": int(mask.sum()), "confidence": float(conf[mask].mean()),
                          "accuracy": float(hit[mask].mean())})
    return float(err), table


def fit_groups(x: np.ndarray, y: np.ndarray) -> dict:
    """One logistic per evidence group (COVERAGE_GROUPS), with the p1-p99 feature range for clamping.
    Groups with few samples or a single class fall back to their base rate."""
    groups, floor = [], 0.0
    for ceiling in COVERAGE_GROUPS:
        mask = (x[:, 3] >= floor) & (x[:, 3] < ceiling)
        xs, ys = x[mask], y[mask]
        lo = np.percentile(xs, 1, axis=0) if len(xs) else np.zeros(x.shape[1])
        hi = np.percentile(xs, 99, axis=0) if len(xs) else np.ones(x.shape[1])
        if len(xs) >= 50 and 0 < ys.mean() < 1:
            fit = fit_logistic(np.clip(xs, lo, hi), ys, l2=1.0)
        else:
            rate = float(np.clip(ys.mean() if len(ys) else 0.5, 0.02, 0.98))
            fit = {"intercept": round(math.log(rate / (1 - rate)), 6), "coef": [0.0] * x.shape[1]}
        groups.append({"max_coverage": ceiling, "n": int(len(xs)), **fit,
                       "lo": [round(float(v), 6) for v in lo], "hi": [round(float(v), 6) for v in hi]})
        floor = ceiling
    return {"groups": groups}


def calibrate(samples) -> dict:
    """Fit on all samples; report ECE out-of-fold (two folds by index parity) so the number is not self-graded."""
    x = np.array([f for f, _, _ in samples], dtype=float)
    y = np.array([h for _, _, h in samples], dtype=float)
    share = np.array([s for _, s, _ in samples], dtype=float)
    oof = np.zeros(len(y))
    idx = np.arange(len(y))
    for fold in (0, 1):
        train, test = idx % 2 != fold, idx % 2 == fold
        model = fit_groups(x[train], y[train])
        oof[test] = [calibrated(list(row), model) for row in x[test]]
    model = fit_groups(x, y)
    before, table_before = ece(share, y)
    after, table = ece(oof, y)
    groups = [{"evidence": "artist only" if g["max_coverage"] < 1 else "with audio", "n": g["n"],
               "accuracy": float(y[(x[:, 3] < g["max_coverage"]) & (x[:, 3] >= (0 if i == 0 else COVERAGE_GROUPS[i - 1]))].mean())
               if g["n"] else None} for i, g in enumerate(model["groups"])]
    return {"model": model, "ece_before": before, "ece": after, "table": table, "table_before": table_before,
            "share_at_100": float((share >= 0.995).mean()), "calibrated_at_100": float((oof >= 0.995).mean()),
            "max_calibrated": float(oof.max()) if len(oof) else 0.0, "accuracy": float(y.mean()), "groups": groups}


def ablation(build, sample: int | None = None) -> dict[str, dict]:
    out = {}
    base = matching.load_weights()
    for comp in ["clap", "artist", "tags", "bpm", "key"]:
        result = leave_one_out(build({**base, comp: 0.0}), sample)
        out[comp] = {"top1": result["top1"], "top3": result["top3"]}
    return out


def report(name: str, result: dict, abl: dict, calib: dict, gen: dict | None, path: Path, hard: dict | None = None) -> None:
    ok = result["top1"] >= GATE["top1"] and result["top3"] >= GATE["top3"]
    lines = [f"# Matching — leave-one-out evaluation ({date.today().isoformat()})", ""]
    if gen:
        lines += ["> **Synthetic dataset — to be confirmed on real data.** The OAuth consent (H2) has not arrived yet:",
                  "> the numbers measure the engine on a library generated with parameters fixed before the measurement,",
                  "> not the quality on the user's playlists. Re-run with `--db data/curator.db` after the first sync.", ""]
    lines += [f"Command: `{name}`", "",
              "| Metric | Value | Gate | Result |", "|---|---|---|---|",
              f"| top-1 | {result['top1']:.1%} | ≥ {GATE['top1']:.0%} | {'✅' if result['top1'] >= GATE['top1'] else '❌'} |",
              f"| top-3 | {result['top3']:.1%} | ≥ {GATE['top3']:.0%} | {'✅' if result['top3'] >= GATE['top3'] else '❌'} |",
              f"| tracks evaluated | {result['n']} | | |", f"| Target | {result['targets']} | | |", "",
              f"**Gate {'passed' if ok else 'NOT passed'}.**", ""]
    if hard:
        lines += ["Sensitivity (“hard” generator: noise 1.6, 20% outliers, sparse tags, 4 artists shared between siblings): "
                  f"top-1 {hard['top1']:.1%}, top-3 {hard['top3']:.1%}.", "",
                  "Note: the generator's substyle tags are more discriminating than real CLAP tags, so the tags' contribution "
                  "in the ablation is probably overstated.", ""]
    lines += [
              "## Per Target", "", "| Target | n | top-1 | top-3 |", "|---|---|---|---|"]
    lines += [f"| {k} | {v['n']} | {v['top1']:.0%} | {v['top3']:.0%} |" for k, v in sorted(result["per_target"].items())]
    lines += ["", "## Ablation (component at weight 0)", "", "| Without | top-1 | top-3 | Δ top-1 |", "|---|---|---|---|"]
    lines += [f"| {k} | {v['top1']:.1%} | {v['top3']:.1%} | {v['top1'] - result['top1']:+.1%} |" for k, v in abl.items()]
    lines += ["", "## Confidence calibration (D033)", "",
              "Confidence is the probability that the proposed Target is right: logistic regression on softmax share, score, "
              "margin over the runner-up and evidence coverage. ECE measured out of sample (two folds).", "",
              f"- Sample top-1 accuracy: **{calib['accuracy']:.0%}**",
              f"- ECE: **{calib['ece']:.3f}** calibrated, against {calib['ece_before']:.3f} with the softmax share alone",
              f"- Proposals at 100%: {calib['calibrated_at_100']:.0%} calibrated, against {calib['share_at_100']:.0%} before; "
              f"maximum confidence {calib['max_calibrated']:.0%}", "",
              "Calibrated separately per evidence type (the two populations have very different accuracies):", "",
              "| Evidence | n | top-1 accuracy |", "|---|---|---|",
              *[f"| {g['evidence']} | {g['n']} | {g['accuracy']:.0%} |" if g["accuracy"] is not None else f"| {g['evidence']} | 0 | — |"
                for g in calib["groups"]], "",
              "| Confidence | n | mean confidence | accuracy |", "|---|---|---|---|"]
    lines += [f"| {b['bin']} | {b['n']} | {b['confidence']:.0%} | {b['accuracy']:.0%} |" for b in calib["table"]]
    lines += ["", "Before calibration (softmax share):", "", "| Confidence | n | mean confidence | accuracy |", "|---|---|---|---|"]
    lines += [f"| {b['bin']} | {b['n']} | {b['confidence']:.0%} | {b['accuracy']:.0%} |" for b in calib["table_before"]]
    lines += ["", "## Weights", "", "```json", json.dumps(matching.load_weights(), indent=2), "```"]
    if gen:
        lines += ["", "## Generator parameters", "", "```json", json.dumps(gen, indent=2), "```"]
    path.write_text("\n".join(lines) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db")
    parser.add_argument("--user")
    parser.add_argument("--calibrate", action="store_true")
    parser.add_argument("--out", default=str(ROOT / "docs" / "eval"))
    parser.add_argument("--sample", type=int, default=None, help="held-out members per Target (default: all; 120 with --db)")
    args = parser.parse_args()
    sample = args.sample or (120 if args.db else None)

    if args.db:
        build = lambda w=None: (lambda e: (setattr(e, "weights", w or e.weights), e)[1])(real_engine(args.db, args.user))  # noqa: E731
        gen = None
    else:
        build = lambda w=None: synthetic_engine(GENERATOR, w)  # noqa: E731
        gen = GENERATOR
    engine = build()
    if args.db:  # the report is committed to a public repository: no playlist names
        by_size = sorted(engine.targets, key=lambda p: -len(p.members))
        for i, profile in enumerate(by_size, start=1):
            profile.name = f"T{i:02d}"
    calib = calibrate(ranked_samples(engine, sample))
    if args.calibrate:
        current = json.loads(matching.WEIGHTS_FILE.read_text()) if matching.WEIGHTS_FILE.exists() else {}
        matching.WEIGHTS_FILE.write_text(json.dumps({**current, "calibration": calib["model"]}, indent=2) + "\n")
    result = leave_one_out(engine, sample)
    abl = ablation(build, sample)
    hard = None if args.db else leave_one_out(synthetic_engine(HARD))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"matching-{date.today().isoformat()}"
    report(" ".join(["python", "backend/scripts/eval_matching.py", *sys.argv[1:]]), result, abl, calib, gen, out / f"{stem}.md", hard)
    (out / f"{stem}.json").write_text(json.dumps({"result": result, "ablation": abl, "calibration": calib,
                                                   "generator": gen, "hard": hard}, indent=2, default=str) + "\n")
    print(json.dumps({"top1": round(result["top1"], 3), "top3": round(result["top3"], 3), "n": result["n"],
                      "ece_before": round(calib["ece_before"], 3), "ece": round(calib["ece"], 3),
                      "at_100_before": round(calib["share_at_100"], 3), "at_100": round(calib["calibrated_at_100"], 3)}))


if __name__ == "__main__":
    main()
