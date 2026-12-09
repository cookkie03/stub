import { useCallback, useEffect, useState } from 'react'
import { api, fmt } from './api.js'
import { ListTools, useListView } from './ListTools.jsx'

const ROLES = [['target', 'Target'], ['intake', 'Inbox'], ['archive', 'Archivio']]
const CATEGORIES = ['genre', 'mood', 'instrument', 'vocal', 'technical', 'custom']
const ROLE_ORDER = { target: 0, intake: 1, archive: 2 }
const plName = p => (p.kind === 'liked' ? 'Brani che ti piacciono' : p.name)
const ORIGINS = [['mine', 'Mia'], ['spotify', 'Creata da Spotify per te'], ['others', 'Di altri']]
const ORIGIN_ORDER = { mine: 0, spotify: 1, others: 2 }
const ORIGIN_LABEL = { mine: 'tua', spotify: 'creata da Spotify per te', others: 'di altri' }
const sharedBy = p => (p.contributors > 1 ? p.contributors : p.collaborative ? 2 : 0)

const PLAYLIST_SORTS = {
  name: { label: 'Nome', get: plName },
  tracks: { label: 'Brani', get: p => p.item_total ?? null, dir: 'desc' },
  pending: { label: 'Da smistare', get: p => p.pending || 0, dir: 'desc' },
  role: { label: 'Ruolo', get: p => ROLE_ORDER[p.role] ?? 9 },
  origin: { label: 'Origine', get: p => ORIGIN_ORDER[p.origin] ?? 9 },
  authors: { label: 'Autori', get: p => p.contributors ?? null, dir: 'desc' },
}
const PLAYLIST_FILTERS = {
  role: { label: 'Filtra per ruolo', options: [['', 'Tutti'], ...ROLES], test: (p, v) => p.role === v },
  origin: { label: 'Origine', options: [['', 'Ogni origine'], ['mine', 'Mie'], ['spotify', 'Spotify per te'], ['others', 'Di altri']],
    test: (p, v) => p.origin === v },
  authors: { label: 'Autori', options: [['', 'Tutti gli autori'], ['many', 'Più autori'], ['one', 'Solo un autore']],
    test: (p, v) => (v === 'many') === Boolean(sharedBy(p)) },
}
const TAG_SORTS = { name: { label: 'Nome', get: t => t.tag_name }, category: { label: 'Categoria', get: t => t.category } }
const TAG_FILTERS = {
  enabled: { label: 'Stato', options: [['', 'Tutti'], ['on', 'Attivi'], ['off', 'Disattivi']], test: (t, v) => (v === 'on') === Boolean(t.enabled) },
  category: { label: 'Categoria', options: [['', 'Ogni categoria'], ...CATEGORIES.map(c => [c, c])], test: (t, v) => t.category === v },
}
const SYNC_STATES = [['', 'Ogni stato'], ['completed', 'completati'], ['failed', 'falliti'], ['running', 'in corso']]
const SYNC_SORTS = {
  when: { label: 'Data', get: s => s.started_at, dir: 'desc' },
  news: { label: 'Nuovi brani', get: s => s.new_tracks ?? 0, dir: 'desc' },
  duration: { label: 'Durata', get: s => (s.completed_at ? Date.parse(s.completed_at) - Date.parse(s.started_at) : null), dir: 'desc' },
}
const SYNC_FILTERS = {
  status: { label: 'Stato', options: SYNC_STATES, test: (s, v) => s.status === v },
  trigger: { label: 'Origine', options: [['', 'Ogni origine'], ['scheduler', 'pianificati'], ['manual', 'manuali']], test: (s, v) => s.trigger === v },
}
const AUDIO_SORTS = {
  when: { label: 'Data', get: a => a.updated_at, dir: 'desc' },
  title: { label: 'Titolo', get: a => a.title },
  time: { label: 'Tempo', get: a => a.inference_time_ms ?? null, dir: 'desc' },
  ram: { label: 'RAM', get: a => a.peak_rss_mb ?? null, dir: 'desc' },
}
const AUDIO_FILTERS = {
  status: { label: 'Stato', options: [['', 'Ogni stato'], ['analyzed', 'analizzati'], ['unmatched', 'non trovati'], ['failed', 'errori'], ['streaming', 'in analisi']],
    test: (a, v) => a.status === v },
}
const CONFLICT_SORTS = { when: { label: 'Data', get: c => c.created_at, dir: 'desc' }, type: { label: 'Tipo', get: c => c.conflict_type || c.kind } }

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
  const list = useListView('settings.playlists', rows, { sorts: PLAYLIST_SORTS, defaultSort: 'role', filters: PLAYLIST_FILTERS,
    text: p => `${plName(p)} ${p.owner_name || ''}` })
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
  return <>
  <ListTools list={list} sorts={PLAYLIST_SORTS} filters={PLAYLIST_FILTERS} placeholder="Cerca playlist o proprietario" label="playlist" />
  <div className="table scroll" role="table">
    <div className="tr head" role="row"><span>Playlist</span><span>Brani</span><span>Ruolo</span><span>Dopo lo spostamento</span></div>
    {list.view.length === 0 ? <div className="tr"><span className="faint">Nessuna playlist con questi filtri.</span></div> : null}
    {list.view.map(p => {
      const editable = p.is_owned || p.kind === 'liked'
      return <div className="tr" role="row" key={p.id}>
        <div style={{ minWidth: 0 }}>
          <div className="ellipsis" style={{ fontWeight: 600 }}>{p.kind === 'liked' ? 'Brani che ti piacciono' : p.name}</div>
          <div className="faint pl-meta">
            {p.is_owned && p.kind !== 'liked'
              ? <select className="origin-select" value={p.origin} aria-label={`Origine di ${p.name}`}
                  style={{ width: `calc(${ORIGIN_LABEL[p.origin].length}ch + 14px)` }}
                  title={p.origin_source === 'auto' ? 'Rilevata automaticamente: cambiala se è sbagliata' : 'Impostata da te'}
                  onChange={e => patch(p, { origin: e.target.value })}>
                  {ORIGINS.map(([v]) => <option key={v} value={v}>{ORIGIN_LABEL[v]}</option>)}
                </select>
              : <span>{p.kind === 'liked' ? 'tua' : p.origin === 'spotify' ? 'creata da Spotify · sola lettura' : `di ${p.owner_name || 'altri'} · sola lettura`}</span>}
            {p.origin === 'spotify' ? <span className="badge spotify" title="Playlist generata da Spotify: non diventa Target da sola">Spotify per te</span> : null}
            {sharedBy(p) ? <span className="badge shared" title={p.contributors > 1 ? `Brani aggiunti da ${p.contributors} persone` : 'Playlist collaborativa'}>
              {p.contributors > 1 ? `${p.contributors} autori` : 'collaborativa'}</span> : null}
            {p.role_source === 'auto' ? <span>ruolo automatico</span> : null}{p.removed_remotely_at ? <span>rimossa da Spotify</span> : null}</div>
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
  </>
}

function Vocabulary({ notify }) {
  const [tags, setTags] = useState(null)
  const [name, setName] = useState('')
  const [category, setCategory] = useState('custom')
  const [prompt, setPrompt] = useState('')
  const load = useCallback(() => api('/api/vocabulary').then(d => setTags(d.tags)).catch(err => notify(err.message, 'error')), [notify])
  const list = useListView('settings.vocabulary', tags, { sorts: TAG_SORTS, defaultSort: 'name', filters: TAG_FILTERS,
    text: t => `${t.tag_name} ${t.prompt || ''}` })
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
  // grouped by category unless sorted by category itself (then one flat, ordered list reads better)
  const groups = list.sort === 'category'
    ? { '': list.view }
    : list.view.reduce((acc, t) => ({ ...acc, [t.category]: [...(acc[t.category] || []), t] }), {})
  return <div style={{ display: 'grid', gap: 14 }}>
    <ListTools list={list} sorts={TAG_SORTS} filters={TAG_FILTERS} placeholder="Cerca tag o prompt" label="tag" />
    {list.view.length === 0 ? <div className="empty-inline">Nessun tag con questi filtri.</div> : null}
    {Object.entries(groups).map(([cat, items]) => <div key={cat || 'all'}>
      {cat ? <div className="label" style={{ marginBottom: 6 }}>{cat}</div> : null}
      <div className="vocab">{items.map(t => <button key={t.tag_name} className={`chip ${t.enabled ? '' : 'off'}`} title={t.prompt}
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
  const syncs = useListView('settings.syncs', data?.syncs, { sorts: SYNC_SORTS, defaultSort: 'when', filters: SYNC_FILTERS,
    text: s => `${s.trigger} ${s.status} ${s.error || ''}` })
  const audio = useListView('settings.audio', data?.audio, { sorts: AUDIO_SORTS, defaultSort: 'when', filters: AUDIO_FILTERS,
    text: a => `${a.title} ${a.artists} ${a.error_message || ''}` })
  const conflictTypes = [...new Set(conflicts.map(c => c.conflict_type || c.kind))]
  const conflictFilters = { type: { label: 'Tipo', options: [['', 'Ogni tipo'], ...conflictTypes.map(t => [t, t])], test: (c, v) => (c.conflict_type || c.kind) === v } }
  const conflictList = useListView('settings.conflicts', conflicts, { sorts: CONFLICT_SORTS, defaultSort: 'when', filters: conflictFilters,
    text: c => `${c.track_id} ${JSON.stringify(c.detail || '')}` })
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
    <div>
    <ListTools list={syncs} sorts={SYNC_SORTS} filters={SYNC_FILTERS} placeholder="Cerca nei sync" label="sync" />
    <div className="table scroll">
      <div className="tr head"><span>Sync</span><span>Stato</span><span>Novità</span><span>Quando</span></div>
      {syncs.view.length === 0 ? <div className="tr"><span className="faint">Nessun sync con questi filtri.</span></div> : null}
      {syncs.view.map(s => <div className="tr" key={s.id}>
        <span className="muted">{s.trigger}</span><span className={`state ${s.status === 'completed' ? 'analyzed' : s.status}`}>{s.status}</span>
        <span className="num muted">+{s.new_tracks ?? 0} brani · {s.playlists_changed ?? 0} playlist</span><span className="muted">{fmt.ago(s.completed_at || s.started_at)}</span>
      </div>)}
    </div>
    </div>
    <div>
    <ListTools list={audio} sorts={AUDIO_SORTS} filters={AUDIO_FILTERS} placeholder="Cerca brano o errore" label="analisi audio" />
    <div className="table scroll">
      <div className="tr head"><span>Analisi audio</span><span>Stato</span><span>Tempo · RAM</span><span>Quando</span></div>
      {audio.view.length === 0 ? <div className="tr"><span className="faint">{data.audio.length ? 'Nessuna analisi con questi filtri.' : 'Nessuna analisi ancora'}</span></div> : null}
      {audio.view.map(a => <div className="tr" key={a.track_id}>
        <span className="ellipsis" title={a.error_message || ''}>{a.title} <span className="faint">· {a.artists}</span></span>
        <span className={`state ${a.status}`}>{a.status}</span>
        <span className="num muted">{a.inference_time_ms ? `${(a.inference_time_ms / 1000).toFixed(1)} s` : '—'} · {a.peak_rss_mb ? `${Math.round(a.peak_rss_mb)} MB` : '—'}</span>
        <span className="muted">{fmt.ago(a.updated_at)}</span>
      </div>)}
    </div>
    </div>
    {conflicts.length ? <div>
    <ListTools list={conflictList} sorts={CONFLICT_SORTS} filters={conflictFilters} placeholder="Cerca nei conflitti" label="conflitti" />
    <div className="table scroll">
      <div className="tr head"><span>Conflitti di applicazione</span><span>Tipo</span><span>Dettaglio</span><span>Quando</span></div>
      {conflictList.view.map(c => <div className="tr" key={c.id}>
        <span className="ellipsis">{c.track_id}</span><span className="state failed">{c.conflict_type || c.kind}</span>
        <span className="faint ellipsis">{typeof c.detail === 'object' ? Object.entries(c.detail || {}).map(([k, v]) => `${k}: ${v}`).join(' · ') : String(c.detail)}</span>
        <span className="muted">{fmt.ago(c.created_at)}</span>
      </div>)}
    </div>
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
