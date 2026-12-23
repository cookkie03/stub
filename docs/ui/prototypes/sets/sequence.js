// A small working model of the design in docs/SETS.md: pick, then order by simulated annealing. Invented data only.
const SHAPES = {
  warm: { name: 'Warm up', text: 'Starts low, keeps climbing', at: [0.05, 0.25, 0.5, 0.75, 0.95] },
  night: { name: 'Full night', text: 'Builds, peaks late, comes down', at: [0.1, 0.4, 0.75, 1, 0.35] },
  peak: { name: 'Peak time', text: 'High from the start, two pushes', at: [0.6, 0.95, 0.65, 1, 0.8] },
  down: { name: 'Wind down', text: 'Ends quieter than it began', at: [0.9, 0.7, 0.5, 0.25, 0.05] },
  free: { name: 'No shape', text: 'Only the joins matter', at: null },
}
const JOINS = {
  smooth: { name: 'Seamless', text: 'Tempo and key come first', w: [0.35, 0.25, 0.2, 0.1, 0.1], bend: 0.3 },
  even: { name: 'Balanced', text: 'Some contrast, if the sound holds', w: [0.27, 0.2, 0.25, 0.13, 0.15], bend: 0.45 },
  loose: { name: 'Adventurous', text: 'Sound leads, tempo can jump', w: [0.12, 0.08, 0.4, 0.15, 0.25], bend: 0.6 },
}
const clip = v => Math.min(1, Math.max(0, v))
const target = (shape, f) => { const a = SHAPES[shape].at, k = Math.min(3, Math.floor(f * 4)); return a[k] + (a[k + 1] - a[k]) * (f * 4 - k) }

function join(a, b, mode) {
  const w = JOINS[mode].w, gap = Math.log2(b.bpm / a.bpm), ramp = g => clip((2 ** Math.abs(g) - 1.01) / 0.07)
  const straight = ramp(gap), folded = Math.min(ramp(gap - 1), ramp(gap + 1)) + 0.25
  const tempo = clip(Math.min(straight, folded))
  let step = Math.abs(a.num - b.num); step = Math.min(step, 12 - step)
  const clash = a.mode === b.mode ? [0, 0.2, 0.6][step] ?? 1 : step === 0 ? 0.2 : step === 1 ? 0.6 : 1
  const key = a.sure && b.sure ? clash : clash * 0.4 + 0.3
  const sound = clip(Math.hypot(a.x - b.x, a.y - b.y) / 0.6), mood = clip(Math.abs(a.level - b.level) / 0.5), genre = a.genre === b.genre ? 0 : a.home === b.home ? 0.4 : 0.8
  const raw = w[0] * tempo + w[1] * key + w[2] * sound + w[3] * mood + w[4] * genre
  return { tempo, key, clash, sound, mood, genre, raw, half: folded < straight, rough: raw > 0.44 || (mode !== 'loose' && tempo > 0.75) }
}

// Fit to the brief: distance to the nearest chosen playlist. Filters are hard, fit is not.
function candidates(b) {
  const from = PLAYLISTS.filter(p => b.from.has(p.id))
  const words = b.words.toLowerCase()
  return TRACKS.filter(t => t.heard && t.bpm >= b.bpm[0] && t.bpm <= b.bpm[1] && !b.outArtists.has(t.artist) && !b.out.has(t.id) && (!b.only || b.from.has(t.home) || b.from.has(t.also)))
    .map(t => ({ t, off: (from.length ? Math.min(...from.map(p => Math.hypot(p.x - t.x, p.y - t.y))) : 0.2) - (words && (words.includes(t.mood) || words.includes(t.genre.toLowerCase())) ? 0.15 : 0) }))
    .filter(c => c.off < 0.34).sort((x, y) => x.off - y.off)
}

function build(b, pins = new Map(), salt = 1) {
  const list = candidates(b), count = {}, chosen = []
  for (const id of pins.keys()) { const t = TRACKS[id]; chosen.push({ t, off: 0 }); count[t.artist] = (count[t.artist] || 0) + 1 }
  const n = Math.max(pins.size, Math.round(b.minutes / 4.5))
  for (const c of list) { if (chosen.length >= n * 1.5) break; if (pins.has(c.t.id) || (count[c.t.artist] || 0) >= b.perArtist) continue; count[c.t.artist] = (count[c.t.artist] || 0) + 1; chosen.push(c) }
  const size = Math.min(n, chosen.length)
  const ranked = [...chosen].sort((x, y) => x.t.level - y.t.level), rank = new Map(ranked.map((c, i) => [c.t.id, i / Math.max(1, ranked.length - 1)]))
  const J = chosen.map(a => chosen.map(c => { const v = join(a.t, c.t, b.joins).raw; return v + v * v / 2 + (a.t.artist === c.t.artist ? 0.5 : 0) }))
  const bend = SHAPES[b.shape].at ? JOINS[b.joins].bend : 0
  const P = chosen.map(c => Array.from({ length: size }, (_, i) => (bend ? bend * Math.abs(rank.get(c.t.id) - target(b.shape, i / Math.max(1, size - 1))) : 0) + c.off * 0.4))
  const cost = o => { let s = 0; for (let i = 0; i < size; i++) { s += P[o[i]][i]; if (i) s += J[o[i - 1]][o[i]] } return s }
  let r = salt * 7919 % 2147483646 + 1; const R = () => (r = (r * 48271) % 2147483647) / 2147483647, I = m => Math.floor(R() * m)
  // Pinned tracks never move: the search only reorders the others, then drops the pins back into their places.
  const at = new Map([...pins].map(([id, i]) => [i, chosen.findIndex(c => c.t.id === id)])), open = size - at.size
  const whole = f => { let k = 0; return Array.from({ length: size }, (_, i) => at.has(i) ? at.get(i) : f[k++]) }
  let o = chosen.map((_, i) => i).filter(i => !pins.has(chosen[i].t.id)), c = cost(whole(o)), best = o, bc = c
  for (let k = 0; open > 1 && k < 40000; k++) {
    const q = [...o], kind = I(4), i = I(open), j = I(open)
    if (kind === 0) { const [x, y] = i < j ? [i, j] : [j, i]; q.splice(x, y - x + 1, ...q.slice(x, y + 1).reverse()) }
    else if (kind === 1) { const [m] = q.splice(i, 1); q.splice(j, 0, m) }
    else if (kind === 2 || q.length === open) [q[i], q[j]] = [q[j], q[i]]
    else { const z = open + I(q.length - open); [q[i], q[z]] = [q[z], q[i]] }
    const v = cost(whole(q)), T = 0.4 * (1 - k / 40000) ** 2
    if (v < c || R() < Math.exp((c - v) / (T + 1e-6))) { o = q; c = v; if (c < bc) { bc = c; best = o } }
  }
  best = whole(best)
  return best.slice(0, size).map(i => chosen[i].t.id)
}
