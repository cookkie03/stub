"""Collect human mood labels and compare them with EffNet and CLAP (#7).

    python backend/scripts/mood_annotation.py sample --db copy.db --out ~/moods-anna.csv --n 60
    python backend/scripts/mood_annotation.py score --db copy.db ~/moods-anna.csv [~/moods-ben.csv ...]

``sample`` writes a sheet with one row per track and one empty column per mood. It never shows what the models said.
Fill a cell with 1 (this track feels like that) or 0 (it does not); leave it empty when unsure: empty is "not judged",
never "no". ``score`` reports precision, recall, F1 and ranking quality per mood, and Cohen's kappa when two or more
people labelled the same tracks. The sheet holds titles from a private library, so it must live outside the repository.
"""
from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import sys
from collections import defaultdict
from itertools import combinations
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
CLAP_MOODS = ("euphoric", "dark", "melancholic", "uplifting", "hypnotic", "dreamy", "aggressive", "chill")
EFFNET_MOODS = ("happy", "sad", "relaxed", "aggressive", "party")
MOODS = tuple(dict.fromkeys(CLAP_MOODS + EFFNET_MOODS))
MIN_JUDGED = 10


def connect(path: str) -> sqlite3.Connection:
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def sample(db: sqlite3.Connection, n: int, seed: int = 0) -> list[dict]:
    """Tracks spread evenly over the top-level genres, in random order: a plain draw would be nearly all one genre."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in db.execute("""SELECT t.id, t.title, t.artists, f.genres_json FROM tracks t
                           JOIN track_audio_features f ON f.track_id = t.id ORDER BY t.id"""):
        genres = json.loads(r["genres_json"] or "[]")
        groups[genres[0]["label"].split("---")[0] if genres else "Unknown"].append(
            {"track_id": r["id"], "title": r["title"], "artists": r["artists"], "listen": f"https://open.spotify.com/track/{r['id']}"})
    rng = np.random.default_rng(seed)
    queues = [[g[i] for i in rng.permutation(len(g))] for _, g in sorted(groups.items())]
    picked: list[dict] = []
    while len(picked) < n and any(queues):
        for queue in queues:
            if queue and len(picked) < n:
                picked.append(queue.pop())
    return [picked[i] for i in rng.permutation(len(picked))]


def write_sheet(rows: list[dict], path: Path) -> None:
    path = path.expanduser().resolve()
    if path.is_relative_to(ROOT):
        raise SystemExit("The sheet lists private tracks: write it outside the repository.")
    with path.open("x", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, ["track_id", "title", "artists", "listen", *MOODS, "note"])
        writer.writeheader()
        writer.writerows(rows)


def read_sheet(path: Path) -> dict[tuple[str, str], int]:
    labels = {}
    with path.expanduser().open(newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            for mood in MOODS:
                value = (row.get(mood) or "").strip()
                if value in {"0", "1"}:
                    labels[(row["track_id"], mood)] = int(value)
                elif value:
                    raise SystemExit(f"{path}: “{value}” under {mood}; use 1, 0 or leave it empty")
    return labels


def kappa(a: dict, b: dict) -> tuple[int, float | None]:
    shared = sorted(a.keys() & b.keys())
    if not shared:
        return 0, None
    x, y = np.array([a[k] for k in shared]), np.array([b[k] for k in shared])
    chance = x.mean() * y.mean() + (1 - x.mean()) * (1 - y.mean())
    return len(shared), None if chance == 1 else round(float(((x == y).mean() - chance) / (1 - chance)), 3)


def auc(scores: np.ndarray, truth: np.ndarray) -> float | None:
    """Chance that a track people gave the mood to scores above one they did not."""
    yes, no = scores[truth == 1], scores[truth == 0]
    if not len(yes) or not len(no):
        return None
    return round(float((yes[:, None] > no).mean() + 0.5 * (yes[:, None] == no).mean()), 3)


def predictions(db: sqlite3.Connection, ids: set[str]) -> dict[str, dict[str, dict[str, float]]]:
    """model -> mood -> track -> score. A missing CLAP tag is 0: the tag was not assigned."""
    out: dict = {"clap": {m: dict.fromkeys(ids, 0.0) for m in CLAP_MOODS}, "effnet": {m: {} for m in EFFNET_MOODS}}
    for track in ids:
        row = db.execute("SELECT moods_json FROM track_audio_features WHERE track_id=?", (track,)).fetchone()
        for mood, value in json.loads(row["moods_json"] or "{}").items() if row else []:
            if mood in out["effnet"]:
                out["effnet"][mood][track] = value
        for r in db.execute("SELECT tag_name, confidence FROM track_tags WHERE track_id=? AND model_source='clap_zero_shot'", (track,)):
            if r["tag_name"] in out["clap"]:
                out["clap"][r["tag_name"]][track] = r["confidence"]
    return out


def evaluate(db: sqlite3.Connection, sheets: list[dict]) -> dict:
    votes: dict[tuple[str, str], list[int]] = defaultdict(list)
    for sheet in sheets:
        for key, value in sheet.items():
            votes[key].append(value)
    truth = {k: int(np.mean(v) > 0.5) for k, v in votes.items() if np.mean(v) != 0.5}  # a tie is a disagreement, not a label
    models = predictions(db, {t for t, _ in truth})
    out: dict = {"judgements": len(truth), "ties_left_out": len(votes) - len(truth),
                 "agreement": [dict(zip(("shared", "kappa"), kappa(a, b), strict=True)) for a, b in combinations(sheets, 2)], "moods": {}}
    for model, moods in models.items():
        for mood, scores in moods.items():
            keys = [t for t, m in truth if m == mood and t in scores]
            y = np.array([truth[(t, mood)] for t in keys])
            if len(y) < MIN_JUDGED:
                out["moods"][f"{model}:{mood}"] = {"judged": len(y), "result": "too few judgements"}
                continue
            s = np.array([scores[t] for t in keys])
            said = s > 0 if model == "clap" else s >= 0.6  # the rules that assign the tag today
            hit = int((said & (y == 1)).sum())
            precision = hit / said.sum() if said.any() else None
            recall = hit / y.sum() if y.any() else None
            f1 = 2 * hit / (said.sum() + y.sum()) if said.any() or y.any() else None
            out["moods"][f"{model}:{mood}"] = {"judged": len(y), "people_said_yes": int(y.sum()), "tagged": int(said.sum()),
                                               **{k: None if v is None else round(float(v), 3) for k, v in
                                                  (("precision", precision), ("recall", recall), ("f1", f1))}, "auc": auc(s, y)}
    return out


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Mood labels by people, compared with the models")
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("sample")
    one.add_argument("--db", required=True)
    one.add_argument("--out", required=True, type=Path)
    one.add_argument("--n", type=int, default=60)
    one.add_argument("--seed", type=int, default=0, help="the same seed gives two people the same tracks")
    two = commands.add_parser("score")
    two.add_argument("--db", required=True)
    two.add_argument("sheets", nargs="+", type=Path)
    args = parser.parse_args(argv)
    db = connect(args.db)
    if args.command == "sample":
        rows = sample(db, args.n, args.seed)
        write_sheet(rows, args.out)
        print(f"{len(rows)} tracks written to {args.out}")
    else:
        json.dump(evaluate(db, [read_sheet(p) for p in args.sheets]), sys.stdout, indent=2)
        print()


if __name__ == "__main__":
    main()
