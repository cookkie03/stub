import { useCallback, useEffect, useEffectEvent, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { api, fmt } from './api.js'
import { hueMap } from './deck/hues.js'
import Sheet from './deck/Sheet.jsx'
import { useTrackSnippet } from './deck/useSnippet.js'
import { IconHeadphones, IconSearch, IconSliders, IconX } from './icons.jsx'
import { PlaylistCover } from './PlaylistCover.jsx'
import { useMedia } from './useMedia.js'
import { SortArrow, SortControl, useSortState } from './ListTools.jsx'
import TrackAudioSource from './TrackAudioSource.jsx'

// The Library: every track, searchable and filterable on the server, virtualised.
// Phone: rows, a filter sheet, the detail in a sheet. Desktop: columns and a side detail.
// Keys: / search · F filters · ↑/↓ move · Enter open · Space snippet · Esc close.

const PAGE = 200
const WIDE = '(min-width: 1000px)'
const SORTS = {
  title: { label: 'Title' }, artists: { label: 'Artist' }, bpm: { label: 'BPM' }, camelot: { label: 'Key' },
  loudness: { label: 'LUFS' }, duration: { label: 'Duration' }, added: { label: 'Recently added', dir: 'desc' }, analysis: { label: 'Analysis' },
}
const COLUMNS = [['title', 'Track'], ['bpm', 'BPM'], ['camelot', 'Key'], ['loudness', 'LUFS'], [null, 'Tags'], ['analysis', 'Analysis']]
const STATES = { analyzed: 'Analyzed', queued: 'Queued', streaming: 'Analyzing', failed: 'Failed', unmatched: 'Not found', none: 'Not queued' }
const ROLES = [['', 'All'], ['target', 'Targets'], ['intake', 'Inboxes'], ['archive', 'Archive']]
const EMPTY = { bpmMin: '', bpmMax: '', camelot: '', tag: '', role: '', analysis: '', playlist: '' }
const typing = el => el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT')
// Essentia's beat confidence runs 0–5; say what it means instead of printing it.
const beatWord = c => (c >= 3 ? 'steady beat' : c >= 1.5 ? 'fairly steady' : 'loose beat')
const playlistName = p => (p.kind === 'liked' ? 'Liked Songs' : p.name)
const EMPTY_ROWS = []

function focusFilterHeading(el) {
  if (el) requestAnimationFrame(() => { if (el.isConnected) el.focus({ preventScroll: true }) })
}

function trackPage(query, offset, signal) {
  return api(`/api/tracks?${query}&offset=${offset}`, { signal })
}

function useDebounced(value, ms = 250) {
  const [v, setV] = useState(value)
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t) }, [value, ms])
  return v
}

// Wristband slivers: one per Target the track already wears.
function Bands({ ids, hues, byId }) {
  const list = (ids || []).filter(id => hues[id])
  if (!list.length) return null
  return <span className="bands" title={list.map(id => byId[id]?.name).join(' · ')}>
    {list.slice(0, 5).map(id => <i key={id} style={{ background: hues[id].bg }} />)}
    <span className="sr-only">In {list.map(id => byId[id]?.name).join(', ')}</span>
  </span>
}

function Row({ t, i, on, wide, hues, byId, onOpen, style }) {
  const analyzed = t.analysis_status === 'analyzed'
  return <div role="row" aria-selected={on} className={`trow ${on ? 'on' : ''}`} style={style} onClick={() => onOpen(i)}>
    <span role="gridcell" className="cell-track">
      {t.album_artwork_url ? <img src={t.album_artwork_url} alt="" loading="lazy" /> : <span className="ph" />}
      <span className="tt">
        <b>{t.title}</b>
        <span className="sub"><span className="who">{t.artists}</span><Bands ids={t.target_ids} hues={hues} byId={byId} /></span>
      </span>
    </span>
    {wide ? <>
      <span role="gridcell" className="num">{fmt.bpm(t.bpm)}</span>
      <span role="gridcell" className="num">{t.camelot_key || '—'}</span>
      <span role="gridcell" className="num muted">{fmt.lufs(t.loudness_lufs)}</span>
      <span role="gridcell" className="tagline">{(t.tags || []).join(' · ')}</span>
      <span role="gridcell" className={`state ${t.analysis_status || 'none'}`}>{analyzed ? <span className="faint" aria-label="Analyzed">—</span> : STATES[t.analysis_status || 'none']}</span>
    </> : <span role="gridcell" className="cell-figs">
      {analyzed ? <><span className="num">{fmt.bpm(t.bpm)}<small>BPM</small></span><span className="num">{t.camelot_key || '—'}</span></>
        : <span className={`state ${t.analysis_status || 'none'}`}>{STATES[t.analysis_status || 'none']}</span>}
    </span>}
  </div>
}

function Figure({ value, unit, label }) {
  return <div className="fig"><b className="num">{value}{unit ? <small>{unit}</small> : null}</b><span>{label}</span></div>
}

function Detail({ id, hues, onOpen, onClose, notify, wide, embedOpen, setEmbedOpen, snippetRef, onAnalysisChange }) {
  const [data, setData] = useState(null)
  const [checkVersion, setCheckVersion] = useState(0)
  const receive = useEffectEvent(next => {
    if (data && (data.track.analysis_status !== next.track.analysis_status ||
        data.track.analysis_run_id !== next.track.analysis_run_id)) onAnalysisChange()
    setData(next)
  })
  useEffect(() => {
    const request = new AbortController()
    let timer
    async function refresh() {
      try {
        const next = await api(`/api/tracks/${encodeURIComponent(id)}`, { signal: request.signal })
        if (request.signal.aborted) return
        receive(next)
        const { analysis_status: status, next_attempt_at: retry } = next.track
        if (status === 'queued' || status === 'streaming') timer = setTimeout(refresh, 2000)
        if (status === 'failed' && retry) timer = setTimeout(refresh, Math.max(2000, Date.parse(retry) - Date.now()))
      } catch (err) {
        if (!request.signal.aborted) {
          notify(err.message, 'error')
          timer = setTimeout(refresh, 5000)
        }
      }
    }
    refresh()
    return () => { request.abort(); clearTimeout(timer) }
  }, [id, notify, checkVersion])
  const t = data?.track
  const snippet = useTrackSnippet(t?.id, !!t?.ytdlp_video_id)
  const listen = useCallback(() => { if (!snippet.toggle()) setEmbedOpen(v => !v) }, [snippet, setEmbedOpen])
  snippetRef.current = listen

  if (!t) return <div className="detail-body" aria-busy="true">
    <div className="d-head"><div className="skeleton" style={{ width: 112, height: 112 }} /><div style={{ flex: 1 }}>
      <div className="skeleton" style={{ height: 22, width: '70%' }} /><div className="skeleton" style={{ height: 14, width: '45%', marginTop: 10 }} /></div></div>
  </div>

  const live = snippet.status !== 'off' && snippet.status !== 'unavailable'
  const hasSnippet = !!t.ytdlp_video_id && snippet.status !== 'unavailable'
  const targets = data.playlists.filter(p => p.role === 'target' && hues[p.id])
  const others = data.playlists.filter(p => !(p.role === 'target' && hues[p.id]))
  return <div className="detail-body">
    <div className="d-head">
      <div className="d-artwrap">
      {t.album_artwork_url ? <img className="d-art" src={t.album_artwork_url} alt="" /> : <span className="d-art ph" />}
      <button type="button" onClick={listen} aria-pressed={live || embedOpen}
        aria-label={hasSnippet ? (live && snippet.status !== 'paused' && snippet.status !== 'ended' ? 'Pause the snippet' : 'Play a 30 s snippet')
          : embedOpen ? 'Close the Spotify preview' : 'Open the Spotify preview'}
        className={`listen d-listen ${live || embedOpen ? 'on' : ''} ${live ? `snip ${snippet.status}` : ''}`}
        style={live ? { '--p': `${Math.round(snippet.progress * 360)}deg` } : undefined}>
        <IconHeadphones size={20} /></button>
      </div>
      <div className="d-id">
        <h2>{t.title}</h2>
        <p className="muted">{t.artists}{t.album_name ? <span className="faint"> · {t.album_name}</span> : null}</p>
      </div>
      {wide && <button type="button" className="d-close" onClick={onClose} aria-label="Close the detail (Esc)"><IconX size={18} /></button>}
    </div>
    {embedOpen && <div className="embed"><iframe title={`Preview of ${t.title}`} src={`https://open.spotify.com/embed/track/${t.id}?utm_source=curator`}
      allow="autoplay; clipboard-write; encrypted-media; fullscreen; picture-in-picture" loading="lazy" /></div>}

    <div className="figs">
      <Figure value={fmt.bpm(t.bpm)} unit="BPM" label={t.bpm_confidence ? `Tempo · ${beatWord(t.bpm_confidence)}` : 'Tempo'} />
      <Figure value={t.camelot_key || '—'} label={t.musical_key ? `${t.musical_key} ${t.scale}` : 'Key'} />
      <Figure value={fmt.lufs(t.loudness_lufs)} unit="LUFS" label="Integrated loudness" />
      <Figure value={fmt.lufs(t.loudness_range_lra)} unit="LU" label="Loudness range" />
      <Figure value={fmt.pct(t.danceability == null ? null : t.danceability * 100)} label="Danceability" />
      <Figure value={fmt.pct(t.instrumentalness == null ? null : t.instrumentalness * 100)} label="Instrumental" />
    </div>
    <p className={`state ${t.analysis_status || 'none'}`} role="status">{STATES[t.analysis_status || 'none']}
      {t.analysis_error ? ` · ${t.analysis_error}` : ''}
      {t.source_title && <span className="faint"> · {t.analysis_status === 'analyzed' ? 'Analyzed source' : 'Last analyzed source'} {t.source_mode === 'manual' ? '(manual)' : '(automatic)'} “{t.source_title}”</span>}</p>
    <TrackAudioSource track={t} onChange={() => setCheckVersion(v => v + 1)} />

    <h3>Playlists</h3>
    <div className="chips">
      {targets.map(p => <span key={p.id} className="chip band-chip" style={{ background: hues[p.id].bg, color: hues[p.id].ink }}>{p.name}</span>)}
      {others.map(p => <span key={p.id} className="chip">{playlistName(p)}<span className="role">{p.role === 'intake' ? 'Inbox' : p.role === 'archive' ? 'Archive' : 'Target'}</span></span>)}
      {!data.playlists.length && <span className="faint">In no playlist</span>}
    </div>

    <h3>Tags</h3>
    <div className="chips">{data.tags.length ? data.tags.map(g => <span key={g.tag_name + g.model_source} className="chip"
      title={`${g.category} · ${g.model_source}`}>{g.tag_name}<span className="num">{Math.round(g.confidence * 100)}</span></span>)
      : <span className="faint">None yet</span>}</div>

    <h3>Sounds like</h3>
    <div className="similar">{data.similar.length ? data.similar.map(s => <button type="button" key={s.id} onClick={() => onOpen(s.id)}>
      <span className="tt"><b>{s.title}</b><span className="who">{s.artists}</span></span><span className="num alike">{Math.round(s.similarity * 100)}<small>% alike</small></span></button>)
      : <span className="faint">Available after audio analysis.</span>}</div>
  </div>
}

function Filters({ f, set, playlists, targets, hues, total, onClear, onDone, sortState }) {
  const targetIds = new Set(targets.map(t => String(t.id)))
  const field = (key, props) => <input className="field" value={f[key]} onChange={e => set(key, e.target.value)} {...props} />
  return <div className="sheet-body filters-body">
    {/* Focus the title, not the first field: on a phone a focused field opens the keyboard over the sheet. */}
    <h2 tabIndex={-1} ref={focusFilterHeading}>Filters</h2>
    {sortState ? <div className="fgroup"><span className="flabel">Sort by</span><span className="lib-sort"><SortControl list={sortState} sorts={SORTS} /></span></div> : null}
    <div className="fgroup">
      <span className="flabel" id="f-bpm">Tempo</span>
      <div className="frow">
        {field('bpmMin', { inputMode: 'decimal', placeholder: 'From', 'aria-label': 'Minimum BPM', onChange: e => set('bpmMin', e.target.value.replace(/[^\d.]/g, '')) })}
        <span className="faint">–</span>
        {field('bpmMax', { inputMode: 'decimal', placeholder: 'To', 'aria-label': 'Maximum BPM', onChange: e => set('bpmMax', e.target.value.replace(/[^\d.]/g, '')) })}
        <span className="unit">BPM</span>
      </div>
    </div>
    <label className="fgroup"><span className="flabel">Camelot keys</span>{field('camelot', { placeholder: '8A, 9A', autoCapitalize: 'characters' })}</label>
    <label className="fgroup"><span className="flabel">Tag</span>{field('tag', { placeholder: 'groove, deep-house…', autoCapitalize: 'none' })}</label>
    <div className="fgroup">
      <span className="flabel">Playlist role</span>
      <div className="seg" role="group" aria-label="Playlist role">
        {ROLES.map(([v, l]) => <button type="button" key={v} className={f.role === v ? 'on' : ''} aria-pressed={f.role === v} onClick={() => set('role', v)}>{l}</button>)}
      </div>
    </div>
    <div className="fgroup">
      <span className="flabel" id="f-pl">Playlist</span>
      {targets.length ? <div className="fbands" role="group" aria-label="Target playlists">
        {targets.map(t => { const on = String(f.playlist) === String(t.id)
          return <button type="button" key={t.id} className={`fband ${on ? 'on' : ''}`} aria-pressed={on}
            style={{ '--hue': hues[t.id]?.bg, '--hue-ink': hues[t.id]?.ink }} onClick={() => set('playlist', on ? '' : String(t.id))}>
            <i aria-hidden="true" /><PlaylistCover url={t.image_url} size={26} />{t.name}</button> })}
      </div> : null}
      <select className="field" value={targetIds.has(String(f.playlist)) ? '' : f.playlist} onChange={e => set('playlist', e.target.value)} aria-label="Playlist">
        <option value="">{targets.length ? 'Any other playlist' : 'Any playlist'}</option>
        {[...playlists].filter(p => !targetIds.has(String(p.id))).sort((a, b) => playlistName(a).localeCompare(playlistName(b), 'en'))
          .map(p => <option key={p.id} value={p.id}>{playlistName(p)}</option>)}
      </select>
    </div>
    <label className="fgroup"><span className="flabel">Analysis</span>
      <select className="field" value={f.analysis} onChange={e => set('analysis', e.target.value)} aria-label="Analysis status">
        <option value="">Any state</option>
        {Object.entries(STATES).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select></label>
    <div className="filters-foot">
      <button type="button" className="btn ghost" onClick={onClear}>Clear all</button>
      <button type="button" className="cta" onClick={onDone}>{total === null ? 'Show tracks' : `Show ${total.toLocaleString('en-US')} tracks`}</button>
    </div>
  </div>
}

export default function Library({ notify, syncVersion }) {
  const wide = useMedia(WIDE)
  const row = wide ? 56 : 68
  const [q, setQ] = useState('')
  const [f, setF] = useState(EMPTY)
  const set = useCallback((key, value) => setF(v => ({ ...v, [key]: value })), [])
  const sortState = useSortState('library', SORTS, 'title')
  const { sort, dir, setSort } = sortState
  const [playlists, setPlaylists] = useState([])
  const [targets, setTargets] = useState([])
  const [result, setResult] = useState(null)
  const [analysisVersion, setAnalysisVersion] = useState(0)
  const onAnalysisChange = useCallback(() => setAnalysisVersion(v => v + 1), [])
  const [selected, setSelected] = useState(0)
  const [openId, setOpenId] = useState(null)
  const [embedOpen, setEmbedOpen] = useState(false)
  const [filtersOpen, setFiltersOpen] = useState(false)
  const [scrollTop, setScrollTop] = useState(0)
  const [height, setHeight] = useState(600)
  const viewport = useRef(null)
  const searchRef = useRef(null)
  const prevRow = useRef(row)
  const snippetRef = useRef(null)

  useEffect(() => {
    const request = new AbortController()
    api('/api/playlists', { signal: request.signal }).then(d => setPlaylists(d.playlists)).catch(() => {})
    api('/api/targets', { signal: request.signal }).then(d => setTargets(d.targets)).catch(() => {})
    return () => request.abort()
  }, [syncVersion])
  const hues = useMemo(() => hueMap(targets), [targets])
  const byId = useMemo(() => Object.fromEntries(targets.map(t => [t.id, t])), [targets])
  const byPlaylist = useMemo(() => Object.fromEntries(playlists.map(p => [String(p.id), p])), [playlists])

  const criteria = useMemo(() => ({ q, ...f, sort, dir }), [q, f, sort, dir])
  const filters = useDebounced(criteria)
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

  const current = result?.query === query ? result : null
  const rows = current?.tracks ?? EMPTY_ROWS
  const total = current?.total ?? null

  // Keep the loaded range visible during a refresh. New criteria start with one page.
  const loadedPages = useEffectEvent(() => Math.max(1, Math.ceil(rows.length / PAGE)))
  useEffect(() => {
    const request = new AbortController()
    const pages = Array.from({ length: loadedPages() }, (_, i) => trackPage(query, i * PAGE, request.signal))
    Promise.all(pages).then(([first, ...rest]) => {
      if (request.signal.aborted) return
      setResult({ query, syncVersion, analysisVersion, total: first.total, tracks: [first, ...rest].flatMap(page => page.tracks) })
    }).catch(err => { if (!request.signal.aborted) notify(err.message, 'error') })
    return () => request.abort()
  }, [query, syncVersion, analysisVersion, notify])

  useLayoutEffect(() => {
    viewport.current.scrollTop = 0
    setScrollTop(0)
    setSelected(0)
  }, [query])

  useLayoutEffect(() => {
    const el = viewport.current
    el.scrollTop = el.scrollTop * row / prevRow.current
    prevRow.current = row
    setScrollTop(el.scrollTop)
  }, [row])

  useEffect(() => {
    const el = viewport.current
    if (!el) return undefined
    const ro = new ResizeObserver(() => setHeight(el.clientHeight))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  const first = Math.max(0, Math.floor(scrollTop / row) - 8)
  const last = Math.min(rows.length, Math.ceil((scrollTop + height) / row) + 8)
  const nearEnd = last >= rows.length - 20
  useEffect(() => {
    if (!nearEnd || !current || current.syncVersion !== syncVersion || current.analysisVersion !== analysisVersion ||
        current.tracks.length >= current.total) return undefined
    const request = new AbortController()
    trackPage(query, current.tracks.length, request.signal).then(data => {
      if (request.signal.aborted || !data.tracks.length) return
      setResult({ ...current, total: data.total, tracks: [...current.tracks, ...data.tracks] })
    }).catch(err => { if (!request.signal.aborted) notify(err.message, 'error') })
    return () => request.abort()
  }, [current, nearEnd, notify, query, syncVersion, analysisVersion])

  const reveal = useCallback(i => {
    const el = viewport.current
    if (!el) return
    if (i * row < el.scrollTop) el.scrollTop = i * row
    else if ((i + 1) * row > el.scrollTop + el.clientHeight) el.scrollTop = (i + 1) * row - el.clientHeight
  }, [row])

  const open = useCallback(id => { setOpenId(id); setEmbedOpen(false) }, [])
  const close = useCallback(() => { setOpenId(null); setEmbedOpen(false) }, [])

  useEffect(() => {
    if (filtersOpen || (openId && !wide)) return undefined // a sheet owns the keyboard
    const onKey = e => {
      if (e.metaKey || e.ctrlKey || e.altKey || e.target.closest?.('.audio-source')) return
      if (typing(e.target)) {
        if (e.key === 'Escape' || e.key === 'Enter') e.target.blur()
        return
      }
      const move = d => {
        e.preventDefault()
        setSelected(i => { const n = Math.max(0, Math.min(i + d, rows.length - 1)); reveal(n); if (openId && rows[n]) open(rows[n].id); return n })
      }
      if (e.key === 'ArrowDown' || e.key === 'j') move(1)
      else if (e.key === 'ArrowUp' || e.key === 'k') move(-1)
      else if (e.key === 'Enter' && rows[selected]) { e.preventDefault(); open(rows[selected].id) }
      else if (e.key === ' ' && openId) { e.preventDefault(); snippetRef.current?.() }
      else if (e.key === 'Escape' && openId) { e.preventDefault(); close() }
      else if (e.key === '/') { e.preventDefault(); searchRef.current?.focus() }
      else if (e.key === 'f' || e.key === 'F') { e.preventDefault(); setFiltersOpen(true) }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [rows, selected, openId, reveal, open, close, filtersOpen, wide])

  // Active filters as removable chips, in the order the sheet lists them.
  const active = [
    (f.bpmMin || f.bpmMax) && ['bpm', f.bpmMin && f.bpmMax ? `${f.bpmMin}–${f.bpmMax} BPM` : f.bpmMin ? `≥ ${f.bpmMin} BPM` : `≤ ${f.bpmMax} BPM`, () => setF(v => ({ ...v, bpmMin: '', bpmMax: '' }))],
    f.camelot && ['camelot', f.camelot.toUpperCase(), () => set('camelot', '')],
    f.tag && ['tag', f.tag, () => set('tag', '')],
    f.role && ['role', ROLES.find(r => r[0] === f.role)[1], () => set('role', '')],
    f.playlist && ['playlist', byPlaylist[f.playlist] ? playlistName(byPlaylist[f.playlist]) : 'Playlist', () => set('playlist', '')],
    f.analysis && ['analysis', STATES[f.analysis], () => set('analysis', '')],
  ].filter(Boolean)

  const detailProps = { hues, onOpen: open, onClose: close, notify, wide, embedOpen, setEmbedOpen, snippetRef, onAnalysisChange }

  return <div className={`library ${openId && wide ? 'with-detail' : ''}`}>
    <div className="lib-main">
      <div className="lib-bar" role="search">
        <label className="lib-search">
          <IconSearch size={18} />
          <input ref={searchRef} type="search" placeholder="Search title, artist, album" value={q} aria-label="Search"
            onChange={e => setQ(e.target.value)} enterKeyHint="search" />
          {wide && !q ? <kbd aria-hidden="true">/</kbd> : null}
        </label>
        <button type="button" className={`lib-filter ${active.length ? 'on' : ''}`} onClick={() => setFiltersOpen(true)}
          aria-label={active.length ? `Filters, ${active.length} active (F)` : 'Filters (F)'} aria-haspopup="dialog">
          <IconSliders size={18} />{wide ? <span>Filters</span> : null}{active.length ? <span className="count num">{active.length}</span> : null}
        </button>
      </div>
      <div className="lib-meta">
        <span className="total"><span className="num">{total === null ? '…' : total.toLocaleString('en-US')}</span> tracks</span>
        <span className="fchips">{active.map(([key, label, clear]) => <button type="button" key={key} className="fchip" onClick={clear} aria-label={`Remove filter ${label}`}>
          {label}<IconX size={14} /></button>)}</span>
      </div>
      {wide && <div className="thead" role="row">
        {COLUMNS.map(([key, label]) => key
          ? <button type="button" key={label} className={sort === key ? 'on' : ''} onClick={() => setSort(key)}
            aria-sort={sort === key ? (dir === 'asc' ? 'ascending' : 'descending') : 'none'} title="Sort; again to reverse">
            {label}{sort === key ? <span className="arrow" data-dir={dir}><SortArrow dir={dir} /></span> : null}</button>
          : <span key={label}>{label}</span>)}
      </div>}
      <div className="viewport" ref={viewport} onScroll={e => setScrollTop(e.currentTarget.scrollTop)} role="grid"
        aria-label="Tracks" aria-rowcount={total || 0} tabIndex={-1}>
        {total === 0 ? <div className="empty"><h2>No tracks</h2>
          <p>{active.length || q ? 'Nothing matches these filters.' : 'Run a sync to import your library.'}</p>
          {active.length || q ? <button type="button" className="btn" onClick={() => { setQ(''); setF(EMPTY) }}>Clear filters</button> : null}</div> : null}
        {total === null ? <div className="rows-skeleton" aria-busy="true">{Array.from({ length: 8 }, (_, i) =>
          <div key={i} className="srow" style={{ height: row }}><span className="skeleton ph" /><span className="skeleton" style={{ height: 14, width: `${40 + (i * 13) % 35}%` }} /></div>)}</div> : null}
        <div style={{ height: rows.length * row, position: 'relative' }}>
          {rows.slice(first, last).map((t, k) => {
            const i = first + k
            return <Row key={t.id} t={t} i={i} on={i === selected} wide={wide} hues={hues} byId={byId}
              style={{ top: i * row, height: row }} onOpen={n => { setSelected(n); open(rows[n].id) }} />
          })}
        </div>
      </div>
    </div>

    {wide && openId && <aside className="detail" aria-label="Track detail"><Detail key={openId} id={openId} {...detailProps} /></aside>}
    {!wide && <Sheet open={!!openId} onClose={close} label="Track detail" className="detail-sheet">
      {openId ? <div className="sheet-body"><Detail key={openId} id={openId} {...detailProps} /></div> : null}
    </Sheet>}
    <Sheet open={filtersOpen} onClose={() => setFiltersOpen(false)} label="Filters">
      {done => <Filters f={f} set={set} playlists={playlists} targets={[...targets].sort((a, b) => a.id - b.id)} hues={hues} total={total} sortState={wide ? null : sortState} onClear={() => setF(EMPTY)} onDone={() => done()} />}
    </Sheet>
  </div>
}
