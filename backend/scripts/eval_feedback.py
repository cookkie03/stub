"""What feedback would change in the ranking (#17, D052).

There is hardly any real feedback yet, so this SIMULATES it and says so: some filed tracks are hidden from every Target, as if
they had never been filed. A part of them is then "judged": the engine shows its first three Targets for each and the hidden
membership answers yes or no. The rest measures the ranking. A track missing from a Target is not proof that it does not fit,
so the simulated "no" is harsher than a person's. Nothing here is stored as feedback, and only totals are printed.

    python -m backend.scripts.eval_feedback --synthetic
    python -m backend.scripts.eval_feedback --db /path/to/a/copy.db
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict

import numpy as np

from backend.app.feedback import Given
from backend.app.matching import Engine, build_profile
from backend.scripts.eval_matching import HARD, real_engine, synthetic_engine

SHOWN = 3


def split(engine: Engine, hidden: int, seed: int):
    """(owners of each recording, recordings to judge, recordings to test), drawn evenly across Targets."""
    rng = np.random.default_rng(seed)
    owners, by_target = defaultdict(set), []
    for p in engine.targets:
        for m in p.members:
            owners[engine.tracks[m].recording].add(p.playlist_id)
    for p in engine.targets:
        names = sorted({engine.tracks[m].recording for m in p.members})
        by_target.append(list(rng.permutation(names))[:max(0, len(names) // 2)])  # half of a Target always stays
    drawn: list[str] = []
    while len(drawn) < hidden and any(by_target):
        for names in by_target:
            if names and (name := names.pop()) not in drawn:
                drawn.append(name)
    drawn = [str(n) for n in rng.permutation(drawn[:hidden])]
    return owners, drawn[::2], drawn[1::2]


def rebuilt(engine: Engine, members: dict[int, list], given: Given) -> Engine:
    profiles = [build_profile(p.playlist_id, p.name, given.teach(p.playlist_id, members[p.playlist_id], engine.tracks))
                for p in engine.targets]
    return Engine(engine.tracks, profiles, engine.weights, said=given.fits)


def measure(engine: Engine, ids: list[str], owners: dict) -> tuple[dict, list]:
    first, hits = [], defaultdict(list)
    for track_id in ids:
        order = [r.playlist_id for r in engine.rank(track_id)]
        own = owners[engine.tracks[track_id].recording]
        first.append(order[0])
        for target in own:  # each owner against the Targets that are not (D049)
            place = 1 + sum(o not in own for o in order[:order.index(target)])
            hits[target].append((place == 1, place <= 3, 1 / place))
    macro = np.mean([np.mean(v, axis=0) for v in hits.values()], axis=0)
    return dict(zip(("hit@1", "hit@3", "mrr"), (round(float(v), 3) for v in macro), strict=True)), first


def simulate(engine: Engine, hidden: int, seed: int = 0, wrong: float = 0.15) -> dict:
    owners, judge, test = split(engine, hidden, seed)
    away = set(judge) | set(test)
    members = {p.playlist_id: [engine.tracks[m] for m in p.members if engine.tracks[m].recording not in away] for p in engine.targets}
    one = {}
    for t in engine.tracks.values():
        one.setdefault(t.recording, t.id)
    ids = [one[r] for r in test]
    start = rebuilt(engine, members, Given())
    answers = {}
    for recording in judge:
        for r in start.rank(one[recording])[:SHOWN]:
            answers[recording, r.playlist_id] = "yes" if r.playlist_id in owners[recording] else "no"
    rng = np.random.default_rng(seed)
    noisy = {k: ({"yes": "no", "no": "yes"}[v] if rng.random() < wrong else v) for k, v in answers.items()}
    base, first = measure(start, ids, owners)
    out = {"judged_tracks": len(judge), "test_tracks": len(test), "yes": sum(v == "yes" for v in answers.values()),
           "no": sum(v == "no" for v in answers.values()), "arms": {"no feedback": {**base, "first_changed": 0.0}}}

    def arm(name: str, fits: dict) -> None:
        result, now_first = measure(rebuilt(engine, members, Given(fits)), ids, owners)
        out["arms"][name] = {**result, "first_changed": round(float(np.mean([a != b for a, b in zip(first, now_first, strict=True)])), 3)}

    for n in (1, 30, 100):
        some = set(judge[:n])
        arm(f"{n} judged", {k: v for k, v in answers.items() if k[0] in some})
    arm("all judged", answers)
    arm(f"all judged, {wrong:.0%} of answers wrong", noisy)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db", help="a COPY of the database")
    parser.add_argument("--user")
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--hidden", type=int, default=1200)
    parser.add_argument("--seeds", type=int, default=3)
    args = parser.parse_args()
    engine = real_engine(args.db, args.user) if args.db else synthetic_engine(HARD)
    runs = [simulate(engine, args.hidden, seed) for seed in range(args.seeds)]
    mean = {name: {k: round(float(np.mean([r["arms"][name][k] for r in runs])), 3) for k in runs[0]["arms"][name]} for name in runs[0]["arms"]}
    print(json.dumps({**{k: round(float(np.mean([r[k] for r in runs]))) for k in ("judged_tracks", "test_tracks", "yes", "no")},
                      "arms": mean}, indent=1))


if __name__ == "__main__":
    main()
