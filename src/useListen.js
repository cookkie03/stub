import { useCallback, useEffect, useRef, useState } from 'react'
import { prepareSnippet } from './deck/useSnippet.js'

/** One 30 s snippet at a time, streamed like the Deck's and never stored. */
export function useListen(notify) {
  const [playing, setPlaying] = useState(null)
  const audio = useRef(null)
  useEffect(() => () => { audio.current?.pause(); audio.current = null }, [])
  const toggle = useCallback((id, trackId) => {
    audio.current?.pause()
    if (playing === id) { setPlaying(null); return }
    prepareSnippet(trackId)
    const a = new Audio(`/api/tracks/${encodeURIComponent(trackId)}/snippet`)
    audio.current = a
    a.onended = () => setPlaying(p => (p === id ? null : p))
    setPlaying(id)
    a.play().catch(() => {
      if (audio.current !== a || a.paused === false) return
      setPlaying(p => (p === id ? null : p))
      if (a.error) notify('No snippet for this track yet', 'error')
    })
  }, [playing, notify])
  return [playing, toggle]
}
