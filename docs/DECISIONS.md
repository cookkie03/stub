# Decisioni iniziali

## D001 — Il playlist manager viene prima del Composer

Il generatore estemporaneo di playlist e fuori dal primo rilascio. Il valore
principale e tenere ordinata una libreria musicale che cresce nel tempo.

## D002 — Tassonomia libera, con preset modificabili

Le categorie iniziali sono suggerimenti. L'utente puo creare, rinominare,
abilitare e disabilitare tag e playlist-destinazione tramite interfaccia.

## D003 — Python `spotipy`, non runtime Hermes

L'app usa un client Python proprio e conserva autonomamente le credenziali
OAuth. Questo evita di legare il prodotto alla vita operativa di Hermes.

## D004 — Revisione prima della scrittura su Spotify

La classificazione genera proposte. Il servizio che modifica Spotify riceve
solo proposte esplicitamente approvate, con audit trail locale.

## D005 — Audio come estensione separata

Il nucleo usa dati Spotify e preferenze dell'utente. Qualunque classificazione
da audio locale sara opzionale e lavorera esclusivamente su file legittimamente
forniti dall'utente, senza acquisizione automatica da servizi di streaming.

## D006 — Accesso privato su Tailscale

In sviluppo l'app gira nativamente sul Mac con npm e Python; in produzione
gira in Docker su Debian. Entrambi i percorsi sono accessibili soltanto dalla
tailnet: sviluppo via Tailscale Serve HTTPS, produzione con bind Docker al solo
IPv4 Tailscale dell'host. Nessuna esposizione su LAN o Internet pubblico.

## D007 — Identita' tramite Spotify OAuth

Non esistono username o password dell'app. Ogni profilo locale corrisponde a
un account Spotify che ha completato OAuth PKCE. Il database locale conserva
il profilo e i token necessari al refresh; la sessione seleziona il profilo
attivo. Il Client ID può essere riusato da Hermes; un Client Secret non serve.

## D008 — Documentazione interna prima degli issue

Fino a quando il nucleo personale non e' funzionante, roadmap, decisioni e
stato vengono mantenuti in `docs/` nel repository. GitHub Issues resta
un'opzione futura, non il sistema operativo del lavoro corrente.
