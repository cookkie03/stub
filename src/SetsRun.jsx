import { useEffect, useRef, useState } from 'react'
import { api, fmt } from './api.js'
import { IconBack, IconGrip, IconHeadphones } from './icons.jsx'
import { bpm, JOINS, key, long, meters, plural, SHAPES, shapeAt, why } from './setsText.js'

// A built set: how it moves, then its tickets, still attached to each other. A rough join is a tear.

function Art({ track }) {
  return <span className="art" aria-hidden="true">{track.image_url ? <img src={track.image_url} alt="" loading="lazy" /> : null}</span>
}

function Graph({ version }) {
  const { items, brief } = version, n = items.length
  const pinned = items.some(i => i.pinned)
  return <><div className="graph"><svg viewBox="0 0 100 100" preserveAspectRatio="none" role="img" aria-label={`Estimated intensity of the ${n} tracks, in order${version.shape ? ', against the shape you asked for' : ''}`}>
    {items.map((t, i) => { const h = 6 + t.level * 88; return <rect key={t.track_id} className={t.pinned ? 'pin' : ''} x={(i + 0.12) * 100 / n} width={76 / n} y={100 - h} height={h} /> })}
    {SHAPES[brief.shape].at ? <polyline className="plan" points={Array.from({ length: 41 }, (_, i) => `${i * 2.5},${94 - shapeAt(brief.shape, i / 40) * 88}`).join(' ')} /> : null}</svg></div>
    <p className="key"><span><i />Intensity, estimated</span>{version.shape ? <span><i className="p" />The shape you asked for</span> : null}{pinned ? <span><i className="k" />Pinned</span> : null}</p></>
}

function Ticket({ track, place, torn, onOpen, onGrab, onStep, frozen }) {
  const label = `${place + 1}. ${track.title}, ${track.artists}, ${bpm(track)} BPM, key ${key(track)}${track.pinned ? ', pinned' : ''}`
  return <li className={`tk ${track.pinned ? 'pinned' : ''} ${torn ? 'torn' : ''}`} data-track={track.track_id}>
    <span className="n num" aria-hidden="true">{place + 1}</span><Art track={track} />
    <div className="who" aria-hidden="true"><b className="ell">{track.title}</b><p className="ell">{track.artists}{track.in_library ? '' : ' · no longer in your library'}{track.in_library && !track.heard ? ' · not analyzed' : ''}</p></div>
    <span className="dur num muted" aria-hidden="true">{fmt.duration(track.duration_ms)}</span>
    <div className="beats num" aria-hidden="true"><span>{bpm(track)}</span><small>{key(track)}</small></div>
    <button type="button" className="open-tk" aria-label={label} onClick={onOpen} />
    <button type="button" className="grip" disabled={frozen} aria-label={`Move ${track.title}. Use the arrow keys`} onPointerDown={onGrab}
      onKeyDown={e => { const by = { ArrowUp: -1, ArrowDown: 1 }[e.key]; if (by) { e.preventDefault(); e.stopPropagation(); onStep(by) } }}><IconGrip size={20} /></button>
  </li>
}

/** Drag by the grip: the ticket follows the finger, a line shows where it lands, and the list scrolls near its edges. */
function useDrag(onMove) {
  const stop = useRef(null)
  useEffect(() => () => stop.current?.(), [])
  return (e, from) => {
    if (e.button) return
    const grip = e.currentTarget, row = grip.closest('.tk'), pane = row.closest('.pane'), rows = [...row.parentElement.querySelectorAll('.tk')]
    const middle = rows.map(r => { const b = r.getBoundingClientRect(); return b.top + b.height / 2 + pane.scrollTop })
    const y0 = e.clientY + pane.scrollTop
    let y = e.clientY, to = from, frame = 0
    const place = () => {
      const shift = y + pane.scrollTop - y0
      row.style.transform = `translateY(${shift}px)`
      to = middle.reduce((best, m, i) => (Math.abs(m - middle[from] - shift) < Math.abs(middle[best] - middle[from] - shift) ? i : best), 0)
      rows.forEach((r, i) => { r.dataset.drop = i === to && to !== from ? (to < from ? 'before' : 'after') : '' })
    }
    const loop = () => {
      const box = pane.getBoundingClientRect(), up = box.top + 56 - y, down = y - (box.bottom - 56)
      if (up > 0 || down > 0) { pane.scrollTop += (down > 0 ? down : -up) / 5; place() }
      frame = requestAnimationFrame(loop)
    }
    const follow = m => { y = m.clientY; place() }
    const end = keep => {
      cancelAnimationFrame(frame)
      grip.removeEventListener('pointermove', follow); grip.removeEventListener('pointerup', drop); grip.removeEventListener('pointercancel', cancel)
      row.style.transform = ''; row.classList.remove('drag'); rows.forEach(r => { delete r.dataset.drop })
      stop.current = null
      if (keep && to !== from) onMove(from, to)
    }
    const drop = () => end(true), cancel = () => end(false)
    stop.current = cancel
    grip.setPointerCapture(e.pointerId); row.classList.add('drag')
    grip.addEventListener('pointermove', follow); grip.addEventListener('pointerup', drop); grip.addEventListener('pointercancel', cancel)
    frame = requestAnimationFrame(loop)
  }
}

export function RunPane({ set, okay, frozen, headRef, onBack, onVersion, onCompare, onTrack, onJoin, onMove, onReport, onDelete }) {
  const { version, versions } = set, { items, joins } = version
  const grab = useDrag(onMove)
  const rough = joins.map((j, i) => j.verdict === 'rough' && !okay.has(`${items[i].track_id}>${items[i + 1]?.track_id}`))
  const count = rough.filter(Boolean).length
  const step = (i, by) => {
    const id = items[i].track_id
    onMove(i, i + by)
    requestAnimationFrame(() => /** @type {HTMLElement | null} */ (document.querySelector(`.sets .tk[data-track="${CSS.escape(id)}"] .grip`))?.focus())
  }
  const open = ['creating', 'paused'].includes(set.status)
  return <div className="run">
    <button type="button" className="back" onClick={onBack}><IconBack size={20} />Change the brief</button>
    <div className="run-head"><h2 className="big" tabIndex={-1} ref={headRef}>{set.name}</h2>
      {versions.length > 1 ? <div className="versions" role="group" aria-label="Versions">{versions.slice(0, 5).reverse().map(v => <button key={v.number} type="button" className={`num ${v.number === version.number ? 'on' : ''}`} aria-pressed={v.number === version.number}
        aria-label={`Version ${v.number}${v.on_spotify ? ', on Spotify' : ''}`} onClick={() => onVersion(v.number)}>{v.number}</button>)}</div> : null}
      <p className="muted">{plural(items.length, 'track')}, {long(version.duration_ms)}. {count ? `${plural(count, 'rough join')}, the rest hold together.` : 'Every join holds together.'}
        {versions.length > 1 ? <> <button type="button" className="link" onClick={onCompare}>Compare versions</button></> : null}</p></div>
    {open ? <div className="info"><p>Creating “{set.run.name}” stopped at {set.run.done} of {plural(set.run.total, 'track')}. Finish it before changing the set.</p><button type="button" className="btn" onClick={onReport}>Look at it</button></div>
      : set.status === 'created' ? <div className="info"><p>Version {set.run.version} is on Spotify. Changes here make a new version and do not touch it.</p><button type="button" className="btn" onClick={onReport}>Details</button></div> : null}
    <Graph version={version} />
    <ul className="strip">{items.map((t, i) => [
      <Ticket key={t.track_id} track={t} place={i} torn={rough[i]} frozen={frozen || open} onOpen={() => onTrack(t.track_id)} onGrab={e => grab(e, i)} onStep={by => step(i, by)} />,
      rough[i] ? <li key={`${t.track_id}-gap`} className="gap-li"><button type="button" className="gap" onClick={() => onJoin(i)}><span>{why(t, items[i + 1], joins[i])}<small>Rough join between {i + 1} and {i + 2}</small></span><u>Fix</u></button></li> : null,
    ])}</ul>
    {open ? null : <button type="button" className="link last" onClick={onDelete}>Delete this set</button>}
  </div>
}

// ----- sheets ------------------------------------------------------------------------------------------------------------

function Line({ track }) {
  return <><Art track={track} /><div className="who"><b className="ell">{track.title}</b><p className="muted ell">{track.artists}</p></div><span className="num">{bpm(track)} · {key(track)}</span></>
}

function Listen({ track, playing, onPlay }) {
  const on = playing === track.track_id
  return <button type="button" className={`hear ${on ? 'on' : ''}`} aria-pressed={on} aria-label={`Listen to ${track.title}`} onClick={() => onPlay(track.track_id, track.track_id)}><IconHeadphones size={20} /></button>
}

function Meters({ a, b, join }) {
  const rows = meters(a, b, join)
  return rows.length ? <ul className="meters">{rows.map(([name, text, figure]) => <li key={name}>{name}<p>{text}</p><span className="num">{figure}</span></li>)}</ul>
    : <p className="muted">One of these is not analyzed, so Stub cannot judge how they join.</p>
}

/** Tracks for one place. `kind`: instead of the one at `at`, or between it and the next. */
function Options({ set, at, kind, disabled, onPick }) {
  const [state, setState] = useState({ options: null, error: null })
  const path = `/api/sets/${set.id}/versions/${set.version.number}/options?at=${at}&kind=${kind}`
  useEffect(() => {
    const request = new AbortController()
    setState({ options: null, error: null })
    api(path, { signal: request.signal }).then(d => setState({ options: d.options, error: null })).catch(e => { if (e.name !== 'AbortError') setState({ options: null, error: e.message }) })
    return () => request.abort()
  }, [path, set.revision])
  if (state.error) return <p className="muted" role="alert">{state.error}</p>
  if (!state.options) return <div className="skeleton" style={{ height: 60 }} aria-busy="true" />
  if (!state.options.length) return <p className="muted">No other track fits this brief.</p>
  return state.options.slice(0, 4).map(t => {
    const rough = t.joins.filter(v => v === 'rough').length
    return <button key={t.track_id} type="button" className="cand" disabled={disabled} onClick={() => onPick(t)}><Line track={t} /><span className="sr-only">{rough ? `${plural(rough, 'rough join')}` : 'joins well'}</span>{rough ? <small className="muted">Still rough on {rough === 2 ? 'both sides' : 'one side'}</small> : null}</button>
  })
}

export function JoinSheet({ set, at, listen, frozen, onInsert, onSwap, onKeep, onRate }) {
  const { items, joins } = set.version, a = items[at], b = items[at + 1], join = joins[at]
  if (!b) return null
  return <div className="sheet-body"><h2>From {at + 1} to {at + 2}</h2>
    <div className="pair"><div><Line track={a} /><Listen track={a} {...listen} /></div><div><Line track={b} /><Listen track={b} {...listen} /></div></div>
    <Meters a={a} b={b} join={join} />
    {set.status === 'created' ? <Rate join={join} onRate={worked => onRate(at, worked)} disabled={frozen} /> : null}
    <h3>Put one of these in between</h3><Options set={set} at={at} kind="between" disabled={frozen} onPick={t => onInsert(at + 1, t)} />
    <h3>Or replace {b.title}</h3>{b.pinned ? <p className="muted">It is pinned. Unpin it first.</p> : <Options set={set} at={at + 1} kind="instead" disabled={frozen} onPick={t => onSwap(at + 1, t)} />}
    <div className="sheet-foot"><button type="button" className="cta ghost" onClick={() => onKeep(`${a.track_id}>${b.track_id}`)}>Keep it, I like the jump</button></div></div>
}

function Rate({ join, onRate, disabled }) {
  return <><h3>Heard it on Spotify? Did it work?</h3><div className="acts">
    {/** @type {[boolean, string][]} */ ([[true, 'It worked'], [false, 'It didn’t']]).map(([worked, text]) => <button key={text} type="button" className={`choice plain ${join.worked === worked ? 'on' : ''}`} disabled={disabled} aria-pressed={join.worked === worked} onClick={() => onRate(join.worked === worked ? null : worked)}>{text}</button>)}</div></>
}

export function TrackSheet({ set, trackId, listen, frozen, targetNames, onPin, onDrop, onMove, onSwap, onRate }) {
  const { items, joins, brief } = set.version, i = items.findIndex(t => t.track_id === trackId), t = items[i]
  if (!t) return null
  const from = [targetNames.length ? `the sound of ${targetNames.join(' or ')}` : '', brief.want.length ? `your tags` : '', brief.sentence ? 'your sentence' : ''].filter(Boolean).join(', ')
  const reason = t.how === 'chosen' ? `Chosen for ${from}, then placed for its joins${brief.shape === 'free' ? '' : ' and its intensity'}.` : t.how === 'swapped' ? 'You swapped it in.' : 'You added it.'
  return <div className="sheet-body"><div className="sheet-top"><div><h2>{t.title}</h2><p className="muted">{t.artists} · {fmt.duration(t.duration_ms)}</p></div><Listen track={t} {...listen} /></div>
    <p><b>Why it is here.</b> {reason}{t.sure || !t.heard ? '' : ' Its key is a weak guess, so key counts less here.'}{t.heard ? '' : ' It is not analyzed, so its joins cannot be judged.'}</p>
    <div className="acts"><button type="button" className={`choice plain ${t.pinned ? 'on' : ''}`} aria-pressed={t.pinned} disabled={frozen} onClick={() => onPin(i)}>{t.pinned ? `Pinned at ${i + 1}` : `Pin at ${i + 1}`}</button>
      <button type="button" className="choice plain" disabled={frozen || items.length < 2} onClick={() => onDrop(i)}>Leave it out</button>
      <button type="button" className="choice plain" disabled={frozen || i === 0} onClick={() => onMove(i, i - 1)}>Move up</button>
      <button type="button" className="choice plain" disabled={frozen || i === items.length - 1} onClick={() => onMove(i, i + 1)}>Move down</button></div>
    {joins[i] ? <><h3>Into {items[i + 1].title}</h3><Meters a={t} b={items[i + 1]} join={joins[i]} />{set.status === 'created' ? <Rate join={joins[i]} onRate={worked => onRate(i, worked)} disabled={frozen} /> : null}</> : null}
    <h3>Swap it for</h3>{t.pinned ? <p className="muted">It is pinned. Unpin it first.</p> : <Options set={set} at={i} kind="instead" disabled={frozen} onPick={x => onSwap(i, x)} />}
    <div className="spacer" /></div>
}

export function CompareSheet({ set, onVersion }) {
  const [views, setViews] = useState(null)
  const [error, setError] = useState(null)
  const shown = set.version.number, wanted = [...new Set([shown, ...set.versions.map(v => v.number)])].slice(0, 3).sort((a, b) => a - b).join()
  useEffect(() => {
    Promise.all(wanted.split(',').map(n => api(`/api/sets/${set.id}?version=${n}`))).then(list => setViews(list.map(s => s.version))).catch(e => setError(e.message))
  }, [set.id, wanted])
  const here = new Set(set.version.items.map(t => t.track_id))
  /** @type {[string, (v: any) => string | number][]} */
  const rows = [
    ['Brief', v => `${SHAPES[v.brief.shape].name}, ${JOINS[v.brief.joins].name.toLowerCase()}`], ['Tracks', v => v.items.length], ['Length', v => long(v.duration_ms)],
    ['Rough joins', v => v.joins.filter(j => j.verdict === 'rough').length], ['Key clashes', v => v.joins.filter(j => j.sure && j.key >= 0.65).length],
    ['Artists', v => new Set(v.items.map(t => t.artists)).size], ['Shared with this one', v => v.items.filter(t => here.has(t.track_id)).length],
  ]
  return <div className="sheet-body"><h2>Compare versions</h2><p className="muted">Numbers describe the order. They don’t say which one sounds better.</p>
    {error ? <p role="alert">{error}</p> : !views ? <div className="skeleton" style={{ height: 200 }} /> : <>
      <table className="versus"><thead><tr><th scope="col">Version</th>{views.map(v => <th key={v.number} scope="col">{v.number}{v.number === shown ? ', open' : ''}</th>)}</tr></thead>
        <tbody>{rows.map(([name, value]) => <tr key={name}><th scope="row">{name}</th>{views.map(v => <td key={v.number} className={name === 'Brief' ? '' : 'num'}>{value(v)}</td>)}</tr>)}</tbody></table>
      <div className="acts across">{views.map(v => <button key={v.number} type="button" className={`choice plain ${v.number === shown ? 'on' : ''}`} aria-pressed={v.number === shown} onClick={() => onVersion(v.number)}>Open {v.number}</button>)}</div></>}</div>
}
