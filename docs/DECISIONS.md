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

## D006 — Deploy rimandato

L'MVP va eseguito localmente o su infrastruttura privata. Un provider di deploy
si sceglie solo quando l'app ha un backend stabile, OAuth robusto e una chiara
esigenza di accesso remoto.
