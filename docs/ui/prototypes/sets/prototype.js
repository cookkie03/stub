// Sets prototype (issue #15): plain JS, in-memory state, nothing is saved and nothing is sent.
const $ = (s, el = document) => el.querySelector(s)
const main = $('#main'), sheet = $('#sheet'), sheetBody = $('#sheet-body'), toastEl = $('#toast')
const PL = Object.fromEntries(PLAYLISTS.map(p => [p.id, p]))
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c])
const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`
const time = ms => `${Math.floor(ms / 60000)}:${String(Math.round(ms / 1000) % 60).padStart(2, '0')}`
const long = ms => { const m = Math.round(ms / 60000); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min` }
const hue = p => `--hue:${HUES[PL[p].hue][0]};--ink:${HUES[PL[p].hue][1]}`
const svg = (d, size = 20) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`
const I = { next: '<path d="M10 7l5 5-5 5"/>', back: '<path d="M14 7l-5 5 5 5"/>', ear: '<path d="M4 15v-3a8 8 0 0 1 16 0v3"/><rect x="3.5" y="14" width="4" height="6" rx="1.5"/><rect x="16.5" y="14" width="4" height="6" rx="1.5"/>', grip: '<path d="M5 9h14M5 15h14"/>' }
const camelot = t => `${t.num}${t.mode}`

const brief = () => ({ from: new Set(['bus', 'disco']), words: '', shape: 'night', joins: 'smooth', minutes: 90, bpm: [90, 140], perArtist: 2, only: false, outArtists: new Set(), out: new Set() })
const S = { view: 'brief', b: brief(), versions: [], cur: 0, name: 'Friday, slowly', isPublic: false, made: null, okJoins: new Set() }
const V = () => S.versions[S.cur]
const tracks = v => v.order.map(id => TRACKS[id])
const joinsOf = v => tracks(v).slice(1).map((t, i) => ({ i, a: TRACKS[v.order[i]], t, ...join(TRACKS[v.order[i]], t, v.b.joins) }))
const okKey = j => `${j.a.id}-${j.t.id}`
const roughOf = v => joinsOf(v).filter(j => j.rough && !S.okJoins.has(okKey(j)))
const total = v => tracks(v).reduce((n, t) => n + t.ms, 0)
const same = (a, b) => JSON.stringify({ ...a, words: a.words.trim(), from: [...a.from].sort(), out: [...a.out].sort(), outArtists: [...a.outArtists].sort() }) === JSON.stringify({ ...b, words: b.words.trim(), from: [...b.from].sort(), out: [...b.out].sort(), outArtists: [...b.outArtists].sort() })
const copy = b => ({ ...b, from: new Set(b.from), bpm: [...b.bpm], outArtists: new Set(b.outArtists), out: new Set(b.out) })

function art(t) {
  const inks = [['#3E4A45', '#C9BFA6', '#8C5B4A'], ['#5B4B5E', '#D8CDBB', '#7D8B8A'], ['#2F3E4D', '#B9A38A', '#DAD3C4'], ['#6A5A3F', '#E2D9C6', '#3B3A36'], ['#7A4F45', '#D9C7B0', '#40484A']][t.id % 5], k = t.id * 37 % 40
  const shape = [`<circle cx="${30 + k}" cy="52" r="30" fill="${inks[1]}"/><path d="M0 ${60 + k / 3}h100v50H0z" fill="${inks[2]}"/>`, `<path d="M0 100L${30 + k} 18l${60 - k / 2} 82z" fill="${inks[1]}"/><circle cx="76" cy="26" r="10" fill="${inks[2]}"/>`, `<path d="M${12 + k / 2} 0h22v100h-22z" fill="${inks[1]}"/><path d="M0 ${30 + k / 2}h100v14H0z" fill="${inks[2]}"/>`][t.id % 3]
  return `<span class="art" aria-hidden="true"><svg viewBox="0 0 100 100"><path d="M0 0h100v100H0z" fill="${inks[0]}"/>${shape}</svg></span>`
}
const slivers = t => [t.home, t.also].filter(Boolean).map(p => `<i class="sl" style="${hue(p)}" title="${PL[p].name}"></i>`).join('')

/* ---------- the brief ---------- */
function curveSvg(shape) {
  if (!SHAPES[shape].at) return '<svg viewBox="0 0 100 40" preserveAspectRatio="none" aria-hidden="true"><path d="M2 20h96" fill="none" stroke="currentColor" stroke-width="2.5" stroke-dasharray="3 6" vector-effect="non-scaling-stroke"/></svg>'
  const p = Array.from({ length: 25 }, (_, i) => `${2 + i * 4},${(36 - target(shape, i / 24) * 32).toFixed(1)}`)
  return `<svg viewBox="0 0 100 40" preserveAspectRatio="none" aria-hidden="true"><polyline points="${p.join(' ')}" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg>`
}
function limits(b) {
  const l = []
  if (b.bpm[0] !== 90 || b.bpm[1] !== 140) l.push(`${b.bpm[0]}–${b.bpm[1]} BPM`)
  if (b.only) l.push('only these playlists')
  if (b.outArtists.size + b.out.size) l.push(`${b.outArtists.size + b.out.size} left out`)
  return l.join(', ') || `Max ${b.perArtist} per artist`
}
function briefHtml() {
  const b = S.b
  return `<div class="brief"><h1>What should this set do?</h1>
    <h2>Sounds like <span class="muted">${b.from.size ? '' : 'the whole library'}</span></h2>
    <div class="choices" role="group" aria-label="Playlists to start from">${PLAYLISTS.map(p => `<button type="button" class="choice ${b.from.has(p.id) ? 'on' : ''}" style="${hue(p.id)}" data-act="from" data-v="${p.id}" aria-pressed="${b.from.has(p.id)}"><i></i><span class="ell">${p.name}</span></button>`).join('')}</div>
    <textarea class="field" id="words" rows="2" aria-label="In your own words, optional" placeholder="Or say it: dreamy deep house, late">${esc(b.words)}</textarea>
    <h2>Shape</h2>
    <div class="shapes" role="group" aria-label="Shape">${Object.entries(SHAPES).map(([k, s]) => `<button type="button" class="shape ${b.shape === k ? 'on' : ''}" data-act="shape" data-v="${k}" aria-pressed="${b.shape === k}">${curveSvg(k)}<span>${s.name}</span></button>`).join('')}</div>
    <p class="hint">${SHAPES[b.shape].text}</p>
    <h2>Joins</h2>
    <div class="seg" role="group" aria-label="Joins">${Object.entries(JOINS).map(([k, j]) => `<button type="button" class="${b.joins === k ? 'on' : ''}" data-act="joins" data-v="${k}" aria-pressed="${b.joins === k}">${j.name}</button>`).join('')}</div>
    <p class="hint">${JOINS[b.joins].text}</p>
    <h2>Length</h2>
    <div class="seg" role="group" aria-label="Length">${[45, 60, 90, 120].map(m => `<button type="button" class="${b.minutes === m ? 'on' : ''}" data-act="minutes" data-v="${m}" aria-pressed="${b.minutes === m}">${m < 60 ? `${m} min` : `${m / 60} h`}</button>`).join('')}</div>
    <div class="rows"><button type="button" class="row" data-act="limits">Limits <span class="ell">${limits(b)}</span>${svg(I.next, 18)}</button></div>
    <div class="old"><h2>Earlier sets</h2><div class="spacer"></div>
      <button type="button" class="row" data-act="old"><div><b>Sunday kitchen</b><small>22 tracks · on Spotify · changed there since</small></div>${svg(I.next, 18)}</button>
      <button type="button" class="row" data-dead><div><b>Coast road</b><small>31 tracks · on Spotify</small></div>${svg(I.next, 18)}</button>
      <button type="button" class="row" data-dead><div><b>Untitled, 9 Dec</b><small>18 tracks · draft</small></div>${svg(I.next, 18)}</button></div></div>`
}

/* ---------- the run ---------- */
function graph(v) {
  const ts = tracks(v), n = ts.length, s = [...ts].sort((a, b) => a.level - b.level), rank = new Map(s.map((t, i) => [t.id, i / Math.max(1, n - 1)]))
  const bars = ts.map((t, i) => { const h = 6 + rank.get(t.id) * 88; return `<rect x="${(i + 0.12) * 100 / n}" width="${76 / n}" y="${100 - h}" height="${h}" class="${v.pins.has(t.id) ? 'pin' : ''}"/>` }).join('')
  const plan = SHAPES[v.b.shape].at ? `<polyline class="plan" points="${Array.from({ length: 41 }, (_, i) => `${i * 2.5},${94 - target(v.b.shape, i / 40) * 88}`).join(' ')}"/>` : ''
  return `<div class="graph"><svg viewBox="0 0 100 100" preserveAspectRatio="none" role="img" aria-label="Estimated intensity of the ${n} tracks, in order, against the shape you asked for">${bars}${plan}</svg></div>
    <p class="key"><span><i></i>Intensity, estimated</span>${plan ? '<span><i class="p"></i>The shape you asked for</span>' : ''}${v.pins.size ? '<span><i class="k"></i>Pinned</span>' : ''}</p>`
}
function why(j) {
  const w = JOINS[V().b.joins].w, top = [['tempo', w[0] * j.tempo], ['key', w[1] * j.clash], ['sound', w[2] * j.sound], ['mood', w[3] * j.mood], ['genre', w[4] * j.genre]].sort((a, b) => b[1] - a[1])[0][0]
  return { tempo: `Tempo jumps ${Math.round(j.a.bpm)} to ${Math.round(j.t.bpm)} BPM`, key: `Keys clash, ${camelot(j.a)} into ${camelot(j.t)}`, sound: 'They sound quite different', mood: j.t.level > j.a.level ? 'Intensity jumps up' : 'Intensity drops', genre: `${j.a.genre} into ${j.t.genre}` }[top]
}
function ticket(v, t, i, torn) {
  const pin = v.pins.has(t.id)
  return `<li class="tk ${pin ? 'pinned' : ''} ${torn ? 'torn' : ''}" data-t="${t.id}"><span class="n num">${i + 1}</span>${art(t)}
    <div class="who"><b class="ell">${t.title}</b><p><span class="ell">${esc(t.artist)}</span>${slivers(t)}</p></div>
    <span class="tags muted ell">${t.genre}, ${t.mood}</span><div class="fig num"><span>${Math.round(t.bpm)}</span><small>${camelot(t)}${t.sure ? '' : '?'}</small></div>
    <button type="button" class="open" data-act="track" data-v="${t.id}" aria-label="${i + 1}. ${t.title}, ${esc(t.artist)}, ${Math.round(t.bpm)} BPM, key ${camelot(t)}${pin ? ', pinned' : ''}"></button>
    <button type="button" class="grip" data-grip aria-label="Move ${t.title}. Use the arrow keys">${svg(I.grip)}</button></li>`
}
function runHtml() {
  const v = V()
  if (!v) return `<div class="run"><div class="empty"><h1>Your set appears here</h1><p>Every track comes from your analyzed library. Nothing reaches Spotify until you say so.</p></div></div>`
  const js = new Map(joinsOf(v).map(j => [j.i, j])), rough = roughOf(v)
  return `<div class="run"><button type="button" class="back" data-act="brief">${svg(I.back)}Change the brief</button>
    <div class="run-head"><h1>${plural(v.order.length, 'track')}, <span style="white-space:nowrap">${long(total(v))}</span></h1>
      <div class="versions" role="group" aria-label="Versions">${S.versions.map((_, i) => `<button type="button" class="num ${i === S.cur ? 'on' : ''}" data-act="version" data-v="${i}" aria-pressed="${i === S.cur}" aria-label="Version ${i + 1}">${i + 1}</button>`).join('')}</div>
      <p class="muted">${rough.length ? `${plural(rough.length, 'rough join')}, the rest hold together.` : 'Every join holds together.'}${S.versions.length > 1 ? ' <button type="button" class="link" data-act="compare">Compare versions</button>' : ''}</p></div>
    ${graph(v)}
    <ul class="strip">${tracks(v).map((t, i) => { const j = js.get(i), torn = j?.rough && !S.okJoins.has(okKey(j)); return ticket(v, t, i, torn) + (torn ? `<li class="gap-li"><button type="button" class="gap" data-act="join" data-v="${i}"><span>${why(j)}<small>Rough join between ${i + 1} and ${i + 2}</small></span><u>Fix</u></button></li>` : '') }).join('')}</ul></div>`
}
function dock() {
  if (S.view === 'brief') {
    const n = candidates(S.b).length, silent = TRACKS.filter(t => !t.heard).length, need = Math.round(S.b.minutes / 4.5)
    return `<p>${n < need ? `Only ${plural(n, 'track')} fit. ` : `${n} tracks fit. `}<span class="muted">${silent} not analyzed, left out.</span></p><button type="button" class="cta" data-act="build" ${n < 3 ? 'disabled' : ''}>${V() ? 'Build again' : 'Build the set'}</button>`
  }
  const v = V(), stale = !same(v.b, S.b)
  return `<p>${stale ? 'The brief has changed' : v.pins.size ? `${plural(v.pins.size, 'track')} pinned` : '<span class="muted">Pin what must stay</span>'}</p><button type="button" class="cta ghost" data-act="rebuild">${stale ? 'Build again' : v.pins.size ? 'Rebuild the rest' : 'Try another'}</button><button type="button" class="cta" data-act="create">Create…</button>`
}

/* ---------- create and report ---------- */
function createHtml() {
  const v = V(), rough = roughOf(v).length
  return `<div class="review"><div><button type="button" class="back" style="display:inline-flex" data-act="run">${svg(I.back)}Back to the set</button>
    <h1>Create a new playlist with ${plural(v.order.length, 'track')}</h1><p>${long(total(v))}. ${rough ? `${plural(rough, 'rough join')} left as ${rough === 1 ? 'it is' : 'they are'}. ` : ''}The playlists it draws from are not touched.</p>
    <label class="lab" for="name">Name</label><input class="field" id="name" maxlength="100" value="${esc(S.name)}">
    <label class="lab" for="desc">Description, optional</label><input class="field" id="desc" maxlength="300" placeholder="Shown on Spotify">
    <span class="lab" id="vis">Who sees it</span><div class="seg" role="group" aria-labelledby="vis"><button type="button" data-act="vis" data-v="" class="${S.isPublic ? '' : 'on'}" aria-pressed="${!S.isPublic}">Not on my profile</button><button type="button" data-act="vis" data-v="1" class="${S.isPublic ? 'on' : ''}" aria-pressed="${S.isPublic}">On my profile</button></div>
    <p class="info">Spotify has no way for Stub to switch on Mix. You do that in the Spotify app afterwards, in two taps.</p>
    <button type="button" class="cta" data-act="write">Create it on Spotify</button></div></div>`
}
function reportHtml() {
  const v = V()
  return `<div class="review"><div><h1>“${esc(S.name)}” is on Spotify</h1><p>Stub read it back: ${v.order.length} of ${v.order.length} tracks, in the right order.</p>
    <h2>To hear it mixed</h2><ol class="steps" style="padding:0;margin:0;list-style:none"><li><span>Open the playlist in the Spotify app. Mix needs Premium.</span></li><li><span>Tap <b>Mix</b>. Spotify adds its Auto transitions.</span></li><li><span>Leave <b>Smart Reorder</b> alone: it sorts by BPM and key, and replaces this order.</span></li></ol>
    <button type="button" class="cta" data-dead>Open in Spotify</button>
    <h2>After you have listened</h2><p>Tell Stub which joins worked. It is the only real test of the order.</p>
    <button type="button" class="cta ghost" data-act="rate">Rate the joins</button><button type="button" class="cta ghost" data-act="new">Start another set</button></div></div>`
}

/* ---------- render ---------- */
function render(keep = true) {
  const at = ['.shelves', '.shelf'].map(s => $(s)?.scrollTop || 0)
  if (S.view === 'create' || S.view === 'report') main.innerHTML = S.view === 'create' ? createHtml() : reportHtml()
  else {
    main.innerHTML = `<div class="panes ${S.view === 'run' ? 'open' : ''}"><section class="pane shelves" aria-label="Brief">${briefHtml()}</section><section class="pane shelf" aria-label="Set">${runHtml()}</section></div><div class="dock show">${dock()}</div>`
    if (keep) ['.shelves', '.shelf'].forEach((s, i) => { $(s).scrollTop = at[i] })
  }
}
function toast(text, undo) {
  toastEl.innerHTML = `<span>${esc(text)}</span>${undo ? '<button type="button">Undo</button>' : ''}`
  if (undo) $('button', toastEl).onclick = () => { undo(); toastEl.classList.remove('show'); render() }
  toastEl.classList.add('show'); clearTimeout(toast.t); toast.t = setTimeout(() => toastEl.classList.remove('show'), 5000)
}
const open = html => { sheetBody.innerHTML = html; if (!sheet.open) sheet.showModal(); sheetBody.scrollTop = 0; $('h1', sheetBody).tabIndex = -1; $('h1', sheetBody).focus() }
const close = () => sheet.close()

/* ---------- sheets ---------- */
const line = t => `${art(t)}<div style="min-width:0"><b class="ell" style="display:block">${t.title}</b><p class="muted ell">${esc(t.artist)}</p></div><span class="num">${Math.round(t.bpm)} · ${camelot(t)}</span>`
const listen = t => `<button type="button" class="listen ${S.playing === t.id ? 'on' : ''}" data-act="listen" data-v="${t.id}" aria-pressed="${S.playing === t.id}" aria-label="Listen to ${t.title}">${svg(I.ear)}</button>`
const said = (v, words) => words[v < 0.25 ? 0 : v < 0.65 ? 1 : 2]
function meters(j) {
  const pct = ((j.t.bpm / j.a.bpm - 1) * 100).toFixed(1)
  return `<ul class="meters"><li>Tempo<p>${j.half ? 'Fits at half or double time' : said(j.tempo, ['Easy to match', 'A noticeable shift', 'Too far to match'])}</p><span class="num">${pct > 0 ? '+' : ''}${pct}%</span></li>
    <li>Key<p>${j.a.sure && j.t.sure ? said(j.clash, ['They agree', 'Close, not neat', 'They clash']) : 'One of the keys is a guess'}</p><span class="num">${camelot(j.a)} → ${camelot(j.t)}</span></li>
    <li>Sound<p>${said(j.sound, ['Very alike', 'Related', 'Far apart'])}</p><span></span></li><li>Intensity<p>${Math.abs(j.t.level - j.a.level) < 0.12 ? 'Holds' : j.t.level > j.a.level ? 'Rises' : 'Falls'}</p><span></span></li></ul>`
}
function options(i, insert) { // best tracks to stand after i: between i and i+1, or in place of i+1
  const v = V(), used = new Set(v.order), a = TRACKS[v.order[i]], z = TRACKS[v.order[insert ? i + 1 : i + 2]]
  return candidates(v.b).filter(c => !used.has(c.t.id)).map(c => ({ t: c.t, v: (a ? join(a, c.t, v.b.joins).raw : 0) + (z ? join(c.t, z, v.b.joins).raw : 0) + c.off * 0.3 + (c.t.artist === a?.artist || c.t.artist === z?.artist ? 0.5 : 0) })).sort((x, y) => x.v - y.v).slice(0, 3).map(x => x.t)
}
const cands = (list, act, i) => list.map(t => `<button type="button" class="cand" data-act="${act}" data-v="${t.id}" data-i="${i}">${line(t)}</button>`).join('') || '<p class="muted">No other track fits this brief.</p>'
function joinSheet(i) {
  const j = joinsOf(V())[i]
  open(`<h1>From ${i + 1} to ${i + 2}</h1><div class="pair"><div>${line(j.a)}${listen(j.a)}</div><div>${line(j.t)}${listen(j.t)}</div></div>${meters(j)}
    <h2>Put one of these in between</h2>${cands(options(i, true), 'bridge', i)}<h2>Or replace ${j.t.title}</h2>${V().pins.has(j.t.id) ? '<p class="muted">It is pinned. Unpin it first.</p>' : cands(options(i, false), 'swap', i + 1)}
    <div class="sheet-foot"><button type="button" class="cta ghost" data-act="okjoin" data-v="${okKey(j)}">Keep it, I like the jump</button></div>`)
}
function trackSheet(id) {
  const v = V(), t = TRACKS[id], i = v.order.indexOf(id), pin = v.pins.has(id), js = joinsOf(v), near = PLAYLISTS.filter(p => v.b.from.has(p.id)).sort((a, b) => Math.hypot(a.x - t.x, a.y - t.y) - Math.hypot(b.x - t.x, b.y - t.y))[0]
  open(`<div class="sheet-top"><div><h1>${t.title}</h1><p class="muted">${esc(t.artist)} · ${time(t.ms)} · ${t.genre}, ${t.mood}</p></div>${listen(t)}</div>
    <p><b style="color:var(--text)">Why it is here.</b> ${near ? `It sounds close to ${near.name}` : 'It fits the brief'}, and its intensity suits place ${i + 1}.${t.sure ? '' : ' Its key is a weak guess, so key counts less here.'}</p>
    <div class="acts"><button type="button" class="choice plain ${pin ? 'on' : ''}" data-act="pin" data-v="${id}" aria-pressed="${pin}">${pin ? `Pinned at ${i + 1}` : `Pin at ${i + 1}`}</button><button type="button" class="choice plain" data-act="drop" data-v="${id}">Leave it out</button>
      <button type="button" class="choice plain" data-act="step" data-v="-1" data-i="${i}" ${i ? '' : 'disabled'}>Move up</button><button type="button" class="choice plain" data-act="step" data-v="1" data-i="${i}" ${i < v.order.length - 1 ? '' : 'disabled'}>Move down</button></div>
    ${js[i] ? `<h2>Into ${js[i].t.title}</h2>${meters(js[i])}` : ''}<h2>Swap it for</h2>${pin ? '<p class="muted">It is pinned. Unpin it first.</p>' : cands(options(i - 1, false), 'swap', i)}<div class="spacer"></div>`)
}
function limitsSheet() {
  const b = S.b
  open(`<h1>Limits</h1><p>Tracks outside these never enter the set.</p><h2>Tempo, BPM</h2><div class="bpm"><label>From<input class="field" id="lo" inputmode="numeric" value="${b.bpm[0]}"></label><label>To<input class="field" id="hi" inputmode="numeric" value="${b.bpm[1]}"></label></div>
    <h2>Tracks per artist, at most</h2><div class="seg" role="group" aria-label="Tracks per artist">${[1, 2, 3].map(n => `<button type="button" class="${b.perArtist === n ? 'on' : ''}" data-act="per" data-v="${n}" aria-pressed="${b.perArtist === n}">${n}</button>`).join('')}</div>
    <h2>Where tracks come from</h2><div class="seg" role="group" aria-label="Where tracks come from"><button type="button" class="${b.only ? '' : 'on'}" data-act="only" data-v="" aria-pressed="${!b.only}">Whole library</button><button type="button" class="${b.only ? 'on' : ''}" data-act="only" data-v="1" aria-pressed="${b.only}">Only those playlists</button></div>
    <h2>Never use these artists</h2><div class="choices">${ARTISTS.slice(0, 8).map(a => `<button type="button" class="choice plain ${b.outArtists.has(a) ? 'on' : ''}" data-act="artist" data-v="${esc(a)}" aria-pressed="${b.outArtists.has(a)}">${esc(a)}</button>`).join('')}</div>
    <div class="sheet-foot"><button type="button" class="cta" data-act="done">Done</button></div>`)
}
function compareSheet() {
  const rows = [['Tracks', v => v.order.length], ['Length', v => long(total(v))], ['Rough joins', v => joinsOf(v).filter(j => j.rough).length], ['Biggest tempo jump', v => `${Math.max(...joinsOf(v).map(j => Math.abs(j.t.bpm / j.a.bpm - 1) * 100)).toFixed(0)}%`], ['Key clashes', v => joinsOf(v).filter(j => j.clash === 1).length], ['Artists', v => new Set(tracks(v).map(t => t.artist)).size], ['Shared with this one', v => v.order.filter(id => V().order.includes(id)).length]]
  const from = Math.max(0, Math.min(S.cur - 1, S.versions.length - 3)), list = S.versions.slice(from, from + 3)
  open(`<h1>Compare versions</h1><p>Numbers describe the order. They don’t say which one sounds better.</p><table class="versus"><thead><tr><th scope="col">Version</th>${list.map((v, i) => `<th scope="col">${from + i + 1}${v === V() ? ', open' : ''}</th>`).join('')}</tr></thead><tbody>
    <tr><th scope="row">Brief</th>${list.map(v => `<th scope="col" style="text-align:right;color:var(--text)">${SHAPES[v.b.shape].name}, ${JOINS[v.b.joins].name.toLowerCase()}</th>`).join('')}</tr>${rows.map(([n, f]) => `<tr><th scope="row">${n}</th>${list.map(v => `<td class="num">${f(v)}</td>`).join('')}</tr>`).join('')}</tbody></table>
    <div class="acts" style="grid-auto-flow:column;grid-template-columns:none;grid-auto-columns:1fr">${list.map((v, i) => `<button type="button" class="choice plain ${v === V() ? 'on' : ''}" data-act="version" data-v="${from + i}">Open ${from + i + 1}</button>`).join('')}</div>`)
}
function rateSheet(i = 0) {
  const all = joinsOf(V()), j = all[Math.round(i * (all.length - 1) / 4)]
  if (!j || i > 4) { close(); return toast('Thanks. Five joins rated') }
  open(`<h1>Did this join work?</h1><p>${i + 1} of 5, picked across the set. Listen in Spotify, then answer.</p><div class="pair"><div>${line(j.a)}</div><div>${line(j.t)}</div></div>
    <div class="acts"><button type="button" class="choice plain" data-act="rated" data-v="${i}">Yes</button><button type="button" class="choice plain" data-act="rated" data-v="${i}">No</button></div><button type="button" class="cta ghost" data-act="rated" data-v="${i}">Skip</button><div class="spacer"></div>`)
}
function oldSheet() {
  open(`<h1>“Sunday kitchen” changed on Spotify</h1><p>Since Stub created it, someone edited the playlist there.</p><ul class="ledger"><li><div><b>2 tracks added</b><p>At the end</p></div></li><li><div><b>1 track removed</b><p>It was number 9</p></div></li><li><div><b>The rest</b><p>Same order as before</p></div></li></ul>
    <button type="button" class="cta" data-act="theirs">Bring those changes into the set</button><button type="button" class="cta ghost" data-act="theirs">Leave it, make a new playlist instead</button><p class="muted" style="text-align:center">Stub never overwrites an edited playlist.</p>`)
}

/* ---------- actions ---------- */
function addVersion(pins) {
  const b = copy(S.b)
  S.versions.push({ b, pins: new Map(pins), order: build(b, pins, S.versions.length + 1) }); S.cur = S.versions.length - 1
}
const snap = () => { const v = V(), o = [...v.order], p = new Map(v.pins); return () => { v.order = o; v.pins = p } }
const repin = v => { for (const id of v.pins.keys()) v.pins.set(id, v.order.indexOf(id)) }
function move(from, to) {
  const v = V(), id = v.order[from]
  if (to < 0 || to >= v.order.length || to === from) return
  v.order.splice(from, 1); v.order.splice(to, 0, id); v.pins.set(id, to); repin(v)
}
const act = {
  listen: (v, el) => { S.playing = S.playing === +v ? null : +v; sheetBody.querySelectorAll('.listen').forEach(b => { const on = +b.dataset.v === S.playing; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on) }) },
  from: v => { S.b.from.has(v) ? S.b.from.delete(v) : S.b.from.add(v) }, shape: v => { S.b.shape = v }, joins: v => { S.b.joins = v }, minutes: v => { S.b.minutes = +v }, limits: () => limitsSheet(),
  per: v => { S.b.perArtist = +v; limitsSheet() }, only: v => { S.b.only = !!v; limitsSheet() }, artist: v => { S.b.outArtists.has(v) ? S.b.outArtists.delete(v) : S.b.outArtists.add(v); limitsSheet() }, done: () => close(),
  build: () => { addVersion(V() ? V().pins : new Map()); S.view = 'run'; $('.shelf').scrollTop = 0 }, rebuild: () => { addVersion(V().pins); toast(`Version ${S.versions.length} is ready. The others are still here`) },
  brief: () => { S.view = 'brief' }, run: () => { S.view = 'run' }, create: () => { S.view = 'create' }, version: v => { S.cur = +v; close() }, compare: () => compareSheet(),
  track: v => trackSheet(+v), join: v => joinSheet(+v), okjoin: v => { S.okJoins.add(v); close() },
  pin: v => { const p = V().pins, id = +v; p.has(id) ? p.delete(id) : p.set(id, V().order.indexOf(id)); trackSheet(id) },
  drop: v => { const u = snap(), id = +v; V().order = V().order.filter(x => x !== id); V().pins.delete(id); V().b.out.add(id); S.b.out.add(id); repin(V()); close(); toast(`${TRACKS[id].title} is out of this set`, () => { u(); S.b.out.delete(id); V().b.out.delete(id) }) },
  step: (v, el) => { const i = +el.dataset.i, id = V().order[i]; move(i, i + +v); trackSheet(id) },
  bridge: (v, el) => { const u = snap(), i = +el.dataset.i; V().order.splice(i + 1, 0, +v); V().pins.set(+v, i + 1); repin(V()); close(); toast(`${TRACKS[+v].title} added at ${i + 2}`, u) },
  swap: (v, el) => { const u = snap(), i = +el.dataset.i; V().order[i] = +v; V().pins.set(+v, i); close(); toast(`${TRACKS[+v].title} is in at ${i + 1}`, u) },
  vis: v => { S.isPublic = !!v }, write: () => { S.view = 'report' }, rate: () => rateSheet(), rated: v => rateSheet(+v + 1), new: () => { Object.assign(S, { view: 'brief', b: brief(), versions: [], cur: 0 }) }, old: () => oldSheet(), theirs: () => close(),
}
document.addEventListener('click', e => {
  const el = e.target.closest('[data-act], [data-dead], [data-home]')
  if (e.target === sheet || e.target.closest('.sheet-handle')) return close()
  if (!el) return
  if (el.tagName === 'A') e.preventDefault()
  if ('dead' in el.dataset) return toast('Not part of this prototype')
  if ('home' in el.dataset) { S.view = 'brief'; return render() }
  const focus = `[data-act="${el.dataset.act}"]${el.dataset.v == null ? '' : `[data-v="${CSS.escape(el.dataset.v)}"]`}`, wasView = S.view
  act[el.dataset.act](el.dataset.v, el); render()
  if (S.view !== wasView) { $('h1', S.view === 'run' ? $('.shelf') : main)?.setAttribute('tabindex', '-1'); $('h1', S.view === 'run' ? $('.shelf') : main)?.focus({ preventScroll: true }) }
  else if (!sheet.open) $(focus, main)?.focus({ preventScroll: true })
  else if (document.activeElement === document.body) $(focus, sheetBody)?.focus({ preventScroll: true })
})
document.addEventListener('input', e => {
  if (e.target.id === 'words') { S.b.words = e.target.value; $('.dock').innerHTML = dock() }
  if (e.target.id === 'name') S.name = e.target.value
  if (e.target.id === 'lo' || e.target.id === 'hi') { S.b.bpm = [+$('#lo').value || 60, +$('#hi').value || 200]; $('.dock').innerHTML = dock() }
})
document.addEventListener('keydown', e => {
  if (!e.target.matches?.('[data-grip]') || !['ArrowUp', 'ArrowDown'].includes(e.key)) return
  e.preventDefault()
  const id = +e.target.closest('.tk').dataset.t, i = V().order.indexOf(id)
  move(i, i + (e.key === 'ArrowUp' ? -1 : 1)); render(); $(`.tk[data-t="${id}"] .grip`).focus()
})
document.addEventListener('pointerdown', e => {
  const grip = e.target.closest('[data-grip]')
  if (!grip) return
  const row = grip.closest('.tk'), rows = [...document.querySelectorAll('.tk')], from = rows.indexOf(row), y = e.clientY, tops = rows.map(r => r.getBoundingClientRect().top + 32)
  let to = from
  grip.setPointerCapture(e.pointerId); row.classList.add('drag')
  const onMove = m => { row.style.transform = `translateY(${m.clientY - y}px)`; const at = tops[from] + m.clientY - y; to = tops.reduce((b, t, i) => Math.abs(t - at) < Math.abs(tops[b] - at) ? i : b, 0) }
  const end = () => { grip.removeEventListener('pointermove', onMove); if (to !== from) { const u = snap(), t = TRACKS[V().order[from]]; move(from, to); toast(`${t.title} pinned at ${to + 1}`, u) } render() }
  grip.addEventListener('pointermove', onMove); grip.addEventListener('pointerup', end, { once: true }); grip.addEventListener('pointercancel', () => { to = from; end() }, { once: true })
})
$('#logo').innerHTML = `<svg width="26" height="26" viewBox="0 0 26 26" aria-hidden="true"><defs><clipPath id="lc"><rect width="26" height="26" rx="6"/></clipPath></defs><g clip-path="url(#lc)"><path d="M0 0h26v26H0z" fill="#121212"/><g transform="rotate(-38 13 13)"><path d="M-8 9h11v8H-8z" fill="#FF5A1F"/><path d="M3 9h10v8H3z" fill="#2B47FF"/><path d="M13 9h10v8H13z" fill="#B9E22E"/><path d="M23 9h11v8H23z" fill="#D02A77"/></g></g></svg>`
render()
