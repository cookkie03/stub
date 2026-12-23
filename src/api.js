// Thin fetch wrapper: JSON in/out, CSRF header on every mutation, readable errors.

import { net, reach, showing } from './offline/net.js'
import { catchUp } from './offline/outbox.js'
import { savedAnswer, saveAnswer } from './offline/store.js'

export class ApiError extends Error {
  constructor(status, detail) {
    super(detail || `Error ${status}`)
    this.status = status
  }
}

const NO_REPLY = 'Stub can’t be reached: check your connection.'

// Answers kept on the device, for reading without a connection (D061). Everything else needs the server.
const KEPT = [/^\/api\/(session|overview|playlists|targets|preferences|vocabulary|reviews)$/, /^\/api\/proposals\/apply\/preview$/,
  /^\/api\/proposals\?(?!.*(sort=shuffle|limit=1(&|$)))/, /^\/api\/tracks(\?|\/[^/]+(\/classification)?$)/, /^\/api\/library\/facets\//,
  /^\/api\/sets(\/(\d+(\?version=\d+)?|options))?$/]

/** @typedef {{ method?: string, body?: unknown, signal?: AbortSignal }} RequestOptions */

/**
 * `live`: only what the server says now will do, as before writing to Spotify. A kept answer carries `saved_at`.
 * @template {string} Path
 * @param {Path} path
 * @param {RequestOptions & { live?: boolean }} [options]
 * @returns {Promise<import('./answers').AnswerOf<Path>>}
 */
export function api(path, { live, ...options } = {}) {
  return !live && !options.method && KEPT.some(k => k.test(path)) ? kept(path, options) : request(path, options)
}

/** @param {string} path @param {RequestOptions} [options] @returns {Promise<any>} */
export async function request(path, { method = 'GET', body, signal } = {}) {
  const headers = { Accept: 'application/json' }
  if (method !== 'GET') headers['X-Curator-CSRF'] = '1'
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const lost = err => {
    if (err.name === 'AbortError') throw err
    reach(false)
    throw new ApiError(0, NO_REPLY)  // the browser's own words are "Failed to fetch"
  }
  const response = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body), credentials: 'same-origin', signal }).catch(lost)
  const text = await response.text().catch(lost)
  if ([502, 503, 504].includes(response.status) && !response.headers.get('content-type')?.includes('json')) lost({})  // the proxy, not Stub
  reach(true)
  const data = text ? safeJson(text) : null
  if (!response.ok) throw new ApiError(response.status, data?.detail || text)
  return data
}

// The server first; the copy on this device when it cannot be reached, or is taking so long that it probably cannot.
async function kept(path, options) {
  const asked = performance.now()
  const live = request(path, options).then(data => {
    const now = catchUp(path, data, asked)
    if (path !== '/api/session' || data.user) saveAnswer(path, now).catch(() => {})
    return now
  })
  const late = new Promise(done => { setTimeout(done, net.up ? 5000 : 1500) })
  /** @type {ApiError | null} */
  let failure = null
  const answer = await Promise.race([live, late]).catch(err => { failure = err })
  if (answer) return answer
  if (failure && failure.status !== 0) throw failure
  const saved = await savedAnswer(path)
  if (!saved) return live
  reach(false)
  showing(saved.saved_at)
  return saved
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
