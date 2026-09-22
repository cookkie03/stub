# Roadmap interna

## In corso — accesso e inventario Spotify

- [x] Sessioni locali e schema per profili Spotify OAuth.
- [ ] Registrare nella Spotify Developer Dashboard una Redirect URI HTTPS per
  il callback remoto; l'app usa PKCE e non richiede Client Secret.
- [ ] Login Spotify reale e persistenza del profilo attivo.
- [ ] Sync manuale: playlist, Brani piaciuti e relative tracce.
- [ ] Snapshot/cursori per mostrare cosa e' cambiato dall'ultimo sync.

## Successivo — curation personale

- [ ] Gestione libera di playlist-destinazione e tag dall'interfaccia.
- [ ] Proposte basate su metadati Spotify e feedback.
- [ ] Scrittura esplicita delle sole proposte approvate.

## Estensione separata — audio locale

- [ ] Valutare modelli di classificazione su una collezione locale autorizzata.
- [ ] Sostituire l'euristica demo con il modello scelto.
