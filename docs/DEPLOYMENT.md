# Deploy privato

Contratto di rete: D006 + D019 in `docs/DECISIONS.md`. Dettagli operativi e DoD:
`docs/PRODUCTION_PLAN.md`.

## Produzione (host `debian`, tailnet `your-tailnet`)

- Il container pubblica solo su `127.0.0.1:8090`.
- Tailscale Serve espone `https://curator.your-tailnet.ts.net` (`svc:curator`),
  solo tailnet, mai Funnel. Fallback: `https://debian.your-tailnet.ts.net:8790`.
- Il volume `curator-data` contiene `curator.db` e i backup. Nessun file audio (D018).

## OAuth Spotify

Redirect URI da registrare nella Spotify Developer Dashboard:

- `https://curator.your-tailnet.ts.net/auth/callback` (flusso web);
- `http://127.0.0.1:8090/auth/callback` (flusso manuale/headless: Spotify accetta
  HTTP solo su loopback `127.0.0.1`, non su `localhost` in HTTPS).

## Sviluppo

Backend e Vite su loopback (`127.0.0.1:8000`, `127.0.0.1:5173`). Le API Spotify
nei test usano il fake in-process: nessuna scrittura reale durante lo sviluppo.

## Garanzie

- nessuna porta dell'app su `0.0.0.0` o sull'IP LAN;
- Tailscale Serve senza Funnel per Curator;
- token OAuth, `.env` e database fuori dal repository.
