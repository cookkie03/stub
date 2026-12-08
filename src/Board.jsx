import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, fmt } from './api.js'

// Curation board: one focused proposal, a numbered target rack, keyboard first.
// 1–9 send to target N · Enter approve suggestion · X reject · Space preview · ↑/↓ move · U undo · A apply

const typing = el => el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT' || el.isContentEditable)

function Artwork({ src, size }) {
  return src ? <img className="artwork" src={src} alt="" width={size} height={size} /> : <div className="artwork placeholder" aria-hidden="true" />
}

function Metric({ value, label, className = '' }) {
  return <div className={`metric ${className}`}><b>{value}</b><small>{label}</small></div>
}

function ApplyModal({ onClose, onApplied, notify }) {
  const [preview, setPreview] = useState(null)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState(null)
  const confirmRef = useRef(null)

  useEffect(() => { api('/api/proposals/apply/preview').then(setPreview).catch(err => notify(err.message, 'error')) }, [notify])
  useEffect(() => { confirmRef.current?.focus() }, [preview, result])

  const run = useCallback(async () => {
    setBusy(true)
    try {
      const summary = await api('/api/proposals/apply', { method: 'POST' })
      setResult(summary)
      onApplied(summary)
    } catch (err) {
      notify(`Applicazione non riuscita: ${err.message}`, 'error')
    } finally { setBusy(false) }
  }, [notify, onApplied])

  useEffect(() => {
    const onKey = e => {
      if (e.key === 'Escape') { e.preventDefault(); onClose() }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return <div className="scrim" role="presentation" onMouseDown={e => e.target === e.currentTarget && onClose()}>
    <div className="modal" role="dialog" aria-modal="true" aria-labelledby="apply-title">
      {result ? <>
        <h2 id="apply-title">Fatto</h2>
        <p className="muted">Spotify aggiornato. Ogni scrittura è registrata nel log di riconciliazione.</p>
        <table><tbody>
          <tr><td>Brani aggiunti</td><td className="num">{result.applied}</td></tr>
          <tr><td>Già presenti (saltati)</td><td className="num">{result.skipped}</td></tr>
          <tr><td>Rimossi dalla sorgente</td><td className="num">{result.removed_from_source}</td></tr>
          <tr><td>Conflitti</td><td className="num">{result.conflicts}</td></tr>
        </tbody></table>
        <div className="actions"><button ref={confirmRef} className="btn primary" onClick={onClose}>Chiudi</button></div>
      </> : <>
        <h2 id="apply-title">Applica su Spotify</h2>
        <p className="muted">Prima di scrivere rileggo sorgente e destinazione: i brani già presenti vengono saltati, i cambiamenti remoti finiscono tra i conflitti.</p>
        {!preview ? <div className="skeleton" style={{ height: 80, margin: '16px 0' }} />
          : preview.total === 0 ? <p>Nessuna proposta approvata.</p>
            : <table><tbody>
              {preview.groups.map(g => <tr key={g.target_id}><td>{g.target}</td>
                <td className="num">+{g.tracks}{g.removals ? <span className="faint"> · −{g.removals} sorgente</span> : null}</td></tr>)}
            </tbody></table>}
        <div className="actions">
          <button className="btn ghost" onClick={onClose}>Annulla <kbd>Esc</kbd></button>
          <button ref={confirmRef} className="btn primary" onClick={run} disabled={busy || !preview?.total}>
            {busy ? 'Applico…' : `Applica ${preview?.total || ''}`}</button>
        </div>
      </>}
    </div>
  </div>
}

export default function Board({ notify, onApplied, onSync, syncing }) {
  const [playlists, setPlaylists] = useState(null)
  const [targets, setTargets] = useState([])
  const [source, setSource] = useState(null)
  const [items, setItems] = useState(null)
  const [index, setIndex] = useState(0)
  const [preview, setPreview] = useState(false)
  const [history, setHistory] = useState([])
  const [approved, setApproved] = useState(0)
  const [applyOpen, setApplyOpen] = useState(false)
  const [busy, setBusy] = useState(false)

  const loadMeta = useCallback(async () => {
    const [pl, tg, pv] = await Promise.all([api('/api/playlists'), api('/api/targets'), api('/api/proposals/apply/preview')])
    setPlaylists(pl.playlists)
    setTargets(tg.targets.slice(0, 9))
    setApproved(pv.total)
  }, [])

  const loadQueue = useCallback(async () => {
    const qs = source ? `&source=${source}` : ''
    const data = await api(`/api/proposals?status=pending${qs}`)
    setItems(data.proposals)
    setIndex(0)
  }, [source])

  useEffect(() => { loadMeta().catch(err => notify(err.message, 'error')) }, [loadMeta, notify])
  useEffect(() => { loadQueue().catch(err => notify(err.message, 'error')) }, [loadQueue, notify])

  const intakes = useMemo(() => (playlists || []).filter(p => p.role === 'intake'), [playlists])
  const current = items?.[index] || null
  const fitFor = useMemo(() => {
    const map = {}
    if (!current) return map
    map[current.target_playlist_id] = current.confidence
    for (const alt of current.alternatives || []) map[alt.playlist_id] = alt.confidence
    return map
  }, [current])

  useEffect(() => { setPreview(false) }, [current?.id])

  const decide = useCallback(async (status, targetId) => {
    if (!current || busy) return
    const target = targetId ?? current.target_playlist_id
    if (status === 'approved' && !target) { notify('Nessuna Target suggerita: scegli con 1–9', 'error'); return }
    setBusy(true)
    try {
      const body = { status }
      if (targetId && targetId !== current.target_playlist_id) body.target_playlist_id = targetId
      await api(`/api/proposals/${current.id}`, { method: 'PATCH', body })
      setHistory(h => [...h.slice(-49), { item: current, at: index, prevTarget: current.target_playlist_id }])
      setItems(list => list.filter(p => p.id !== current.id))
      setIndex(i => Math.min(i, Math.max(0, (items?.length || 1) - 2)))
      if (status === 'approved') setApproved(n => n + 1)
      const name = targets.find(t => t.id === target)?.name
      notify(status === 'approved' ? `→ ${name || 'Target'} · ${current.title}` : `Scartato · ${current.title}`)
    } catch (err) {
      notify(err.message, 'error')
    } finally { setBusy(false) }
  }, [current, busy, index, items, targets, notify])

  const undo = useCallback(async () => {
    const last = history[history.length - 1]
    if (!last || busy) return
    setBusy(true)
    try {
      const body = { status: 'pending' }
      if (last.prevTarget) body.target_playlist_id = last.prevTarget
      await api(`/api/proposals/${last.item.id}`, { method: 'PATCH', body })
      setHistory(h => h.slice(0, -1))
      setItems(list => { const next = [...list]; next.splice(Math.min(last.at, next.length), 0, last.item); return next })
      setIndex(Math.min(last.at, items?.length || 0))
      loadMeta()
      notify(`Annullato · ${last.item.title}`)
    } catch (err) {
      notify(err.message, 'error')
    } finally { setBusy(false) }
  }, [history, busy, items, loadMeta, notify])

  useEffect(() => {
    if (applyOpen) return undefined
    const onKey = e => {
      if (typing(e.target) || e.metaKey || e.ctrlKey || e.altKey) return
      const k = e.key
      if (/^[1-9]$/.test(k)) {
        const t = targets[Number(k) - 1]
        if (t) { e.preventDefault(); decide('approved', t.id) }
      } else if (k === 'Enter') { e.preventDefault(); decide('approved') }
      else if (k === 'x' || k === 'X' || k === 'Backspace') { e.preventDefault(); decide('rejected') }
      else if (k === ' ') { e.preventDefault(); setPreview(p => !p) }
      else if (k === 'ArrowDown' || k === 'j') { e.preventDefault(); setIndex(i => Math.min(i + 1, (items?.length || 1) - 1)) }
      else if (k === 'ArrowUp' || k === 'k') { e.preventDefault(); setIndex(i => Math.max(i - 1, 0)) }
      else if (k === 'u' || k === 'U') { e.preventDefault(); undo() }
      else if ((k === 'a' || k === 'A') && approved) { e.preventDefault(); setApplyOpen(true) }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [applyOpen, targets, decide, undo, items, approved])

  const appliedRef = useRef(false)
  const finishApply = useCallback(summary => {
    setApproved(0)
    setHistory([])
    appliedRef.current = true
    notify(`Applicate ${summary.applied} proposte${summary.conflicts ? ` · ${summary.conflicts} conflitti` : ''}`, summary.conflicts ? 'error' : 'info')
  }, [notify])
  const closeApply = useCallback(() => {
    setApplyOpen(false)
    if (appliedRef.current) { appliedRef.current = false; onApplied?.() } // parent refresh remounts the board
    else { loadMeta(); loadQueue() }
  }, [onApplied, loadMeta, loadQueue])

  if (!playlists || !items) {
    return <div className="board" aria-busy="true">
      <section><div className="skeleton" style={{ height: 220 }} /></section>
      <section><div className="skeleton" style={{ height: 260 }} /></section>
      <section><div className="skeleton" style={{ height: 220 }} /></section>
    </div>
  }

  const totalPending = intakes.reduce((n, p) => n + (p.pending || 0), 0)

  return <div className="board">
    <section aria-label="Sorgenti">
      <div className="intakes">
        <div className="col-head"><span className="label">Inbox</span></div>
        <button className={`intake ${source === null ? 'on' : ''}`} onClick={() => setSource(null)}>
          <span className="name">Tutte</span><span className={`count ${totalPending ? '' : 'zero'}`}>{totalPending}</span></button>
        {intakes.map(p => <button key={p.id} className={`intake ${source === p.id ? 'on' : ''}`} onClick={() => setSource(p.id)} title={p.owner_name || ''}>
          <span className="name">{p.kind === 'liked' ? 'Brani che ti piacciono' : p.name}</span>
          <span className={`count ${p.pending ? '' : 'zero'}`}>{p.pending}</span></button>)}
      </div>
    </section>

    <section aria-label="Proposta">
      {!current ? <div className="empty">
        <h2>{totalPending || items.length ? 'Coda vuota per questa sorgente' : 'Niente da smistare'}</h2>
        <p>{approved ? `${approved} proposte approvate aspettano di essere applicate su Spotify.` : 'Il sync gira da solo ogni 30 minuti. Puoi lanciarlo anche adesso.'}</p>
        <div className="card-actions" style={{ justifyContent: 'center' }}>
          {approved ? <button className="btn primary" onClick={() => setApplyOpen(true)}>Applica {approved} <kbd>A</kbd></button>
            : <button className="btn" onClick={onSync} disabled={syncing}>{syncing ? 'Sync…' : 'Sync ora'}</button>}
          {history.length ? <button className="btn ghost" onClick={undo}>Annulla ultima <kbd>U</kbd></button> : null}
        </div>
      </div> : <>
        <article className="focus-card" aria-live="polite">
          <Artwork src={current.album_artwork_url} size={184} />
          <div style={{ minWidth: 0 }}>
            <div className="label">{index + 1} / {items.length} · {intakes.find(p => p.id === current.source_playlist_id)?.name || 'Inbox'}</div>
            <h1>{current.title}</h1>
            <div className="muted">{current.artists}{current.album_name ? <span className="faint"> · {current.album_name}</span> : null}</div>
            <div className="metrics">
              <Metric value={fmt.bpm(current.bpm)} label="BPM" />
              <Metric value={current.camelot_key || '—'} label="Camelot" />
              <Metric value={fmt.lufs(current.loudness_lufs)} label="LUFS" />
              <Metric value={fmt.duration(current.duration_ms)} label="Durata" />
              <Metric value={fmt.pct(current.confidence)} label="Fiducia" className="conf" />
            </div>
            {current.tags?.length ? <div className="tags">{current.tags.map(t => <span key={t.tag} className="chip">{t.tag}</span>)}</div>
              : <div className="faint" style={{ fontSize: 12 }}>{current.analysis_status === 'analyzed' ? 'Nessun tag' : `Analisi audio: ${current.analysis_status || 'in attesa'}`}</div>}
            {current.match_reasons?.length ? <ul className="reasons">{current.match_reasons.map(r => <li key={r}>{r}</li>)}</ul> : null}
            <div className="card-actions">
              <button className="btn primary" onClick={() => decide('approved')} disabled={busy || !current.target_playlist_id}>
                Approva → {targets.find(t => t.id === current.target_playlist_id)?.name || '—'} <kbd>↵</kbd></button>
              <button className="btn danger" onClick={() => decide('rejected')} disabled={busy}>Scarta <kbd>X</kbd></button>
              <button className="btn ghost" onClick={() => setPreview(p => !p)} aria-pressed={preview}>Ascolta <kbd>Space</kbd></button>
            </div>
          </div>
        </article>
        {preview && <div className="embed"><iframe title={`Anteprima ${current.title}`} src={`https://open.spotify.com/embed/track/${current.track_id}?utm_source=curator`}
          allow="autoplay; clipboard-write; encrypted-media; fullscreen; picture-in-picture" loading="lazy" /></div>}
        <div className="queue" role="list" aria-label="Coda">
          {items.slice(0, 60).map((p, i) => <button key={p.id} role="listitem" className={`qrow ${i === index ? 'on' : ''}`} onClick={() => setIndex(i)}>
            <span className="num faint">{i + 1}</span>
            <span className="t">{p.title} <span className="faint">· {p.artists}</span></span>
            <span className="num">{p.camelot_key || ''} {p.bpm ? Math.round(p.bpm) : ''}</span>
            <span className="num pct">{fmt.pct(p.confidence)}</span>
          </button>)}
        </div>
      </>}
      <div className="keyhint" aria-hidden="true">
        <span><kbd>1</kbd>–<kbd>9</kbd> invia</span><span><kbd>↵</kbd> approva</span><span><kbd>X</kbd> scarta</span>
        <span><kbd>Space</kbd> ascolta</span><span><kbd>↑</kbd><kbd>↓</kbd> scorri</span><span><kbd>U</kbd> annulla</span><span><kbd>A</kbd> applica</span>
      </div>
    </section>

    <section className="targets-col" aria-label="Target">
      <div className="col-head">
        <span className="label">Target</span>
        <button className="btn primary" onClick={() => setApplyOpen(true)} disabled={!approved}>Applica {approved || ''}</button>
      </div>
      {targets.length === 0 ? <p className="muted">Nessuna Target. Le playlist tue con più di 30 brani lo diventano da sole; puoi cambiarlo in Impostazioni.</p> : null}
      {targets.map((t, i) => {
        const fit = fitFor[t.id]
        const chosen = current && current.target_playlist_id === t.id
        return <button key={t.id} className={`target ${chosen ? 'chosen' : ''}`} onClick={() => decide('approved', t.id)} disabled={!current || busy}
          aria-label={`Invia a ${t.name} (tasto ${i + 1})`}>
          <kbd>{i + 1}</kbd>
          <div style={{ minWidth: 0 }}>
            <div className="name">{t.name}</div>
            <div className="meta"><span className="num">{t.tracks}</span> brani
              {t.bpm_band ? <> · <span className="num">{t.bpm_band[0]}–{t.bpm_band[1]}</span> bpm</> : null}
              {t.keys.length ? <> · <span className="num">{t.keys.join(' ')}</span></> : null}</div>
            <div className="fit"><div style={{ width: `${Math.min(100, fit || 0)}%` }} /></div>
          </div>
          <span className={`pct ${fit ? '' : 'low'}`}>{fit === undefined ? '—' : fmt.pct(fit)}</span>
        </button>
      })}
    </section>
    {applyOpen && <ApplyModal notify={notify} onClose={closeApply} onApplied={finishApply} />}
  </div>
}
