"""Scheduler: named locks prevent overlap; failing jobs do not kill the loop."""
from __future__ import annotations

import threading
import time

from backend.app.scheduler import Jobs


def test_run_locked_prevents_overlap():
    jobs = Jobs()
    started, release = threading.Event(), threading.Event()

    def slow():
        started.set()
        release.wait(2)
        return {"ok": 1}

    t = threading.Thread(target=jobs.run_locked, args=("sync", slow))
    t.start()
    started.wait(1)
    assert jobs.run_locked("sync", lambda: 1) is False
    release.set()
    t.join()
    assert jobs.state["sync"]["result"] == {"ok": 1}


def test_every_survives_errors_and_stops():
    jobs = Jobs()
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("boom")

    jobs.every("flaky", 0.02, flaky, initial_delay=0)
    deadline = time.monotonic() + 3  # a loaded CI box can be slow: wait for the condition, not a fixed time
    while len(calls) < 3 and time.monotonic() < deadline:
        time.sleep(0.02)
    jobs.stop()
    assert len(calls) >= 3
    assert "boom" in jobs.state["flaky"]["last_error"]


def test_daily_schedules_next_run():
    jobs = Jobs()
    jobs.daily("backup", 4, lambda: None)
    time.sleep(0.05)
    assert jobs.state["backup"]["next_run"].endswith("04:00:00")
    jobs.stop()


def test_rate_limit_is_logged_as_one_line(caplog):
    from backend.app.scheduler import Jobs
    from backend.app.spotify_client import SpotifyError

    def limited():
        raise SpotifyError(429, "attendi", 5400, 429)

    jobs = Jobs()
    with caplog.at_level("WARNING", logger="curator.scheduler"):
        assert jobs.run_locked("sync:u", limited) is False
    record = caplog.records[-1]
    assert record.levelname == "WARNING" and record.exc_info is None
    assert "attendi" in jobs.state["sync:u"]["last_error"]
