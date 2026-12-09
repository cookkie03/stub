"""M2: save one sanitized example per Spotify endpoint the app reads (D024). Read-only GETs.

    docker compose exec curator python backend/scripts/sample_payloads.py   # after OAuth consent (H2)

Writes docs/samples/spotify/<endpoint>.json (or $CURATOR_SAMPLES_DIR). Lists are cut to 2 items.
Tokens never appear in responses; emails, user ids, display names, URLs pointing at the
user's profile and image URLs are replaced, so the files can be committed.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app import auth  # noqa: E402
from backend.app.config import load_settings  # noqa: E402
from backend.app.db import Database  # noqa: E402

PRIVATE_KEYS = {"email", "country", "birthdate", "product", "explicit_content", "followers"}


def sanitize(value, user_ids: set[str]):
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if key in PRIVATE_KEYS:
                out[key] = "<redacted>"
            elif key == "items" and isinstance(item, list):
                out[key] = [sanitize(v, user_ids) for v in item[:2]]
                out["_items_truncated_from"] = len(item)
            else:
                out[key] = sanitize(item, user_ids)
        return out
    if isinstance(value, list):
        return [sanitize(v, user_ids) for v in value]
    if isinstance(value, str):
        for uid in user_ids:
            if uid and uid in value:
                value = value.replace(uid, "<user>")
        if value.startswith("https://") and ("scdn.co" in value or "fbcdn" in value or "googleusercontent" in value):
            return "<image-url>"
        return value
    return value


def main() -> int:
    settings = load_settings()
    database = Database(settings.db_path)
    database.initialize()
    with database.session() as db:
        row = db.execute("SELECT spotify_id, display_name FROM spotify_users ORDER BY updated_at DESC LIMIT 1").fetchone()
    if not row:
        print("Nessun account collegato: completa il consenso OAuth (H2) e riprova.")
        return 2
    client = auth.client_for(settings, database, row["spotify_id"])
    hide = {row["spotify_id"], row["display_name"]}
    out = Path(os.getenv("CURATOR_SAMPLES_DIR", ROOT / "docs" / "samples" / "spotify"))
    out.mkdir(parents=True, exist_ok=True)
    me = client.get("/me")
    playlists = client.get("/me/playlists?limit=5")
    samples = {"me": me, "me_playlists": playlists, "me_tracks": client.get("/me/tracks?limit=3")}
    first = next((p for p in playlists.get("items", []) if p), None)
    if first:
        samples["playlist"] = client.get(f"/playlists/{first['id']}")
        samples["playlist_items"] = client.get(f"/playlists/{first['id']}/items?limit=3")
    track = next((e.get("track") or e.get("item") for e in samples["me_tracks"].get("items", [])), None)
    if track:
        samples["me_library_contains"] = client.get(f"/me/library/contains?uris={track['uri']}")
    for name, payload in samples.items():
        (out / f"{name}.json").write_text(json.dumps(sanitize(payload, hide), indent=2, ensure_ascii=False) + "\n")
    print(f"{len(samples)} campioni in {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
