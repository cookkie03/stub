# Deploy privato

## Sviluppo Mac

Il backend resta su `127.0.0.1:8000`; Vite e' pubblicato nella tailnet da
Tailscale Serve con HTTPS. L'endpoint attuale e'
`https://lucas-macbook-air.tail234659.ts.net:8443/`.

## Produzione Debian

L'host Debian deve essere connesso a Tailscale. `npm run docker:up` rileva
l'IPv4 Tailscale e Docker pubblica l'app solo su quell'indirizzo. Il volume
`curator-data` conserva database SQLite e file audio.

## Garanzie

- nessuna porta dell'app viene pubblicata su tutte le interfacce;
- Tailscale Serve non usa Funnel per Curator;
- token OAuth e database non entrano nel repository.
