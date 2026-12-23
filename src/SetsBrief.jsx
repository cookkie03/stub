import { useEffect, useState } from 'react'
import { api, fmt } from './api.js'
import { IconCheck, IconMinus, IconNext, IconSearch, IconX } from './icons.jsx'
import { JOINS, limitsLine, plural, SHAPES, shapeAt } from './setsText.js'

// The brief of a set: what it sounds like, its shape, its joins, its length. Playlists, tags and the sentence add up:
// all of them rank, and only tags and limits keep tracks out.

export function Seg({ label = undefined, options, value, onPick, labelledBy = undefined }) {
  return <div className="seg" role="group" aria-label={label} aria-labelledby={labelledBy}>
    {options.map(([id, text]) => <button key={String(id)} type="button" className={value === id ? 'on' : ''} aria-pressed={value === id} onClick={() => onPick(id)}>{text}</button>)}
  </div>
}

function Curve({ shape }) {
  const points = SHAPES[shape].at && Array.from({ length: 25 }, (_, i) => `${2 + i * 4},${(36 - shapeAt(shape, i / 24) * 32).toFixed(1)}`).join(' ')
  return <svg viewBox="0 0 100 40" preserveAspectRatio="none" aria-hidden="true">
    {points ? <polyline points={points} fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
      : <path d="M2 20h96" fill="none" stroke="currentColor" strokeWidth="2.5" strokeDasharray="3 6" vectorEffect="non-scaling-stroke" />}
  </svg>
}

/** Follows one sentence from "not read" to "ready". Reading loads a large model, so it happens only when asked. */
export function useSentence(text, online) {
  const [state, setState] = useState({ text: '', status: 'new', closest: [], since: 0 })
  const [, tick] = useState(0)
  const wanted = text.trim().replace(/\s+/g, ' ')
  const mine = state.text === wanted ? state : { text: wanted, status: 'new', closest: [], since: 0 }
  const ask = async (watch = false) => {
    if (!wanted) return
    try {
      const answer = await api('/api/sets/sentence', { method: 'POST', body: { text: wanted, start: !watch } })
      setState(s => ({ ...answer, text: wanted, since: s.text === wanted && s.status === 'reading' ? s.since : Date.now() }))
    } catch { if (!watch) setState({ text: wanted, status: 'failed', closest: [], since: 0 }) }
  }
  const reading = mine.status === 'reading'
  useEffect(() => {  // a sentence read before is ready at once; asking does not start anything
    if (!wanted || !online) return undefined
    const timer = setTimeout(() => ask(true), 400)
    return () => clearTimeout(timer)
  }, [wanted, online])
  useEffect(() => {
    if (!reading || !online) return undefined
    const poll = setInterval(() => ask(true), 2000), clock = setInterval(() => tick(n => n + 1), 1000)
    return () => { clearInterval(poll); clearInterval(clock) }
  }, [reading, online, wanted])  // `ask` only depends on `wanted`
  return { ...mine, ask, seconds: reading ? Math.round((Date.now() - mine.since) / 1000) : 0 }
}

function Sentence({ value, onChange, reader, available, recent, online }) {
  const typed = value.trim() !== ''
  return <>
    <textarea className="field" rows={2} maxLength={200} aria-label="In your own words, optional" aria-describedby="sentence-note" disabled={!available}
      placeholder={available ? 'Or say it: dreamy deep house, late' : 'A sentence needs the text model, which is not installed here'}
      value={value} onChange={e => onChange(e.target.value)} onBlur={() => { if (typed && available && online && reader.status === 'new') reader.ask() }} />
    <div className="note" id="sentence-note" role="status">
      {!typed ? available && <>In English. It ranks tracks and never leaves any out.</>
        : reader.status === 'ready' ? <>Closest to it: {reader.closest.slice(0, 3).map(t => t.title).join(', ')}. It ranks tracks and never leaves any out.</>
          : reader.status === 'reading' ? <>Reading it, {reader.seconds} s so far. A new sentence takes 20 to 45 s, once. You can go on meanwhile.</>
            : reader.status === 'failed' ? <>Stub could not read it. Try again, or build without it.</>
              : reader.status === 'unavailable' ? <>The text model is not installed here. Use tags instead.</>
                : <>A new sentence takes 20 to 45 s to read, once.</>}
    </div>
    {typed && ['new', 'failed'].includes(reader.status) && available ? <button type="button" className="btn" disabled={!online} onClick={() => reader.ask()}>{reader.status === 'failed' ? 'Try again' : 'Read it'}</button> : null}
    {!typed && recent.length > 0 ? <div className="choices">{recent.slice(0, 3).map(text => <button key={text} type="button" className="choice plain" onClick={() => onChange(text)}><span className="ell">{text}</span></button>)}</div> : null}
  </>
}

export function BriefForm({ brief, set, targets, tint, options, reader, sets, sentences, online, current, onLimits, onTags, onOpen, onNew }) {
  const toggle = id => set({ targets: brief.targets.includes(id) ? brief.targets.filter(x => x !== id) : [...brief.targets, id] })
  const drop = (field, tag) => set({ [field]: brief[field].filter(t => t !== tag) })
  return <div className="brief">
    <h2 className="big">What should this set do?</h2>
    <h3 id="sounds">Sounds like</h3>
    {targets.length ? <div className="choices" role="group" aria-labelledby="sounds">{targets.map(p => {
      const on = brief.targets.includes(p.id)
      return <button key={p.id} type="button" className={`choice ${on ? 'on' : ''}`} style={tint(p.id)} aria-pressed={on} onClick={() => toggle(p.id)}><i /><span className="ell">{p.name}</span></button>
    })}</div> : <p className="note">You have no Targets yet. Start from tags or a sentence.</p>}
    <div className="choices tagged">
      {brief.want.map(t => <button key={t} type="button" className="choice plain on" aria-label={`Stop asking for ${t}`} onClick={() => drop('want', t)}><IconCheck size={16} /><span className="ell">{t}</span><IconX size={14} /></button>)}
      {brief.avoid.map(t => <button key={t} type="button" className="choice plain avoid" aria-label={`Stop leaving out ${t}`} onClick={() => drop('avoid', t)}><IconMinus size={16} /><span className="ell">{t}</span><IconX size={14} /></button>)}
      <button type="button" className="choice plain" disabled={!options} onClick={onTags}>{brief.want.length + brief.avoid.length ? 'More tags' : 'Tags to include or leave out'}</button>
    </div>
    <Sentence value={brief.sentence} onChange={sentence => set({ sentence })} reader={reader} available={options?.sentence !== false} recent={sentences} online={online} />
    <h3>Shape</h3>
    <div className="shapes" role="group" aria-label="Shape">{Object.entries(SHAPES).map(([id, s]) => <button key={id} type="button" className={`shape ${brief.shape === id ? 'on' : ''}`} aria-pressed={brief.shape === id} onClick={() => set({ shape: id })}>
      <Curve shape={id} /><span>{s.name}</span></button>)}</div>
    <p className="note">{SHAPES[brief.shape].text}</p>
    <h3>Joins</h3>
    <Seg label="Joins" options={Object.entries(JOINS).map(([id, j]) => [id, j.name])} value={brief.joins} onPick={joins => set({ joins })} />
    <p className="note">{JOINS[brief.joins].text}</p>
    <h3>Length</h3>
    <Seg label="Length" options={[[45, '45 min'], [60, '1 h'], [90, '1.5 h'], [120, '2 h'], [180, '3 h']]} value={brief.minutes} onPick={minutes => set({ minutes })} />
    <div className="rows"><button type="button" className="row" onClick={onLimits}>Limits <span className="ell">{limitsLine(brief)}</span><IconNext size={18} /></button></div>
    {current ? <button type="button" className="link" onClick={onNew}>Start another set</button> : null}
    {sets?.length ? <div className="old"><h3>Your sets</h3>{sets.map(s => <button key={s.id} type="button" className="row" aria-current={s.id === current || undefined} onClick={() => onOpen(s.id)}>
      <span className="what"><b className="ell">{s.name}</b><small className="ell">{plural(s.tracks, 'track')} · {{ draft: 'draft', created: 'on Spotify', creating: 'not finished', paused: 'not finished' }[s.status]} · {fmt.ago(s.updated_at)}</small></span><IconNext size={18} /></button>)}</div> : null}
  </div>
}

const GROUPS = [['genre', 'Genres'], ['mood', 'Moods'], ['tag', 'Other tags']]

export function TagsSheet({ options, brief, set, canSay, onSay, onClose }) {
  const [find, setFind] = useState('')
  const terms = find.toLowerCase().split(/\s+/).filter(Boolean)
  const found = options.tags.filter(t => terms.every(x => t.tag.toLowerCase().includes(x)))
  const pick = (tag, field) => {
    const on = brief[field].includes(tag), other = field === 'want' ? 'avoid' : 'want'
    set({ [field]: on ? brief[field].filter(t => t !== tag) : [...brief[field], tag], [other]: brief[other].filter(t => t !== tag) })
  }
  return <div className="sheet-body"><h2>Tags</h2>
    <p className="muted">With several genres a track needs one of them, and the same for moods. Tags are estimates, unless you corrected them.</p>
    <label className="find"><IconSearch size={16} /><input type="search" value={find} onChange={e => setFind(e.target.value)} placeholder="Find a tag" aria-label="Find a tag" enterKeyHint="search" /></label>
    {GROUPS.map(([id, label]) => {
      const list = found.filter(t => t.category === id)
      return list.length ? <section key={id} aria-label={label}><h3>{label}</h3><ul className="taglist">{list.slice(0, terms.length ? 60 : 30).map(t => {
        const want = brief.want.includes(t.tag), avoid = brief.avoid.includes(t.tag)
        return <li key={t.tag}><b className="ell">{t.tag}</b><span className="num muted">{t.count.toLocaleString('en-US')}</span>
          <button type="button" className={`mark ${want ? 'on' : ''}`} aria-pressed={want} aria-label={`Include ${t.tag}`} onClick={() => pick(t.tag, 'want')}><IconCheck size={18} /></button>
          <button type="button" className={`mark ${avoid ? 'on' : ''}`} aria-pressed={avoid} aria-label={`Leave out ${t.tag}`} onClick={() => pick(t.tag, 'avoid')}><IconMinus size={18} /></button></li>
      })}</ul>{!terms.length && list.length > 30 ? <p className="muted">{list.length - 30} more. Type to find them.</p> : null}</section> : null
    })}
    {!found.length ? <p className="muted">{options.tags.length ? 'No tag has that name.' : 'Tags appear once tracks are analyzed.'}</p> : null}
    {terms.length && canSay ? <button type="button" className="cta ghost" onClick={() => onSay(find.trim())}>Use “{find.trim()}” as a sentence</button> : null}
    <div className="sheet-foot"><button type="button" className="cta" onClick={onClose}>Done</button></div></div>
}

const number = text => { const n = Number.parseFloat(text.replace(',', '.')); return Number.isFinite(n) && n > 0 ? Math.min(n, 400) : null }

export function LimitsSheet({ brief, set, artists, onClose }) {
  const [low, setLow] = useState(brief.bpm_min ?? ''), [high, setHigh] = useState(brief.bpm_max ?? '')
  const all = [...new Set([...brief.out_artists, ...artists])]
  return <div className="sheet-body"><h2>Limits</h2><p className="muted">Tracks outside these never enter the set.</p>
    <h3>Tempo, BPM</h3>
    <div className="pairfields"><label>From<input className="field" inputMode="decimal" placeholder="Any" value={low} onChange={e => { setLow(e.target.value); set({ bpm_min: number(e.target.value) }) }} /></label>
      <label>To<input className="field" inputMode="decimal" placeholder="Any" value={high} onChange={e => { setHigh(e.target.value); set({ bpm_max: number(e.target.value) }) }} /></label></div>
    <h3>Tracks per artist, at most</h3>
    <Seg label="Tracks per artist" options={[[1, '1'], [2, '2'], [3, '3'], [5, '5'], [20, 'Any']]} value={brief.per_artist} onPick={per_artist => set({ per_artist })} />
    <h3>Where tracks come from</h3>
    <Seg label="Where tracks come from" options={[[false, 'Whole library'], [true, 'Only those playlists']]} value={brief.only} onPick={only => set({ only })} />
    {brief.only && !brief.targets.length ? <p className="muted">Choose a playlist first, or this has no effect.</p> : null}
    {all.length ? <><h3>Never use these artists</h3><div className="choices">{all.slice(0, 24).map(a => {
      const on = brief.out_artists.includes(a)
      return <button key={a} type="button" className={`choice plain ${on ? 'on' : ''}`} aria-pressed={on} onClick={() => set({ out_artists: on ? brief.out_artists.filter(x => x !== a) : [...brief.out_artists, a] })}><span className="ell">{a}</span></button>
    })}</div></> : null}
    {brief.out_tracks.length ? <><h3>{plural(brief.out_tracks.length, 'track')} left out</h3><button type="button" className="btn" onClick={() => set({ out_tracks: [] })}>Allow them again</button></> : null}
    <div className="sheet-foot"><button type="button" className="cta" onClick={onClose}>Done</button></div></div>
}
