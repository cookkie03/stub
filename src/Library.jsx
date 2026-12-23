import { useCallback, useEffect, useEffectEvent, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { api, fmt } from './api.js'
import { hueMap } from './deck/hues.js'
import Sheet from './deck/Sheet.jsx'
import { useTrackSnippet } from './deck/useSnippet.js'
import { IconHeadphones, IconSearch, IconSliders, IconX } from './icons.jsx'
import { pressesFocused, typing } from './keys.js'
import LibraryFilters from './LibraryFilters.jsx'
import { activeFilters, EMPTY, filterParams, isTempo, sane, SORTS, STATES } from './libraryQuery.js'
import { LoadError } from './LoadError.jsx'
import { SortArrow, usePersisted, useSortState } from './ListTools.jsx'
import TrackAudioSource from './TrackAudioSource.jsx'
import TrackClassification from './TrackClassification.jsx'
import TrackFeedback from './TrackFeedback.jsx'
import { useMedia } from './useMedia.js'

// The Library: every track, searched, filtered and sorted on the server, virtualised.
// Phone: rows, a sort and filter sheet, the detail in a sheet. Desktop: columns, and one side panel for the detail or the filters.
// Keys: / search · F filters · ↑/↓ move · Enter open · Space snippet · Esc close.

const PAGE = 200
const WIDE = '(min-width: 1000px)'
const column4 = sort => (SORTS[sort].show ? sort : 'loudness') // the figure column follows an order that has no column of its own
const columns = (sort, states) => [['title', 'Track'], ['bpm', 'BPM'], ['camelot', 'Key'], [column4(sort), SORTS[column4(sort)].head], [null, 'Tags'], ...(states ? [['analysis', 'Analysis']] : [])]
// Essentia's beat confidence runs 0–5; say what it means instead of printing it.
const beatWord = c => (c >= 3 ? 'steady beat' : c >= 1.5 ? 'fairly steady' : 'loose beat')
const playlistName = p => (p.kind === 'liked' ? 'Liked Songs' : p.name)
const EMPTY_ROWS = []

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

/** @param {{ t: import('./answers').TrackRow, [prop: string]: any }} props */
function Row({ t, i, on, wide, states, sort, hues, byId, onOpen, onFocus, style }) {
  const analyzed = t.analysis_status === 'analyzed'
  const { show, unit } = SORTS[sort]
  return <div role="row" aria-selected={on} className={`trow ${on ? 'on' : ''}`} style={style} data-i={i} tabIndex={on ? 0 : -1}
    onClick={() => onOpen(i)} onFocus={() => onFocus(i)}>
    <span role="gridcell" className="cell-track">
      {t.album_artwork_url ? <img src={t.album_artwork_url} alt="" loading="lazy" /> : <span className="ph" />}
      <span className="tt">
        <b>{t.title}</b>
        <span className="sub"><span className="who">{t.artists}{sort === 'album' && t.album_name ? ` · ${t.album_name}` : ''}</span><Bands ids={t.target_ids} hues={hues} byId={byId} /></span>
      </span>
    </span>
    {wide ? <>
      <span role="gridcell" className="num">{fmt.bpm(t.bpm)}</span>
      <span role="gridcell" className="num">{t.camelot_key || '—'}</span>
      <span role="gridcell" className={`num ${show ? '' : 'muted'}`}>{SORTS[column4(sort)].show(t)}</span>
      <span role="gridcell" className="tagline">{(t.tags || []).filter(tag => !isTempo(tag)).join(' · ')}</span>
      {states ? <span role="gridcell" className={`state ${t.analysis_status || 'none'}`}>{STATES[t.analysis_status || 'none']}</span> : null}
    </> : <span role="gridcell" className="cell-figs">
      {show ? <span className="num">{show(t)}{unit ? <small>{unit}</small> : null}</span>
        : analyzed ? <><span className="num">{fmt.bpm(t.bpm)}<small>BPM</small></span><span className="num">{t.camelot_key || '—'}</span></>
        : <span className={`state ${t.analysis_status || 'none'}`}>{STATES[t.analysis_status || 'none']}</span>}
    </span>}
  </div>
}

/** @param {{ value: any, unit?: string, label: string }} props */
function Figure({ value, unit, label }) {
  return <div className="fig"><b className="num">{value}{unit ? <small>{unit}</small> : null}</b><span>{label}</span></div>
}

function Detail({ id, hues, onOpen, onClose, notify, wide, embedOpen, setEmbedOpen, snippetRef, onAnalysisChange }) {
  const [data, setData] = useState(/** @type {import('./answers').TrackDetail | null} */ (null))
  const [away, setAway] = useState(false)  // never opened on this device, and the server cannot be reached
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
        setAway(false)
        receive(next)
        const { analysis_status: status, next_attempt_at: retry } = next.track
        if (status === 'queued' || status === 'streaming') timer = setTimeout(refresh, 2000)
        if (status === 'failed' && retry) timer = setTimeout(refresh, Math.max(2000, Date.parse(retry) - Date.now()))
      } catch (err) {
        if (!request.signal.aborted) {
          if (err.status === 0) setAway(true)
          else notify(err.message, 'error')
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

  if (!t && away) return <div className="detail-body"><p className="muted">The details of this track are not on this device. They open when the connection is back.</p></div>
  if (!t) return <div className="detail-body" aria-busy="true">
    <div className="d-head"><div className="skeleton" style={{ width: 112, height: 112 }} /><div style={{ flex: 1 }}>
      <div className="skeleton" style={{ height: 22, width: '70%' }} /><div className="skeleton" style={{ height: 14, width: '45%', marginTop: 10 }} /></div></div>
  </div>

  const live = snippet.status !== 'off' && snippet.status !== 'unavailable'
  const hasSnippet = !!t.ytdlp_video_id && snippet.status !== 'unavailable'
  const targets = data.playlists.filter(p => p.role === 'target' && hues[p.id])
  const tagNames = [...new Set(data.tags.filter(tag => tag.model_source !== 'essentia' && !isTempo(tag.tag_name)).map(tag => tag.tag_name))]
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
    </div>
    <p className={`state ${t.analysis_status || 'none'}`} role="status">{t.analysis_status === 'analyzed' && t.source_title ? `Analyzed from “${t.source_title}”${t.source_mode === 'manual' ? ', the link you chose' : ''}` : STATES[t.analysis_status || 'none']}
      {t.analysis_error ? ` · ${t.analysis_error}` : ''}
      {t.source_title && t.analysis_status !== 'analyzed' ? <span className="faint"> · Last analyzed from “{t.source_title}”</span> : null}</p>
    <TrackAudioSource track={t} onChange={() => setCheckVersion(v => v + 1)} />

    <h3>Playlists</h3>
    <div className="chips">
      {targets.map(p => <span key={p.id} className="chip band-chip" style={{ background: hues[p.id].bg, color: hues[p.id].ink }}>{p.name}</span>)}
      {others.map(p => <span key={p.id} className="chip">{playlistName(p)}<span className="role">{p.role === 'intake' ? 'Inbox' : p.role === 'archive' ? 'Archive' : 'Target'}</span></span>)}
      {!data.playlists.length && <span className="faint">In no playlist</span>}
    </div>

    <TrackClassification id={t.id} analyzedAt={t.analyzed_at} />
    <TrackFeedback key={t.id} id={t.id} tags={tagNames} notify={notify} />

    <h3>Sounds like</h3>
    <div className="similar">{data.similar.length ? data.similar.map(s => <button type="button" key={s.id} onClick={() => onOpen(s.id)}>
      <span className="tt"><b>{s.title}</b><span className="who">{s.artists}</span></span><span className="num alike">{Math.round(s.similarity * 100)}<small>% alike</small></span></button>)
      : <span className="faint">Available after audio analysis.</span>}</div>
  </div>
}

/** The order in force, in one tap from being changed. */
function OrderButton({ sort, dir, then, onOpen }) {
  const spoken = (key, d) => `${SORTS[key].label}, ${d === 'asc' ? 'ascending' : 'descending'}`
  return <button type="button" className="lib-order" onClick={onOpen} aria-haspopup="dialog"
    aria-label={`Sorted by ${spoken(sort, dir)}${then.sort ? `, then ${spoken(then.sort, then.dir)}` : ''}. Change`}>
    <span>{SORTS[sort].label}</span><SortArrow dir={dir} />
    {then.sort ? <><span className="then">{SORTS[then.sort].label}</span><SortArrow dir={then.dir} /></> : null}
  </button>
}

const SEARCH = 'curator.library.q'
const savedSearch = () => { try { return sessionStorage.getItem(SEARCH) || '' } catch { return '' } }

export default function Library({ notify, syncVersion }) {
  const wide = useMedia(WIDE)
  const row = wide ? 56 : 68
  // Filters and order outlive the visit; the search text only lasts as long as the tab.
  const [q, setQ] = useState(savedSearch)
  useEffect(() => { try { sessionStorage.setItem(SEARCH, q) } catch { /* private mode: keep it in memory */ } }, [q])
  const [savedFilters, setF] = usePersisted('library.filters', EMPTY)
  const f = useMemo(() => sane(savedFilters), [savedFilters])
  const patch = useCallback(change => setF(v => ({ ...sane(v), ...change })), [setF])
  const set = useCallback((key, value) => patch({ [key]: value }), [patch])
  const sortState = useSortState('library', SORTS, 'title')
  const { sort, dir, setSort } = sortState
  const [second, setSecond] = usePersisted('library.then', { sort: '', dir: 'asc' })
  const then = useMemo(() => (SORTS[second?.sort] && second.sort !== sort
    ? { sort: second.sort, dir: second.dir === 'desc' ? 'desc' : 'asc' } : { sort: '', dir: 'asc' }), [second, sort])
  const setThen = key => setSecond(key && key === then.sort ? { sort: key, dir: then.dir === 'asc' ? 'desc' : 'asc' } : { sort: key, dir: SORTS[key]?.dir || 'asc' })
  const thenState = { ...then, setSort: setThen, flip: then.sort ? () => setThen(then.sort) : undefined }
  const [playlists, setPlaylists] = useState(/** @type {import('./answers').Playlist[]} */ ([]))
  const [targets, setTargets] = useState(/** @type {import('./answers').Target[]} */ ([]))
  /** @typedef {import('./answers').TrackPage & { query: string, syncVersion: any, analysisVersion: number }} Result */
  const [result, setResult] = useState(/** @type {Result | null} */ (null))
  const [failure, setFailure] = useState(null) // { query, message }: the request that failed; rows already loaded stay up
  const [attempt, setAttempt] = useState(0)
  const [analysisVersion, setAnalysisVersion] = useState(0)
  const onAnalysisChange = useCallback(() => setAnalysisVersion(v => v + 1), [])
  const [selected, setSelected] = useState(0)
  const [cursor, setCursor] = useState(false)  // the keyboard ring shows once the keyboard is used
  const [openId, setOpenId] = useState(null)
  const [embedOpen, setEmbedOpen] = useState(false)
  const [filtersOpen, setFiltersOpen] = useState(false)
  const [scrollTop, setScrollTop] = useState(0)
  const [height, setHeight] = useState(600)
  const viewport = useRef(null)
  const filterButton = useRef(null)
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

  const criteria = useMemo(() => ({ q, f }), [q, f])
  const filters = useDebounced(criteria)
  const params = useMemo(() => filterParams(filters).toString(), [filters])
  const query = useMemo(() => {
    const p = new URLSearchParams(params)
    p.set('sort', sort)
    p.set('dir', dir)
    if (then.sort) { p.set('then', then.sort); p.set('then_dir', then.dir) }
    p.set('limit', PAGE)
    return p.toString()
  }, [params, sort, dir, then])

  const current = result?.query === query ? result : null
  const rows = current?.tracks ?? EMPTY_ROWS
  const total = current?.total ?? null
  const failed = failure?.query === query ? failure : null
  const retry = () => { setFailure(null); setAttempt(n => n + 1) }

  // Keep the loaded range visible during a refresh. New criteria start with one page.
  const loadedPages = useEffectEvent(() => Math.max(1, Math.ceil(rows.length / PAGE)))
  useEffect(() => {
    const request = new AbortController()
    const pages = Array.from({ length: loadedPages() }, (_, i) => trackPage(query, i * PAGE, request.signal))
    Promise.all(pages).then(([first, ...rest]) => {
      if (request.signal.aborted) return
      setFailure(null)
      setResult({ query, syncVersion, analysisVersion, total: first.total, tracks: [first, ...rest].flatMap(page => page.tracks) })
    }).catch(err => { if (!request.signal.aborted) setFailure({ query, message: err.message }) })
    return () => request.abort()
  }, [query, syncVersion, analysisVersion, attempt])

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
    if (!nearEnd || !current || failed || current.syncVersion !== syncVersion || current.analysisVersion !== analysisVersion ||
        current.tracks.length >= current.total) return undefined
    const request = new AbortController()
    trackPage(query, current.tracks.length, request.signal).then(data => {
      if (request.signal.aborted || !data.tracks.length) return
      setResult({ ...current, total: data.total, tracks: [...current.tracks, ...data.tracks] })
    }).catch(err => { if (!request.signal.aborted) setFailure({ query, message: err.message }) })
    return () => request.abort()
  }, [current, nearEnd, failed, query, syncVersion, analysisVersion])

  const reveal = useCallback(i => {
    const el = viewport.current
    if (!el) return
    if (i * row < el.scrollTop) el.scrollTop = i * row
    else if ((i + 1) * row > el.scrollTop + el.clientHeight) el.scrollTop = (i + 1) * row - el.clientHeight
  }, [row])

  const open = useCallback(id => { setOpenId(id); setEmbedOpen(false); setFiltersOpen(false) }, [])
  const close = useCallback(() => { setOpenId(null); setEmbedOpen(false) }, [])

  useEffect(() => {
    if (!wide && (filtersOpen || openId)) return undefined // a sheet owns the keyboard
    const onKey = e => {
      if (e.metaKey || e.ctrlKey || e.altKey || e.target.closest?.('.audio-source')) return
      if (pressesFocused(e)) return
      if (typing(e.target)) {
        if (e.key === 'Escape' || e.key === 'Enter') e.target.blur()
        return
      }
      const move = d => {
        e.preventDefault()
        setCursor(true)
        setSelected(i => { const n = Math.max(0, Math.min(i + d, rows.length - 1)); reveal(n); if (openId && rows[n]) open(rows[n].id); return n })
      }
      if (e.key === 'ArrowDown' || e.key === 'j') move(1)
      else if (e.key === 'ArrowUp' || e.key === 'k') move(-1)
      else if (e.key === 'Enter' && rows[selected]) { e.preventDefault(); open(rows[selected].id) }
      else if (e.key === ' ' && openId) { e.preventDefault(); snippetRef.current?.() }
      else if (e.key === 'Escape' && filtersOpen) { e.preventDefault(); setFiltersOpen(false) }
      else if (e.key === 'Escape' && openId) { e.preventDefault(); close() }
      else if (e.key === '/') { e.preventDefault(); searchRef.current?.focus() }
      else if (e.key === 'f' || e.key === 'F') { e.preventDefault(); setFiltersOpen(v => !v) }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [rows, selected, openId, reveal, open, close, filtersOpen, wide])

  // Tab stops once in the list, on the cursor; while the focus is on a row it follows the arrows.
  useEffect(() => {
    if (viewport.current?.contains(document.activeElement)) viewport.current.querySelector(`[data-i="${selected}"]`)?.focus({ preventScroll: true })
  }, [selected])

  const nameOf = useCallback(id => (byPlaylist[id] ? playlistName(byPlaylist[id]) : 'Playlist'), [byPlaylist])
  const active = activeFilters(f, nameOf)
  const states = sort === 'analysis' || rows.some(t => t.analysis_status !== 'analyzed')  // a column of "Analyzed" says nothing
  const headed = !then.sort && columns(sort, states).some(([key]) => key === sort)  // the table head already shows this order

  const detailProps = { hues, onOpen: open, onClose: close, notify, wide, embedOpen, setEmbedOpen, snippetRef, onAnalysisChange }

  // A dialog hands the focus back by itself; the panel has to do it.
  const closePanel = () => { setFiltersOpen(false); filterButton.current?.focus() }
  // On the phone a sheet; from 1000px a panel beside the table, so the results change in sight.
  const filterBody = done => <LibraryFilters f={f} set={set} params={params} targets={[...targets].sort((a, b) => a.id - b.id)} hues={hues} playlistName={nameOf}
    total={total} sortState={sortState} thenState={thenState} onClear={() => setF(EMPTY)} onDone={() => done()} />

  return <div className={`library ${wide && (openId || filtersOpen) ? 'with-detail' : ''} ${wide && !states ? 'all-analyzed' : ''} ${cursor || openId ? 'cursor' : ''}`}>
    <div className="lib-main">
      <div className="lib-bar" role="search">
        <label className="lib-search">
          <IconSearch size={18} />
          <input ref={searchRef} type="search" placeholder="Search title, artist, album" value={q} aria-label="Search"
            onChange={e => setQ(e.target.value)} enterKeyHint="search" />
          {wide && !q ? <kbd aria-hidden="true">/</kbd> : null}
        </label>
        <button type="button" className={`lib-filter ${active.length ? 'on' : ''}`} ref={filterButton} onClick={() => setFiltersOpen(v => !v)} aria-expanded={filtersOpen}
          aria-label={active.length ? `Filters, ${active.length} active (F)` : 'Filters (F)'} aria-haspopup="dialog">
          <IconSliders size={18} />{wide ? <span>Filters</span> : null}{active.length ? <span className="count num">{active.length}</span> : null}
        </button>
      </div>
      <div className="lib-meta">
        <span className="total" aria-live="polite"><span className="num">{total === null ? failed ? '—' : '…' : total.toLocaleString('en-US')}</span> {total === 1 ? 'track' : 'tracks'}</span>
        {active.length ? <span className="fchips">{active.map(([key, label, cleared]) => <button type="button" key={key} className="fchip" onClick={() => patch(cleared)}
          aria-label={`Remove filter ${label}`}><span>{label}</span><IconX size={14} /></button>)}
          {active.length > 1 ? <button type="button" className="btn ghost" onClick={() => setF(EMPTY)}>Clear all</button> : null}</span> : null}
        {wide && headed ? null : <OrderButton sort={sort} dir={dir} then={then} onOpen={() => setFiltersOpen(true)} />}
      </div>
      {wide && <div className="thead" role="row">
        {columns(sort, states).map(([key, label]) => key
          ? <button type="button" key={label} className={sort === key ? 'on' : ''} onClick={e => (e.shiftKey && key !== sort ? setThen(key) : setSort(key))}
            aria-sort={sort === key ? (dir === 'asc' ? 'ascending' : 'descending') : 'none'} title="Sort; again to reverse. Shift-click to sort by it second">
            {label}{sort === key ? <span className="arrow" data-dir={dir}><SortArrow dir={dir} /></span>
              : then.sort === key ? <span className="arrow second" data-dir={then.dir}><SortArrow dir={then.dir} /></span> : null}</button>
          : <span key={label}>{label}</span>)}
      </div>}
      <div className="viewport" ref={viewport} onScroll={e => setScrollTop(e.currentTarget.scrollTop)} role="grid"
        aria-label="Tracks" aria-rowcount={total || 0} tabIndex={-1}>
        {total === 0 ? <div className="empty"><h2>No tracks</h2>
          <p>{active.length || q ? 'Nothing matches these filters.' : 'Run a sync to import your library.'}</p>
          {active.length || q ? <button type="button" className="btn" onClick={() => { setQ(''); setF(EMPTY) }}>Clear filters</button> : null}</div> : null}
        {total === null && failed ? <LoadError what="the tracks" message={failed.message} onRetry={retry} /> : null}
        {total === null && !failed ? <div className="rows-skeleton" aria-busy="true">{Array.from({ length: 8 }, (_, i) =>
          <div key={i} className="srow" style={{ height: row }}><span className="skeleton ph" /><span className="skeleton" style={{ height: 14, width: `${40 + (i * 13) % 35}%` }} /></div>)}</div> : null}
        <div style={{ height: rows.length * row, position: 'relative' }}>
          {rows.slice(first, last).map((t, k) => {
            const i = first + k
            return <Row key={t.id} t={t} i={i} on={i === selected} wide={wide} states={states} sort={sort} hues={hues} byId={byId}
              style={{ top: i * row, height: row }} onFocus={n => { setCursor(true); setSelected(n) }} onOpen={n => { setSelected(n); open(rows[n].id) }} />
          })}
        </div>
        {current && failed ? <div className="rows-failed" role="alert"><span>Couldn’t load the latest tracks.</span>
          <button type="button" className="btn" onClick={retry}>Try again</button></div> : null}
      </div>
    </div>

    {wide && filtersOpen && <aside className="detail filters-panel" role="dialog" aria-label="Filters"
      onKeyDown={e => { if (e.key === 'Escape') { e.preventDefault(); closePanel() } }}>{filterBody(closePanel)}</aside>}
    {wide && openId && !filtersOpen && <aside className="detail" aria-label="Track detail"><Detail key={openId} id={openId} {...detailProps} /></aside>}
    {!wide && <Sheet open={!!openId} onClose={close} label="Track detail" className="detail-sheet">
      {openId ? <div className="sheet-body"><Detail key={openId} id={openId} {...detailProps} /></div> : null}
    </Sheet>}
    {!wide && <Sheet open={filtersOpen} onClose={() => setFiltersOpen(false)} label="Filters">{filterBody}</Sheet>}
  </div>
}
