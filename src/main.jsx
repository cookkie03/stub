import { useCallback, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { api, fmt } from './api.js'
import Deck from './deck/Deck.jsx'
import { IconSync } from './icons.jsx'
import Library from './Library.jsx'
import Settings, { Connect } from './Settings.jsx'
import './styles.css'

const TABS = [['board', 'Mazzo'], ['library', 'Libreria'], ['settings', 'Impostazioni']]

function useHashRoute() {
  const read = () => (window.location.hash.replace('#', '') || 'board')
  const [route, setRoute] = useState(read)
  useEffect(() => {
    const onHash = () => setRoute(read())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])
  return route
}

// Mark: a cloakroom stub with its punched notch.
// Same drawing as public/icon.svg: a punched stub crossed edge to edge by a diagonal wristband.
const LOGO_MARK = '<defs><clipPath id="logo-t"><path d="M174 96h48a34 34 0 0 0 68 0h48a18 18 0 0 1 18 18v284a18 18 0 0 1-18 18H174a18 18 0 0 1-18-18V114a18 18 0 0 1 18-18z"/></clipPath></defs><path d="M174 96h48a34 34 0 0 0 68 0h48a18 18 0 0 1 18 18v284a18 18 0 0 1-18 18H174a18 18 0 0 1-18-18V114a18 18 0 0 1 18-18z" fill="#121212"/><g clip-path="url(#logo-t)"><g transform="rotate(-24 256 290)"><rect x="40" y="242" width="432" height="24" fill="#FF5A1F"/><rect x="40" y="266" width="432" height="24" fill="#2B47FF"/><rect x="40" y="290" width="432" height="24" fill="#B9E22E"/><rect x="40" y="314" width="432" height="24" fill="#D02A77"/></g></g>'

function Logo() {
  return <svg width="20" height="29" viewBox="154 94 204 324" aria-hidden="true" dangerouslySetInnerHTML={{ __html: LOGO_MARK }} />
}

function App() {
  const route = useHashRoute()
  const [session, setSession] = useState(null)
  const [overview, setOverview] = useState(null)
  const [toast, setToast] = useState(null)
  const [error, setError] = useState(null)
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
    api('/api/session').then(setSession).catch(err => setError(`Backend non raggiungibile: ${err.message}`))
    const params = new URLSearchParams(window.location.search)
    if (params.get('spotify_error')) {
      setError('Spotify ha negato l’accesso. Riprova quando vuoi.')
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
      notify(`Sync completato · ${result.new_tracks} nuovi brani · ${result.playlists_changed} playlist aggiornate · ${result.proposals_created} proposte`)
      setRevision(r => r + 1)
    } catch (err) {
      notify(`Sync non riuscito: ${err.message}`, 'error')
    } finally {
      setSyncing(false)
      loadOverview()
    }
  }

  const connected = Boolean(overview) || Boolean(session?.user)
  const last = overview?.last_sync
  const queue = overview?.audio_queue || {}
  const queued = (queue.queued || 0) + (queue.streaming || 0)

  return <div className="shell">
    <header className="topbar">
      <div className="brand"><Logo /><span>Curator</span></div>
      <nav className="tabs" aria-label="Sezioni">
        {TABS.map(([id, label]) => <a key={id} href={`#${id}`} className={route === id ? 'on' : ''} aria-current={route === id ? 'page' : undefined}>{label}</a>)}
      </nav>
      {connected && <div className="status" aria-live="polite">
        <span className="status-text" title={last?.error || ''}>
          Sync {syncing ? 'in corso…' : fmt.ago(last?.completed_at || last?.started_at)}
          {' · '}Analisi <span className="num">{queue.analyzed || 0}</span>{queued ? <span className="faint"> · {queued} in coda</span> : null}</span>
        <button type="button" className={`sync ${syncing || last?.status === 'running' ? 'busy' : last?.status === 'failed' ? 'err' : ''}`}
          onClick={runSync} disabled={syncing} aria-label={syncing ? 'Sync in corso' : `Sync ora (ultimo: ${fmt.ago(last?.completed_at || last?.started_at)})`}>
          <IconSync size={20} /><i className="sync-dot" aria-hidden="true" /></button>
      </div>}
    </header>
    <main className={route === 'library' || route === 'settings' ? 'main' : 'main deck-route'}>
      {error && <div className="banner" role="alert"><span>{error}</span><button className="btn ghost" onClick={() => setError(null)}>Chiudi</button></div>}
      {session === null && !error ? <div className="empty"><div className="skeleton" style={{ width: 280, height: 18 }} /></div>
        : !connected && session ? <Connect session={session} onConnected={() => window.location.reload()} notify={notify} />
          : route === 'library' ? <Library key={revision} notify={notify} />
            : route === 'settings' ? <Settings key={revision} notify={notify} session={session} onChange={() => setRevision(r => r + 1)} />
              : <Deck key={revision} notify={notify} onApplied={() => setRevision(r => r + 1)} onSync={runSync} syncing={syncing} />}
    </main>
    {toast && <div className={`toast ${toast.tone}`} role="status" key={toast.id}>{toast.message}</div>}
  </div>
}

createRoot(document.getElementById('root')).render(<App />)
