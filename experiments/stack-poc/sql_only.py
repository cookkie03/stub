"""How much of the default list is SQLite itself: the same COUNT and page query, in Python and in Node, with no web server."""
import json
import sqlite3
import statistics
import subprocess
import sys
import time
from pathlib import Path

from harness import DATA, ensure_data

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.app.track_query import BASE, TrackQuery, order_by  # noqa: E402

NODE = """
import { DatabaseSync } from 'node:sqlite'
const { file, count, page, a, b } = JSON.parse(process.argv[1])
const times = []
for (let i = 0; i < 45; i++) {
  const s = performance.now()
  const db = new DatabaseSync(file); db.prepare(count).get(...a); db.prepare(page).all(...b); db.close()
  times.push(performance.now() - s)
}
console.log(process.versions.sqlite, times.slice(5).sort((x, y) => x - y)[20].toFixed(1))
"""

ensure_data()
query = TrackQuery()
where, params = query.where("poc")
order, order_params = order_by("poc", ("title", None))
count, page = f"SELECT COUNT(*) {BASE} {where}", f"SELECT t.id {BASE} {where} ORDER BY {order} LIMIT 100"
times = []
for _ in range(45):
    started = time.perf_counter()
    db = sqlite3.connect(DATA / "curator.db")
    db.execute(count, params).fetchone()
    db.execute(page, (*params, *order_params)).fetchall()
    db.close()
    times.append((time.perf_counter() - started) * 1000)
print("Python, SQLite", sqlite3.sqlite_version, f"{statistics.median(times[5:]):.1f} ms")
job = json.dumps({"file": str(DATA / "curator.db"), "count": count, "page": page, "a": params, "b": [*params, *order_params]})
print("Node, SQLite", subprocess.run(["node", "--input-type=module", "-e", NODE, job], capture_output=True, text=True, check=True).stdout.strip(), "ms")
