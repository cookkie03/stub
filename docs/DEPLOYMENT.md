# Private deployment

Network contract: D006 + D019; audio: D018, D027–D029 in `docs/DECISIONS.md`.
Plan and DoD: `docs/PRODUCTION_PLAN.md`. Go-live verification: `docs/eval/go-live-*.md`.

## Topology (host `debian`, tailnet `your-tailnet`)

```text
iPhone / Mac (tailnet) ──HTTPS──▶ Tailscale Serve svc:stub ──▶ 127.0.0.1:8090 ──▶ container stub :8000
                                  (fallback debian…:8790)                            FastAPI + scheduler + audio worker
                                                                                     volume curator-data → /app/data
```

- The container publishes only on `127.0.0.1:8090`: no `0.0.0.0`, no LAN IP.
- Tailscale Serve exposes `https://stub.your-tailnet.ts.net` (service `svc:stub`), tailnet only, **never Funnel**.
  Fallback without the service: `https://debian.your-tailnet.ts.net:8790`.
- Read-only root filesystem, `/tmp` on a 256 MB tmpfs, `mem_limit` 3 GB, non-root user (uid 10001).
- The `curator-data` volume holds `curator.db`, `session.secret`, `backups/` and the CLAP text-embedding cache. No audio files (D018).

## First install

One command, no configuration file (D040):

```bash
docker compose up -d
```

The first build downloads the audio models (23 MB of Essentia, CLAP 2.35 GB slimmed to 764 MB) into an image
layer, so it takes a while once; later builds reuse it. Then:

1. **Open Stub**: `http://127.0.0.1:8090` on the host, or from the phone through Tailscale Serve:
   `scripts/serve-tailscale.sh` (idempotent; it tries `svc:stub`, and falls back to `https://<host>.<tailnet>.ts.net:8790`
   until the service is approved in the admin console). Funnel is never used.
2. **Spotify app**: the Connect screen walks through it. Create an app at <https://developer.spotify.com/dashboard>
   (Web API), add the redirect URIs the screen shows (copy buttons; the web one follows the address you opened Stub at,
   the manual one is `http://127.0.0.1:8090/auth/callback`), paste the Client ID. It is stored in the database and can be
   changed later under Settings → Account → Spotify app.
3. **Log in with Spotify**. Or, from a terminal: `docker compose exec curator python backend/scripts/auth_cli.py`.
   The first sync starts within 30 minutes (or right away with the Sync button); audio analysis runs in the background.

Log in from the same address you will use, because the OAuth state lives in a host-only cookie.
Optional overrides, all in an optional `.env` (see `.env.example`): `SPOTIFY_CLIENT_ID` (pins it, the UI then can't change it),
`CURATOR_PUBLIC_URL` or `SPOTIFY_REDIRECT_URI`, `CURATOR_ALLOWED_HOSTS` (default `*.ts.net,localhost,127.0.0.1`),
`CURATOR_AUDIO_BUILD=0` for a light image without audio analysis or snippets.

## Operations

| What | Command |
|---|---|
| Status | `curl -s http://127.0.0.1:8090/api/health` (db, schema, token, last sync, audio queue, scheduler) |
| Logs (JSON on stdout) | `docker compose logs -f curator` |
| Update | `git pull && docker compose up -d --build` (migrations run automatically at startup) |
| Manual backup | `docker compose exec curator python -c "from backend.app import backup; from backend.app.config import load_settings as l; s=l(); print(backup.backup(s.db_path, s.backup_dir))"` |
| Restore | stop the container, then `backup.restore(<file>, s.db_path)`: it runs `integrity_check` before swapping |
| Spotify samples (M2) | `docker compose exec curator python backend/scripts/sample_payloads.py` → copy `docs/samples/spotify/` |
| Matching evaluation on real data | `docker compose exec curator python backend/scripts/eval_matching.py --db /app/data/curator.db --out /app/data/eval` |

Automatic backup every day at 04:00 into `data/backups/`, keeping the latest 3.

For each release, update the release ID, date and user-facing notes in `src/ReleaseBanner.jsx`. Stub displays
the new changelog in the app until the user dismisses that release in their browser.

## Security

- CSRF: requests that change data need the `X-Curator-CSRF: 1` header (the UI always sends it).
- Session cookie `HttpOnly`, `SameSite=Lax`, `Secure` when the public URL is HTTPS.
- `TrustedHostMiddleware`: only the tailnet names and loopback (`CURATOR_ALLOWED_HOSTS`).
- OAuth tokens only in SQLite (a `0600` file), never in logs. The `syncer` token is never reused (D020).
- `/mcp` (agents, D060, `docs/MCP.md`): closed until a bearer token is created; it is exempt from the CSRF header and never reads the cookie.
- Writes to Spotify only through the apply of approved proposals (D004/D026); an agent must confirm the exact plan it previewed, logged in `sync_conflicts_log`.

## Development

```bash
uv venv .venv -p 3.12 && uv pip install --python .venv/bin/python -r backend/requirements-dev.txt
npm ci && npm run typecheck && npm run build
.venv/bin/python -m pytest --cov              # backend, in-process Spotify fake
npx playwright test                           # e2e against the fake (backend/scripts/e2e_server.py)
# real audio pipeline (optional): separate venv
uv venv .venv-audio -p 3.12 && uv pip install --python .venv-audio/bin/python \
  -r backend/requirements-dev.txt -r backend/requirements-audio.txt --extra-index-url https://download.pytorch.org/whl/cpu
```

Backend and Vite run on loopback (`127.0.0.1:8000`, `127.0.0.1:5173`). Tests use the Spotify fake:
no real writes during development.
