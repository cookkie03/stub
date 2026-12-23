import { useEffect, useState } from 'react'
import { api } from './api.js'
import { IconBack } from './icons.jsx'
import { Seg } from './SetsBrief.jsx'
import { long, plural } from './setsText.js'

// The only screens of Sets that lead to Spotify: what will be made, asked once, and what was made, read back.

export function CreateScreen({ set, rough, busy, online, onBack, onCreate }) {
  const [name, setName] = useState(set.name), [description, setDescription] = useState(set.description), [shown, setShown] = useState(false)
  const { items, duration_ms, number } = set.version
  return <form className="review" onSubmit={e => { e.preventDefault(); if (name.trim()) onCreate({ name: name.trim(), description, public: shown }) }}><div>
    <button type="button" className="back" onClick={onBack}><IconBack size={20} />Back to the set</button>
    <h2 className="big" tabIndex={-1} ref={focus}>Create a new playlist with {plural(items.length, 'track')}</h2>
    <p>{long(duration_ms)}, from version {number}. {rough ? `${plural(rough, 'rough join')} left as ${rough === 1 ? 'it is' : 'they are'}. ` : ''}The playlists it draws from are not touched.</p>
    <label className="lab" htmlFor="set-name">Name</label><input className="field" id="set-name" maxLength={100} required value={name} onChange={e => setName(e.target.value)} />
    <label className="lab" htmlFor="set-about">Description, optional</label><input className="field" id="set-about" maxLength={300} placeholder="Shown on Spotify" value={description} onChange={e => setDescription(e.target.value)} />
    <span className="lab" id="set-seen">Who sees it</span><Seg labelledBy="set-seen" options={[[false, 'Not on my profile'], [true, 'On my profile']]} value={shown} onPick={setShown} />
    <h3>The order</h3><ol className="plan">{items.map(t => <li key={t.track_id}><b className="ell">{t.title}</b><span className="muted ell">{t.artists}</span></li>)}</ol>
    {set.status === 'created' ? <p className="info">This makes another playlist. The one already on Spotify stays as it is.</p> : null}
    <p className="info">Spotify has no way for Stub to switch on Mix. You do that in the Spotify app afterwards.</p>
    <button type="submit" className="cta" disabled={busy || !online || !name.trim()}>{busy ? 'Creating it…' : 'Create it on Spotify'}</button>
    {online ? null : <p role="status">Creating a playlist needs the connection. Stub never does it later by itself.</p>}
  </div></form>
}

const focus = el => { if (el && !el.dataset.seen) { el.dataset.seen = '1'; el.focus({ preventScroll: true }) } }

export function ReportScreen({ set, busy, online, onBack, onResume, onAbandon, onNew }) {
  const { run } = set
  const title = { completed: `“${run.name}” is on Spotify`, failed: 'The playlist was not finished' }[run.status] || (run.unsure ? 'Spotify did not confirm the playlist' : 'Stopped halfway')
  const refused = run.refused.length
  return <div className="review"><div>
    <button type="button" className="back" onClick={onBack}><IconBack size={20} />Back to the set</button>
    <h2 className="big" tabIndex={-1} ref={focus}>{title}</h2>
    {run.status === 'completed' ? <Done set={set} online={online} onNew={onNew} /> : run.status === 'failed' ? <><p role="status">{run.note}</p><p>{run.done ? `${plural(run.done, 'track')} had been added. ` : ''}You can create it again from the set, as a new playlist.</p></>
      : run.unsure ? <Lost set={set} busy={busy} online={online} onResume={onResume} />
        : <><p role="status">{run.note ? `${run.note}. ` : ''}{run.done} of {plural(run.total, 'track')} are there. Going on reads the playlist first and adds only what is missing.</p>
          <button type="button" className="cta" disabled={busy || !online} onClick={() => onResume({})}>{busy ? 'Going on…' : 'Go on'}</button></>}
    {refused ? <><h3>Spotify did not take {plural(refused, 'track')}</h3><ul className="ledger">{run.refused.map(t => <li key={t.track_id}><div><b className="ell">{t.title}</b><p className="ell">{t.artists}</p></div></li>)}</ul></> : null}
    {['paused', 'creating'].includes(run.status) ? <button type="button" className="cta ghost" disabled={busy || !online} onClick={onAbandon}>Stop here and leave Spotify as it is</button> : null}
  </div></div>
}

/** The answer to the one request that is never repeated got lost, so the user says which playlist it was. */
function Lost({ set, busy, online, onResume }) {
  const [state, setState] = useState({ playlists: null, error: null })
  const look = () => {
    setState({ playlists: null, error: null })
    api(`/api/sets/${set.id}/candidates`).then(d => setState({ playlists: d.playlists, error: null })).catch(e => setState({ playlists: null, error: e.message }))
  }
  useEffect(look, [set.id])
  return <><p role="status">The connection to Spotify broke at the wrong moment, so the playlist may or may not exist. Stub does not try again by itself, or you could end up with two.</p>
    {state.error ? <p role="alert">{state.error}</p> : !state.playlists ? <div className="skeleton" style={{ height: 60 }} /> : state.playlists.length ? <><h3>Spotify has {state.playlists.length === 1 ? 'a new empty playlist' : 'new empty playlists'} with that name</h3>
      {state.playlists.map(p => <button key={p.spotify_id} type="button" className="cta" disabled={busy || !online} onClick={() => onResume({ adopt: p.spotify_id })}>Fill “{p.name}”</button>)}</>
      : <p>There is no new empty playlist called “{set.run.name}” on Spotify right now.</p>}
    <button type="button" className="cta ghost" disabled={busy || !online} onClick={look}>Look again</button>
    <button type="button" className={`cta ${state.playlists?.length === 0 ? '' : 'ghost'}`} disabled={busy || !online || !state.playlists} onClick={() => onResume({ anew: true })}>Make a new one</button></>
}

function Done({ set, online, onNew }) {
  const { run } = set
  const [remote, setRemote] = useState(null)
  const check = () => api(`/api/sets/${set.id}/remote`).then(setRemote).catch(e => setRemote({ state: 'error', message: e.message }))
  const words = remote && { same: 'It is still exactly as Stub made it.', gone: 'It is no longer on Spotify.', error: remote.message,
    changed: `It changed there: ${[remote.added && `${remote.added} added`, remote.removed && `${remote.removed} removed`, remote.moved && 'some moved'].filter(Boolean).join(', ') || 'the order'}. Stub never overwrites an edited playlist.` }[remote.state]
  return <><p role="status">Stub read it back: {run.done} of {plural(run.total, 'track')}, in the right order.</p>
    <h3>To hear it mixed</h3><ol className="howto"><li><span>Open the playlist in the Spotify app. Mix needs Premium.</span></li><li><span>Tap <b>Mix</b>. Spotify adds its own transitions.</span></li><li><span>Leave <b>Smart Reorder</b> alone: it sorts by BPM and key, and replaces this order.</span></li></ol>
    <a className="cta" href={`https://open.spotify.com/playlist/${run.spotify_id}`} target="_blank" rel="noreferrer">Open in Spotify</a>
    <h3>After you have listened</h3><p>Open a track in the set and say if the join to the next one worked. The order follows rules chosen by hand, and your ears are the only real test.</p>
    <button type="button" className="cta ghost" disabled={!online} onClick={check}>See if it changed on Spotify</button>{words ? <p role="status">{words}</p> : null}
    <button type="button" className="cta ghost" onClick={onNew}>Start another set</button></>
}
