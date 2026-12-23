import { useState } from 'react'
import { IconX } from './icons.jsx'

const RELEASE = {
  id: '2026-12-23-doubles',
  date: '2026-12-23',
  label: 'Dec 23',
  notes: [
    'The new Doubles tab finds tracks that sit in more than one playlist, or twice in the same one. You choose which copies stay.',
    'Nothing leaves Spotify before you review it, and removed copies can be put back.',
  ],
}
const DISMISSED_RELEASE = 'stub.release.dismissed'

export default function ReleaseBanner() {
  const [dismissed, setDismissed] = useState(() => {
    try { return localStorage.getItem(DISMISSED_RELEASE) === RELEASE.id } catch { return false }
  })

  if (dismissed) return null

  function dismiss() {
    setDismissed(true)
    try { localStorage.setItem(DISMISSED_RELEASE, RELEASE.id) } catch { /* private mode: dismiss for this visit */ }
  }

  return <aside className="release-banner" aria-label="Stub changelog">
    <details>
      <summary>What’s new <time dateTime={RELEASE.date}>{RELEASE.label}</time></summary>
      <ul>{RELEASE.notes.map(note => <li key={note}>{note}</li>)}</ul>
    </details>
    <button className="btn ghost release-dismiss" type="button" aria-label="Dismiss this release" onClick={dismiss}><IconX size={18} /></button>
  </aside>
}
