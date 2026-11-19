# Domain Docs

How the engineering skills should consume this repo's domain documentation when exploring the codebase.

## Before exploring, read these

- **`CONTEXT.md`** at the repo root
- **`docs/adr/`** — read ADRs that touch the area you're about to work in
- **`docs/ARCHITECTURE.md`** — system architecture and pipeline models
- **`docs/AUDIO_MODELS_STUDY.md`** — study of audio classification models and zero-storage pipeline
- **`docs/SCHEMA.md`** — database schema and entity relationships

## File structure

Single-context repo:

```
/
├── CONTEXT.md
├── docs/
│   ├── ARCHITECTURE.md
│   ├── AUDIO_MODELS_STUDY.md
│   ├── AUTH.md
│   ├── SCHEMA.md
│   ├── DECISIONS.md
│   ├── adr/
│   └── agents/
└── src/
```

## Use the glossary's vocabulary

When naming domain concepts, use the terms defined in `CONTEXT.md`.
