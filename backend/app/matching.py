"""Matching engine (D023): Target profiles learned from their own tracks.

A profile holds the CLAP centroid and member embeddings, the BPM band (p10-p90),
the Camelot distribution, tag and genre frequencies and recurring artists. A track
is scored against every Target with a weighted mean of the components that have
data on both sides. ``confidence`` is a calibrated probability that the best Target is
right (D033): a logistic model on the softmax share, the score, the margin over the
runner-up and the evidence coverage, fitted by leave-one-out on the user's own Targets.
A track matched only on artist overlap therefore no longer reads as 100%. Rejected (track, Target) pairs are
never proposed again; past approvals of the same artist into a Target help.
"""
from __future__ import annotations

import json
import math
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

EMBEDDING_MODEL = "clap-laion-music"
WEIGHTS_FILE = Path(__file__).with_name("matching_weights.json")
DEFAULT_WEIGHTS = {"clap": 0.40, "artist": 0.20, "tags": 0.12, "genre": 0.10, "bpm": 0.08, "key": 0.05, "history": 0.05}
TEMPERATURE = 0.08
KNN = 5


SIGNALS = ("clap", "artist", "tags", "genre", "bpm", "key")  # history is a bonus, not evidence about the sound


def calibration_features(share: float, score: float, margin: float, coverage: float) -> list[float]:
    share = min(max(share, 1e-6), 1 - 1e-6)
    return [math.log(share / (1 - share)), score, margin, coverage, score * coverage]


COVERAGE_GROUPS = (0.3, 1.01)  # artist-only evidence vs evidence that includes audio: they calibrate very differently


def calibrated(features: list[float], model: dict | None) -> float | None:
    """P(best Target is right). One logistic per evidence group; features are clamped to the range seen
    in training, so an unusual margin (e.g. 1.0 against empty Targets) cannot extrapolate to 100%."""
    if not model:
        return None
    groups = model.get("groups") or [model]
    coverage = features[3]
    group = next((g for g in groups if coverage < g.get("max_coverage", 2.0)), groups[-1])
    lo, hi = group.get("lo"), group.get("hi")
    x = [min(max(f, a), b) for f, a, b in zip(features, lo, hi, strict=True)] if lo and hi else features
    z = group["intercept"] + sum(c * f for c, f in zip(group["coef"], x, strict=True))
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


def load_weights() -> dict[str, float]:
    if WEIGHTS_FILE.exists():
        return {**DEFAULT_WEIGHTS, **json.loads(WEIGHTS_FILE.read_text())}
    return dict(DEFAULT_WEIGHTS)


def camelot_compat(a: str | None, b: str | None) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    na, la, nb, lb = int(a[:-1]), a[-1], int(b[:-1]), b[-1]
    if na == nb:  # relative major/minor
        return 0.8
    if la == lb and (abs(na - nb) == 1 or abs(na - nb) == 11):
        return 0.8
    return 0.0


def _cos(a: dict[str, float], b: dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    dot = sum(v * b.get(k, 0.0) for k, v in a.items())
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


@dataclass
class TrackData:
    id: str
    title: str = ""
    artists: list[tuple[str, str]] = field(default_factory=list)  # (id, name)
    bpm: float | None = None
    camelot: str | None = None
    tags: dict[str, float] = field(default_factory=dict)
    genres: dict[str, float] = field(default_factory=dict)
    embedding: np.ndarray | None = None
    isrc: str | None = None

    @property
    def recording(self) -> str:
        """Same recording under several Spotify ids (single, album, deluxe): the ISRC says so, else the id stands alone."""
        return self.isrc or self.id


@dataclass
class Profile:
    playlist_id: int
    name: str
    members: list[str]
    centroid: np.ndarray | None
    matrix: np.ndarray | None  # member embeddings (n, d)
    bpm_band: tuple[float, float, float] | None  # p10, median, p90
    camelot: Counter
    tags: dict[str, float]
    genres: dict[str, float]
    artists: Counter
    artist_names: dict[str, str]


@dataclass
class Ranked:
    playlist_id: int
    name: str
    score: float
    confidence: int
    reasons: list[str]
    components: dict[str, float]
    share: float = 0.0
    coverage: float = 0.0


def build_profile(playlist_id: int, name: str, members: list[TrackData], override: dict | None = None) -> Profile:
    embs = [m.embedding for m in members if m.embedding is not None]
    matrix = np.vstack(embs) if embs else None
    centroid = None
    if matrix is not None and len(embs) >= 2:
        c = matrix.mean(axis=0)
        centroid = c / (np.linalg.norm(c) or 1.0)
    bpms = [m.bpm for m in members if m.bpm]
    band = (float(np.percentile(bpms, 10)), float(np.median(bpms)), float(np.percentile(bpms, 90))) if len(bpms) >= 3 else None
    tags: dict[str, float] = defaultdict(float)
    genres: dict[str, float] = defaultdict(float)
    artists: Counter = Counter()
    names: dict[str, str] = {}
    for m in members:
        for k, v in m.tags.items():
            tags[k] += v
        for k, v in m.genres.items():
            genres[k] += v
        for aid, aname in m.artists:
            artists[aid] += 1
            names[aid] = aname
    n = max(1, len(members))
    camelot = Counter(m.camelot for m in members if m.camelot)
    profile = Profile(playlist_id, name, [m.id for m in members], centroid, matrix, band, camelot,
                      {k: v / n for k, v in tags.items()}, {k: v / n for k, v in genres.items()}, artists, names)
    if override:
        if "bpm_min" in override and "bpm_max" in override:
            lo, hi = float(override["bpm_min"]), float(override["bpm_max"])
            profile.bpm_band = (lo, (lo + hi) / 2, hi)
        if override.get("camelot"):
            profile.camelot = Counter({k: 1 for k in override["camelot"]})
        if override.get("tags"):
            profile.tags = {**profile.tags, **{k: float(v) for k, v in override["tags"].items()}}
    return profile


def _bpm_score(bpm: float, band: tuple[float, float, float]) -> float:
    lo, _, hi = band
    best = 0.0
    for candidate in (bpm, bpm * 2, bpm / 2):  # half/double-time are compatible
        if lo <= candidate <= hi:
            return 1.0
        distance = min(abs(candidate - lo), abs(candidate - hi))
        best = max(best, math.exp(-distance / 6.0))
    return best


def artist_score(profile: Profile, hits: list[tuple[str, str]]) -> float:
    """How strongly shared artists tie a track to a Target.

    The count term saturates around 7 tracks, so on its own a Target where the artist is 1 track in 500 ties with
    one built around that artist. Scaling by the artist's share of the Target breaks those ties (on the real
    library: +8 points of top-1 in leave-one-out, D035).
    """
    count = min(1.0, sum(math.log2(1 + profile.artists[a]) for a, _ in hits) / 3.0)
    share = max(profile.artists[a] for a, _ in hits) / max(1, len(profile.members))
    return count * (0.4 + 0.6 * min(1.0, 2 * share ** 0.5))


class Engine:
    def __init__(self, tracks: dict[str, TrackData], profiles: list[Profile], weights: dict[str, float] | None = None,
                 rejected: set[tuple[str, int]] | None = None, approvals: dict[tuple[str, int], int] | None = None):
        self.tracks = tracks
        self.targets = profiles
        self.weights = weights or load_weights()
        self.rejected = rejected or set()
        self.approvals = approvals or {}

    # ----- loading ----------------------------------------------------------
    @classmethod
    def load(cls, db: sqlite3.Connection, user_id: str, weights: dict[str, float] | None = None) -> Engine:
        tracks = load_tracks(db)
        targets = db.execute(
            "SELECT id, name, profile_override FROM playlists WHERE spotify_user_id=? AND role='target' AND removed_remotely_at IS NULL",
            (user_id,)).fetchall()
        profiles = []
        for t in targets:
            ids = [r[0] for r in db.execute("SELECT DISTINCT track_id FROM playlist_items WHERE playlist_id=?", (t["id"],))]
            override = json.loads(t["profile_override"]) if t["profile_override"] else None
            profiles.append(build_profile(t["id"], t["name"], [tracks[i] for i in ids if i in tracks], override))
        rejected = {(r[0], r[1]) for r in db.execute(
            "SELECT track_id, target_playlist_id FROM decisions WHERE spotify_user_id=? AND decision='rejected'", (user_id,))}
        approvals: dict[tuple[str, int], int] = Counter()
        for r in db.execute(
                """SELECT t.artists_json, d.target_playlist_id FROM decisions d JOIN tracks t ON t.id = d.track_id
                   WHERE d.spotify_user_id=? AND d.decision='approved' GROUP BY d.track_id, d.target_playlist_id""", (user_id,)):
            for artist in json.loads(r[0] or "[]"):
                approvals[(artist.get("id"), r[1])] += 1
        return cls(tracks, profiles, weights, rejected, approvals)

    # ----- scoring ----------------------------------------------------------
    def components(self, track: TrackData, profile: Profile, exclude_self: bool = False) -> tuple[dict[str, float], list[str]]:
        comp: dict[str, float] = {}
        reasons: list[str] = []
        if track.embedding is not None and profile.matrix is not None and len(profile.members) >= 2:
            matrix, centroid = profile.matrix, profile.centroid
            sims = matrix @ track.embedding
            if exclude_self:
                sims = sims[sims < 0.9999]
            if len(sims):
                knn = float(np.sort(sims)[-KNN:].mean())
                cen = float(centroid @ track.embedding) if centroid is not None else knn
                comp["clap"] = max(0.0, 0.5 * knn + 0.5 * cen)
                reasons.append(f"Sounds like “{profile.name}” (CLAP {comp['clap']:.2f})")
        if profile.artists:
            hits = [(aid, name) for aid, name in track.artists if profile.artists.get(aid)]
            comp["artist"] = artist_score(profile, hits) if hits else 0.0
            if hits:
                aid, name = hits[0]
                reasons.append(f"Artist already there: {name} ({profile.artists[aid]} tracks)")
        if track.bpm and profile.bpm_band:
            comp["bpm"] = _bpm_score(track.bpm, profile.bpm_band)
            lo, _, hi = profile.bpm_band
            if comp["bpm"] >= 0.99:
                reasons.append(f"BPM {track.bpm:.0f} within {lo:.0f}–{hi:.0f}")
        if track.camelot and profile.camelot:
            total = sum(profile.camelot.values())
            comp["key"] = sum(c * camelot_compat(track.camelot, k) for k, c in profile.camelot.items()) / total
            if comp["key"] >= 0.25:
                reasons.append(f"Key {track.camelot} compatible")
        if track.tags and profile.tags:
            comp["tags"] = _cos(track.tags, profile.tags)
            shared = sorted((k for k in track.tags if profile.tags.get(k, 0) >= 0.2), key=lambda k: -profile.tags[k])[:3]
            if shared:
                reasons.append("Shared tags: " + ", ".join(shared))
        if track.genres and profile.genres:
            comp["genre"] = _cos(track.genres, profile.genres)
        approved = sum(self.approvals.get((aid, profile.playlist_id), 0) for aid, _ in track.artists)
        if approved:
            comp["history"] = min(1.0, approved / 3.0)
            reasons.append(f"You already approved this artist here ({approved}×)")
        return comp, reasons

    def score(self, comp: dict[str, float]) -> float:
        used = {k: self.weights.get(k, 0.0) for k in comp if self.weights.get(k, 0.0) > 0}
        if not used:
            return 0.0
        return sum(comp[k] * w for k, w in used.items()) / sum(used.values())

    def rank(self, track_id: str, profiles: list[Profile] | None = None, exclude_self: bool = False,
             ignore_history: bool = False) -> list[Ranked]:
        track = self.tracks.get(track_id)
        if not track:
            return []
        results = []
        for profile in profiles or self.targets:
            if not ignore_history and (track_id, profile.playlist_id) in self.rejected:
                continue
            comp, reasons = self.components(track, profile, exclude_self)
            if ignore_history:
                comp.pop("history", None)
            results.append((profile, self.score(comp), comp, reasons))
        if not results:
            return []
        temperature = float(self.weights.get("temperature", TEMPERATURE))
        top = max(s for _, s, _, _ in results)
        exps = [math.exp((s - top) / temperature) for _, s, _, _ in results]
        total = sum(exps)
        shares = [e / total for e in exps]
        possible = sum(self.weights.get(k, 0.0) for k in SIGNALS) or 1.0
        coverages = [sum(self.weights.get(k, 0.0) for k in c if k in SIGNALS) / possible for _, _, c, _ in results]
        order = sorted(range(len(results)), key=lambda i: -results[i][1])
        best = order[0]
        runner = results[order[1]][1] if len(order) > 1 else 0.0
        features = calibration_features(shares[best], results[best][1], results[best][1] - runner, coverages[best])
        p_best = calibrated(features, self.weights.get("calibration"))
        if p_best is None:  # uncalibrated: plain softmax share
            p_best = shares[best]
        # Alternatives split what is left in proportion to their scores (softmax shares are too peaky: the runner-up
        # would take it all), capped at the best Target's value so the order shown never contradicts the ranking.
        alt_total = sum(s for i, (_, s, _, _) in enumerate(results) if i != best and s > 0)
        ranked = []
        for i, (p, s, c, r) in enumerate(results):
            if i == best:
                prob = p_best
            else:
                prob = min(p_best, (1.0 - p_best) * s / alt_total) if alt_total > 0 and s > 0 else 0.0
            ranked.append(Ranked(p.playlist_id, p.name, s, round(100 * prob) if s > 0 else 0, r or ["No strong signal"], c,
                                 shares[i], coverages[i]))
        return sorted(ranked, key=lambda r: -r.score)


def load_tracks(db: sqlite3.Connection) -> dict[str, TrackData]:
    tracks: dict[str, TrackData] = {}
    for r in db.execute("SELECT id, title, artists_json, isrc FROM tracks"):
        artists = [(a.get("id") or a.get("name"), a.get("name", "")) for a in json.loads(r["artists_json"] or "[]")]
        tracks[r["id"]] = TrackData(r["id"], r["title"], artists, isrc=(r["isrc"] or "").upper() or None)
    for r in db.execute("SELECT track_id, bpm, camelot_key, genres_json FROM track_audio_features"):
        t = tracks.get(r["track_id"])
        if t:
            t.bpm, t.camelot = r["bpm"], r["camelot_key"]
            t.genres = {g["label"]: float(g["score"]) for g in json.loads(r["genres_json"] or "[]")}
    for r in db.execute("SELECT track_id, tag_name, MAX(confidence) c FROM track_tags GROUP BY track_id, tag_name"):
        t = tracks.get(r["track_id"])
        if t:
            t.tags[r["tag_name"]] = float(r["c"])
    for r in db.execute("SELECT track_id, embedding FROM track_embeddings WHERE model_name=?", (EMBEDDING_MODEL,)):
        t = tracks.get(r["track_id"])
        if t:
            t.embedding = np.frombuffer(r["embedding"], dtype="<f4")
    return tracks


def held_out(engine: Engine, sample: int | None = None, seed: int = 0, hide_twins: bool = True):
    """(profile, held track, ranking, owners) for each Target member; ``sample`` caps members per Target.

    The held recording is hidden from every Target that contains it, not only the one being tested: otherwise the
    other copies leak it back into their profiles. The same goes for its twins, the same ISRC under another Spotify id
    (D049); ``hide_twins=False`` measures that leak. ``owners`` are all the Targets the recording belongs to, any of
    which is a correct answer (most tracks sit in more than one).
    """
    rng = np.random.default_rng(seed)
    members_of = {p.playlist_id: [engine.tracks[m] for m in p.members if m in engine.tracks] for p in engine.targets}

    def key(track: TrackData) -> str:
        return track.recording if hide_twins else track.id

    owners_of: dict[str, set[int]] = defaultdict(set)
    for pid, members in members_of.items():
        for m in members:
            owners_of[key(m)].add(pid)
    for profile in engine.targets:
        members = members_of[profile.playlist_id]
        if len(members) < 3:
            continue
        chosen = members if not sample or len(members) <= sample else [members[i] for i in sorted(rng.choice(len(members), sample, replace=False))]
        for held in chosen:
            owners = owners_of[key(held)]
            profiles = [build_profile(p.playlist_id, p.name, [m for m in members_of[p.playlist_id] if key(m) != key(held)])
                        if p.playlist_id in owners else p for p in engine.targets]
            yield profile, held, engine.rank(held.id, profiles, ignore_history=True), owners


def leave_one_out(engine: Engine, sample: int | None = None) -> dict:
    """Hide each Target member from every profile and check whether one of its Targets ranks first / in the top 3."""
    total = top1 = top3 = 0
    per_target: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for profile, _, ranked, owners in held_out(engine, sample):
        ids = [r.playlist_id for r in ranked]
        total += 1
        stats = per_target[profile.name]
        stats[0] += 1
        if ids[:1] and ids[0] in owners:
            top1 += 1
            stats[1] += 1
        if owners & set(ids[:3]):
            top3 += 1
            stats[2] += 1
    return {"n": total, "top1": top1 / total if total else 0.0, "top3": top3 / total if total else 0.0,
            "targets": len(engine.targets),
            "per_target": {k: {"n": v[0], "top1": v[1] / v[0], "top3": v[2] / v[0]} for k, v in per_target.items()}}
