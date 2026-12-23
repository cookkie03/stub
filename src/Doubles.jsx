import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, fmt } from './api.js'
import { hueMap, NO_HUE } from './deck/hues.js'
import Sheet from './deck/Sheet.jsx'
import { prepareSnippet } from './deck/useSnippet.js'
import DoublesReview, { Report, plural } from './DoublesReview.jsx'
import { IconCheck, IconChevron, IconHeadphones, IconLeave, IconLock, IconSliders } from './icons.jsx'
import { useMedia } from './useMedia.js'
import './doubles.css'

// Doubles (D057): tracks that sit in more than one place. Every copy stays until its stub is torn off, the last one
// can't be, and nothing reaches Spotify before the review.

const MATCH = { id: 'Same track', recording: 'Same recording', looks_alike: 'Looks alike' }
const MODES = [['skip', 'Skip'], ['protect', 'Protect'], ['change', 'Can change']]
const same = (a, b) => a.playlist_id === b.playlist_id && a.track_id === b.track_id && a.occurrence === b.occurrence
const names = list => list.join(' and ').replace(/ and (?=.* and )/g, ', ')

/** What a stub says. Worked out here as well as on the server, so a tap answers at once. */
export function stubState(group, copy) {
  if (copy.lock === 'read_only') return { text: 'Read-only', Icon: IconLock, off: true, title: 'Not your playlist: Spotify does not let Stub change it' }
  if (copy.lock === 'protected') return { text: 'Protected', Icon: IconLock, off: true, title: 'You protected this playlist: nothing leaves it' }
  if (copy.leave) return { text: 'Leaves', Icon: IconLeave }
  const another = group.copies.some(c => !same(c, copy) && c.owned && !c.leave)
  if (!another) return { text: 'Last copy', Icon: IconCheck, off: true, title: 'One copy always stays in a playlist you own' }
  return { text: 'Stays', Icon: IconCheck }
}

export default function Doubles({ notify, syncVersion }) {
  const wide = useMedia('(min-width: 1000px)')
  const [view, setView] = useState('across')
  const [filters, setFilters] = useState({ match: Object.keys(MATCH), copies: 2 })
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [picked, setPicked] = useState(null)
  const [detail, setDetail] = useState(null)
  const [screen, setScreen] = useState('browse')   // 'browse' | 'review' | 'report'
  const [report, setReport] = useState(null)
  const [sheet, setSheet] = useState(null)         // 'scope' | 'filters' | 'history' | a group (keep only one)
  const [busy, setBusy] = useState(false)
  const [playing, toggleSound] = useListen(notify)
  const writes = useRef(Promise.resolve())
  const asked = useRef(0)
  const shelfRef = useRef(null)

  const query = useMemo(() => {
    const q = new URLSearchParams(/** @type {any} */ ({ view, copies: filters.copies }))
    if (filters.match.length < 3) q.set('match', filters.match.join(','))
    return q.toString()
  }, [view, filters])

  const loadSets = useCallback(async () => {
    const mine = ++asked.current
    try {
      const next = await api(`/api/doubles/sets?${query}`)
      if (mine === asked.current) { setData({ ...next, view }); setError(null) }
    } catch (e) { if (mine === asked.current) setError(e.message) }
  }, [query, view])
  useEffect(() => { loadSets() }, [loadSets, syncVersion])

  const sets = data?.view === view ? data.sets : null
  const current = sets?.find(s => s.key === picked) || (wide ? sets?.[0] : null) || null
  const key = current?.key
  const loadSet = useCallback(async () => {
    if (!key) return
    try {
      const next = await api(`/api/doubles/sets/${key}?${query}`)
      setDetail(d => (next.key === key ? { ...next, query } : d))
    } catch (e) { notify(e.message, 'error') }
  }, [key, query, notify])
  useEffect(() => { loadSet() }, [loadSet, syncVersion])
  const shown = detail && detail.key === key && detail.query === query ? detail : null
  // On the desktop a set is always open; pin it, so deciding its tracks doesn't make the list jump to another one.
  useEffect(() => { if (wide && key && picked !== key) setPicked(key) }, [wide, key, picked])
  useEffect(() => { shelfRef.current?.scrollTo(0, 0) }, [key, view])

  const hues = useMemo(() => hueMap((data?.scope || []).filter(p => p.role === 'target')), [data])
  const tint = useCallback(id => { const h = hues[id] || NO_HUE; return { '--hue': h.bg, '--ink': h.ink } }, [hues])

  // Saves run one after another, so quick taps land in order; a refused one shows what the server really has.
  const save = useCallback((path, body, message) => {
    writes.current = writes.current.then(async () => {
      const result = await api(`/api/doubles/${path}`, { method: 'PUT', body })
      if (message) notify(typeof message === 'function' ? message(result) : message)
      await loadSets()
    }).catch(async e => { notify(e.message, 'error'); await Promise.all([loadSet(), loadSets()]) })
    return writes.current
  }, [loadSet, loadSets, notify])

  const patch = (g, next) => setDetail(d => ({ ...d, groups: d.groups.map(x => (x.key === g.key ? { ...x, ...next } : x)) }))
  const choose = (g, leaves) => {
    const copies = g.copies.map(c => ({ ...c, leave: leaves(c) }))
    patch(g, { copies, kept: false })
    save('choices', { group: g.key, leave: copies.filter(c => c.leave).map(({ playlist_id, track_id, occurrence }) => ({ playlist_id, track_id, occurrence })) })
  }
  const tear = (g, copy) => { if (!stubState(g, copy).off) choose(g, c => (same(c, copy) ? !c.leave : c.leave)) }
  const keepOnly = (g, copy) => choose(g, c => !same(c, copy) && c.lock !== 'protected' && c.lock !== 'read_only')
  const keepAll = g => {
    patch(g, { copies: g.copies.map(c => ({ ...c, leave: false })), kept: true })
    save('kept', { group: g.key }, 'Stub won’t ask about this one again')
  }
  const rule = async (name, playlist_id) => {
    setBusy(true)
    await save('rule', { view, set: key, rule: name, playlist_id, copies: filters.copies, match: filters.match.length < 3 ? filters.match.join(',') : null },
      r => (name === 'clear' ? 'Choices cleared' : `${plural(r.decided, 'track')} decided`))
    await loadSet()
    setBusy(false)
  }
  const refresh = useCallback(() => Promise.all([loadSets(), loadSet()]), [loadSets, loadSet])

  const send = async path => {
    setBusy(true)
    try {
      const done = await api(`/api/doubles/runs/${path}`, { method: 'POST' })
      setSheet(null); setReport(done); setScreen('report')
    } catch (e) { notify(e.message, 'error') }
    setBusy(false)
    refresh()
  }

  if (screen === 'review') {
    return <div className="doubles"><DoublesReview tint={tint} notify={notify} onBack={() => { setScreen('browse'); refresh() }}
      ready={() => writes.current} onDone={r => { setReport(r); setScreen('report'); refresh() }} /></div>
  }
  if (screen === 'report') {
    return <div className="doubles"><Report report={report} busy={busy} onClose={() => { setScreen('browse'); setPicked(null) }}
      onResume={() => send(`${report.id}/resume`)} onRestore={() => send(`${report.id}/restore`)} /></div>
  }

  const filtered = filters.match.length < 3 || filters.copies > 2
  const reset = () => setFilters({ match: Object.keys(MATCH), copies: 2 })
  const looking = (data?.scope || []).filter(p => p.mode !== 'skip').length
  const pending = data?.pending
  const open = picked && current

  return <div className="doubles">
    <h1 className="sr-only">Doubles</h1>
    <div className={`panes ${open ? 'open' : ''}`}>
      <section className="pane shelves" aria-label="Doubles">
        <div className="seg" role="group" aria-label="Compare">
          {[['across', 'Across playlists'], ['inside', 'Inside one playlist']].map(([id, label]) => <button key={id} type="button"
            className={view === id ? 'on' : ''} aria-pressed={view === id} onClick={() => { setView(id); setPicked(null) }}>{label}</button>)}
        </div>
        <div className="tools">
          <button type="button" className="pill" onClick={() => setSheet('scope')} disabled={!data}>
            <span className="ell">Looking in {plural(looking, 'playlist')}</span><IconChevron size={18} /></button>
          <button type="button" className={`pill ${filtered ? 'on' : ''}`} aria-label={filtered ? 'Filters, active' : 'Filters'} onClick={() => setSheet('filters')}><IconSliders size={20} /></button>
        </div>
        {data?.unfinished && <div className="info" role="status"><p>A removal stopped halfway. Finish it before starting another.</p>
          <button type="button" className="btn" disabled={busy} onClick={() => send(`${data.unfinished}/resume`)}>{busy ? 'Resuming…' : 'Resume'}</button></div>}
        {error && !sets ? <div className="none"><h2>Doubles didn’t load</h2><p>{error}</p><button type="button" className="cta" onClick={loadSets}>Try again</button></div>
          : !sets ? <div className="skeleton" style={{ height: 64, marginTop: 16 }} />
            : sets.length ? <>
              <p className="lede"><span className="num">{data.totals.groups}</span> {data.totals.groups === 1 ? 'track' : 'tracks'} {view === 'across'
                ? `${data.totals.groups === 1 ? 'sits' : 'sit'} in more than one playlist.` : `${data.totals.groups === 1 ? 'repeats' : 'repeat'} inside a playlist.`} Open a group to choose what stays.</p>
              <ul className="sets">{sets.map(s => <li key={s.key}><button type="button" className={`set ${s.key === key && (wide || open) ? 'on' : ''}`} aria-current={s.key === key ? 'true' : undefined} onClick={() => setPicked(s.key)}>
                <span className="set-names">{s.playlists.map(p => <span key={p.id} className="wb" style={tint(p.id)}>{p.mode === 'protect' && <IconLock size={14} />}<span className="ell">{p.name}</span></span>)}</span>
                <span className="set-n num">{s.groups}<small>{s.groups === 1 ? 'track' : 'tracks'}</small></span>
                {s.decided > 0 && <span className="set-sub">{s.open ? `${s.decided} decided, ${s.open} to go` : 'All decided'}</span>}
              </button></li>)}</ul></>
              : <div className="none"><h2>No doubles here</h2><p>{filtered ? 'Your filters may hide some matches.' : looking < 2 && view === 'across' ? 'Look in at least two playlists to compare them.' : 'Every track sits in one place. Look in more playlists to compare further.'}</p>
                <button type="button" className="cta" onClick={filtered ? reset : () => setSheet('scope')}>{filtered ? 'Reset filters' : 'Choose playlists'}</button></div>}
        <button type="button" className="link past" onClick={() => setSheet('history')}>Past removals</button>
      </section>
      <section className="pane shelf" aria-label="Tracks" ref={shelfRef} onKeyDown={e => onKeys(e, shown, tear, keepAll)}>
        {current && <>
          <div className="shelf-head">
            <button type="button" className="back" onClick={() => setPicked(null)}><IconChevron size={22} style={{ transform: 'rotate(90deg)' }} />All doubles</button>
            <h2>{view === 'across' ? names(current.playlists.map(p => p.name)) : `Repeated in ${current.playlists[0].name}`}</h2>
            <p className="muted">{plural(current.groups, 'track')} {view === 'across' ? `in ${current.playlists.length === 2 ? 'both' : `all ${current.playlists.length}`}` : 'more than once'}. Tap Stays to take a copy out.</p>
            <div className="hotkeys"><span><kbd>↑</kbd> <kbd>↓</kbd> move</span><span><kbd>1</kbd> to <kbd>9</kbd> stays or leaves</span><span><kbd>A</kbd> keep them all</span></div>
          </div>
          {!shown ? <div className="skeleton" style={{ height: 120, marginTop: 16 }} /> : <>
            <Rule set={current} view={view} scope={data.scope} groups={shown.groups} tint={tint} busy={busy} onRule={rule} />
            {shown.groups.map(g => <Double key={g.key} g={g} tint={tint} playing={playing} onListen={toggleSound} onTear={tear} onKeepAll={keepAll}
              onUndo={() => choose(g, () => false)} onOnly={() => setSheet(g)} />)}</>}
        </>}
      </section>
    </div>
    {pending?.copies > 0 && <div className="dock show"><span className="pile num" aria-hidden="true">{pending.copies}</span>
      <p><span className="visually-hidden">{pending.copies} </span>{pending.copies === 1 ? 'copy leaves' : 'copies leave'} {plural(pending.playlists, 'playlist')}</p>
      <button type="button" className="cta" onClick={() => setScreen('review')}>Review</button></div>}

    <Sheet open={sheet === 'scope'} onClose={() => setSheet(null)} label="Where to look">
      {close => <ScopeSheet scope={data?.scope || []} tint={tint} total={data?.totals.groups} onClose={() => close()}
        onSet={(p, mode) => { setData(d => ({ ...d, scope: d.scope.map(x => (x.id === p.id ? { ...x, mode } : x)) })); save('scope', { playlist_id: p.id, mode }).then(loadSet) }} />}
    </Sheet>
    <Sheet open={sheet === 'filters'} onClose={() => setSheet(null)} label="Filters">
      {close => <div className="sheet-body"><h2>Filters</h2>
        <h3>How they match</h3>
        <div className="choices">{Object.entries(MATCH).map(([id, label]) => { const on = filters.match.includes(id)
          return <button key={id} type="button" className={`choice plain ${on ? 'on' : ''}`} aria-pressed={on} disabled={on && filters.match.length === 1}
            onClick={() => setFilters(f => ({ ...f, match: on ? f.match.filter(m => m !== id) : [...f.match, id] }))}>{label}</button> })}</div>
        <h3>Copies</h3>
        <div className="seg" role="group" aria-label="Copies">{/** @type {[number, string][]} */ ([[2, 'Two or more'], [3, 'Three or more']]).map(([n, label]) => <button key={n} type="button" className={filters.copies === n ? 'on' : ''}
          aria-pressed={filters.copies === n} onClick={() => setFilters(f => ({ ...f, copies: n }))}>{label}</button>)}</div>
        <div className="sheet-foot"><button type="button" className="cta" onClick={() => close()}>Show {plural(data?.totals.groups || 0, 'track')}</button>
          <button type="button" className="cta ghost" onClick={reset}>Reset</button></div></div>}
    </Sheet>
    <Sheet open={sheet === 'history'} onClose={() => setSheet(null)} label="Past removals">
      {() => <History busy={busy} onRestore={id => send(`${id}/restore`)} />}
    </Sheet>
    <Sheet open={typeof sheet === 'object' && sheet !== null} onClose={() => setSheet(null)} label="Keep only one">
      {close => sheet && <div className="sheet-body"><h2>Keep “{sheet.tracks[0].title}” only in</h2><p>The other copies leave.</p>
        <div className="choices last">{sheet.copies.filter(c => c.owned).map(c => <button key={`${c.playlist_id}-${c.track_id}-${c.occurrence}`} type="button" className="choice" style={tint(c.playlist_id)}
          onClick={() => { keepOnly(sheet, c); close() }}><i /><span className="ell">{c.playlist}, #{c.position + 1}</span></button>)}</div></div>}
    </Sheet>
  </div>
}

function Rule({ set, view, scope, groups, tint, busy, onRule }) {
  const sure = groups.filter(g => g.level !== 'looks_alike')
  const alike = groups.length - sure.length
  const inSet = scope.filter(p => set.playlist_ids.includes(p.id))
  if (!sure.length || !inSet.some(p => p.mode === 'change')) return null
  const decided = sure.some(g => g.kept || g.copies.some(c => c.leave))
  const it = sure.length === 1
  const only = id => decided && sure.every(g => !g.kept && g.copies.every(c => (c.playlist_id === id ? !c.leave : c.leave || c.lock === 'protected' || c.lock === 'read_only')))
  return <section className="rule" aria-label="One choice for the whole group">
    <b>{view === 'across' ? `Keep ${it ? 'it' : `all ${sure.length}`} only in` : `For ${it ? 'the sure one' : `the ${sure.length} sure ones`}, keep`}</b>
    <div className="choices">
      {view === 'across'
        ? inSet.filter(p => p.owned).map(p => <button key={p.id} type="button" disabled={busy} className={`choice ${only(p.id) ? 'on' : ''}`} aria-pressed={only(p.id)} style={tint(p.id)}
          onClick={() => onRule('only', p.id)}><i /><span className="ell">{p.name}</span></button>)
        : <><button type="button" className="choice plain" disabled={busy} onClick={() => onRule('first')}>The first added</button>
          <button type="button" className="choice plain" disabled={busy} onClick={() => onRule('last')}>The last added</button></>}
      <button type="button" className="choice plain" disabled={busy} onClick={() => onRule('all')}>{view === 'across' ? 'Every playlist' : 'Every copy'}</button>
    </div>
    <p>You can still change any track below.{alike ? ` ${alike === 1 ? 'One track that only looks alike is' : `${alike} tracks that only look alike are`} left for you to decide.` : ''}</p>
    {decided && <button type="button" className="link" disabled={busy} onClick={() => onRule('clear')}>Clear these choices</button>}
  </section>
}

function Double({ g, tint, playing, onListen, onTear, onKeepAll, onUndo, onOnly }) {
  const t = g.tracks[0]
  const byId = Object.fromEntries(g.tracks.map(x => [x.id, x]))
  const copies = g.copies.filter(c => c.here)
  const again = g.copies.some(c => c.leave && g.copies.some(o => !same(o, c) && o.playlist_id === c.playlist_id && o.track_id === c.track_id && !o.leave))
  return <article className={`double ${g.kept ? 'kept' : ''}`} data-group={g.key} tabIndex={-1} aria-label={t.title}>
    <div>
      <div className="d-top"><span className="art">{t.artwork && <img src={t.artwork} alt="" loading="lazy" referrerPolicy="no-referrer" />}</span>
        <div><h2 className="ell">{t.title}</h2><p className="ell">{g.kept ? `All ${g.copies.length} copies stay` : <>{t.artists} · <span className="num">{fmt.duration(t.duration_ms)}</span></>}</p></div></div>
      {!g.kept && <><p className="why"><b>{MATCH[g.level]}.</b> {g.why}</p>
        {g.others.length > 0 && <p className="note">Another version, not a double: {g.others.join(', ')}.</p>}
        {again && <p className="note">Spotify can’t take out just one of these. Stub removes them all, then puts back the one you keep. Its date added becomes today.</p>}</>}
    </div>
    {!g.kept && <ul className="tickets" aria-label={`Copies of ${t.title}`}>{copies.map(c => {
      const s = stubState(g, c), x = byId[c.track_id], id = `${c.playlist_id}-${c.track_id}-${c.occurrence}`
      return <li key={id} className={`ticket ${c.leave ? 'leaves' : ''}`} style={tint(c.playlist_id)}>
        <div className="t-main"><div className="t-text"><span className="t-name ell">{c.playlist}</span>
          <span className="t-sub ell">#{c.position + 1}{g.level === 'id' ? (c.added_at ? ` · added ${day(c.added_at)}` : '') : ` · ${fmt.duration(x.duration_ms)}${g.level === 'looks_alike' && x.title !== t.title ? ` · ${x.title}` : ''} · ${x.album || 'No album'}`}</span></div>
          {g.level === 'looks_alike' && <button type="button" className={`hear ${playing === id ? 'on' : ''}`} aria-pressed={playing === id}
            aria-label={`Listen to ${x.title} from ${c.playlist}`} onClick={() => onListen(id, c.track_id)}><IconHeadphones size={20} /></button>}</div>
        <button type="button" className="t-stub" disabled={s.off} title={s.title} aria-pressed={!!c.leave} aria-label={`${c.playlist}, position ${c.position + 1}: ${s.text}`}
          onClick={() => onTear(g, c)}><s.Icon size={16} /><span>{s.text}</span></button></li> })}</ul>}
    <div className="d-foot">{g.kept ? <button type="button" className="link" onClick={onUndo}>Undo</button>
      : <><button type="button" className="link" onClick={() => onKeepAll(g)}>Keep them all</button>
        {copies.length === g.copies.length && g.copies.filter(c => c.owned).length > 2 && <button type="button" className="link" onClick={onOnly}>Keep only one…</button>}</>}</div>
  </article>
}

const day = iso => new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })

function onKeys(e, shown, tear, keepAll) {
  if (!shown || e.metaKey || e.ctrlKey || e.altKey) return
  const cards = [...e.currentTarget.querySelectorAll('.double')]
  const at = cards.indexOf(e.target.closest('.double'))
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    const next = cards[Math.max(0, Math.min(cards.length - 1, at + (e.key === 'ArrowDown' ? 1 : -1)))]
    if (next) { e.preventDefault(); next.focus({ preventScroll: true }); next.scrollIntoView({ block: 'nearest' }) }
    return
  }
  const g = shown.groups.find(x => x.key === cards[at]?.dataset.group)
  if (!g || g.kept) return
  if (/^[1-9]$/.test(e.key)) { const c = g.copies.filter(x => x.here)[e.key - 1]; if (c) tear(g, c) }
  if (e.key.toLowerCase() === 'a') { keepAll(g); cards[at].focus({ preventScroll: true }) }
}

function ScopeSheet({ scope, tint, total, onSet, onClose }) {
  /** @type {[string, (p: any) => boolean][]} */
  const parts = [['Targets', p => p.role === 'target'], ['Inboxes', p => p.role === 'intake'], ['Archive', p => p.role === 'archive']]
  return <div className="sheet-body"><h2>Where to look</h2><p className="muted">Protected playlists are compared too, but nothing ever leaves them.</p>
    {parts.map(([label, of]) => { const list = scope.filter(of)
      return list.length > 0 && <div key={label}><h3>{label}</h3><ul className="scope">{list.map(p => <li key={p.id}>
        <div className="who" style={tint(p.id)}>{p.role === 'target' && <span className="swatch" />}<b className="ell">{p.name}</b>
          <span className="muted">{p.can_change ? <><span className="num">{p.tracks}</span> tracks</> : 'Read-only'}</span></div>
        <div className="seg" role="group" aria-label={p.name}>{MODES.map(([id, text]) => <button key={id} type="button" className={p.mode === id ? 'on' : ''} aria-pressed={p.mode === id}
          disabled={id === 'change' && !p.can_change} onClick={() => onSet(p, id)}>{text}</button>)}</div></li>)}</ul></div> })}
    <div className="sheet-foot"><button type="button" className="cta" onClick={onClose}>Show {plural(total || 0, 'track')}</button></div></div>
}

function History({ busy, onRestore }) {
  const [runs, setRuns] = useState(null)
  const [error, setError] = useState(null)
  useEffect(() => { api('/api/doubles/runs').then(r => setRuns(r.runs)).catch(e => setError(e.message)) }, [])
  return <div className="sheet-body"><h2>Past removals</h2>
    {error ? <p role="alert">{error}</p> : !runs ? <div className="skeleton" style={{ height: 60 }} /> : !runs.length ? <p className="muted">Nothing removed yet.</p>
      : <ul className="ledger">{runs.map(r => <li key={r.id}><div><b>{plural(r.tally.done, 'copy', 'copies')} {r.kind === 'restore' ? 'put back' : 'removed'}</b>
        <p>{fmt.ago(r.created_at)}{r.tally.skipped ? `, ${r.tally.skipped} skipped` : ''}{r.status === 'completed' ? '' : `, ${r.status}`}</p></div>
        {r.can_restore && <button type="button" className="btn" disabled={busy} onClick={() => onRestore(r.id)}>Put back</button>}</li>)}</ul>}</div>
}

/** One 30 s snippet at a time, streamed like the Deck's and never stored. */
function useListen(notify) {
  const [playing, setPlaying] = useState(null)
  const audio = useRef(null)
  useEffect(() => () => { audio.current?.pause(); audio.current = null }, [])
  const toggle = useCallback((id, trackId) => {
    audio.current?.pause()
    if (playing === id) { setPlaying(null); return }
    prepareSnippet(trackId)
    const a = new Audio(`/api/tracks/${encodeURIComponent(trackId)}/snippet`)
    audio.current = a
    a.onended = () => setPlaying(p => (p === id ? null : p))
    setPlaying(id)
    a.play().catch(() => {
      if (audio.current !== a || a.paused === false) return
      setPlaying(p => (p === id ? null : p))
      if (a.error) notify('No snippet for this track yet', 'error')
    })
  }, [playing, notify])
  return [playing, toggle]
}
