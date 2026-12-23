"""The fitting script (#4, D051): it recovers what is there, reports out of fold, and never overshoots."""
from __future__ import annotations

import numpy as np
import pytest

from backend.app import matching
from backend.scripts import fit_matching as fm
from backend.scripts.eval_matching import HARD, synthetic_engine
from backend.scripts.matching_pairs import affinity, build_pairs, macro_metrics


@pytest.fixture(scope="module")
def pairs():
    return build_pairs(synthetic_engine(HARD), sample=20)


def test_logistic_recovers_known_weights():
    rng = np.random.default_rng(0)
    x = np.c_[np.ones(20_000), rng.normal(size=(20_000, 2))]
    y = (rng.random(20_000) < fm.sigmoid(x @ [-1.0, 2.0, 0.0])).astype(float)
    assert fm.fit_logistic(x, y) == pytest.approx([-1, 2, 0], abs=0.08)


def test_newton_survives_a_step_that_overshoots():
    """A plain Newton step diverges on this curve from 0; it once turned a time split into noise."""
    loss = lambda b: float(np.log(np.cosh(b[0] - 3)))  # noqa: E731
    step = lambda b: np.array([np.tanh(b[0] - 3) * np.cosh(b[0] - 3) ** 2])  # noqa: E731
    assert fm.newton(loss, step, 1) == pytest.approx([3], abs=1e-3)


def test_fit_ranks_and_calibrates_out_of_fold(pairs):
    model = fm.fit(pairs)
    assert set(model) == set(matching.load_weights())
    assert macro_metrics(affinity(pairs, model), pairs.y)["hit1"] >= 0.7
    a = fm.out_of_fold(pairs)
    flat = np.tile(pairs.y.mean(axis=0), (len(pairs.y), 1))
    said = fm.judge(pairs, fm.cross_calibrate(pairs, fm.columns(a)), a)
    assert said["brier"] < fm.judge(pairs, flat, a)["brier"] and said["ece"] < 0.05


def test_sampling_is_weighted_back_and_admission_counts(pairs):
    assert (fm.importance(pairs) >= 1).all() and fm.importance(pairs).sum() == pytest.approx(pairs.filed, rel=0.2)
    everything = fm.admission(pairs, np.ones_like(pairs.y))
    assert everything["recall"] == 1 and everything["targets_per_track"] == pairs.y.shape[1]
    perfect = fm.admission(pairs, pairs.y)
    assert perfect["precision"] == perfect["recall"] == 1


def test_isotonic_never_decreases():
    x = np.linspace(0, 1, 50)
    fitted = fm.isotonic(x, (np.sin(9 * x) > 0).astype(float), np.ones(50), x)
    assert (np.diff(fitted) >= -1e-12).all()


def test_study_covers_every_question(pairs):
    out = fm.study(pairs, np.array([f"2026-{1 + i % 12:02d}" for i in range(len(pairs.y))]))
    assert {"ranking", "without", "calibration", "admission", "segments", "metadata_only", "fitted_on_older_additions"} <= set(out)
