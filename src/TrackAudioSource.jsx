import { useState } from 'react'
import { api, fmt } from './api.js'

/** @param {{ track: import('./answers').TrackDetail['track'], onChange: () => void }} props */
export default function TrackAudioSource({ track, onChange }) {
  const [editing, setEditing] = useState(false)
  const [link, setLink] = useState('')
  const [preview, setPreview] = useState(null)
  const [removing, setRemoving] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const manual = !!track.manual_video_id
  if (!manual && track.analysis_status === 'analyzed') return null

  const path = `/api/tracks/${encodeURIComponent(track.id)}/audio-source`
  const reset = () => {
    setEditing(false)
    setLink('')
    setPreview(null)
    setRemoving(false)
    setError('')
  }

  async function check(event) {
    event.preventDefault()
    setPending(true)
    setError('')
    try {
      setPreview(await api(`${path}/preview`, { method: 'POST', body: { link } }))
    } catch (err) {
      setError(err.message)
    } finally {
      setPending(false)
    }
  }

  async function change(action) {
    setPending(true)
    setError('')
    try {
      if (action === 'select') await api(path, { method: 'PUT', body: { preview: preview.preview } })
      else await api(`${path}/${action}`, { method: 'POST', body: { run_id: track.analysis_run_id } })
      reset()
      onChange()
    } catch (err) {
      if (err.status === 409 || (action === 'select' && err.status === 422)) setPreview(null)
      setError(err.message)
    } finally {
      setPending(false)
    }
  }

  const retryable = ['failed', 'unmatched'].includes(track.analysis_status)
  return <section className="audio-source" aria-label="YouTube audio source">
    {manual && <p>Manual source <strong>{track.manual_video_title}</strong></p>}
    {!editing && !removing && <div className="source-actions">
      <button type="button" className="btn" disabled={pending}
        onClick={() => { setEditing(true); setError('') }}>
        {manual ? 'Replace YouTube link' : retryable ? 'Retry with YouTube link' : 'Add YouTube link'}
      </button>
      {manual && retryable && <button type="button" className="btn" disabled={pending} onClick={() => change('retry')}>Retry analysis</button>}
      {manual && <button type="button" className="btn ghost" disabled={pending}
        onClick={() => { setRemoving(true); setError('') }}>Remove manual link</button>}
    </div>}
    {removing && <>
      <p>Remove your selection and queue automatic matching for this track?</p>
      <div className="source-actions">
        <button type="button" className="btn" disabled={pending} onClick={() => change('remove')}>Use automatic matching</button>
        <button type="button" className="btn ghost" disabled={pending} onClick={reset}>Cancel</button>
      </div>
    </>}
    {editing && !preview && <form onSubmit={check}>
      <label className="fgroup">
        <span className="flabel">YouTube link or video ID</span>
        <input className="field" value={link} onChange={event => setLink(event.target.value)} placeholder="https://youtu.be/…"
          autoCapitalize="none" inputMode="url" spellCheck={false} maxLength={2048} required disabled={pending} />
      </label>
      <div className="source-actions">
        <button type="submit" className="btn" disabled={pending || !link.trim()}>{pending ? 'Checking…' : 'Check video'}</button>
        <button type="button" className="btn ghost" disabled={pending} onClick={reset}>Cancel</button>
      </div>
    </form>}
    {editing && preview && <>
      <div className="source-comparison">
        <div>
          <span className="flabel">Spotify track</span>
          <strong>{track.title}</strong>
          <span>{[track.artists, fmt.duration(track.duration_ms)].filter(Boolean).join(' · ')}</span>
        </div>
        <div>
          <span className="flabel">YouTube video</span>
          {preview.thumbnail && <img src={preview.thumbnail} alt="" referrerPolicy="no-referrer" onError={event => { event.currentTarget.hidden = true }} />}
          <strong>{preview.title}</strong>
          <span>{[preview.channel, fmt.duration(preview.duration_ms)].filter(Boolean).join(' · ')}</span>
        </div>
      </div>
      {preview.warnings.length > 0 && <ul className="source-warnings">
        {preview.warnings.map(warning => <li key={warning}>{warning}</li>)}
      </ul>}
      <div className="source-actions">
        <button type="button" className="cta" disabled={pending} onClick={() => change('select')}>Use this video</button>
        <button type="button" className="btn" disabled={pending}
          onClick={() => { setPreview(null); setError('') }}>Edit link</button>
        <button type="button" className="btn ghost" disabled={pending} onClick={reset}>Cancel</button>
      </div>
    </>}
    {error && <p className="state failed" role="alert">{error}</p>}
  </section>
}
