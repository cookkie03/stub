// The deck as it is on this device: what the server said, plus the decisions it has not heard yet. Pure functions.
//
// A waiting decision (an "op") says what it does to the screen, so nothing has to be worked out from the request:
//   item, body      the card it was made on, and the change for PATCH /api/proposals/{id}
//   from, to        the card's status before and after; no `to` for a move/copy switch
//   gone, track     cards it takes off the deck, by id, or every card of the track
//   card, back      the card as it is afterwards, when it stays or comes `back`
//   after           Target id -> status, for the track's other cards
//   counts          [Target id, +1 or -1] on the approved tally; removals: the same for tracks leaving their Inbox

export const optionsOf = item => ({ reject_scope: item.reject_scope || 'proposal', reject_source: item.removal === 'queued' ? 'remove' : 'keep' })
export const samePlace = (a, b) => a.track_id === b.track_id && a.source_playlist_id === b.source_playlist_id
export const countsOf = (from, fromTarget, to, toTarget) => [...(from === 'approved' ? [[fromTarget, -1]] : []), ...(to === 'approved' ? [[toTarget, 1]] : [])]

/** The last word on each card. */
const lastWords = ops => [...new Map(ops.map(op => [op.proposal, op])).values()]

function belongs(path, card) {
  const p = new URLSearchParams(path.split('?')[1])
  return (p.get('kind') === 'review') === (card.kind === 'review') && (!p.get('source') || p.get('source') === String(card.source_playlist_id))
}

export function overlay(path, data, ops) {
  let cards = data.proposals, total = data.total
  for (const op of lastWords(ops)) {
    const left = cards.filter(c => !op.gone?.includes(c.id) && !(op.track && c.track_id === op.item.track_id))
    total -= cards.length - left.length
    cards = left
    if (op.card) {
      const at = cards.findIndex(c => c.id === op.card.id)
      if (at >= 0) cards = cards.map((c, i) => (i === at ? { ...op.card, revision: c.revision } : c))
      else if (op.back && belongs(path, op.card)) { cards = [op.card, ...cards]; total += 1 }
    }
    if (op.after) cards = cards.map(c => (samePlace(c, op.item) ? { ...c, siblings: (c.siblings || []).map(s => ({ ...s, status: op.after[s.target_playlist_id] || s.status })) } : c))
  }
  return { ...data, proposals: cards, total: Math.max(0, total) }
}

/** The approved tally per Target and the removals of the apply preview, with the decisions made since it was read. */
export function tally(preview, ops) {
  const groups = Object.fromEntries((preview.groups || []).map(g => [g.target_id, g.approvals]))
  let removals = preview.rejects.length
  for (const op of [...(preview.landed || []), ...ops]) {
    for (const [id, n] of op.counts || []) groups[id] = Math.max(0, (groups[id] || 0) + n)
    removals += op.removals || 0
  }
  return { groups, removals: Math.max(0, removals) }
}

/** A saved answer after `op` reached the server. `moved`: card id -> [revision before, revision after]. */
export function absorb(path, data, op, moved) {
  if (path === '/api/proposals/apply/preview') return { ...data, landed: [...(data.landed || []), { counts: op.counts, removals: op.removals }] }
  if (!path.startsWith('/api/proposals?')) return data
  const next = overlay(path, data, [op])
  return { ...next, proposals: next.proposals.map(c => (moved[c.id]?.[0] === c.revision ? { ...c, revision: moved[c.id][1] } : c)) }
}

/** What waits, one entry per card, without the cards that ended up where they started. */
export function decisions(ops) {
  const cards = new Map()
  for (const op of ops) cards.set(op.proposal, [...(cards.get(op.proposal) || []), op])
  return [...cards.values()].map(list => ({ first: list[0], last: list.at(-1), ops: list }))
    .filter(({ first, last }) => (last.to === undefined ? last.card.source.moves !== first.item.source.moves : last.to !== first.from))
}
