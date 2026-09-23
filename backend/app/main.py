from __future__ import annotations

import shutil
import sqlite3
import uuid
import wave
import base64
import hashlib
import json
import os
import secrets
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from dotenv import load_dotenv

from fastapi import FastAPI, File, HTTPException, Request as FastAPIRequest, UploadFile
from fastapi.responses import RedirectResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.sessions import SessionMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
AUDIO_DIR = DATA_DIR / "audio"
DB_PATH = DATA_DIR / "curator.db"
STATIC_DIR = Path(__file__).resolve().parents[2] / "static"
load_dotenv(Path(__file__).resolve().parents[2] / ".env")

INITIAL_PLAYLISTS = [
    ("mākę mɜ fēəl", 1, "Festival mainstage · Golden Era"),
    ("mainstage 2.0", 1, "Festival moderno"),
    ("groove club", 1, "Club, house e groove"),
    ("slow burn", 1, "Elettronica emotiva"),
    ("golden hour", 1, "Atmosferica · sunset"),
    ("archivio", 0, "Playlist temporanea"),
]

INITIAL_PROPOSALS = [
    ("Velvet Moon", "Lena Rivers", "Chill Vibes", "dreamy,indie,notte", "slow burn", 92),
    ("Echoes in Motion", "Kai Stone", "Discover Weekly", "electronic,uplifting,club", "mainstage 2.0", 88),
    ("Better Days", "Nora Fields", "Release Radar", "pop,feel good,mattina", "golden hour", 76),
    ("Midnight Again", "The Polar Lights", "On Repeat", "indie,melancholic,notte", "mākę mɜ fēəl", 90),
    ("City Rhythm", "Jules Carter", "Daily Mix 1", "house,groove,strumentale", "groove club", 82),
    ("Falling Further", "Elise Mono", "Chill Vibes", "ambient,chill,notte", "slow burn", 71),
]


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connection() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    return db


def initialize() -> None:
    with closing(connection()) as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS playlists (
              id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL,
              enabled INTEGER NOT NULL DEFAULT 1, detail TEXT NOT NULL,
              created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS proposals (
              id INTEGER PRIMARY KEY, title TEXT NOT NULL, artist TEXT NOT NULL,
              source TEXT NOT NULL, tags TEXT NOT NULL, destination TEXT,
              confidence INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
              reason TEXT NOT NULL DEFAULT 'seed', created_at TEXT NOT NULL,
              applied_at TEXT, spotify_user_id TEXT, spotify_track_id TEXT
            );
            CREATE TABLE IF NOT EXISTS audio_assets (
              id INTEGER PRIMARY KEY, filename TEXT NOT NULL, stored_path TEXT NOT NULL,
              duration_seconds REAL, classification TEXT NOT NULL,
              confidence INTEGER NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS spotify_users (
              spotify_id TEXT PRIMARY KEY, display_name TEXT NOT NULL,
              email TEXT, image_url TEXT, access_token TEXT NOT NULL,
              refresh_token TEXT, expires_at TEXT NOT NULL, scopes TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sync_runs (
              id TEXT PRIMARY KEY, spotify_user_id TEXT NOT NULL, started_at TEXT NOT NULL,
              completed_at TEXT, status TEXT NOT NULL, saved_tracks INTEGER NOT NULL DEFAULT 0,
              playlists INTEGER NOT NULL DEFAULT 0, playlist_items INTEGER NOT NULL DEFAULT 0,
              error TEXT
            );
            CREATE TABLE IF NOT EXISTS spotify_tracks (
              spotify_user_id TEXT NOT NULL, spotify_track_id TEXT NOT NULL,
              name TEXT NOT NULL, artists TEXT NOT NULL, album_name TEXT,
              artwork_url TEXT, uri TEXT, duration_ms INTEGER, added_at TEXT,
              last_seen_sync TEXT NOT NULL, PRIMARY KEY(spotify_user_id, spotify_track_id)
            );
            CREATE TABLE IF NOT EXISTS spotify_playlists (
              spotify_user_id TEXT NOT NULL, spotify_playlist_id TEXT NOT NULL,
              name TEXT NOT NULL, owner_name TEXT, snapshot_id TEXT,
              item_total INTEGER NOT NULL DEFAULT 0, last_seen_sync TEXT NOT NULL,
              PRIMARY KEY(spotify_user_id, spotify_playlist_id)
            );
            CREATE TABLE IF NOT EXISTS spotify_playlist_items (
              spotify_user_id TEXT NOT NULL, spotify_playlist_id TEXT NOT NULL,
              position INTEGER NOT NULL, spotify_track_id TEXT, added_at TEXT,
              last_seen_sync TEXT NOT NULL, PRIMARY KEY(spotify_user_id, spotify_playlist_id, position)
            );
            """
        )
        proposal_columns = {row[1] for row in db.execute("PRAGMA table_info(proposals)")}
        if "spotify_user_id" not in proposal_columns:
            db.execute("ALTER TABLE proposals ADD COLUMN spotify_user_id TEXT")
        if "spotify_track_id" not in proposal_columns:
            db.execute("ALTER TABLE proposals ADD COLUMN spotify_track_id TEXT")
        if not db.execute("SELECT 1 FROM playlists LIMIT 1").fetchone():
            db.executemany(
                "INSERT INTO playlists(name, enabled, detail, created_at) VALUES (?, ?, ?, ?)",
                [(name, enabled, detail, now()) for name, enabled, detail in INITIAL_PLAYLISTS],
            )
        if not db.execute("SELECT 1 FROM proposals LIMIT 1").fetchone():
            db.executemany(
                """INSERT INTO proposals(title, artist, source, tags, destination, confidence, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                [(*proposal, now()) for proposal in INITIAL_PROPOSALS],
            )
        db.commit()


class PlaylistPatch(BaseModel):
    enabled: bool


class PlaylistCreate(BaseModel):
    name: str
    detail: str = "Categoria personale"


class ProposalPatch(BaseModel):
    status: str | None = None
    destination: str | None = None


SPOTIFY_SCOPES = " ".join([
    "user-read-private", "user-read-email", "user-library-read",
    "playlist-read-private", "playlist-read-collaborative",
    "playlist-modify-private", "playlist-modify-public",
])
SPOTIFY_CLIENT_ID = os.getenv("SPOTIFY_CLIENT_ID", "")
SPOTIFY_REDIRECT_URI = os.getenv("SPOTIFY_REDIRECT_URI", "")

app = FastAPI(title="Spotify Curator", version="0.3.0")
app.add_middleware(SessionMiddleware, secret_key=os.getenv("APP_SESSION_SECRET", secrets.token_urlsafe(32)), https_only=False, same_site="lax")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup() -> None:
    initialize()


@app.get("/api/health")
def health(request: FastAPIRequest) -> dict:
    return {"status": "ok", "storage": str(DB_PATH), "spotify": "configured" if spotify_ready(request) else "not_configured"}


def spotify_redirect_uri(request: FastAPIRequest | None = None) -> str:
    """Prefer an explicit production setting; derive the paired HTTPS callback in Mac dev."""
    if SPOTIFY_REDIRECT_URI:
        return SPOTIFY_REDIRECT_URI
    if not request:
        return ""
    host = request.headers.get("host", "").split(":", 1)[0]
    if host.endswith(".ts.net"):
        return f"https://{host}:8443/auth/callback"
    return ""


def spotify_ready(request: FastAPIRequest | None = None) -> bool:
    return bool(SPOTIFY_CLIENT_ID and spotify_redirect_uri(request))


def spotify_request(url: str, token: str | None = None, form: dict | None = None, json_body: dict | None = None) -> dict:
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
        with urlopen(Request(url, data=body, headers=headers), timeout=15) as response:
            return json.loads(response.read())
    except HTTPError as error:
        if error.code == 401:
            raise HTTPException(401, "Sessione Spotify scaduta: accedi di nuovo") from error
        if error.code == 429:
            raise HTTPException(429, "Spotify sta limitando il sync: riprova tra poco") from error
        raise HTTPException(502, f"Spotify ha risposto {error.code}") from error
    except Exception as error:
        raise HTTPException(502, "Spotify non ha completato la richiesta") from error


def active_spotify_user(request: FastAPIRequest) -> sqlite3.Row:
    spotify_id = request.session.get("spotify_id")
    if not spotify_id:
        raise HTTPException(401, "Accedi con Spotify prima del sync")
    with closing(connection()) as db:
        user = db.execute("SELECT * FROM spotify_users WHERE spotify_id = ?", (spotify_id,)).fetchone()
    if not user:
        raise HTTPException(401, "Profilo Spotify non trovato")
    return user


def user_token(user: sqlite3.Row) -> str:
    expires_at = datetime.fromisoformat(user["expires_at"])
    if expires_at > datetime.now(timezone.utc).replace(microsecond=0):
        return user["access_token"]
    if not user["refresh_token"] or not SPOTIFY_CLIENT_ID:
        raise HTTPException(401, "Token Spotify scaduto: accedi di nuovo")
    refreshed = spotify_request("https://accounts.spotify.com/api/token", form={"grant_type": "refresh_token", "refresh_token": user["refresh_token"], "client_id": SPOTIFY_CLIENT_ID})
    next_expiry = datetime.fromtimestamp(datetime.now().timestamp() + refreshed.get("expires_in", 3600), timezone.utc).isoformat()
    with closing(connection()) as db:
        db.execute("UPDATE spotify_users SET access_token=?, refresh_token=?, expires_at=?, updated_at=? WHERE spotify_id=?", (refreshed["access_token"], refreshed.get("refresh_token", user["refresh_token"]), next_expiry, now(), user["spotify_id"]))
        db.commit()
    return refreshed["access_token"]


def spotify_pages(path: str, token: str):
    offset = 0
    while True:
        page = spotify_request(f"https://api.spotify.com/v1{path}?limit=50&offset={offset}", token=token)
        items = page.get("items", [])
        yield from items
        if not page.get("next") or not items:
            return
        offset += len(items)


def upsert_track(db: sqlite3.Connection, spotify_user_id: str, track: dict, added_at: str | None, sync_id: str) -> str | None:
    if not track or not track.get("id"):
        return None
    album = track.get("album") or {}
    image = next((entry.get("url") for entry in album.get("images", []) if entry.get("url")), None)
    artists = ", ".join(artist.get("name", "") for artist in track.get("artists", []))
    db.execute("""INSERT INTO spotify_tracks(spotify_user_id, spotify_track_id, name, artists, album_name, artwork_url, uri, duration_ms, added_at, last_seen_sync)
      VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
      ON CONFLICT(spotify_user_id, spotify_track_id) DO UPDATE SET name=excluded.name, artists=excluded.artists, album_name=excluded.album_name, artwork_url=excluded.artwork_url, uri=excluded.uri, duration_ms=excluded.duration_ms, added_at=COALESCE(excluded.added_at, spotify_tracks.added_at), last_seen_sync=excluded.last_seen_sync""", (spotify_user_id, track["id"], track.get("name") or "Senza titolo", artists, album.get("name"), image, track.get("uri"), track.get("duration_ms"), added_at, sync_id))
    return track["id"]


def add_synced_proposal(db: sqlite3.Connection, spotify_user_id: str, track: dict, source: str) -> None:
    """Put each real saved track in review exactly once; classification comes later."""
    track_id = track.get("id")
    if not track_id:
        return
    exists = db.execute(
        "SELECT 1 FROM proposals WHERE spotify_user_id=? AND spotify_track_id=? LIMIT 1",
        (spotify_user_id, track_id),
    ).fetchone()
    if exists:
        return
    artists = ", ".join(artist.get("name", "") for artist in track.get("artists", []))
    db.execute(
        """INSERT INTO proposals(title, artist, source, tags, destination, confidence, reason, created_at, spotify_user_id, spotify_track_id)
           VALUES (?, ?, ?, 'da classificare', NULL, 0, 'spotify-sync', ?, ?, ?)""",
        (track.get("name") or "Senza titolo", artists, source, now(), spotify_user_id, track_id),
    )


@app.get("/api/session")
def session(request: FastAPIRequest) -> dict:
    spotify_id = request.session.get("spotify_id")
    with closing(connection()) as db:
        user = db.execute("SELECT spotify_id, display_name, email, image_url, updated_at FROM spotify_users WHERE spotify_id = ?", (spotify_id,)).fetchone() if spotify_id else None
    return {"configured": spotify_ready(request), "user": dict(user) if user else None}


@app.get("/api/profiles")
def profiles(request: FastAPIRequest) -> dict:
    with closing(connection()) as db:
        users = [dict(row) for row in db.execute("SELECT spotify_id, display_name, email, image_url, updated_at FROM spotify_users ORDER BY updated_at DESC")]
    return {"active": request.session.get("spotify_id"), "profiles": users}


@app.post("/api/profiles/{spotify_id}/activate")
def activate_profile(spotify_id: str, request: FastAPIRequest) -> dict:
    with closing(connection()) as db:
        user = db.execute("SELECT 1 FROM spotify_users WHERE spotify_id = ?", (spotify_id,)).fetchone()
    if not user:
        raise HTTPException(404, "Profilo Spotify non trovato")
    request.session["spotify_id"] = spotify_id
    return {"ok": True}


@app.get("/auth/login")
def spotify_login(request: FastAPIRequest):
    redirect_uri = spotify_redirect_uri(request)
    if not SPOTIFY_CLIENT_ID or not redirect_uri:
        raise HTTPException(503, "Configura SPOTIFY_CLIENT_ID e SPOTIFY_REDIRECT_URI")
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    request.session["spotify_oauth_state"] = state
    request.session["spotify_oauth_verifier"] = verifier
    query = urlencode({"client_id": SPOTIFY_CLIENT_ID, "response_type": "code", "redirect_uri": redirect_uri, "scope": SPOTIFY_SCOPES, "state": state, "code_challenge_method": "S256", "code_challenge": challenge, "show_dialog": "true"})
    return RedirectResponse(f"https://accounts.spotify.com/authorize?{query}")


@app.get("/auth/callback")
def spotify_callback(request: FastAPIRequest, code: str | None = None, state: str | None = None, error: str | None = None):
    if error:
        return RedirectResponse("/?spotify_error=access_denied")
    verifier = request.session.pop("spotify_oauth_verifier", None)
    if not code or not verifier or not state or state != request.session.pop("spotify_oauth_state", None):
        raise HTTPException(400, "Stato OAuth non valido")
    redirect_uri = spotify_redirect_uri(request)
    if not redirect_uri:
        raise HTTPException(503, "Redirect URI Spotify non configurata")
    token = spotify_request("https://accounts.spotify.com/api/token", form={"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri, "client_id": SPOTIFY_CLIENT_ID, "code_verifier": verifier})
    profile = spotify_request("https://api.spotify.com/v1/me", token=token["access_token"])
    image = next((item.get("url") for item in profile.get("images", []) if item.get("url")), None)
    expires_at = datetime.fromtimestamp(datetime.now().timestamp() + token.get("expires_in", 3600), timezone.utc).isoformat()
    with closing(connection()) as db:
        db.execute("""INSERT INTO spotify_users(spotify_id, display_name, email, image_url, access_token, refresh_token, expires_at, scopes, updated_at)
          VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
          ON CONFLICT(spotify_id) DO UPDATE SET display_name=excluded.display_name, email=excluded.email, image_url=excluded.image_url, access_token=excluded.access_token, refresh_token=COALESCE(excluded.refresh_token, spotify_users.refresh_token), expires_at=excluded.expires_at, scopes=excluded.scopes, updated_at=excluded.updated_at""", (profile["id"], profile.get("display_name") or profile["id"], profile.get("email"), image, token["access_token"], token.get("refresh_token"), expires_at, token.get("scope", ""), now()))
        db.commit()
    request.session["spotify_id"] = profile["id"]
    return RedirectResponse("/")


@app.post("/auth/logout")
def spotify_logout(request: FastAPIRequest) -> dict:
    request.session.clear()
    return {"ok": True}


@app.get("/api/bootstrap")
def bootstrap(request: FastAPIRequest) -> dict:
    spotify_id = request.session.get("spotify_id")
    with closing(connection()) as db:
        playlists = [dict(row) for row in db.execute("SELECT id, name, enabled, detail FROM playlists ORDER BY id")]
        if spotify_id:
            proposals = [dict(row) for row in db.execute("SELECT * FROM proposals WHERE spotify_user_id=? ORDER BY created_at DESC", (spotify_id,))]
        else:
            proposals = [dict(row) for row in db.execute("SELECT * FROM proposals WHERE reason='seed' ORDER BY id")]
        return {"playlists": playlists, "proposals": proposals, "mode": "spotify" if spotify_id else "demo"}


@app.get("/api/inventory")
def inventory(request: FastAPIRequest) -> dict:
    user = active_spotify_user(request)
    with closing(connection()) as db:
        latest = db.execute("SELECT * FROM sync_runs WHERE spotify_user_id = ? ORDER BY started_at DESC LIMIT 1", (user["spotify_id"],)).fetchone()
        return {
            "last_sync": dict(latest) if latest else None,
            "saved_tracks": db.execute("SELECT COUNT(*) FROM spotify_tracks WHERE spotify_user_id = ?", (user["spotify_id"],)).fetchone()[0],
            "playlists": db.execute("SELECT COUNT(*) FROM spotify_playlists WHERE spotify_user_id = ?", (user["spotify_id"],)).fetchone()[0],
        }


@app.post("/api/sync")
def sync_spotify(request: FastAPIRequest) -> dict:
    """Mirror manuale e read-only di libreria e playlist dell'utente attivo."""
    user = active_spotify_user(request)
    token = user_token(user)
    sync_id = uuid.uuid4().hex
    stats = {"saved_tracks": 0, "playlists": 0, "playlist_items": 0, "review_candidates": 0}
    with closing(connection()) as db:
        db.execute("INSERT INTO sync_runs(id, spotify_user_id, started_at, status) VALUES (?, ?, ?, 'running')", (sync_id, user["spotify_id"], now()))
        db.commit()
    try:
        with closing(connection()) as db:
            for entry in spotify_pages("/me/tracks", token):
                track = entry.get("item") or entry.get("track")
                if upsert_track(db, user["spotify_id"], track, entry.get("added_at"), sync_id):
                    stats["saved_tracks"] += 1
                    before = db.total_changes
                    add_synced_proposal(db, user["spotify_id"], track or {}, "Libreria Spotify")
                    if db.total_changes > before:
                        stats["review_candidates"] += 1
            for playlist in spotify_pages("/me/playlists", token):
                playlist_id = playlist.get("id")
                if not playlist_id:
                    continue
                snapshot = playlist.get("snapshot_id")
                previous = db.execute("SELECT snapshot_id FROM spotify_playlists WHERE spotify_user_id = ? AND spotify_playlist_id = ?", (user["spotify_id"], playlist_id)).fetchone()
                db.execute("""INSERT INTO spotify_playlists(spotify_user_id, spotify_playlist_id, name, owner_name, snapshot_id, item_total, last_seen_sync)
                  VALUES (?, ?, ?, ?, ?, ?, ?)
                  ON CONFLICT(spotify_user_id, spotify_playlist_id) DO UPDATE SET name=excluded.name, owner_name=excluded.owner_name, snapshot_id=excluded.snapshot_id, item_total=excluded.item_total, last_seen_sync=excluded.last_seen_sync""", (user["spotify_id"], playlist_id, playlist.get("name") or "Senza nome", (playlist.get("owner") or {}).get("display_name"), snapshot, (playlist.get("items") or {}).get("total", 0), sync_id))
                stats["playlists"] += 1
                if previous and previous["snapshot_id"] == snapshot:
                    continue
                position = 0
                for entry in spotify_pages(f"/playlists/{playlist_id}/items", token):
                    track = entry.get("item") or entry.get("track")
                    track_id = upsert_track(db, user["spotify_id"], track, entry.get("added_at"), sync_id)
                    db.execute("""INSERT INTO spotify_playlist_items(spotify_user_id, spotify_playlist_id, position, spotify_track_id, added_at, last_seen_sync)
                      VALUES (?, ?, ?, ?, ?, ?)
                      ON CONFLICT(spotify_user_id, spotify_playlist_id, position) DO UPDATE SET spotify_track_id=excluded.spotify_track_id, added_at=excluded.added_at, last_seen_sync=excluded.last_seen_sync""", (user["spotify_id"], playlist_id, position, track_id, entry.get("added_at"), sync_id))
                    position += 1
                    stats["playlist_items"] += 1
            db.execute("UPDATE sync_runs SET completed_at=?, status='completed', saved_tracks=?, playlists=?, playlist_items=? WHERE id=?", (now(), stats["saved_tracks"], stats["playlists"], stats["playlist_items"], sync_id))
            db.commit()
    except HTTPException as error:
        with closing(connection()) as db:
            db.execute("UPDATE sync_runs SET completed_at=?, status='failed', error=? WHERE id=?", (now(), error.detail, sync_id))
            db.commit()
        raise
    return {"sync_id": sync_id, **stats}


@app.patch("/api/playlists/{playlist_id}")
def patch_playlist(playlist_id: int, body: PlaylistPatch) -> dict:
    with closing(connection()) as db:
        result = db.execute("UPDATE playlists SET enabled = ? WHERE id = ?", (body.enabled, playlist_id))
        db.commit()
    if not result.rowcount:
        raise HTTPException(404, "Playlist non trovata")
    return {"ok": True}


@app.post("/api/playlists")
def create_playlist(body: PlaylistCreate) -> dict:
    name = body.name.strip()
    if not name:
        raise HTTPException(422, "Il nome della categoria è obbligatorio")
    with closing(connection()) as db:
        try:
            cursor = db.execute(
                "INSERT INTO playlists(name, enabled, detail, created_at) VALUES (?, 1, ?, ?)",
                (name, body.detail.strip() or "Categoria personale", now()),
            )
            db.commit()
        except sqlite3.IntegrityError as error:
            raise HTTPException(409, "Questa categoria esiste già") from error
    return {"id": cursor.lastrowid, "name": name}


@app.patch("/api/proposals/{proposal_id}")
def patch_proposal(proposal_id: int, body: ProposalPatch) -> dict:
    if body.status and body.status not in {"pending", "approved", "rejected"}:
        raise HTTPException(422, "Stato non valido")
    with closing(connection()) as db:
        existing = db.execute("SELECT id FROM proposals WHERE id = ?", (proposal_id,)).fetchone()
        if not existing:
            raise HTTPException(404, "Proposta non trovata")
        if body.status is not None:
            db.execute("UPDATE proposals SET status = ? WHERE id = ?", (body.status, proposal_id))
        if body.destination is not None:
            db.execute("UPDATE proposals SET destination = ? WHERE id = ?", (body.destination or None, proposal_id))
        db.commit()
    return {"ok": True}


def destination_playlist_id(db: sqlite3.Connection, user: sqlite3.Row, token: str, name: str) -> str:
    existing = db.execute(
        "SELECT spotify_playlist_id FROM spotify_playlists WHERE spotify_user_id=? AND name=? ORDER BY last_seen_sync DESC LIMIT 1",
        (user["spotify_id"], name),
    ).fetchone()
    if existing:
        return existing["spotify_playlist_id"]
    created = spotify_request(
        "https://api.spotify.com/v1/me/playlists",
        token=token,
        json_body={"name": name, "public": False, "description": "Gestita da Spotify Curator"},
    )
    playlist_id = created.get("id")
    if not playlist_id:
        raise HTTPException(502, "Spotify non ha restituito la playlist creata")
    db.execute(
        """INSERT INTO spotify_playlists(spotify_user_id, spotify_playlist_id, name, owner_name, snapshot_id, item_total, last_seen_sync)
           VALUES (?, ?, ?, ?, ?, 0, ?)""",
        (user["spotify_id"], playlist_id, created.get("name") or name, user["display_name"], created.get("snapshot_id"), now()),
    )
    return playlist_id


@app.post("/api/proposals/apply")
def apply_proposals(request: FastAPIRequest) -> dict:
    """Append approved, Spotify-backed tracks; never replaces or removes remote items."""
    user = active_spotify_user(request)
    token = user_token(user)
    with closing(connection()) as db:
        rows = db.execute(
            """SELECT * FROM proposals WHERE spotify_user_id=? AND status='approved'
               AND applied_at IS NULL AND spotify_track_id IS NOT NULL AND destination IS NOT NULL""",
            (user["spotify_id"],),
        ).fetchall()
        by_destination: dict[str, list[sqlite3.Row]] = {}
        for row in rows:
            by_destination.setdefault(row["destination"], []).append(row)
        applied = 0
        for destination, candidates in by_destination.items():
            playlist_id = destination_playlist_id(db, user, token, destination)
            uris = [f"spotify:track:{candidate['spotify_track_id']}" for candidate in candidates]
            for start in range(0, len(uris), 100):
                spotify_request(
                    f"https://api.spotify.com/v1/playlists/{playlist_id}/items",
                    token=token,
                    json_body={"uris": uris[start:start + 100]},
                )
            db.executemany("UPDATE proposals SET applied_at=? WHERE id=?", [(now(), candidate["id"]) for candidate in candidates])
            applied += len(candidates)
        db.commit()
    return {"applied": applied, "mode": "spotify-append", "destinations": len(by_destination)}


def classify_audio(filename: str, duration: float | None) -> tuple[str, int]:
    name = filename.lower()
    if any(word in name for word in ("club", "house", "groove", "bass")):
        return "groove club", 78
    if any(word in name for word in ("sunset", "golden", "ambient", "dream")):
        return "golden hour", 76
    if any(word in name for word in ("slow", "emotive", "night", "vocal")):
        return "slow burn", 74
    if duration and duration > 300:
        return "mākę mɜ fēəl", 62
    return "mainstage 2.0", 58


@app.post("/api/audio")
async def upload_audio(file: UploadFile = File(...)) -> dict:
    suffix = Path(file.filename or "audio").suffix.lower()
    if suffix not in {".wav", ".mp3", ".flac", ".m4a", ".ogg"}:
        raise HTTPException(415, "Formato audio non supportato")
    stored_name = f"{uuid.uuid4().hex}{suffix}"
    destination = AUDIO_DIR / stored_name
    with destination.open("wb") as target:
        shutil.copyfileobj(file.file, target)
    duration = None
    if suffix == ".wav":
        try:
            with wave.open(str(destination), "rb") as audio:
                duration = audio.getnframes() / audio.getframerate()
        except wave.Error:
            pass
    classification, confidence = classify_audio(file.filename or "audio", duration)
    with closing(connection()) as db:
        cursor = db.execute(
            """INSERT INTO audio_assets(filename, stored_path, duration_seconds, classification, confidence, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (file.filename or stored_name, str(destination), duration, classification, confidence, now()),
        )
        db.execute(
            """INSERT INTO proposals(title, artist, source, tags, destination, confidence, reason, created_at)
               VALUES (?, ?, 'File audio locale', ?, ?, ?, 'audio-fixture', ?)""",
            (Path(file.filename or stored_name).stem, "File locale", f"audio,{classification}", classification, confidence, now()),
        )
        db.commit()
    return {"id": cursor.lastrowid, "classification": classification, "confidence": confidence, "duration_seconds": duration}


if STATIC_DIR.exists():
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="web")
