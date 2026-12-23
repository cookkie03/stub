"""Spotify Web API client over urllib.

One seam (``urlopen``) is replaced by the fake in tests. ``SpotifyClient`` owns the
token lifecycle for one user: refresh 120 s before expiry, one refresh-and-retry on
401, ``Retry-After`` on 429 and exponential backoff on 5xx/network errors.
"""
from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API_BASE = "https://api.spotify.com/v1"
TOKEN_URL = "https://accounts.spotify.com/api/token"  # noqa: S105
AUTHORIZE_URL = "https://accounts.spotify.com/authorize"

MAX_RETRIES = 4
MAX_RETRY_AFTER = 60.0
sleep: Callable[[float], None] = time.sleep


class SpotifyError(Exception):
    def __init__(self, status: int, detail: str, retry_after: float | None = None, upstream: int | None = None):
        super().__init__(detail)
        self.status = status
        self.detail = detail
        self.retry_after = retry_after
        self.upstream = upstream


def _send(method: str, url: str, token: str | None, form: dict | None, json_body: object | None) -> dict:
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
    with urlopen(Request(url, data=body, headers=headers, method=method), timeout=15) as response:  # noqa: S310 (https only)
        raw = response.read()
        return json.loads(raw) if raw else {}


def _error_detail(error: HTTPError) -> str:
    try:
        payload = json.loads(error.read() or b"{}")
    except (ValueError, OSError):
        return ""
    if isinstance(payload.get("error"), dict):
        return payload["error"].get("message", "")
    return payload.get("error_description") or payload.get("error") or ""


def call(url: str, token: str | None = None, form: dict | None = None, json_body: object | None = None,
         method: str | None = None, retry: bool = True) -> dict:
    """One request with retries for 429 and transient failures. 401 is raised to the caller.
    ``retry=False`` is for writes that must not happen twice: a 5xx or a lost answer is raised at once, because Spotify may
    have done the work. A 429 was refused before doing any, so waiting and sending it again stays safe."""
    method = method or ("POST" if form is not None or json_body is not None else "GET")
    backoff = 0.5
    for attempt in range(MAX_RETRIES + 1):
        last = attempt == MAX_RETRIES
        try:
            return _send(method, url, token, form, json_body)
        except HTTPError as error:
            if error.code == 401:
                raise SpotifyError(401, "Spotify session expired: log in again", upstream=401) from error
            if error.code == 429:
                retry_after = float(error.headers.get("Retry-After") or 1)
                if last or retry_after > MAX_RETRY_AFTER:
                    raise SpotifyError(429, "Spotify is rate limiting requests: try again shortly", retry_after, 429) from error
                sleep(retry_after)
                continue
            if error.code >= 500 and retry and not last:
                sleep(backoff)
                backoff *= 2
                continue
            detail = _error_detail(error)
            if url == TOKEN_URL and error.code == 400:
                raise SpotifyError(400, f"Spotify authorization refused: {detail or 'invalid code'}", upstream=400) from error
            if error.code in (403, 404):
                raise SpotifyError(error.code, f"Spotify ha risposto {error.code}: {detail}".rstrip(": "), upstream=error.code) from error
            raise SpotifyError(502, f"Spotify ha risposto {error.code}", upstream=error.code) from error
        except (URLError, TimeoutError, ConnectionError) as error:
            if last or not retry:
                raise SpotifyError(502, "Spotify did not complete the request") from error
            sleep(backoff)
            backoff *= 2
    raise AssertionError("unreachable")


class SpotifyClient:
    """Authenticated client for one user; ``token_source`` returns a fresh access token."""

    def __init__(self, token_source: Callable[[bool], str]):
        self._token_source = token_source

    def request(self, method: str, path: str, json_body: object | None = None, retry: bool = True) -> dict:
        url = path if path.startswith("https://") else f"{API_BASE}{path}"
        try:
            return call(url, token=self._token_source(False), json_body=json_body, method=method, retry=retry)
        except SpotifyError as error:
            if error.upstream != 401:
                raise
            return call(url, token=self._token_source(True), json_body=json_body, method=method, retry=retry)

    def get(self, path: str) -> dict:
        return self.request("GET", path)

    def pages(self, path: str, limit: int = 50) -> Iterator[dict]:
        sep = "&" if "?" in path else "?"
        offset = 0
        while True:
            page = self.get(f"{path}{sep}limit={limit}&offset={offset}")
            items = page.get("items", [])
            yield from items
            if not page.get("next") or not items:
                return
            offset += len(items)
