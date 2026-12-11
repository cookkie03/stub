"""Auth (docs/AUTH.md, D009/D019/D020): PKCE, state, manual paste, refresh, retries."""
from __future__ import annotations

import base64
import hashlib
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest

from backend.app import auth
from tests.conftest import login
from tests.fakes.spotify import make_track


def test_pkce_verifier_is_128_chars_and_challenge_matches():
    verifier, challenge = auth.pkce_pair()
    assert len(verifier) == 128
    digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    assert challenge == digest


def test_login_redirect_has_pkce_and_minimal_scopes(client):
    location = client.get("/auth/login", follow_redirects=False).headers["location"]
    query = parse_qs(urlparse(location).query)
    assert query["code_challenge_method"] == ["S256"]
    assert query["redirect_uri"] == ["http://testserver/auth/callback"]
    scopes = set(query["scope"][0].split())
    assert "user-library-modify" in scopes
    assert "user-read-email" not in scopes and "user-top-read" not in scopes


def _unpinned(app):
    from dataclasses import replace

    app.state.settings = replace(app.state.settings, spotify_client_id="", spotify_redirect_uri="")


def test_login_without_client_id_goes_to_connect(client, app):
    _unpinned(app)
    response = client.get("/auth/login", follow_redirects=False)
    assert response.status_code == 307 and response.headers["location"] == "/"
    assert client.get("/api/session").json()["configured"] is False


def test_client_id_set_from_the_ui(client, app):
    """D040: first run stores the Client ID; the redirect follows the address the app is opened at."""
    _unpinned(app)
    assert client.put("/api/spotify-app", json={"client_id": "not-an-id"}).status_code == 400
    assert client.put("/api/spotify-app", json={"client_id": "A" * 32}).status_code == 200
    body = client.get("/api/session").json()
    assert body["configured"] and body["spotify_app"] == {"client_id": "a" * 32, "source": "app",
        "redirect_uri": "http://testserver/auth/callback", "manual_redirect_uri": app.state.settings.manual_redirect_uri}
    location = client.get("/auth/login", follow_redirects=False).headers["location"]
    assert parse_qs(urlparse(location).query)["client_id"] == ["a" * 32]
    # A typo can be fixed until someone connects.
    assert client.put("/api/spotify-app", json={"client_id": "b" * 32}).status_code == 200


def test_client_id_locked_after_connect(logged_in, app):
    from fastapi.testclient import TestClient

    _unpinned(app)
    assert logged_in.put("/api/spotify-app", json={"client_id": "c" * 32}).status_code == 200
    stranger = TestClient(app, headers=dict(logged_in.headers))
    stranger.cookies.clear()
    assert stranger.put("/api/spotify-app", json={"client_id": "d" * 32}).status_code == 401


def test_client_id_pinned_by_env(client):
    assert client.put("/api/spotify-app", json={"client_id": "e" * 32}).status_code == 409


def test_redirect_on_tailscale_is_https(client, app):
    _unpinned(app)
    client.put("/api/spotify-app", json={"client_id": "f" * 32})
    body = client.get("/api/session", headers={"host": "stub.example.ts.net"}).json()
    assert body["spotify_app"]["redirect_uri"] == "https://stub.example.ts.net/auth/callback"


def test_callback_rejects_wrong_state(client, fake):
    location = client.get("/auth/login", follow_redirects=False).headers["location"]
    code = fake.approve(location)
    assert client.get("/auth/callback", params={"code": code, "state": "forged"}, follow_redirects=False).status_code == 400


def test_callback_without_code_is_rejected(client):
    client.get("/auth/login", follow_redirects=False)
    assert client.get("/auth/callback", params={"state": "x"}, follow_redirects=False).status_code == 400


def test_callback_denied_redirects_home(client):
    response = client.get("/auth/callback", params={"error": "access_denied"}, follow_redirects=False)
    assert response.headers["location"] == "/?spotify_error=access_denied"


def test_state_is_single_use(client, fake):
    location = client.get("/auth/login", follow_redirects=False).headers["location"]
    state = parse_qs(urlparse(location).query)["state"][0]
    code = fake.approve(location)
    assert client.get("/auth/callback", params={"code": code, "state": state}, follow_redirects=False).status_code == 307
    client.cookies.clear()
    assert client.get("/auth/callback", params={"code": code, "state": state}, follow_redirects=False).status_code == 400


def test_expired_code_gives_clear_400(client, fake):
    location = client.get("/auth/login", follow_redirects=False).headers["location"]
    state = parse_qs(urlparse(location).query)["state"][0]
    code = fake.approve(location)
    fake.expire_code(code)
    response = client.get("/auth/callback", params={"code": code, "state": state}, follow_redirects=False)
    assert response.status_code == 400
    assert "Spotify authorization refused" in response.json()["detail"]


def test_login_stores_token_only_in_db_without_email(logged_in, database, settings):
    with database.session() as db:
        row = db.execute("SELECT * FROM spotify_users").fetchone()
    assert row["spotify_id"] == "user-1" and row["email"] is None and row["refresh_token"]
    assert oct(settings.db_path.stat().st_mode & 0o777) == "0o600"
    assert not list(settings.data_dir.glob("*.cache"))


@pytest.mark.parametrize("pasted", [
    "http://127.0.0.1:8090/auth/callback?code={code}&state={state}",
    "  '127.0.0.1:8090/auth/callback?code={code}&state={state}#_=_' ",
    "?code={code}&state={state}",
    "code={code}&state={state}",
    "{code}",
])
def test_manual_flow_accepts_tolerant_pastes(client, fake, pasted):
    start = client.post("/auth/manual/start").json()
    assert start["redirect_uri"] == "http://127.0.0.1:8090/auth/callback"
    code = fake.approve(start["auth_url"])
    text = pasted.format(code=code, state=start["session_token"])
    if text.strip().startswith("'127"):
        text = "http://" + text.strip().strip("'")
    result = client.post("/auth/manual/complete", json={"session_token": start["session_token"], "callback_url_or_code": text})
    assert result.status_code == 200, result.text
    assert client.get("/api/session").json()["user"]["spotify_id"] == "user-1"


@pytest.mark.parametrize("pasted,status", [
    ("http://127.0.0.1:8090/auth/callback?state=abc", 422),     # incomplete: no code
    ("http://127.0.0.1:8090/auth/callback?code=", 422),          # truncated
    ("", 422),
    ("http://127.0.0.1:8090/auth/callback?error=access_denied&state=x", 400),
])
def test_manual_flow_rejects_incomplete_pastes(client, pasted, status):
    start = client.post("/auth/manual/start").json()
    response = client.post("/auth/manual/complete", json={"session_token": start["session_token"], "callback_url_or_code": pasted})
    assert response.status_code == status


def test_manual_flow_rejects_url_from_another_request(client, fake):
    first = client.post("/auth/manual/start").json()
    second = client.post("/auth/manual/start").json()
    code = fake.approve(second["auth_url"])
    url = f"http://127.0.0.1:8090/auth/callback?code={code}&state={second['session_token']}"
    response = client.post("/auth/manual/complete", json={"session_token": first["session_token"], "callback_url_or_code": url})
    assert response.status_code == 400


def test_manual_state_expires(client, fake, database):
    start = client.post("/auth/manual/start").json()
    old = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    with database.session() as db:
        db.execute("UPDATE oauth_pending SET created_at=?", (old,))
    code = fake.approve(start["auth_url"])
    response = client.post("/auth/manual/complete", json={"session_token": start["session_token"], "callback_url_or_code": code})
    assert response.status_code == 400


def test_loopback_callback_accepts_manual_state(client, fake):
    start = client.post("/auth/manual/start").json()
    code = fake.approve(start["auth_url"])
    response = client.get("/auth/callback", params={"code": code, "state": start["session_token"]}, follow_redirects=False)
    assert response.status_code == 307


def _expire_soon(database, seconds: int):
    with database.session() as db:
        db.execute("UPDATE spotify_users SET expires_at=?", ((datetime.now(UTC) + timedelta(seconds=seconds)).isoformat(),))


def test_refresh_120s_before_expiry_and_rotation(logged_in, fake, database, settings):
    with database.session() as db:
        first_refresh = db.execute("SELECT refresh_token FROM spotify_users").fetchone()[0]
    _expire_soon(database, 60)  # inside the 120 s margin
    token = auth.access_token(settings, database, "user-1")
    with database.session() as db:
        row = db.execute("SELECT access_token, refresh_token FROM spotify_users").fetchone()
    assert token == row["access_token"]
    assert row["refresh_token"] != first_refresh and first_refresh not in fake.refresh_tokens
    _expire_soon(database, 10)
    assert auth.access_token(settings, database, "user-1") != token  # rotated token works again


def test_no_refresh_when_far_from_expiry(logged_in, fake, database, settings):
    _expire_soon(database, 600)
    fake.calls.clear()
    auth.access_token(settings, database, "user-1")
    assert fake.calls == []


def test_revoked_refresh_token_requires_login(logged_in, fake, database, settings):
    fake.refresh_tokens.clear()
    _expire_soon(database, 0)
    with pytest.raises(auth.AuthError) as error:
        auth.access_token(settings, database, "user-1")
    assert error.value.status == 401


def test_401_triggers_refresh_and_retry(logged_in, fake):
    fake.add_saved(make_track("t1"))
    fake.expire_access_tokens()  # token still "valid" locally, rejected remotely
    response = logged_in.post("/api/sync")
    assert response.status_code == 200, response.text
    assert ("POST", "/api/token") in fake.calls


def test_429_waits_retry_after_then_succeeds(logged_in, fake, sleeps):
    fake.fail(429, "/me/tracks", times=2, retry_after=3)
    assert logged_in.post("/api/sync").status_code == 200
    assert sleeps[:2] == [3.0, 3.0]


def test_429_with_huge_retry_after_surfaces(logged_in, fake):
    fake.fail(429, "/me/tracks", times=1, retry_after=3600)
    response = logged_in.post("/api/sync")
    assert response.status_code == 429
    assert response.headers["retry-after"] == "3600"


def test_5xx_backoff_then_success(logged_in, fake, sleeps):
    fake.fail(503, "/me/playlists", times=2)
    assert logged_in.post("/api/sync").status_code == 200
    assert sleeps[:2] == [0.5, 1.0]


def test_5xx_persistent_fails_sync_run(logged_in, fake, database):
    fake.fail(500, "/me/playlists", times=10)
    assert logged_in.post("/api/sync").status_code == 502
    with database.session() as db:
        run = db.execute("SELECT status, error FROM sync_runs").fetchone()
    assert run["status"] == "failed" and "500" in run["error"]


def test_profiles_and_logout(logged_in):
    assert logged_in.get("/api/profiles").json()["active"] == "user-1"
    assert logged_in.post("/api/profiles/ghost/activate").status_code == 404
    assert logged_in.post("/api/profiles/user-1/activate").json() == {"ok": True}
    assert logged_in.post("/auth/logout").json() == {"ok": True}
    assert logged_in.get("/api/session").json()["user"] is None


def test_login_helper_roundtrip(client, fake):
    login(client, fake)
    assert client.get("/api/session").json()["user"]["display_name"] == "Luca"


def test_auth_cli_manual_flow_against_fake(tmp_path, monkeypatch, fake, sleeps):
    from backend.app import spotify_client
    from backend.scripts import auth_cli

    monkeypatch.setattr(spotify_client, "urlopen", fake.urlopen)
    monkeypatch.setenv("CURATOR_DATA_DIR", str(tmp_path / "cli"))
    monkeypatch.setenv("SPOTIFY_CLIENT_ID", "test-client")
    out: list[str] = []
    urls: list[str] = []

    def read(prompt):
        url = next(line for line in out if "accounts.spotify.com" in line or "authorize" in line).split("\n")[-2]
        urls.append(url)
        code = fake.approve(url)
        return f"http://127.0.0.1:8090/auth/callback?code={code}&state=" + url.split("state=")[1].split("&")[0]

    assert auth_cli.main([], read=read, write=out.append) == 0
    assert "Connected" in out[-1] and "token" not in " ".join(out).lower()
    assert auth_cli.main(["http://127.0.0.1:8090/auth/callback?error=access_denied"], write=out.append) == 1
    assert auth_cli.main(["http://127.0.0.1:8090/auth/callback?state=x"], write=out.append) == 1
    monkeypatch.setenv("SPOTIFY_CLIENT_ID", "")
    assert auth_cli.main([], write=out.append) == 2


def test_sample_payloads_are_sanitized(tmp_path, monkeypatch, logged_in, fake, settings):
    import json as _json

    from backend.app import spotify_client
    from backend.scripts import sample_payloads

    monkeypatch.setattr(spotify_client, "urlopen", fake.urlopen)
    fake.add_playlist("p1", "Mine", [make_track("t1")])
    fake.add_saved(make_track("t2"))
    monkeypatch.setenv("CURATOR_DATA_DIR", str(settings.data_dir))
    monkeypatch.setenv("SPOTIFY_CLIENT_ID", "test-client")
    monkeypatch.setenv("CURATOR_SAMPLES_DIR", str(tmp_path / "samples"))
    assert sample_payloads.main() == 0
    files = {p.stem: _json.loads(p.read_text()) for p in (tmp_path / "samples").glob("*.json")}
    assert {"me", "me_playlists", "me_tracks", "playlist", "playlist_items", "me_library_contains"} <= set(files)
    text = (tmp_path / "samples" / "me.json").read_text()
    assert fake.user_id not in text and "access_token" not in text
    assert sample_payloads.sanitize({"email": "a@b.c", "items": [1, 2, 3]}, set()) == {"email": "<redacted>", "items": [1, 2], "_items_truncated_from": 3}
