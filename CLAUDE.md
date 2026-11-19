# Spotify Curator — Guida di Progetto

## Agent skills

### Issue tracker

Issues e PRD sono tracciati su GitHub Issues (`cookkie03/spotify-curator`). Vedi `docs/agents/issue-tracker.md`.

### Triage labels

Vocabolario standard a 5 ruoli (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). Vedi `docs/agents/triage-labels.md`.

### Domain docs

Struttura a contesto singolo con glossario in `CONTEXT.md` e decisioni in `docs/DECISIONS.md`. Vedi `docs/agents/domain.md`.

---

## Architettura e Documentazione Chiave
Prima di apportare modifiche o implementare nuove feature, consulta i seguenti documenti di riferimento:
- `docs/ARCHITECTURE.md`: Topologia complessiva, flusso dati, specifiche delle Pipeline 1, 2 e 3.
- `docs/AUTH.md`: Specifiche di autenticazione Spotify (PKCE, web flow e headless manual flow da `syncer`).
- `docs/AUDIO_MODELS_STUDY.md`: Studio comparativo dei modelli audio (CLAP, Essentia, MERT, PENN) e pipeline effimera zero-storage con `yt-dlp`.
- `docs/SCHEMA.md`: Schema relazionale completo del database SQLite.
- `docs/DECISIONS.md`: Registro delle decisioni architetturali (ADR).
- `docs/ROADMAP.md`: Piano di avanzamento per macro-fasi e vertical slices.

---

## Principi di Sviluppo (Senior Dev Pragmatico)
1. **Zero Storage per File Audio**: Nessun file audio deve essere persistito su disco permanente. I file temporanei risiedono esclusivamente in RAM/tmpfs e vengono distrutti immediatamente dopo l'estrazione delle feature.
2. **Minimalismo e Stdlib**: Preferire la libreria standard e moduli consolidati (FastAPI, SQLite, urllib, numpy). Evitare boilerplate e astrazioni premature.
3. **Audit Trail e Sicurezza delle Mutazioni**: Nessuna mutazione remota su Spotify avviene senza esplicita approvazione o log di riconciliazione.
4. **Tailscale Native**: L'app si lega all'interfaccia Tailscale (`100.x.y.z`), non esponendo mai porte non protette su reti pubbliche.
