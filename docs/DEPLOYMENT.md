# Deploy privato

## Sviluppo Mac

Backend e Vite restano rispettivamente su `127.0.0.1:8000` e
`127.0.0.1:5173`. Tailscale Serve e' l'unico ingresso nella tailnet e pubblica
Curator su HTTP alla porta 8080. L'endpoint attuale e'
`http://lucas-macbook-air.tail234659.ts.net:8080/`.

Per il solo callback OAuth, Spotify richiede HTTPS: Tailscale Serve espone
inoltre, soltanto nella tailnet, `https://lucas-macbook-air.tail234659.ts.net:8443/`.
Registra esattamente `https://lucas-macbook-air.tail234659.ts.net:8443/auth/callback`
nella dashboard Spotify e imposta lo stesso valore in `SPOTIFY_REDIRECT_URI`.
Non e' Funnel e non rende Curator pubblico.

## Produzione Debian

L'host Debian deve essere connesso a Tailscale. `npm run docker:up` rileva
l'IPv4 Tailscale e Docker pubblica l'app solo su quell'indirizzo. Il volume
`curator-data` conserva database SQLite e file audio.

## Garanzie

- nessuna porta dell'app viene pubblicata su tutte le interfacce;
- Tailscale Serve non usa Funnel per Curator;
- token OAuth e database non entrano nel repository.
