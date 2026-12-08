"""Thin Spotify Web API client over urllib: one seam (``urlopen``) for the fake in tests."""
from __future__ import annotations

import json
from collections.abc import Iterator
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API_BASE = "https://api.spotify.com/v1"
TOKEN_URL = "https://accounts.spotify.com/api/token"  # noqa: S105
AUTHORIZE_URL = "https://accounts.spotify.com/authorize"


class SpotifyError(Exception):
    def __init__(self, status: int, detail: str, retry_after: float | None = None):
        super().__init__(detail)
        self.status = status
        self.detail = detail
        self.retry_after = retry_after


def call(url: str, token: str | None = None, form: dict | None = None,
         json_body: dict | None = None, method: str | None = None) -> dict:
    headers = {"Accept": "application/json"}
    body = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if form is not None:
        body = urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    if json_body is not None:
        body = json.dumps(json_body).encode()
        headers["Content-Type"] = "application/json"
    try:
        with urlopen(Request(url, data=body, headers=headers, method=method), timeout=15) as response:  # noqa: S310 (https only)
            raw = response.read()
            return json.loads(raw) if raw else {}
    except HTTPError as error:
        if error.code == 401:
            raise SpotifyError(401, "Sessione Spotify scaduta: accedi di nuovo") from error
        if error.code == 429:
            raise SpotifyError(429, "Spotify sta limitando il sync: riprova tra poco") from error
        raise SpotifyError(502, f"Spotify ha risposto {error.code}") from error
    except Exception as error:
        raise SpotifyError(502, "Spotify non ha completato la richiesta") from error


def pages(path: str, token: str) -> Iterator[dict]:
    offset = 0
    while True:
        page = call(f"{API_BASE}{path}?limit=50&offset={offset}", token=token)
        items = page.get("items", [])
        yield from items
        if not page.get("next") or not items:
            return
        offset += len(items)
