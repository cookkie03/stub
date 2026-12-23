---
name: Stub
description: A night-out cloakroom for tracks. Each Target is a Tyvek wristband colour; each approval snaps the band on and tears a numbered stub.
colors:
  ink: "#121212"
  tyvek: "#F2F1EC"
  paper: "#FFFFFF"
  raise: "#E9E7E0"
  line: "#DCD9D0"
  line-strong: "#C3BFB4"
  muted: "#55534C"
  faint: "#67645B"
  art-well: "#1E1E1C"
  data-ink: "#2E4A6B"
  no-hue: "#DAD7CE"
  hue-fluo-orange: "#FF5A1F"
  hue-cobalt: "#2B47FF"
  hue-acid-lime: "#B9E22E"
  hue-magenta: "#D02A77"
  hue-teal: "#0B7F79"
  hue-signal-yellow: "#FFC21A"
  hue-violet: "#8E5BD9"
  hue-sky: "#3FA7F5"
  hue-sienna: "#A0522D"
  error-red: "#C8261C"
  applied-green: "#1F7A44"
typography:
  display:
    fontFamily: "Archivo Variable, system-ui, sans-serif"
    fontSize: "30px"
    fontWeight: 800
    lineHeight: 1.05
    letterSpacing: "-0.02em"
    fontVariation: "'wdth' 90"
  headline:
    fontFamily: "Archivo Variable, system-ui, sans-serif"
    fontSize: "27px"
    fontWeight: 800
    lineHeight: 1.04
    letterSpacing: "-0.02em"
    fontVariation: "'wdth' 90"
  title:
    fontFamily: "Archivo Variable, system-ui, sans-serif"
    fontSize: "24px"
    fontWeight: 800
    lineHeight: 1.05
    letterSpacing: "-0.01em"
    fontVariation: "'wdth' 78"
  numeral:
    fontFamily: "Archivo Variable, system-ui, sans-serif"
    fontSize: "26px"
    fontWeight: 700
    lineHeight: 1
    letterSpacing: "0"
    fontFeature: "'tnum' 1"
    fontVariation: "'wdth' 72"
  body:
    fontFamily: "Archivo Variable, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.45
    fontVariation: "'wdth' 100"
  label:
    fontFamily: "Archivo Variable, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 700
    lineHeight: 1.2
    fontVariation: "'wdth' 100"
  brand:
    fontFamily: "Archivo Variable, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 800
    letterSpacing: "-0.01em"
    fontVariation: "'wdth' 118"
  unit:
    fontFamily: "Archivo Variable, system-ui, sans-serif"
    fontSize: "11px"
    fontWeight: 700
    letterSpacing: "0.06em"
    fontVariation: "'wdth' 100"
rounded:
  stub: "3px"
  stamp: "6px"
  claim: "12px"
  wrist: "16px"
  card: "22px"
  sheet: "24px"
  pill: "999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "24px"
components:
  button-approve:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.tyvek}"
    rounded: "{rounded.pill}"
    size: "82px"
  button-reject:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    size: "66px"
  button-thumb-small:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    size: "50px"
  cta:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.tyvek}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    height: "56px"
  cta-ghost:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    height: "56px"
  button:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    padding: "0 14px"
    height: "44px"
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.tyvek}"
    rounded: "{rounded.pill}"
    padding: "0 14px"
    height: "44px"
  button-ghost:
    backgroundColor: "transparent"
    textColor: "{colors.muted}"
    rounded: "{rounded.pill}"
    padding: "0 14px"
    height: "44px"
  source-select:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "0 40px 0 16px"
    height: "44px"
  tab:
    backgroundColor: "transparent"
    textColor: "{colors.muted}"
    rounded: "{rounded.pill}"
    padding: "0 12px"
    height: "44px"
  tab-active:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.tyvek}"
    rounded: "{rounded.pill}"
    padding: "0 12px"
    height: "44px"
  chip:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    padding: "0 10px"
    height: "28px"
  alt-target:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    padding: "5px 12px 5px 9px"
    height: "48px"
  alt-more:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    size: "48px"
  drag-hint:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.tyvek}"
    rounded: "{rounded.pill}"
    padding: "8px 14px"
  proposal-card:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.card}"
  wristband:
    backgroundColor: "{colors.hue-cobalt}"
    textColor: "{colors.paper}"
    typography: "{typography.title}"
    padding: "10px 16px"
    height: "64px"
  wrist-row:
    backgroundColor: "{colors.hue-cobalt}"
    textColor: "{colors.paper}"
    rounded: "{rounded.wrist}"
    padding: "10px 16px"
    height: "64px"
  claim-ticket:
    backgroundColor: "{colors.hue-fluo-orange}"
    textColor: "{colors.ink}"
    rounded: "{rounded.claim}"
    padding: "14px 18px 14px 22px"
  stub:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.tyvek}"
    rounded: "{rounded.stub}"
    width: "36px"
    height: "46px"
  sheet-panel:
    backgroundColor: "{colors.tyvek}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sheet}"
  toast:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.tyvek}"
    rounded: "{rounded.pill}"
    padding: "12px 18px"
  toast-error:
    backgroundColor: "{colors.error-red}"
    textColor: "{colors.paper}"
    rounded: "{rounded.pill}"
    padding: "12px 18px"
---

# Design System: Stub

## Overview

**Creative North Star: "The Night-Out Cloakroom"**

Stub is a cloakroom counter for tracks. The ground is Tyvek white, the action colour is ink, and every Target playlist wears one wristband hue for life. Approving a track snaps its band shut and sends the card into the stub pile, where it becomes one more numbered stub; rejecting stamps it "Rejected"; at the end of the session the counter shows claim tickets grouped by Target, and one confirm writes them to Spotify. The look borrows from club-night ephemera (wristbands, clasps, perforated stubs, serial numbers, rubber stamps), never from a streaming or dating app.

The system is light because the app is used outdoors, one-handed, on a phone in daylight. Density is low and the hierarchy is blunt: one card, one band, one bottom zone of thumb-sized buttons. Type is a single variable family (Archivo) that does its work through the width axis: wide for the wordmark, condensed for numerals and Target names, normal for reading. Motion follows the finger 1:1 and hands over to velocity-seeded springs; nothing a gesture touches runs on keyframes.

It replaces the earlier dark "mixing desk" look, and it rejects the dark card stack with one neon accent and a heart button, Spotify green, and any imitation of Tinder.

**Key Characteristics:**
- Tyvek-white ground, ink as the only UI accent, never pure black.
- A fixed nine-hue wristband wheel, used only as Target identity.
- Archivo Variable across the board; the width axis carries the hierarchy.
- Ticket material as structure: punched and perforated stubs, serial numbers, a clasp seam, a stamp.
- Pills and circles for controls, generous rounding for the card and sheets.
- Flat ground, one soft ambient shadow per floating layer.
- Gesture-linked motion, interruptible everywhere, reduced-motion safe.

## Colors

A sunlit paper-and-ink base with a wheel of saturated wristband hues that carry meaning, not decoration.

### Primary
- **Ink** (#121212): the one UI accent. Text, the approve button, the reject outline, the CTA, the active tab, stubs, drag-hint pills, focus rings, text selection, the stamp, toasts. Near-black, never pure black.

### Secondary
- **The Wristband Wheel**: nine hues assigned to Targets in order of their id, each paired with a fixed ink for legibility. **Fluo Orange** (ink text), **Cobalt** (white text), **Acid Lime** (ink text), **Magenta** (white text), **Teal** (white text), **Signal Yellow** (ink text), **Violet** (white text), **Sky** (ink text), **Sienna** (white text). Past nine Targets the wheel laps. Calibrated a step off pure neon so the bands read in direct sunlight without glare. They appear on the card's wristband, the proportional rail, the swatch inside alternative-Target pills, the sheet's wrist rows and the counter's claim tickets. The logo mark carries the first four wheel hues as a diagonal wristband clipped edge to edge inside the rounded, punched stub (Polaroid-style stripe, never past the stub outline): many hues read as "all Targets", never as one, so the mark keeps the Wristband Rule.
- **Unbanded** (no-hue, ink text): the band colour when a track has no suggested Target.

### Tertiary
- **Error Red**: errors only: the error toast, danger-button text, the failed sync dot. Error banners tint it (#FCECEA ground, #E7A39D border, #7A1610 text).
- **Applied Green**: the "synced / applied" status dots: the idle sync dot and the dot of a finished job in the Settings ledger. Nothing else.
- **Data Ink** (a cool blue-grey ink, `--data`): reserved for data values; it is deliberately not a wheel hue. Only the dashed line of the shape asked for, in Sets, uses it: Library and Settings tag chips are neutral chips.

### Neutral
- **Tyvek**: the page ground, the sheet panel, the theme-color and PWA background; also the text on ink.
- **Paper**: the proposal card, outline buttons, pills, the source selector, keycaps.
- **Raise**: hover fill on ghost buttons, tabs and the sync control; skeleton blocks.
- **Line**: hairline dividers, the unfilled part of the rail, one stripe of the broken-art fallback.
- **Line Strong**: outlines on secondary buttons, pills and chips; the sheet handle; scrollbars.
- **Muted**: secondary text (artist, hints, inactive tabs, fit % in pills, ledger meta); normal states such as "Analyzed" and "Queued"; the busy sync dot.
- **Faint**: tertiary text such as units and metric labels.
- **Art Well**: the dark well behind cover art while it loads.

### Named Rules
**The One Ink Rule.** Ink is the only UI accent. Every action, focus, selection and selected state is ink on Tyvek or Tyvek on ink. No second brand colour exists.

**The Wristband Rule.** A wheel hue means one Target and nothing else. Hues never signal state (success, warning, progress, busy), never glow, never tint cover art, and a Target keeps its hue for life.

**The Red Means Broken Rule.** Error Red appears only when something failed. Rejecting a track is not an error: it is the ink stamp.

**The Quiet Normal Rule.** Normal states ("Analyzed", "Queued", "Done") stay Muted, and only problems speak: failed or unmatched analyses, failed jobs and broken sync conflicts turn Error Red. A row that is fine never gets a colour for being fine.

## Typography

**Display Font:** Archivo Variable (with system-ui, sans-serif)
**Body Font:** Archivo Variable (with system-ui, sans-serif)
**Label/Mono Font:** none; numerals use Archivo's condensed width with tabular figures.

**Character:** One grotesque played across its width axis like a ticket printer's type case: stretched wide for the wordmark, squeezed condensed and heavy for numbers and Target names, normal width for reading. Fonts are bundled, no CDN.

### Hierarchy
- **Display** (800, 30px, 1.05, width 90%, -0.02em): empty and end-of-deck states, and the Connect title.
- **Headline** (800, 27px, 1.04, width 90%, -0.02em): the track title on the card, clamped to two lines and balanced; 23px and one line on short screens (height ≤ 700px). Sheet titles, Settings section heads and the Library detail title use the same voice at 24px. Sub-heads inside them (Playlists, Tags, Sounds like) are 15px/800 at width 100%.
- **Title** (800, 24px, 1.05, width 78%, -0.01em): the Target name on the wristband, truncated with an ellipsis. Wrist rows and claim tickets use 20px at width 80%; alternative-pill names 14px at width 80%.
- **Numeral** (700, 24–28px, line-height 1, width 72%, tabular figures): fit %, stub counts, serial numbers, BPM, key, duration, metrics. Smaller numerals (12–16px) keep the same width and figures.
- **Body** (400, 14px, 1.45): running text in sheets and lists; 15px/600 for the card artist, 15px for empty-state copy. Inputs and selects are always ≥ 16px so iOS never zooms.
- **Label** (600–700, 13–16px): button, pill, hint and selector text. Tabs and standard buttons 600; the source selector, CTA, alternative pills and hint pills 700.
- **Brand** (800, 15px, width 118%, -0.01em): the wordmark beside the logo only.
- **Unit** (700, 11px, 0.06em, uppercase, width 100%, Faint): units attached to a numeral ("BPM") and metric term labels in the details sheet. Units always sit beside a number; they never stand alone above a heading.

### Named Rules
**The Width Axis Rule.** Hierarchy comes from width and weight, not from new families. Condensed (72–80%) is for numerals and Target names; wide (118%) is for the wordmark; everything else reads at 100%.

**The Tabular Rule.** Every number on screen is a tabular, condensed Archivo numeral so counts and percentages never jitter as they change.

## Layout

Mobile-first, single column. The deck is centred and capped at 460px wide, full height (100dvh), with 16px side padding and safe-area insets on every edge. From top to bottom: a 52px bar with the source pill (left) and stub counter (right); a 6px proportional rail of Target hues (segments grow with each Target's approvals, the remainder in Line); the card stack filling the remaining height; a one-line "drag up" hint; then the thumb zone (rewind, reject, approve, postpone), approve the largest and centre-right.

The cover art is square but capped at 44dvh, so title, specs and alternatives stay above the thumbs on every phone. The top bar is a slim row: logo and wordmark, pill tabs, sync control pushed right. Under 760px the status text hides; under 560px the wordmark hides and the bar tightens to 8px 12px. On short screens (height ≤ 700px) the title clamps to one line and the thumb buttons shrink (approve 72px, others 58px); the drag-up hint hides, and the artwork gives way first (down to 56px): the title, the specs and the alternative Targets are always whole. Under 500px tall and from 560px wide (a phone on its side) the card is two columns, artwork left and band and text right, with the thumb zone beside it; the reject slip opens above the thumbs, which never move. Under 360px wide the alternative pills drop their fit % and turn the swatch vertical. Bottom sheets are capped at 520px wide and 88dvh tall, centred.

The Library is rows plus sheets on the phone; from 1000px it becomes sortable columns with a 400px detail panel on the right (ruled off by a 1.5px Line border). Below 1240px the open panel is 360px and the table keeps only track, BPM and key: the panel already shows the rest. Rows are virtualized inside one scrolling viewport; the search bar and the count line above it never move. Settings is one readable column capped at 760px, its sections divided by a 1.5px ink rule; playlist stubs reflow from stacked to a three-column row at 760px. Connect is a single 440px column that starts at the top-left, not centred.

Spacing runs on a small set of steps (4, 8, 12, 16, 24px) with a few in-between values where optical balance needed them (10px band and pill padding, 18px between thumb buttons, 22px in the top bar). Desktop keeps the same deck and adds a keyboard legend under the thumbs, shown only with a fine pointer.

## Elevation & Depth

The ground is flat. Depth comes from the paper card sitting on Tyvek, plus one soft, low-contrast ambient shadow on each layer that floats above the page: the card, the sheet and the toast. Shadows are tinted with ink, never pure black, and use a negative spread so they pool under the object rather than haloing it. The card underneath the top card is scaled to 94% and dropped 14px, growing to full size as the top card is dragged away. The sheet backdrop is ink at up to 42% opacity, derived from the sheet's position.

### Shadow Vocabulary
- **Card lift** (`box-shadow: 0 1px 0 rgba(18,18,18,0.06), 0 22px 44px -26px rgba(18,18,18,0.45)`): the proposal card only; skeleton cards drop it.
- **Sheet lift** (`box-shadow: 0 -12px 40px -24px rgba(18,18,18,0.5)`): the bottom sheet panel.
- **Toast lift** (`box-shadow: 0 10px 30px -12px rgba(18,18,18,0.5)`): toasts.
- **Ground ring** (`box-shadow: 0 0 0 2px #F2F1EC`): separates the sync status dot from the icon behind it.

### Named Rules
**The No Glow Rule.** No coloured shadows, no glows, no gradient text. A hue is a flat, printed colour.

## Shapes

Controls are pills (999px) and circles: tabs, buttons, the CTA, the source selector, chips, alternative-Target pills and their "more" circle, drag-hint pills, the thumb buttons, the listen button, the sync control. Containers round generously: the card at 22px, the sheet's top corners at 24px, wrist rows at 16px, claim tickets and banners at 12px. Ticket pieces keep tight corners: stubs at 3px, the stamp at 6px.

Ticket geometry is cut with masks, not drawn: stubs carry a semicircular punch at the top centre (5px radius) and a dotted tear line across their head; claim tickets carry a semicircular notch on their left edge (7px radius). The wristband runs edge to edge across the card with square corners, cut by the card's own rounding; when it snaps on it stays flat and gains a check and a dashed clasp seam (2px, the band's ink at 55%) near its right end. Outlines are 1.5px Line Strong for secondary controls and 2px ink for primary outlined controls (source selector, reject, the Library search and filter pills, every pill field in sheets and Settings). Playlist stubs in Settings are paper at 16px corners with only a 1px ink-tinted bottom edge (`0 1px 0 rgba(18,18,18,0.06)`).

### Named Rules
**The No Side Bar Rule.** A rounded box never carries a coloured bar down one side. Identity goes in a swatch before the name (the 22×12 wristband swatch) or in the fill of the whole object, never in a stripe along its edge.

## Components

### Buttons
Tactile and blunt: every press scales down, every hover is gated behind a real pointer.
- **Shape:** pill or circle.
- **Thumb row:** approve is a solid ink circle (82px) with a Tyvek check; reject is a paper circle (66px) with a 2px ink outline and an X; rewind and postpone are paper circles (50px) with a 1.5px Line Strong outline that turns ink on hover. All scale to 0.93 on press; disabled drops to 32% opacity.
- **CTA:** full-width ink pill, 56px tall, 16px/700 Tyvek text; the ghost variant is transparent with ink text. Press scales to 0.98; disabled 40%.
- **Standard button:** 44px pill, paper ground, 1.5px Line Strong outline, 600 weight. Primary is ink with Tyvek text; ghost is transparent with Muted text; danger keeps the outline and turns the text Error Red. Press scales to 0.97; hover (fine pointer only) turns the outline ink, or fills ghost buttons with Raise.
- **Listen button:** a 48px circle over the cover art's corner, ink at 82% with a white headphones icon; when the preview is open it turns Tyvek with an ink icon. While a snippet plays, the button turns Tyvek with a 3px rim that fills clockwise in ink as the snippet's progress (a conic gradient over 16% ink); it breathes while loading and the icon goes Muted when paused or ended. The same button, at 44px, sits on the Library detail artwork.
- **Split sort pill:** a 44px pill select (16px/700, 2px ink outline, left half-round) joined to a 44px direction circle (right half-round) by overlapping their 2px outlines by 2px, so the seam is one full ink line, never a thinned one.
- **Icons:** one stroke family drawn inline: 24px grid, 2.2px round strokes, currentColor. No icon fonts, no glyphs standing in for icons.

### Chips
- **Style:** 28px pill, paper ground, 1.5px Line Strong outline, 12.5px/600 text, a Muted tabular count inside.
- **Alternative-Target pill:** a 48px paper pill under the card: a rounded swatch in the Target's hue (22×12px), then the name (14px, width 80%) stacked over its fit % (13px numeral, Muted). Under 360px the swatch turns into an 8×22px bar and the % hides. Tapping approves straight into that Target. A 48px circle with a three-dot icon closes the row and opens the full Target sheet. Press scales to 0.96; hover turns the outline ink.
- **Tag chip:** the neutral chip at 32px and 14px, its model score as a Muted tabular count. Tags are never coloured.
- **Band chip:** a Target named in the Library detail is a chip filled with its hue and paired ink (800 weight, no outline).
- **Applied filter chip:** an ink pill (36px, 14px/700 Tyvek, a 70% X) that removes its filter on tap; an invisible ::before stretches the hit area to 44px. One chip per filter, however many values it holds ("tech-house +1"), truncated with an ellipsis. They wrap beside the result count, under it on the phone.
- **Vocabulary chip (punch-on):** on is a 36px paper pill with a 1.5px ink outline and 700 ink text; off is a dashed Line Strong outline, transparent, Faint and struck through. Press scales to 0.96; 44px hit area as above.
- **Target filter chip:** a 44px pill with a 2px Line Strong outline and a 10×24 hue bar before the name; when chosen it fills with the Target's hue and paired ink, the bar turning ink at 85%. The hue still names the Target; the fill is the band snapping on.

### Cards / Containers
- **Proposal card:** paper, 22px corners, card lift, clipped. Top to bottom: square cover art (untinted, capped at 44dvh, Art Well behind it), the wristband, then title, artist and specs (BPM · key · duration) at 16px padding, then the alternative pills. The whole card is the drag surface; a tap opens the details sheet. Art that is missing or fails to load falls back to a quiet 45° stripe of Line and Raise (14px bands), never a broken image.
- **Drag-hint pill:** an ink pill (13.5px/700 Tyvek, 8px 14px) centred at the top of the cover art that fades in with vertical drag progress: an up arrow with "Another Target" when dragging up, "Later" when dragging down. It exists only while dragging.
- **Bottom sheet:** a native dialog with a Tyvek panel, 24px top corners, sheet lift, a 44×5px Line Strong handle in a 44px grab strip. Only the handle drags, so lists inside still scroll; it can be caught while the sheet is still moving. A 44px close button sits in the top corner, last in the reading order.
- **Banner:** 12px corners, 1.5px border; error tint by default, Line Strong on paper for info. It has its own row between the top bar and the page, so it never covers content. Being offline can last the whole session, so that banner is one slim row (36px, 14px text): how many decisions wait, or how old the page is. It never promises more than the device can do (D061).
- **Release notes:** a folded paper banner under Library and Settings only. The Deck and Connect never give up height to it.
- **First run:** before the first sync, and while the first tracks are analyzed, the empty deck says what happens next, with one button or the live counts, and hides the decision buttons. "Nothing to sort" is for when that is true.
- **Page names:** every page has one `h1` (visually hidden where the tab already names it) and its own document title.
- **Failed load:** when a screen or section has nothing to show yet, the skeleton gives way to "Couldn’t load …", the reason in Muted, and a 44px "Try again". A failed refresh of something already on screen is only a toast.
- **Toast:** ink pill at the top, below the top bar so the tabs stay free, 13.5px/600 Tyvek text; Error Red for failures. Enters by fading in and dropping 8px, leaves the same way, and a tap dismisses it. It may carry one action (Undo), and then stays 9s. It never repeats what an open sheet already says.

### Inputs / Fields
- **Source selector:** a native select styled as a 44px paper pill with a 2px ink outline, 15px/700 text, a chevron at the right. It truncates at 62vw.
- **Search pill:** a paper pill with a 2px ink outline, 52px on the phone and 48px from 1000px (capped at 560px): search icon in Muted, 600 ink text, Faint placeholder, the native clear button removed. Focus rings the whole pill. The Settings list search is the same pill at 44px.
- **Filter button:** a 52px (48px desktop) pill or circle with a 2px ink outline and a sliders icon, labelled "Filters" on desktop. With filters applied it turns solid ink and carries the count as a tabular numeral in a 20px Tyvek badge. Press scales to 0.96.
- **Pill field:** every select and text field in the filter sheet, Settings and Connect is a paper pill with a 2px ink outline (48px in the filter sheet, 44px elsewhere), selects with an ink chevron and 700 text.
- **Segment (`.seg`):** a Raise track (3px padding) of equal pills, Muted 700 text; the chosen one is a solid ink pill with Tyvek text. It picks playlist role in the filter sheet and on each Settings playlist.
- **Toggle switch:** a 44×26px track in Line Strong with a 20px paper knob (1px ink-tinted shadow); on, the track turns ink and the knob slides 18px over 220ms. The whole label row is at least 44px. Disabled rows go Faint with the track at 50%.
- **Focus:** a global 2.5px ink outline offset 3px on every focusable element.
- **Single-key shortcuts:** Enter and Space belong to the control the keyboard is on; the Deck and Library shortcuts answer only when no control was reached with the keyboard. The Library list is one Tab stop, on its cursor row.
- **Keycaps:** 11px/700 at width 80%, Muted, paper ground, 1px Line Strong border with a 2px bottom edge, 5px corners.

### Navigation
- **Tabs:** 44px pills, 600 weight, Muted text. The active tab is a solid ink pill with Tyvek text; hover (fine pointer only) darkens text and fills with Raise. Colour and background ease over 160ms.
- **Sync control:** a 44px circular icon button with a status dot: Applied Green when idle, Muted while a sync runs (the icon spins only then), Error Red when the last sync failed.

### The Wristband (signature)
A full-width band under the cover art, at least 64px tall, carrying the suggested Target's name (Title, condensed) on the left and its fit % (Numeral) on the right, in the Target's hue and paired ink. A second or later choice adds one 12.5px line above the name ("2nd choice · also for …"); a first choice has none. Dragging right reveals a second, solid copy from the left edge, clipped to drag progress (complete at 36% of the card width): the same flat hue with a check before the name and the dashed clasp seam, so the band reads as closed, not decorated. Dragging left fades in the stamp on the band: "Rejected" in 22px/900 width-80% uppercase, ink on 70% white, 3px ink border, 6px corners, rotated -8°, its opacity following drag progress.

### Stub Counter (signature)
The approved count as a 28px Numeral beside a pile of ink stubs (36×46px, top punch, dotted tear line). The front stub prints the latest three-digit serial ("006"). Back stubs appear as the pile grows: the second offset 5px right and 3px up, rotated 6°, at 50% opacity; the third offset 9px and 5px, rotated 11°, at 25%. With nothing approved the whole counter sits at 40% and is disabled. An approved card flies into the pile: it travels to the pile's centre while shrinking to 8% of its size and fades out as it lands. Tapping the counter opens the counter sheet.

### Wrist Row and Claim Ticket (signature)
In the Target sheet each Target is a 64px solid band of its hue with 16px corners: name condensed at 20px, a meta line at 12.5px, fit % as a 24px Numeral, and a white keycap on desktop. On the counter sheet the same hues become claim tickets (12px corners, left-edge notch) showing each Target's count before a single CTA that writes to Spotify.

### Sets
- **Strip:** the set is one strip of white tickets, 64px each, still attached along a 2px dashed perforation, with 12px corners only at its ends. A rough join tears it: the strip ends, the reason stands in ink on the counter with "Fix", and a new strip starts. Never red: a jump can be on purpose.
- **Ticket:** number, 44px artwork, title over artist, BPM over key as numerals, and a two-line grip. A pinned track wears its number in an ink disc. The whole ticket opens its sheet; only the grip drags, and arrow keys on it do the same.
- **Graph:** estimated intensity as plain Line Strong bars, ink when pinned, with the requested shape as a dashed Data Ink line, and a legend under it. Always labelled "estimated".
- **Shape cards:** five white cards with a small curve each, ink-filled when chosen.
- **Dock:** the next step on a bar at the bottom, always in view: what fits or what is pinned on the left, one ink CTA on the right.
- **Create and report:** one 640px column. The full order is shown before the only button that writes to Spotify.
- From 1000px the brief (420px) and the set sit side by side; on the phone they are two steps.

### Doubles
Every copy of a track is a ticket in its Target's hue, and the stub at its end is the switch: "Stays", or torn off, tilted 4° and ink, "Leaves". Never red: a copy leaving is not an error. Locked stubs say why (Last copy, Protected, Read-only). Sets of playlists are rows of wristbands; from 1000px they sit beside their tracks.

### Library
- **Track row:** a 12px-rounded row: 48px artwork (40px desktop, 6px corners), the title at 15px/700 over the artist in Muted, then the Target wristband slivers (6×14px, 3px corners, 3px apart, one per Target the track already wears), then BPM and key as tabular numerals with a small Muted unit. A track not yet analyzed shows its state in place of the figures. From 1000px the row spreads into columns (BPM, key, LUFS in Muted, a Muted tag line, state), and an analyzed track's state is a Faint dash. Only Failed and Not found turn red. Hover (fine pointer) and press fill with Raise; the keyboard cursor is a 2px inset ink ring.
- **Figures grid (`.figs`):** the detail's measurements as a ruled three-column table: a 1.5px ink rule on top, 1px Line between cells, each value a 26px numeral with an 11px Muted unit and a 14px Muted label under it.
- **Similar list:** 56px rows divided by 1px Line: title and artist on the left, the score on the right as a 15px numeral followed by a small Muted "% alike".
- **Filter sheet:** the bottom sheet on the phone, a panel beside the table from 1000px, where the results change in sight; it shares its place with the track detail. Groups are labelled at 14px/700: main and secondary sort (split sort pills, side by side from 480px), the pickers, Camelot keys folded like them, tempo range, role segment, Target filter chips, curation and analysis toggles, length; a sticky foot with a ghost reset and the ink CTA, which counts the tracks it will show.
- **Filter toggle:** a 44px pill with a 2px Line Strong outline, 14px/700 text and a Muted tabular count; chosen, it fills with ink. An option with no track left drops to 45% and is disabled but keeps its place. The 24 Camelot keys use it as a six-column grid of condensed numerals, without counts.
- **Picker:** an open-ended set (genres, artists, albums…) folded to a 52px row between 1px Lines: label left, "Any" in Muted or the choice in ink ("Fisher +1") right, a chevron that turns when open. Open, it shows a 44px search pill over a scrolling list of 44px rows: a 22px ring that fills with ink and a check, the name, its count.
- **Order button:** the active order as plain 14px/700 text with its arrow at the right end of the count line, the secondary one in Muted after it; it opens the sheet. On the desktop it appears only when the table head cannot show the order. When the order has no column of its own (duration, date added…), the LUFS column, or the figures on the phone, show that value instead.

### Settings and Connect
- **Reject slip:** its own row between the card and the thumbs after a rejection: what was rejected, and two 44px pills that flip between the two answers (ink-filled when it is the one that takes something away). It never covers the next card and leaves with the next decision.
- **Review card:** the usual card. The band carries the proposed Target and, above it, where the track is now with its own figure. The first pill is always "Keep here", in the current Target's hue. When the advice is to keep, the band shows the current Target under "Better kept in".
- **History row:** a paper box (16px corners) per decision: title, artist, then Inbox → Target with the 22×12 swatch before the Target; state and an outlined Review pill at the right. The trail of changes unfolds underneath. While a card is under review the deck bar is replaced by a close button, what is being reviewed, and Undecide.
- **Playlist stub:** a paper box (16px corners) per playlist: the 22×12 wristband swatch before the name (Targets only), owner and origin meta in Muted, the track count as a 26px numeral at the right, the role segment and the "Remove from source" toggle below (beside it from 760px).
- **Ledgers (`.jobs`, `.log`):** plain lists ruled by 1px Line, 52–56px rows, no boxes. Jobs lead with a 10px dot (Applied Green done, ink breathing while busy, Error Red failed) and put errors in red under the name. Logs set the item on the left and its state over a Muted timestamp on the right, under the Quiet Normal Rule.
- **Connect:** the first screen before any account exists: the 96px Stub mark tilted -4°, the Display title "Connect Spotify", one line of copy, a single ink CTA, and the headless manual flow folded into a disclosure (Muted 44px summary) holding numbered steps and a pill field with a primary button.

### Motion
Ease-out is `cubic-bezier(0.23, 1, 0.32, 1)`: 140ms for press scale, 160ms for colour, 200ms for opacity, 260ms for the stub pile, 320ms for rail growth. The card tracks the pointer 1:1 (rotating up to 10° across its width) and decides on distance or a 650px/s flick: right or left past 36% of the width, up past 110px, down past 140px. Releases hand over to springs seeded with release velocity: settle 0.35s, bounce 0.2; entrance 0.45s, bounce 0.12; reject and postpone exits 0.5s, no bounce; the approve flight into the pile 0.55s, no bounce, with the fade starting at 0.32s. Sheets open over 500ms on `cubic-bezier(0.32, 0.72, 0, 1)`, close in 0.25s (0.12s from the keyboard; a drag hands its speed to a 0.3s spring), dismiss past 30% of their height or 500px/s, and snap back with a 0.35s spring. Under reduced motion tracking stays, rotation and bounce go, and exits become a 180ms fade; colour and opacity transitions and the skeleton's breathing stay. After a button or key decision the next card grows from 94% in 200ms. Onboarding hints retire once learned: the drag-up hint disappears for good after three up-swipes.

## Do's and Don'ts

### Do:
- **Do** use ink (#121212) as the single action colour: approve, CTA, active tab, focus, selection, stamps, hint pills.
- **Do** give every Target exactly one wheel hue, assigned by id, with its paired ink, and show that hue wherever the Target appears.
- **Do** keep the snapped band flat: the hue, a check and the clasp seam are the whole state change.
- **Do** set every number as a condensed (width 72%), tabular Archivo numeral.
- **Do** keep cover art square, untinted, capped at 44dvh and unobstructed at rest except for the listen button.
- **Do** build ticket details (punches, notches, tear lines, serials) with masks and real data, never as decoration without meaning.
- **Do** make every phone control at least 44px (smaller chips extend an invisible hit area to 44px) and every phone select or input 16px, and respect safe-area insets.
- **Do** scale controls on `:active` (0.93–0.98) and gate hover styles behind `(hover: hover) and (pointer: fine)`.
- **Do** drive gesture visuals from the one drag value, and keep every animation interruptible.

### Don't:
- **Don't** use a wheel hue for state, progress, success, warning, selection or decoration.
- **Don't** print patterns on a band; no stripes or security print on the wristband.
- **Don't** use pure black, Spotify green, or a heart for approval.
- **Don't** use glows, coloured shadows or gradient text.
- **Don't** put uppercase labels or kickers above headings; small uppercase text exists only as a unit beside a number.
- **Don't** introduce a second font family; Archivo Variable is the only face in the bundle.
- **Don't** put a coloured side bar inside a rounded box.
- **Don't** colour a normal state; only problems speak.
- **Don't** use Error Red for rejection; rejection is the ink stamp.
- **Don't** put keyframe animations on anything a gesture moves.
- **Don't** show spinners for loading content; use skeletons sized to the card.
