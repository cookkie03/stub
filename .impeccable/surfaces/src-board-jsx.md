---
version: 1
slug: "src-board-jsx"
primary_target: "src/Board.jsx"
related_targets: ["src/main.jsx","src/styles.css"]
---

# Surface: Board → Deck (mobile-first swipe triage)

Scope: whole app shell, mobile-first PWA. First surface: the Deck (replaces src/Board.jsx). Library and Settings follow in the same world. Mode: Operate.

Job: one person, on the move, one thumb, headphones on. Drain the Intake playlists in 2–5 minute sessions; every decision is one gesture; nothing reaches Spotify without the confirmed batch.

Gestures: right = approve into suggested Target · left = reject · up = Target sheet ranked by fit · down = postpone (client-side, end of deck). Rewind always visible. Keyboard: → ← ↑ ↓, U undo, A apply, 1–9 send to Target N.

## Direction contract

THESIS: A night-out cloakroom for tracks. Each Target is a Tyvek wristband colour; each approval snaps that band on and tears a numbered stub. Refuses the dark card stack with one neon accent and the heart button.

OWN-WORLD: Tyvek-white ground #F2F1EC (sunlight-legible), ink #121212 (never pure black), paper-white card. Target hues from a fixed wheel (fluo orange, cobalt, acid lime, magenta, teal…), used only as Target identity: bands, rail segments, sheet rows; never state, never glow. Reject = ink "void" stamp; error = red only in errors. Archivo variable: wide for labels, condensed 70 for numerals and band names, tabular nums on a 4px cell grid. Stubs: perforated edge, serial numbers.

STORY: The user sees the track, hears its snippet, reads where it would go and how sure the app is, flicks, and watches the stub pile grow. At the end, the cloakroom counter: stubs grouped by Target, one confirm writes to Spotify.

FIRST VIEWPORT: top: source pill (left), stub counter with latest serial (right); under it the proportional Target rail. Centre: card, full-width cover art (untinted), then the suggested Target band (name + fit %), then title / artist / BPM · key. Bottom thumb zone: rewind · reject · approve (largest) · postpone; "↑ altra Target" hint above. Primary action: approve, bottom-centre-right.

FORM: candidate 7 of 7 (club-night ephemera), assigned by the roll; seed:acedb14c5f21e48f.

Signature move: dragging right slides the suggested Target's band across the card edge, linked 1:1 to drag progress; on release past threshold the band snaps closed (spring seeded with release velocity) and a stub tears onto the counter. Dragging left stamps a VOID mark whose opacity follows drag progress.

Motion grammar (Emil gestures/animate): track phase 1:1 via direct transform writes, no React state per pointermove; release = spring with release velocity; dismiss on distance (~40%) OR velocity; rubber-band on the vertical axis; snap-back fast; every animation interruptible (no keyframes on anything a gesture touches); linked values derived from one drag value; reduced motion: tracking stays, fling/bounce become short opacity settles. Buttons: scale 0.97 on :active, hover gated behind (hover:hover).

Raises: Crouwel → numerals on a strict 4px cell grid. Streaming wall → cover art never tinted or overlapped. Acetate manual → fixed hue per Target, proportional rail. Zoo map → colour roles fixed.

Taste (v1 + 2.5) constraints adopted: no Inter (Archivo instead), no pure black, no glows/gradient text, no generic spinners (skeletons sized to the card), composed empty/error states, tactile :active, transform/opacity only. Resolved conflict: Taste's "one accent, saturation <80%" is satisfied by treating ink as the single UI accent; Target hues are data identity, slightly calibrated off pure neon so they read in sunlight without glare.

Mobile-native (Emil): 100dvh, safe-area insets, no tap highlight, touch-action on the card, inputs ≥16px, overscroll-behavior none on the deck, theme-color matching ground, PWA manifest + standalone display.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance

## Open decisions
- Product name (PRODUCT.md).
- Gesture implementation: Motion library vs hand-rolled pointer events + spring.
- Snippet endpoint design (backend, yt-dlp in RAM).
