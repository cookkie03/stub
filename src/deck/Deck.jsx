import { useMotionValue } from 'motion/react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, fmt } from '../api.js'
import { IconCheck, IconChevron, IconLater, IconRewind, IconUp, IconX } from '../icons.jsx'
import { hueMap, NO_HUE } from './hues.js'
import Sheet from './Sheet.jsx'
import { LeavingCard, NextCard, SwipeCard } from './SwipeCard.jsx'

// The Deck: one proposal on top, decided with a gesture.
// right approve · left reject · up pick a Target · down later. Keys: ← → ↑ ↓, Enter, X, 1–9, U, A, Space, I.

const typing = el => el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT' || el.isContentEditable)
const intakeName = p => (p.kind === 'liked' ? 'Brani che ti piacciono' : p.name)

export default function Deck({ notify, onApplied, onSync, syncing }) {
  const [playlists, setPlaylists] = useState(null)
  const [targets, setTargets] = useState([])
  const [items, setItems] = useState(null)
  const [source, setSource] = useState('')
  const [history, setHistory] = useState([])
  const [groups, setGroups] = useState({})       // target id -> approved, not yet applied
  const [sheet, setSheet] = useState(null)       // 'targets' | 'details' | 'counter'
  const [listening, setListening] = useState(false)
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

  useEffect(() => { setListening(false) }, [current?.id])

  // Optimistic writes, sent in order. A refused write puts the card back where it was.
  const writes = useRef(Promise.resolve())
  const send = useCallback((id, body, onFail) => {
    writes.current = writes.current
      .then(() => api(`/api/proposals/${id}`, { method: 'PATCH', body }))
      .catch(err => { onFail(); notify(err.message, 'error') })
    return writes.current
  }, [notify])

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
    if (!current || items.length < 2) { notify('È l’ultima carta del mazzo'); return }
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
    notify(`Annullato · ${last.item.title}`)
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
      else if ((k === 'a' || k === 'A') && approved) hit(openCounter)
      else if (k === ' ') { if (current) hit(() => setListening(v => !v)) }
      else if (k === 'i' || k === 'I') { if (current) hit(() => setSheet('details')) }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [sheet, keyed, current, decide, later, undo, approved, openCounter])

  const finishApply = useCallback(summary => {
    setGroups({})
    setHistory([])
    notify(`Applicate ${summary.applied} proposte${summary.conflicts ? ` · ${summary.conflicts} conflitti` : ''}`, summary.conflicts ? 'error' : 'info')
  }, [notify])

  if (!playlists || !items) return <div className="deck" aria-busy="true"><DeckSkeleton /></div>

  const rail = keyed.filter(t => groups[t.id]).map(t => ({ id: t.id, n: groups[t.id], bg: hues[t.id].bg, name: t.name }))

  return <div className="deck">
    <div className="deck-bar">
      <label className="source">
        <span className="sr-only">Sorgente</span>
        <select value={source} onChange={e => setSource(e.target.value)}>
          <option value="">Tutte le Inbox{source === '' ? ` · ${items.length}` : ''}</option>
          {intakes.map(p => <option key={p.id} value={p.id}>{intakeName(p)} · {String(p.id) === String(source) ? items.length : p.pending || 0}</option>)}
        </select>
        <IconChevron size={18} />
      </label>
      <button type="button" className="stubs" onClick={openCounter} disabled={!approved}
        aria-label={approved ? `${approved} brani approvati: apri il riepilogo per applicarli su Spotify` : 'Nessun brano approvato'}>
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
            listening={listening} onListen={() => setListening(v => !v)}
            onSendTo={id => decide('approved', id)} onMore={() => setSheet('targets')} />
        </>}
      {leaving.map(l => <LeavingCard key={l.id} item={l.item} band={l.band} from={l.from} dir={l.dir} velocity={l.velocity} land={l.land}
        onDone={() => setLeaving(list => list.filter(v => v.id !== l.id))} />)}
    </div>

    {current && !upLearned ? <p className="up-hint" aria-hidden="true"><IconUp size={16} /> Trascina in su per un’altra Target</p> : null}
    <div className="thumbs" role="toolbar" aria-label="Decisione">
      <button type="button" className="tb small" onClick={undo} disabled={!history.length} aria-label="Annulla ultima decisione (U)"><IconRewind size={20} /></button>
      <button type="button" className="tb reject" onClick={() => decide('rejected')} disabled={!current} aria-label="Scarta (←)"><IconX size={28} /></button>
      <button type="button" className="tb approve" onClick={() => decide('approved')} disabled={!current}
        aria-label={current?.target_playlist_id ? `Approva in ${byId[current.target_playlist_id]?.name} (→)` : 'Scegli una Target'}>
        <IconCheck size={34} /></button>
      <button type="button" className="tb small" onClick={() => later()} disabled={!current || items.length < 2} aria-label="Rimanda in fondo al mazzo (↓)"><IconLater size={20} /></button>
    </div>
    <p className="keys" aria-hidden="true"><span><kbd>←</kbd><kbd>→</kbd> decidi</span><span><kbd>↑</kbd> Target</span>
      <span><kbd>↓</kbd> dopo</span><span><kbd>1</kbd>–<kbd>9</kbd> invia</span><span><kbd>Space</kbd> ascolta</span><span><kbd>U</kbd> annulla</span></p>

    <Sheet open={sheet === 'targets'} onClose={() => setSheet(null)} label="Scegli la Target">
      {close => <TargetList targets={targets} keyed={keyed} hues={hues} fitFor={fitFor} groups={groups}
        onPick={id => { close(); decide('approved', id) }} />}
    </Sheet>
    <Sheet open={sheet === 'details'} onClose={() => setSheet(null)} label="Dettagli del brano">
      {current && <Details item={current} band={bandFor(current)} />}
    </Sheet>
    <Sheet open={sheet === 'counter'} onClose={() => setSheet(null)} label="Applica su Spotify" className="counter-sheet">
      {close => <Counter hues={hues} notify={notify} onApplied={finishApply} onClose={() => close()}
        onDone={() => { onApplied?.() }} reload={() => { loadMeta(); loadQueue() }} />}
    </Sheet>
  </div>
}

function TargetList({ targets, keyed, hues, fitFor, groups, onPick }) {
  const ranked = [...targets].sort((a, b) => (fitFor[b.id] ?? -1) - (fitFor[a.id] ?? -1) || a.name.localeCompare(b.name, 'it'))
  return <div className="sheet-body">
    <h2>Dove va?</h2>
    {targets.length === 0 ? <p className="muted">Nessuna Target. Le tue playlist con più di 30 brani lo diventano da sole; puoi cambiarlo in Impostazioni.</p> : null}
    <ul className="target-list">
      {ranked.map(t => {
        const key = keyed.indexOf(t) + 1
        const fit = fitFor[t.id]
        return <li key={t.id}><button type="button" className="wrist" style={{ '--hue': hues[t.id].bg, '--hue-ink': hues[t.id].ink }}
          onClick={() => onPick(t.id)}>
          <span className="wrist-name">{t.name}</span>
          <span className="wrist-meta num">{t.tracks} brani{t.bpm_band ? ` · ${t.bpm_band[0]}–${t.bpm_band[1]} bpm` : ''}{groups[t.id] ? ` · +${groups[t.id]}` : ''}</span>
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
      <div><dt>Durata</dt><dd>{fmt.duration(item.duration_ms)}</dd></div>
    </dl>
    {band.name ? <p className="why">Proposta: <b>{band.name}</b> con affinità <b className="num">{fmt.pct(band.fit)}</b></p> : null}
    {item.match_reasons?.length ? <ul className="reasons">{item.match_reasons.map(r => <li key={r}>{r}</li>)}</ul> : null}
    {item.tags?.length ? <div className="tags">{item.tags.map(t => <span key={t.tag} className="chip">{t.tag}</span>)}</div>
      : <p className="faint">{item.analysis_status === 'analyzed' ? 'Nessun tag' : `Analisi audio: ${item.analysis_status || 'in attesa'}`}</p>}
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
    } catch (err) { notify(`Applicazione non riuscita: ${err.message}`, 'error') } finally { setBusy(false) }
  }
  if (result) {
    return <div className="sheet-body">
      <h2>Fatto</h2>
      <p className="muted">Spotify aggiornato. Ogni scrittura è nel log di riconciliazione.</p>
      <dl className="tally num">
        <div><dt>Aggiunti</dt><dd>{result.applied}</dd></div>
        <div><dt>Già presenti</dt><dd>{result.skipped}</dd></div>
        <div><dt>Tolti dalla sorgente</dt><dd>{result.removed_from_source}</dd></div>
        <div><dt>Conflitti</dt><dd>{result.conflicts}</dd></div>
      </dl>
      <button type="button" className="cta" onClick={() => { onClose(); onDone() }}>Chiudi</button>
    </div>
  }
  return <div className="sheet-body">
    <h2>Guardaroba</h2>
    <p className="muted">Prima di scrivere rileggo sorgente e destinazione: i brani già presenti vengono saltati, i cambiamenti remoti finiscono tra i conflitti.</p>
    {!preview ? <div className="skeleton" style={{ height: 120 }} />
      : preview.total === 0 ? <p>Nessun brano approvato.</p>
        : <ul className="claim-list">
          {[...preview.groups].sort((a, b) => b.tracks - a.tracks).map(g => <li key={g.target_id} className="claim"
            style={{ '--hue': (hues[g.target_id] || NO_HUE).bg, '--hue-ink': (hues[g.target_id] || NO_HUE).ink }}>
            <span className="claim-name">{g.target}</span>
            <span className="claim-n num">+{g.tracks}</span>
            {g.removals ? <span className="claim-sub num">−{g.removals} dalla sorgente</span> : null}
          </li>)}
        </ul>}
    <button type="button" className="cta" onClick={run} disabled={busy || !preview?.total}>
      {busy ? 'Scrivo su Spotify…' : `Applica ${preview?.total || ''} su Spotify`}</button>
    <button type="button" className="cta ghost" onClick={() => { onClose(); reload() }}>Non ora</button>
  </div>
}

function DeckEmpty({ approved, onApply, onSync, syncing, canUndo, onUndo }) {
  return <div className="deck-empty">
    <h2>{approved ? 'Mazzo finito' : 'Niente da smistare'}</h2>
    <p>{approved ? `${approved} brani aspettano al guardaroba: applicali su Spotify quando vuoi.` : 'Il sync gira da solo ogni 30 minuti. Puoi lanciarlo anche adesso.'}</p>
    {approved ? <button type="button" className="cta" onClick={onApply}>Applica {approved} su Spotify</button>
      : <button type="button" className="cta" onClick={onSync} disabled={syncing}>{syncing ? 'Sync in corso…' : 'Sync ora'}</button>}
    {canUndo ? <button type="button" className="cta ghost" onClick={onUndo}><IconRewind size={18} /> Annulla ultima</button> : null}
  </div>
}

function DeckSkeleton() {
  return <>
    <div className="deck-bar"><div className="skeleton" style={{ width: 160, height: 44, borderRadius: 999 }} /><div className="skeleton" style={{ width: 72, height: 44 }} /></div>
    <div className="stack"><div className="card skeleton-card"><div className="skeleton card-art" /><div className="skeleton" style={{ height: 56 }} />
      <div style={{ padding: 16, display: 'grid', gap: 8 }}><div className="skeleton" style={{ height: 26, width: '70%' }} /><div className="skeleton" style={{ height: 16, width: '45%' }} /></div></div></div>
  </>
}

