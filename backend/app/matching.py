"""Matching engine (D023, D051): Target profiles learned from their own tracks.

A profile holds what its members sound like (CLAP centroid and embeddings), their tempos, years, tags and artists. For
every track x Target pair the engine measures ``SIGNALS`` and turns them into three numbers that are not interchangeable:

- ``affinity``: weighted sum of the signals, in logits. It orders the Targets; it is not a probability.
- ``confidence`` (0-100): how often a pair like this is a real member, across all Targets. Pairs are independent: two
  Targets can both score 80, or none. It never contradicts the order. This is the number shown.
- ``probability``: the same question for *this* Target, so it also knows how big the Target is. It decides admission.

Weights and curves are fitted on held-out playlist membership by ``backend/scripts/fit_matching.py`` and stored, with a
version, in ``matching_weights.json``. Membership is what the user filed, not proof of taste: a track missing from a
Target may simply never have been considered.

What the user says about a pair (``feedback``, D052) is not a signal to weigh: "it fits" puts the Target first and teaches
its profile, "it does not" puts it last and keeps it out of the profile. "Not sure" takes a little away.
"""
from __future__ import annotations

import json
import math
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

import numpy as np

from . import feedback

EMBEDDING_MODEL = "clap-laion-music"
WEIGHTS_FILE = Path(__file__).with_name("matching_weights.json")
KNN = 5
SIGNALS = ("sound_nearest", "sound_center", "artist_lead", "artist_guest", "artist_share", "tags", "tempo", "year")
AUDIO = ("sound_nearest", "sound_center", "tags", "tempo")
SMOOTHING = 5       # a Target's tempos, years and artist shares count as if this many average tracks were in it too
TEMPO_WIDTH = 0.03  # in octaves: about 2.5 BPM at 120
YEAR_WIDTH = 2.0
UNSURE = 1.0        # logits for "maybe" on this very pair; set by hand (D052)
HISTORY_BONUS = 0.3  # logits for three approvals of the artist in this Target; set by hand, too few decisions to fit it


def load_weights() -> dict:
    return json.loads(WEIGHTS_FILE.read_text())


def sigmoid(z: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


def logit(p: float) -> float:
    return math.log(p / (1 - p))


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
    year: int | None = None  # of the recording, as far as known (D050)
    roles: dict[str, str] = field(default_factory=dict)  # artist id -> primary/featured/contributor

    def leads(self, artist_id: str) -> bool:
        return self.roles.get(artist_id, "primary" if self.artists and self.artists[0][0] == artist_id else "contributor") == "primary"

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
    tempos: np.ndarray  # as positions inside an octave: half and double time coincide
    years: np.ndarray
    tempo_declared: bool = False  # the band was set by hand
    tags_declared: dict[str, float] = field(default_factory=dict)  # so were these tags


@dataclass
class Ranked:
    playlist_id: int
    name: str
    score: float
    confidence: int
    reasons: list[str]
    components: dict[str, float]
    affinity: float = 0.0
    probability: float = 0.0
    contributions: dict[str, float] = field(default_factory=dict)  # logits each signal adds, against an average pair
    audio: bool = False  # whether the sound was compared, or only metadata
    said: str | None = None  # what the user said of this very pair: yes, no or unsure (D052)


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
                      {k: v / n for k, v in tags.items()}, {k: v / n for k, v in genres.items()}, artists, names,
                      np.array([math.log2(b) % 1 for b in bpms]), np.array([m.year for m in members if m.year], dtype=float))
    if override:
        if "bpm_min" in override and "bpm_max" in override:
            lo, hi = float(override["bpm_min"]), float(override["bpm_max"])
            profile.bpm_band = (lo, (lo + hi) / 2, hi)
            profile.tempo_declared = True
        if override.get("camelot"):
            profile.camelot = Counter({k: 1 for k in override["camelot"]})
        if override.get("tags"):
            profile.tags_declared = {k: float(v) for k, v in override["tags"].items()}
            profile.tags = {**profile.tags, **profile.tags_declared}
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


def _kernel(at: float, values: np.ndarray, width: float, period: float | None = None) -> float:
    distance = np.abs(values - at)
    if period:
        distance = np.minimum(distance, period - distance)
    return float(np.exp(-0.5 * (distance / width) ** 2).mean()) if len(values) else 0.0


def _typical(here: float, n: int, everywhere: float) -> float:
    """Log-ratio: is this value more common in the Target than in the whole library? 0 = no difference, or no data."""
    everywhere += 1e-5
    return math.log((here * n + SMOOTHING * everywhere) / ((n + SMOOTHING) * everywhere))


def artist_score(profile: Profile, hits: list[tuple[str, str]]) -> float:
    """How strongly shared artists tie a track to a Target: the signal used before D051, kept to measure against it.

    The count term saturates around 7 tracks, so on its own a Target where the artist is 1 track in 500 ties with
    one built around that artist. Scaling by the artist's share of the Target breaks those ties (on the real
    library: +8 points of top-1 in leave-one-out, D035).
    """
    count = min(1.0, sum(math.log2(1 + profile.artists[a]) for a, _ in hits) / 3.0)
    share = max(profile.artists[a] for a, _ in hits) / max(1, len(profile.members))
    return count * (0.4 + 0.6 * min(1.0, 2 * share ** 0.5))


class Engine:
    def __init__(self, tracks: dict[str, TrackData], profiles: list[Profile], weights: dict | None = None,
                 rejected: set[tuple[str, int]] | None = None, approvals: dict[tuple[str, int], int] | None = None,
                 said: dict[tuple[str, int], str] | None = None):
        self.tracks = tracks
        self.targets = profiles
        self.weights = weights or load_weights()
        self.rejected = rejected or set()
        self.approvals = approvals or {}
        self.said = said or {}  # (recording, Target) -> yes, no or unsure
        self._usual: dict[tuple[str, float], float] = {}

    @cached_property
    def _library(self) -> tuple[np.ndarray, np.ndarray]:
        return (np.array([math.log2(t.bpm) % 1 for t in self.tracks.values() if t.bpm]),
                np.array([t.year for t in self.tracks.values() if t.year], dtype=float))

    @cached_property
    def places(self) -> dict[str, dict[int, list[TrackData]]]:
        """Where each recording is learned from: recording -> Target -> its copies there."""
        found: dict[str, dict[int, list[TrackData]]] = defaultdict(lambda: defaultdict(list))
        for p in self.targets:
            for m in p.members:
                if m in self.tracks:
                    found[self.tracks[m].recording][p.playlist_id].append(self.tracks[m])
        return found

    @cached_property
    def _filed(self) -> int:
        """Recordings that sit in at least one Target."""
        return len({self.tracks[m].recording for p in self.targets for m in p.members if m in self.tracks})

    def _tempo(self, bpm: float, profile: Profile) -> float:
        if profile.tempo_declared:  # inside the band the user set is as good as it gets; outside it fades quickly
            return 1.0 + math.log(max(_bpm_score(bpm, profile.bpm_band), 1e-2))
        at = round(math.log2(bpm) % 1, 2) % 1
        if ("tempo", at) not in self._usual:
            self._usual["tempo", at] = _kernel(at, self._library[0], TEMPO_WIDTH, 1.0)
        return _typical(_kernel(at, profile.tempos, TEMPO_WIDTH, 1.0), len(profile.tempos), self._usual["tempo", at])

    def _year(self, year: int, profile: Profile) -> float:
        if ("year", year) not in self._usual:
            self._usual["year", year] = _kernel(year, self._library[1], YEAR_WIDTH)
        return _typical(_kernel(year, profile.years, YEAR_WIDTH), len(profile.years), self._usual["year", year])

    # ----- loading ----------------------------------------------------------
    @classmethod
    def load(cls, db: sqlite3.Connection, user_id: str, weights: dict | None = None,
             given: feedback.Given | None = None) -> Engine:
        """``given`` replaces the stored feedback: ``feedback.Given()`` ranks as if there were none."""
        tracks = load_tracks(db)
        if given is None:
            given = feedback.current(db, user_id) if feedback.used(db) else feedback.Given()
        given.correct_tags(tracks)
        targets = db.execute(
            "SELECT id, name, profile_override FROM playlists WHERE spotify_user_id=? AND role='target' AND removed_remotely_at IS NULL",
            (user_id,)).fetchall()
        profiles = []
        for t in targets:
            ids = [r[0] for r in db.execute("SELECT DISTINCT track_id FROM playlist_items WHERE playlist_id=?", (t["id"],))]
            override = json.loads(t["profile_override"]) if t["profile_override"] else None
            members = given.teach(t["id"], [tracks[i] for i in ids if i in tracks], tracks)
            profiles.append(build_profile(t["id"], t["name"], members, override))
        rejected = {(r[0], r[1]) for r in db.execute(
            "SELECT track_id, target_playlist_id FROM decisions WHERE spotify_user_id=? AND decision='rejected'", (user_id,))}
        approvals: dict[tuple[str, int], int] = Counter()
        for r in db.execute(
                """SELECT t.artists_json, d.target_playlist_id FROM decisions d JOIN tracks t ON t.id = d.track_id
                   WHERE d.spotify_user_id=? AND d.decision='approved' GROUP BY d.track_id, d.target_playlist_id""", (user_id,)):
            for artist in json.loads(r[0] or "[]"):
                approvals[(artist.get("id"), r[1])] += 1
        return cls(tracks, profiles, weights, rejected, approvals, given.fits)

    # ----- scoring ----------------------------------------------------------
    def components(self, track: TrackData, profile: Profile) -> dict[str, float]:
        """Every measure that has data on both sides. ``SIGNALS`` feed the ranking; ``clap``, ``artist``, ``bpm``, ``key``
        and ``genre`` are the ones used before D051, kept so that a change can be measured against them."""
        comp: dict[str, float] = {}
        if track.embedding is not None and profile.matrix is not None and len(profile.members) >= 2:
            nearest = float(np.sort(profile.matrix @ track.embedding)[-KNN:].mean())
            center = float(profile.centroid @ track.embedding) if profile.centroid is not None else nearest
            comp.update(sound_nearest=nearest, sound_center=center, clap=max(0.0, 0.5 * nearest + 0.5 * center))
        if profile.artists:
            hits = [(aid, name) for aid, name in track.artists if profile.artists.get(aid)]
            count = {True: 0, False: 0}
            for aid, _ in hits:
                count[track.leads(aid)] += profile.artists[aid]
            top = max((profile.artists[aid] for aid, _ in hits), default=0)
            comp.update(artist_lead=math.log2(1 + count[True]), artist_guest=math.log2(1 + count[False]),
                        artist_share=math.log(1 + 1000 * top / (len(profile.members) + SMOOTHING)),
                        artist=artist_score(profile, hits) if hits else 0.0)
        if track.bpm and profile.bpm_band:
            comp.update(tempo=self._tempo(track.bpm, profile), bpm=_bpm_score(track.bpm, profile.bpm_band))
        if track.year and len(profile.years):
            comp["year"] = self._year(track.year, profile)
        if track.camelot and profile.camelot:
            total = sum(profile.camelot.values())
            comp["key"] = sum(c * camelot_compat(track.camelot, k) for k, c in profile.camelot.items()) / total
        if track.tags and profile.tags:
            comp["tags"] = _cos(track.tags, profile.tags)
        if track.genres and profile.genres:
            comp["genre"] = _cos(track.genres, profile.genres)
        approved = sum(self.approvals.get((aid, profile.playlist_id), 0) for aid, _ in track.artists)
        if approved:
            comp["history"] = min(1.0, approved / 3.0)
        return comp

    def contributions(self, comp: dict[str, float]) -> dict[str, float]:
        """Logits each signal adds. A missing one adds nothing, which is what an average pair gets; values are clamped to
        the range seen in fitting, so an extreme Target cannot extrapolate. History only ever adds."""
        out = {}
        for name, w in self.weights["affinity"].items():
            if name in comp:
                out[name] = w["coef"] * (min(max(comp[name], w["lo"]), w["hi"]) - w["mean"]) / w["sd"]
        if comp.get("history"):
            out["history"] = HISTORY_BONUS * comp["history"]
        if comp.get("unsure"):
            out["unsure"] = -UNSURE
        return out

    def _reasons(self, track: TrackData, profile: Profile, comp: dict[str, float], parts: dict[str, float]) -> list[str]:
        """What speaks for the pair, strongest first. A signal that adds nothing is not given as a reason."""
        found: list[tuple[float, str]] = []

        def add(names: tuple[str, ...], text: str) -> None:
            weight = sum(parts.get(n, 0.0) for n in names)
            if weight > 0:
                found.append((weight, text))

        if "clap" in comp:
            add(("sound_nearest", "sound_center"), f"Sounds like “{profile.name}” (CLAP {comp['clap']:.2f})")
        hits = sorted(((profile.artists[aid], name) for aid, name in track.artists if profile.artists.get(aid)), reverse=True)
        if hits:
            n, name = hits[0]
            add(("artist_lead", "artist_guest", "artist_share"), f"Artist already there: {name} ({n} track{'s' if n != 1 else ''})")
        shared = sorted((k for k in track.tags if profile.tags.get(k, 0) >= 0.2), key=lambda k: -profile.tags[k])[:3]
        if shared:
            add(("tags",), "Shared tags: " + ", ".join(shared))
        if comp.get("tempo", 0) > 0:
            lo, _, hi = profile.bpm_band
            add(("tempo",), f"BPM {track.bpm:.0f} " + (f"within {lo:.0f}–{hi:.0f}" if comp["bpm"] >= 0.99 else "is common here"))
        if comp.get("year", 0) > 0:
            add(("year",), f"From around {track.year}, more common here than in your library")
        if "history" in parts:
            approved = sum(self.approvals.get((aid, profile.playlist_id), 0) for aid, _ in track.artists)
            add(("history",), f"You already approved this artist here ({approved}×)")
        return [text for _, text in sorted(found, key=lambda f: -f[0])] or ["No strong signal"]

    def rank(self, track_id: str, profiles: list[Profile] | None = None, ignore_history: bool = False) -> list[Ranked]:
        """Every Target, best first."""
        track = self.tracks.get(track_id)
        if not track:
            return []
        ranked = []
        for profile in profiles or self.targets:
            if not ignore_history and (track_id, profile.playlist_id) in self.rejected:
                continue
            comp = self.components(track, profile)
            said = None if ignore_history else self.said.get((track.recording, profile.playlist_id))
            if ignore_history:
                comp.pop("history", None)
            if said == "unsure":
                comp["unsure"] = 1.0
            parts = self.contributions(comp)
            affinity = sum(parts.values())
            ranked.append(Ranked(profile.playlist_id, profile.name, sigmoid(affinity) if parts else 0.0, 0,
                                 self._reasons(track, profile, comp, parts), comp, affinity, 0.0, parts, any(a in comp for a in AUDIO), said))
        ranked.sort(key=lambda r: (not r.contributions, -r.affinity))
        judged = [r for r in ranked if r.contributions]
        if judged:
            # Some tracks are close to everything, others to nothing: what counts is standing out from the track's own best.
            level = sum(r.affinity for r in judged[:3]) / len(judged[:3])
            sizes = {p.playlist_id: len(p.members) for p in profiles or self.targets}
            ceiling = round(100 * self.weights["ceiling"])
            for r in (r for r in judged if r.said not in ("yes", "no")):  # what is said of one leaves the others as they were
                curve = self.weights["curves"]["audio" if r.audio else "metadata"]
                prior = min(max(sizes[r.playlist_id] / max(1, self._filed), 0.001), 0.95)
                ceiling = min(ceiling, round(100 * apply_curve(curve["confidence"], r.affinity - level, r.affinity)))
                r.confidence = ceiling  # never above a Target ranked higher
                r.probability = apply_curve(curve["probability"], r.affinity - level, r.affinity, logit(prior))
        for r in ranked:  # the user's word on this very pair is not estimated, it is followed
            if r.said == "yes":
                r.confidence, r.probability, r.score, r.reasons = 100, 1.0, 1.0, ["You said it fits here", *(r.reasons if r.contributions else [])]
            elif r.said == "no":
                r.confidence, r.probability, r.score, r.reasons = 0, 0.0, 0.0, ["You said it does not fit here"]
        return sorted(ranked, key=lambda r: {"yes": 0, "no": 2}.get(r.said, 1))

    def variety(self, track_id: str, profile: Profile, sample: int = 300) -> float | None:
        """Share of the members that sit closer to the rest of the Target than this track does: 0 = more of the same, 1 =
        farther out than any of them. Says nothing about whether it fits, and does not move the ranking."""
        track, matrix = self.tracks.get(track_id), profile.matrix
        if track is None or track.embedding is None or matrix is None or len(matrix) <= KNN + 1:
            return None
        rows = np.unique(np.linspace(0, len(matrix) - 1, min(sample, len(matrix))).astype(int))
        own = np.sort(matrix[rows] @ matrix.T, axis=1)[:, -KNN - 1:-1].mean(axis=1)  # the closest one is the member itself
        near = np.sort(matrix @ track.embedding)
        near = near[:-1] if track_id in profile.members else near
        return float((own > near[-KNN:].mean()).mean())

    def admitted(self, ranked: list[Ranked], minimum: float | None = None, limit: int | None = None) -> list[Ranked]:
        """The Targets worth proposing, however many: those with ``probability`` at or above ``minimum`` (default: the
        fitted ``admission``), in ranking order. Can be empty. What a cut costs is in docs/eval/calibration-*.md."""
        minimum = self.weights["admission"] if minimum is None else minimum
        return [r for r in ranked if (r.contributions or r.said == "yes") and r.said != "no" and r.probability >= minimum][:limit]


def apply_curve(curve: list[float], relative: float, affinity: float, prior: float = 0.0) -> float:
    return sigmoid(sum(c * v for c, v in zip(curve, (1.0, relative, affinity, prior), strict=False)))


def load_tracks(db: sqlite3.Connection) -> dict[str, TrackData]:
    tracks: dict[str, TrackData] = {}
    for r in db.execute("SELECT id, title, artists_json, isrc, recording_year FROM tracks"):
        artists = [(a.get("id") or a.get("name"), a.get("name", "")) for a in json.loads(r["artists_json"] or "[]")]
        tracks[r["id"]] = TrackData(r["id"], r["title"], artists, isrc=(r["isrc"] or "").upper() or None,
                                    year=r["recording_year"])
    for track_id, artist_id, role in db.execute("SELECT track_id, artist_id, role FROM track_artists"):
        if track_id in tracks:
            tracks[track_id].roles[artist_id] = role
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
