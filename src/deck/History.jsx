import { useCallback, useEffect, useRef, useState } from 'react'
import { api, fmt } from '../api.js'
import { IconChevron } from '../icons.jsx'
import { NO_HUE } from './hues.js'

// Decision history (D054): every pair decided so far, latest change first. A row reopens in the Deck itself.
const STATES = [['all', 'All'], ['approved', 'Approved'], ['rejected', 'Rejected'], ['applied', 'Applied']]
const WORDS = { approved: 'Approved', rejected: 'Rejected', applied: 'On Spotify', skipped: 'Not written', pending: 'Back in the deck',
  replaced: 'Sent elsewhere', ignored: 'Ignored', confirmed: 'Kept' }
const NOTES = { ALREADY_IN_TARGET: 'It was already in the Target', REMOVED_FROM_SOURCE: 'It had left its Inbox', NOT_OWNED: 'The Target is not yours' }
const BY = { undo: 'undone by you', apply: 'by the apply', migration: 'before the history was kept' }

function change(event) {
  const word = event.origin === 'undo' && event.status === 'pending' ? 'Undone' : WORDS[event.status] || event.status
  return `${word}${event.previous_status === event.status ? ' again' : ''}`
}

export default function History({ hues, byId, notify, onReview }) {
  const [state, setState] = useState('all')
  const [q, setQ] = useState('')
  const [page, setPage] = useState(null)
  const [loading, setLoading] = useState(false)
  const asked = useRef(0)

  const load = useCallback(async before => {
    const mine = ++asked.current
    setLoading(true)
    const p = new URLSearchParams({ state, q })
    if (before) p.set('before', before)
    try {
      const data = await api(`/api/decisions?${p}`)
      if (mine !== asked.current) return
      setPage(old => before && old ? { ...data, decisions: [...old.decisions, ...data.decisions] } : data)
    } catch (err) { if (mine === asked.current) notify(err.message, 'error') } finally { if (mine === asked.current) setLoading(false) }
  }, [state, q, notify])
  useEffect(() => {
    const timer = setTimeout(load, q ? 220 : 0)
    return () => clearTimeout(timer)
  }, [load, q])

  return <div className="sheet-body history">
    <h2>Decision history</h2>
    <div className="history-tools">
      <input type="search" className="history-search" value={q} onChange={e => setQ(e.target.value)} placeholder="Search title or artist" aria-label="Search the history" />
      <div className="seg" role="group" aria-label="Show">
        {STATES.map(([id, label]) => <button type="button" key={id} className={state === id ? 'on' : ''} aria-pressed={state === id}
          onClick={() => setState(id)}>{label}</button>)}
      </div>
    </div>
    {!page ? <div className="skeleton" style={{ height: 220 }} />
      : page.decisions.length === 0 ? <p className="muted">{q || state !== 'all' ? 'Nothing matches.' : 'Nothing decided yet. Every swipe will show up here.'}</p>
        : <ul className="history-list" aria-busy={loading}>
          {page.decisions.map(d => {
            const hue = byId[d.target_playlist_id] ? hues[d.target_playlist_id] : NO_HUE
            const note = d.reopen ? '' : ['applied', 'skipped'].includes(d.status) ? NOTES[d.apply_note] || '' : 'No longer waiting'
            return <li key={d.event_id}>
              <div className="h-main">
                <b className="ellipsis">{d.title}</b>
                <span className="ellipsis muted">{d.artists}</span>
                <span className="h-route"><span className="ellipsis">{d.source || 'Any Inbox'}</span><span aria-label="to">→</span>
                  <i style={{ background: hue.bg }} aria-hidden="true" /><span className="ellipsis">{d.target || 'A removed playlist'}</span></span>
              </div>
              <div className="h-side">
                <span className={`h-state ${d.status}`}>{WORDS[d.status]}</span>
                {d.reopen ? <button type="button" className="h-review" onClick={() => onReview(d)} aria-label={`Review ${d.title} for ${d.target}`}>Review</button> : null}
              </div>
              <details className="h-trail">
                <summary>{fmt.ago(d.decided_at)}{d.events.length > 1 ? ` · ${d.events.length} changes` : ''}{note ? ` · ${note}` : ''}<IconChevron size={14} /></summary>
                <ol>{d.events.map(e => <li key={e.id}><b>{change(e)}</b>
                  {e.detail.instead_of && byId[e.detail.instead_of] ? ` instead of ${byId[e.detail.instead_of].name}` : ''}
                  <span className="muted"> {BY[e.origin] || 'by you'} · <time dateTime={e.created_at}>{new Date(e.created_at).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })}</time></span></li>)}</ol>
                {d.status === 'applied' ? <p className="muted">Spotify already has this one, so it cannot be undone here.</p> : null}
              </details>
            </li>
          })}
        </ul>}
    {page?.next ? <button type="button" className="cta ghost" disabled={loading} onClick={() => load(page.next)}>
      {loading ? 'Loading…' : `Show more (${page.total - page.decisions.length} left)`}</button> : null}
  </div>
}
