# Spotify Curator — Project Guide

## Agent skills

### Issue tracker

Issues and PRDs are tracked in GitHub Issues (`cookkie03/spotify-curator`). See `docs/agents/issue-tracker.md`.

### Triage labels

Standard five-role vocabulary (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout, with the glossary in `CONTEXT.md` and decisions in `docs/DECISIONS.md`. See `docs/agents/domain.md`.

---

## Architecture and Key Documents
Before changing anything or building a new feature, read the reference documents:
- `docs/ARCHITECTURE.md`: overall topology, data flow, specs for Pipelines 1, 2 and 3.
- `docs/AUTH.md`: Spotify authentication (PKCE, web flow and the headless manual flow from `syncer`).
- `docs/AUDIO_MODELS_STUDY.md`: comparative study of the audio models (CLAP, Essentia, MERT, PENN) and the ephemeral zero-storage pipeline with `yt-dlp`.
- `docs/SCHEMA.md`: full relational schema of the SQLite database.
- `docs/DECISIONS.md`: architecture decision record (ADR).
- `docs/ROADMAP.md`: plan by macro-phase and vertical slice.
- `docs/REBRAND_PLAN.md`: the remaining slices of the "Stub" rebrand, with gates and done criteria.
- `PRODUCT.md` and `DESIGN.md`: product brief and the "Cloakroom" design system for the UI.

---

## Development Principles (Pragmatic Senior Dev)
1. **Zero storage for audio files**: no audio file is ever persisted to permanent disk. Temporary files live only in RAM/tmpfs and are destroyed as soon as features are extracted.
2. **Minimalism and stdlib**: prefer the standard library and established modules (FastAPI, SQLite, urllib, numpy). Avoid boilerplate and premature abstraction.
3. **Audit trail and mutation safety**: no remote mutation reaches Spotify without explicit approval or a reconciliation log.
4. **Tailscale native**: the app binds to the Tailscale interface (`100.x.y.z`) and never exposes unprotected ports on public networks.
5. **Evolving schemas (data-first)**: the SQLite schemas in `docs/SCHEMA.md` are an architectural draft; the final DDL is frozen only after sampling real Spotify payloads, the metadata `yt-dlp` extracts (including any lyrics) and the models' actual outputs.
6. **Impeccable & Taste frontend (co-designed)**: ugly, bland or generic boilerplate UI is refused outright. The UX of the DB browser and the curation deck is studied and worked out together, to high aesthetic and interaction standards.
7. **English everywhere**: UI copy, the product name, docs, code, comments and commit messages are in English.
