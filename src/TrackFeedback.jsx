import { useCallback, useEffect, useState } from 'react'
import { api } from './api.js'

// What you think of a track (D052). Nothing is preset: an empty control means "not rated", and a second tap takes an answer back.
const LIKING = [['like', 'Like'], ['neutral', 'Neutral'], ['dislike', 'Dislike']]
const KNOWN = [['known', 'I know it'], ['new', 'New to me']]
const FIT = [['yes', 'Fits'], ['unsure', 'Not sure'], ['no', 'Doesn’t fit']]
const SHOWN = 4

function Choice({ label, options, value, onChange, busy }) {
  return <div className="seg" role="group" aria-label={label}>
    {options.map(([key, text]) => <button type="button" key={key} aria-pressed={value === key} className={value === key ? 'on' : ''}
      disabled={busy} onClick={() => onChange(value === key ? null : key)}>{text}</button>)}
  </div>
}

/** Where a Target stood without feedback, when that is not where it stands now. */
function moved(match, place) {
  if (!match.before || (match.before.place === place && match.before.confidence === match.confidence)) return null
  return `Without your feedback: number ${match.before.place}, ${match.before.confidence}%`
}

function Fits({ id, said, reasons, busy, say, version }) {
  const [loaded, setLoaded] = useState(null)
  const [all, setAll] = useState(false)
  useEffect(() => {
    const request = new AbortController()
    api(`/api/tracks/${encodeURIComponent(id)}/matches`, { signal: request.signal })
      .then(setLoaded, err => { if (!request.signal.aborted) setLoaded({ error: err.message }) })
    return () => request.abort()
  }, [id, version])
  if (!loaded) return <div className="skeleton" style={{ height: 160 }} aria-busy="true" />
  if (loaded.error) return <p className="muted" role="alert">The Targets did not load: {loaded.error}</p>
  if (!loaded.matches.length) return <p className="faint">You have no Targets yet.</p>
  const shown = loaded.matches.filter((m, i) => all || i < SHOWN || said('fit', m.playlist_id))
  return <>
    <ul className="fits">{shown.map(m => {
      const place = loaded.matches.indexOf(m) + 1
      const answer = said('fit', m.playlist_id)
      return <li key={m.playlist_id}>
        <div className="fit-head"><b>{m.name}</b><span className="num">{answer === 'yes' || answer === 'no' ? 'Your call' : `${m.confidence}%`}</span></div>
        <p className="note">{[m.member && 'Already in it', m.reasons.join(' · '), moved(m, place)].filter(Boolean).join('. ')}</p>
        <Choice label={`Does it fit ${m.name}?`} options={FIT} value={answer} busy={busy}
          onChange={value => say({ kind: 'fit', value, playlist_id: m.playlist_id })} />
        {answer && <div className="chips" role="group" aria-label={`Why, for ${m.name}`}>{reasons.map(r => {
          const value = answer === 'yes' ? 'for' : 'against'
          const on = said('reason', m.playlist_id, r.key) === value
          return <button type="button" key={r.key} className={`chip ${on ? 'on' : ''}`} aria-pressed={on} disabled={busy}
            onClick={() => say({ kind: 'reason', subject: r.key, value: on ? null : value, playlist_id: m.playlist_id })}>{r.label}</button>
        })}</div>}
      </li>
    })}</ul>
    {!all && loaded.matches.length > shown.length && <button type="button" className="btn" onClick={() => setAll(true)}>All {loaded.matches.length} Targets</button>}
  </>
}

function Note({ value, busy, onSave }) {
  const [text, setText] = useState(value)
  return <form className="fb-note" onSubmit={e => { e.preventDefault(); onSave(text.trim() || null) }}>
    <label htmlFor="fb-note">Note</label>
    <textarea id="fb-note" rows={2} maxLength={1000} value={text} onChange={e => setText(e.target.value)} />
    {text.trim() !== value && <button type="submit" className="btn" disabled={busy}>Save note</button>}
  </form>
}

export default function TrackFeedback({ id, tags, notify }) {
  const [data, setData] = useState(null)
  const [busy, setBusy] = useState(false)
  const [version, setVersion] = useState(0)
  const [open, setOpen] = useState(false)
  const path = `/api/tracks/${encodeURIComponent(id)}/feedback`
  const load = useCallback(signal => api(path, { signal }).then(setData, err => { if (!signal?.aborted) setData({ error: err.message }) }), [path])
  useEffect(() => {
    const request = new AbortController()
    load(request.signal)
    return () => request.abort()
  }, [load])

  async function say(statement) {
    setBusy(true)
    try {
      await api(path, { method: 'POST', body: statement })
      await load()
      if (statement.kind === 'fit' || statement.kind === 'tag') setVersion(v => v + 1)
    } catch (err) { notify(err.message, 'error') } finally { setBusy(false) }
  }

  if (!data) return <div className="skeleton" style={{ height: 120, marginTop: 20 }} aria-busy="true" />
  if (data.error) return <p className="muted" role="alert">Your feedback did not load: {data.error}</p>
  const said = (kind, playlist = null, subject = '') =>
    data.current.find(f => f.kind === kind && f.playlist_id === playlist && f.subject === subject)?.value ?? null
  return <section className="feedback" aria-label="Your feedback">
    <h3>Your feedback</h3>
    <Choice label="Do you like it?" options={LIKING} value={said('liking')} busy={busy} onChange={value => say({ kind: 'liking', value })} />
    <Choice label="Did you know it?" options={KNOWN} value={said('familiarity')} busy={busy} onChange={value => say({ kind: 'familiarity', value })} />
    <p className="note">Your taste does not change which Targets are suggested.</p>

    {tags.length > 0 && <details>
      <summary>Correct the tags</summary>
      <p className="note">Tap a tag that is wrong. It stops counting for this track.</p>
      <div className="chips" role="group" aria-label="Wrong tags">{tags.map(tag => {
        const wrong = said('tag', null, tag) === 'wrong'
        return <button type="button" key={tag} className={`chip ${wrong ? 'wrong' : ''}`} aria-pressed={wrong} disabled={busy}
          onClick={() => say({ kind: 'tag', subject: tag, value: wrong ? null : 'wrong' })}>{tag.replaceAll('-', ' ')}</button>
      })}</div>
    </details>}

    <details onToggle={e => setOpen(e.currentTarget.open)}>
      <summary>Where does it fit?</summary>
      <p className="note">Proposals follow your answers from the next sync. Nothing moves on Spotify.</p>
      {open && <Fits id={id} said={said} reasons={data.reasons} busy={busy} say={say} version={version} />}
    </details>
    <Note key={said('note') ?? ''} value={said('note') ?? ''} busy={busy} onSave={value => say({ kind: 'note', value })} />
  </section>
}
