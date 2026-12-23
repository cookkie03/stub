"""Compare ways to order a playlist. Reads a private copy of the database and prints aggregate numbers only.

    OPENBLAS_NUM_THREADS=1 python docs/eval/sequencing/experiment.py COPY.db > results.json
"""
import json
import sqlite3
import sys
import time

import numpy as np

OBJECTIVES = {  # weights of tempo, key, sound, intensity step, genre; then the weight of the curve
    "smooth": ((0.35, 0.25, 0.20, 0.10, 0.10), 0.25),
    "journey": ((0.20, 0.15, 0.30, 0.15, 0.20), 0.60),
}
SAME_ARTIST = 0.5     # added to a join between two tracks that share an artist
DOUBLE_TIME = 0.25    # added to the tempo cost when it only fits at half or double time


def load(path):
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    rows = db.execute("""SELECT t.id, t.isrc, t.artists_json, t.duration_ms, f.*, e.embedding FROM tracks t
        JOIN track_audio_features f ON f.track_id = t.id JOIN track_embeddings e ON e.track_id = t.id
        WHERE f.bpm > 0 AND f.camelot_key IS NOT NULL ORDER BY t.id""").fetchall()
    moods = [json.loads(r["moods_json"]) for r in rows]
    rank = lambda v: np.argsort(np.argsort(np.nan_to_num(np.array(v, float), nan=np.nanmedian(np.array(v, float))))) / (len(v) - 1)
    raw = (rank([r["loudness_lufs"] for r in rows]) + rank([m.get("aggressive", np.nan) for m in moods])
           + rank([m.get("party", np.nan) for m in moods]) + 1 - rank([m.get("relaxed", np.nan) for m in moods]))
    labels = sorted({g["label"] for r in rows for g in json.loads(r["genres_json"])})
    index = {g: i for i, g in enumerate(labels)}
    genre = np.zeros((len(rows), len(labels)), np.float32)
    for i, r in enumerate(rows):
        for g in json.loads(r["genres_json"]):
            genre[i, index[g["label"]]] = g["score"]
    genre /= np.maximum(np.linalg.norm(genre, axis=1, keepdims=True), 1e-9)
    return db, {
        "id": [r["id"] for r in rows], "isrc": [r["isrc"] or r["id"] for r in rows],
        "artists": [{a.get("id") or a.get("name") for a in json.loads(r["artists_json"])} for r in rows],
        "bpm": np.array([r["bpm"] for r in rows]), "num": np.array([int(r["camelot_key"][:-1]) for r in rows]),
        "minor": np.array([r["camelot_key"][-1] == "A" for r in rows]),
        "strength": np.clip((np.array([r["key_strength"] or 0 for r in rows]) - 0.2) / 0.5, 0.3, 1),
        "intensity": rank(raw), "genre": genre, "emb": np.vstack([np.frombuffer(r["embedding"], "<f4") for r in rows]),
    }


def parts(d, ix, sound_scale):
    """Every pair of the pool, one matrix per signal, each from 0 (easy) to 1 (hard)."""
    lg = np.log2(d["bpm"][ix])
    gap = lg[:, None] - lg[None]
    ramp = lambda g: np.clip((2 ** np.abs(g) - 1 - 0.01) / 0.07, 0, 1)  # free up to 1%, worst from 8%
    tempo = np.minimum(ramp(gap), np.minimum(ramp(gap - 1), ramp(gap + 1)) + DOUBLE_TIME).clip(0, 1)
    step = np.abs(d["num"][ix][:, None] - d["num"][ix][None])
    step = np.minimum(step, 12 - step)
    same = d["minor"][ix][:, None] == d["minor"][ix][None]
    clash = np.where(same, np.select([step == 0, step == 1, step == 2], [0, 0.2, 0.6], 1), np.where(step == 0, 0.2, np.where(step == 1, 0.6, 1)))
    trust = np.minimum(d["strength"][ix][:, None], d["strength"][ix][None])
    key = clash * trust + 0.5 * (1 - trust)  # an unsure key pulls the cost to the middle
    cos = d["emb"][ix] @ d["emb"][ix].T
    sound = np.clip((sound_scale[1] - cos) / (sound_scale[1] - sound_scale[0]), 0, 1)
    mood = np.clip(np.abs(d["intensity"][ix][:, None] - d["intensity"][ix][None]) / 0.5, 0, 1)
    genre = 1 - np.clip(d["genre"][ix] @ d["genre"][ix].T, 0, 1)
    artist = np.array([[bool(d["artists"][a] & d["artists"][b]) for b in ix] for a in ix])
    return dict(tempo=tempo, key=key, sound=sound, mood=mood, genre=genre, clash=clash, cos=cos, artist=artist)


def curve(n):
    """Warm up, peak at about 70%, come down."""
    x = np.linspace(0, 1, n)
    return np.interp(x, [0, 0.7, 1], [0.1, 1.0, 0.35])


class Problem:
    def __init__(self, p, level, weights, bend, n=None, theme=None, pins=()):
        m = sum(w * p[k] for w, k in zip(weights, ("tempo", "key", "sound", "mood", "genre")))
        self.join = m + 0.5 * m * m  # a rough join costs more than two half-rough ones
        self.raw, self.size, self.n = m, len(level), n or len(level)
        self.pair = self.join + SAME_ARTIST * p["artist"]
        self.pair2 = 0.3 * SAME_ARTIST * p["artist"]
        r = np.argsort(np.argsort(level)) / max(1, len(level) - 1)
        self.place = bend * np.abs(r[:, None] - curve(self.n)[None])
        if theme is not None:
            self.place = self.place + theme[:, None]
        for track, pos in pins:
            self.place[track] += 10
            self.place[track, pos] -= 10

    def cost(self, orders):
        o = np.atleast_2d(orders)[:, :self.n]
        return (self.pair[o[:, :-1], o[:, 1:]].sum(1) + self.pair2[o[:, :-2], o[:, 2:]].sum(1)) / (self.n - 1) \
            + self.place[o, np.arange(self.n)].mean(1)


def neighbours(o, n, rng, count):
    out = np.repeat(o[None], count, 0)
    kind = rng.integers(0, 4 if len(o) > n else 3, count)
    for k in range(count):
        i, j = sorted(rng.choice(n, 2, replace=False))
        if kind[k] == 0:
            out[k, i:j + 1] = o[i:j + 1][::-1]
        elif kind[k] == 1:
            size = min(int(rng.integers(1, 4)), n - 1)
            i = int(rng.integers(0, n - size + 1))
            rest = np.concatenate([o[:i], o[i + size:n]])
            at = int(rng.integers(0, len(rest) + 1))
            out[k, :n] = np.concatenate([rest[:at], o[i:i + size], rest[at:]])
        elif kind[k] == 2:
            out[k, i], out[k, j] = o[j], o[i]
        else:
            r = int(rng.integers(n, len(o)))
            out[k, i], out[k, r] = o[r], o[i]
    return out


def search(pr, start, seconds, rng, batch=48):
    """Simulated annealing over reversals, moved blocks and swaps, then a cold finish. Keeps the best order seen."""
    cur, c = start.copy(), float(pr.cost(start)[0])
    best, b, t0 = cur, c, time.perf_counter()
    while (f := (time.perf_counter() - t0) / seconds) < 1:
        temp = 0.02 * (1 - f / 0.85) ** 2 if f < 0.85 else 0
        cand = neighbours(cur, pr.n, rng, batch)
        costs = pr.cost(cand)
        k = int(np.argmin(costs))
        if costs[k] < c or (temp and rng.random() < np.exp((c - costs[k]) / temp)):
            cur, c = cand[k], float(costs[k])
            if c < b:
                best, b = cur, c
    return best


def greedy(pair, start):
    left, o = set(range(len(pair))) - {start}, [start]
    while left:
        o.append(min(left, key=lambda j: pair[o[-1], j]))
        left.discard(o[-1])
    return np.array(o)


def exact(pr):
    """Best possible order by dynamic programming over subsets (no two-apart artist term)."""
    n = pr.n
    best = {(1 << i, i): (pr.place[i, 0] / n, None) for i in range(n)}
    layer = list(best)
    for pos in range(1, n):
        new = {}
        for mask, last in layer:
            c = best[(mask, last)][0]
            for j in range(n):
                if not mask >> j & 1:
                    v = c + pr.pair[last, j] / (n - 1) + pr.place[j, pos] / n
                    key = (mask | 1 << j, j)
                    if key not in new or v < new[key][0]:
                        new[key] = (v, last)
        best = new
        layer = list(new)
    return min(v for v, _ in best.values())


def pool(d, rng, size, extra=0):
    """Candidates around three seed tracks: closest by sound, one per recording, at most two per artist, not near-identical."""
    seed = int(rng.integers(len(d["id"])))
    near = np.argsort(-(d["emb"] @ d["emb"][seed]))[:40]
    theme = d["emb"][[seed, *rng.choice(near[1:], 2, replace=False)]].mean(0)
    fit = d["emb"] @ theme
    chosen, count, seen = [], {}, set()
    for i in np.argsort(-fit)[:3000]:
        if d["isrc"][i] in seen or any(count.get(a, 0) >= 2 for a in d["artists"][i]):
            continue
        if chosen and (d["emb"][chosen] @ d["emb"][i]).max() > 0.97:
            continue
        chosen.append(int(i))
        seen.add(d["isrc"][i])
        for a in d["artists"][i]:
            count[a] = count.get(a, 0) + 1
        if len(chosen) == size + extra:
            break
    ix = np.array(chosen)
    f = fit[ix]
    return ix, 0.15 * (f[0] - f) / max(f[0] - f[-1], 1e-9)


def measure(d, ix, p, pr, o):
    o = o[:pr.n]
    a, b = o[:-1], o[1:]
    lg = np.log2(d["bpm"][ix][o])
    gap = np.abs(np.diff(lg))
    gap = 2 ** np.minimum(gap, np.abs(gap - 1)) - 1
    level = d["intensity"][ix][o]
    r = lambda v: np.argsort(np.argsort(v))
    near = np.mean([p["artist"][o[i], o[j]] for i in range(pr.n) for j in range(i + 1, min(i + 4, pr.n))])
    return {"cost": float(pr.cost(o)[0]), "join": float(pr.raw[a, b].mean()), "worst_join": float(pr.raw[a, b].max()),
            "tempo_jumps": float((gap > 0.06).mean()), "key_clashes": float((p["clash"][a, b] >= 1).mean()),
            "sound_alike": float(p["cos"][a, b].mean()), "curve_fit": float(np.corrcoef(r(level), r(curve(pr.n)))[0, 1]),
            "artist_near": float(near)}


def main(path):
    db, d = load(path)
    rng = np.random.default_rng(15)
    s = rng.integers(0, len(d["id"]), (20000, 2))
    scale = np.percentile((d["emb"][s[:, 0]] * d["emb"][s[:, 1]]).sum(1), [5, 99])
    out = {"tracks": len(d["id"]), "sound_scale": scale.round(3).tolist(), "sizes": {}}

    for size, seconds, pools in ((25, 0.5, 40), (50, 1, 25), (100, 2, 15)):
        res = {o: {} for o in OBJECTIVES}
        clock = {}
        for _ in range(pools):
            ix, theme = pool(d, rng, size, size // 2)
            for name, (w, bend) in OBJECTIVES.items():
                core = ix[:size]
                t = time.perf_counter()
                p = parts(d, core, scale)
                pr = Problem(p, d["intensity"][core], w, bend, theme=theme[:size])
                clock.setdefault("matrix", []).append(time.perf_counter() - t)
                bk = 0.6 * p["tempo"] + 0.4 * p["key"]
                low = int(np.argmin(d["intensity"][core]))
                orders = {"random": [rng.permutation(size) for _ in range(20)]}
                for label, make in (("bpm", lambda: np.argsort(d["bpm"][core])),
                                    ("bpm_key", lambda: search(Problem(p, d["intensity"][core], (.6, .4, 0, 0, 0), 0), np.argsort(d["bpm"][core]), seconds, rng)),
                                    ("greedy", lambda: greedy(pr.pair, low)),
                                    ("search", lambda: search(pr, greedy(pr.pair, low), seconds, rng))):
                    t = time.perf_counter()
                    orders[label] = [make()]
                    clock.setdefault(label, []).append(time.perf_counter() - t)
                for label, os_ in orders.items():
                    ms = [measure(d, core, p, pr, o) for o in os_]
                    res[name].setdefault(label, []).append({k: np.mean([m[k] for m in ms]) for k in ms[0]})
                pw = parts(d, ix, scale)  # the same search, allowed to trade a track for one in reserve
                wide = Problem(pw, d["intensity"][ix], w, bend, n=size, theme=theme)
                o = search(wide, np.concatenate([orders["search"][0], np.arange(size, len(ix))]), seconds, rng)
                res[name].setdefault("search_reserve", []).append(measure(d, ix, pw, wide, o))
        out["sizes"][size] = {"pools": pools, "seconds": {k: round(float(np.median(v)), 4) for k, v in clock.items()},
                              "wins_over_greedy": {o: float(np.mean([a["cost"] < b["cost"] for a, b in zip(r["search"], r["greedy"])])) for o, r in res.items()},
                              "wins_over_bpm_key": {o: float(np.mean([a["cost"] < b["cost"] for a, b in zip(r["search"], r["bpm_key"])])) for o, r in res.items()},
                              **{o: {m: {k: round(float(np.mean([x[k] for x in v])), 3) for k in v[0]} for m, v in r.items()} for o, r in res.items()}}
        print(size, "done", file=sys.stderr)

    gaps = {"search": [], "greedy": []}  # distance from the best possible order, on problems small enough to solve
    for _ in range(20):
        ix, theme = pool(d, rng, 12)
        p = parts(d, ix, scale)
        pr = Problem(p, d["intensity"][ix], *OBJECTIVES["smooth"], theme=theme)
        pr.pair2 = pr.pair2 * 0
        top = exact(pr)
        g = greedy(pr.pair, int(np.argmin(d["intensity"][ix])))
        gaps["greedy"].append(float(pr.cost(g)[0]) / top - 1)
        gaps["search"].append(float(pr.cost(search(pr, g, 0.3, rng))[0]) / top - 1)
    out["gap_to_best_12"] = {k: {"mean": round(float(np.mean(v)), 4), "max": round(float(np.max(v)), 4)} for k, v in gaps.items()}

    ix, theme = pool(d, rng, 100)  # is two seconds enough for 100 tracks?
    pr = Problem(parts(d, ix, scale), d["intensity"][ix], *OBJECTIVES["smooth"], theme=theme)
    g = greedy(pr.pair, 0)
    out["time_100"] = {str(s): round(float(np.mean([pr.cost(search(pr, g, s, np.random.default_rng(k)))[0] for k in range(3)])), 4) for s in (0.5, 1, 2, 4, 8, 16)}

    # Does the join cost know anything it was not told? Neighbours in other people's playlists against random pairs of the same list.
    at = {t: i for i, t in enumerate(d["id"])}
    wins, lists = {k: [] for k in ("tempo", "key", "sound", "mood", "genre", "all")}, 0
    for (pid,) in db.execute("SELECT id FROM playlists WHERE is_owned = 0 AND kind = 'playlist' AND removed_remotely_at IS NULL"):
        o = [at.get(r[0]) for r in db.execute("SELECT track_id FROM playlist_items WHERE playlist_id = ? ORDER BY position", (pid,))][:150]
        pos = [k for k, v in enumerate(o) if v is not None]
        if len(pos) < 20:
            continue
        ix = np.array([o[k] for k in pos])
        p = parts(d, ix, scale)
        m = {k: p[k] for k in ("tempo", "key", "sound", "mood", "genre")}
        m["all"] = sum(w * m[k] for w, k in zip(OBJECTIVES["smooth"][0], ("tempo", "key", "sound", "mood", "genre")))
        adj = [k for k in range(len(pos) - 1) if pos[k + 1] == pos[k] + 1 and not p["artist"][k, k + 1]]
        off = ~p["artist"] & ~np.eye(len(ix), dtype=bool)
        if len(adj) < 10:
            continue
        lists += 1
        for k, v in m.items():
            wins[k].append(float(np.mean([v[a, a + 1] for a in adj]) / v[off].mean() - 1))
    out["neighbours_vs_random_in_others_playlists"] = {"playlists": lists, **{k: {"mean_change": round(float(np.mean(v)), 3), "lower_in": round(float(np.mean(np.array(v) < 0)), 3)} for k, v in wins.items()}}
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
