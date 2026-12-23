import { useState } from 'react'
import { api } from '../api.js'
import './reject-why.css'

/* An optional word on a rejection (D052). The rejection itself says nothing about the track or the Target: only what is
   tapped here is kept as feedback, and ignoring it changes nothing. A second tap takes it back. */
const DISLIKE = { key: 'dislike', label: 'I don’t like it', kind: 'liking', value: 'dislike' }
const UNSURE = { key: 'unsure', label: 'Not sure it doesn’t fit', kind: 'fit', value: 'unsure', pair: true }

export default function RejectWhy({ item, notify }) {
  const [reasons, setReasons] = useState(null)
  const [on, setOn] = useState({})
  const [busy, setBusy] = useState(false)
  const path = `/api/tracks/${encodeURIComponent(item.track_id)}/feedback`

  async function open() {
    if (reasons) { setReasons(null); return }
    try {
      const { reasons: list, current } = await api(path)
      const said = (kind, value, subject = '') => current.some(f => f.kind === kind && f.value === value && f.subject === subject
        && f.playlist_id === (kind === 'liking' ? null : item.target_playlist_id))
      const picks = [...list.map(r => ({ ...r, kind: 'reason', value: 'against', subject: r.key, pair: true })), DISLIKE, UNSURE]
      setOn(Object.fromEntries(picks.map(p => [p.key, said(p.kind, p.value, p.subject)])))
      setReasons(picks)
    } catch (err) { notify(err.message, 'error') }
  }

  async function pick(p) {
    setBusy(true)
    try {
      await api(path, { method: 'POST', body: { kind: p.kind, subject: p.subject || '', value: on[p.key] ? null : p.value,
        playlist_id: p.pair ? item.target_playlist_id : null, origin: 'deck' } })
      setOn(v => ({ ...v, [p.key]: !v[p.key] }))
    } catch (err) { notify(err.message, 'error') } finally { setBusy(false) }
  }

  return <>
    <button type="button" className="slip-why" aria-expanded={!!reasons} onClick={open}>Why?</button>
    {reasons && <div className="why-picks" role="group" aria-label="Why you rejected it">
      {reasons.map(p => <button type="button" key={p.key} className={`chip ${on[p.key] ? 'on' : ''}`} aria-pressed={!!on[p.key]} disabled={busy}
        onClick={() => pick(p)}>{p.label}</button>)}
    </div>}
  </>
}
