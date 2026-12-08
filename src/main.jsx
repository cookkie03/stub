import { useCallback, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { api, fmt } from './api.js'
import Board from './Board.jsx'
import Library from './Library.jsx'
import Settings, { Connect } from './Settings.jsx'
import './styles.css'

const TABS = [['board', 'Board'], ['library', 'Libreria'], ['settings', 'Impostazioni']]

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

function Logo() {
  return <svg width="22" height="22" viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="7" fill="#1b1d22" /><path d="M8 20h3V12H8zm6.5 4h3V8h-3zM21 18h3v-4h-3z" fill="#ffb547" /></svg>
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
      <div className="brand"><Logo /><span>CURATOR</span></div>
      <nav className="tabs" aria-label="Sezioni">
        {TABS.map(([id, label]) => <a key={id} href={`#${id}`} className={route === id ? 'on' : ''} aria-current={route === id ? 'page' : undefined}>{label}</a>)}
      </nav>
      <div className="spacer" />
      {connected && <div className="status" aria-live="polite">
        <span title={last?.error || ''}><i className={`dot ${syncing || last?.status === 'running' ? 'busy' : last?.status === 'failed' ? 'err' : last ? 'ok' : ''}`} />
          <span className="long">Sync </span>{syncing ? 'in corso…' : fmt.ago(last?.completed_at || last?.started_at)}</span>
        <span><i className={`dot ${queued ? 'busy' : 'ok'}`} /><span className="long">Analisi </span><span className="num">{queue.analyzed || 0}</span>
          {queued ? <span className="faint"> · {queued} in coda</span> : null}</span>
        <button className="btn" onClick={runSync} disabled={syncing}>{syncing ? 'Sync…' : 'Sync'}</button>
      </div>}
    </header>
    <main style={{ minHeight: 0, display: 'grid' }}>
      {error && <div className="banner" role="alert"><span>{error}</span><button className="btn ghost" onClick={() => setError(null)}>Chiudi</button></div>}
      {session === null && !error ? <div className="empty"><div className="skeleton" style={{ width: 280, height: 18 }} /></div>
        : !connected && session ? <Connect session={session} onConnected={() => window.location.reload()} notify={notify} />
          : route === 'library' ? <Library key={revision} notify={notify} />
            : route === 'settings' ? <Settings key={revision} notify={notify} session={session} onChange={() => setRevision(r => r + 1)} />
              : <Board key={revision} notify={notify} onApplied={() => setRevision(r => r + 1)} onSync={runSync} syncing={syncing} />}
    </main>
    {toast && <div className={`toast ${toast.tone}`} role="status" key={toast.id}>{toast.message}</div>}
  </div>
}

createRoot(document.getElementById('root')).render(<App />)
