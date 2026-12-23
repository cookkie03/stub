import { useCallback, useEffect, useState } from 'react'
import { api } from './api.js'
import { IconChevron } from './icons.jsx'

export const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

// Everything that will change, before anything does. The button carries the plan that was shown: if the lists or the
// choices move in the meantime, the server refuses it.
export default function DoublesReview({ tint, notify, ready, onBack, onDone }) {
  const [plan, setPlan] = useState(null)
  const [error, setError] = useState(null)
  const [running, setRunning] = useState(false)
  const load = useCallback(async () => {
    try { await ready(); setPlan(await api('/api/doubles/preview')); setError(null) } catch (e) { setError(e.message) }
  }, [ready])
  useEffect(() => { load() }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const keep = async (playlist, op) => {
    try {
      await api('/api/doubles/stay', { method: 'PUT', body: { playlist_id: playlist.id, track_id: op.track_id } })
      await load()
    } catch (e) { notify(e.message, 'error') }
  }
  const run = async () => {
    setRunning(true)
    try { onDone(await api('/api/doubles/runs', { method: 'POST', body: { plan_hash: plan.plan_hash } })) } catch (e) {
      notify(e.message, 'error'); setRunning(false); load()
    }
  }

  if (running) {
    return <div className="review" aria-busy="true"><div className="top"><h1>Removing copies on Spotify</h1><p role="status">Stub reads these playlists again, then removes the copies. You can leave this page: it carries on.</p>
      <ul className="ledger">{plan.playlists.map(p => <li key={p.id} style={tint(p.id)}><b className="ell"><span className="swatch" />{p.name}</b><span className="state">−{count(p)}</span></li>)}</ul></div></div>
  }
  const back = <button type="button" className="back" onClick={onBack}><IconChevron size={22} style={{ transform: 'rotate(90deg)' }} />Back to doubles</button>
  if (error) return <div className="review"><div>{back}<h1>The review didn’t load</h1><p role="alert">{error}</p><button type="button" className="cta" onClick={load}>Try again</button></div></div>
  if (!plan) return <div className="review"><div>{back}<div className="skeleton" style={{ height: 120 }} /></div></div>
  const held = plan.held.length > 0 && <p className="info">{plural(plan.held.length, 'copy is', 'copies are')} waiting for a Deck decision to be applied, so {plan.held.length === 1 ? 'it stays' : 'they stay'} for now: {plan.held.map(h => h.title).slice(0, 3).join(', ')}{plan.held.length > 3 ? '…' : ''}.</p>
  if (!plan.playlists.length) return <div className="review"><div>{back}<h1>Nothing leaves</h1><p>Every copy stays where it is.</p>{held}</div></div>
  const touched = new Set(plan.playlists.map(p => p.id))
  return <div className="review"><div>{back}
    <h1>{plural(plan.copies, 'copy', 'copies')} will leave {plural(plan.playlists.length, 'playlist')}</h1>
    <p>Nothing has changed on Spotify yet. Open a playlist to check its list.</p>
    <h2>These playlists change</h2>
    <div className="slips">{plan.playlists.map(p => <details key={p.id} className="slip" style={tint(p.id)}>
      <summary><span className="ell"><span className="slip-name">{p.name}</span><br /><span className="slip-sub">{p.before} tracks, then <span className="num">{p.after}</span></span></span>
        <span className="slip-n num">−{count(p)}</span><IconChevron size={20} /></summary>
      <ul>{p.removes.map(op => <li key={op.track_id}><div><b className="ell">{op.title}</b><p className="ell">{op.artists} · {op.copies.map(c => `#${c.position + 1}`).join(', ')} · stays in {op.stays.join(', ')}</p></div>
        <button type="button" className="btn" aria-label={`Keep ${op.title} in ${p.name}`} onClick={() => keep(p, op)}>Keep</button></li>)}</ul></details>)}</div>
    {plan.untouched.some(p => !touched.has(p.id)) && <><h2>These stay as they are</h2><ul className="ledger">{plan.untouched.filter(p => !touched.has(p.id)).map(p => <li key={p.id} style={tint(p.id)}>
      <b className="ell"><span className="swatch" />{p.name}</b><span className="state">{p.mode === 'protect' ? 'Protected' : 'Nothing leaves'}</span></li>)}</ul></>}
    {held}
    {plan.readds > 0 && <p className="info">{plural(plan.readds, 'kept copy is', 'kept copies are')} the very same Spotify track as one that leaves. Stub removes them all and puts back the one you keep in its place, so its date added becomes today.</p>}
    <p className="promise">Before writing, Stub reads these playlists again. A copy leaves only if the one you keep is still there. You can put copies back afterwards, with a new date added.</p>
    <button type="button" className="cta" onClick={run}>Remove {plural(plan.copies, 'copy', 'copies')} on Spotify</button>
    <button type="button" className="cta ghost" onClick={onBack}>Not now</button></div></div>
}

const count = p => p.removes.reduce((n, op) => n + op.leave.length, 0)

const REASONS = {
  KEEPER_GONE: 'The copy you wanted to keep is no longer there, or the Deck is about to take it out, so this one was left alone.',
  ALREADY_GONE: 'It had already left this playlist.',
  CHANGED_SINCE_REVIEW: 'Its copies changed after the review. Sync, then look again.',
  NOT_OWNED: 'Stub can’t change this playlist.',
  ALREADY_BACK: 'It is already back in this playlist.',
}

export function Report({ report, busy, onClose, onResume, onRestore }) {
  const { tally, kind, status } = report
  const back = kind === 'restore'
  const paused = status === 'paused'
  const aside = report.items.filter(i => i.status === 'skipped' || i.status === 'failed')
  return <div className="review"><div className="top">
    <h1>{paused ? 'Stopped halfway' : back ? `${plural(tally.done, 'copy is', 'copies are')} back` : `${plural(tally.done, 'copy', 'copies')} removed`}</h1>
    <p role="status">{paused ? `${report.note}. Nothing is lost: resuming checks what is done and does only the rest.` : back ? 'They are dated today in their playlists.' : 'Every removal is in the log, under Past removals.'}</p>
    <div className="tally"><div><b className="num">{tally.done}</b><span>{back ? 'Put back' : 'Removed'}</span></div><div><b className="num">{tally.skipped + tally.failed}</b><span>Left alone</span></div>
      <div><b className="num">{paused ? tally.pending : tally.readded}</b><span>{paused ? 'To go' : 'Re-added'}</span></div></div>
    {aside.length > 0 && <><h2>Left alone</h2><ul className="ledger">{aside.map((i, n) => <li key={n}><div><b className="ell">{i.title}</b><p>{i.playlist}. {REASONS[i.reason] || 'Spotify refused the change.'}</p></div></li>)}</ul></>}
    {paused && <button type="button" className="cta" disabled={busy} onClick={onResume}>{busy ? 'Resuming…' : 'Resume'}</button>}
    <button type="button" className={`cta ${paused ? 'ghost' : ''}`} onClick={onClose}>Back to doubles</button>
    {report.can_restore && <button type="button" className="cta ghost" disabled={busy} onClick={onRestore}>{busy ? 'Putting back…' : `Put the ${tally.done === 1 ? 'copy' : `${tally.done} copies`} back`}</button>}</div></div>
}
