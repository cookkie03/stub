import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api } from './api.js'
import { hueMap, NO_HUE } from './deck/hues.js'
import Sheet from './deck/Sheet.jsx'
import { LoadError } from './LoadError.jsx'
import { useNet } from './offline/net.js'
import { BriefForm, LimitsSheet, TagsSheet, useSentence } from './SetsBrief.jsx'
import { CreateScreen, ReportScreen } from './SetsCreate.jsx'
import { CompareSheet, JoinSheet, RunPane, TrackSheet } from './SetsRun.jsx'
import { EMPTY, hasTheme, plural, sameBrief, suggestName } from './setsText.js'
import { useListen } from './useListen.js'
import './sets.css'

// Sets (D058): say what a playlist should do, look at how it moves, change it by hand, then create it on Spotify.

const DRAFT = 'stub.sets.draft'  // this tab only: what was being written, and which set was open
const read = () => { try { return JSON.parse(sessionStorage.getItem(DRAFT)) || {} } catch { return {} } }

export default function Sets({ notify, syncVersion }) {
  const { up } = useNet()
  const [start] = useState(read)
  const [brief, setBrief] = useState({ ...EMPTY, ...start.brief })
  const [openId, setOpenId] = useState(start.id || null)
  const [set, setSet] = useState(null)
  const [screen, setScreen] = useState(start.id ? 'run' : 'brief')   // brief | run | create | report
  const [list, setList] = useState(null)
  const [playlists, setPlaylists] = useState(null)
  const [options, setOptions] = useState(null)
  const [count, setCount] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(null)          // build | create
  const [sheet, setSheet] = useState(null)        // { kind, ... }
  const [okay, setOkay] = useState(() => new Set())
  const [playing, onPlay] = useListen(notify)
  const reader = useSentence(brief.sentence, up)
  const latest = useRef(null)                     // the set as the server last had it: edits queue up on it
  const writes = useRef(Promise.resolve())
  const head = useRef(null)
  const arriving = useRef(false)
  const draft = useRef(start.id ? start.brief : null)

  const show = useCallback(next => { latest.current = next; setSet(next); return next }, [])
  const change = useCallback(patch => setBrief(b => ({ ...b, ...patch })), [])

  const loadList = useCallback(async () => {
    try {
      const [sets, lists] = await Promise.all([api('/api/sets'), api('/api/playlists')])
      setList(sets); setPlaylists(lists.playlists); setError(null)
    } catch (e) { setError(e.message) }
    api('/api/sets/options').then(setOptions).catch(() => {})  // tags are extra: the brief works without
  }, [])
  useEffect(() => { loadList() }, [loadList, syncVersion])

  const open = useCallback(async (id, number) => {
    try {
      const next = show(await api(`/api/sets/${id}${number ? `?version=${number}` : ''}`))
      setOpenId(id); setBrief({ ...EMPTY, ...next.version.brief })
      return next
    } catch (e) {
      if (e.status === 404) { setOpenId(null); setScreen('brief') }
      notify(e.message, 'error')
      return null
    }
  }, [notify, show])
    useEffect(() => { if (up && openId && !latest.current) open(openId).then(next => {
    if (!next) return
    if (draft.current) { setBrief({ ...EMPTY, ...draft.current }); draft.current = null }  // what was being written before the reload
    else if (['creating', 'paused'].includes(next.status)) setScreen('report')
  }) }, [up])  // only when the connection comes back
  useEffect(() => { try { sessionStorage.setItem(DRAFT, JSON.stringify({ brief, id: openId })) } catch { /* private mode */ } }, [brief, openId])

  const query = useMemo(() => JSON.stringify({ ...brief, sentence: '' }), [brief])
  useEffect(() => {
    if (!up) return undefined
    const request = new AbortController()
    const timer = setTimeout(() => api('/api/sets/count', { method: 'POST', body: JSON.parse(query), signal: request.signal }).then(setCount).catch(() => { if (!request.signal.aborted) setCount(null) }), 250)
    return () => { clearTimeout(timer); request.abort() }
  }, [query, up, syncVersion])

  const targets = useMemo(() => (playlists || []).filter(p => p.role === 'target'), [playlists])
  const hues = useMemo(() => hueMap(targets), [targets])
  const tint = useCallback(id => { const h = hues[id] || NO_HUE; return { '--hue': h.bg, '--ink': h.ink } }, [hues])
  const nameOf = useCallback(id => (playlists || []).find(p => p.id === id)?.name || 'a playlist that is gone', [playlists])

  const goto = next => { setSheet(null); setScreen(next); arriving.current = next === 'run' }
  useEffect(() => {  // once the set is on screen: start at its top, with the focus on its name
    if (!arriving.current || !head.current) return
    arriving.current = false
    head.current.focus({ preventScroll: true })
    head.current.closest('.pane').scrollTo(0, 0)
  })

  // ----- building
  const build = async (without = false) => {
    const asked = without ? { ...brief, sentence: '' } : brief
    if (without) setBrief(asked)
    setBusy('build')
    try {
      await writes.current
      const now = latest.current
      const next = now ? await api(`/api/sets/${now.id}/versions`, { method: 'POST', body: { revision: now.revision, base: now.version.number, brief: asked } })
        : await api('/api/sets', { method: 'POST', body: { name: suggestName(asked, nameOf), brief: asked } })
      show(next); setOpenId(next.id); setBrief({ ...EMPTY, ...next.version.brief }); goto('run'); loadList()
    } catch (e) { notify(e.message, 'error') }
    setBusy(null)
  }

  // ----- edits: shown at once, saved one after another on what the server last had
  const edit = (make, { message = '', leaveOut = [], undo = true } = {}) => {
    const before = latest.current
    if (!before) return
    const apply = s => {
      const items = make(s.version.items)
      const pairs = new Map(s.version.joins.map((j, i) => [`${s.version.items[i].track_id}>${s.version.items[i + 1]?.track_id}`, j]))
      const joins = items.slice(1).map((t, i) => pairs.get(`${items[i].track_id}>${t.track_id}`) || { verdict: 'waiting' })
      return { ...s, version: { ...s.version, items, joins } }
    }
    setSet(apply)
    writes.current = writes.current.then(async () => {
      const now = latest.current, items = make(now.version.items)
      const next = await api(`/api/sets/${now.id}/versions/${now.version.number}`, { method: 'PATCH', body: { revision: now.revision, leave_out: leaveOut, items: items.map(t => ({ track_id: t.track_id, pinned: t.pinned })) } })
      show(next)
      if (leaveOut.length) setBrief(b => ({ ...b, out_tracks: next.version.brief.out_tracks }))
      const old = now.version.items
      if (message) notify(message, 'info', undo ? { label: 'Undo', run: () => { edit(() => old, { undo: false }); if (leaveOut.length) setBrief(b => ({ ...b, out_tracks: b.out_tracks.filter(t => !leaveOut.includes(t)) })) } } : null)
    }).catch(async e => { notify(e.message, 'error'); await open(before.id) })
  }
  const move = (from, to) => {
    const items = latest.current?.version.items || [], track = set.version.items[from]
    if (!track || to < 0 || to >= items.length) return
    edit(list => { const rest = list.filter(t => t.track_id !== track.track_id); rest.splice(to, 0, { ...track, pinned: true }); return rest }, { message: `${track.title} pinned at ${to + 1}` })
  }
  const pin = i => { const id = set.version.items[i].track_id; edit(list => list.map(t => (t.track_id === id ? { ...t, pinned: !t.pinned } : t))) }
  const drop = i => { const t = set.version.items[i]; setSheet(null); edit(list => list.filter(x => x.track_id !== t.track_id), { message: `${t.title} is out of this set`, leaveOut: [t.track_id] }) }
  const fresh = t => ({ level: 0.5, heard: true, in_library: true, duration_ms: 0, how: 'swapped', ...t, pinned: true })
  const swap = (i, t) => { const old = set.version.items[i].track_id; setSheet(null); edit(list => list.map(x => (x.track_id === old ? fresh(t) : x)), { message: `${t.title} is in at ${i + 1}` }) }
  const insert = (i, t) => { setSheet(null); edit(list => [...list.slice(0, i), fresh(t), ...list.slice(i)], { message: `${t.title} added at ${i + 1}` }) }
  const rate = async (i, worked) => {
    const [a, b] = set.version.items.slice(i, i + 2)
    setSet(s => ({ ...s, version: { ...s.version, joins: s.version.joins.map((j, n) => (n === i ? { ...j, worked } : j)) } }))
    try { await api(`/api/sets/${set.id}/ratings`, { method: 'PUT', body: { from_track: a.track_id, to_track: b.track_id, worked } }) } catch (e) { notify(e.message, 'error'); open(set.id, set.version.number) }
  }
  const startOver = () => { latest.current = null; setSet(null); setOpenId(null); setBrief(EMPTY); goto('brief') }
  const remove = async () => {
    try { await writes.current; await api(`/api/sets/${set.id}`, { method: 'DELETE' }); startOver(); loadList(); notify('The set is deleted') } catch (e) { notify(e.message, 'error') }
  }

  // ----- Spotify
  const send = async (path, body) => {
    setBusy('create')
    try {
      await writes.current
      show(await api(`/api/sets/${set.id}/${path}`, { method: 'POST', body })); setScreen('report'); loadList()
    } catch (e) {
      notify(e.message, 'error')
      if (e.status !== 0) await open(set.id)
      else { show(null); setScreen('run') }  // Stub may have gone on without us: nothing more until it says how far it got
    }
    setBusy(null)
  }
  const toCreate = async () => { await writes.current; setSet(latest.current); goto('create') }

  if (error && !list) return <div className="sets"><LoadError what="your sets" message={error} onRetry={loadList} /></div>
  const rough = set ? set.version.joins.filter((j, i) => j.verdict === 'rough' && !okay.has(`${set.version.items[i].track_id}>${set.version.items[i + 1]?.track_id}`)).length : 0
  if (set && screen === 'create') return <div className="sets"><CreateScreen set={set} rough={rough} busy={busy === 'create'} online={up} onBack={() => goto('run')}
    onCreate={details => send('create', { version: set.version.number, hash: set.version.hash, ...details })} /></div>
  if (set?.run && screen === 'report') return <div className="sets"><ReportScreen set={set} busy={busy === 'create'} online={up} onBack={() => goto('run')} onNew={startOver}
    onResume={body => send('resume', body)} onAbandon={() => send('abandon')} /></div>

  const waiting = brief.sentence.trim() !== '' && reader.status !== 'ready'
  const stale = set && !sameBrief(set.version.brief, brief)
  const pins = set ? set.version.items.filter(t => t.pinned).length : 0
  const halfway = set && ['creating', 'paused'].includes(set.status)
  const enough = count && count.fits >= 2
  const canBuild = up && !busy && (set || !openId) && hasTheme(brief) && enough && !waiting && !halfway
  const listen = { playing, onPlay }
  const artists = set ? [...new Set(set.version.items.flatMap(t => t.artists.split(', ')))] : []
  return <div className="sets">
    <div className={`panes ${screen === 'run' && openId ? 'open' : ''}`}>
      <section className="pane shelves" aria-label="Brief">
        {list ? <BriefForm {...{ brief, targets, tint, options, reader }} set={change} sets={list.sets} sentences={list.sentences} online={up} current={openId}
          onLimits={() => setSheet({ kind: 'limits' })} onTags={() => setSheet({ kind: 'tags' })} onNew={startOver} onOpen={id => open(id).then(next => { if (next) goto('run') })} />
          : <div className="skeleton" style={{ height: 160, marginTop: 20 }} aria-busy="true" />}
      </section>
      <section className="pane shelf" aria-label="Set">
        {set ? <RunPane set={set} okay={okay} frozen={!up} headRef={head} onBack={() => goto('brief')} onVersion={n => { writes.current.then(() => open(set.id, n)) }} onCompare={() => setSheet({ kind: 'compare' })}
          onTrack={id => setSheet({ kind: 'track', id })} onJoin={at => setSheet({ kind: 'join', at })} onMove={move} onReport={() => goto('report')} onDelete={() => setSheet({ kind: 'delete' })} />
          : openId ? <div className="skeleton" style={{ height: 200 }} aria-busy="true" />
            : <div className="none"><h2 className="big">Your set appears here</h2><p>Every track comes from your analyzed library. Nothing reaches Spotify until you say so.</p></div>}
      </section>
    </div>
    <div className="dock">
      {screen === 'run' && set ? <>
        <p>{!up ? 'Reading only, without a connection' : waiting ? 'The sentence is not read yet' : stale ? 'The brief has changed' : pins ? `${plural(pins, 'track')} pinned` : <span className="muted">Pin what must stay</span>}</p>
        <button type="button" className="cta ghost" disabled={!canBuild} onClick={() => build()}>{busy === 'build' ? 'Building…' : stale ? 'Build again' : pins ? 'Rebuild the rest' : 'Try another'}</button>
        <button type="button" className="cta" disabled={!up || Boolean(busy) || halfway} onClick={toCreate}>Create…</button></>
        : <><Fits {...{ up, brief, count, waiting, reader }} />
          {waiting && ['failed', 'unavailable', 'reading'].includes(reader.status) && (brief.targets.length > 0 || brief.want.length > 0) ? <button type="button" className="cta ghost" disabled={!up || Boolean(busy) || !enough || halfway} onClick={() => build(true)}>Without it</button> : null}
          <button type="button" className="cta" disabled={!canBuild} onClick={() => build()}>{busy === 'build' ? 'Building…' : set ? 'Build again' : 'Build the set'}</button></>}
    </div>
    <Sheet open={Boolean(sheet)} onClose={() => setSheet(null)} label={{ limits: 'Limits', tags: 'Tags', track: 'Track', join: 'Join', compare: 'Compare versions', delete: 'Delete this set' }[sheet?.kind] || 'Set'}>
      {close => (sheet?.kind === 'limits' ? <LimitsSheet brief={brief} set={change} artists={artists} onClose={() => close()} />
        : sheet?.kind === 'tags' ? <TagsSheet options={options} brief={brief} set={change} canSay={options.sentence} onClose={() => close()} onSay={text => { change({ sentence: text }); close() }} />
          : sheet?.kind === 'track' && set ? <TrackSheet set={set} trackId={sheet.id} listen={listen} frozen={!up || halfway} targetNames={set.version.brief.targets.map(nameOf)} onPin={pin} onDrop={drop} onMove={move} onSwap={swap} onRate={rate} />
            : sheet?.kind === 'join' && set ? <JoinSheet set={set} at={sheet.at} listen={listen} frozen={!up || halfway} onInsert={insert} onSwap={swap} onRate={rate} onKeep={pair => { setOkay(o => new Set(o).add(pair)); close() }} />
              : sheet?.kind === 'compare' && set ? <CompareSheet set={set} onVersion={n => { open(set.id, n); close() }} />
                : sheet?.kind === 'delete' && set ? <div className="sheet-body"><h2>Delete “{set.name}”?</h2><p className="muted">Its versions leave Stub and cannot come back.{set.spotify_id ? ' The playlist on Spotify stays.' : ''}</p>
                  <button type="button" className="cta" onClick={remove}>Delete the set</button><button type="button" className="cta ghost" onClick={() => close()}>Keep it</button><div className="spacer" /></div> : null)}
    </Sheet>
  </div>
}

function Fits({ up, brief, count, waiting, reader }) {
  if (!up) return <p>Building a set needs the connection</p>
  if (!hasTheme(brief)) return <p>Choose a playlist, a tag or a sentence</p>
  if (!count) return <p className="muted">Counting…</p>
  const top = count.removed.find(r => r.key !== 'heard')
  if (count.fits < count.needed) return <p role="status">Only {plural(count.fits, 'track')} fit, of about {count.needed}. {top ? <span className="muted">{top.label}: {top.tracks.toLocaleString('en-US')}.</span> : null}</p>
  if (waiting && reader.status === 'reading') return <p role="status">Reading your sentence, {reader.seconds} s</p>
  if (waiting) return <p>{reader.status === 'new' ? 'Your sentence is not read yet' : 'Your sentence could not be read'}</p>
  const unheard = count.removed.find(r => r.key === 'heard')
  return <p role="status">{plural(count.fits, 'track')} fit. {unheard ? <span className="muted">{unheard.tracks.toLocaleString('en-US')} not analyzed, left out.</span> : null}</p>
}
