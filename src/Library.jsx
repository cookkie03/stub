import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, fmt } from './api.js'
import { SortControl, useSortState } from './ListTools.jsx'

// DB browser: virtualised table (40 px rows), server-side filters, detail with similar tracks.
// ↑/↓ move · Enter open detail · Space preview · Esc close · / search

const ROW = 40
const PAGE = 200
const COLUMNS = [['title', 'Brano'], ['bpm', 'BPM'], ['camelot', 'Key'], ['loudness', 'LUFS'], [null, 'Tag'], [null, 'Playlist'], ['analysis', 'Analisi']]
const SORTS = {
  title: { label: 'Titolo' }, artists: { label: 'Artista' }, bpm: { label: 'BPM' }, camelot: { label: 'Chiave' },
  loudness: { label: 'LUFS' }, duration: { label: 'Durata' }, added: { label: 'Aggiunti di recente', dir: 'desc' }, analysis: { label: 'Analisi' },
}
const STATES = { analyzed: 'analizzato', queued: 'in coda', streaming: 'in analisi', failed: 'errore', unmatched: 'non trovato' }
const typing = el => el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT')

function useDebounced(value, ms = 250) {
  const [v, setV] = useState(value)
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t) }, [value, ms])
  return v
}

function Detail({ id, onOpen, onClose, preview, notify }) {
  const [data, setData] = useState(null)
  useEffect(() => {
    setData(null)
    api(`/api/tracks/${id}`).then(setData).catch(err => notify(err.message, 'error'))
  }, [id, notify])
  if (!data) return <aside className="detail" aria-busy="true"><div className="skeleton" style={{ height: 180 }} /></aside>
  const t = data.track
  return <aside className="detail" aria-label="Dettaglio brano">
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
      <span className="label">Dettaglio</span><button className="btn ghost" onClick={onClose}>Chiudi <kbd>Esc</kbd></button>
    </div>
    {t.album_artwork_url ? <img className="artwork" src={t.album_artwork_url} alt="" style={{ width: '100%', height: 'auto', aspectRatio: 1, marginTop: 12 }} /> : null}
    <h2>{t.title}</h2>
    <div className="muted">{t.artists}{t.album_name ? <span className="faint"> · {t.album_name}</span> : null}</div>
    {preview && <div className="embed"><iframe title={`Anteprima ${t.title}`} src={`https://open.spotify.com/embed/track/${t.id}?utm_source=curator`}
      allow="autoplay; clipboard-write; encrypted-media; fullscreen; picture-in-picture" loading="lazy" /></div>}
    <div className="kv">
      <div><b>{fmt.bpm(t.bpm)}</b><small>BPM{t.bpm_confidence ? ` · conf. ${t.bpm_confidence.toFixed(1)}` : ''}</small></div>
      <div><b>{t.camelot_key || '—'}</b><small>{t.musical_key ? `${t.musical_key} ${t.scale}` : 'Chiave'}</small></div>
      <div><b>{fmt.lufs(t.loudness_lufs)}</b><small>LUFS integrati</small></div>
      <div><b>{fmt.lufs(t.loudness_range_lra)}</b><small>Loudness range</small></div>
      <div><b>{fmt.pct(t.danceability * 100)}</b><small>Ballabilità</small></div>
      <div><b>{fmt.pct(t.instrumentalness * 100)}</b><small>Strumentale</small></div>
    </div>
    <div className={`state ${t.analysis_status || ''}`}>{STATES[t.analysis_status] || 'non in coda'}{t.analysis_error ? ` · ${t.analysis_error}` : ''}</div>
    {t.source_title ? <div className="faint" style={{ fontSize: 12, marginTop: 4 }}>Fonte audio: {t.source_title}</div> : null}
    <div className="label" style={{ margin: '18px 0 8px' }}>Tag</div>
    <div className="tags">{data.tags.length ? data.tags.map(g => <span key={g.tag_name + g.model_source} className={`chip ${g.category === 'technical' ? 'data' : ''}`}
      title={`${g.category} · ${g.model_source}`}>{g.tag_name}<span className="num">{Math.round(g.confidence * 100)}</span></span>) : <span className="faint">Nessuno</span>}</div>
    <div className="label" style={{ margin: '18px 0 8px' }}>Playlist</div>
    <div className="tags">{data.playlists.map(p => <span key={p.id} className="chip">{p.name}<span className="num">{p.role}</span></span>)}</div>
    <div className="label" style={{ margin: '18px 0 4px' }}>Simili (CLAP)</div>
    <div className="similar">{data.similar.length ? data.similar.map(s => <button key={s.id} onClick={() => onOpen(s.id)}>
      <span className="ellipsis">{s.title} <span className="faint">· {s.artists}</span></span><span className="num muted">{s.similarity.toFixed(2)}</span></button>)
      : <span className="faint">Disponibili dopo l’analisi audio.</span>}</div>
  </aside>
}

export default function Library({ notify }) {
  const [q, setQ] = useState('')
  const [bpmMin, setBpmMin] = useState('')
  const [bpmMax, setBpmMax] = useState('')
  const [camelot, setCamelot] = useState('')
  const [tag, setTag] = useState('')
  const [role, setRole] = useState('')
  const [analysis, setAnalysis] = useState('')
  const sortState = useSortState('library', SORTS, 'title')
  const { sort, dir, setSort } = sortState
  const [playlist, setPlaylist] = useState('')
  const [playlists, setPlaylists] = useState([])
  const [rows, setRows] = useState([])
  const [total, setTotal] = useState(null)
  const [selected, setSelected] = useState(0)
  const [openId, setOpenId] = useState(null)
  const [preview, setPreview] = useState(false)
  const [scrollTop, setScrollTop] = useState(0)
  const [height, setHeight] = useState(600)
  const viewport = useRef(null)
  const searchRef = useRef(null)
  const loading = useRef(false)

  useEffect(() => { api('/api/playlists').then(d => setPlaylists(d.playlists)).catch(() => {}) }, [])
  const filters = useDebounced({ q, bpmMin, bpmMax, camelot, tag, role, analysis, sort, dir, playlist })
  const query = useMemo(() => {
    const p = new URLSearchParams({ sort: filters.sort, dir: filters.dir, limit: String(PAGE) })
    if (filters.playlist) p.set('playlist', filters.playlist)
    if (filters.q) p.set('q', filters.q)
    if (filters.bpmMin) p.set('bpm_min', filters.bpmMin)
    if (filters.bpmMax) p.set('bpm_max', filters.bpmMax)
    if (filters.camelot) p.set('camelot', filters.camelot.toUpperCase().replace(/\s+/g, ''))
    if (filters.tag) p.set('tag', filters.tag.trim().toLowerCase())
    if (filters.role) p.set('role', filters.role)
    if (filters.analysis) p.set('analysis', filters.analysis)
    return p.toString()
  }, [filters])

  useEffect(() => {
    let live = true
    loading.current = true
    api(`/api/tracks?${query}&offset=0`).then(data => {
      if (!live) return
      setRows(data.tracks); setTotal(data.total); setSelected(0)
      if (viewport.current) viewport.current.scrollTop = 0
    }).catch(err => notify(err.message, 'error')).finally(() => { loading.current = false })
    return () => { live = false }
  }, [query, notify])

  const loadMore = useCallback(() => {
    if (loading.current || total === null || rows.length >= total) return
    loading.current = true
    api(`/api/tracks?${query}&offset=${rows.length}`).then(data => setRows(r => [...r, ...data.tracks]))
      .catch(err => notify(err.message, 'error')).finally(() => { loading.current = false })
  }, [query, rows.length, total, notify])

  useEffect(() => {
    const el = viewport.current
    if (!el) return undefined
    const ro = new ResizeObserver(() => setHeight(el.clientHeight))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  const first = Math.max(0, Math.floor(scrollTop / ROW) - 8)
  const last = Math.min(rows.length, Math.ceil((scrollTop + height) / ROW) + 8)
  useEffect(() => { if (last >= rows.length - 20) loadMore() }, [last, rows.length, loadMore])

  const reveal = useCallback(i => {
    const el = viewport.current
    if (!el) return
    if (i * ROW < el.scrollTop) el.scrollTop = i * ROW
    else if ((i + 1) * ROW > el.scrollTop + el.clientHeight) el.scrollTop = (i + 1) * ROW - el.clientHeight
  }, [])

  useEffect(() => {
    const onKey = e => {
      if (e.metaKey || e.ctrlKey || e.altKey) return
      if (typing(e.target)) {
        if (e.key === 'Escape' || e.key === 'Enter') e.target.blur()
        return
      }
      if (e.key === 'ArrowDown' || e.key === 'j') {
        e.preventDefault()
        setSelected(i => { const n = Math.min(i + 1, rows.length - 1); reveal(n); if (openId) setOpenId(rows[n]?.id); return n })
      } else if (e.key === 'ArrowUp' || e.key === 'k') {
        e.preventDefault()
        setSelected(i => { const n = Math.max(i - 1, 0); reveal(n); if (openId) setOpenId(rows[n]?.id); return n })
      } else if (e.key === 'Enter' && rows[selected]) { e.preventDefault(); setOpenId(rows[selected].id) }
      else if (e.key === ' ' && openId) { e.preventDefault(); setPreview(p => !p) }
      else if (e.key === 'Escape' && openId) { e.preventDefault(); setOpenId(null); setPreview(false) }
      else if (e.key === '/') { e.preventDefault(); searchRef.current?.focus() }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [rows, selected, openId, reveal])

  const clear = () => { setQ(''); setBpmMin(''); setBpmMax(''); setCamelot(''); setTag(''); setRole(''); setAnalysis(''); setPlaylist('') }
  const filtered = q || bpmMin || bpmMax || camelot || tag || role || analysis || playlist

  return <div className={`library ${openId ? 'with-detail' : ''}`}>
    <div className="lib-main">
      <div className="filters" role="search">
        <input ref={searchRef} className="field search" placeholder="Cerca titolo, artista, album  ( / )" value={q} onChange={e => setQ(e.target.value)} aria-label="Cerca" />
        <input className="field small num" placeholder="BPM min" inputMode="numeric" value={bpmMin} onChange={e => setBpmMin(e.target.value.replace(/[^\d.]/g, ''))} aria-label="BPM minimo" />
        <input className="field small num" placeholder="max" inputMode="numeric" value={bpmMax} onChange={e => setBpmMax(e.target.value.replace(/[^\d.]/g, ''))} aria-label="BPM massimo" />
        <input className="field small num" placeholder="8A,9A" value={camelot} onChange={e => setCamelot(e.target.value)} aria-label="Chiavi Camelot" />
        <input className="field small" placeholder="tag" value={tag} onChange={e => setTag(e.target.value)} aria-label="Tag" style={{ width: 110 }} />
        <div className="segmented" role="group" aria-label="Ruolo playlist">
          {[['', 'Tutte'], ['target', 'Target'], ['intake', 'Inbox'], ['archive', 'Archivio']].map(([v, l]) =>
            <button key={v} className={role === v ? 'on' : ''} onClick={() => setRole(v)} aria-pressed={role === v}>{l}</button>)}
        </div>
        <select className="field" value={analysis} onChange={e => setAnalysis(e.target.value)} aria-label="Stato analisi">
          <option value="">Qualsiasi analisi</option>
          {Object.entries(STATES).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          <option value="none">non in coda</option>
        </select>
        <select className="field" value={playlist} onChange={e => setPlaylist(e.target.value)} aria-label="Playlist" style={{ maxWidth: 200 }}>
          <option value="">Tutte le playlist</option>
          {[...playlists].sort((a, b) => a.name.localeCompare(b.name, 'it')).map(p =>
            <option key={p.id} value={p.id}>{p.kind === 'liked' ? 'Brani che ti piacciono' : p.name}</option>)}
        </select>
        <div className="listtools" style={{ margin: 0 }}><SortControl list={sortState} sorts={SORTS} /></div>
        {filtered ? <button className="btn ghost" onClick={clear}>Azzera</button> : null}
        <span className="faint num" style={{ marginLeft: 'auto', fontSize: 12 }}>{total === null ? '…' : `${total.toLocaleString('it-IT')} brani`}</span>
      </div>
      <div className="thead" role="row">
        {COLUMNS.map(([key, label]) => key
          ? <button key={label} className={sort === key ? 'on' : ''} onClick={() => setSort(key)}
            aria-sort={sort === key ? (dir === 'asc' ? 'ascending' : 'descending') : 'none'} title="Ordina; di nuovo per invertire">
            {label}{sort === key ? <span className="arrow">{dir === 'asc' ? '↑' : '↓'}</span> : null}</button>
          : <span key={label}>{label}</span>)}
      </div>
      <div className="viewport" ref={viewport} onScroll={e => setScrollTop(e.currentTarget.scrollTop)} role="grid" aria-rowcount={total || 0} tabIndex={-1}>
        {total === 0 ? <div className="empty"><h2>Nessun brano</h2><p>{filtered ? 'Nessun risultato con questi filtri.' : 'Lancia un sync per importare la libreria.'}</p></div> : null}
        <div style={{ height: rows.length * ROW, position: 'relative' }}>
          {rows.slice(first, last).map((t, k) => {
            const i = first + k
            return <div key={t.id} role="row" aria-selected={i === selected} className={`trow ${i === selected ? 'on' : ''}`} style={{ top: i * ROW }}
              onClick={() => { setSelected(i); setOpenId(t.id) }}>
              <div className="cell-title">{t.album_artwork_url ? <img src={t.album_artwork_url} alt="" loading="lazy" /> : <div className="ph" />}
                <span>{t.title} <span className="faint">· {t.artists}</span></span></div>
              <span className="num">{fmt.bpm(t.bpm)}</span>
              <span className="num">{t.camelot_key || '—'}</span>
              <span className="num muted">{fmt.lufs(t.loudness_lufs)}</span>
              <span className="ellipsis muted">{(t.tags || []).join(' · ')}</span>
              <span className="ellipsis muted">{t.playlists}</span>
              <span className={`state ${t.analysis_status || ''}`}>{STATES[t.analysis_status] || '—'}</span>
            </div>
          })}
        </div>
      </div>
    </div>
    {openId && <Detail id={openId} preview={preview} notify={notify} onOpen={id => setOpenId(id)} onClose={() => { setOpenId(null); setPreview(false) }} />}
  </div>
}
