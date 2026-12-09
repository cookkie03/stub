# Deploy privato

Contratto di rete: D006 + D019; audio: D018, D027–D029 in `docs/DECISIONS.md`.
Piano e DoD: `docs/PRODUCTION_PLAN.md`. Verifica del go-live: `docs/eval/go-live-*.md`.

## Topologia (host `debian`, tailnet `your-tailnet`)

```text
iPhone / Mac (tailnet) ──HTTPS──▶ Tailscale Serve svc:curator ──▶ 127.0.0.1:8090 ──▶ container spotify-curator :8000
                                  (fallback debian…:8790)                            FastAPI + scheduler + worker audio
                                                                                     volume curator-data → /app/data
```

- Il container pubblica solo su `127.0.0.1:8090`: niente `0.0.0.0`, niente IP LAN.
- Tailscale Serve espone `https://curator.your-tailnet.ts.net` (servizio `svc:curator`), solo tailnet, **mai Funnel**.
  Fallback senza servizio: `https://debian.your-tailnet.ts.net:8790`.
- Root filesystem read-only, `/tmp` in tmpfs da 256 MB, `mem_limit` 3 GB, utente non root (uid 10001).
- Il volume `curator-data` contiene `curator.db`, `session.secret`, `backups/` e la cache degli embedding di testo CLAP. Nessun file audio (D018).

## Prima installazione

1. **Modelli** (una volta: 23 MB Essentia + CLAP, 2,35 GB scaricati e ridotti a 764 MB):
   ```bash
   CURATOR_MODELS_DIR=.models PYTHON=.venv-audio/bin/python backend/scripts/fetch_models.sh
   ```
   Lo slimming usa torch: serve un venv con `backend/requirements-audio.txt` (vedi Sviluppo).
2. **App Spotify (H1)**: su <https://developer.spotify.com/dashboard> crea un'app (Web API) con le Redirect URI
   `https://curator.your-tailnet.ts.net/auth/callback` e `http://127.0.0.1:8090/auth/callback`.
   Copia `.env.example` in `.env` e inserisci `SPOTIFY_CLIENT_ID`.
3. **Build e avvio**:
   ```bash
   docker compose up -d --build
   docker inspect --format '{{.State.Health.Status}}' spotify-curator   # healthy dopo ~40 s
   ```
4. **Tailscale Serve**: `scripts/serve-tailscale.sh` (idempotente). Prova `svc:curator`; se il servizio non è ancora
   approvato nella console admin (H3) usa il fallback `:8790`. Controlla sempre che Funnel non includa Curator.
   Senza H3 il servizio non ha VIP né DNS (D030): per il login web imposta `CURATOR_PUBLIC_URL=https://debian.your-tailnet.ts.net:8790`
   e registra `https://debian.your-tailnet.ts.net:8790/auth/callback` nella dashboard, oppure usa `auth_cli.py`.
   Nota: l'host stesso non risolve i nomi dei propri servizi; verifica `svc:curator` da un altro dispositivo della tailnet.
5. **Consenso OAuth (H2)**: apri l'URL pubblico e premi "Accedi con Spotify". In alternativa, dal terminale:
   ```bash
   docker compose exec curator python backend/scripts/auth_cli.py
   ```
   Il primo sync parte entro 30 minuti (o subito con il pulsante Sync); l'analisi audio procede in background.

## Operazioni

| Cosa | Comando |
|---|---|
| Stato | `curl -s http://127.0.0.1:8090/api/health` (db, schema, token, ultimo sync, coda audio, scheduler) |
| Log (JSON su stdout) | `docker compose logs -f curator` |
| Aggiornare | `git pull && docker compose up -d --build` (migrazioni automatiche all'avvio) |
| Backup manuale | `docker compose exec curator python -c "from backend.app import backup; from backend.app.config import load_settings as l; s=l(); print(backup.backup(s.db_path, s.backup_dir))"` |
| Restore | fermare il container, poi `backup.restore(<file>, s.db_path)`: verifica `integrity_check` prima di sostituire |
| Campioni Spotify (M2) | `docker compose exec curator python backend/scripts/sample_payloads.py` → copiare `docs/samples/spotify/` |
| Valutazione matching su dati reali | `docker compose exec curator python backend/scripts/eval_matching.py --db /app/data/curator.db --out /app/data/eval` |

Backup automatico ogni giorno alle 04:00 in `data/backups/`, rotazione 7.

## Sicurezza

- CSRF: le richieste che modificano dati richiedono l'header `X-Curator-CSRF: 1` (la UI lo invia sempre).
- Cookie di sessione `HttpOnly`, `SameSite=Lax`, `Secure` quando l'URL pubblico è HTTPS.
- `TrustedHostMiddleware`: solo i nomi tailnet e il loopback (`CURATOR_ALLOWED_HOSTS`).
- Token OAuth solo in SQLite (file `0600`), mai nei log. Il token di `syncer` non va mai riusato (D020).
- Scritture su Spotify solo con l'apply di proposte approvate in UI (D004/D026), con log in `sync_conflicts_log`.

## Sviluppo

```bash
uv venv .venv -p 3.12 && uv pip install --python .venv/bin/python -r backend/requirements-dev.txt
npm ci && npm run build
.venv/bin/python -m pytest --cov              # backend, fake Spotify in-process
npx playwright test                           # e2e sul fake (backend/scripts/e2e_server.py)
# pipeline audio reale (opzionale): venv separato
uv venv .venv-audio -p 3.12 && uv pip install --python .venv-audio/bin/python \
  -r backend/requirements-dev.txt -r backend/requirements-audio.txt --extra-index-url https://download.pytorch.org/whl/cpu
```

Backend e Vite girano su loopback (`127.0.0.1:8000`, `127.0.0.1:5173`). Le API Spotify nei test usano il fake:
nessuna scrittura reale durante lo sviluppo.
