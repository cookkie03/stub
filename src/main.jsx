import { useCallback, useEffect, useState } from 'react'
import { Logo } from './Logo.jsx'
import { createRoot } from 'react-dom/client'
import { api, fmt } from './api.js'
import Deck from './deck/Deck.jsx'
import { IconSync } from './icons.jsx'
import Doubles from './Doubles.jsx'
import Library from './Library.jsx'
import ReleaseBanner from './ReleaseBanner.jsx'
import Settings, { Connect } from './Settings.jsx'
import './styles.css'

const TABS = [['board', 'Deck'], ['library', 'Library'], ['doubles', 'Doubles'], ['settings', 'Settings']]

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

function useOnline() {
  const [online, setOnline] = useState(() => navigator.onLine)
  useEffect(() => {
    const on = () => setOnline(navigator.onLine)
    window.addEventListener('online', on)
    window.addEventListener('offline', on)
    return () => { window.removeEventListener('online', on); window.removeEventListener('offline', on) }
  }, [])
  return online
}

function App() {
  const route = useHashRoute()
  const [session, setSession] = useState(null)
  const [overview, setOverview] = useState(null)
  const [toast, setToast] = useState(null)
  const [error, setError] = useState(null)
  const online = useOnline()
  const [syncing, setSyncing] = useState(false)
  const [revision, setRevision] = useState(0)

  const notify = useCallback((message, tone = 'info') => {
    setToast({ message, tone, id: Date.now() })
  }, [])
  useEffect(() => {
    if (!toast) return undefined
    const timer = setTimeout(() => setToast(null), 5200)
    return () => clearTimeout(timer)
  }, [toast])

  const loadOverview = useCallback(async () => {
    try { setOverview(await api('/api/overview')) } catch { setOverview(null) }
  }, [])

  useEffect(() => {
    api('/api/session').then(setSession).catch(err => setError(`Backend unreachable: ${err.message}`))
    const params = new URLSearchParams(window.location.search)
    if (params.get('spotify_error')) {
      setError('Spotify denied access. Try again whenever you like.')
      window.history.replaceState(null, '', window.location.pathname + window.location.hash)
    }
  }, [])

  useEffect(() => {
    if (!session?.user) return undefined
    loadOverview()
    const timer = setInterval(loadOverview, 20000)
    return () => clearInterval(timer)
  }, [session, loadOverview, revision])

  async function runSync() {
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

  const connected = Boolean(overview) || Boolean(session?.user)
  const last = overview?.last_sync
  const syncVersion = last?.completed_at
  const queue = overview?.audio_queue || {}
  const queued = (queue.queued || 0) + (queue.streaming || 0)

  return <div className="shell">
    <header className="topbar">
      <div className="brand"><Logo /><span>Stub</span></div>
      {connected && <nav className="tabs" aria-label="Sections">
        {TABS.map(([id, label]) => <a key={id} href={`#${id}`} className={route === id ? 'on' : ''} aria-current={route === id ? 'page' : undefined}>{label}</a>)}
      </nav>}
      {connected && <div className="status" aria-live="polite">
        <span className="status-text" title={last?.error || ''}>
          Sync {syncing ? 'running…' : fmt.ago(last?.completed_at || last?.started_at)}
          {' · '}Analyzed <span className="num">{queue.analyzed || 0}</span>{queued ? <span className="faint"> · {queued} queued</span> : null}</span>
        <button type="button" className={`sync ${syncing || last?.status === 'running' ? 'busy' : last?.status === 'failed' ? 'err' : ''}`}
          onClick={runSync} disabled={syncing} aria-label={syncing ? 'Syncing' : `Sync now (last: ${fmt.ago(last?.completed_at || last?.started_at)})`}>
          <IconSync size={20} /><i className="sync-dot" aria-hidden="true" /></button>
      </div>}
    </header>
    <main className={`main ${route === 'library' && connected ? 'library-route' : route !== 'library' && route !== 'settings' ? 'deck-route' : ''}`}>
      {!online && <div className="banner info" role="status"><span>You’re offline. Decisions and syncs wait for the connection.</span></div>}
      {error && online && <div className="banner" role="alert"><span>{error}</span><button className="btn ghost" onClick={() => setError(null)}>Close</button></div>}
      {session === null && !error ? <div className="empty"><div className="skeleton" style={{ width: 280, height: 18 }} /></div>
        : !connected && session ? <Connect session={session} onConnected={() => window.location.reload()} notify={notify} />
          : route === 'library' ? <Library notify={notify} syncVersion={syncVersion} />
            : route === 'doubles' ? <Doubles notify={notify} syncVersion={syncVersion} />
            : route === 'settings' ? <Settings notify={notify} session={session} syncVersion={syncVersion} onChange={() => setRevision(r => r + 1)} />
              : <Deck key={revision} notify={notify} onApplied={() => setRevision(r => r + 1)} onSync={runSync} syncing={syncing} />}
    </main>
    <ReleaseBanner />
    {toast && <div className={`toast ${toast.tone}`} role="status" key={toast.id}>{toast.message}</div>}
  </div>
}

createRoot(document.getElementById('root')).render(<App />)

// The PWA shell opens offline (public/sw.js). Only in the built app: the dev server reloads itself.
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => { navigator.serviceWorker.register('/sw.js').catch(() => {}) })
}
