import { useEffect, useMemo, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import './styles.css'

async function request(path, options) {
  const response = await fetch(path, options)
  if (!response.ok) throw new Error(await response.text())
  return response.json()
}

function App() {
  const [playlists, setPlaylists] = useState([])
  const [proposals, setProposals] = useState([])
  const [filter, setFilter] = useState('Tutte')
  const [query, setQuery] = useState('')
  const [notice, setNotice] = useState('Caricamento della coda locale…')
  const [session, setSession] = useState(null)
  const [profiles, setProfiles] = useState([])
  const upload = useRef()

  async function refresh(clearNotice = true) {
    try {
      const data = await request('/api/bootstrap')
      setPlaylists(data.playlists)
      setProposals(data.proposals.map(item => ({ ...item, tags: item.tags.split(',') })))
      if (clearNotice) setNotice('')
    } catch {
      setNotice('Backend non disponibile: avvia il servizio Python o Docker Compose.')
    }
  }
  async function loadIdentity() {
    const [current, known] = await Promise.all([request('/api/session'), request('/api/profiles')])
    setSession(current)
    setProfiles(known.profiles)
  }
  useEffect(() => { refresh(); loadIdentity().catch(() => {}) }, [])

  const activeDestinations = playlists.filter(item => item.enabled).map(item => item.name)
  const visible = useMemo(() => proposals.filter(item =>
    (filter === 'Tutte' || item.source === filter) &&
    `${item.title} ${item.artist} ${item.tags.join(' ')}`.toLowerCase().includes(query.toLowerCase()),
  ), [filter, proposals, query])
  const approved = proposals.filter(item => item.status === 'approved' && !item.applied_at).length

  async function togglePlaylist(item) {
    await request(`/api/playlists/${item.id}`, { method: 'PATCH', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ enabled: !item.enabled }) })
    refresh()
  }
  async function patchProposal(id, patch) {
    await request(`/api/proposals/${id}`, { method: 'PATCH', headers: { 'content-type': 'application/json' }, body: JSON.stringify(patch) })
    refresh()
  }
  async function applyApproved() {
    const result = await request('/api/proposals/apply', { method: 'POST' })
    setNotice(result.applied ? `${result.applied} modifiche registrate nella coda locale. Spotify sarà chiamato dopo OAuth.` : 'Non ci sono nuove proposte approvate.')
    refresh(false)
  }
  async function uploadAudio(event) {
    const file = event.target.files?.[0]
    if (!file) return
    const body = new FormData(); body.append('file', file)
    const result = await request('/api/audio', { method: 'POST', body })
    setNotice(`File analizzato: proposta ${result.classification} (${result.confidence}%).`)
    event.target.value = ''
    refresh(false)
  }
  async function syncSpotify() {
    try {
      setNotice('Sync Spotify in corso: libreria e playlist vengono lette, senza modifiche remote…')
      const result = await request('/api/sync', { method: 'POST' })
      setNotice(`Sync completato: ${result.saved_tracks} brani salvati, ${result.playlists} playlist, ${result.playlist_items} elementi playlist.`)
    } catch (error) { setNotice(`Sync non disponibile: ${error.message}`) }
  }
  async function activateProfile(spotifyId) {
    await request(`/api/profiles/${spotifyId}/activate`, { method: 'POST' })
    loadIdentity()
  }
  async function logout() {
    await request('/auth/logout', { method: 'POST' })
    loadIdentity()
  }

  return <main className="app-shell">
    <aside className="rail"><div><div className="brand">Curation</div><p>La tua musica, meglio.</p></div><nav><button>▥ <span>Libreria</span></button><button>▤ <span>Playlist</span></button><button className="active">▣ <span>Coda di revisione</span><b>{proposals.length}</b></button><button>⚙ <span>Regole</span></button></nav><em>“Musica in ordine.<br/>Più spazio a ciò che conta.”</em></aside>
    <section className="destinations"><header><h2>Playlist di destinazione</h2><button className="icon" title="Prossimamente: crea playlist">＋</button></header><p className="helper">Spunta quelle che vuoi mantenere e riempire.</p><div className="destination-list">{playlists.map((item, index) => <label className="destination" key={item.id}><input type="checkbox" checked={Boolean(item.enabled)} onChange={() => togglePlaylist(item)} /><div className={`cover cover-${index}`}>{item.name.slice(0, 1)}</div><span><strong>{item.name}</strong><small>{item.detail}</small></span></label>)}</div></section>
    <section className="workspace"><header className="workspace-header"><div><h1>Coda di revisione</h1><p>Rivedi i brani proposti e scegli dove aggiungerli.</p></div><div className="header-actions">{session?.user ? <><select className="profile" aria-label="Profilo Spotify attivo" value={session.user.spotify_id} onChange={event => activateProfile(event.target.value)}>{profiles.map(profile => <option key={profile.spotify_id} value={profile.spotify_id}>{profile.display_name}</option>)}</select><button className="secondary" onClick={logout}>Esci</button><button className="secondary" onClick={syncSpotify}>Sync Spotify</button></> : <a className="spotify-login" href={session?.configured ? '/auth/login' : undefined} onClick={event => { if (!session?.configured) { event.preventDefault(); setNotice('Aggiungi le credenziali Spotify e la Redirect URI HTTPS in .env.') } }}>Accedi con Spotify</a>}<button className="secondary" onClick={() => upload.current.click()}>Importa audio locale</button><input ref={upload} className="file-input" type="file" accept="audio/*,.wav,.flac,.m4a,.ogg" onChange={uploadAudio} /><button className="apply" onClick={applyApproved}>Applica le modifiche approvate ({approved})</button></div></header>
      <div className="toolbar"><label>Playlist di origine<select value={filter} onChange={event => setFilter(event.target.value)}><option>Tutte</option>{[...new Set(proposals.map(item => item.source))].map(source => <option key={source}>{source}</option>)}</select></label><label>Cerca<input value={query} onChange={event => setQuery(event.target.value)} placeholder="Cerca brani..." /></label></div>
      {notice && <div className="notice">{notice}</div>}
      <div className="table"><div className="table-head"><span>Brano</span><span>Origine</span><span>Tag</span><span>Playlist proposta</span><span>Confidenza</span><span>Decisione</span></div>{visible.map((item, index) => <article className={`track ${item.status}`} key={item.id}><div className="track-info"><div className={`art art-${index % 6}`}></div><span><strong>{item.title}</strong><small>{item.artist}</small></span></div><span className="source">{item.source}</span><div className="tags">{item.tags.map(tag => <i key={tag}>{tag}</i>)}</div><select value={activeDestinations.includes(item.destination) ? item.destination : ''} onChange={event => patchProposal(item.id, { destination: event.target.value })}><option value="">Nessuna destinazione</option>{activeDestinations.map(name => <option key={name}>{name}</option>)}</select><strong className="confidence">{item.confidence}%</strong><div className="actions"><label className={item.status === 'approved' ? 'chosen' : ''}><input type="radio" name={`decision-${item.id}`} aria-label={`Approva ${item.title}`} checked={item.status === 'approved'} onChange={() => patchProposal(item.id, { status: 'approved' })} />✓</label><label className={item.status === 'rejected' ? 'rejected' : ''}><input type="radio" name={`decision-${item.id}`} aria-label={`Rifiuta ${item.title}`} checked={item.status === 'rejected'} onChange={() => patchProposal(item.id, { status: 'rejected' })} />×</label></div></article>)}</div></section>
  </main>
}
createRoot(document.getElementById('root')).render(<App />)
