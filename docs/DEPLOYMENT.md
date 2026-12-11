# Private deployment

Network contract: D006 + D019; audio: D018, D027–D029 in `docs/DECISIONS.md`.
Plan and DoD: `docs/PRODUCTION_PLAN.md`. Go-live verification: `docs/eval/go-live-*.md`.

## Topology (host `debian`, tailnet `your-tailnet`)

```text
iPhone / Mac (tailnet) ──HTTPS──▶ Tailscale Serve svc:curator ──▶ 127.0.0.1:8090 ──▶ container spotify-curator :8000
                                  (fallback debian…:8790)                            FastAPI + scheduler + audio worker
                                                                                     volume curator-data → /app/data
```

- The container publishes only on `127.0.0.1:8090`: no `0.0.0.0`, no LAN IP.
- Tailscale Serve exposes `https://curator.your-tailnet.ts.net` (service `svc:curator`), tailnet only, **never Funnel**.
  Fallback without the service: `https://debian.your-tailnet.ts.net:8790`.
- Read-only root filesystem, `/tmp` on a 256 MB tmpfs, `mem_limit` 3 GB, non-root user (uid 10001).
- The `curator-data` volume holds `curator.db`, `session.secret`, `backups/` and the CLAP text-embedding cache. No audio files (D018).

## First install

1. **Models** (once: 23 MB of Essentia + CLAP, 2.35 GB downloaded and slimmed to 764 MB):
   ```bash
   CURATOR_MODELS_DIR=.models PYTHON=.venv-audio/bin/python backend/scripts/fetch_models.sh
   ```
   Slimming uses torch: it needs a venv with `backend/requirements-audio.txt` (see Development).
2. **Spotify app (H1)**: at <https://developer.spotify.com/dashboard> create an app (Web API) with the Redirect URIs
   `https://curator.your-tailnet.ts.net/auth/callback` and `http://127.0.0.1:8090/auth/callback`.
   Copy `.env.example` to `.env` and fill in `SPOTIFY_CLIENT_ID`.
3. **Build and start**:
   ```bash
   docker compose up -d --build
   docker inspect --format '{{.State.Health.Status}}' spotify-curator   # healthy after ~40 s
   ```
4. **Tailscale Serve**: `scripts/serve-tailscale.sh` (idempotent). It tries `svc:curator`; if the service isn't approved
   yet in the admin console (H3) it uses the `:8790` fallback. Always check that Funnel doesn't include Curator.
   Without H3 the service has no VIP or DNS (D030): for the web login set `CURATOR_PUBLIC_URL=https://debian.your-tailnet.ts.net:8790`
   and register `https://debian.your-tailnet.ts.net:8790/auth/callback` in the dashboard, or use `auth_cli.py`.
   Note: the host itself doesn't resolve the names of its own services; check `svc:curator` from another tailnet device.
5. **OAuth consent (H2)**: open the public URL and press "Log in with Spotify". Or, from a terminal:
   ```bash
   docker compose exec curator python backend/scripts/auth_cli.py
   ```
   The first sync starts within 30 minutes (or right away with the Sync button); audio analysis runs in the background.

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

Automatic backup every day at 04:00 into `data/backups/`, keeping 7.

## Security

- CSRF: requests that change data need the `X-Curator-CSRF: 1` header (the UI always sends it).
- Session cookie `HttpOnly`, `SameSite=Lax`, `Secure` when the public URL is HTTPS.
- `TrustedHostMiddleware`: only the tailnet names and loopback (`CURATOR_ALLOWED_HOSTS`).
- OAuth tokens only in SQLite (a `0600` file), never in logs. The `syncer` token is never reused (D020).
- Writes to Spotify only through the apply of proposals approved in the UI (D004/D026), logged in `sync_conflicts_log`.

## Development

```bash
uv venv .venv -p 3.12 && uv pip install --python .venv/bin/python -r backend/requirements-dev.txt
npm ci && npm run build
.venv/bin/python -m pytest --cov              # backend, in-process Spotify fake
npx playwright test                           # e2e against the fake (backend/scripts/e2e_server.py)
# real audio pipeline (optional): separate venv
uv venv .venv-audio -p 3.12 && uv pip install --python .venv-audio/bin/python \
  -r backend/requirements-dev.txt -r backend/requirements-audio.txt --extra-index-url https://download.pytorch.org/whl/cpu
```

Backend and Vite run on loopback (`127.0.0.1:8000`, `127.0.0.1:5173`). Tests use the Spotify fake:
no real writes during development.
