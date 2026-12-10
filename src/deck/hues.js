// Wristband wheel: every Target keeps one hue for life (ordered by id), used only as Target identity.
// Calibrated a step off pure neon so the bands read in direct sunlight without glare.
const WHEEL = [
  ['#FF5A1F', '#121212'], // fluo orange
  ['#2B47FF', '#FFFFFF'], // cobalt
  ['#B9E22E', '#121212'], // acid lime
  ['#D02A77', '#FFFFFF'], // magenta
  ['#0B7F79', '#FFFFFF'], // teal
  ['#FFC21A', '#121212'], // signal yellow
  ['#8E5BD9', '#FFFFFF'], // violet
  ['#3FA7F5', '#121212'], // sky
  ['#A0522D', '#FFFFFF'], // sienna
]

export function hueMap(targets) {
  const map = {}
  ;[...targets].sort((a, b) => a.id - b.id).forEach((t, i) => {
    const [bg, ink] = WHEEL[i % WHEEL.length]
    map[t.id] = { bg, ink, lap: Math.floor(i / WHEEL.length) }
  })
  return map
}

export const NO_HUE = { bg: '#DAD7CE', ink: '#121212', lap: 0 }
