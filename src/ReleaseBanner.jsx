import { useState } from 'react'
import { IconX } from './icons.jsx'

const RELEASE = {
  id: '2026-12-20-settings-navigation',
  date: '2026-12-20',
  label: 'Dec 20',
  notes: [
    'The Settings tabs sit directly under the main navigation. Open these release notes at the bottom of the screen.',
    'Find playlists with a suggested role in Settings. Confirm the role or choose another without losing your place.',
    'The Library keeps its scroll position when you open a track or sync. Filter fields keep focus while you type.',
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
