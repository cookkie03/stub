import { useSyncExternalStore } from 'react'
import { request } from '../api.js'
import { emit, on, reach } from './net.js'
import { absorb, decisions } from './overlay.js'
import { done, forgetAnswers, tx } from './store.js'

// Every Deck decision is written here before it is sent, and leaves when the server has answered (D061). Online that is
// invisible; offline, or if the app is closed meanwhile, it waits. Only Deck decisions: nothing that writes to Spotify.
// No Background Sync: iOS does not have it, so whatever waits is sent by the open app, when it can reach the server again.

const TIMEOUT = 20_000
const RETRY = status => status === 0 || [401, 403, 408, 429].includes(status) || status >= 500

let user = null
let list = { waiting: [], refused: [], usable: true }
const waiters = new Map()  // op id -> the Deck that made it, while it still waits to hear
const chain = {}           // card id -> every [before, after] revision step this device caused
const landed = []          // the latest ones, for answers that were asked before they landed and arrive after

const follow = (id, revision) => (chain[id] || []).reduce((r, [before, after]) => (r === before ? after : r), revision)
const learn = moved => { for (const [id, step] of Object.entries(moved || {})) (chain[id] ||= []).push(step) }
const newId = () => Array.from(crypto.getRandomValues(new Uint32Array(4)), n => n.toString(36)).join('-')  // randomUUID needs https

/** Everything kept for this account: what waits, and what was refused and not yet read. */
export async function look() {
  try {
    const mine = (await tx(['outbox'], 'readonly', outbox => done(outbox.getAll()))).filter(op => !user || op.user === user)
    list = { waiting: mine.filter(op => !op.refused), refused: mine.filter(op => op.refused), usable: true }
  } catch { list = { ...list, usable: false } }
  emit('outbox', list)
  return list
}
export const waiting = async () => (await look()).waiting
export const useOutbox = () => useSyncExternalStore(fn => on('outbox', fn), () => list)

/** The account in use. Another account's answers are dropped; its waiting decisions stay for when it is back. */
export async function openFor(id) {
  if (id === user) return
  if (!id) { await forgetAnswers().catch(() => {}); await look(); return }
  user = id
  try {
    if (localStorage.getItem('stub.user') !== id) { await forgetAnswers('/api/session'); localStorage.setItem('stub.user', id) }
  } catch { /* no storage: nothing was kept either */ }
  await look()
}

const post = op => request(`/api/proposals/${op.proposal}`, { method: 'PATCH', signal: AbortSignal.timeout(TIMEOUT),
  body: { ...op.body, revision: follow(op.proposal, op.revision), op_id: op.id } })

async function keep(op) {
  const put = () => tx(['outbox'], 'readwrite', outbox => done(outbox.add(op)))
  try { await put() } catch (err) {
    if (err?.name !== 'QuotaExceededError') throw err
    await forgetAnswers()  // the copies can be read again, a decision cannot
    await put()
  }
}

/** Resolves when the decision is saved, on the server or, failing that, on this device ({ queued }). Rejects if refused. */
export async function submit(op) {
  op = { ...op, id: newId(), user, at: new Date().toISOString(), tries: 0, revision: follow(op.proposal, op.item.revision),
    ...(op.card ? { card: { ...op.card, revision: follow(op.card.id, op.card.revision) } } : {}) }
  try { await keep(op) } catch {  // this device cannot keep it: it is this request or nothing
    list = { ...list, usable: false }
    emit('outbox', list)
    await flush()
    const reply = await post(op)
    learn(reply.moved)
    return reply
  }
  navigator.storage?.persist?.().catch(() => {})
  const heard = new Promise((resolve, reject) => { waiters.set(op.id, { resolve, reject }) })
  flush()
  return heard
}

let running = null
let again = false
/** Send what waits, in order. One tab at a time; the ids make a second sender harmless anyway. */
export function flush() {
  again = true
  running ||= (async () => {
    while (again) {
      again = false
      await (navigator.locks ? navigator.locks.request('stub-outbox', drain) : drain())
    }
  })().catch(() => settleAll()).finally(() => { running = null })
  return running
}

const settleAll = () => { for (const [id, w] of waiters) { waiters.delete(id); w.resolve({ queued: true }) } }

async function drain() {
  const sent = []
  let late = false
  for (;;) {
    const { waiting: ops } = await look()
    const op = ops[0]
    if (!op || !user) break
    if (!navigator.onLine) { reach(false); break }
    try {
      const reply = await post(op)
      learn(reply.moved)
      await land(op, reply.moved || {})
      const waiter = waiters.get(op.id)
      waiters.delete(op.id)
      sent.push(op)
      if (waiter) waiter.resolve(reply)
      else late = true
    } catch (err) {
      if (err.status === undefined) throw err  // the storage failed, not the server: nothing is known, so nothing changes
      if (!RETRY(err.status)) { await refuse(op, ops, err); continue }
      await tx(['outbox'], 'readwrite', outbox => { outbox.put({ ...op, tries: op.tries + 1, error: err.message }) })
      if (err.status === 401) emit('login')
      break
    }
  }
  settleAll()  // whoever still waits: it is kept, and that is all there is to know for now
  await look()
  const saved = late && decisions(sent).length  // cards, not requests: one that was decided and undone is not news
  if (saved) emit('saved', saved)
}

async function land(op, moved) {
  landed.push({ at: performance.now(), op, moved })
  landed.splice(0, landed.length - 50)
  const step = (id, revision) => (moved[id]?.[0] === revision ? moved[id][1] : revision)
  const stepped = o => ({ ...o, revision: step(o.proposal, o.revision), ...(o.card ? { card: { ...o.card, revision: step(o.card.id, o.card.revision) } } : {}) })
  await tx(['outbox', 'answers'], 'readwrite', async (outbox, answers) => {
    outbox.delete(op.seq)
    for (const o of await done(outbox.getAll())) if (!o.refused) outbox.put(stepped(o))
    for (const a of await done(answers.getAll(IDBKeyRange.bound('/api/proposals', '/api/proposals~')))) {
      answers.put({ ...a, data: absorb(a.path, a.data, stepped(op), moved) })
    }
  })
}

/** Bring an answer up to date with the decisions that landed while it was on its way. */
export const catchUp = (path, data, asked) => landed.filter(l => l.at > asked).reduce((d, l) => absorb(path, d, l.op, l.moved), data)

// Refused for good. The Deck that made it a moment ago puts the card back; if it had been waiting, it is kept, with the
// reason, until the user has seen it. What was decided later on the same card stood on it, so it goes with it.
async function refuse(op, ops, err) {
  const why = err.status === 404 ? 'This card is no longer in the deck' : err.message
  const waiter = waiters.get(op.id)
  waiters.delete(op.id)
  if (waiter) {
    await tx(['outbox'], 'readwrite', outbox => { outbox.delete(op.seq) })
    waiter.reject(err)
    return
  }
  const same = ops.filter(o => o.proposal === op.proposal)
  const [left] = decisions(same)
  await tx(['outbox'], 'readwrite', outbox => {
    same.forEach(o => outbox.delete(o.seq))
    if (left) outbox.put({ ...left.last, refused: why })
  })
  emit('changed')
}

export const dismiss = async op => { await tx(['outbox'], 'readwrite', outbox => { outbox.delete(op.seq) }); await look() }
