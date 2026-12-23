"""Start and stop the two servers of the proof of concept on the same seeded database."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).parent
DATA = HERE / ".data"
PORT = 8787  # one server at a time


def get(path: str) -> tuple[int, dict | None]:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}", timeout=60) as r:  # noqa: S310
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as error:
        return error.code, None


@contextmanager
def server(kind: str, cwd: Path = HERE):
    """Yields (process, seconds from spawn to the first answer)."""
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(("127.0.0.1", PORT))  # fails if somebody else is there: never measure another server
    command = [sys.executable, "server_py.py"] if kind == "py" else ["node", "server.ts"]
    started = time.perf_counter()
    process = subprocess.Popen([*command, str(DATA), str(PORT)], cwd=cwd, env={**os.environ, "OMP_NUM_THREADS": "2", "CURATOR_DATA_DIR": str(DATA / "app")})
    try:
        while True:
            if process.poll() is not None:
                raise RuntimeError(f"{kind} server did not start")
            try:
                get("/typed/tracks?limit=1")
                break
            except (urllib.error.URLError, ConnectionError):
                time.sleep(0.01)
        yield process, time.perf_counter() - started
    finally:
        process.terminate()
        process.wait(10)


def ensure_data() -> None:
    if not (DATA / "curator.db").exists():
        from seed import seed

        seed(DATA / "curator.db")
