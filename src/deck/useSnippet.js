import { useCallback, useEffect, useRef, useState } from 'react'

// Sound for the deck (D038, D041). One shared <audio> element, so once the tap that turns the
// sound on has unlocked playback (iOS, Chrome), every later card starts on its own. The snippet
// is 30 s streamed by the backend and never stored. Muted is the default and the choice persists
// across cards, reloads and logins; while muted nothing streams.

const KEY = 'deck.sound'
const snippetUrl = id => `/api/tracks/${encodeURIComponent(id)}/snippet`
let shared = null
const audioEl = () => {
  if (!shared) { shared = new Audio(); shared.preload = 'auto' }
  return shared
}

export function prepareSnippet(trackId) {
  if (!trackId) return
  fetch(`${snippetUrl(trackId)}/prepare`, { method: 'POST', headers: { 'X-Curator-CSRF': '1' }, credentials: 'same-origin' }).catch(() => {})
}

// status: 'off' | 'loading' | 'playing' | 'paused' | 'ended' | 'unavailable'
/** @param {any} current @param {any} next @param {{ onNext?: () => void, onPrevious?: () => void }} [media] */
export function useSnippet(current, next, { onNext, onPrevious } = {}) {
  const [auto, setAuto] = useState(() => localStorage.getItem(KEY) === 'on')
  const [status, setStatus] = useState('off')
  const [progress, setProgress] = useState(0)
  const trackRef = useRef(null)
  const handlers = useRef({ onNext, onPrevious })
  handlers.current = { onNext, onPrevious }

  const play = useCallback(trackId => {
    const a = audioEl()
    trackRef.current = trackId
    setProgress(0)
    setStatus('loading')
    if (!a.src.endsWith(snippetUrl(trackId))) a.src = snippetUrl(trackId)
    else a.currentTime = 0
    a.play().catch(err => {
      if (trackRef.current !== trackId) return
      // NotAllowedError: the browser wants a tap first; the button shows "play" again.
      setStatus(err?.name === 'NotAllowedError' ? 'paused' : 'unavailable')
    })
  }, [])

  const stop = useCallback(() => {
    const a = audioEl()
    trackRef.current = null
    a.pause()
    a.removeAttribute('src')
    a.load()
    setStatus('off')
    setProgress(0)
  }, [])

  // Element events -> status. Bound once; they read the track the element is playing.
  useEffect(() => {
    const a = audioEl()
    const on = {
      playing: () => setStatus('playing'),
      waiting: () => setStatus('loading'),
      pause: () => setStatus(s => (s === 'playing' || s === 'loading' ? 'paused' : s)),
      ended: () => setStatus('ended'),
      error: () => { if (trackRef.current) setStatus('unavailable') },
      timeupdate: () => setProgress(a.duration ? a.currentTime / a.duration : 0),
    }
    for (const [k, fn] of Object.entries(on)) a.addEventListener(k, fn)
    return () => {
      for (const [k, fn] of Object.entries(on)) a.removeEventListener(k, fn)
      a.pause()
    }
  }, [])

  // A new top card: play it when auto-listen is on, and warm the URL of the one behind it.
  const id = current?.track_id
  const available = !!current?.has_snippet
  useEffect(() => {
    if (id && auto && available) play(id)  // swaps the source: the element stays unlocked
    else if (trackRef.current) stop()
    if (id && !available) setStatus('unavailable')
    else if (id && !auto) setStatus('off')
    if (auto && next?.has_snippet) prepareSnippet(next.track_id)
  }, [id]) // eslint-disable-line react-hooks/exhaustive-deps

  // Lock-screen and headphone controls: next = later, previous = undo.
  useEffect(() => {
    const ms = navigator.mediaSession
    if (!ms || !current) return undefined
    ms.metadata = new window.MediaMetadata({
      title: current.title, artist: current.artists, album: current.album_name || '',
      artwork: current.album_artwork_url ? [{ src: current.album_artwork_url, sizes: '640x640' }] : [],
    })
    const set = (action, fn) => { try { ms.setActionHandler(action, fn) } catch { /* unsupported action */ } }
    set('play', () => audioEl().play())
    set('pause', () => audioEl().pause())
    set('nexttrack', () => handlers.current.onNext?.())
    set('previoustrack', () => handlers.current.onPrevious?.())
    return () => { for (const a of ['play', 'pause', 'nexttrack', 'previoustrack']) set(a, null) }
  }, [current])

  // The sound button: muted <-> sound on, for this card and every later one.
  const toggle = useCallback(() => {
    const playable = id && available && status !== 'unavailable'
    if (!auto) {
      localStorage.setItem(KEY, 'on')
      setAuto(true)
      if (playable) play(id)
      if (next?.has_snippet) prepareSnippet(next.track_id)
      return true
    }
    // Sound is on but the browser held playback back until a tap: this tap plays instead of muting.
    if (playable && status === 'paused') { audioEl().play().catch(() => {}); return true }
    localStorage.setItem(KEY, 'off')
    setAuto(false)
    stop()
    if (id && !available) setStatus('unavailable')
    return true
  }, [id, available, next, auto, status, play, stop])

  return { auto, status, progress, toggle }
}

// One track, played on demand (Library detail). Same shared element, so it never overlaps the deck.
export function useTrackSnippet(trackId, available) {
  const [status, setStatus] = useState('off')
  const [progress, setProgress] = useState(0)
  const mine = useRef(false)

  useEffect(() => {
    const a = audioEl()
    const own = fn => () => { if (mine.current) fn() }
    const on = {
      playing: own(() => setStatus('playing')),
      waiting: own(() => setStatus('loading')),
      pause: own(() => setStatus(s => (s === 'ended' ? s : 'paused'))),
      ended: own(() => setStatus('ended')),
      error: own(() => setStatus('unavailable')),
      timeupdate: own(() => setProgress(a.duration ? a.currentTime / a.duration : 0)),
    }
    for (const [k, fn] of Object.entries(on)) a.addEventListener(k, fn)
    return () => {
      for (const [k, fn] of Object.entries(on)) a.removeEventListener(k, fn)
      if (mine.current) { a.pause(); a.removeAttribute('src'); a.load() }
      mine.current = false
      setStatus('off')
      setProgress(0)
    }
  }, [trackId])

  const toggle = useCallback(() => {
    if (!trackId || !available || status === 'unavailable') return false
    const a = audioEl()
    if (status === 'playing' || status === 'loading') { a.pause(); return true }
    if (status === 'paused') { a.play().catch(() => {}); return true }
    mine.current = true
    a.src = snippetUrl(trackId)
    setStatus('loading')
    setProgress(0)
    a.play().catch(err => setStatus(err?.name === 'NotAllowedError' ? 'paused' : 'unavailable'))
    return true
  }, [trackId, available, status])

  return { auto: true, status, progress, toggle }
}
