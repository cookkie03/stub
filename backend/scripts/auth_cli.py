"""Headless Spotify login (manual PKCE flow, docs/AUTH.md) for the host or the container.

    docker compose exec curator python backend/scripts/auth_cli.py

Prints the authorize URL; after "Accept" the browser lands on the loopback redirect
(http://127.0.0.1:8090/auth/callback?...). Paste that whole URL — or just the code —
back here. Tokens go only to the SQLite volume (D020); nothing is printed.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app import auth  # noqa: E402
from backend.app.config import load_settings  # noqa: E402
from backend.app.db import Database  # noqa: E402


def main(argv: list[str] | None = None, read=input, write=print) -> int:
    settings = load_settings()
    database = Database(settings.db_path)
    database.initialize()
    if not auth.client_id(settings, database):
        write("No Spotify Client ID yet: open Stub in the browser and add it on the Connect screen.")
        return 2
    state, url = auth.start(settings, database, settings.manual_redirect_uri, "manual")
    write("1. Open this link and accept:\n\n" + url + "\n")
    write(f"2. The browser will land on {settings.manual_redirect_uri}?code=… (a page error there is expected).")
    pasted = (argv[0] if argv else read("3. Paste the full URL (or just the code) here: ")).strip()
    code, got_state, error = auth.extract_callback(pasted)
    if error:
        write(f"Spotify ha negato l'accesso: {error}")
        return 1
    if not code:
        write("No code parameter found in the input.")
        return 1
    if got_state and got_state != state:
        write("The state does not match this request: run the command again.")
        return 1
    try:
        spotify_id = auth.complete(settings, database, state, code)
    except auth.AuthError as err:
        write(f"Login failed: {err}")
        return 1
    write(f"Connected: {spotify_id}. The first sync starts within {settings.sync_interval_minutes} minutes (or from the Sync button).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
