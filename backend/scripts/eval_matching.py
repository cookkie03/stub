"""Leave-one-out evaluation of the matching engine (D023) .

    python backend/scripts/eval_matching.py                      # synthetic library, writes docs/eval/
    python backend/scripts/eval_matching.py --db data/curator.db # real library (after OAuth consent)

Synthetic mode builds 12 Targets in 4 stylistic families with *fixed, a-priori* generator
parameters (see GENERATOR): siblings share BPM range, keys, tags and part of the embedding
direction, some artists appear in two sibling Targets, 10% of members are stylistic outliers,
tags are noisy. Its numbers are a regression check, not a substitute for real data.

The weights are fitted elsewhere, on held-out membership of a real library (``fit_matching.py``, D051): tuning them on
synthetic data would only fit the generator.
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
from backend.app.feedback import Given  # noqa: E402
from backend.app.matching import (  # noqa: E402
    Engine,
    TrackData,
    build_profile,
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
    return Engine.load(db, uid, given=Given())  # playlists as they are, not what was said about them


def ablation(engine: Engine, sample: int | None = None) -> dict[str, dict]:
    out = {}
    fitted = engine.weights
    for name, signals in {"sound": ("sound_nearest", "sound_center"), "artist": ("artist_lead", "artist_guest", "artist_share"),
                          "tags": ("tags",), "tempo": ("tempo",), "year": ("year",)}.items():
        engine.weights = {**fitted, "affinity": {k: v for k, v in fitted["affinity"].items() if k not in signals}}
        result = leave_one_out(engine, sample)
        out[name] = {"top1": result["top1"], "top3": result["top3"]}
    engine.weights = fitted
    return out


def report(name: str, result: dict, abl: dict, gen: dict | None, path: Path, hard: dict | None = None) -> None:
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
    lines += ["", "## Ablation (signal removed)", "", "| Without | top-1 | top-3 | Δ top-1 |", "|---|---|---|---|"]
    lines += [f"| {k} | {v['top1']:.1%} | {v['top3']:.1%} | {v['top1'] - result['top1']:+.1%} |" for k, v in abl.items()]
    lines += ["", "## Weights", "", "```json", json.dumps(matching.load_weights(), indent=2), "```"]
    if gen:
        lines += ["", "## Generator parameters", "", "```json", json.dumps(gen, indent=2), "```"]
    path.write_text("\n".join(lines) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db")
    parser.add_argument("--user")
    parser.add_argument("--out", default=str(ROOT / "docs" / "eval"))
    parser.add_argument("--sample", type=int, default=None, help="held-out members per Target (default: all; 120 with --db)")
    args = parser.parse_args()
    sample = args.sample or (120 if args.db else None)
    engine = real_engine(args.db, args.user) if args.db else synthetic_engine()
    gen = None if args.db else GENERATOR
    if args.db:  # the report is committed to a public repository: no playlist names
        by_size = sorted(engine.targets, key=lambda p: -len(p.members))
        for i, profile in enumerate(by_size, start=1):
            profile.name = f"T{i:02d}"
    result = leave_one_out(engine, sample)
    abl = ablation(engine, sample)
    hard = None if args.db else leave_one_out(synthetic_engine(HARD))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"matching-{date.today().isoformat()}"
    report(" ".join(["python", "backend/scripts/eval_matching.py", *sys.argv[1:]]), result, abl, gen, out / f"{stem}.md", hard)
    (out / f"{stem}.json").write_text(json.dumps({"result": result, "ablation": abl, "generator": gen, "hard": hard}, indent=2, default=str) + "\n")
    print(json.dumps({"top1": round(result["top1"], 3), "top3": round(result["top3"], 3), "n": result["n"]}))


if __name__ == "__main__":
    main()
