"""In-process fake of the Spotify Accounts service and Web API (2026 shape).

It replaces ``urllib.request.urlopen`` at the single seam used by the app, so no
test ever reaches the network. It simulates what the app depends on:

- PKCE authorization-code exchange (verifier checked against the challenge),
  single-use and expirable codes, rotating refresh tokens;
- access-token expiry (401) and injected faults (429 with ``Retry-After``, 5xx);
- offset pagination, ``snapshot_id`` versioning, ``/playlists/{id}/items``,
  ``/me/tracks`` and ``/me/library``;
- ownership: playlists owned by somebody else cannot be modified (403).
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import secrets
from dataclasses import dataclass, field
from email.message import Message
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse

API = "api.spotify.com"
ACCOUNTS = "accounts.spotify.com"


def make_track(track_id: str, name: str | None = None, artists: list[str] | None = None,
               duration_ms: int = 200_000, isrc: str | None = None, album: str = "Album") -> dict:
    return {
        "id": track_id,
        "name": name or f"Track {track_id}",
        "uri": f"spotify:track:{track_id}",
        "duration_ms": duration_ms,
        "explicit": False,
        "popularity": 50,
        "type": "track",
        "is_local": False,
        "external_ids": {"isrc": isrc or f"ISRC{track_id.upper()}"},
        "artists": [{"id": f"art-{a.lower().replace(' ', '-')}", "name": a} for a in (artists or ["Artist"])],
        "album": {
            "id": f"alb-{track_id}", "name": album, "release_date": "2014-06-01",
            "images": [{"url": f"https://img.example/{track_id}.jpg", "width": 640, "height": 640}],
        },
    }


@dataclass
class FakePlaylist:
    id: str
    name: str
    owner_id: str
    owner_name: str
    items: list[dict] = field(default_factory=list)  # [{"added_at":..., "track": {...}}]
    version: int = 1
    description: str = ""
    public: bool = False
    collaborative: bool = False
    shown_snapshot: str | None = None  # what reads report while Spotify still serves the previous snapshot

    @property
    def snapshot_id(self) -> str:
        return f"snap-{self.id}-{self.version}"


class _Response:
    def __init__(self, status: int, payload: object | None, headers: dict | None = None):
        self.status = status
        self._body = b"" if payload is None else json.dumps(payload).encode()
        self.headers = Message()
        for key, value in (headers or {}).items():
            self.headers[key] = value

    def read(self) -> bytes:
        return self._body

    def getcode(self) -> int:
        return self.status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeSpotify:
    def __init__(self, user_id: str = "user-1", display_name: str = "Luca"):
        self.user_id = user_id
        self.display_name = display_name
        self.no_cover: set[str] = set()  # playlist ids Spotify returns without an image
        self.people: dict[str, str] = {}  # other users' public profiles: id -> display name
        self.saved: list[dict] = []  # [{"added_at":..., "track": {...}}]
        self.playlists: dict[str, FakePlaylist] = {}
        self.codes: dict[str, dict] = {}
        self.access_tokens: set[str] = set()
        self.refresh_tokens: set[str] = set()
        self.faults: list[dict] = []
        self.calls: list[tuple[str, str]] = []
        self.writes: list[tuple[str, str, object]] = []
        self.delete_bodies: list[dict] = []
        self.page_limit_cap = 50
        self.lost: list[str] = []  # paths whose next write is done, but its answer never arrives
        self.unavailable: set[str] = set()  # track ids no playlist accepts
        self.after_write = None  # callable(method, path, payload) run after a successful write
        self._clock = 0

    # ----- scenario helpers -------------------------------------------------
    def tick(self) -> str:
        self._clock += 1
        return f"2026-01-{1 + self._clock // 86400:02d}T00:{(self._clock // 60) % 60:02d}:{self._clock % 60:02d}Z"

    def add_saved(self, track: dict, added_at: str | None = None) -> None:
        self.saved.insert(0, {"added_at": added_at or self.tick(), "track": track})

    def add_playlist(self, playlist_id: str, name: str, tracks: list[dict] | None = None,
                     owner_id: str | None = None, owner_name: str | None = None,
                     added_by: list[str] | None = None, days_apart: bool = False) -> FakePlaylist:
        """added_by cycles over the given user ids (default: the owner); days_apart spreads items over separate days."""
        owner = owner_id or self.user_id
        playlist = FakePlaylist(playlist_id, name, owner, owner_name or (self.display_name if owner == self.user_id else "Spotify"))
        for i, track in enumerate(tracks or []):
            added_at = f"2025-{1 + i % 12:02d}-{1 + i % 28:02d}T10:00:00Z" if days_apart else self.tick()
            playlist.items.append({"added_at": added_at, "track": track, "added_by": (added_by or [owner])[i % len(added_by or [owner])]})
        self.playlists[playlist_id] = playlist
        return playlist

    def remote_add(self, playlist_id: str, track: dict) -> None:
        """Simulate a change made from the Spotify app."""
        playlist = self.playlists[playlist_id]
        playlist.items.append({"added_at": self.tick(), "track": track})
        playlist.version += 1

    def remote_remove(self, playlist_id: str, track_id: str) -> None:
        playlist = self.playlists[playlist_id]
        playlist.items = [e for e in playlist.items if e["track"]["id"] != track_id]
        playlist.version += 1

    def fail(self, status: int, path_contains: str = "", method: str | None = None,
             times: int = 1, retry_after: int | None = None, after: int = 0) -> None:
        """Inject ``times`` failures on matching requests, skipping the first ``after`` matches."""
        self.faults.append({"status": status, "path": path_contains, "method": method,
                            "times": times, "retry_after": retry_after, "skip": after})

    def expire_access_tokens(self) -> None:
        self.access_tokens.clear()

    def approve(self, authorize_url: str) -> str:
        """Play the user clicking "Accept" on the authorize page; returns the code."""
        query = {k: v[0] for k, v in parse_qs(urlparse(authorize_url).query).items()}
        code = "code-" + secrets.token_urlsafe(8)
        self.codes[code] = {"challenge": query["code_challenge"], "redirect_uri": query["redirect_uri"],
                            "client_id": query["client_id"], "scope": query.get("scope", ""), "used": False}
        return code

    def expire_code(self, code: str) -> None:
        self.codes[code]["used"] = True

    def _known_track(self, track_id: str) -> dict:
        for e in [*self.saved, *(i for p in self.playlists.values() for i in p.items)]:
            if e["track"]["id"] == track_id:
                return e["track"]
        return make_track(track_id)

    def add_local(self, playlist_id: str, position: int | None = None) -> None:
        """A local file: it takes a real position in the playlist and has no Spotify ID."""
        playlist = self.playlists[playlist_id]
        track = {"id": None, "name": "Local file", "uri": "spotify:local:::Local+file:200", "is_local": True, "type": "track",
                 "artists": [], "album": {}}
        entry = {"added_at": self.tick(), "track": track, "local": True}
        playlist.items.insert(len(playlist.items) if position is None else position, entry)
        playlist.version += 1

    def playlist_track_ids(self, playlist_id: str) -> list[str]:
        return [e["track"]["id"] for e in self.playlists[playlist_id].items]

    # ----- transport --------------------------------------------------------
    def urlopen(self, request, timeout: float | None = None):
        url = urlparse(request.full_url)
        method = request.get_method()
        self.calls.append((method, url.path))
        for fault in self.faults:
            if fault["times"] <= 0 or fault["path"] not in url.path:
                continue
            if fault["method"] and fault["method"] != method:
                continue
            if fault["skip"] > 0:
                fault["skip"] -= 1
                continue
            fault["times"] -= 1
            headers = {"Retry-After": str(fault["retry_after"])} if fault["retry_after"] is not None else {}
            self._raise(request, fault["status"], {"error": {"status": fault["status"], "message": "injected"}}, headers)
        body = request.data
        if url.netloc == ACCOUNTS:
            return self._accounts(request, url, body)
        if url.netloc == API:
            answer = self._api(request, method, url, body)
            if method == "POST" and any(url.path.endswith(p) for p in self.lost):
                self.lost = [p for p in self.lost if not url.path.endswith(p)]
                raise TimeoutError("the answer was lost")
            return answer
        raise AssertionError(f"unexpected host {url.netloc}")

    def _raise(self, request, status: int, payload: dict, headers: dict | None = None):
        msg = Message()
        for key, value in (headers or {}).items():
            msg[key] = value
        raise HTTPError(request.full_url, status, "fake", msg, io.BytesIO(json.dumps(payload).encode()))

    def _issue(self) -> dict:
        access, refresh = "at-" + secrets.token_urlsafe(8), "rt-" + secrets.token_urlsafe(8)
        self.access_tokens.add(access)
        self.refresh_tokens.add(refresh)
        return {"access_token": access, "refresh_token": refresh, "token_type": "Bearer", "expires_in": 3600}

    def _accounts(self, request, url, body):
        if url.path != "/api/token":
            self._raise(request, 404, {"error": "not_found"})
        form = {k: v[0] for k, v in parse_qs((body or b"").decode()).items()}
        if form.get("grant_type") == "authorization_code":
            grant = self.codes.get(form.get("code", ""))
            if not grant or grant["used"]:
                self._raise(request, 400, {"error": "invalid_grant", "error_description": "Invalid authorization code"})
            digest = hashlib.sha256(form.get("code_verifier", "").encode()).digest()
            challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
            if challenge != grant["challenge"]:
                self._raise(request, 400, {"error": "invalid_grant", "error_description": "code_verifier was incorrect"})
            if form.get("redirect_uri") != grant["redirect_uri"]:
                self._raise(request, 400, {"error": "invalid_grant", "error_description": "Invalid redirect URI"})
            grant["used"] = True
            return _Response(200, {**self._issue(), "scope": grant["scope"]})
        if form.get("grant_type") == "refresh_token":
            token = form.get("refresh_token")
            if token not in self.refresh_tokens:
                self._raise(request, 400, {"error": "invalid_grant", "error_description": "Refresh token revoked"})
            self.refresh_tokens.discard(token)  # rotation: the old refresh token dies
            return _Response(200, {**self._issue(), "scope": "rotated"})
        self._raise(request, 400, {"error": "unsupported_grant_type"})

    def _page(self, entries: list, query: dict, base: str) -> dict:
        limit = min(int(query.get("limit", 20)), self.page_limit_cap)
        offset = int(query.get("offset", 0))
        chunk = entries[offset:offset + limit]
        nxt = f"https://{API}{base}?offset={offset + limit}&limit={limit}" if offset + limit < len(entries) else None
        return {"items": chunk, "total": len(entries), "limit": limit, "offset": offset, "next": nxt}

    def _playlist_json(self, p: FakePlaylist) -> dict:
        return {"id": p.id, "name": p.name, "description": p.description, "public": p.public,
                "collaborative": p.collaborative, "snapshot_id": p.shown_snapshot or p.snapshot_id, "uri": f"spotify:playlist:{p.id}",
                "owner": {"id": p.owner_id, "display_name": p.owner_name},
                "images": [] if p.id in self.no_cover else [{"url": f"https://img.example/pl-{p.id}-640.jpg", "width": 640, "height": 640}, {"url": f"https://img.example/pl-{p.id}.jpg", "width": 300, "height": 300}, {"url": f"https://img.example/pl-{p.id}-60.jpg", "width": 60, "height": 60}], "items": {"total": len(p.items), "href": f"https://{API}/v1/playlists/{p.id}/items"}}

    def _api(self, request, method, url, body):
        auth = request.get_header("Authorization") or ""
        if auth.removeprefix("Bearer ") not in self.access_tokens:
            self._raise(request, 401, {"error": {"status": 401, "message": "The access token expired"}})
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        path = url.path.removeprefix("/v1")
        payload = json.loads(body) if body else None
        if path == "/me" and method == "GET":
            return _Response(200, {"id": self.user_id, "display_name": self.display_name, "country": "IT",
                                   "product": "premium", "images": [{"url": "https://img.example/me.jpg"}]})
        if path.startswith("/users/") and method == "GET":
            person = path.removeprefix("/users/")
            if person not in self.people:
                self._raise(request, 404, {"error": {"status": 404, "message": "Not found"}})
            return _Response(200, {"id": person, "display_name": self.people[person]})
        if path == "/me/tracks" and method == "GET":
            return _Response(200, self._page(self.saved, query, "/v1/me/tracks"))
        if path == "/me/library/contains" and method == "GET":
            ids = [u.rsplit(":", 1)[-1] for u in query.get("uris", "").split(",") if u]
            saved = {e["track"]["id"] for e in self.saved}
            return _Response(200, [i in saved for i in ids])
        if path == "/me/library" and method in {"PUT", "DELETE"}:
            uris = query.get("uris", "").split(",")
            ids = {u.rsplit(":", 1)[-1] for u in uris if u}
            self.writes.append((method, path, sorted(ids)))
            if method == "DELETE":
                self.saved = [e for e in self.saved if e["track"]["id"] not in ids]
            return _Response(200, None)
        if path == "/me/playlists" and method == "GET":
            mine = [self._playlist_json(p) for p in self.playlists.values()]
            return _Response(200, self._page(mine, query, "/v1/me/playlists"))
        if path == "/me/playlists" and method == "POST":
            new_id = "pl-" + secrets.token_hex(4)
            playlist = self.add_playlist(new_id, payload["name"])
            playlist.description = payload.get("description", "")
            playlist.public = payload.get("public", True)  # like Spotify: public unless told otherwise
            self.writes.append((method, path, payload))
            return _Response(201, self._playlist_json(playlist))
        parts = path.strip("/").split("/")
        if parts[0] == "playlists" and len(parts) >= 2:
            playlist = self.playlists.get(parts[1])
            if not playlist:
                self._raise(request, 404, {"error": {"status": 404, "message": "Not found"}})
            if len(parts) == 2 and method == "GET":
                return _Response(200, self._playlist_json(playlist))
            if len(parts) == 3 and parts[2] == "items":
                if method == "GET":
                    entries = [{"added_at": e["added_at"], "is_local": bool(e.get("local")), "item": e["track"],
                                "added_by": {"id": e.get("added_by", playlist.owner_id), "type": "user"}} for e in playlist.items]
                    return _Response(200, self._page(entries, query, f"/v1/playlists/{playlist.id}/items"))
                if playlist.owner_id != self.user_id and not playlist.collaborative:
                    self._raise(request, 403, {"error": {"status": 403, "message": "Not owner"}})
                if method == "POST":
                    uris = payload.get("uris", [])
                    if len(uris) > 100:
                        self._raise(request, 400, {"error": {"status": 400, "message": "Too many ids"}})
                    if self.unavailable & {u.rsplit(":", 1)[-1] for u in uris}:
                        self._raise(request, 400, {"error": {"status": 400, "message": "Invalid track uri"}})
                    at = payload.get("position")
                    for n, uri in enumerate(uris):
                        track_id = uri.rsplit(":", 1)[-1]
                        entry = {"added_at": self.tick(), "track": self._known_track(track_id), "added_by": self.user_id}
                        if at is None:
                            playlist.items.append(entry)
                        else:
                            playlist.items.insert(min(at + n, len(playlist.items)), entry)
                    playlist.version += 1
                    self.writes.append((method, path, uris))
                    snapshot = playlist.snapshot_id
                    if self.after_write:
                        self.after_write(method, path, uris)
                    return _Response(201, {"snapshot_id": snapshot})
                if method == "DELETE":
                    uris = {entry["uri"] for entry in payload.get("items", [])}
                    if len(uris) > 100:
                        self._raise(request, 400, {"error": {"status": 400, "message": "Too many ids"}})
                    playlist.items = [e for e in playlist.items if e["track"]["uri"] not in uris]
                    playlist.version += 1
                    self.writes.append((method, path, sorted(uris)))
                    self.delete_bodies.append(payload)
                    return _Response(200, {"snapshot_id": playlist.snapshot_id})
        self._raise(request, 404, {"error": {"status": 404, "message": f"no route {method} {path}"}})
