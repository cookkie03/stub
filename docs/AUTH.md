# Spotify Authentication Spec: Unified PKCE Pattern

Spec for the Spotify authentication module of **Spotify Curator**, derived and unified from the reference implementation in the public repository `cookkie03/syncer` (`spotify-backup/auth_helper.py`).

---

## 1. Security Principles and Goals

1. **OAuth 2.0 with PKCE (RFC 7636)**:
   - No `CLIENT_SECRET` needs to be stored on the server or the client.
   - Resists interception of the authorization code (*Authorization Code Interception Attack*).
   - Needs only the `SPOTIFY_CLIENT_ID` registered in the Spotify Developer Dashboard.
2. **Multiple deployment environments**:
   - Works natively both in a **web/GUI** environment (browser access through the Tailscale reverse proxy) and in a **headless/server** environment (terminal/SSH access, or a Docker container with no local browser).
3. **Portable persistence and transparent renewal**:
   - Protected local storage (SQLite + an encrypted/protected cache with `0600` permissions).
   - Automatic refresh before the access token expires (Spotify's standard validity: 3600 seconds).

---

## 2. Analysis of the Reference Implementation (`cookkie03/syncer`)

`cookkie03/syncer/spotify-backup/auth_helper.py` shows these key patterns:

1. **PKCE parameter generation**:
   - `code_verifier`: a secure 128-character pseudorandom string from `secrets.token_urlsafe(128)[:128]`.
   - `code_challenge`: the SHA-256 hash of the `code_verifier`'s ASCII bytes, base64 URL-safe encoded with the `=` padding stripped (`base64.urlsafe_b64encode(digest).rstrip(b'=').decode('ascii')`).
   - `state`: a random `secrets.token_urlsafe(24)` token for CSRF validation.
2. **Two-step manual flow (headless)**:
   - When there is no browser (`--manual` or the environment variable `SPOTIFY_AUTH_OPEN_BROWSER=0`), the system prints the full authorization URL in the terminal:
     `https://accounts.spotify.com/authorize?client_id=...&response_type=code&redirect_uri=...&code_challenge=...&state=...`
   - The user opens the link on their phone or personal computer.
   - When done, Spotify redirects the browser to a URL like:
     `http://127.0.0.1:9000/callback?code=AQ...&state=...`
   - Even though the user's browser shows a connection error (port 9000 isn't reachable remotely), the user copies the whole URL from the address bar and pastes it into the terminal prompt.
   - `extract_callback_params` leniently extracts `code`, `error` and `state` and exchanges the code for a token with the Spotify API.
3. **Token exchange and persistence**:
   - HTTP `POST https://accounts.spotify.com/api/token` with a form-urlencoded payload:
     - `client_id`
     - `grant_type: "authorization_code"`
     - `code`
     - `redirect_uri`
     - `code_verifier`
   - The resulting JSON is saved atomically to the `.cache` file (written first to `.cache.tmp`, `chmod 0600`, then swapped in with an atomic `replace()`).

---

## 3. Unified Implementation in Spotify Curator

In Spotify Curator the flow is built into the FastAPI application (for normal web use) and also exposed as a dedicated script/endpoint for the initial setup from a terminal.

### 3.1 Required OAuth Scopes
To allow both a thorough read of the inventory and writes to playlists and the personal library:

```python
SPOTIFY_SCOPES = [
    # Read and manage the library
    "user-library-read",
    "user-library-modify",
    # Read and edit personal and collaborative playlists
    "playlist-read-private",
    "playlist-read-collaborative",
    "playlist-modify-public",
    "playlist-modify-private",
    # User identity and context
    "user-read-private",
    "user-read-email",
    "user-read-recently-played",
    "user-top-read",
]
```

### 3.2 Supported Authentication Flows

#### A. Web flow (FastAPI endpoints)
1. `GET /auth/login`:
   - Computes `code_verifier` and `code_challenge`.
   - Stores the verifier and state in the session, signed with `itsdangerous`.
   - Redirects to `https://accounts.spotify.com/authorize`.
2. `GET /auth/callback`:
   - Checks that the `state` parameter matches the one stored in the session.
   - Sends the exchange request to Spotify including the `code_verifier`.
   - Fetches the user profile (`GET https://api.spotify.com/v1/me`).
   - Saves or updates the user in SQLite's `spotify_users` table.
   - Stores the `spotify_id` in the user's session and redirects to the web app's home.

#### B. Headless / manual paste flow (for Docker and remote machines)
Available both as API endpoints and as the CLI script `backend/scripts/auth_cli.py`:
1. `POST /auth/manual/start`:
   - Returns the `auth_url` to open in the browser and a temporary `session_token`.
2. `POST /auth/manual/complete`:
   - Accepts `{ session_token: "...", callback_url_or_code: "..." }`.
   - Extracts the code, runs the token exchange and stores the credentials.

### 3.3 Token Lifecycle (Auto-Refresh)
Every call to Spotify goes through the central `spotify_request` method:

```python
def user_token(user: sqlite3.Row) -> str:
    """Check the token and refresh it when it has less than 120 seconds left."""
    expires_at = datetime.fromisoformat(user["expires_at"])
    if expires_at <= datetime.now(timezone.utc) + timedelta(seconds=120):
        data = urllib.parse.urlencode({
            "client_id": SPOTIFY_CLIENT_ID,
            "grant_type": "refresh_token",
            "refresh_token": user["refresh_token"],
        }).encode("utf-8")
        req = urllib.request.Request(
            "https://accounts.spotify.com/api/token",
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        with urllib.request.urlopen(req, timeout=15) as res:
            payload = json.loads(res.read())
        
        new_access_token = payload["access_token"]
        new_expires_at = (datetime.now(timezone.utc) + timedelta(seconds=payload.get("expires_in", 3600))).isoformat()
        new_refresh = payload.get("refresh_token", user["refresh_token"])
        
        with closing(connection()) as db:
            db.execute(
                "UPDATE spotify_users SET access_token=?, refresh_token=?, expires_at=?, updated_at=? WHERE spotify_id=?",
                (new_access_token, new_refresh, new_expires_at, now(), user["spotify_id"])
            )
            db.commit()
        return new_access_token
    return user["access_token"]
```

### 3.4 Configuration and Environment
In the `.env` file:
```bash
SPOTIFY_CLIENT_ID=your_spotify_client_id
# Redirect URI: set identically in the Spotify Developer Dashboard
# Local example: http://127.0.0.1:8000/auth/callback
# Tailscale example: https://curator.your-tailnet.ts.net/auth/callback
SPOTIFY_REDIRECT_URI=http://127.0.0.1:8000/auth/callback
```
