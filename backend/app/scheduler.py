"""In-process scheduler: periodic sync, continuous audio worker, daily backup at 04:00.

Every job runs under a named non-blocking lock, so a manual sync and a scheduled
one never overlap. Threads are daemons and stop with the process.
"""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta

log = logging.getLogger("curator.scheduler")


class Jobs:
    def __init__(self):
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self.state: dict[str, dict] = {}

    def lock(self, name: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(name, threading.Lock())

    def run_locked(self, name: str, fn: Callable[[], object]) -> bool:
        lock = self.lock(name)
        if not lock.acquire(blocking=False):
            log.info("job skipped, already running", extra={"job": name})
            return False
        started = time.monotonic()
        try:
            result = fn()
            self.state[name] = {**self.state.get(name, {}), "last_ok": datetime.now().isoformat(timespec="seconds"),
                                "seconds": round(time.monotonic() - started, 1), "result": _brief(result)}
            return True
        except Exception as error:  # a failing job must not kill the loop
            if getattr(error, "upstream", None) == 429:  # expected after big syncs (D032): one line, no traceback
                log.warning("job paused by Spotify rate limit", extra={"job": name, "error": str(error)})
            else:
                log.exception("job failed", extra={"job": name})
            self.state[name] = {**self.state.get(name, {}), "last_error": f"{type(error).__name__}: {error}",
                                "last_error_at": datetime.now().isoformat(timespec="seconds")}
            return False
        finally:
            lock.release()

    def every(self, name: str, interval: float, fn: Callable[[], object], initial_delay: float = 5.0) -> None:
        def loop():
            if self._stop.wait(initial_delay):
                return
            while not self._stop.is_set():
                self.run_locked(name, fn)
                self.state.setdefault(name, {})["next_run"] = (datetime.now() + timedelta(seconds=interval)).isoformat(timespec="seconds")
                if self._stop.wait(interval):
                    return
        self._spawn(name, loop)

    def daily(self, name: str, hour: int, fn: Callable[[], object]) -> None:
        def loop():
            while not self._stop.is_set():
                now = datetime.now()
                nxt = now.replace(hour=hour, minute=0, second=0, microsecond=0)
                if nxt <= now:
                    nxt += timedelta(days=1)
                self.state.setdefault(name, {})["next_run"] = nxt.isoformat(timespec="seconds")
                if self._stop.wait((nxt - now).total_seconds()):
                    return
                self.run_locked(name, fn)
        self._spawn(name, loop)

    def _spawn(self, name: str, target: Callable[[], None]) -> None:
        thread = threading.Thread(target=target, name=f"job:{name}", daemon=True)
        thread.start()
        self._threads.append(thread)

    def stop(self) -> None:
        self._stop.set()

    def describe(self) -> dict:
        return {"threads": [t.name for t in self._threads if t.is_alive()], "jobs": self.state}


def _brief(result: object) -> object:
    if isinstance(result, dict):
        return {k: v for k, v in result.items() if isinstance(v, (int, float, str)) and k != "sync_id"}
    return result if isinstance(result, (int, float, str, bool, type(None))) else str(result)
