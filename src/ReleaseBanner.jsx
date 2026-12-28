import { useState } from 'react'
import { IconX } from './icons.jsx'

const RELEASE = {
  id: '2026-12-28-settings-undo',
  date: '2026-12-28',
  label: 'Dec 28',
  notes: [
    'Changed something in Settings by mistake? The message that confirms it now has an Undo button.',
    'Settings no longer shows account codes as author names, and long lists of authors are no longer cut off.',
    'Sets builds a playlist from your analyzed library, in an order meant to mix well. Say what it should sound like with playlists, tags or a sentence.',
    'Doubles finds tracks that sit in more than one playlist, or twice in the same one. You choose which copies stay, and removed ones can be put back.',
    'The Deck suggests up to three Targets for each track, can review tracks already in a Target, and keeps a history you can undo.',
    'Rejecting a track can also remove it from its source or skip it everywhere. You choose the default.',
    'You can read and decide without a connection. Decisions wait on this device and are sent when Stub is reachable again.',
    'The Library has more filters and orders, and your feedback on a track improves the suggestions.',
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
