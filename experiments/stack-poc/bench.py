"""Latency, memory and start-up of the slice. One request at a time unless the row says otherwise.

    python bench.py        prints Markdown
"""
import statistics
import threading
import time

from harness import ensure_data, get, server

RUNS = 60
CASES = {
    "List, default order": "/tracks?limit=100",
    "List, filtered and sorted": "/tracks?genre=house&bpm_min=120&bpm_max=130&sort=added&then=curation&limit=100",
    "List, last page": "/tracks?sort=bpm&offset=9900&limit=100",
    "List, 500 rows": "/tracks?limit=500",
}


def timed(path: str) -> float:
    started = time.perf_counter()
    assert get(path)[0] == 200
    return (time.perf_counter() - started) * 1000


def p(values: list[float]) -> str:
    return f"{statistics.median(values):.1f} / {statistics.quantiles(values, n=20)[-1]:.1f}"


def measure(path: str, runs: int = RUNS) -> str:
    for _ in range(5):
        timed(path)
    return p([timed(path) for _ in range(runs)])


def beside(path: str, slow: str) -> str:
    """The same request while another client keeps asking for a CPU-heavy answer."""
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            get(slow)

    thread = threading.Thread(target=loop)
    thread.start()
    try:
        return measure(path)
    finally:
        stop.set()
        thread.join()


def memory_mb(pid: int) -> float:
    with open(f"/proc/{pid}/smaps_rollup") as f:
        return next(int(line.split()[1]) for line in f if line.startswith("Pss:")) / 1024


def main() -> None:
    ensure_data()
    table, starts, memory = {}, {}, {}
    for kind, prefixes in (("py", {"Today": "/api", "Python, declared answers": "/typed"}), ("ts", {"TypeScript": "/typed"})):
        starts[kind] = []
        for _ in range(5):
            with server(kind) as (_, seconds):
                starts[kind].append(seconds)
        with server(kind) as (process, _):
            track = get("/typed/tracks?analysis=analyzed&limit=1")[1]["tracks"][0]["id"]
            similar = f"/typed/tracks/{track}/similar"
            for name, prefix in prefixes.items():
                column = table[name] = {case: measure(prefix + path) for case, path in CASES.items()}
                column["Similar tracks (5,000 embeddings)"] = measure(similar, 30)
                column["Default list beside a loop of Similar"] = beside(prefix + CASES["List, default order"], similar)
            memory[kind] = memory_mb(process.pid)
    names = list(table)
    print("| p50 / p95, ms | " + " | ".join(names) + " |\n|---" * 1 + "|---" * len(names) + "|")
    for case in table["Today"]:
        print(f"| {case} | " + " | ".join(table[n][case] for n in names) + " |")
    for kind in ("py", "ts"):
        print(f"{kind}: start {statistics.median(starts[kind]):.2f} s, memory after the run {memory[kind]:.0f} MB (PSS)")


if __name__ == "__main__":
    main()
