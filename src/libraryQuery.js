// What the Library can sort and filter by, and how those criteria read in the URL, on a chip and in a row.
// The server owns the filtering (backend/app/track_query.py): these names match its parameters.
import { fmt } from './api.js'

export const STATES = { analyzed: 'Analyzed', queued: 'Queued', streaming: 'Analyzing', failed: 'Failed', unmatched: 'Not found', none: 'Not queued' }
export const CURATION = { pending: 'To review', approved: 'Approved', rejected: 'Rejected', applied: 'Applied', skipped: 'Skipped', none: 'No proposal' }
export const ROLES = [['', 'All'], ['target', 'Targets'], ['intake', 'Inboxes'], ['archive', 'Archive']]

// "126bpm" says again what the tempo already says (D048 keeps these out of the filters too).
export const isTempo = tag => /^\d+bpm$/.test(tag)

const day = iso => {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  const recent = date.getFullYear() === new Date().getFullYear()
  return date.toLocaleDateString('en-US', recent ? { month: 'short', day: 'numeric' } : { month: 'short', year: 'numeric' })
}

// `show`: the figure a row prints while the list is in this order, for orders whose value has no place of its own.
/** @type {Record<string, { label: string, head?: string, dir?: 'asc' | 'desc', unit?: string, show?: (t: import('./answers').TrackRow) => any }>} */
export const SORTS = {
  title: { label: 'Title' },
  artists: { label: 'Artist' },
  album: { label: 'Album' },
  bpm: { label: 'BPM' },
  camelot: { label: 'Key' },
  loudness: { label: 'Loudness', head: 'LUFS', show: t => fmt.lufs(t.loudness_lufs), unit: 'LUFS' },
  range: { label: 'Dynamic range', head: 'Range', show: t => fmt.lufs(t.loudness_range_lra), unit: 'LU' },
  danceability: { label: 'Danceability', head: 'Dance', dir: 'desc', show: t => fmt.pct(t.danceability == null ? null : t.danceability * 100) },
  duration: { label: 'Duration', head: 'Length', show: t => fmt.duration(t.duration_ms) },
  year: { label: 'Year', head: 'Year', dir: 'desc', show: t => t.recording_year || '—' },
  added: { label: 'Date added', head: 'Added', dir: 'desc', show: t => day(t.added_at) },
  analyzed: { label: 'Date analyzed', head: 'Analyzed', dir: 'desc', show: t => day(t.analyzed_at) },
  analysis: { label: 'Analysis' },
  curation: { label: 'Curation', head: 'Curation', show: t => (t.curation_status && t.curation_status !== 'none' ? CURATION[t.curation_status] : '—') },
}

export const EMPTY = {
  bpmMin: '', bpmMax: '', lenMin: '', lenMax: '', role: '',
  camelot: [], decade: [], genre: [], mood: [], tag: [], artist: [], album: [], playlist: [], analysis: [], curation: [],
}
const LISTS = Object.keys(EMPTY).filter(key => Array.isArray(EMPTY[key]))

/** Saved filters may come from another version: keep only what this one understands. */
export function sane(saved) {
  return Object.fromEntries(Object.entries(EMPTY).map(([key, empty]) => {
    const value = saved?.[key]
    return [key, Array.isArray(empty) ? (Array.isArray(value) ? value.map(String) : empty) : typeof value === 'string' ? value : empty]
  }))
}

const number = text => (text !== '' && Number.isFinite(Number(text)) ? Number(text) : null)

export function filterParams({ q, f }) {
  const p = new URLSearchParams()
  const put = (key, value) => { if (value !== null && value !== '') p.append(key, value) }
  put('q', q.trim())
  put('bpm_min', number(f.bpmMin))
  put('bpm_max', number(f.bpmMax))
  const ms = text => (number(text) === null ? null : Math.round(number(text) * 60000))
  put('duration_min', ms(f.lenMin))
  put('duration_max', ms(f.lenMax))
  put('role', f.role)
  for (const key of LISTS) for (const value of f[key]) p.append(key, value)
  return p
}

const span = (min, max, unit) => (min && max ? `${min}–${max} ${unit}` : min ? `≥ ${min} ${unit}` : `≤ ${max} ${unit}`)

/** "Bonobo", or "Bonobo +2": one line whatever the choice. */
export const summary = (values, name = v => v) => (values.length > 1 ? `${name(values[0])} +${values.length - 1}` : values.length ? name(values[0]) : '')

/** Active filters in the order the sheet lists them: [key, label, the fields that clear it]. */
export function activeFilters(f, playlistName) {
  const names = { decade: v => `${v}s`, analysis: v => STATES[v], curation: v => CURATION[v], playlist: playlistName }
  const list = key => f[key].length > 0 && [key, summary(f[key], names[key]), { [key]: [] }]
  return [
    (f.bpmMin || f.bpmMax) && ['bpm', span(f.bpmMin, f.bpmMax, 'BPM'), { bpmMin: '', bpmMax: '' }],
    (f.lenMin || f.lenMax) && ['length', span(f.lenMin, f.lenMax, 'min'), { lenMin: '', lenMax: '' }],
    list('camelot'), list('decade'), list('genre'), list('mood'), list('tag'), list('artist'), list('album'),
    f.role && ['role', ROLES.find(r => r[0] === f.role)?.[1] || f.role, { role: '' }],
    list('playlist'), list('curation'), list('analysis'),
  ].filter(Boolean)
}
