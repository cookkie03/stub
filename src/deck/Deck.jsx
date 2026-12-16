import { useMotionValue } from 'motion/react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, fmt } from '../api.js'
import { IconCheck, IconChevron, IconLater, IconRewind, IconShuffle, IconUp, IconX } from '../icons.jsx'
import { hueMap, NO_HUE } from './hues.js'
import { PlaylistCover } from '../PlaylistCover.jsx'
import Sheet from './Sheet.jsx'
import { FromInbox, LeavingCard, NextCard, SwipeCard } from './SwipeCard.jsx'
import { useSnippet } from './useSnippet.js'

// The Deck: one proposal on top, decided with a gesture.
// right approve · left reject · up pick a Target · down later. Keys: ← → ↑ ↓, Enter, X, 1–9, U, A, Space, I.

const typing = el => el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT' || el.isContentEditable)
const intakeName = p => (p.kind === 'liked' ? 'Liked Songs' : p.name)

export default function Deck({ notify, onApplied, onSync, syncing }) {
  const [playlists, setPlaylists] = useState(null)
  const [targets, setTargets] = useState([])
  const [items, setItems] = useState(null)
  const [source, setSource] = useState('')
  const [history, setHistory] = useState([])
  const [groups, setGroups] = useState({})       // target id -> approved, not yet applied
  const [sheet, setSheet] = useState(null)       // 'targets' | 'details' | 'counter'
  const [leaving, setLeaving] = useState([])
  const [enterFrom, setEnterFrom] = useState(null)
  const [upLearned, setUpLearned] = useState(() => Number(localStorage.getItem('deck.upSwipes') || 0) >= 3)
  const pileRef = useRef(null)
  const x = useMotionValue(0)
  const y = useMotionValue(0)

  const loadMeta = useCallback(async () => {
    const [pl, tg, pv] = await Promise.all([api('/api/playlists'), api('/api/targets'), api('/api/proposals/apply/preview')])
    setPlaylists(pl.playlists)
    setTargets(tg.targets)
    setGroups(Object.fromEntries((pv.groups || []).map(g => [g.target_id, g.tracks])))
  }, [])
  const loadQueue = useCallback(async () => {
    const p = new URLSearchParams({ status: 'pending', sort: 'confidence', dir: 'desc' })
    if (source) p.set('source', source)
    const data = await api(`/api/proposals?${p}`)
    setItems(data.proposals)
  }, [source])
  useEffect(() => { loadMeta().catch(err => notify(err.message, 'error')) }, [loadMeta, notify])
  useEffect(() => { loadQueue().catch(err => notify(err.message, 'error')) }, [loadQueue, notify])

  const hues = useMemo(() => hueMap(targets), [targets])
  const byId = useMemo(() => Object.fromEntries(targets.map(t => [t.id, t])), [targets])
  const intakes = useMemo(() => (playlists || []).filter(p => p.role === 'intake'), [playlists])
  const keyed = useMemo(() => [...targets].sort((a, b) => a.id - b.id), [targets]) // 1–9 follow the wheel
  const approved = Object.values(groups).reduce((n, v) => n + v, 0)
  const current = items?.[0] || null
  const next = items?.[1] || null

  const bandFor = useCallback(item => {
    const t = byId[item?.target_playlist_id]
    return t ? { ...hues[t.id], name: t.name, fit: item.confidence } : { ...NO_HUE, name: null }
  }, [byId, hues])
  const fitFor = useMemo(() => {
    const map = {}
    if (!current) return map
    if (current.target_playlist_id) map[current.target_playlist_id] = current.confidence
    for (const alt of current.alternatives || []) map[alt.playlist_id] = alt.confidence
    return map
  }, [current])
  const alternatives = useMemo(() => (current?.alternatives || [])
    .filter(a => a.playlist_id !== current.target_playlist_id && byId[a.playlist_id])
    .sort((a, b) => b.confidence - a.confidence).slice(0, 2)
    .map(a => ({ id: a.playlist_id, name: byId[a.playlist_id].name, fit: a.confidence, ...hues[a.playlist_id] })), [current, byId, hues])


  // Optimistic writes, sent in order. A refused write puts the card back where it was.
  const writes = useRef(Promise.resolve())
  const send = useCallback((id, body, onFail) => {
    writes.current = writes.current
      .then(() => api(`/api/proposals/${id}`, { method: 'PATCH', body }))
      .catch(err => { onFail(); notify(err.message, 'error') })
    return writes.current
  }, [notify])

  // Move or copy, for this track only (D042). Optimistic; every Inbox it sits in follows.
  const toggleKeep = useCallback(() => {
    if (!current) return
    const moves = (current.sources || []).some(s => s.editable && s.moves)
    const keep = moves
    const patch = list => list.map(p => p.id !== current.id ? p : { ...p, keep_in_source: keep,
      sources: p.sources.map(s => ({ ...s, keep_in_source: keep, moves: s.editable && !keep })) })
    const before = current
    setItems(patch)
    send(current.id, { keep_in_source: keep }, () => setItems(list => list.map(p => p.id === before.id ? before : p)))
  }, [current, send])

  const fly = useCallback((item, dir, velocity, band) => {
    const id = `${item.id}-${performance.now()}`
    const r = pileRef.current?.getBoundingClientRect()
    const land = r ? { x: r.left + r.width / 2, y: r.top + r.height / 2 } : null
    setLeaving(l => [...l, { id, item, dir, band, land, velocity: velocity || { x: 0, y: 0 }, from: { x: x.get(), y: y.get() } }])
  }, [x, y])

  const decide = useCallback((status, targetId, velocity) => {
    if (!current) return
    const target = targetId ?? current.target_playlist_id
    if (status === 'approved' && !target) { setSheet('targets'); return }
    const item = current
    const body = { status }
    if (status === 'approved' && target !== item.target_playlist_id) body.target_playlist_id = target
    const dir = status === 'approved' ? 'right' : 'left'
    const entry = { kind: 'decision', item, prevTarget: item.target_playlist_id, status, target, dir }
    navigator.vibrate?.(status === 'approved' ? 10 : 6)  // a tick on Android; iOS has no web haptics
    fly(item, dir, velocity, status === 'approved' ? { ...hues[target], name: byId[target]?.name, fit: fitFor[target] } : bandFor(item))
    setHistory(h => [...h.slice(-49), entry])
    setItems(list => list.filter(p => p.id !== item.id))
    setEnterFrom(null)
    if (status === 'approved') setGroups(g => ({ ...g, [target]: (g[target] || 0) + 1 }))
    send(item.id, body, () => {
      setHistory(h => h.filter(e => e !== entry))
      setItems(list => [item, ...list.filter(p => p.id !== item.id)])
      if (status === 'approved') setGroups(g => ({ ...g, [target]: Math.max(0, (g[target] || 1) - 1) }))
    })
  }, [current, fly, hues, byId, fitFor, bandFor, send])

  const later = useCallback(velocity => {
    if (!current || items.length < 2) { notify('This is the last card in the deck'); return }
    const item = current
    fly(item, 'down', velocity, bandFor(item))
    setHistory(h => [...h.slice(-49), { kind: 'later', item, dir: 'down' }])
    setItems(list => [...list.slice(1), item])
    setEnterFrom(null)
  }, [current, items, fly, bandFor, notify])

  const undo = useCallback(() => {
    const last = history[history.length - 1]
    if (!last) return
    setHistory(h => h.slice(0, -1))
    setEnterFrom(last.dir)
    if (last.kind === 'later') {
      setItems(list => [last.item, ...list.filter(p => p.id !== last.item.id)])
      return
    }
    setItems(list => [last.item, ...list])
    if (last.status === 'approved') setGroups(g => ({ ...g, [last.target]: Math.max(0, (g[last.target] || 1) - 1) }))
    notify(`Undone · ${last.item.title}`)
    const body = { status: 'pending' }
    if (last.prevTarget) body.target_playlist_id = last.prevTarget
    send(last.item.id, body, () => {
      setItems(list => list.filter(p => p.id !== last.item.id))
      setHistory(h => [...h, last])
      if (last.status === 'approved') setGroups(g => ({ ...g, [last.target]: (g[last.target] || 0) + 1 }))
    })
  }, [history, notify, send])

  const onCommit = useCallback((dir, velocity) => {
    if (dir === 'right') decide('approved', undefined, velocity)
    else if (dir === 'left') decide('rejected', undefined, velocity)
    else if (dir === 'up') {
      setSheet('targets')
      const n = Number(localStorage.getItem('deck.upSwipes') || 0) + 1
      localStorage.setItem('deck.upSwipes', String(n))
      if (n >= 3) setUpLearned(true)
    }
    else if (dir === 'down') later(velocity)
  }, [decide, later])

  const snippet = useSnippet(current, next, { onNext: () => later(), onPrevious: undo })
  const onListen = useCallback(() => { snippet.toggle() }, [snippet])

  // Shuffle (#11): a fresh draw over what is still pending, weighted by fit. The cards on top right now go behind
  // every other candidate, so a new pass does not replay them; decisions already made are not pending, so never return.
  const [shuffling, setShuffling] = useState(false)
  const shuffle = useCallback(async () => {
    if (shuffling || !items) return
    setShuffling(true)
    try {
      await writes.current  // decisions still on their way to the server would otherwise come back as pending
      const recent = items.slice(0, 15).map(i => i.track_id)
      const p = new URLSearchParams({ status: 'pending', sort: 'shuffle', recent: recent.join(',') })
      if (source) p.set('source', source)
      const data = await api(`/api/proposals?${p}`)
      if (data.proposals.length < 2) { notify(data.proposals.length ? 'Only one card is left to sort' : 'Nothing left to sort'); return }
      const fresh = data.proposals.filter(c => !recent.includes(c.track_id)).length
      setItems(data.proposals)
      setEnterFrom(null)
      notify(fresh ? `Shuffled: ${fresh} other ${fresh === 1 ? 'card comes' : 'cards come'} first` : 'Nothing else to show: same cards, new order')
    } catch (err) { notify(err.message, 'error') } finally { setShuffling(false) }
  }, [shuffling, items, source, notify])

  const openCounter = useCallback(() => { writes.current.then(() => setSheet('counter')) }, [])

  useEffect(() => {
    if (sheet) return undefined
    const onKey = e => {
      if (typing(e.target) || e.metaKey || e.ctrlKey || e.altKey) return
      const k = e.key
      const hit = fn => { e.preventDefault(); fn() }
      if (/^[1-9]$/.test(k)) { const t = keyed[Number(k) - 1]; if (t && current) hit(() => decide('approved', t.id)) }
      else if (k === 'ArrowRight' || k === 'Enter') { if (current) hit(() => decide('approved')) }
      else if (k === 'ArrowLeft' || k === 'x' || k === 'X' || k === 'Backspace') { if (current) hit(() => decide('rejected')) }
      else if (k === 'ArrowUp') { if (current) hit(() => setSheet('targets')) }
      else if (k === 'ArrowDown') { if (current) hit(() => later()) }
      else if (k === 'u' || k === 'U') hit(undo)
      else if (k === 's' || k === 'S') hit(shuffle)
      else if ((k === 'a' || k === 'A') && approved) hit(openCounter)
      else if (k === ' ') { if (current) hit(onListen) }
      else if (k === 'i' || k === 'I') { if (current) hit(() => setSheet('details')) }
      else if (k === 'k' || k === 'K') { if (current) hit(toggleKeep) }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [sheet, keyed, current, decide, later, undo, shuffle, approved, openCounter, onListen, toggleKeep])

  const finishApply = useCallback(summary => {
    setGroups({})
    setHistory([])
    notify(`Applied ${summary.applied} proposals${summary.conflicts ? ` · ${summary.conflicts} conflicts` : ''}`, summary.conflicts ? 'error' : 'info')
  }, [notify])

  if (!playlists || !items) return <div className="deck" aria-busy="true"><DeckSkeleton /></div>

  const rail = keyed.filter(t => groups[t.id]).map(t => ({ id: t.id, n: groups[t.id], bg: hues[t.id].bg, name: t.name }))

  return <div className="deck">
    <div className="deck-bar">
      <label className="source">
        <span className="sr-only">Source</span>
        <select value={source} onChange={e => setSource(e.target.value)}>
          <option value="">All Inboxes{source === '' ? ` · ${items.length}` : ''}</option>
          {intakes.map(p => <option key={p.id} value={p.id}>{intakeName(p)} · {String(p.id) === String(source) ? items.length : p.pending || 0}</option>)}
        </select>
        <IconChevron size={18} />
      </label>
      <button type="button" className={`shuffle ${shuffling ? 'busy' : ''}`} onClick={shuffle} disabled={items.length < 2 || shuffling}
        aria-label="Shuffle the deck (S)" title="Shuffle: draw a new set of cards to sort">
        <IconShuffle size={20} /><span>Shuffle</span>
      </button>
      <button type="button" className="stubs" onClick={openCounter} disabled={!approved}
        aria-label={approved ? `${approved} approved tracks: open the summary to apply them on Spotify` : 'No approved tracks'}>
        <span className="stubs-n num">{approved}</span>
        <span ref={pileRef} className={`pile pile-${Math.min(approved, 3)}`} aria-hidden="true">
          <span className="stub back2" /><span className="stub back1" />
          <span className="stub num">{String(approved).padStart(3, '0')}</span>
        </span>
      </button>
    </div>

    <div className="rail" aria-hidden="true">
      {rail.map(r => <i key={r.id} style={{ flexGrow: r.n, background: r.bg }} />)}
      <i className="rest" style={{ flexGrow: Math.max(1, items.length) }} />
    </div>

    <div className="stack">
      {!current ? <DeckEmpty approved={approved} onApply={openCounter} onSync={onSync} syncing={syncing}
        canUndo={history.length > 0} onUndo={undo} />
        : <>
          {next && <NextCard key={`next-${next.id}`} item={next} band={bandFor(next)} x={x} y={y} />}
          <SwipeCard key={current.id} item={current} band={bandFor(current)} alternatives={alternatives}
            x={x} y={y} enterFrom={enterFrom} onCommit={onCommit} onDetails={() => setSheet('details')}
            onListen={onListen} snippet={snippet}
            onSendTo={id => decide('approved', id)} onMore={() => setSheet('targets')} onKeep={toggleKeep} />
        </>}
      {leaving.map(l => <LeavingCard key={l.id} item={l.item} band={l.band} from={l.from} dir={l.dir} velocity={l.velocity} land={l.land}
        onDone={() => setLeaving(list => list.filter(v => v.id !== l.id))} />)}
    </div>

    {current && !upLearned ? <p className="up-hint" aria-hidden="true"><IconUp size={16} /> Drag up for another Target</p> : null}
    <div className="thumbs" role="toolbar" aria-label="Decisione">
      <button type="button" className="tb small" onClick={undo} disabled={!history.length} aria-label="Undo last decision (U)"><IconRewind size={20} /></button>
      <button type="button" className="tb reject" onClick={() => decide('rejected')} disabled={!current} aria-label="Reject (←)"><IconX size={28} /></button>
      <button type="button" className="tb approve" onClick={() => decide('approved')} disabled={!current}
        aria-label={current?.target_playlist_id ? `Approve into ${byId[current.target_playlist_id]?.name} (→)` : 'Pick a Target'}>
        <IconCheck size={34} /></button>
      <button type="button" className="tb small" onClick={() => later()} disabled={!current || items.length < 2} aria-label="Move to the end of the deck (↓)"><IconLater size={20} /></button>
    </div>
    <p className="keys" aria-hidden="true"><span><kbd>←</kbd><kbd>→</kbd> decide</span><span><kbd>↑</kbd> Target</span>
      <span><kbd>↓</kbd> later</span><span><kbd>1</kbd>–<kbd>9</kbd> send</span><span><kbd>Space</kbd> sound</span><span><kbd>K</kbd> move/copy</span><span><kbd>U</kbd> undo</span><span><kbd>S</kbd> shuffle</span></p>

    <Sheet open={sheet === 'targets'} onClose={() => setSheet(null)} label="Pick a Target">
      {close => <TargetList targets={targets} keyed={keyed} hues={hues} fitFor={fitFor} groups={groups}
        onPick={id => { close(); decide('approved', id) }} />}
    </Sheet>
    <Sheet open={sheet === 'details'} onClose={() => setSheet(null)} label="Track details">
      {current && <Details item={current} band={bandFor(current)} />}
    </Sheet>
    <Sheet open={sheet === 'counter'} onClose={() => setSheet(null)} label="Apply on Spotify" className="counter-sheet">
      {close => <Counter hues={hues} notify={notify} onApplied={finishApply} onClose={() => close()}
        onDone={() => { onApplied?.() }} reload={() => { loadMeta(); loadQueue() }} />}
    </Sheet>
  </div>
}

function TargetList({ targets, keyed, hues, fitFor, groups, onPick }) {
  const ranked = [...targets].sort((a, b) => (fitFor[b.id] ?? -1) - (fitFor[a.id] ?? -1) || a.name.localeCompare(b.name, 'en'))
  return <div className="sheet-body">
    <h2>Where does it go?</h2>
    {targets.length === 0 ? <p className="muted">No Targets yet. Playlists with more than 30 tracks become Targets on their own; you can change that in Settings.</p> : null}
    <ul className="target-list">
      {ranked.map(t => {
        const key = keyed.indexOf(t) + 1
        const fit = fitFor[t.id]
        return <li key={t.id}><button type="button" className="wrist" style={{ '--hue': hues[t.id].bg, '--hue-ink': hues[t.id].ink }}
          onClick={() => onPick(t.id)}>
          <span className="wrist-cover"><PlaylistCover url={t.image_url} size={44} /></span>
          <span className="wrist-name">{t.name}</span>
          <span className="wrist-meta num">{t.tracks} tracks{t.bpm_band ? ` · ${t.bpm_band[0]}–${t.bpm_band[1]} bpm` : ''}{groups[t.id] ? ` · +${groups[t.id]}` : ''}</span>
          <span className="wrist-fit num">{fit === undefined ? '' : fmt.pct(fit)}</span>
          {key > 0 && key < 10 ? <kbd className="wrist-key">{key}</kbd> : null}
        </button></li>
      })}
    </ul>
  </div>
}

function Details({ item, band }) {
  return <div className="sheet-body details">
    <h2>{item.title}</h2>
    <p className="muted">{item.artists}{item.album_name ? ` · ${item.album_name}` : ''}</p>
    <dl className="metrics num">
      <div><dt>BPM</dt><dd>{fmt.bpm(item.bpm)}</dd></div>
      <div><dt>Camelot</dt><dd>{item.camelot_key || '—'}</dd></div>
      <div><dt>LUFS</dt><dd>{fmt.lufs(item.loudness_lufs)}</dd></div>
      <div><dt>Length</dt><dd>{fmt.duration(item.duration_ms)}</dd></div>
    </dl>
    {band.name ? <p className="why">Proposed: <b>{band.name}</b> at <b className="num">{fmt.pct(band.fit)}</b></p> : null}
    {item.match_reasons?.length ? <ul className="reasons">{item.match_reasons.map(r => <li key={r}>{r}</li>)}</ul> : null}
    {item.tags?.length ? <div className="tags">{item.tags.map(t => <span key={t.tag} className="chip">{t.tag}</span>)}</div>
      : <p className="faint">{item.analysis_status === 'analyzed' ? 'No tags' : `Audio analysis: ${item.analysis_status || 'waiting'}`}</p>}
  </div>
}

function Counter({ hues, notify, onApplied, onClose, onDone, reload }) {
  const [preview, setPreview] = useState(null)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState(null)
  useEffect(() => { api('/api/proposals/apply/preview').then(setPreview).catch(err => notify(err.message, 'error')) }, [notify])
  const run = async () => {
    setBusy(true)
    try {
      const summary = await api('/api/proposals/apply', { method: 'POST' })
      setResult(summary)
      onApplied(summary)
    } catch (err) { notify(`Apply failed: ${err.message}`, 'error') } finally { setBusy(false) }
  }
  // Move or copy, per track, right before writing (D042).
  const flip = async item => {
    const keep = item.sources.some(s => s.editable && s.moves)
    const apply = list => list.map(s => ({ ...s, keep_in_source: keep, moves: s.editable && !keep }))
    const update = fn => setPreview(p => ({ ...p, groups: p.groups.map(g => {
      const items = g.items.map(i => i.proposal_id === item.proposal_id ? fn(i) : i)
      return { ...g, items, removals: items.filter(i => i.sources.some(s => s.moves)).length }
    }) }))
    update(i => ({ ...i, sources: apply(i.sources) }))
    try { await api(`/api/proposals/${item.proposal_id}`, { method: 'PATCH', body: { keep_in_source: keep } }) } catch (err) {
      update(() => item)
      notify(err.message, 'error')
    }
  }
  if (result) {
    return <div className="sheet-body">
      <h2>Done</h2>
      <p className="muted">Spotify updated. Every write is in the reconciliation log.</p>
      <dl className="tally num">
        <div><dt>Added</dt><dd>{result.applied}</dd></div>
        <div><dt>Already there</dt><dd>{result.skipped}</dd></div>
        <div><dt>Removed from source</dt><dd>{result.removed_from_source}</dd></div>
        <div><dt>Conflicts</dt><dd>{result.conflicts}</dd></div>
      </dl>
      <button type="button" className="cta" onClick={() => { onClose(); onDone() }}>Close</button>
    </div>
  }
  return <div className="sheet-body">
    <h2>Cloakroom</h2>
    <p className="muted">Source and destination are re-read before writing: tracks already there are skipped, remote changes end up as conflicts.</p>
    {!preview ? <div className="skeleton" style={{ height: 120 }} />
      : preview.total === 0 ? <p>No approved tracks.</p>
        : <ul className="claim-list">
          {[...preview.groups].sort((a, b) => b.tracks - a.tracks).map(g => <li key={g.target_id} className="claim"
            style={{ '--hue': (hues[g.target_id] || NO_HUE).bg, '--hue-ink': (hues[g.target_id] || NO_HUE).ink }}>
            <span className="claim-name">{g.target}</span>
            <span className="claim-n num">+{g.tracks}</span>
            {g.removals ? <span className="claim-sub num">{g.removals === g.tracks ? 'All leave their Inbox' : `${g.removals} leave their Inbox, ${g.tracks - g.removals} stay`}</span>
              : <span className="claim-sub">All stay in their Inbox too</span>}
            <details className="claim-items">
              <summary>{g.tracks === 1 ? '1 track' : `${g.tracks} tracks`}<IconChevron size={14} /></summary>
              <ul>{g.items.map(i => <li key={i.proposal_id}>
                <span className="ci-text"><b>{i.title}</b><span>{i.artists}</span></span>
                <FromInbox sources={i.sources} onToggle={() => flip(i)} />
              </li>)}</ul>
            </details>
          </li>)}
        </ul>}
    <button type="button" className="cta" onClick={run} disabled={busy || !preview?.total}>
      {busy ? 'Writing to Spotify…' : `Apply ${preview?.total || ''} on Spotify`}</button>
    <button type="button" className="cta ghost" onClick={() => { onClose(); reload() }}>Not now</button>
  </div>
}

function DeckEmpty({ approved, onApply, onSync, syncing, canUndo, onUndo }) {
  return <div className="deck-empty">
    <h2>{approved ? 'Deck done' : 'Nothing to sort'}</h2>
    <p>{approved ? `${approved} tracks are waiting at the cloakroom: apply them on Spotify whenever you like.` : 'Sync runs on its own every 30 minutes. You can also run it now.'}</p>
    {approved ? <button type="button" className="cta" onClick={onApply}>Apply {approved} on Spotify</button>
      : <button type="button" className="cta" onClick={onSync} disabled={syncing}>{syncing ? 'Syncing…' : 'Sync now'}</button>}
    {canUndo ? <button type="button" className="cta ghost" onClick={onUndo}><IconRewind size={18} /> Undo last</button> : null}
  </div>
}

function DeckSkeleton() {
  return <>
    <div className="deck-bar"><div className="skeleton" style={{ width: 160, height: 44, borderRadius: 999 }} /><div className="skeleton" style={{ width: 72, height: 44 }} /></div>
    <div className="stack"><div className="card skeleton-card"><div className="skeleton card-art" /><div className="skeleton" style={{ height: 56 }} />
      <div style={{ padding: 16, display: 'grid', gap: 8 }}><div className="skeleton" style={{ height: 26, width: '70%' }} /><div className="skeleton" style={{ height: 16, width: '45%' }} /></div></div></div>
  </>
}

