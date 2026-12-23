// Words and figures of the Sets tab (D058), shared by its screens. The names match backend/app/sets_engine.py.

export const SHAPES = {
  warm: { name: 'Warm up', text: 'Starts low, keeps climbing', at: [0.05, 0.25, 0.5, 0.75, 0.95] },
  night: { name: 'Full night', text: 'Builds, peaks late, comes down', at: [0.1, 0.4, 0.75, 1, 0.35] },
  peak: { name: 'Peak time', text: 'High from the start, two pushes', at: [0.6, 0.95, 0.65, 1, 0.8] },
  down: { name: 'Wind down', text: 'Ends quieter than it began', at: [0.9, 0.7, 0.5, 0.25, 0.05] },
  free: { name: 'No shape', text: 'Only the joins matter', at: null },
}
export const JOINS = {
  smooth: { name: 'Seamless', text: 'Tempo and key come first' },
  even: { name: 'Balanced', text: 'Some contrast, if the sound holds' },
  loose: { name: 'Adventurous', text: 'Sound leads, tempo can jump' },
}
export const EMPTY = {
  minutes: 90, targets: [], only: false, sentence: '', want: [], avoid: [], bpm_min: null, bpm_max: null, per_artist: 2,
  shape: 'night', joins: 'smooth', out_artists: [], out_tracks: [],
}

export const plural = (n, one, many = `${one}s`) => `${n.toLocaleString('en-US')} ${n === 1 ? one : many}`
export const long = ms => {
  const m = Math.round(ms / 60000)
  return m < 60 ? `${m} min` : m % 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m / 60} h`
}
export const bpm = t => (t.bpm ? Math.round(t.bpm) : '–')
export const key = t => (t.camelot ? `${t.camelot}${t.sure === false ? '?' : ''}` : '–')
export const hasTheme = b => b.targets.length > 0 || b.want.length > 0 || b.sentence.trim() !== ''

const sorted = b => JSON.stringify({ ...EMPTY, ...b, sentence: b.sentence.trim(), ...Object.fromEntries(['targets', 'want', 'avoid', 'out_artists', 'out_tracks'].map(k => [k, [...b[k]].sort()])) })
export const sameBrief = (a, b) => sorted(a) === sorted(b)

export function limitsLine(b) {
  const parts = []
  if (b.bpm_min || b.bpm_max) parts.push(b.bpm_min && b.bpm_max ? `${b.bpm_min}–${b.bpm_max} BPM` : b.bpm_min ? `from ${b.bpm_min} BPM` : `up to ${b.bpm_max} BPM`)
  if (b.only) parts.push('only these playlists')
  const out = b.out_artists.length + b.out_tracks.length
  if (out) parts.push(`${out} left out`)
  return parts.join(', ') || `Max ${b.per_artist} per artist`
}

/** The part that makes a join rough, in words. */
export function why(a, b, join) {
  if (join.verdict === 'unknown') return 'One of these is not analyzed'
  /** @type {[string, number][]} */
  const parts = [['tempo', 0.35 * join.tempo], ['key', 0.25 * join.key], ['sound', 0.25 * join.sound], ['mood', 0.12 * join.mood], ['genre', 0.12 * join.genre]]
  const [worst] = parts.sort((x, y) => y[1] - x[1])[0]
  return {
    tempo: `Tempo jumps ${bpm(a)} to ${bpm(b)} BPM`, key: `Keys clash, ${key(a)} into ${key(b)}`, sound: 'They sound quite different',
    mood: b.level > a.level ? 'Intensity jumps up' : 'Intensity drops', genre: 'The genres are far apart',
  }[worst]
}

const said = (v, words) => words[v < 0.25 ? 0 : v < 0.65 ? 1 : 2]
/** Four rows: what, in words, and the figure behind it. */
export function meters(a, b, join) {
  if (!join || join.verdict === 'unknown' || join.verdict === 'waiting') return []
  const change = (b.bpm / a.bpm - 1) * 100
  return [
    ['Tempo', join.half ? 'Fits at half or double time' : said(join.tempo, ['Easy to match', 'A noticeable shift', 'Too far to match']), `${change > 0 ? '+' : ''}${change.toFixed(1)}%`],
    ['Key', join.sure ? said(join.key, ['They agree', 'Close, not neat', 'They clash']) : 'One of the keys is a guess', `${key(a)} → ${key(b)}`],
    ['Sound', said(join.sound, ['Very alike', 'Related', 'Far apart']), ''],
    ['Intensity', join.mood < 0.25 ? 'Holds' : b.level > a.level ? 'Rises' : 'Falls', ''],
  ]
}

/** The shape at a point of the set, 0 to 1. */
export function shapeAt(shape, x) {
  const at = SHAPES[shape].at, k = Math.min(3, Math.floor(x * 4))
  return at[k] + (at[k + 1] - at[k]) * (x * 4 - k)
}

export function suggestName(brief, playlistName) {
  const theme = brief.targets.length ? playlistName(brief.targets[0]) : brief.want[0] || brief.sentence.trim()
  return `${theme}, ${SHAPES[brief.shape].name.toLowerCase()}`.slice(0, 100)
}
