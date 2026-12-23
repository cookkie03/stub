import { useEffect, useState } from 'react'
import { fmt } from '../api.js'
import Sheet from '../deck/Sheet.jsx'
import { emit, on, useNet } from './net.js'
import { dismiss, submit, useOutbox } from './outbox.js'
import { decisions, optionsOf } from './overlay.js'

/* What the user has to know about the connection, in one row above the page: that it is missing, what waits on this device,
   what could not be saved, and that a newer Stub is ready (D061). */

const count = n => `${n} decision${n === 1 ? '' : 's'}`

function choice({ item, to, name, track, card }) {
  if (to === 'approved') return `Approve into ${name}`
  if (to === 'confirmed') return `Keep in ${name}`
  if (to === 'rejected') return track ? 'Reject, and ignore the track' : `Reject${name ? ` for ${name}` : ''}`
  if (to === 'pending') return 'Put back in the deck'
  return card?.source.moves ? `Move out of ${item.source.name}` : `Keep in ${item.source.name}`
}

// Taking a decision back is one more decision, sent after it: the first one may have arrived without its answer.
async function takeBack({ first, last, ops }) {
  const item = { ...first.item, revision: last.revision }
  const { from } = first
  const undo = last.to === undefined ? { body: { keep_in_source: item.keep_in_source ?? null } }
    : { to: from, gone: from === 'pending' ? [] : [item.id], back: from === 'pending',
      body: { status: from, origin: 'undo', ...(from === 'rejected' ? optionsOf(item) : {}) } }
  const heard = submit({ proposal: item.id, item, from: last.to, card: item, ...undo,
    counts: ops.flatMap(op => op.counts || []).map(([id, n]) => [id, -n]), removals: -ops.reduce((n, op) => n + (op.removals || 0), 0) })
  await heard.catch(() => {})
  emit('changed')
}

export default function OfflineNotices() {
  const net = useNet()
  const { waiting, refused, usable } = useOutbox()
  const [open, setOpen] = useState(false)
  const [update, setUpdate] = useState(false)
  useEffect(() => on('update', () => setUpdate(true)), [])

  const cards = decisions(waiting)
  const n = cards.length
  const stuck = net.up && waiting.find(op => op.tries > 0)
  const show = <button type="button" className="btn ghost" onClick={() => setOpen(true)}>Show</button>
  const kept = !usable ? 'Nothing can be saved until the connection is back.'
    : n ? `${count(n)} waiting on this device.` : 'Decisions wait on this device.'
  return <>
    {!net.up ? <div className="banner info" role="status">
      <span>{navigator.onLine ? 'Stub can’t be reached.' : 'You’re offline.'} {kept}{net.savedAt ? <span className="muted"> Updated {fmt.ago(net.savedAt)}.</span> : null}</span>
      {n ? show : null}</div>
      : stuck && n ? <div className="banner info" role="status"><span>{count(n)} not saved yet: {stuck.error} Stub keeps trying.</span>{show}</div> : null}
    {refused.length ? <div className="banner" role="alert"><span>{count(refused.length)} could not be saved.</span>{show}</div> : null}
    {update && net.up && !refused.length ? <div className="banner info" role="status"><span>A new version of Stub is ready.</span>
      <button type="button" className="btn ghost" onClick={() => window.location.reload()}>Reload</button></div> : null}
    <Sheet open={open} onClose={() => setOpen(false)} label="Decisions on this device">
      <div className="sheet-body history">
        <h2>Decisions on this device</h2>
        {refused.length ? <><h3>Not saved</h3>
          <ul className="history-list">{refused.map(op => <Row key={op.id} op={op} note={`${op.refused}. Nothing was changed.`}
            action={<button type="button" className="h-review" onClick={() => dismiss(op)} aria-label={`Got it: ${op.item.title}`}>Got it</button>} />)}</ul></> : null}
        {n ? <><h3>Waiting for the connection</h3>
          <ul className="history-list">{cards.map(card => <Row key={card.last.id} op={card.last} note={`Decided ${fmt.ago(card.last.at)}`}
            action={<button type="button" className="h-review" onClick={() => takeBack(card)} aria-label={`Take back ${card.last.item.title}`}>Take back</button>} />)}</ul></> : null}
        {!n && !refused.length ? <p className="muted">Nothing is waiting: Stub has every decision.</p> : null}
      </div>
    </Sheet>
  </>
}

function Row({ op, note, action }) {
  return <li>
    <div className="h-main">
      <b className="ellipsis">{op.item.title}</b>
      <span className="ellipsis muted">{op.item.artists}</span>
      <span>{choice(op)}</span>
      <small className="muted">{note}</small>
    </div>
    <div className="h-side">{action}</div>
  </li>
}
