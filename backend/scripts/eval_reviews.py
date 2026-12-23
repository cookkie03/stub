"""Does the review of Target memberships (D056) ask about the right tracks?

    python backend/scripts/eval_reviews.py     # synthetic library, writes docs/eval/membership-review.md

The generator of eval_matching.py puts a known share of tracks into the wrong Target: their sound comes from another
one. A good review proposes to move those to where they belong, and leaves everybody else alone.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app import reviews  # noqa: E402
from backend.app.matching import Engine, build_profile  # noqa: E402
from backend.scripts.eval_matching import GENERATOR, HARD, synthetic_engine  # noqa: E402

SEEDS = range(7, 12)


def trimmed(engine: Engine, margin: float, confidence: int) -> Engine:
    """The same library with every Target learned only from the members the first pass had no doubts about."""
    profiles = []
    for p in engine.targets:
        keep = [m for m in p.members if (a := reviews.advise(engine, m, {p.playlist_id}, margin, confidence).get(p.playlist_id)) is None or a.kind == "home"]
        profiles.append(build_profile(p.playlist_id, p.name, [engine.tracks[m] for m in keep]))
    out = Engine(engine.tracks, profiles, engine.weights)
    out.sounds, out.homes = engine.sounds, {m: p.playlist_id for p in engine.targets for m in p.members}
    return out


def measure(engine: Engine, margin: float, confidence: int) -> dict:
    homes = getattr(engine, "homes", None) or {m: p.playlist_id for p in engine.targets for m in p.members}
    c = {"members": 0, "misplaced": 0, "asked": 0, "moves": 0, "right": 0, "disturbed": 0, "disturbed_doubt": 0}
    for track, home in homes.items():
        a = reviews.advise(engine, track, {home}, margin, confidence).get(home)
        wrong = engine.sounds[track] != home
        c["members"] += 1
        c["misplaced"] += wrong
        if not a or a.kind == "home":
            continue
        c["asked"] += 1
        c["moves"] += a.kind == "move"
        c["right"] += a.kind == "move" and a.best.playlist_id == engine.sounds[track]
        c["disturbed"] += a.kind == "move" and not wrong
        c["disturbed_doubt"] += a.kind == "doubt" and not wrong
    return c


def run(gen: dict, margin: float, confidence: int, trim: bool) -> dict:
    total: dict = {}
    for seed in SEEDS:
        engine = synthetic_engine({**gen, "seed": seed})
        if trim:
            engine = trimmed(engine, margin, confidence)
        for k, v in measure(engine, margin, confidence).items():
            total[k] = total.get(k, 0) + v
    return total


def main() -> None:
    lines = []
    for name, gen in (("Standard", GENERATOR), ("Hard", HARD)):
        lines += [f"## {name} library", "", "| Margin | Confidence | Profile | Asked | Moves | Right Target | Misplaced found | Well placed, move proposed |",
                  "|---|---|---|---|---|---|---|---|"]
        for margin in (0.0, 0.5, 1.0, 1.5, 2.0):
            for confidence in (0, 30, 50):
                for trim in (False, True):
                    c = run(gen, margin, confidence, trim)
                    kept = c["members"] - c["misplaced"]
                    lines.append(f"| {margin:.1f} | {confidence} | {'trimmed' if trim else 'all members'} | {c['asked'] / c['members']:.1%} | {c['moves']} | "
                                 f"{c['right'] / max(1, c['moves']):.0%} | {c['right'] / c['misplaced']:.0%} | {c['disturbed'] / kept:.1%} |")
        lines.append("")
    print("\n".join(lines))
    if "--write" in sys.argv:
        out = ROOT / "docs" / "eval" / "membership-review.md"
        head = out.read_text().split("## Standard library")[0] if out.exists() else ""
        out.write_text(head + "\n".join(lines))


if __name__ == "__main__":
    main()
