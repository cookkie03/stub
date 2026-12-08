import { useCallback, useEffect, useState } from 'react'
import { api, fmt } from './api.js'

const ROLES = [['target', 'Target'], ['intake', 'Inbox'], ['archive', 'Archivio']]
const CATEGORIES = ['genre', 'mood', 'instrument', 'vocal', 'technical', 'custom']

export function Connect({ session, onConnected, notify }) {
  const [manual, setManual] = useState(null)
  const [pasted, setPasted] = useState('')
  const [busy, setBusy] = useState(false)

  if (!session.configured) {
    return <div className="connect">
      <h1>Collega Spotify</h1>
      <p className="muted">Manca il Client ID dell’app Spotify. Servono due minuti, una volta sola:</p>
      <ol>
        <li>Crea un’app su developer.spotify.com/dashboard (Web API).</li>
        <li>Redirect URI: <code>https://curator.your-tailnet.ts.net/auth/callback</code> e <code>http://127.0.0.1:8090/auth/callback</code>.</li>
        <li>Scrivi <code>SPOTIFY_CLIENT_ID=…</code> nel file <code>.env</code> e riavvia il container.</li>
      </ol>
    </div>
  }

  async function startManual() {
    setBusy(true)
    try { setManual(await api('/auth/manual/start', { method: 'POST' })) } catch (err) { notify(err.message, 'error') } finally { setBusy(false) }
  }
  async function completeManual(e) {
    e.preventDefault()
    setBusy(true)
    try {
      await api('/auth/manual/complete', { method: 'POST', body: { session_token: manual.session_token, callback_url_or_code: pasted.trim() } })
      onConnected()
    } catch (err) { notify(err.message, 'error') } finally { setBusy(false) }
  }

  return <div className="connect">
    <h1>Collega Spotify</h1>
    <p className="muted">Curator legge la libreria e scrive su Spotify solo quando approvi un’applicazione. Il token resta nel database locale.</p>
    <div className="row"><a className="btn primary" href="/auth/login">Accedi con Spotify</a></div>
    <details style={{ marginTop: 22 }}>
      <summary className="muted" style={{ cursor: 'pointer' }}>Il redirect non funziona da questo dispositivo?</summary>
      {!manual ? <div className="row"><button className="btn" onClick={startManual} disabled={busy}>Avvia accesso manuale</button></div> : <form onSubmit={completeManual}>
        <ol>
          <li>Apri <a href={manual.auth_url} target="_blank" rel="noreferrer">questo link</a> e accetta.</li>
          <li>Il browser finirà su <code>{manual.redirect_uri}</code> e mostrerà un errore: è normale.</li>
          <li>Copia l’URL completo dalla barra degli indirizzi e incollalo qui (valido {Math.round(manual.expires_in / 60)} minuti).</li>
        </ol>
        <div className="row">
          <input className="field" value={pasted} onChange={e => setPasted(e.target.value)} placeholder="http://127.0.0.1:8090/auth/callback?code=…" aria-label="URL di callback" />
          <button className="btn primary" disabled={busy || !pasted.trim()}>Collega</button>
        </div>
      </form>}
    </details>
  </div>
}

function Playlists({ notify, onChange }) {
  const [rows, setRows] = useState(null)
  const load = useCallback(() => api('/api/playlists').then(d => setRows(d.playlists)).catch(err => notify(err.message, 'error')), [notify])
  useEffect(() => { load() }, [load])

  async function patch(p, body) {
    try {
      await api(`/api/playlists/${p.id}`, { method: 'PATCH', body })
      await load()
      onChange?.()
    } catch (err) { notify(err.message, 'error') }
  }

  if (!rows) return <div className="skeleton" style={{ height: 160 }} />
  return <div className="table" role="table">
    <div className="tr head" role="row"><span>Playlist</span><span>Brani</span><span>Ruolo</span><span>Dopo lo spostamento</span></div>
    {rows.map(p => {
      const editable = p.is_owned || p.kind === 'liked'
      return <div className="tr" role="row" key={p.id}>
        <div style={{ minWidth: 0 }}>
          <div className="ellipsis" style={{ fontWeight: 600 }}>{p.kind === 'liked' ? 'Brani che ti piacciono' : p.name}</div>
          <div className="faint" style={{ fontSize: 12 }}>{p.is_owned || p.kind === 'liked' ? 'tua' : `di ${p.owner_name || 'altri'} · sola lettura`}
            {p.role_source === 'auto' ? ' · ruolo automatico' : ''}{p.removed_remotely_at ? ' · rimossa da Spotify' : ''}</div>
        </div>
        <span className="num muted">{p.item_total ?? '—'}{p.pending ? <span style={{ color: 'var(--amber)' }}> · {p.pending} da smistare</span> : null}</span>
        <div className="segmented" role="group" aria-label={`Ruolo di ${p.name}`}>
          {ROLES.map(([v, l]) => <button key={v} className={p.role === v ? 'on' : ''} aria-pressed={p.role === v}
            disabled={v === 'target' && p.kind === 'liked'} onClick={() => p.role !== v && patch(p, { role: v })}>{l}</button>)}
        </div>
        <label className="switch" title={editable ? '' : 'Le playlist di terzi non vengono mai modificate'}>
          <input type="checkbox" checked={Boolean(p.remove_after_move)} disabled={!editable || p.role !== 'intake'}
            onChange={e => patch(p, { remove_after_move: e.target.checked })} />
          rimuovi dalla sorgente
        </label>
      </div>
    })}
  </div>
}

function Vocabulary({ notify }) {
  const [tags, setTags] = useState(null)
  const [name, setName] = useState('')
  const [category, setCategory] = useState('custom')
  const [prompt, setPrompt] = useState('')
  const load = useCallback(() => api('/api/vocabulary').then(d => setTags(d.tags)).catch(err => notify(err.message, 'error')), [notify])
  useEffect(() => { load() }, [load])

  async function save(item) {
    try { await api('/api/vocabulary', { method: 'PUT', body: item }); await load() } catch (err) { notify(err.message, 'error') }
  }
  async function add(e) {
    e.preventDefault()
    await save({ tag_name: name, category, prompt: prompt || undefined, enabled: true })
    setName(''); setPrompt('')
    notify('Tag aggiunto: verrà usato dalle prossime analisi')
  }

  if (!tags) return <div className="skeleton" style={{ height: 120 }} />
  const groups = tags.reduce((acc, t) => ({ ...acc, [t.category]: [...(acc[t.category] || []), t] }), {})
  return <div style={{ display: 'grid', gap: 14 }}>
    {Object.entries(groups).map(([cat, list]) => <div key={cat}>
      <div className="label" style={{ marginBottom: 6 }}>{cat}</div>
      <div className="vocab">{list.map(t => <button key={t.tag_name} className={`chip ${t.enabled ? '' : 'off'}`} title={t.prompt}
        aria-pressed={Boolean(t.enabled)} onClick={() => save({ tag_name: t.tag_name, category: t.category, prompt: t.prompt, enabled: !t.enabled })}>{t.tag_name}</button>)}</div>
    </div>)}
    <form onSubmit={add} style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
      <input className="field" placeholder="nuovo tag" value={name} onChange={e => setName(e.target.value)} aria-label="Nome del tag" />
      <select className="field" value={category} onChange={e => setCategory(e.target.value)} aria-label="Categoria">
        {CATEGORIES.map(c => <option key={c}>{c}</option>)}</select>
      <input className="field" style={{ flex: 1, minWidth: 220 }} placeholder="prompt CLAP (facoltativo), es. “dark rolling techno with heavy kick”" value={prompt} onChange={e => setPrompt(e.target.value)} aria-label="Prompt CLAP" />
      <button className="btn" disabled={!name.trim()}>Aggiungi</button>
    </form>
  </div>
}

function Jobs({ notify }) {
  const [data, setData] = useState(null)
  const [conflicts, setConflicts] = useState([])
  useEffect(() => {
    const load = () => Promise.all([api('/api/jobs'), api('/api/conflicts?limit=20')])
      .then(([j, c]) => { setData(j); setConflicts(c.conflicts) }).catch(err => notify(err.message, 'error'))
    load()
    const timer = setInterval(load, 15000)
    return () => clearInterval(timer)
  }, [notify])
  if (!data) return <div className="skeleton" style={{ height: 120 }} />
  const jobs = data.scheduler?.jobs || {}
  return <div style={{ display: 'grid', gap: 16 }}>
    <div className="jobs">
      {Object.keys(jobs).length === 0 ? <div className="job"><b>Scheduler spento</b><div className="faint">CURATOR_SCHEDULER=0</div></div> : null}
      {Object.entries(jobs).map(([name, s]) => <div className="job" key={name}>
        <b>{name}</b> <span className={`state ${s.last_error && (!s.last_ok || s.last_error_at > s.last_ok) ? 'failed' : 'analyzed'}`}>{s.running ? 'in corso' : ''}</span>
        <div className="muted" style={{ fontSize: 12 }}>ultimo ok: {fmt.ago(s.last_ok)}</div>
        {s.last_error ? <div className="faint ellipsis" style={{ fontSize: 12 }} title={s.last_error}>errore: {s.last_error}</div> : null}
      </div>)}
    </div>
    <div className="table">
      <div className="tr head"><span>Sync</span><span>Stato</span><span>Novità</span><span>Quando</span></div>
      {data.syncs.slice(0, 5).map(s => <div className="tr" key={s.id}>
        <span className="muted">{s.trigger}</span><span className={`state ${s.status === 'completed' ? 'analyzed' : s.status}`}>{s.status}</span>
        <span className="num muted">+{s.new_tracks ?? 0} brani · {s.playlists_changed ?? 0} playlist</span><span className="muted">{fmt.ago(s.completed_at || s.started_at)}</span>
      </div>)}
    </div>
    <div className="table">
      <div className="tr head"><span>Analisi audio</span><span>Stato</span><span>Tempo · RAM</span><span>Quando</span></div>
      {data.audio.length === 0 ? <div className="tr"><span className="faint">Nessuna analisi ancora</span></div> : null}
      {data.audio.slice(0, 8).map(a => <div className="tr" key={a.track_id}>
        <span className="ellipsis" title={a.error_message || ''}>{a.title} <span className="faint">· {a.artists}</span></span>
        <span className={`state ${a.status}`}>{a.status}</span>
        <span className="num muted">{a.inference_time_ms ? `${(a.inference_time_ms / 1000).toFixed(1)} s` : '—'} · {a.peak_rss_mb ? `${Math.round(a.peak_rss_mb)} MB` : '—'}</span>
        <span className="muted">{fmt.ago(a.updated_at)}</span>
      </div>)}
    </div>
    {conflicts.length ? <div className="table">
      <div className="tr head"><span>Conflitti di applicazione</span><span>Tipo</span><span>Dettaglio</span><span>Quando</span></div>
      {conflicts.map(c => <div className="tr" key={c.id}>
        <span className="ellipsis">{c.track_id}</span><span className="state failed">{c.conflict_type || c.kind}</span>
        <span className="faint ellipsis">{typeof c.detail === 'object' ? Object.entries(c.detail || {}).map(([k, v]) => `${k}: ${v}`).join(' · ') : String(c.detail)}</span>
        <span className="muted">{fmt.ago(c.created_at)}</span>
      </div>)}
    </div> : null}
  </div>
}

export default function Settings({ notify, session, onChange }) {
  async function logout() {
    await api('/auth/logout', { method: 'POST' }).catch(() => null)
    window.location.reload()
  }
  return <div className="settings">
    <section>
      <h2>Playlist e ruoli</h2>
      <p className="hint">Le Inbox vengono smistate, le Target ricevono i brani. “Rimuovi dalla sorgente” vale solo per playlist tue e per i Brani che ti piacciono.</p>
      <Playlists notify={notify} onChange={onChange} />
    </section>
    <section>
      <h2>Vocabolario dei tag</h2>
      <p className="hint">Etichette che CLAP assegna in zero-shot. Clic per attivare o disattivare; il prompt descrive il suono in inglese.</p>
      <Vocabulary notify={notify} />
    </section>
    <section>
      <h2>Lavori in background</h2>
      <p className="hint">Sync ogni 30 minuti, analisi audio una traccia alla volta, backup giornaliero alle 04:00.</p>
      <Jobs notify={notify} />
    </section>
    <section>
      <h2>Account</h2>
      <p className="hint">{session?.user ? <>Collegato come <b>{session.user.display_name || session.user.spotify_id}</b>.</> : 'Nessun account collegato.'}</p>
      <button className="btn" onClick={logout}>Esci</button>
    </section>
  </div>
}
