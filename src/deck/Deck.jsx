import { useMotionValue } from 'motion/react'
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { api, fmt } from '../api.js'
import { IconCheck, IconChevron, IconHistory, IconLater, IconRewind, IconShuffle, IconUp, IconX } from '../icons.jsx'
import { hueMap, NO_HUE } from './hues.js'
import { pressesFocused, typing } from '../keys.js'
import { isTempo } from '../libraryQuery.js'
import { LoadError } from '../LoadError.jsx'
import { net, on, useNet } from '../offline/net.js'
import { submit, useOutbox, waiting as notSent, flush } from '../offline/outbox.js'
import { countsOf, decisions, optionsOf, overlay, samePlace, tally } from '../offline/overlay.js'
import { PlaylistCover } from '../PlaylistCover.jsx'
import History from './History.jsx'
import RejectSlip from './RejectSlip.jsx'
import RejectWhy from './RejectWhy.jsx'
import Sheet from './Sheet.jsx'
import { FromInbox, LeavingCard, NextCard, SwipeCard } from './SwipeCard.jsx'
import { useSnippet } from './useSnippet.js'

// The Deck: one proposal on top, decided with a gesture.
// right approve · left reject · up pick a Target · down later. Keys: ← → ↑ ↓, Enter, X, 1–9, U, A, H, Space, I.
// A decision reopened from the history is the same card on top of the same queue, which waits untouched (D054).

const ORDINAL = ['', '1st', '2nd', '3rd', '4th', '5th']
const TAKEN = { approved: 'Already approved', applied: 'Already there' }
const REFILL_AT = 40  // the server sends 200 cards at a time: ask for more before the pile runs out
const NEEDS_SERVER = 'This needs the connection.'
// A review card asks about a track already in a Target (D056). Its source is that Target; "keep it" is that Target again.
const isReview = item => item?.kind === 'review'
const stays = (item, target = item.target_playlist_id) => isReview(item) && target === item.source_playlist_id
const intakeName = p => (p.kind === 'liked' ? 'Liked Songs' : p.name)

// What a decision does to the deck, for as long as the server has not heard of it, and the way back (offline/overlay.js).
const effectOf = e => ({ from: e.prev, to: e.status, target: e.target, name: e.name, after: e.after, gone: [e.item.id, ...(e.other ? [e.other.id] : [])],
  track: e.options?.reject_scope === 'track', counts: countsOf(e.prev, e.item.target_playlist_id, e.status, e.target),
  // @ts-expect-error -- yes counts as 1, no as 0
  removals: (e.options?.reject_source === 'remove') - (e.item.removal === 'queued') })
const undoOf = e => ({ from: e.status, to: e.prev, after: e.before, gone: e.prev === 'pending' ? [] : [e.item.id], ...(e.prev === 'pending' ? { card: e.item, back: true } : {}),
  counts: countsOf(e.prev, e.item.target_playlist_id, e.status, e.target).map(([id, n]) => [id, -n]),
  // @ts-expect-error -- as above
  removals: (e.item.removal === 'queued') - (e.options?.reject_source === 'remove') })

export default function Deck({ notify, onApplied, onSync, syncing, overview }) {
  const { up } = useNet()
  const [playlists, setPlaylists] = useState(/** @type {import('../answers').Playlist[] | null} */ (null))
  const [targets, setTargets] = useState(/** @type {import('../answers').Target[]} */ ([]))
  const [items, setItems] = useState(null)
  const [total, setTotal] = useState(0)          // every card waiting, loaded or not
  const [source, setSource] = useState('')
  const [history, setHistory] = useState([])
  const [groups, setGroups] = useState({})       // target id -> approved, not yet applied
  const [unfinished, setUnfinished] = useState(0) // removals a past apply could not complete
  const [removals, setRemovals] = useState(0)     // tracks a rejection takes out of their Inbox on apply
  const [rejecting, setRejecting] = useState({ reject_scope: 'proposal', reject_source: 'keep' })  // the Settings defaults
  const [slip, setSlip] = useState(null)         // the last rejection, while its options can be changed in place
  const [sheet, setSheet] = useState(null)       // 'targets' | 'details' | 'counter' | 'history'
  const [review, setReview] = useState(null)     // a decided card reopened from the history
  const [leaving, setLeaving] = useState([])
  const [enterFrom, setEnterFrom] = useState(null)
  const [upLearned, setUpLearned] = useState(() => Number(localStorage.getItem('deck.upSwipes') || 0) >= 3)
  const pileRef = useRef(null)
  const x = useMotionValue(0)
  const y = useMotionValue(0)

  const loadMeta = useCallback(async () => {
    const [pl, tg, pv, pr] = await Promise.all([api('/api/playlists'), api('/api/targets'), api('/api/proposals/apply/preview'), api('/api/preferences')])
    setRejecting({ reject_scope: pr.reject_scope, reject_source: pr.reject_source })
    setPlaylists(pl.playlists)
    setTargets(tg.targets)
    const { groups: counts, removals: leave } = tally(pv, await notSent())
    setGroups(counts)
    setUnfinished(pv.unfinished_removals || 0)
    setRemovals(leave)
  }, [])
  const [, redraw] = useState(0)
  const refresh = useRef(null)
  const recounts = useRef(0)
  const ahead = useRef(0)               // cards decided here whose write has not landed yet
  const order = useRef('deck')          // 'deck' | 'shuffle': what the queue is refilled with
  const gone = useRef(new Set())        // cards decided here: an answer already on its way must not bring them back
  const reviewing = source.startsWith('review')  // '' or an Inbox id: sorting; 'review' or 'review:id': the Targets
  const stale = useRef(false)           // the queue on screen came from this device, not from the server
  const queue = useCallback(async extra => {
    const p = new URLSearchParams({ status: 'pending', ...extra })
    const [kind, id] = source.startsWith('review') ? source.split(':') : ['', source]
    if (kind) p.set('kind', kind)
    if (id) p.set('source', id)
    const path = `/api/proposals?${p}`
    const data = await api(path).catch(async err => {
      if (err.status !== 0 || kind || !id) throw err  // one Inbox can be picked out of the whole deck, if that is here
      const all = await api('/api/proposals?status=pending&sort=deck')
      if (!all.saved_at) throw err
      const mine = all.proposals.filter(c => String(c.source_playlist_id) === id)
      return { ...all, proposals: mine, total: mine.length }
    })
    if (extra.limit !== 1) stale.current = Boolean(data.saved_at)
    return overlay(path, data, await notSent())
  }, [source])
  const loadQueue = useCallback(async () => {
    order.current = 'deck'
    const data = await queue({ sort: 'deck' })
    gone.current.clear()
    setSlip(null)
    setItems(data.proposals)
    setTotal(data.total)
  }, [queue])
  // Before there is anything to show, a failed load takes the screen and offers another try; later it is only a note.
  const [failure, setFailure] = useState(null)
  const shown = useRef(false)
  shown.current = Boolean(playlists && items)
  const failed = useCallback(err => { if (shown.current) notify(err.message, 'error'); else setFailure(err.message) }, [notify])
  refresh.current = () => Promise.all([loadMeta(), loadQueue()]).catch(failed)
  useEffect(() => { loadMeta().catch(failed) }, [loadMeta, failed])
  useEffect(() => { loadQueue().catch(failed) }, [loadQueue, failed])

  // Looking through the Targets takes seconds, so it runs on the server, at most once a day unless asked, while the
  // cards already found stay usable.
  const [look, setLook] = useState(null)
  const lookAgain = useCallback(async force => {
    let state = await api('/api/reviews')
    if (state.saved_at) { setLook({ ...state, running: false }); if (force) notify(NEEDS_SERVER, 'error'); return }
    setLook(state)
    const joined = state.running  // started from another screen: wait for that one
    if (!state.due && !force && !joined) return
    const since = state.summary?.refreshed_at
    if (!joined) await api('/api/reviews/refresh', { method: 'POST' })
    setLook({ ...state, running: true })
    for (let i = 0; i < 150; i++) {
      await new Promise(done => setTimeout(done, i < 5 ? 400 : 2000))
      state = await api('/api/reviews')
      if (!state.running && (joined || (state.summary && state.summary.refreshed_at !== since))) break
    }
    setLook({ ...state, running: false })
    return true
  }, [notify])
  const looking = useRef(false)
  const runLook = useCallback(force => {
    if (looking.current) return
    looking.current = true
    lookAgain(force).then(async done => { if (done) { await writes.current; await refresh.current() } })
      .catch(err => { setLook(null); notify(err.message, 'error') }).finally(() => { looking.current = false })
  }, [lookAgain, notify])
  useEffect(() => { if (reviewing) runLook(false) }, [reviewing, runLook])

  const hues = useMemo(() => hueMap(targets), [targets])
  const byId = useMemo(() => Object.fromEntries(targets.map(t => [t.id, t])), [targets])
  const intakes = useMemo(() => (playlists || []).filter(p => p.role === 'intake'), [playlists])
  const reviewable = useMemo(() => (playlists || []).filter(p => p.role === 'target' && (p.pending_cards || source === `review:${p.id}`)), [playlists, source])
  const inReview = reviewable.reduce((n, p) => n + (p.pending_cards || 0), 0)
  const keyed = useMemo(() => [...targets].sort((a, b) => a.id - b.id), [targets]) // 1–9 follow the wheel
  const approved = Object.values(groups).reduce((n, v) => n + v, 0)
  const waiting = approved + unfinished + removals  // anything at all for the next apply to do
  const current = review || items?.[0] || null
  const next = (review ? items?.[0] : items?.[1]) || null

  const bandFor = useCallback(item => {
    const t = byId[item?.target_playlist_id]
    if (!t) return { ...NO_HUE, name: null }
    if (isReview(item)) {
      const here = byId[item.source_playlist_id]?.name || item.source.name
      const fit = fmt.fit(item.alternatives?.find(a => a.playlist_id === item.source_playlist_id)?.confidence)
      return { ...hues[t.id], name: t.name, fit: item.confidence, note: stays(item) ? 'Better kept in' : `Now in ${here}${fit ? ` · ${fit}` : ''}` }
    }
    // A second or third choice says so, and names what the same track has already been approved into.
    const into = (item.siblings || []).filter(s => s.status in TAKEN).map(s => byId[s.target_playlist_id]?.name).filter(Boolean)
    const note = item.choice > 1 ? [`${ORDINAL[item.choice]} choice`, into.length ? `also for ${into.join(', ')}` : ''].filter(Boolean).join(' · ') : null
    return { ...hues[t.id], name: t.name, fit: item.confidence, note }
  }, [byId, hues])
  const fitFor = useMemo(() => {
    const map = {}
    if (!current) return map
    if (current.target_playlist_id) map[current.target_playlist_id] = current.confidence
    for (const alt of current.alternatives || []) map[alt.playlist_id] = alt.confidence
    return map
  }, [current])
  const alternatives = useMemo(() => (current?.alternatives || [])
    .filter(a => a.playlist_id !== current.target_playlist_id && byId[a.playlist_id] && !stays(current, a.playlist_id)
      && !current.siblings?.some(s => s.target_playlist_id === a.playlist_id && s.status !== 'pending'))
    .sort((a, b) => b.confidence - a.confidence).slice(0, isReview(current) && !stays(current) ? 1 : 2)
    .map(a => ({ id: a.playlist_id, name: byId[a.playlist_id].name, fit: a.confidence, ...hues[a.playlist_id] })), [current, byId, hues])
  // Moving is one answer, keeping is the other: a review card always offers both.
  const here = isReview(current) && !stays(current) ? byId[current.source_playlist_id] : null
  const pills = here ? [{ id: here.id, name: here.name, keep: true, fit: fitFor[here.id], ...hues[here.id] }, ...alternatives] : alternatives
  const taken = useMemo(() => Object.fromEntries((current?.siblings || []).filter(s => s.status in TAKEN)
    .map(s => [s.target_playlist_id, TAKEN[s.status]])), [current])

  // Optimistic writes, sent in order. Each is on this device before it is sent (D061), so without a connection it waits
  // and the card stays decided. A refused write puts the card back where it was. `effect` is described in overlay.js.
  const writes = useRef(Promise.resolve())
  const send = useCallback((item, body, effect, onFail) => {
    const saved = submit({ proposal: item.id, item, body, ...effect })
    saved.catch(() => {})
    writes.current = writes.current.then(() => saved)
      .catch(err => {
        onFail()
        notify(err.status === 0 ? `Not saved. ${err.message}` : err.message, 'error')
        if (err.status !== 409) return
        setHistory([])  // decided on another screen: what is shown here is out of date
        return refresh.current()
      })
    return writes.current
  }, [notify])

  // A decision that had waited was refused or taken back: what is shown here is out of date.
  useEffect(() => on('changed', () => { setHistory([]); writes.current.then(() => refresh.current()) }), [])
  // Back within reach: what was read from this device is read again from the server.
  useEffect(() => on('net', now => {
    if (now.up && stale.current) { stale.current = false; flush().then(() => refresh.current()) }
  }), [])

  // The queue is refilled in the background, once the decisions made so far have landed.
  const refilling = useRef(null)
  const loaded = items?.length
  useEffect(() => {
    if (loaded === undefined || loaded >= REFILL_AT || total <= loaded || refilling.current === queue) return
    refilling.current = queue
    writes.current.then(() => queue({ sort: order.current })).then(data => {
      if (refilling.current !== queue) return  // another source was picked meanwhile
      const waiting = data.proposals.filter(p => !gone.current.has(p.id))
      setItems(list => { const have = new Set(list.map(p => p.id)); return [...list, ...waiting.filter(p => !have.has(p.id))] })
      if (data.total <= data.proposals.length) setTotal(waiting.length)
    }).catch(err => notify(err.message, 'error')).finally(() => { if (refilling.current === queue) refilling.current = null })
  }, [loaded, total, queue, notify])

  // Move or copy, for this card only (D053). Optimistic.
  const toggleKeep = useCallback(() => {
    if (!current?.source?.editable) return
    const before = current, keep = current.source.moves
    const show = card => {
      setItems(list => list.map(p => p.id === before.id ? card : p))
      setReview(r => r?.id === before.id ? card : r)
    }
    const after = { ...before, keep_in_source: keep, source: { ...before.source, keep_in_source: keep, moves: !keep } }
    show(after)
    send(before, { keep_in_source: keep }, { from: before.status, card: after, name: before.source.name }, () => show(before))
  }, [current, send])

  const fly = useCallback((item, dir, velocity, band, stub = true) => {
    const id = `${item.id}-${performance.now()}`
    const r = pileRef.current?.getBoundingClientRect()
    const land = r && stub ? { x: r.left + r.width / 2, y: r.top + r.height / 2 } : null
    setLeaving(l => [...l, { id, item, dir, band, land, velocity: velocity || { x: 0, y: 0 }, from: { x: x.get(), y: y.get() } }])
  }, [x, y])

  // What a decision does to the queue on screen, and how to take it back. Only the decided card leaves: the same track's
  // other choices stay. Picking another Target also settles that Target's own card, if it was waiting.
  const count = useCallback((e, sign) => setGroups(g => {
    const out = { ...g }
    const add = (id, n) => { out[id] = Math.max(0, (out[id] || 0) + n * sign) }
    if (e.prev === 'approved') add(e.item.target_playlist_id, -1)
    if (e.status === 'approved') add(e.target, 1)
    return out
  }), [])
  // Ignoring a track takes its other cards off the pile too, and taking that back returns them where they were.
  const hideTrack = useCallback(e => {
    setItems(list => {
      e.hidden = list.map((p, at) => ({ p, at })).filter(h => h.p.track_id === e.item.track_id && h.p.id !== e.item.id)
      e.hidden.forEach(h => gone.current.add(h.p.id))
      return list.filter(p => p.track_id !== e.item.track_id)
    })
  }, [])
  const showTrack = useCallback(e => {
    const hidden = e.hidden || []
    e.hidden = []
    if (!hidden.length) return
    setItems(list => {
      const back = list.filter(p => !hidden.some(h => h.p.id === p.id))
      for (const h of hidden) { gone.current.delete(h.p.id); back.splice(Math.min(h.at, back.length), 0, h.p) }
      return back
    })
  }, [])
  // How many cards an ignored track had is only known to the server: ask once the write has landed.
  const recount = useCallback(() => {
    const asked = ++recounts.current
    writes.current = writes.current.then(() => (net.up ? queue({ limit: 1 }) : Promise.reject(new Error('offline'))))
      .then(data => { if (asked === recounts.current) setTotal(Math.max(0, data.total - ahead.current)) }).catch(() => {})
  }, [queue])
  const settle = useCallback(e => {
    gone.current.add(e.item.id)
    if (e.other) gone.current.add(e.other.id)
    setItems(list => list.filter(p => p.id !== e.item.id && p.id !== e.other?.id).map(p => !samePlace(p, e.item) ? p
      : { ...p, siblings: p.siblings.map(s => ({ ...s, status: e.after[s.target_playlist_id] || s.status })) }))
    setTotal(n => Math.max(0, n - e.cards))
    if (e.options?.reject_source === 'remove') setRemovals(n => n + 1)
    if (e.options?.reject_scope === 'track') hideTrack(e)
    count(e, 1)
  }, [count, hideTrack])
  const restore = useCallback(e => {
    showTrack(e)
    if (e.options?.reject_source === 'remove') setRemovals(n => Math.max(0, n - 1))
    gone.current.delete(e.item.id)
    if (e.other) gone.current.delete(e.other.id)
    setItems(list => {
      const back = list.filter(p => p.id !== e.item.id).map(p => !samePlace(p, e.item) ? p
        : { ...p, siblings: p.siblings.map(s => ({ ...s, status: e.before[s.target_playlist_id] || s.status })) })
      if (e.other) back.splice(Math.min(e.otherAt, back.length), 0, e.other)
      return e.prev === 'pending' ? [e.item, ...back] : back
    })
    setTotal(n => n + e.cards)
    count(e, -1)
  }, [count, showTrack])

  const decide = useCallback((status, targetId, velocity) => {
    if (!current) return
    const item = current
    const target = targetId ?? item.target_playlist_id
    if (status === 'approved' && !target) { setSheet('targets'); return }
    const redirected = status === 'approved' && target !== item.target_playlist_id
    if (redirected && taken[target]) { notify(`${taken[target]}: ${byId[target].name}`); return }
    const lands = status === 'approved' && stays(item, target) ? 'confirmed' : status  // nothing to write, so no stub
    const isOther = p => redirected && samePlace(p, item) && p.target_playlist_id === target
    const was = redirected ? item.siblings?.find(s => s.target_playlist_id === target)?.status : null
    const entry = { kind: 'decision', item, status: lands, target, name: byId[target]?.name, dir: status === 'approved' ? 'right' : 'left',
      prev: item.status, cards: (item.status === 'pending' ? 1 : 0) + (was === 'pending' ? 1 : 0),
      before: { [item.target_playlist_id]: item.status, ...(was ? { [target]: was } : {}) },
      after: { [item.target_playlist_id]: redirected ? 'replaced' : lands, ...(redirected ? { [target]: lands } : {}) },
      other: items.find(isOther), otherAt: Math.max(0, items.findIndex(isOther) - 1) }
    navigator.vibrate?.(status === 'approved' ? 10 : 6)  // a tick on Android; iOS has no web haptics
    fly(item, entry.dir, velocity, redirected ? { ...hues[target], name: byId[target]?.name, fit: fitFor[target] } : bandFor(item), lands !== 'confirmed')
    setHistory(h => [...h.slice(-49), entry])
    setEnterFrom(null)
    if (status === 'rejected') {
      const chosen = item.status === 'rejected' || isReview(item) ? optionsOf(item) : rejecting  // the defaults are about Inboxes
      entry.options = { ...chosen, ...(item.source.editable ? {} : { reject_source: 'keep' }) }
    }
    if (item.removal === 'queued') setRemovals(n => Math.max(0, n - 1))
    settle(entry)
    setReview(null)
    setSlip(status === 'rejected' ? entry : null)
    ahead.current += entry.cards
    const origin = review ? 'history' : 'deck'
    send(item, { status, origin, ...entry.options, ...(redirected ? { target_playlist_id: target } : {}) }, effectOf(entry), () => {
      setHistory(h => h.filter(e => e !== entry))
      setSlip(s => s === entry ? null : s)
      if (item.removal === 'queued') setRemovals(n => n + 1)
      restore(entry)
    }).then(() => { ahead.current -= entry.cards })
    if (entry.options?.reject_scope === 'track') recount()
    if (item.reject_scope === 'track') writes.current = writes.current.then(() => refresh.current())  // its other cards are back
  }, [current, review, items, taken, fly, hues, byId, fitFor, bandFor, send, settle, restore, notify, rejecting, recount])

  // Change what the last rejection covers. The default in Settings stays as it is.
  const amend = useCallback(change => {
    const entry = slip
    if (!entry) return
    const before = entry.options, options = { ...before, ...change }
    const show = (o, was) => {
      entry.options = o
      if (o.reject_source !== was.reject_source) setRemovals(n => Math.max(0, n + (o.reject_source === 'remove' ? 1 : -1)))
      if (o.reject_scope !== was.reject_scope) (o.reject_scope === 'track' ? hideTrack : showTrack)(entry)
    }
    // The slip and the undo entry are one object, so an undo knows what to bring back.
    show(options, before)
    redraw(n => n + 1)
    send(entry.item, { status: 'rejected', ...options }, { ...effectOf(entry), counts: [],
      // @ts-expect-error -- yes counts as 1, no as 0
      removals: (options.reject_source === 'remove') - (before.reject_source === 'remove') }, () => { show(before, options); redraw(n => n + 1) })
    if (options.reject_scope !== before.reject_scope) recount()
  }, [slip, send, hideTrack, showTrack, recount])

  // Review: open a decided card over the queue, change it with the Deck's own gestures, or put it back undecided.
  const openReview = useCallback(async d => {
    try {
      const { proposal } = await api(`/api/proposals/${d.proposal_id}`)
      if (proposal.locked) { notify('Spotify already has this one', 'error'); return }
      setEnterFrom(null)
      if (proposal.status === 'pending') {  // undecided already: it simply comes to the top of the deck
        setItems(list => [proposal, ...list.filter(p => p.id !== proposal.id)])
        return
      }
      setSlip(null)
      setReview(proposal)
    } catch (err) { notify(err.message, 'error') }
  }, [notify])
  const putBack = useCallback(() => {
    const item = review
    if (!item) return
    setSlip(null)
    setReview(null)
    setHistory([])  // the queue is read again, so older undo steps no longer describe it
    send(item, { status: 'pending', origin: 'history' }, { from: item.status, to: 'pending', card: { ...item, status: 'pending' }, back: true,
      counts: countsOf(item.status, item.target_playlist_id), removals: item.removal === 'queued' ? -1 : 0 }, () => {}).then(() => refresh.current())
    notify(`Back in the deck · ${item.title}`)
  }, [review, send, notify])

  const later = useCallback(velocity => {
    if (review) { setReview(null); return }  // nothing changes: the queue is where it was
    if (!current || items.length < 2) { notify('This is the last card in the deck'); return }
    const item = current
    setSlip(null)
    fly(item, 'down', velocity, bandFor(item))
    setHistory(h => [...h.slice(-49), { kind: 'later', item, dir: 'down' }])
    setItems(list => [...list.slice(1), item])
    setEnterFrom(null)
  }, [current, review, items, fly, bandFor, notify])

  const undo = useCallback(() => {
    const last = history[history.length - 1]
    if (!last || review) return
    setHistory(h => h.slice(0, -1))
    setEnterFrom(last.dir)
    if (last.kind === 'later') {
      setItems(list => [last.item, ...list.filter(p => p.id !== last.item.id)])
      return
    }
    setSlip(null)
    restore(last)
    if (last.item.removal === 'queued') setRemovals(n => n + 1)
    notify(`Undone · ${last.item.title}`)
    ahead.current -= last.cards
    send(last.item, { status: last.prev, origin: 'undo', ...(last.prev === 'rejected' ? optionsOf(last.item) : {}) }, undoOf(last), () => {
      if (last.item.removal === 'queued') setRemovals(n => Math.max(0, n - 1))
      settle(last)
      setHistory(h => [...h, last])
    }).then(() => { ahead.current += last.cards })
    if (last.options?.reject_scope === 'track') recount()
    if (last.item.reject_scope === 'track') writes.current = writes.current.then(() => refresh.current())
  }, [history, review, notify, send, settle, restore, recount])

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
    if (shuffling || !items || review) return
    setShuffling(true)
    try {
      await writes.current  // decisions still on their way to the server would otherwise come back as pending
      const recent = items.slice(0, 15).map(i => i.track_id)
      const data = await queue({ sort: 'shuffle', recent: recent.join(',') })
      if (data.proposals.length < 2) { notify(data.proposals.length ? 'Only one card is left to sort' : 'Nothing left to sort'); return }
      const fresh = data.proposals.filter(c => !recent.includes(c.track_id)).length
      order.current = 'shuffle'
      setItems(data.proposals)
      setTotal(data.total)
      setEnterFrom(null)
      notify(fresh ? `Shuffled: ${fresh} other ${fresh === 1 ? 'card comes' : 'cards come'} first` : 'Nothing else to show: same cards, new order')
    } catch (err) { notify(err.message, 'error') } finally { setShuffling(false) }
  }, [shuffling, items, review, queue, notify])

  const openCounter = useCallback(() => { writes.current.then(() => setSheet('counter')) }, [])

  const openHistory = useCallback(() => { writes.current.then(() => setSheet('history')) }, [])

  // Before paint: a key pressed as soon as the card is visible must find its handler.
  useLayoutEffect(() => {
    if (sheet) return undefined
    const onKey = e => {
      if (typing(e.target) || e.metaKey || e.ctrlKey || e.altKey || document.querySelector('dialog[open]')) return
      const k = e.key
      if (pressesFocused(e)) return
      if ((k === 'Enter' || k === ' ') && e.target.closest?.('.slip, .review-bar')) return  // these buttons answer for themselves
      const hit = fn => { e.preventDefault(); fn() }
      if (/^[1-9]$/.test(k)) { const t = keyed[Number(k) - 1]; if (t && current) hit(() => decide('approved', t.id)) }
      else if (k === 'ArrowRight' || k === 'Enter') { if (current) hit(() => decide('approved')) }
      else if (k === 'ArrowLeft' || k === 'x' || k === 'X' || k === 'Backspace') { if (current) hit(() => decide('rejected')) }
      else if (k === 'ArrowUp') { if (current) hit(() => setSheet('targets')) }
      else if (k === 'ArrowDown') { if (current) hit(() => later()) }
      else if (k === 'u' || k === 'U') hit(undo)
      else if (k === 'Escape' && review) hit(() => setReview(null))
      else if ((k === 'h' || k === 'H') && !review) hit(openHistory)
      else if (k === 's' || k === 'S') hit(shuffle)
      else if ((k === 'a' || k === 'A') && waiting) hit(openCounter)
      else if (k === ' ') { if (current) hit(onListen) }
      else if (k === 'i' || k === 'I') { if (current) hit(() => setSheet('details')) }
      else if (k === 'k' || k === 'K') { if (current) hit(toggleKeep) }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [sheet, keyed, current, decide, later, undo, shuffle, waiting, openCounter, openHistory, review, onListen, toggleKeep])

  const finishApply = useCallback(() => {
    setGroups({})
    setHistory([])
    // The apply may have closed other cards: tracks that left their Inbox have nothing left to decide there.
    refresh.current()  // the open sheet says how it went
  }, [])

  if ((!playlists || !items) && failure) return <LoadError what="the deck" message={failure} onRetry={() => { setFailure(null); refresh.current() }} />
  if (!playlists || !items) return <div className="deck" aria-busy="true"><DeckSkeleton /></div>

  const rail = keyed.filter(t => groups[t.id]).map(t => ({ id: t.id, n: groups[t.id], bg: hues[t.id].bg, name: t.name }))

  return <div className="deck">
    {review ? <div className="deck-bar review-bar">
      <button type="button" className="deck-tool icon" onClick={() => setReview(null)} aria-label="Back to the deck (Esc)"><IconX size={20} /></button>
      <span className="review-what"><b>Reviewing</b><span className="muted">{{ approved: 'Approved', confirmed: 'Kept' }[review.status] || 'Rejected'} {fmt.ago(review.decided_at)}</span></span>
      <button type="button" className="deck-tool put-back" onClick={putBack}>Undecide</button>
    </div> : <div className="deck-bar">
      <label className="source">
        <span className="sr-only">Source</span>
        <select value={source} onChange={e => setSource(e.target.value)}>
          <option value="">All Inboxes{source === '' ? ` · ${total}` : ''}</option>
          {intakes.map(p => <option key={p.id} value={p.id}>{intakeName(p)} · {String(p.id) === String(source) ? total : p.pending_cards || 0}</option>)}
          {targets.length ? <optgroup label="Review Targets">
            <option value="review">{source === 'review' ? `Review · ${total}` : `All Targets · ${inReview}`}</option>
            {reviewable.map(p => <option key={p.id} value={`review:${p.id}`}>{p.name} · {source === `review:${p.id}` ? total : p.pending_cards || 0}</option>)}
          </optgroup> : null}
        </select>
        <IconChevron size={18} />
      </label>
      <button type="button" className="deck-tool icon history-open" onClick={openHistory} aria-label="Decision history (H)" title="Decision history">
        <IconHistory size={20} /></button>
      <button type="button" className={`deck-tool shuffle ${shuffling ? 'busy' : ''}`} onClick={shuffle} disabled={items.length < 2 || shuffling}
        aria-label="Shuffle the deck (S)" title="Shuffle: draw a new set of cards to sort">
        <IconShuffle size={20} /><span>Shuffle</span>
      </button>
      <button type="button" className="stubs" onClick={openCounter} disabled={!waiting}
        aria-label={waiting ? `${approved} approved: open the summary to apply them on Spotify` : 'Nothing approved'}>
        <span className="stubs-n num">{approved}</span>
        <span ref={pileRef} className={`pile pile-${Math.min(approved, 3)}`} aria-hidden="true">
          <span className="stub back2" /><span className="stub back1" />
          <span className="stub num">{String(approved).padStart(3, '0')}</span>
        </span>
      </button>
    </div>}

    <div className="rail" aria-hidden="true">
      {rail.map(r => <i key={r.id} style={{ flexGrow: r.n, background: r.bg }} />)}
      <i className="rest" style={{ flexGrow: Math.max(1, items.length) }} />
    </div>

    <div className="stack">
      {!current && !up ? <OfflineEmpty waiting={waiting} canUndo={history.length > 0} onUndo={undo} />
        : !current && reviewing ? <ReviewEmpty look={look} onLook={() => runLook(true)} waiting={waiting} onApply={openCounter}
        canUndo={history.length > 0} onUndo={undo} />
        : !current ? <DeckEmpty approved={approved} waiting={waiting} onApply={openCounter} onSync={onSync} syncing={syncing} overview={overview}
        canUndo={history.length > 0} onUndo={undo} />
        : <>
          {next && <NextCard key={`next-${next.id}`} item={next} band={bandFor(next)} x={x} y={y} />}
          <SwipeCard key={current.id} item={current} band={bandFor(current)} alternatives={pills}
            x={x} y={y} enterFrom={enterFrom} promoted={leaving.length > 0} onCommit={onCommit} onDetails={() => setSheet('details')}
            onListen={onListen} snippet={snippet}
            onSendTo={id => decide('approved', id)} onMore={() => setSheet('targets')} onKeep={toggleKeep} />
        </>}
      {leaving.map(l => <LeavingCard key={l.id} item={l.item} band={l.band} from={l.from} dir={l.dir} velocity={l.velocity} land={l.land}
        onDone={() => setLeaving(list => list.filter(v => v.id !== l.id))} />)}
    </div>

    {slip ? <RejectSlip item={slip.item} target={byId[slip.item.target_playlist_id]?.name} scope={slip.options.reject_scope}
      removes={slip.options.reject_source === 'remove'} onClose={() => setSlip(null)}
      onScope={() => amend({ reject_scope: slip.options.reject_scope === 'track' ? 'proposal' : 'track' })}
      onSource={() => amend({ reject_source: slip.options.reject_source === 'remove' ? 'keep' : 'remove' })}>
      <RejectWhy key={slip.item.id} item={slip.item} notify={notify} /></RejectSlip> : null}
    {current && !upLearned && !slip ? <p className="up-hint" aria-hidden="true"><IconUp size={16} /> Drag up for another Target</p> : null}
    {current ? <><div className="thumbs" role="toolbar" aria-label="Decision">
      <button type="button" className="tb small" onClick={undo} disabled={!history.length || Boolean(review)} aria-label="Undo last decision (U)"><IconRewind size={20} /></button>
      <button type="button" className="tb reject" onClick={() => decide('rejected')} disabled={!current} aria-label="Reject (←)"><IconX size={28} /></button>
      <button type="button" className="tb approve" onClick={() => decide('approved')} disabled={!current}
        aria-label={current && stays(current) ? `Keep in ${byId[current.target_playlist_id]?.name} (→)` : current?.target_playlist_id ? `Approve into ${byId[current.target_playlist_id]?.name} (→)` : 'Pick a Target'}>
        <IconCheck size={34} /></button>
      <button type="button" className="tb small" onClick={() => later()} disabled={!review && (!current || items.length < 2)}
        aria-label={review ? 'Leave it as it is (↓)' : 'Move to the end of the deck (↓)'}><IconLater size={20} /></button>
    </div>
    <p className="keys" aria-hidden="true"><span><kbd>←</kbd><kbd>→</kbd> decide</span><span><kbd>↑</kbd> Target</span>
      <span><kbd>↓</kbd> later</span><span><kbd>1</kbd>–<kbd>9</kbd> send</span><span><kbd>Space</kbd> sound</span><span><kbd>I</kbd> details</span><span><kbd>K</kbd> move/copy</span><span><kbd>U</kbd> undo</span><span><kbd>S</kbd> shuffle</span><span><kbd>H</kbd> history</span></p></> : null}

    <Sheet open={sheet === 'targets'} onClose={() => setSheet(null)} label="Pick a Target">
      {close => <TargetList targets={targets} keyed={keyed} hues={hues} fitFor={fitFor} groups={groups} taken={taken} here={isReview(current) ? current.source_playlist_id : null}
        onPick={id => { close(); decide('approved', id) }} />}
    </Sheet>
    <Sheet open={sheet === 'details'} onClose={() => setSheet(null)} label="Track details">
      {current && <Details item={current} band={bandFor(current)} hasMore={(current.siblings || []).length > 0} />}
    </Sheet>
    <Sheet open={sheet === 'history'} onClose={() => setSheet(null)} label="Decision history">
      {close => <History hues={hues} byId={byId} notify={notify} onResume={() => refresh.current()} onReview={d => { close(); openReview(d) }} />}
    </Sheet>
    <Sheet open={sheet === 'counter'} onClose={() => setSheet(null)} label="Apply on Spotify" className="counter-sheet">
      {close => <Counter hues={hues} notify={notify} onApplied={finishApply} onClose={() => close()}
        onDone={() => { onApplied?.() }} reload={() => { loadMeta(); loadQueue() }} />}
    </Sheet>
  </div>
}

function TargetList({ targets, keyed, hues, fitFor, groups, taken, here, onPick }) {
  const ranked = [...targets].sort((a, b) => (fitFor[b.id] ?? -1) - (fitFor[a.id] ?? -1) || a.name.localeCompare(b.name, 'en'))
  return <div className="sheet-body">
    <h2>Where does it go?</h2>
    {targets.length === 0 ? <p className="muted">No Targets yet. Playlists with more than 30 tracks become Targets on their own; you can change that in Settings.</p> : null}
    <ul className="target-list">
      {ranked.map(t => {
        const key = keyed.indexOf(t) + 1
        const fit = fitFor[t.id]
        return <li key={t.id}><button type="button" className="wrist" style={{ '--hue': hues[t.id].bg, '--hue-ink': hues[t.id].ink }}
          disabled={Boolean(taken[t.id])} onClick={() => onPick(t.id)}>
          <span className="wrist-cover"><PlaylistCover url={t.image_url} size={44} /></span>
          <span className="wrist-name">{t.name}</span>
          <span className="wrist-meta num">{t.id === here ? 'Keep it here · ' : ''}{taken[t.id] ? `${taken[t.id]} · ` : ''}{t.tracks} tracks{t.bpm_band ? ` · ${t.bpm_band[0]}–${t.bpm_band[1]} bpm` : ''}{groups[t.id] ? ` · +${groups[t.id]}` : ''}</span>
          <span className="wrist-fit num">{fmt.fit(fit)}</span>
          {key > 0 && key < 10 ? <kbd className="wrist-key">{key}</kbd> : null}
        </button></li>
      })}
    </ul>
  </div>
}

function Details({ item, band, hasMore }) {
  const tags = (item.tags || []).filter(t => !isTempo(t.tag))
  return <div className="sheet-body details">
    <h2>{item.title}</h2>
    <p className="muted">{item.artists}{item.album_name ? ` · ${item.album_name}` : ''}</p>
    <dl className="metrics num">
      <div><dt>BPM</dt><dd>{fmt.bpm(item.bpm)}</dd></div>
      <div><dt>Camelot</dt><dd>{item.camelot_key || '—'}</dd></div>
      <div><dt>LUFS</dt><dd>{fmt.lufs(item.loudness_lufs)}</dd></div>
      <div><dt>Length</dt><dd>{fmt.duration(item.duration_ms)}</dd></div>
    </dl>
    {band.name ? <p className="why">Proposed: <b>{band.name}</b>{fmt.fit(band.fit) ? <> at <b className="num">{fmt.fit(band.fit)}</b></> : null}{isReview(item) ? (stays(item) ? ', where it is now' : `. ${band.note}`) : item.choice > 1 ? `, ${ORDINAL[item.choice]} choice` : ''}</p> : null}
    {hasMore ? <p className="muted">Each Target is its own card, decided on its own. The percentage says how likely this Target is, whatever the others score.</p> : null}
    {item.match_reasons?.length ? <ul className="reasons">{item.match_reasons.map(r => <li key={r}>{r.replace(/ \(CLAP [\d.]+\)$/, '')}</li>)}</ul> : null}
    {tags.length ? <div className="tags">{tags.map(t => <span key={t.tag} className="chip">{t.tag}</span>)}</div>
      : <p className="faint">{item.analysis_status === 'analyzed' ? 'No tags' : `Audio analysis: ${item.analysis_status || 'waiting'}`}</p>}
  </div>
}

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`

function Counter({ hues, notify, onApplied, onClose, onDone, reload }) {
  const { up } = useNet()
  const unsent = decisions(useOutbox().waiting).length
  const [preview, setPreview] = useState(null)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState(null)
  const [failure, setFailure] = useState(null)
  const load = useCallback(() => { setFailure(null); api('/api/proposals/apply/preview', { live: true }).then(setPreview).catch(err => setFailure(err.message)) }, [])
  useEffect(() => { if (up) load() }, [load, up])
  const run = async () => {
    setBusy(true)
    try {
      const summary = await api('/api/proposals/apply', { method: 'POST' })
      setResult(summary)
      onApplied(summary)
    } catch (err) { notify(`Apply failed: ${err.message}`, 'error') } finally { setBusy(false) }
  }
  // Move or copy, per card, right before writing (D053). Two cards of one track share an Inbox, so the server settles it.
  const flip = async item => {
    try {
      await api(`/api/proposals/${item.proposal_id}`, { method: 'PATCH', body: { keep_in_source: item.source.moves } })
      setPreview(await api('/api/proposals/apply/preview', { live: true }))
    } catch (err) { notify(err.message, 'error') }
  }
  // Cancel or restore one planned removal. The rejection itself stands.
  const keepThere = async r => {
    try {
      await api(`/api/proposals/${r.proposal_id}`, { method: 'PATCH', body: { status: 'rejected', reject_source: 'keep', origin: 'history', revision: r.revision } })
      setPreview(await api('/api/proposals/apply/preview', { live: true }))
    } catch (err) { notify(err.message, 'error') }
  }
  if (!up && !result) return <div className="sheet-body">
    <h2>Cloakroom</h2>
    <p>Applying needs the connection. Your decisions are kept, and nothing is written to Spotify until you come back here and apply.</p>
    <button type="button" className="cta ghost" onClick={onClose}>Close</button>
  </div>
  const rejects = preview?.rejects || []
  // A reviewed track leaves a Target, not an Inbox.
  const place = items => items.some(i => i.kind === 'review') ? 'playlist' : 'Inbox'
  const changes = (preview?.total || 0) + rejects.length
  if (result) {
    return <div className="sheet-body">
      <h2>Done</h2>
      <p className="muted">Spotify is updated. Every decision stays in the history.</p>
      <dl className="tally num">
        <div><dt>Added</dt><dd>{result.applied}</dd></div>
        <div><dt>Already there</dt><dd>{result.skipped}</dd></div>
        <div><dt>Removed from source</dt><dd>{result.removed_from_source}</dd></div>
        <div><dt>Conflicts</dt><dd>{result.conflicts}</dd></div>
      </dl>
      {result.removals_waiting ? <p className="apply-note">{plural(result.removals_waiting, 'removal')} did not go through. Nothing is lost: open this sheet again to finish.</p> : null}
      <button type="button" className="cta" onClick={() => { onClose(); onDone() }}>Close</button>
    </div>
  }
  return <div className="sheet-body">
    <h2>Cloakroom</h2>
    <p className="muted">Source and destination are re-read before writing: tracks already there are skipped, remote changes end up as conflicts.</p>
    {unsent ? <p className="apply-note">{plural(unsent, 'decision')} on this device {unsent === 1 ? 'has' : 'have'} not reached Stub yet, so this apply leaves {unsent === 1 ? 'it' : 'them'} out.</p> : null}
    {!preview && failure ? <LoadError what="the summary" message={failure} onRetry={load} />
      : !preview ? <div className="skeleton" style={{ height: 120 }} />
      : preview.total === 0 ? (preview.unfinished_removals || rejects.length ? null : <p>Nothing approved yet.</p>)
        : <ul className="claim-list">
          {[...preview.groups].sort((a, b) => b.approvals - a.approvals).map(g => <li key={g.target_id} className="claim"
            style={{ '--hue': (hues[g.target_id] || NO_HUE).bg, '--hue-ink': (hues[g.target_id] || NO_HUE).ink }}>
            <span className="claim-name">{g.target}</span>
            <span className="claim-n num">+{g.tracks}</span>
            {g.removals ? <span className="claim-sub num">{g.removals === g.approvals ? `All leave their ${place(g.items)}` : `${g.removals} leave their ${place(g.items)}, ${g.approvals - g.removals} stay`}</span>
              : <span className="claim-sub">All stay in their {place(g.items)} too</span>}
            <details className="claim-items">
              <summary>{g.tracks === 1 ? '1 track' : `${g.tracks} tracks`}<IconChevron size={14} /></summary>
              <ul>{g.items.map(i => <li key={i.proposal_id}>
                <span className="ci-text"><b>{i.title}</b><span>{i.artists}</span></span>
                <FromInbox source={i.source} onToggle={() => flip(i)} />
              </li>)}</ul>
            </details>
          </li>)}
        </ul>}
    {rejects.length ? <section className="reject-list" aria-label={`Rejected, leaving their ${place(rejects)}`}>
      <h3>Rejected, leaving their {place(rejects)} <span className="num">{rejects.length}</span></h3>
      <ul>{rejects.map(r => <li key={r.proposal_id}>
        <span className="ci-text"><b>{r.title}</b><span>{r.artists}</span></span>
        <span className="reject-from">{r.stays ? 'Stays in' : 'Leaves'} <b>{r.source}</b>{r.stays ? <small>another approval keeps it there</small> : null}</span>
        <button type="button" className="h-review" onClick={() => keepThere(r)} aria-label={`Keep ${r.title} in ${r.source}`}>Keep</button>
      </li>)}</ul>
    </section> : null}
    {preview?.closing.choices ? <p className="apply-note">{plural(preview.closing.choices, 'more choice')} for {plural(preview.closing.tracks, 'track')} will leave the deck,
      because the {preview.closing.tracks === 1 ? 'track leaves its' : 'tracks leave their'} Inbox. Keep {preview.closing.tracks === 1 ? 'it' : 'them'} there to decide later.</p> : null}
    {preview?.unfinished_removals ? <p className="apply-note">{plural(preview.unfinished_removals, 'track')} from an earlier apply reached the Target but
      did not leave the Inbox. This apply finishes that.</p> : null}
    <button type="button" className="cta" onClick={run} disabled={busy || !(changes || preview?.unfinished_removals)}>
      {busy ? 'Writing to Spotify…' : changes || !preview?.unfinished_removals ? `Apply ${changes || ''} on Spotify` : 'Finish on Spotify'}</button>
    <button type="button" className="cta ghost" onClick={() => { onClose(); reload() }}>Not now</button>
  </div>
}

function OfflineEmpty({ waiting, canUndo, onUndo }) {
  return <div className="deck-empty">
    <h2>No more cards on this device</h2>
    <p>{waiting ? 'What you decided is kept. ' : ''}The rest of the deck comes back with the connection.</p>
    {canUndo ? <button type="button" className="cta ghost" onClick={onUndo}><IconRewind size={18} /> Undo last</button> : null}
  </div>
}

function DeckEmpty({ approved, waiting, onApply, onSync, syncing, overview, canUndo, onUndo }) {
  // Nothing to sort *yet* is not the same as being done: say what is still missing.
  const audio = overview?.audio_queue || {}
  const toHear = (audio.queued || 0) + (audio.streaming || 0)
  if (!waiting && !canUndo && overview && !overview.tracks) return <div className="deck-empty">
    <h2>Your deck starts with a sync</h2>
    <p>Stub reads your playlists, then listens to each track and suggests where it belongs. The first cards appear while it is still listening.</p>
    <button type="button" className="cta" onClick={onSync} disabled={syncing}>{syncing ? 'Reading your library…' : 'Sync now'}</button>
  </div>
  if (!waiting && !canUndo && toHear) return <div className="deck-empty">
    <h2>Listening to your tracks</h2>
    <p><span className="num">{(audio.analyzed || 0).toLocaleString('en-US')}</span> done, <span className="num">{toHear.toLocaleString('en-US')}</span> to go. New cards appear as Stub finds where each track fits; you can leave this page.</p>
  </div>
  return <div className="deck-empty">
    <h2>{waiting ? 'Deck done' : 'Nothing to sort'}</h2>
    <p>{waiting ? `${approved ? `${approved} approved` : 'Your changes are'}${approved ? ',' : ''} waiting at the cloakroom: apply them on Spotify whenever you like.` : 'Sync runs on its own every 30 minutes. You can also run it now.'}</p>
    {waiting ? <button type="button" className="cta" onClick={onApply}>Apply {approved || ''} on Spotify</button>
      : <button type="button" className="cta" onClick={onSync} disabled={syncing}>{syncing ? 'Syncing…' : 'Sync now'}</button>}
    {canUndo ? <button type="button" className="cta ghost" onClick={onUndo}><IconRewind size={18} /> Undo last</button> : null}
  </div>
}

function ReviewEmpty({ look, onLook, waiting, onApply, canUndo, onUndo }) {
  const s = look?.summary
  if (!look || look.running) return <div className="deck-empty" role="status">
    <h2>Looking through your Targets</h2>
    <p>Every track is compared with the others in its Target and with all the other Targets. This can take a minute.</p>
  </div>
  return <div className="deck-empty">
    <h2>Nothing to question</h2>
    <p>{s ? `${plural(s.home, 'track')} ${s.home === 1 ? 'sits' : 'sit'} well where ${s.home === 1 ? 'it is' : 'they are'}${s.stable ? `, and ${s.stable} ${s.stable === 1 ? 'is' : 'are'} there because you said so` : ''}.` : 'There is nothing to compare yet.'}</p>
    {waiting ? <button type="button" className="cta" onClick={onApply}>Open the Apply summary</button> : null}
    <button type="button" className={`cta ${waiting ? 'ghost' : ''}`} onClick={onLook}>Look again</button>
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

