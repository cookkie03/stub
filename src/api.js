// Thin fetch wrapper: JSON in/out, CSRF header on every mutation, readable errors.

export class ApiError extends Error {
  constructor(status, detail) {
    super(detail || `Error ${status}`)
    this.status = status
  }
}

const NO_REPLY = 'Stub can’t be reached: check your connection.'

export async function api(path, { method = 'GET', body, signal } = {}) {
  const headers = { Accept: 'application/json' }
  if (method !== 'GET') headers['X-Curator-CSRF'] = '1'
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const response = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body), credentials: 'same-origin', signal })
    .catch(err => { throw err.name === 'AbortError' ? err : new ApiError(0, NO_REPLY) })  // the browser's own words are "Failed to fetch"
  const text = await response.text()
  const data = text ? safeJson(text) : null
  if (!response.ok) throw new ApiError(response.status, data?.detail || text)
  return data
}

function safeJson(text) {
  try { return JSON.parse(text) } catch { return { detail: text } }
}

export const fmt = {
  bpm: v => (v ? v.toFixed(1) : '—'),
  lufs: v => (v || v === 0 ? v.toFixed(1) : '—'),
  pct: v => (v || v === 0 ? `${Math.round(v)}%` : '—'),
  fit: v => (v === undefined || v === null ? '' : v < 1 ? '<1%' : `${Math.round(v)}%`),  // a figure rounded to nothing is still a match
  duration: ms => (ms ? `${Math.floor(ms / 60000)}:${String(Math.round((ms % 60000) / 1000)).padStart(2, '0')}` : '—'),
  ago: iso => {
    if (!iso) return 'never'
    const s = (Date.now() - new Date(iso).getTime()) / 1000
    if (s < 60) return 'just now'
    if (s < 3600) return `${Math.round(s / 60)} min ago`
    if (s < 86400) return `${Math.round(s / 3600)} h ago`
    return `${Math.round(s / 86400)} d ago`
  },
}
