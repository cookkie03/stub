import { useState } from 'react'
import { IconX } from './icons.jsx'

const RELEASE = {
  id: '2026-12-23-sets',
  date: '2026-12-23',
  label: 'Dec 23',
  notes: [
    'The new Sets tab builds a playlist from your analyzed library, in an order meant to mix well. Say what it should sound like with playlists, tags or a sentence.',
    'Nothing reaches Spotify until you confirm. Settings is now the gear at the end of the bar.',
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
