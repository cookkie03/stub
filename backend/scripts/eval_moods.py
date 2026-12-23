"""What Essentia/EffNet and CLAP really say about mood (#7), measured on a copy of the library.

    python backend/scripts/eval_moods.py --db /private/copy.db --text-cache /private/cache --out docs/eval/moods.json

There are no human labels in here, so nothing below is an accuracy. It checks what can be checked without them:
distributions, whether two independent models agree on the same idea, how much genre explains, whether a second
analysis of the same recording gives the same answer, and whether the era tag follows the release year.
Aggregates only: no track, artist or playlist name is written. For human labels see ``mood_annotation.py``.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

HEADS = ("happy", "sad", "relaxed", "aggressive", "party")
# CLAP tag -> the EffNet output that claims to measure the same (or, with a minus, the opposite) thing.
PAIRS = {"aggressive": "aggressive", "melancholic": "sad", "chill": "relaxed", "uplifting": "happy", "euphoric": "party",
         "dark": "-happy", "instrumental": "instrumentalness", "vocal-heavy": "-instrumentalness", "groove": "danceability"}
OPPOSITES = [("happy", "sad"), ("relaxed", "aggressive"), ("sad", "party")]


def ranks(x: np.ndarray) -> np.ndarray:
    _, inverse, counts = np.unique(x, return_inverse=True, return_counts=True)
    ends = np.cumsum(counts)
    return (ends - (counts - 1) / 2)[inverse]


def spearman(a: np.ndarray, b: np.ndarray) -> float:
    ok = ~(np.isnan(a) | np.isnan(b))
    if ok.sum() < 10 or np.ptp(a[ok]) == 0 or np.ptp(b[ok]) == 0:
        return float("nan")
    return float(np.corrcoef(ranks(a[ok]), ranks(b[ok]))[0, 1])


def variance_explained(x: np.ndarray, groups: np.ndarray) -> float:
    """Eta squared: the share of the variance that lies between the groups."""
    ok = ~np.isnan(x)
    x, groups = x[ok], groups[ok]
    mean = x.mean()
    between = sum((groups == g).sum() * (x[groups == g].mean() - mean) ** 2 for g in np.unique(groups))
    return float(between / ((x - mean) ** 2).sum())


def load(db: sqlite3.Connection) -> dict:
    db.row_factory = sqlite3.Row
    rows = db.execute("""SELECT f.track_id, f.danceability, f.instrumentalness, f.moods_json, f.genres_json, f.source_video_id,
                                e.embedding, t.isrc, t.release_date FROM track_audio_features f JOIN tracks t ON t.id = f.track_id
                         JOIN track_embeddings e ON e.track_id = f.track_id ORDER BY f.track_id""").fetchall()
    moods = [json.loads(r["moods_json"] or "{}") for r in rows]
    values = {h: np.array([m.get(h, np.nan) for m in moods], dtype=float) for h in HEADS}
    for k in ("danceability", "instrumentalness"):
        values[k] = np.array([np.nan if r[k] is None else r[k] for r in rows], dtype=float)
    genres = [json.loads(r["genres_json"] or "[]") for r in rows]
    return {"ids": [r["track_id"] for r in rows], "values": values, "isrc": [r["isrc"] for r in rows],
            "genre": np.array([g[0]["label"].split("---")[0] if g else "Unknown" for g in genres]),
            "video": [r["source_video_id"] for r in rows],
            "year": np.array([int((r["release_date"] or "0")[:4]) for r in rows]),
            "embedding": np.vstack([np.frombuffer(r["embedding"], dtype="<f4") for r in rows])}


def clap_similarities(db: sqlite3.Connection, data: dict, cache: Path) -> dict[str, np.ndarray]:
    """Raw track-prompt cosine, from the text vectors the worker cached for this exact vocabulary."""
    from backend.app.audio.models import CLAP_CKPT
    from backend.app.audio.models import _text_cache_path as cache_path

    vocabulary = db.execute("SELECT tag_name, prompt FROM tag_vocabulary WHERE enabled=1 ORDER BY tag_name").fetchall()
    path = cache / cache_path([v["prompt"] for v in vocabulary]).name
    if not path.exists():
        raise SystemExit(f"No cached text vectors for this vocabulary and {CLAP_CKPT.name}: expected {path}")
    sims = data["embedding"] @ np.load(path).T
    return {v["tag_name"]: sims[:, i].astype(float) for i, v in enumerate(vocabulary)}


def analyse(db: sqlite3.Connection, cache: Path) -> dict:
    data = load(db)
    values, genre, year = data["values"], data["genre"], data["year"]
    sims = clap_similarities(db, data, cache)
    genres = [g for g, _ in Counter(genre).most_common(4)]
    out: dict = {"tracks": len(data["ids"]), "genres": dict(Counter(genre.tolist()).most_common(6))}
    out["distribution"] = {k: {**{f"p{q}": round(float(np.nanpercentile(v, q)), 3) for q in (5, 25, 50, 75, 95)},
                               "tagged": round(float((v >= 0.6).mean()), 3) if k in HEADS else None,
                               "genre_eta2": round(variance_explained(v, genre), 3)} for k, v in values.items()}
    out["agreement"] = {}
    for tag, head in PAIRS.items():
        if tag in sims:
            other = -values[head[1:]] if head.startswith("-") else values[head]
            out["agreement"][tag] = {"against": head, "all": round(spearman(sims[tag], other), 2),
                                     **{g: round(spearman(sims[tag][genre == g], other[genre == g]), 2) for g in genres}}
    out["effnet_correlations"] = {f"{a}/{b}": round(spearman(values[a], values[b]), 2)
                                  for i, a in enumerate(HEADS) for b in HEADS[i + 1:]}
    out["opposites_both_tagged"] = {f"{a}+{b}": round(float(((values[a] >= 0.6) & (values[b] >= 0.6)).mean()), 4) for a, b in OPPOSITES}
    out["clap_mood_correlations"] = {f"{a}/{b}": round(spearman(sims[a], sims[b]), 2) for a, b in
                                     [("euphoric", "uplifting"), ("dark", "melancholic"), ("chill", "dreamy"), ("aggressive", "chill"),
                                      ("uplifting", "melancholic")] if a in sims and b in sims}
    out["clap_genre_eta2"] = {t: round(variance_explained(sims[t], genre), 3) for t in
                              ("euphoric", "dark", "melancholic", "uplifting", "hypnotic", "dreamy", "aggressive", "chill") if t in sims}
    # CLAP tags are a softmax inside the category: how many tracks carry one, whatever the track is.
    out["clap_tag_rate"] = {r[0]: round(r[1] / len(data["ids"]), 3) for r in db.execute(
        "SELECT category, COUNT(DISTINCT track_id) FROM track_tags WHERE model_source='clap_zero_shot' GROUP BY 1")}
    tagged = defaultdict(set)
    for r in db.execute("SELECT tag_name, track_id FROM track_tags WHERE category='era' AND model_source='clap_zero_shot'"):
        tagged[r[0]].add(r[1])
    in_years = {"golden-era-edm": (2012, 2016), "modern-mainstage": (2020, 2100)}
    out["era_tag"] = {}
    for tag, (lo, hi) in in_years.items():
        has = np.array([i in tagged[tag] for i in data["ids"]])
        ok = (year >= lo) & (year <= hi)
        electronic = genre == "Electronic"
        out["era_tag"][tag] = {"years": f"{lo}-{hi if hi < 2100 else ''}", "n": int(has.sum()), "released_in_years": round(float(ok[has].mean()), 3),
                               "base_rate": round(float(ok.mean()), 3), "not_electronic": round(float((~electronic)[has].mean()), 3)}
    groups = defaultdict(list)
    for i, isrc in enumerate(data["isrc"]):
        if isrc:
            groups[isrc].append(i)
    twins = [(g[0], j) for g in groups.values() for j in g[1:] if data["video"][g[0]] != data["video"][j]]
    a, b = np.array([t[0] for t in twins], dtype=int), np.array([t[1] for t in twins], dtype=int)
    out["retest"] = {"pairs": len(twins), **{k: {"spearman": round(spearman(v[a], v[b]), 2), "mean_abs_diff": round(float(np.nanmean(np.abs(v[a] - v[b]))), 3)}
                                            for k, v in values.items()}}
    out["retest"]["clap"] = {t: round(spearman(sims[t][a], sims[t][b]), 2) for t in out["clap_genre_eta2"]}
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--text-cache", required=True, type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    db = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    text = json.dumps(analyse(db, args.text_cache), indent=2) + "\n"
    if args.out:
        args.out.write_text(text)
    print(text)


if __name__ == "__main__":
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    main()
