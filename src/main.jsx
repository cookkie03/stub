import { useCallback, useEffect, useState } from 'react'
import { Logo } from './Logo.jsx'
import { createRoot } from 'react-dom/client'
import { api, fmt } from './api.js'
import Deck from './deck/Deck.jsx'
import { IconGear, IconSync } from './icons.jsx'
import Doubles from './Doubles.jsx'
import Library from './Library.jsx'
import OfflineNotices from './offline/Notices.jsx'
import { on, useNet } from './offline/net.js'
import { flush, openFor } from './offline/outbox.js'
import { watchUpdates } from './offline/updates.js'
import ReleaseBanner from './ReleaseBanner.jsx'
import Sets from './Sets.jsx'
import Settings, { Connect } from './Settings.jsx'
import './styles.css'

const TABS = [['board', 'Deck'], ['library', 'Library'], ['sets', 'Sets'], ['doubles', 'Doubles'], ['settings', 'Settings']]

function useHashRoute() {
  const read = () => (window.location.hash.replace('#', '') || 'board')
  const [route, setRoute] = useState(read)
  useEffect(() => {
    const onHash = () => setRoute(read())
    window.addEventListener('hashchange', onHash)
    onHash()
    return () => window.removeEventListener('hashchange', onHash)
  }, [])
  return route
}

// Mark: a cloakroom stub with its punched notch.
// Same drawing as public/icon.svg: a punched stub crossed edge to edge by a diagonal wristband.

function App() {
  const route = useHashRoute()
  const [session, setSession] = useState(null)
  const [overview, setOverview] = useState(null)
  const [toast, setToast] = useState(null)
  const [error, setError] = useState(null)
  const { up } = useNet()
  const [returns, setReturns] = useState(0)  // times the server came back while an older copy was on screen
  const [syncing, setSyncing] = useState(false)
  const [revision, setRevision] = useState(0)

  // `action`: { label, run }, one thing to do about it (Undo). It stays up longer.
  const notify = useCallback((message, tone = 'info', action = null) => {
    setToast({ message, tone, action, id: Date.now() })
  }, [])
  useEffect(() => {
    if (!toast) return undefined
    const timer = toast.leaving ? setTimeout(() => setToast(null), 200)
      : setTimeout(() => setToast(t => t && { ...t, leaving: true }), toast.action ? 9000 : toast.tone === 'error' ? 5200 : 3600)
    return () => clearTimeout(timer)
  }, [toast])

  const loadOverview = useCallback(async () => {
    try { setOverview(await api('/api/overview')) } catch { setOverview(null) }
    flush()  // whatever a failing server left behind
  }, [])

  // Who is using Stub decides whose copies and decisions these are, so nothing is sent before this is known.
  const loadSession = useCallback(async () => {
    try {
      const now = await api('/api/session')
      await openFor(now.user?.spotify_id)
      setSession(now)
      setError(e => (e?.lost ? null : e))
    } catch (err) { setError(err.status === 0 ? { lost: true, message: err.message } : err.message) }
    await flush()
  }, [])
  useEffect(() => {
    let old = false
    const stop = [
      on('net', now => { if (now.up) { flush(); if (old) setReturns(n => n + 1) } old = Boolean(now.savedAt) }),
      on('login', loadSession),
      on('saved', n => notify(n === 1 ? 'Back online: 1 decision saved' : `Back online: ${n} decisions saved`)),
    ]
    const check = () => { if (!document.hidden) loadSession() }
    window.addEventListener('online', check)
    document.addEventListener('visibilitychange', check)
    return () => { stop.forEach(end => end()); window.removeEventListener('online', check); document.removeEventListener('visibilitychange', check) }
  }, [loadSession, notify])
  useEffect(() => {  // no event says that the server can be reached again, so ask
    if (up) return undefined
    const timer = setInterval(() => { if (navigator.onLine) loadSession() }, 10000)
    return () => clearInterval(timer)
  }, [up, loadSession])

  useEffect(() => {
    loadSession()
    const params = new URLSearchParams(window.location.search)
    if (params.get('spotify_error')) {
      setError('Spotify denied access. Try again whenever you like.')
      window.history.replaceState(null, '', window.location.pathname + window.location.hash)
    }
  }, [loadSession])

  useEffect(() => {
    if (!session?.user) return undefined
    loadOverview()
    const timer = setInterval(loadOverview, 20000)
    return () => clearInterval(timer)
  }, [session, loadOverview, revision])

  async function runSync() {
    if (!up) { notify('Syncing with Spotify needs the connection', 'error'); return }
    setSyncing(true)
    try {
      const result = await api('/api/sync', { method: 'POST' })
      notify(`Sync done · ${result.new_tracks} new tracks · ${result.playlists_changed} playlists updated · ${result.proposals_created} proposals`)
      setRevision(r => r + 1)
    } catch (err) {
      notify(`Sync failed: ${err.message}`, 'error')
    } finally {
      setSyncing(false)
      loadOverview()
    }
  }

  const section = TABS.find(([id]) => id === route)?.[1] || 'Deck'
  useEffect(() => { document.title = session && !session.user ? 'Connect · Stub' : `${section} · Stub` }, [section, session])

  const connected = Boolean(overview) || Boolean(session?.user)
  const last = overview?.last_sync
  const syncVersion = last?.completed_at && `${last.completed_at}#${returns}`
  const queue = overview?.audio_queue || {}
  const queued = (queue.queued || 0) + (queue.streaming || 0)

  return <div className="shell">
    {(connected || !session) && <header className="topbar">
      <div className="brand"><Logo /><span>Stub</span></div>
      {connected && <nav className="tabs" aria-label="Sections">
        {TABS.map(([id, label]) => <a key={id} href={`#${id}`} className={`${route === id ? 'on' : ''} ${id === 'settings' ? 'gear' : ''}`} aria-current={route === id ? 'page' : undefined}
          aria-label={id === 'settings' ? label : undefined} title={id === 'settings' ? label : undefined}>{id === 'settings' ? <IconGear size={20} /> : label}</a>)}
      </nav>}
      {connected && <div className="status">
        <span className="status-text" title={last?.error || ''}>
          Sync {syncing ? 'running…' : fmt.ago(last?.completed_at || last?.started_at)}
          {' · '}Analyzed <span className="num">{queue.analyzed || 0}</span>{queued ? <span className="faint"> · {queued} queued</span> : null}</span>
        <button type="button" className={`sync ${syncing || last?.status === 'running' ? 'busy' : last?.status === 'failed' ? 'err' : ''}`}
          onClick={runSync} disabled={syncing} aria-label={syncing ? 'Syncing' : `Sync now (last: ${fmt.ago(last?.completed_at || last?.started_at)})`}>
          <IconSync size={20} /><i className="sync-dot" aria-hidden="true" /></button>
      </div>}
    </header>}
    <div className="notices">
      {connected && !['Deck', 'Doubles'].includes(section) ? <h1 className="sr-only">{section}</h1> : null}
      {connected && <span className="sr-only" role="status">{syncing || last?.status === 'running' ? 'Sync running' : last?.status === 'failed' ? 'The last sync failed' : ''}</span>}
      <OfflineNotices />
      {error && !error.lost && <div className="banner" role="alert"><span>{error}</span><button className="btn ghost" onClick={() => setError(null)}>Close</button></div>}
    </div>
    <main className={`main ${route === 'library' && connected ? 'library-route' : route !== 'library' && route !== 'settings' ? 'deck-route' : ''}`}>
      {session === null && !error ? <div className="empty"><div className="skeleton" style={{ width: 280, height: 18 }} /></div>
        : !connected && session ? <Connect session={session} onConnected={() => window.location.reload()} notify={notify} />
          : route === 'library' ? <Library notify={notify} syncVersion={syncVersion} />
            : route === 'doubles' ? <Doubles notify={notify} syncVersion={syncVersion} />
            : route === 'sets' ? <Sets notify={notify} syncVersion={syncVersion} />
            : route === 'settings' ? <Settings notify={notify} session={session} syncVersion={syncVersion} onChange={() => setRevision(r => r + 1)} />
              : <Deck key={revision} notify={notify} onApplied={() => setRevision(r => r + 1)} onSync={runSync} syncing={syncing} overview={overview} />}
    </main>
    {connected && (route === 'library' || route === 'settings') && <ReleaseBanner />}
    {toast && <div className={`toast ${toast.tone} ${toast.leaving ? 'leaving' : ''}`} role="status" key={toast.id}
      onClick={() => setToast(t => t && { ...t, leaving: true })}><span>{toast.message}</span>
      {toast.action ? <button type="button" onClick={toast.action.run}>{toast.action.label}</button> : null}</div>}
  </div>
}

createRoot(document.getElementById('root')).render(<App />)

// The PWA shell opens offline (offline/sw.js). Only in the built app: the dev server reloads itself.
if (import.meta.env.PROD && 'serviceWorker' in navigator) watchUpdates()
