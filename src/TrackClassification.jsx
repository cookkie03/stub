import { useEffect, useState } from 'react'
import { api } from './api.js'

// What describes a track (D050), each kind in its own form: metadata as facts, estimates on their scale, tags as words.
const SOURCES = { clap_zero_shot: 'CLAP, from the sound', essentia_effnet: 'EffNet, from the sound', manual: 'added by you' }
const ROLES = { primary: null, featured: 'featured', contributor: 'with' }
const VERSIONS = { live: 'Live', remix: 'Remix', acoustic: 'Acoustic', remaster: 'Remaster', edit: 'Edit', extended: 'Extended', 're-recording': 'Re-recording' }
const nameOf = tag => tag.replaceAll('-', ' ')

function Release({ release }) {
  const { date, year, recording_year: recorded, recording_source: source, version } = release
  const older = source === 'isrc' && year
  return <div className="facts">
    <div><dt>{older ? 'This release' : 'Released'}</dt><dd className="num">{date || 'Unknown'}</dd></div>
    {source === 'isrc' && <div><dt>Recording</dt><dd><span className="num">{recorded}</span> or earlier <small>from its ISRC code</small></dd></div>}
    {version && <div><dt>Version</dt><dd>{VERSIONS[version] || version} <small>from the title</small></dd></div>}
  </div>
}

export default function TrackClassification({ id, analyzedAt }) {
  const [loaded, setLoaded] = useState(null)
  const key = `${id} ${analyzedAt}`
  useEffect(() => {
    const request = new AbortController()
    api(`/api/tracks/${encodeURIComponent(id)}/classification`, { signal: request.signal })
      .then(data => setLoaded({ key, data }), err => { if (!request.signal.aborted) setLoaded({ key, error: err.message }) })
    return () => request.abort()
  }, [id, key])
  if (loaded?.key !== key) return <div className="skeleton" style={{ height: 120, marginTop: 20 }} aria-busy="true" />
  if (loaded.error) return <p className="muted" role="alert">Tags and dates did not load: {loaded.error}</p>
  const { artists, release, indicators, tags } = loaded.data
  const estimates = indicators.filter(i => i.kind === 'estimated')
  return <div className="classification">
    <h3>From Spotify</h3>
    <div className="chips" role="group" aria-label="Artists">
      {artists.items.map(a => <span key={a.id} className="chip">{a.name}{ROLES[a.role] && <span className="role">{ROLES[a.role]}</span>}</span>)}
    </div>
    <dl><Release release={release} /></dl>

    {estimates.length > 0 && <>
      <h3>Model estimates</h3>
      <p className="note">How sure the model is, from 0 to 1. Not how much of it the track has.</p>
      <ul className="estimates">{estimates.map(i => <li key={i.key} title={i.description}>
        <span>{i.name}</span>
        <span className="track" aria-hidden="true"><i style={{ width: `${Math.min(1, Math.max(0, i.value)) * 100}%` }} /></span>
        <span className="num">{i.value.toFixed(2)}</span></li>)}</ul>
    </>}

    <h3>Tags</h3>
    {tags.length ? <dl className="tag-groups">{tags.map(g => <div key={g.category}>
      <dt title={g.description}>{g.label}</dt>
      <dd className="chips">{g.tags.map(tag => <span key={tag.name} className="chip"
        title={`${tag.parent ? `Under ${nameOf(tag.parent)} · ` : ''}${tag.sources.map(s => SOURCES[s.model] || s.model).join(', ')}`}>{nameOf(tag.name)}</span>)}</dd>
    </div>)}</dl> : <span className="faint">None yet</span>}
  </div>
}
