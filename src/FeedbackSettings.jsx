import { useCallback, useEffect, useState } from 'react'
import { api, fmt } from './api.js'
import { undoable, useReloadOnUndo } from './undo.js'

const WORDS = { like: 'Like', neutral: 'Neutral', dislike: 'Dislike', known: 'I know it', new: 'New to me', yes: 'Fits', unsure: 'Not sure',
  no: 'Doesn’t fit', right: 'Right tag', wrong: 'Wrong tag', for: 'Reason for', against: 'Reason against' }

function describe(event) {
  const where = event.playlist ? ` · ${event.playlist}` : ''
  const subject = event.subject ? `: ${event.subject.replaceAll('-', ' ')}` : ''
  if (event.value === null) return `Took back ${event.kind}${subject}${where}`
  return event.kind === 'note' ? `Note${where}: ${event.value}` : `${WORDS[event.value] || event.value}${subject}${where}`
}

export default function FeedbackSettings({ notify }) {
  const [data, setData] = useState(null)
  const load = useCallback((signal, { live = false, quiet = false } = {}) => api('/api/feedback', { signal, live }).then(setData, err => { if (!signal?.aborted && !quiet) notify(err.message, 'error') }), [notify])
  useEffect(() => {
    const request = new AbortController()
    load(request.signal)
    return () => request.abort()
  }, [load])
  useReloadOnUndo(() => load(undefined, { live: true, quiet: true }))

  async function toggle(use) {
    setData(d => ({ ...d, use }))
    const put = value => api('/api/feedback/use', { method: 'PUT', body: { use: value } })
    try {
      await put(use)
      undoable(notify, use ? 'Feedback now ranks the Targets' : 'Feedback no longer ranks the Targets', () => put(!use))
    } catch (err) { notify(err.message, 'error'); load() }
  }

  if (!data) return <div className="skeleton" style={{ height: 160 }} aria-busy="true" />
  return <section className="fb-settings" aria-label="Your feedback">
    <h2>Your feedback</h2>
    <p className="lede">What you said about tracks and where they fit. It never moves anything on Spotify by itself.</p>
    <label className="toggle"><input type="checkbox" checked={data.use} onChange={e => toggle(e.target.checked)} />
      <span className="track" aria-hidden="true" /><span>Use it to rank the Targets</span></label>
    <p className="muted">Off keeps everything you said and ranks as if you had said nothing.</p>

    <h3>By Target</h3>
    {data.targets.length ? <ul className="log">{data.targets.map(t => <li key={t.playlist_id}>
      <span className="log-main"><b className="ellipsis">{t.name}</b>
        <span className="muted">{[`${t.yes} fit`, `${t.unsure} not sure`, `${t.no} don’t fit`].join(' · ')}
          {t.reasons.length ? ` · ${t.reasons.map(r => `${r.reason} ${r.value} ${r.count}×`).join(', ')}` : ''}</span></span>
    </li>)}</ul> : <p className="muted">Nothing yet. Open a track in the Library and answer “Where does it fit?”.</p>}

    {data.recent.length > 0 && <details className="manual">
      <summary>History</summary>
      <ul className="log">{data.recent.map(e => <li key={e.id}>
        <span className="log-main"><b className="ellipsis">{e.title || 'A track no longer in the library'}</b><span className="muted">{describe(e)}</span></span>
        <span className="muted when">{fmt.ago(e.created_at)}</span>
      </li>)}</ul>
    </details>}
  </section>
}
