import { useMemo, useState } from 'react'
import { createRoot } from 'react-dom/client'
import './styles.css'

const initialDestinations = [
  ['mākę mɜ fēəl', true, 'Festival mainstage · Golden Era'],
  ['mainstage 2.0', true, 'Festival moderno'],
  ['groove club', true, 'Club, house e groove'],
  ['slow burn', true, 'Elettronica emotiva'],
  ['golden hour', true, 'Atmosferica · sunset'],
  ['archivio', false, 'Playlist temporanea'],
]

const seedTracks = [
  { id: 1, title: 'Velvet Moon', artist: 'Lena Rivers', source: 'Chill Vibes', tags: ['dreamy', 'indie', 'notte'], suggestion: 'slow burn', confidence: 92 },
  { id: 2, title: 'Echoes in Motion', artist: 'Kai Stone', source: 'Discover Weekly', tags: ['electronic', 'uplifting', 'club'], suggestion: 'mainstage 2.0', confidence: 88 },
  { id: 3, title: 'Better Days', artist: 'Nora Fields', source: 'Release Radar', tags: ['pop', 'feel good', 'mattina'], suggestion: 'golden hour', confidence: 76 },
  { id: 4, title: 'Midnight Again', artist: 'The Polar Lights', source: 'On Repeat', tags: ['indie', 'melancholic', 'notte'], suggestion: 'mākę mɜ fēəl', confidence: 90 },
  { id: 5, title: 'City Rhythm', artist: 'Jules Carter', source: 'Daily Mix 1', tags: ['house', 'groove', 'strumentale'], suggestion: 'groove club', confidence: 82 },
  { id: 6, title: 'Falling Further', artist: 'Elise Mono', source: 'Chill Vibes', tags: ['ambient', 'chill', 'notte'], suggestion: 'slow burn', confidence: 71 },
]

function App() {
  const [destinations, setDestinations] = useState(initialDestinations)
  const [tracks, setTracks] = useState(seedTracks)
  const [filter, setFilter] = useState('Tutte')
  const [notice, setNotice] = useState('')
  const activeDestinations = destinations.filter(([, enabled]) => enabled).map(([name]) => name)
  const visibleTracks = useMemo(() => filter === 'Tutte' ? tracks : tracks.filter(track => track.source === filter), [filter, tracks])
  const approved = tracks.filter(track => track.status === 'approved').length

  function toggleDestination(name) {
    setDestinations(items => items.map(item => item[0] === name ? [item[0], !item[1], item[2]] : item))
  }

  function decide(id, status) {
    setTracks(items => items.map(track => track.id === id ? { ...track, status } : track))
  }

  function changeSuggestion(id, suggestion) {
    setTracks(items => items.map(track => track.id === id ? { ...track, suggestion } : track))
  }

  function applyApproved() {
    setNotice(approved ? `${approved} proposte pronte: il connettore Spotify verrà eseguito solo dopo OAuth.` : 'Seleziona almeno una proposta da approvare.')
  }

  return <main className="app-shell">
    <aside className="rail">
      <div><div className="brand">Curation</div><p>La tua musica, meglio.</p></div>
      <nav><button>▥ <span>Libreria</span></button><button>▤ <span>Playlist</span></button><button className="active">▣ <span>Coda di revisione</span><b>{tracks.length}</b></button><button>⚙ <span>Regole</span></button></nav>
      <em>“Musica in ordine.<br/>Più spazio a ciò che conta.”</em>
    </aside>

    <section className="destinations">
      <header><h2>Playlist di destinazione</h2><button className="icon">＋</button></header>
      <p className="helper">Spunta quelle che vuoi mantenere e riempire.</p>
      <div className="destination-list">{destinations.map(([name, enabled, detail], index) => <label className="destination" key={name}>
        <input type="checkbox" checked={enabled} onChange={() => toggleDestination(name)} />
        <div className={`cover cover-${index}`}>{name.slice(0, 1)}</div>
        <span><strong>{name}</strong><small>{detail}</small></span>
      </label>)}</div>
    </section>

    <section className="workspace">
      <header className="workspace-header"><div><h1>Coda di revisione</h1><p>Rivedi i brani proposti e scegli dove aggiungerli.</p></div><button className="apply" onClick={applyApproved}>Applica le modifiche approvate ({approved})</button></header>
      <div className="toolbar"><label>Playlist di origine<select value={filter} onChange={event => setFilter(event.target.value)}><option>Tutte</option>{[...new Set(tracks.map(track => track.source))].map(source => <option key={source}>{source}</option>)}</select></label><label>Confidenza<select><option>Tutti i livelli</option><option>Alta · ≥ 85%</option><option>Media · 70–84%</option></select></label><label>Cerca<input placeholder="Cerca brani..." /></label></div>
      {notice && <div className="notice">{notice}</div>}
      <div className="table"><div className="table-head"><span>Brano</span><span>Origine</span><span>Tag</span><span>Playlist proposta</span><span>Confidenza</span><span>Decisione</span></div>
        {visibleTracks.map((track, index) => <article className={`track ${track.status || ''}`} key={track.id}>
          <div className="track-info"><div className={`art art-${index}`}></div><span><strong>{track.title}</strong><small>{track.artist}</small></span></div>
          <span className="source">{track.source}</span>
          <div className="tags">{track.tags.map(tag => <i key={tag}>{tag}</i>)}</div>
          <select value={activeDestinations.includes(track.suggestion) ? track.suggestion : ''} onChange={event => changeSuggestion(track.id, event.target.value)}><option value="">Nessuna destinazione</option>{activeDestinations.map(name => <option key={name}>{name}</option>)}</select>
          <strong className="confidence">{track.confidence}%</strong>
          <div className="actions"><label className={track.status === 'approved' ? 'chosen' : ''}><input type="radio" name={`decision-${track.id}`} aria-label={`Approva ${track.title}`} checked={track.status === 'approved'} onChange={() => decide(track.id, 'approved')} />✓</label><label className={track.status === 'rejected' ? 'rejected' : ''}><input type="radio" name={`decision-${track.id}`} aria-label={`Rifiuta ${track.title}`} checked={track.status === 'rejected'} onChange={() => decide(track.id, 'rejected')} />×</label></div>
        </article>)}</div>
    </section>
  </main>
}

createRoot(document.getElementById('root')).render(<App />)
