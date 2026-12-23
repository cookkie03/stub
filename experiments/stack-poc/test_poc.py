"""Parity of the three versions of the slice, and what each one notices when the two sides drift apart."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from harness import DATA, HERE, ensure_data, get, server

os.environ["CURATOR_DATA_DIR"] = str(DATA / "app")  # importing the app creates its session secret there

QUERIES = [
    "", "sort=bpm&dir=desc", "sort=bpm&then=added&then_dir=asc", "sort=camelot&limit=500", "sort=added&offset=9000", "sort=curation&then=analysis",
    "sort=constructor", "sort=nope&then=title", "q=s%C3%B3ng+12", "q=100%25", "q=_", "genre=house&genre=techno", "genre=house&tag=disco",
    "camelot=8a,9B&bpm_min=120&bpm_max=128.5", "role=target", "role=target&role=intake&analysis=failed", "playlist=3&playlist=4", "curation=none",
    "curation=pending", "analysis=none", "artist=Artist+12&album=Album+3", "duration_min=300000&duration_max=310000&sort=duration", "limit=1&offset=99999",
    "limit=0", "limit=501", "offset=-1", "dir=up", "bpm_min=fast", "role=owner", "limit=1.5",
]


@pytest.fixture(scope="module")
def answers():
    """Every answer of the app today, of the declared Python contract and of the TypeScript port."""
    ensure_data()
    with server("py"):
        today = {q: get(f"/api/tracks?{q}") for q in QUERIES}
        ids = [t["id"] for t in get("/api/tracks?analysis=analyzed&limit=20")[1]["tracks"]] + ["unknown"]
        similar = [f"/typed/tracks/{i}/similar" for i in ids]
        python = {q: get(f"/typed/tracks?{q}") for q in QUERIES} | {path: get(path) for path in similar}
    with server("ts"):
        typescript = {q: get(f"/typed/tracks?{q}") for q in QUERIES} | {path: get(path) for path in similar}
    return today, python, typescript


@pytest.mark.parametrize("query", QUERIES)
def test_list_parity(answers, query):
    today, python, typescript = answers
    assert python[query] == today[query]
    assert typescript[query] == today[query]


def test_similar_parity(answers):
    _, python, typescript = answers
    assert python == typescript


@pytest.fixture
def copy(tmp_path) -> Path:
    # Next to the original: server_py.py finds the backend from its own path.
    target = HERE / ".data" / tmp_path.name
    shutil.copytree(HERE, target, ignore=shutil.ignore_patterns("node_modules", ".data", "__pycache__"))
    (target / "node_modules").symlink_to(HERE / "node_modules")
    yield target
    shutil.rmtree(target)


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new))


def check(folder: Path) -> str:
    """Regenerate the Python contract's types as CI would, then type-check both consumers."""
    root = HERE.parents[1]
    subprocess.run([sys.executable, "-c", f"import sys; sys.path[:0]=[{str(root)!r}, '.']; sys.argv=['x','--openapi','openapi.json']; "
                    "exec(open('server_py.py').read().replace('Path(__file__).resolve().parents[2]', 'Path(\".\")'))"], cwd=folder, check=True)
    subprocess.run(["npx", "openapi-typescript", "openapi.json", "-o", "schema.d.ts"], cwd=folder, check=True, capture_output=True)
    return subprocess.run(["npx", "tsc", "-p", "."], cwd=folder, capture_output=True, text=True).stdout


def test_types_are_clean(copy):
    assert check(copy) == ""


def test_renamed_field_is_caught_by_both(copy):
    edit(copy / "contract.py", "    bpm: float", "    tempo: float")
    edit(copy / "server.ts", "bpm: number | null;", "tempo: number | null;")
    out = check(copy)
    assert "consumer-hybrid.js" in out and "consumer-ts.js" in out


def test_removed_state_is_caught_by_both(copy):
    edit(copy / "contract.py", "curation_status: CurationState", 'curation_status: Literal["pending", "approved"]')
    edit(copy / "server.ts", "curation_status: z.infer<typeof CurationState>", "curation_status: 'pending' | 'approved'")
    out = check(copy)
    assert "consumer-hybrid.js" in out and "consumer-ts.js" in out


def test_todays_contract_says_nothing_about_answers():
    """The baseline: how many of the app's JSON operations declare what they return."""
    sys.path.insert(0, str(HERE.parents[1]))
    from backend.app.main import app

    operations = [op for path in app.openapi()["paths"].values() for op in path.values()]
    described = [op for op in operations if "$ref" in str(op["responses"].get("200", op["responses"].get("202", {})))]
    print(f"{len(described)} of {len(operations)} operations describe their answer")
    assert not described


def test_sql_drift_is_caught_only_where_answers_are_validated(answers, copy):
    """A column that disappears from the query: Python's response model refuses it, TypeScript's assertion does not."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    sys.path.insert(0, str(HERE.parents[1]))
    from contract import TrackPage

    row = dict(answers[0][""][1]["tracks"][0])
    row.pop("bpm")
    app = FastAPI()
    app.get("/x", response_model=TrackPage)(lambda: {"total": 1, "tracks": [row]})
    assert TestClient(app, raise_server_exceptions=False).get("/x").status_code == 500

    edit(copy / "server.ts", "        f.bpm, f.camelot_key", "        f.camelot_key")
    assert "server.ts" not in check(copy)
    with server("ts", copy):
        status, page = get("/typed/tracks?limit=1")
    assert status == 200 and "bpm" not in page["tracks"][0]

