# Design brief — Curation Board and DB Browser (D015, D025)

> **Superseded**: the curation board described here was replaced by the mobile-first swipe deck in the "Cloakroom" world. The current system lives in `PRODUCT.md`, `DESIGN.md` and `.impeccable/surfaces/src-board-jsx.md`. This brief stays as the record of the first iteration.

## Who it's for and what for
One person, with a library of thousands of electronic tracks, sorting dozens of tracks per
session. The work is repetitive and has to be fast: keyboard before mouse, numeric data
(BPM, Camelot, LUFS) readable at a glance, no write to Spotify without an explicit
confirmation with a summary.

## Two prototyped directions
Static prototypes in `docs/ui/prototypes/`, 1440 px screenshots alongside.

| | A · Mixing desk (`prototype-a-mixing-desk.png`) | B · Liner notes (`prototype-b-liner-notes.png`) |
|---|---|---|
| Idea | A mixing desk: near-black graphite, thin rules, three columns Intake · track · Target | Liner notes: warm charcoal, editorial serif, huge artwork |
| Type | Inter for the interface, tabular JetBrains Mono for numbers | Fraunces for titles and numbers, Inter for text |
| Colour | Amber `#ffb547` for focus and action, cyan `#5cc8ff` for data | Terracotta `#e2725b` as the only accent |
| Density | High: queue, reasons and Targets visible together | Low: one track at a time |

## Selection criteria (weighted)

| Criterion | Weight | A | B |
|---|---|---|---|
| Triage speed over hundreds of tracks (queue and Targets always visible) | 3 | 5 | 2 |
| Number legibility (tabular figures, data colour distinct from action) | 2 | 5 | 3 |
| Clear keyboard focus (key 1–9 next to each Target) | 2 | 5 | 3 |
| Fit at 390 px | 1 | 4 | 4 |
| Warmth and aesthetic pleasure | 1 | 3 | 5 |
| Distinct from the Spotify brand (no green, no imitation) | 1 | 5 | 5 |
| **Total** | | **47** | **32** |

**Choice: A**, with two borrowings from B: bigger, more central artwork in the track card, and
a touch of warmth in the ground (slightly warm graphite instead of neutral grey).

## Visual system adopted
- Surfaces: `--bg #0d0e10`, `--panel #15161a`, `--raise #1b1d22`, rules `#25282e`.
- Text: `#eceae6` primary, `#8d9099` secondary, `#5d6069` tertiary. Contrast ≥ 7:1 on primary.
- Accents: amber `#ffb547` (focus, approval, CTA), cyan `#62c9ff` (data), red `#ff6b5e` (reject/error), sage green `#7bd389` (applied).
- Type: Inter variable at 13/14 px for the interface, track titles at 30 px with −0.02em tracking,
  JetBrains Mono with `tabular-nums` for BPM, key, LUFS and percentages. Fonts bundled (no CDN).
- 4 px grid; 6/10 px radii; no decorative shadows, only the amber focus ring.
- Motion: 120 ms ease-out on focus and selection; `prefers-reduced-motion` removes it.

## Key interactions
- Curation Board: `1`–`9` picks the Target, `Enter` approves, `X` rejects, `Space` opens the Spotify
  embed (D022), `↑/↓` navigates, `U` undoes the last decision. After a decision the focus moves
  to the next track.
- Batch apply: the "Apply" button opens a per-Target summary (tracks, removals from the
  source) and writes only after "Confirm".
- DB Browser: virtualized table (fixed 40 px rows), filters for BPM, Camelot, tag, role and
  analysis status; detail panel with features, tags and similar tracks (CLAP k-NN).
- States: empty (with the next action), loading (skeletons), error (banner with detail).

## After go-live
Co-designed iteration with the user (D025): this is the base to discuss, not the final version.
