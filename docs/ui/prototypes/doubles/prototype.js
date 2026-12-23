// Doubles prototype (issue #14): plain JS, in-memory state, nothing is saved and nothing is sent.
const $ = (s, el = document) => el.querySelector(s)
const main = $('#main'), sheet = $('#sheet'), sheetBody = $('#sheet-body'), toastEl = $('#toast')
const P = Object.fromEntries(PLAYLISTS.map(p => [p.id, p]))
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c])
const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`
const time = ms => `${Math.floor(ms / 60000)}:${String(Math.round(ms / 1000) % 60).padStart(2, '0')}`
const hue = p => { const [bg, ink] = P[p].hue == null ? ['#DAD7CE', '#121212'] : HUES[P[p].hue]; return `--hue:${bg};--ink:${ink}` }
const svg = (d, size = 18) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`
const I = {
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>', leave: '<path d="M9 5H6a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h3"/><path d="M14 8l4 4-4 4M18 12H9"/>', down: '<path d="M7 10l5 5 5-5"/>', back: '<path d="M14 7l-5 5 5 5"/>',
  lock: '<rect x="5.5" y="11" width="13" height="8.5" rx="2"/><path d="M8.5 11V8a3.5 3.5 0 0 1 7 0v3"/>', sliders: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
  ear: '<path d="M4 15v-3a8 8 0 0 1 16 0v3"/><rect x="3.5" y="14" width="4" height="6" rx="1.5"/><rect x="16.5" y="14" width="4" height="6" rx="1.5"/>',
}
const MATCH = { track: 'Same track', recording: 'Same recording', alike: 'Looks alike' }

const S = { mode: 'across', shelf: null, view: 'browse', match: new Set(['track', 'recording', 'alike']), copies: 2, leaves: new Set(), kept: new Set(), playing: null, runs: [] }

/* ---------- what is a double, given the scope ---------- */
const order = Object.fromEntries(PLAYLISTS.map((p, i) => [p.id, i]))
const visible = r => r.copies.filter(c => P[c.p].scope !== 'skip').sort((a, b) => order[a.p] - order[b.p] || a.at - b.at)
const editable = c => P[c.p].scope === 'clean' && !P[c.p].readOnly
const owned = c => !P[c.p].readOnly
function groups(all = false) {
  return RECORDINGS.map(r => ({ r, copies: visible(r) })).filter(({ r, copies }) => {
    const places = new Set(copies.map(c => c.p)).size
    return copies.length >= Math.max(2, all ? 2 : S.copies) && (S.mode === 'inside' ? places === 1 : places > 1) && (all || S.match.has(r.match))
  })
}
function shelves() {
  const map = new Map()
  for (const g of groups()) {
    const set = [...new Set(g.copies.map(c => c.p))].sort((a, b) => order[a] - order[b])
    const key = set.join('+')
    if (!map.has(key)) map.set(key, { key, set, groups: [] })
    map.get(key).groups.push(g)
  }
  return [...map.values()].sort((a, b) => b.groups.length - a.groups.length)
}
const decided = g => S.kept.has(g.r.id) || g.copies.some(c => S.leaves.has(c.id))
// One owned copy always stays: the last one cannot be torn off.
const lastOne = (r, c) => !visible(r).some(o => o.id !== c.id && owned(o) && !S.leaves.has(o.id))
const byDate = copies => [...copies].sort((a, b) => new Date(a.added) - new Date(b.added) || a.at - b.at)
const oldest = g => byDate(g.copies)[0], newest = g => byDate(g.copies).at(-1)
const plan = () => RECORDINGS.flatMap(r => visible(r).filter(c => S.leaves.has(c.id)).map(c => ({ r, c })))
// Spotify removes by track, so taking out one of two identical copies means taking out both and adding one back.
const readd = (r, c) => r.match === 'track' && r.copies.some(o => o !== c && o.p === c.p && !S.leaves.has(o.id))

/* ---------- pieces ---------- */
function art(r) {
  const inks = [['#3E4A45', '#C9BFA6', '#8C5B4A'], ['#5B4B5E', '#D8CDBB', '#7D8B8A'], ['#2F3E4D', '#B9A38A', '#DAD3C4'], ['#6A5A3F', '#E2D9C6', '#3B3A36'], ['#7A4F45', '#D9C7B0', '#40484A']][r.id % 5]
  const k = r.id * 37 % 40
  const shape = [`<circle cx="${30 + k}" cy="52" r="30" fill="${inks[1]}"/><path d="M0 ${60 + k / 3}h100v50H0z" fill="${inks[2]}"/>`, `<path d="M0 100L${30 + k} 18l${60 - k / 2} 82z" fill="${inks[1]}"/><circle cx="76" cy="26" r="10" fill="${inks[2]}"/>`,
    `<path d="M${12 + k / 2} 0h22v100h-22z" fill="${inks[1]}"/><path d="M0 ${30 + k / 2}h100v14H0z" fill="${inks[2]}"/>`][r.id % 3]
  return `<span class="art" aria-hidden="true"><svg viewBox="0 0 100 100"><path d="M0 0h100v100H0z" fill="${inks[0]}"/>${shape}</svg></span>`
}
const band = p => `<span class="wb" style="${hue(p)}">${P[p].scope === 'protect' ? svg(I.lock, 14) : ''}<span class="ell">${esc(P[p].name)}</span></span>`

function ticketState(r, c) {
  if (P[c.p].readOnly) return { cls: '', icon: I.lock, text: 'Read-only', off: true, title: 'Not your playlist: Spotify does not let Stub change it' }
  if (P[c.p].scope === 'protect') return { cls: '', icon: I.lock, text: 'Protected', off: true, title: 'You protected this playlist: nothing leaves it' }
  if (S.leaves.has(c.id)) return { cls: 'leaves', icon: I.leave, text: 'Leaves' }
  if (lastOne(r, c)) return { cls: '', icon: I.check, text: 'Last copy', off: true, title: 'One copy always stays' }
  return { cls: '', icon: I.check, text: 'Stays' }
}
function ticket(r, c) {
  const s = ticketState(r, c)
  const mixed = r.match !== 'track'
  const sub = [`#${c.at}`, mixed ? time(c.ms) : '', mixed ? c.album : `added ${c.added}`].filter(Boolean)
  return `<li class="ticket ${s.cls}" style="${hue(c.p)}" data-copy="${c.id}">
    <div class="t-main"><div class="t-text"><span class="t-name ell">${esc(P[c.p].name)}</span><span class="t-sub ell">${sub.map(esc).join(' · ')}</span></div>
      ${r.match === 'alike' ? `<button type="button" class="listen ${S.playing === c.id ? 'on' : ''}" data-act="listen" aria-pressed="${S.playing === c.id}" aria-label="Listen to the copy in ${esc(P[c.p].name)}, position ${c.at}">${svg(I.ear, 20)}</button>` : ''}</div>
    <button type="button" class="t-stub" data-act="tear" ${s.off ? 'disabled' : ''} title="${s.title || ''}" aria-pressed="${s.cls === 'leaves'}" aria-label="${esc(P[c.p].name)}, position ${c.at}: ${s.text}">${svg(s.icon, 16)}<span>${s.text}</span></button>
  </li>`
}
function double(g) {
  const { r, copies } = g, kept = S.kept.has(r.id)
  const free = copies.filter(editable)
  const again = copies.find(c => S.leaves.has(c.id) && readd(r, c))
  return `<article class="double ${kept ? 'kept' : ''}" data-r="${r.id}" tabindex="-1">
    <div><div class="d-top">${art(r)}<div><h2 class="ell">${esc(r.title)}</h2><p class="ell">${kept ? `All ${copies.length} copies stay` : `${esc(r.artist)} · <span class="num">${time(r.ms)}</span>`}</p></div></div>
      <p class="why"><b>${MATCH[r.match]}.</b> ${esc(r.why)}.</p>
      ${r.others ? `<p class="note">Another version, not a double: ${esc(r.others)}.</p>` : ''}
      ${again ? `<p class="note">Spotify can’t take out just one of these. Stub removes both, then puts one back at #${copies.find(c => !S.leaves.has(c.id)).at}. Its date added becomes today.</p>` : ''}</div>
    <ul class="tickets" aria-label="Copies of ${esc(r.title)}">${copies.map(c => ticket(r, c)).join('')}</ul>
    <div class="d-foot">${kept ? '<button type="button" class="link" data-act="unkeep">Undo</button>'
      : `<button type="button" class="link" data-act="keepall">Keep them all</button>${free.length > 2 ? `<button type="button" class="link" data-act="only">Keep only one…</button>` : ''}`}</div>
  </article>`
}

/* ---------- browse ---------- */
function shelvesHtml(list) {
  const total = list.reduce((n, s) => n + s.groups.length, 0)
  const scope = PLAYLISTS.filter(p => p.scope !== 'skip')
  const filtered = S.match.size < 3 || S.copies > 2
  return `<div class="seg" role="group" aria-label="Where to look">
      <button type="button" data-act="mode" data-v="across" class="${S.mode === 'across' ? 'on' : ''}" aria-pressed="${S.mode === 'across'}">Across playlists</button>
      <button type="button" data-act="mode" data-v="inside" class="${S.mode === 'inside' ? 'on' : ''}" aria-pressed="${S.mode === 'inside'}">Inside one playlist</button></div>
    <div class="tools"><button type="button" class="pill" data-act="scope"><span class="ell">Looking in ${plural(scope.length, 'playlist')}</span>${svg(I.down, 18)}</button>
      <button type="button" class="pill ${filtered ? 'on' : ''}" data-act="filters" aria-label="Filters">${svg(I.sliders, 20)}</button></div>
    ${total ? `<p class="lede">${S.mode === 'across' ? `<span class="num">${total}</span> tracks sit in more than one playlist. Open a group to choose where they stay.` : `<span class="num">${total}</span> tracks repeat inside their own playlist.`} From the sync 12 minutes ago.</p>
    <ul class="sets">${list.map(s => { const done = s.groups.filter(decided).length
      return `<li><button type="button" class="set ${S.shelf === s.key ? 'on' : ''}" data-act="open" data-v="${s.key}">
        <span class="set-names">${s.set.map(band).join('')}</span><span class="set-n num">${s.groups.length}<small>${s.groups.length === 1 ? 'track' : 'tracks'}</small></span>
        ${done ? `<span class="set-sub">${done === s.groups.length ? 'All decided' : `${done} decided, ${s.groups.length - done} to go`}</span>` : ''}</button></li>` }).join('')}</ul>`
    : `<div class="empty"><h1>No doubles here</h1><p>${filtered ? 'Your filters hide some matches. Reset them to see everything.' : 'Every track sits in one place, or you chose to keep its copies. Look in more playlists to compare further.'}</p><button type="button" class="cta" data-act="${filtered ? 'resetfilters' : 'scope'}">${filtered ? 'Reset filters' : 'Choose playlists'}</button></div>`}
    ${S.runs.length ? `<button type="button" class="link" style="margin-left:-12px;margin-top:12px" data-act="history">Past removals</button>` : ''}`
}
function ruleFor(s) {
  const sure = s.groups.filter(g => g.r.match !== 'alike'), alike = s.groups.length - sure.length
  const clean = s.set.filter(p => P[p].scope === 'clean' && !P[p].readOnly)
  if (!sure.length || !clean.length) return ''
  const only = p => sure.every(g => g.copies.every(c => c.p === p ? !S.leaves.has(c.id) : S.leaves.has(c.id) || !editable(c)) && !S.kept.has(g.r.id)) && sure.some(g => g.copies.some(c => S.leaves.has(c.id)))
  const side = first => sure.every(g => !S.kept.has(g.r.id) && g.copies.every(c => S.leaves.has(c.id) === (c !== (first ? oldest : newest)(g))))
  const buttons = S.mode === 'across'
    ? s.set.filter(p => !P[p].readOnly).map(p => `<button type="button" class="choice ${only(p) ? 'on' : ''}" style="${hue(p)}" aria-pressed="${only(p)}" data-act="rule" data-v="${p}"><i></i><span class="ell">${esc(P[p].name)}</span></button>`).join('')
    : `<button type="button" class="choice plain ${side(true) ? 'on' : ''}" data-act="rule" data-v="first" aria-pressed="${side(true)}">The first added</button><button type="button" class="choice plain ${side(false) ? 'on' : ''}" data-act="rule" data-v="last" aria-pressed="${side(false)}">The last added</button>`
  return `<section class="rule"><b>${S.mode === 'across' ? `Keep ${sure.length === 1 ? 'it' : `all ${sure.length}`} only in` : `For ${sure.length === 1 ? 'the sure one' : `the ${sure.length} sure ones`}, keep`}</b>
    <div class="choices">${buttons}<button type="button" class="choice plain" data-act="ruleall">${S.mode === 'across' ? 'Every playlist' : 'Both copies'}</button></div>
    <p style="margin-top:10px">You can still change any track below.${alike ? ` ${alike === 1 ? 'One track that only looks' : `${alike} tracks that only look`} alike ${alike === 1 ? 'is' : 'are'} left for you to decide.` : ''}</p></section>`
}
function shelfHtml(s) {
  if (!s) return ''
  return `<div class="shelf-head"><button type="button" class="back" data-act="close">${svg(I.back, 22)}All doubles</button>
      <h1>${S.mode === 'across' ? s.set.map(p => esc(P[p].name)).join(' and ').replace(/ and (?=.* and )/g, ', ') : `Repeated in ${esc(P[s.set[0]].name)}`}</h1>
      <p class="muted">${plural(s.groups.length, 'track')} ${S.mode === 'across' ? `in ${s.set.length === 2 ? 'both' : `all ${s.set.length}`}` : 'more than once'}. Tap Stays to take a copy out.</p>
      <div class="keys"><span><kbd>↑</kbd> <kbd>↓</kbd> move</span><span><kbd>1</kbd> to <kbd>9</kbd> stays or leaves</span><span><kbd>A</kbd> keep them all</span></div></div>
    ${ruleFor(s)}${s.groups.map(double).join('')}`
}
function dockHtml() {
  const items = plan(), places = new Set(items.map(i => i.c.p)).size
  return `<div class="dock ${items.length ? 'show' : ''}"><span class="pile num" aria-hidden="true">${items.length}</span><p>${items.length === 1 ? 'copy leaves' : 'copies leave'} ${plural(places, 'playlist')}</p><button type="button" class="cta" data-act="review">Review</button></div>`
}
const wide = matchMedia('(min-width: 1000px)')
function render(keep = true) {
  if (S.view !== 'browse') return ({ review, running, report })[S.view]()
  const list = shelves()
  if (!list.some(s => s.key === S.shelf)) S.shelf = null
  const shown = S.shelf ? list.find(s => s.key === S.shelf) : wide.matches ? list[0] : null
  if (wide.matches && shown) S.shelf = shown.key
  const tops = keep ? [$('.shelves')?.scrollTop, $('.shelf')?.scrollTop] : [0, 0]
  main.innerHTML = `<div class="panes ${shown ? 'open' : ''}"><section class="pane shelves" aria-label="Doubles">${shelvesHtml(list)}</section><section class="pane shelf" aria-label="Tracks">${shelfHtml(shown)}</section></div>${dockHtml()}`
  $('.shelves').scrollTop = tops[0] || 0; $('.shelf').scrollTop = tops[1] || 0
}
// Repaint one track in place so its stub can animate, then everything that counts.
function repaint(r) {
  const el = $(`.double[data-r="${r.id}"]`), g = { r, copies: visible(r) }
  for (const c of g.copies) {
    const t = $(`[data-copy="${c.id}"]`, el), s = ticketState(r, c), b = $('.t-stub', t)
    t.classList.toggle('leaves', s.cls === 'leaves'); b.disabled = Boolean(s.off); b.title = s.title || ''
    b.setAttribute('aria-pressed', s.cls === 'leaves'); b.setAttribute('aria-label', `${P[c.p].name}, position ${c.at}: ${s.text}`); b.innerHTML = `${svg(s.icon, 16)}<span>${s.text}</span>`
  }
  const fresh = document.createElement('div'); fresh.innerHTML = double(g)
  el.firstElementChild.replaceWith(fresh.firstElementChild.firstElementChild)
  const list = shelves(), s = list.find(x => x.key === S.shelf), side = $('.shelves'), top = side.scrollTop
  side.innerHTML = shelvesHtml(list); side.scrollTop = top
  const rule = $('.rule'); if (rule && s) rule.outerHTML = ruleFor(s)
  $('.dock').outerHTML = dockHtml()
}

/* ---------- review, run, report ---------- */
function review() {
  const items = plan(), by = Map.groupBy(items, i => i.c.p)
  if (!items.length) { S.view = 'browse'; return render(false) }
  const again = items.filter(i => readd(i.r, i.c))
  const still = PLAYLISTS.filter(p => p.scope !== 'skip' && !by.has(p.id))
  const open = new Set([...document.querySelectorAll('.claim[open]')].map(e => e.dataset.p)), top = $('.review')?.scrollTop || 0
  main.innerHTML = `<div class="review"><div><button type="button" class="back" style="display:inline-flex" data-act="browse">${svg(I.back, 22)}Back to doubles</button>
    <h1>${plural(items.length, 'copy', 'copies')} will leave ${plural(by.size, 'playlist')}</h1><p>Nothing has changed on Spotify yet. Open a playlist to check its list.</p>
    <h2>These playlists change</h2><div class="claims">${[...by].sort((a, b) => b[1].length - a[1].length).map(([p, list]) => `<details class="claim" style="${hue(p)}" data-p="${p}" ${open.has(p) ? 'open' : ''}><summary><span class="ell"><span class="claim-name">${esc(P[p].name)}</span><br><span class="claim-sub">${P[p].total} tracks, then <span class="num">${P[p].total - list.length}</span></span></span><span class="claim-n num">−${list.length}</span>${svg(I.down, 20)}</summary>
      <ul>${list.map(({ r, c }) => { const stay = [...new Set(visible(r).filter(o => !S.leaves.has(o.id)).map(o => o.p === p ? `#${o.at} here` : P[o.p].name))]
        return `<li><div><b class="ell" style="display:block">${esc(r.title)}</b><p class="ell">${esc(r.artist)} · #${c.at} · stays in ${esc(stay.join(', '))}</p></div><button type="button" class="btn" data-act="putback" data-v="${c.id}" aria-label="Keep ${esc(r.title)} in ${esc(P[p].name)}">Keep</button></li>` }).join('')}</ul></details>`).join('')}</div>
    ${still.length ? `<h2>These stay as they are</h2><ul class="ledger">${still.map(p => `<li style="${hue(p.id)}"><b class="ell"><span class="swatch"></span>${esc(p.name)}</b><span class="state">${p.readOnly ? 'Read-only' : p.scope === 'protect' ? 'Protected' : 'Nothing leaves'}</span></li>`).join('')}</ul>` : ''}
    ${again.length ? `<p class="info">${again.length === 1 ? 'One track is' : `${again.length} tracks are`} in the same playlist twice as the very same Spotify track. Stub removes both copies and puts one back in its place, so its date added becomes today.</p>` : ''}
    <p style="margin-top:18px">Before writing, Stub reads these playlists again. A copy leaves only if the one you keep is still there. You can put copies back afterwards, with a new date added.</p>
    <button type="button" class="cta" data-act="run">Remove ${plural(items.length, 'copy', 'copies')} on Spotify</button><button type="button" class="cta ghost" data-act="browse">Not now</button></div></div>`
  $('.review').scrollTop = top
}
let timer
function run() {
  const items = plan(), by = Map.groupBy(items, i => i.c.p)
  S.run = { places: [...by].map(([p, list]) => ({ p, list, state: 'wait' })), removed: [], skipped: [], again: items.filter(i => readd(i.r, i.c)).length }
  S.view = 'running'; render()
  let i = 0
  const step = () => {
    const now = S.run.places[i]
    if (!now) { S.runs.unshift(S.run); S.leaves.clear(); S.view = 'report'; return render() }
    if (now.state === 'wait') { now.state = 'busy'; render(); timer = setTimeout(step, 750); return }
    for (const it of now.list) (it.r.gone ? S.run.skipped : S.run.removed).push(it)
    now.state = 'done'; i++; render(); timer = setTimeout(step, 250)
  }
  for (const it of items) it.keeps = visible(it.r).find(o => !S.leaves.has(o.id))?.p
  timer = setTimeout(step, 500)
}
function running() {
  main.innerHTML = `<div class="review"><div style="padding-top:20px"><h1>Removing copies on Spotify</h1><p>You can leave this page: Stub finishes the job, and a playlist is never left halfway.</p>
    <ul class="ledger" style="margin-top:20px">${S.run.places.map(x => `<li style="${hue(x.p)}"><b class="ell"><span class="swatch"></span>${esc(P[x.p].name)}</b><span class="state">${{ wait: 'Waiting', busy: `Removing ${x.list.length}…`, done: 'Done' }[x.state]}</span></li>`).join('')}</ul></div></div>`
}
function report() {
  const { removed, skipped, again, back } = S.run
  for (const { r, c } of removed) if (!back) r.copies = r.copies.filter(o => o.id !== c.id)
  main.innerHTML = `<div class="review"><div style="padding-top:20px"><h1>${back ? 'Copies are back' : `${plural(removed.length, 'copy', 'copies')} removed`}</h1><p>${back ? `${plural(removed.length, 'copy is', 'copies are')} in ${removed.length === 1 ? 'its' : 'their'} playlists again, dated today.` : 'Spotify is up to date, and every removal is in the log.'}</p>
    <div class="tally"><div><b class="num">${back ? 0 : removed.length}</b><span>Removed</span></div><div><b class="num">${skipped.length}</b><span>Skipped</span></div><div><b class="num">${again}</b><span>Re-added</span></div></div>
    ${skipped.length ? `<h2>Skipped, nothing lost</h2><ul class="ledger">${skipped.map(({ r, c, keeps }) => `<li><div><b class="ell" style="display:block">${esc(r.title)}</b><p>It is no longer in ${esc(P[keeps].name)}, where you wanted to keep it. The copy in ${esc(P[c.p].name)} was left alone.</p></div></li>`).join('')}</ul>` : ''}
    <button type="button" class="cta" data-act="finish">Back to doubles</button>${back || !removed.length ? '' : `<button type="button" class="cta ghost" data-act="restore">Put the ${removed.length === 1 ? 'copy' : `${removed.length} copies`} back</button>`}</div></div>`
}

/* ---------- sheets ---------- */
function openSheet(html) { sheetBody.innerHTML = html; if (!sheet.open) sheet.showModal(); const h = $('h1', sheetBody); h.tabIndex = -1; h.focus() }
const scopeRow = p => `<li><div class="who" style="${hue(p.id)}">${p.hue == null ? '' : '<span class="swatch"></span>'}<b class="ell">${esc(p.name)}</b><span class="muted">${p.readOnly ? `${esc(p.owner)}, read-only` : `<span class="num">${p.total}</span> tracks`}</span></div>
  <div class="seg" role="group" aria-label="${esc(p.name)}">${[['skip', 'Skip'], ['protect', 'Protect'], ['clean', 'Can change']].map(([v, l]) => `<button type="button" data-act="setscope" data-p="${p.id}" data-v="${v}" class="${p.scope === v ? 'on' : ''}" aria-pressed="${p.scope === v}" ${p.readOnly && v === 'clean' ? 'disabled' : ''}>${l}</button>`).join('')}</div></li>`
function scopeSheet() {
  const top = sheetBody.scrollTop
  const part = (label, f) => `<h2>${label}</h2><ul class="scope">${PLAYLISTS.filter(f).map(scopeRow).join('')}</ul>`
  openSheet(`<h1>Where to look</h1><p>Protected playlists are compared too, but nothing ever leaves them.</p>${part('Targets', p => p.role === 'target')}${part('Inboxes', p => p.role === 'inbox')}${part('Archive', p => p.role === 'archive')}
    <div class="sheet-foot"><button type="button" class="cta" data-act="closesheet">Show ${plural(groups().length, 'track')}</button></div>`)
  sheetBody.scrollTop = top
}
function filterSheet() {
  openSheet(`<h1>Filters</h1><h2>How they match</h2><div class="choices" style="margin-top:0">${Object.entries(MATCH).map(([v, l]) => `<button type="button" class="choice plain ${S.match.has(v) ? 'on' : ''}" aria-pressed="${S.match.has(v)}" data-act="match" data-v="${v}">${l}</button>`).join('')}</div>
    <h2>Copies</h2><div class="seg">${[[2, 'Two or more'], [3, 'Three or more']].map(([v, l]) => `<button type="button" class="${S.copies === v ? 'on' : ''}" aria-pressed="${S.copies === v}" data-act="copies" data-v="${v}">${l}</button>`).join('')}</div>
    <div class="sheet-foot" style="margin-top:24px"><button type="button" class="cta" data-act="closesheet">Show ${plural(groups().length, 'track')}</button><button type="button" class="cta ghost" data-act="resetfilters">Reset</button></div>`)
}
const onlySheet = r => openSheet(`<h1>Keep “${esc(r.title)}” only in</h1><p>The other copies leave.</p><div class="choices" style="margin-bottom:24px">${visible(r).filter(owned).map(c => `<button type="button" class="choice" style="${hue(c.p)}" data-act="onlyin" data-r="${r.id}" data-v="${c.id}"><i></i>${esc(P[c.p].name)}</button>`).join('')}</div>`)
const historySheet = () => openSheet(`<h1>Past removals</h1><ul class="ledger" style="margin:14px 0 24px">${S.runs.map((x, i) => `<li><div><b>${x.back ? 'Put back' : `${plural(x.removed.length, 'copy', 'copies')} removed`}</b><p>Today, from ${x.places.map(y => esc(P[y.p].name)).join(', ')}</p></div>${x.back || !x.removed.length ? '' : `<button type="button" class="btn" data-act="restoreold" data-v="${i}">Put back</button>`}</li>`).join('')}</ul>`)

let toastTimer, undo
function toast(text, back) {
  undo = back; clearTimeout(toastTimer)
  toastEl.innerHTML = `<span style="padding-right:${back ? 0 : 10}px">${esc(text)}</span>${back ? '<button type="button" data-act="undo">Undo</button>' : ''}`
  toastEl.classList.add('show'); toastTimer = setTimeout(() => toastEl.classList.remove('show'), 5200)
}
function batch(text, fn) {
  const before = [new Set(S.leaves), new Set(S.kept)]
  fn(); render()
  toast(text, () => { [S.leaves, S.kept] = before; render() })
}
const keepOnly = (r, id) => { S.kept.delete(r.id); for (const c of visible(r)) if (c.id === id || !editable(c)) S.leaves.delete(c.id); else S.leaves.add(c.id) }
const keepAll = r => { S.kept.add(r.id); r.copies.forEach(c => S.leaves.delete(c.id)) }
function restore(x) { for (const { r, c } of x.removed) if (!r.copies.some(o => o.id === c.id)) r.copies.push({ ...c, added: 'today' }); x.back = true }

/* ---------- actions ---------- */
const act = {
  mode: v => { S.mode = v; S.shelf = null; render(false) }, open: v => { S.shelf = v; render(); $('.shelf').scrollTop = 0 }, close: () => { S.shelf = null; render() },
  scope: scopeSheet, filters: filterSheet, history: historySheet, closesheet: () => sheet.close(),
  setscope: (v, el) => { const p = P[el.dataset.p]; p.scope = v; if (v !== 'clean') RECORDINGS.forEach(r => r.copies.forEach(c => c.p === p.id && S.leaves.delete(c.id))); scopeSheet() },
  match: v => { S.match.has(v) ? S.match.delete(v) : S.match.add(v); filterSheet() }, copies: v => { S.copies = Number(v); filterSheet() },
  resetfilters: () => { S.match = new Set(Object.keys(MATCH)); S.copies = 2; sheet.open ? filterSheet() : render() },
  tear: (v, el, r) => { const id = el.closest('.ticket').dataset.copy; S.leaves.has(id) ? S.leaves.delete(id) : S.leaves.add(id); repaint(r) },
  listen: (v, el) => { const id = el.closest('.ticket').dataset.copy; S.playing = S.playing === id ? null : id; document.querySelectorAll('.listen').forEach(b => { const on = b.closest('.ticket').dataset.copy === S.playing; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on) }) },
  keepall: (v, el, r) => batch('Stub won’t ask about this one again', () => keepAll(r)), unkeep: (v, el, r) => { S.kept.delete(r.id); render() },
  only: (v, el, r) => onlySheet(r), onlyin: (v, el) => { keepOnly(RECORDINGS[el.dataset.r], v); sheet.close(); render() },
  rule: v => { const s = shelves().find(x => x.key === S.shelf), sure = s.groups.filter(g => g.r.match !== 'alike')
    batch(`${plural(sure.length, 'track')} decided`, () => sure.forEach(g => keepOnly(g.r, (S.mode === 'across' ? g.copies.find(c => c.p === v) : v === 'first' ? oldest(g) : newest(g)).id))) },
  ruleall: () => { const sure = shelves().find(x => x.key === S.shelf).groups.filter(g => g.r.match !== 'alike'); batch(`${plural(sure.length, 'track')} kept as they are`, () => sure.forEach(g => keepAll(g.r))) },
  review: () => { S.view = 'review'; render() }, browse: () => { S.view = 'browse'; render(false) }, putback: v => { S.leaves.delete(v); render() },
  run, finish: () => { S.view = 'browse'; S.shelf = null; render(false) }, restore: () => { restore(S.run); render() }, restoreold: v => { restore(S.runs[v]); sheet.close(); render(); toast('Copies are back in their playlists') },
  undo: () => { undo?.(); toastEl.classList.remove('show') },
}
document.addEventListener('click', e => {
  if (e.target.closest('[data-dead]')) return e.preventDefault()
  if (e.target === sheet || e.target.closest('.sheet-handle')) return sheet.close()
  const el = e.target.closest('[data-act]'); if (!el || el.disabled) return
  const card = el.closest('.double'); act[el.dataset.act](el.dataset.v, el, card && RECORDINGS[card.dataset.r])
})
sheet.addEventListener('close', () => { if (S.view === 'browse') render() })
document.addEventListener('keydown', e => {
  if (sheet.open || S.view !== 'browse' || e.metaKey || e.ctrlKey || e.altKey) return
  const cards = [...document.querySelectorAll('.double')], now = cards.indexOf(document.activeElement?.closest?.('.double'))
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { const next = cards[Math.max(0, Math.min(cards.length - 1, now + (e.key === 'ArrowDown' ? 1 : -1)))]; if (next) { e.preventDefault(); next.focus({ preventScroll: true }); next.scrollIntoView({ block: 'nearest' }) } return }
  if (now < 0) return
  const r = RECORDINGS[cards[now].dataset.r]
  if (/^[1-9]$/.test(e.key)) cards[now].querySelectorAll('.t-stub')[e.key - 1]?.click()
  if (e.key.toLowerCase() === 'a') { act.keepall(null, null, r); $(`.double[data-r="${r.id}"]`)?.focus({ preventScroll: true }) }
})
wide.addEventListener('change', () => render())
$('#logo').innerHTML = '<svg width="18" height="29" viewBox="154 94 204 324" aria-hidden="true"><defs><clipPath id="m"><path d="M174 96h48a34 34 0 0 0 68 0h48a18 18 0 0 1 18 18v284a18 18 0 0 1-18 18H174a18 18 0 0 1-18-18V114a18 18 0 0 1 18-18z"/></clipPath></defs><g clip-path="url(#m)"><path d="M150 90h220v340H150z" fill="#121212"/><g transform="rotate(-24 256 290)"><path d="M40 242h432v24H40z" fill="#FF5A1F"/><path d="M40 266h432v24H40z" fill="#2B47FF"/><path d="M40 290h432v24H40z" fill="#B9E22E"/><path d="M40 314h432v24H40z" fill="#D02A77"/></g></g></svg>'
render()
