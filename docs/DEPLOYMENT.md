# Deploy privato

## Sviluppo Mac

Backend e Vite restano rispettivamente su `127.0.0.1:8000` e
`127.0.0.1:5173`. Tailscale Serve e' l'unico ingresso nella tailnet e pubblica
Curator su HTTP alla porta 8080. L'endpoint attuale e'
`http://lucas-macbook-air.tail234659.ts.net:8080/`.

Il callback OAuth richiede un URL HTTPS registrato nella dashboard Spotify.
Non si usa la porta o il dominio gia' riservato al Funnel: prima di attivare
OAuth va scelto un endpoint HTTPS dedicato (ad esempio un hostname Tailscale
separato o un reverse proxy dell'host) e impostato in `SPOTIFY_REDIRECT_URI`.

## Produzione Debian

L'host Debian deve essere connesso a Tailscale. `npm run docker:up` rileva
l'IPv4 Tailscale e Docker pubblica l'app solo su quell'indirizzo. Il volume
`curator-data` conserva database SQLite e file audio.

## Garanzie

- nessuna porta dell'app viene pubblicata su tutte le interfacce;
- Tailscale Serve non usa Funnel per Curator;
- token OAuth e database non entrano nel repository.
