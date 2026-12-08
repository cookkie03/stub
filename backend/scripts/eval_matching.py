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
from backend.app.matching import Engine, TrackData, build_profile, leave_one_out  # noqa: E402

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
            members.append(track)
        profiles.append(build_profile(pid, sp["name"], members))
    return Engine(tracks, profiles, weights or matching.load_weights())


def real_engine(db_path: str, user: str | None) -> Engine:
    db = sqlite3.connect(db_path)
    db.row_factory = sqlite3.Row
    uid = user or db.execute("SELECT spotify_id FROM spotify_users ORDER BY updated_at DESC LIMIT 1").fetchone()[0]
    return Engine.load(db, uid)


def ranked_samples(engine: Engine) -> list[tuple[list[float], bool]]:
    """(scores of every Target, top-1 correct) for each held-out member, as leave_one_out sees them."""
    out = []
    by_id = {p.playlist_id: p for p in engine.targets}
    for profile in engine.targets:
        members = [engine.tracks[m] for m in profile.members if m in engine.tracks]
        if len(members) < 3:
            continue
        for held in members:
            reduced = build_profile(profile.playlist_id, profile.name, [m for m in members if m.id != held.id])
            ranked = engine.rank(held.id, [reduced, *[p for pid, p in by_id.items() if pid != profile.playlist_id]], ignore_history=True)
            out.append(([r.score for r in ranked], ranked[0].playlist_id == profile.playlist_id))
    return out


def confidence(scores: list[float], temperature: float) -> float:
    exps = np.exp((np.array(scores) - max(scores)) / temperature)
    return float(exps[0] / exps.sum())


def ece(samples, temperature: float, bins: int = 10) -> tuple[float, list[dict]]:
    conf = np.array([confidence(s, temperature) for s, _ in samples])
    hit = np.array([c for _, c in samples], dtype=float)
    edges = np.linspace(0, 1, bins + 1)
    err, table = 0.0, []
    for lo, hi in zip(edges[:-1], edges[1:], strict=True):
        mask = (conf > lo) & (conf <= hi)
        if mask.any():
            err += mask.mean() * abs(conf[mask].mean() - hit[mask].mean())
            table.append({"bin": f"{lo:.1f}-{hi:.1f}", "n": int(mask.sum()), "confidence": float(conf[mask].mean()),
                          "accuracy": float(hit[mask].mean())})
    return float(err), table


def ablation(build) -> dict[str, dict]:
    out = {}
    base = matching.load_weights()
    for comp in ["clap", "artist", "tags", "bpm", "key"]:
        result = leave_one_out(build({**base, comp: 0.0}))
        out[comp] = {"top1": result["top1"], "top3": result["top3"]}
    return out


def report(name: str, result: dict, abl: dict, calib: dict, gen: dict | None, path: Path, hard: dict | None = None) -> None:
    ok = result["top1"] >= GATE["top1"] and result["top3"] >= GATE["top3"]
    lines = [f"# Matching — valutazione leave-one-out ({date.today().isoformat()})", ""]
    if gen:
        lines += ["> **Dataset sintetico — da confermare su dati reali.** Il consenso OAuth (H2) non è ancora arrivato:",
                  "> i numeri misurano il motore su una libreria generata con parametri fissati prima della misura,",
                  "> non la qualità sulle playlist dell'utente. Rieseguire con `--db data/curator.db` dopo il primo sync.", ""]
    lines += [f"Comando: `{name}`", "",
              "| Metrica | Valore | Gate | Esito |", "|---|---|---|---|",
              f"| top-1 | {result['top1']:.1%} | ≥ {GATE['top1']:.0%} | {'✅' if result['top1'] >= GATE['top1'] else '❌'} |",
              f"| top-3 | {result['top3']:.1%} | ≥ {GATE['top3']:.0%} | {'✅' if result['top3'] >= GATE['top3'] else '❌'} |",
              f"| tracce valutate | {result['n']} | | |", f"| Target | {result['targets']} | | |", "",
              f"**Gate {'superato' if ok else 'NON superato'}.**", ""]
    if hard:
        lines += ["Sensibilità (generatore “difficile”: rumore 1.6, outlier 20%, tag radi, 4 artisti condivisi tra sorelle): "
                  f"top-1 {hard['top1']:.1%}, top-3 {hard['top3']:.1%}.", "",
                  "Nota: i tag di sotto-stile del generatore sono più discriminanti dei tag CLAP reali, per cui il contributo "
                  "dei tag nell'ablazione è probabilmente sovrastimato.", ""]
    lines += [
              "## Per Target", "", "| Target | n | top-1 | top-3 |", "|---|---|---|---|"]
    lines += [f"| {k} | {v['n']} | {v['top1']:.0%} | {v['top3']:.0%} |" for k, v in sorted(result["per_target"].items())]
    lines += ["", "## Ablazione (componente a peso 0)", "", "| Senza | top-1 | top-3 | Δ top-1 |", "|---|---|---|---|"]
    lines += [f"| {k} | {v['top1']:.1%} | {v['top3']:.1%} | {v['top1'] - result['top1']:+.1%} |" for k, v in abl.items()]
    lines += ["", "## Calibrazione della fiducia", "",
              f"Temperatura softmax scelta: **{calib['temperature']}** (ECE {calib['ece']:.3f}; con 0.08 era {calib['ece_before']:.3f}).", "",
              "| Fiducia | n | fiducia media | accuratezza |", "|---|---|---|---|"]
    lines += [f"| {b['bin']} | {b['n']} | {b['confidence']:.0%} | {b['accuracy']:.0%} |" for b in calib["table"]]
    lines += ["", "## Pesi", "", "```json", json.dumps(matching.load_weights(), indent=2), "```"]
    if gen:
        lines += ["", "## Parametri del generatore", "", "```json", json.dumps(gen, indent=2), "```"]
    path.write_text("\n".join(lines) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db")
    parser.add_argument("--user")
    parser.add_argument("--calibrate", action="store_true")
    parser.add_argument("--out", default=str(ROOT / "docs" / "eval"))
    args = parser.parse_args()

    if args.db:
        build = lambda w=None: (lambda e: (setattr(e, "weights", w or e.weights), e)[1])(real_engine(args.db, args.user))  # noqa: E731
        gen = None
    else:
        build = lambda w=None: synthetic_engine(GENERATOR, w)  # noqa: E731
        gen = GENERATOR
    engine = build()
    samples = ranked_samples(engine)
    grid = [0.01, 0.015, 0.02, 0.03, 0.04, 0.05, 0.06, 0.08, 0.1, 0.15]
    errors = {t: ece(samples, t)[0] for t in grid}
    best = min(errors, key=errors.get)
    calib = {"temperature": best, "ece": errors[best], "ece_before": errors[0.08], "table": ece(samples, best)[1]}
    if args.calibrate:
        current = json.loads(matching.WEIGHTS_FILE.read_text()) if matching.WEIGHTS_FILE.exists() else {}
        matching.WEIGHTS_FILE.write_text(json.dumps({**current, "temperature": best}, indent=2) + "\n")
    result = leave_one_out(engine)
    abl = ablation(build)
    hard = None if args.db else leave_one_out(synthetic_engine(HARD))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"matching-{date.today().isoformat()}"
    report(" ".join(["python", "backend/scripts/eval_matching.py", *sys.argv[1:]]), result, abl, calib, gen, out / f"{stem}.md", hard)
    (out / f"{stem}.json").write_text(json.dumps({"result": result, "ablation": abl, "calibration": calib,
                                                   "generator": gen, "hard": hard}, indent=2, default=str) + "\n")
    print(json.dumps({"top1": round(result["top1"], 3), "top3": round(result["top3"], 3), "n": result["n"],
                      "temperature": best, "ece": round(errors[best], 3)}))


if __name__ == "__main__":
    main()
