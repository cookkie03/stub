import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import FeedbackSettings from './FeedbackSettings.jsx'
import { api, fmt } from './api.js'
import { hueMap } from './deck/hues.js'
import { LoadError } from './LoadError.jsx'
import { Logo } from './Logo.jsx'
import { useMedia } from './useMedia.js'
import { ListTools, useListView } from './ListTools.jsx'
import { PlaylistCover } from './PlaylistCover.jsx'
import { flush, look } from './offline/outbox.js'
import { decisions } from './offline/overlay.js'
import { wipe } from './offline/store.js'
import { undoable, useReloadOnUndo } from './undo.js'

const ROLES = [['target', 'Target'], ['intake', 'Inbox'], ['archive', 'Archive']]
const CATEGORIES = ['genre', 'mood', 'instrument', 'vocal', 'technical', 'custom']
const ROLE_ORDER = { target: 0, intake: 1, archive: 2 }
// Built from the id Spotify itself returned, never from a name; Liked Songs has a fixed address.
const spotifyUrl = p => (p.kind === 'liked' ? 'https://open.spotify.com/collection/tracks' : /^[A-Za-z0-9_-]+$/.test(p.spotify_id || '') ? `https://open.spotify.com/playlist/${p.spotify_id}` : null)
const SETTINGS_TABS = [['playlists', 'Playlists'], ['deck', 'Deck'], ['tags', 'Tags'], ['jobs', 'Jobs'], ['account', 'Account']]
const plName = p => (p.kind === 'liked' ? 'Liked Songs' : p.name)
const ORIGINS = ['mine', 'spotify', 'others']
const ORIGIN_ORDER = { mine: 0, spotify: 1, others: 2 }
// Who is behind a playlist, worded as Spotify words it: names, never our own categories. Yours (and collaborators)
// show their display names, Spotify's own lists say "Spotify", the ones it builds for you "Made for <you> · Spotify".
const people = p => (p.authors?.length ? p.authors : [p.owner]).filter(Boolean).join(', ')
const credit = (p, origin, user) => origin === 'spotify' ? (p.made_for_you ? `Made for ${user} · Spotify` : 'Spotify')
  : origin === 'others' && p.is_owned ? 'Someone else' : people(p)
const sharedBy = p => (p.contributors > 1 ? p.contributors : p.collaborative ? 2 : 0)
// For owned playlists classified by track count, only the listener knows what the playlist is for.
const needsRoleReview = p => p.role_source === 'auto' && p.kind === 'playlist' && p.is_owned && p.origin === 'mine' && !p.removed_remotely_at
const byPlaylistName = new Intl.Collator('en', { sensitivity: 'base', numeric: true })

const PLAYLIST_SORTS = {
  review: { label: 'Needs role review', get: p => needsRoleReview(p) ? 0 : 1,
    tieBreak: (a, b) => byPlaylistName.compare(plName(a), plName(b)) || a.id - b.id },
  name: { label: 'Name', get: plName },
  tracks: { label: 'Tracks', get: p => p.item_total ?? null, dir: 'desc' },
  pending: { label: 'To sort', get: p => p.pending || 0, dir: 'desc' },
  role: { label: 'Role', get: p => ROLE_ORDER[p.role] ?? 9 },
  origin: { label: 'Origin', get: p => ORIGIN_ORDER[p.origin] ?? 9 },
  authors: { label: 'Authors', get: p => p.contributors ?? null, dir: 'desc' },
}
const PLAYLIST_FILTERS = {
  role: { label: 'Filter by role', options: [['', 'All'], ...ROLES], test: (p, v) => p.role === v },
  origin: { label: 'Origin', options: [['', 'Any origin'], ['mine', 'Mine'], ['spotify', 'Spotify for you'], ['others', 'Someone else’s']],
    test: (p, v) => p.origin === v },
  authors: { label: 'Authors', options: [['', 'Any authors'], ['many', 'Several authors'], ['one', 'One author']],
    test: (p, v) => (v === 'many') === Boolean(sharedBy(p)) },
}
const TAG_SORTS = { name: { label: 'Name', get: t => t.tag_name }, category: { label: 'Category', get: t => t.category } }
const TAG_FILTERS = {
  enabled: { label: 'Status', options: [['', 'All'], ['on', 'On'], ['off', 'Off']], test: (t, v) => (v === 'on') === Boolean(t.enabled) },
  category: { label: 'Category', options: [['', 'Any category'], ...CATEGORIES.map(c => [c, c])], test: (t, v) => t.category === v },
}
const SYNC_STATES = [['', 'Any status'], ['completed', 'completed'], ['failed', 'failed'], ['running', 'running']]
const SYNC_SORTS = {
  when: { label: 'Date', get: s => s.started_at, dir: 'desc' },
  news: { label: 'New tracks', get: s => s.new_tracks ?? 0, dir: 'desc' },
  duration: { label: 'Duration', get: s => (s.completed_at ? Date.parse(s.completed_at) - Date.parse(s.started_at) : null), dir: 'desc' },
}
const SYNC_FILTERS = {
  status: { label: 'Status', options: SYNC_STATES, test: (s, v) => s.status === v },
  trigger: { label: 'Trigger', options: [['', 'Any trigger'], ['scheduler', 'scheduled'], ['manual', 'manual']], test: (s, v) => s.trigger === v },
}
const AUDIO_SORTS = {
  when: { label: 'Date', get: a => a.updated_at, dir: 'desc' },
  title: { label: 'Title', get: a => a.title },
  time: { label: 'Time', get: a => a.inference_time_ms ?? null, dir: 'desc' },
  ram: { label: 'RAM', get: a => a.peak_rss_mb ?? null, dir: 'desc' },
}
const AUDIO_FILTERS = {
  status: { label: 'Status', options: [['', 'Any status'], ['analyzed', 'analyzed'], ['unmatched', 'not found'], ['failed', 'errors'], ['streaming', 'analyzing']],
    test: (a, v) => a.status === v },
}
const JOB_NAMES = { sync: 'Library sync', audio: 'Audio analysis', backup: 'Daily backup', proposals: 'Proposals' }
const AUDIO_STATES = { analyzed: 'Analyzed', unmatched: 'Not found', failed: 'Failed', streaming: 'Analyzing', queued: 'Queued' }
const CONFLICTS = { ALREADY_IN_TARGET: 'Already in Target', SNAPSHOT_CHANGED: 'Playlist changed', NOT_OWNED: 'Not your playlist',
  REMOTE_ERROR: 'Spotify error', KEPT_BY_APPROVAL: 'Kept in source', REMOVED_FROM_SOURCE: 'Gone from source', SKIPPED: 'Skipped', RETRY: 'Retried' }
const conflictLine = c => {
  const where = c.playlist_name || c.detail?.target || 'the Target'
  return {
    ALREADY_IN_TARGET: `Already in ${where}, so it was skipped`,
    SNAPSHOT_CHANGED: `${where} changed on Spotify meanwhile; read again and retried`,
    NOT_OWNED: `${where} isn’t yours, so nothing was written`,
    REMOTE_ERROR: `Spotify answered with an error${c.detail?.status ? ` (${c.detail.status})` : ''}; try the apply again`,
    REMOVED_FROM_SOURCE: 'Already gone from its Inbox',
    KEPT_BY_APPROVAL: 'Rejected and due to leave its Inbox, but an approval keeps it there',
  }[c.conflict_type] || 'Skipped during the apply'
}
const BROKEN = new Set(['REMOTE_ERROR', 'NOT_OWNED'])
const CONFLICT_SORTS = { when: { label: 'Date', get: c => c.created_at, dir: 'desc' }, type: { label: 'Type', get: c => c.conflict_type || c.kind } }

function Copyable({ text }) {
  const [done, setDone] = useState(false)
  async function copy() {
    try { await navigator.clipboard.writeText(text); setDone(true); setTimeout(() => setDone(false), 1600) } catch { /* the text stays selectable */ }
  }
  return <span className="copyable"><code>{text}</code>
    <button type="button" className="btn ghost copy" onClick={copy} aria-label={`Copy ${text}`}>{done ? 'Copied' : 'Copy'}</button></span>
}

/* The Spotify app Client ID, set from the UI (D040). First run on Connect, later from Settings. */
function SpotifyAppForm({ app, onSaved, notify, cta = 'Save' }) {
  const [value, setValue] = useState(app?.source === 'app' ? app.client_id : '')
  const [busy, setBusy] = useState(false)
  const valid = /^[0-9a-f]{32}$/i.test(value.trim())
  async function save(e) {
    e.preventDefault()
    setBusy(true)
    try { await api('/api/spotify-app', { method: 'PUT', body: { client_id: value.trim() } }); onSaved() } catch (err) { notify(err.message, 'error') } finally { setBusy(false) }
  }
  return <form className="app-form" onSubmit={save}>
    <label htmlFor="client-id">Client ID</label>
    <input id="client-id" className="field" value={value} onChange={e => setValue(e.target.value)} autoComplete="off" autoCapitalize="off" spellCheck={false}
      placeholder="32 letters and digits" inputMode="text" />
    <button className="btn primary" disabled={busy || !valid}>{cta}</button>
  </form>
}

export function Connect({ session, onConnected, notify }) {
  const [manual, setManual] = useState(null)
  const [pasted, setPasted] = useState('')
  const [busy, setBusy] = useState(false)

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
    <div className="connect-stub" aria-hidden="true"><Logo height={96} id="logo-connect" /></div>
    <h1>Connect Spotify</h1>
    {!session.configured ? <>
      <p className="muted">Stub talks to Spotify through an app of your own. It takes two minutes, once:</p>
      <ol className="steps">
        <li>Open <a href="https://developer.spotify.com/dashboard" target="_blank" rel="noreferrer">developer.spotify.com/dashboard</a> and create an app. Tick <b>Web API</b>.</li>
        {(() => {
          const uris = [...new Set([session.spotify_app?.redirect_uri, session.spotify_app?.manual_redirect_uri].filter(Boolean))]
          return <li>{uris.length > 1 ? 'Add these redirect URIs, exactly:' : 'Add this redirect URI, exactly:'}
            {uris.map(u => <Copyable key={u} text={u} />)}</li>
        })()}
        <li>Copy the app’s Client ID here.</li>
      </ol>
      <SpotifyAppForm app={session.spotify_app} onSaved={onConnected} notify={notify} cta="Continue" />
    </> : <>
      <p className="muted">Stub reads your library and writes to Spotify only when you approve an apply. The token stays in the local database.</p>
      <a className="cta" href="/auth/login">Log in with Spotify</a>
      <details className="manual">
        <summary>Redirect not working from this device?</summary>
        {!manual ? <button type="button" className="btn" onClick={startManual} disabled={busy}>Start manual login</button> : <form onSubmit={completeManual}>
          <ol className="steps">
            <li>Open <a href={manual.auth_url} target="_blank" rel="noreferrer">this link</a> and accept.</li>
            <li>The browser lands on <code>{manual.redirect_uri}</code> and shows an error: that’s expected.</li>
            <li>Copy the full address and paste it here (valid for {Math.round(manual.expires_in / 60)} minutes).</li>
          </ol>
          <div className="paste">
            <input className="field" value={pasted} onChange={e => setPasted(e.target.value)} placeholder="http://127.0.0.1:8090/auth/callback?code=…" aria-label="Callback URL" />
            <button className="btn primary" disabled={busy || !pasted.trim()}>Connect</button>
          </div>
        </form>}
      </details>
    </>}
  </div>
}

/* The global move/copy default (D042): sets every editable Inbox now, and the ones a sync finds later.
   Each playlist's switch below and each track on the deck can still differ. */
function ApplyDefault({ notify, onSaved, move, setMove, rows }) {
  // The tap overwrites each Inbox's own switch, so it can be taken back whole: the default, and every Inbox that differed.
  async function undo(before, inboxes) {
    await api('/api/preferences/apply', { method: 'PUT', body: { move: before } })
    for (const p of inboxes) if (Boolean(p.remove_after_move) !== before) await api(`/api/playlists/${p.id}`, { method: 'PATCH', body: { remove_after_move: Boolean(p.remove_after_move) } })
  }
  async function pick(value) {
    if (value === move) return
    const before = move
    const inboxes = rows.filter(p => p.role === 'intake' && (p.is_owned || p.kind === 'liked'))
    setMove(value)
    try {
      const r = await api('/api/preferences/apply', { method: 'PUT', body: { move: value } })
      const n = r.playlists === 1 ? '1 Inbox' : `${r.playlists} Inboxes`
      const said = value ? `Tracks now leave ${n} on apply` : `Tracks now stay in ${n} too`
      if (before === null) notify(said)
      else undoable(notify, said, () => undo(before, inboxes), 'Undone: every Inbox is as it was', 'Not everything was undone')
      onSaved?.()
    } catch (err) { setMove(before); notify(err.message, 'error') }
  }
  return <div className="apply-default">
    <span className="ad-label">On apply, a track</span>
    <div className="seg" role="group" aria-label="On apply, a track">
      <button type="button" className={move === true ? 'on' : ''} aria-pressed={move === true} onClick={() => pick(true)}>Moves</button>
      <button type="button" className={move === false ? 'on' : ''} aria-pressed={move === false} onClick={() => pick(false)}>Is copied</button>
    </div>
  </div>
}

function Playlists({ notify, onChange, syncVersion }) {
  const [rows, setRows] = useState(/** @type {import('./answers').Playlist[]} */ (null))
  const [failure, setFailure] = useState(null)
  const list = useListView('settings.playlists', rows, { sorts: PLAYLIST_SORTS, defaultSort: 'review', filters: PLAYLIST_FILTERS,
    text: p => `${plName(p)} ${people(p)}` })
  const [user, setUser] = useState('')
  const [move, setMove] = useState(null)  // the global default, which each Inbox's switch is compared with
  const loadVersion = useRef(0)
  const loaded = useRef(false)  // once the list is up, a failed refresh is only a note
  loaded.current = Boolean(rows)
  useEffect(() => { api('/api/preferences').then(d => setMove(d.move_by_default)).catch(() => setMove(true)) }, [])
  const load = useCallback(async (signal, { live = false, quiet = false } = {}) => {
    const version = ++loadVersion.current
    setFailure(null)
    try {
      const data = await api('/api/playlists', { signal, live })
      if (version === loadVersion.current) { setUser(data.user_name); setRows(data.playlists) }
    } catch (err) { if (!signal?.aborted && version === loadVersion.current) { setFailure(err.message); if (loaded.current && !quiet) notify(err.message, 'error') } }
  }, [notify])
  useEffect(() => {
    const request = new AbortController()
    load(request.signal)
    return () => request.abort()
  }, [load, syncVersion])
  useReloadOnUndo(() => {
    load(undefined, { live: true, quiet: true })
    api('/api/preferences', { live: true }).then(d => setMove(d.move_by_default)).catch(() => {})
  })

  // Keep the card under the user's finger after a change. A new sync or list control reapplies the sort.
  const [pin, setPin] = useState(null)
  const [saving, setSaving] = useState(null)
  const previousSync = useRef(syncVersion)
  useEffect(() => { setPin(null) }, [list.sort, list.dir, list.q, list.chosen])
  useEffect(() => {
    if (previousSync.current && syncVersion && previousSync.current !== syncVersion) setPin(null)
    if (syncVersion) previousSync.current = syncVersion
  }, [syncVersion])
  const [only, setOnly] = useState(null)  // the ids waiting when "to review" was pressed: a confirmed one stays in place
  const shown = useMemo(() => {
    const view = only ? list.view.filter(p => only.has(p.id)) : list.view
    return pin ? [...view].sort((a, b) => (pin[a.id] ?? 1e9) - (pin[b.id] ?? 1e9)) : view
  }, [list.view, pin, only])

  async function patch(p, body) {
    if (saving) return
    setSaving(p.id)
    if (body.role || body.origin) setPin(Object.fromEntries(shown.map((r, i) => [r.id, i])))
    try {
      await api(`/api/playlists/${p.id}`, { method: 'PATCH', body })
      await load()
      onChange?.()
      // The values before the tap, with "automatic or set by you". A new credit can move an automatic role with it.
      const role = { role: p.role, role_source: p.role_source }
      const [said, before] = body.role ? [`${plName(p)} is now ${ROLES.find(([v]) => v === body.role)[1]}`, role]
        : body.origin ? [`${plName(p)} is now credited to ${credit(p, body.origin, user)}`, { ...role, origin: p.origin, origin_source: p.origin_source }]
          : [`${plName(p)}: tracks are ${body.remove_after_move ? 'moved out' : 'copied'} on apply`, { remove_after_move: Boolean(p.remove_after_move) }]
      undoable(notify, said, async () => {
        await api(`/api/playlists/${p.id}`, { method: 'PATCH', body: before })
        onChange?.()
      })
    } catch (err) { notify(err.message, 'error') } finally { setSaving(null) }
  }

  const hues = useMemo(() => hueMap((rows || []).filter(p => p.role === 'target')), [rows])
  const phone = useMedia('(max-width: 759px)')
  if (!rows && failure) return <LoadError what="the playlists" message={failure} onRetry={() => load()} />
  if (!rows) return <div className="skeleton" style={{ height: 160 }} />
  const reviewCount = rows.filter(needsRoleReview).length
  return <>
  <ApplyDefault notify={notify} onSaved={load} move={move} setMove={setMove} rows={rows} />
  <ListTools list={list} sorts={PLAYLIST_SORTS} filters={PLAYLIST_FILTERS} placeholder="Search playlists or owners" label="playlist" compact={phone} fold />
  {only ? <button type="button" className="btn role-review" onClick={() => setOnly(null)}>Show all playlists</button>
    : reviewCount ? <button type="button" className="btn role-review" onClick={() => setOnly(new Set(rows.filter(needsRoleReview).map(p => p.id)))}>
      {reviewCount} {reviewCount === 1 ? 'suggested role' : 'suggested roles'} to review</button> : null}
  <ul className="pls" aria-label="Playlists">
    {shown.length === 0 ? <li className="empty-inline">No playlists match these filters.</li> : null}
    {shown.map(p => {
      const editable = p.is_owned || p.kind === 'liked'
      const hue = p.role === 'target' ? hues[p.id] : null
      return <li className="pl" key={p.id}>
        <div className="pl-id">
          <PlaylistCover url={p.image_url} liked={p.kind === 'liked'} size={phone ? 48 : 56} />
          <div className="pl-text">
          <span className="pl-name">{hue ? <span className="pl-band" style={{ background: hue.bg }} aria-hidden="true" /> : null}
            <b className="ellipsis">{plName(p)}</b>
            {spotifyUrl(p) ? <a className="pl-open" href={spotifyUrl(p)} target="_blank" rel="noreferrer"
              aria-label={`Open ${plName(p)} on Spotify`} title="Open on Spotify">
              <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><path d="M6 3H3.5A1.5 1.5 0 0 0 2 4.5v8A1.5 1.5 0 0 0 3.5 14h8a1.5 1.5 0 0 0 1.5-1.5V10M9 2h5v5M14 2 7 9" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" /></svg>
            </a> : null}</span>
          <div className="pl-meta">
            {p.is_owned && p.kind !== 'liked'
              /* The text is drawn under an invisible select: a select cuts a long list of names, text wraps. */
              ? <span className="origin-pick"><span className="origin-shown" aria-hidden="true">{credit(p, p.origin, user)}</span>
                <select className="origin-select" value={p.origin} aria-label={`Credit of ${p.name}`}
                  title={p.origin === 'spotify' ? 'Generated by Spotify: never becomes a Target on its own. Change it if it’s wrong'
                    : p.origin_source === 'auto' ? 'Detected automatically: change it if it’s wrong' : 'Set by you'}
                  onChange={e => patch(p, { origin: e.target.value })}>
                  {ORIGINS.map(v => <option key={v} value={v}>{credit(p, v, user)}</option>)}
                </select></span>
              : <span className="credit">{credit(p, p.origin, user)}{p.kind === 'liked' ? '' : ' · read-only'}</span>}
            {needsRoleReview(p) ? <button type="button" className="btn primary pl-confirm" disabled={saving === p.id}
              onClick={() => patch(p, { role: p.role })} aria-label={`Confirm the suggested role for ${plName(p)}`}>Confirm role</button>
              : p.role_source === 'manual' ? <span className="pl-confirmed">role set by you</span> : null}{p.removed_remotely_at ? <span>removed on Spotify</span> : null}
          </div>
          </div>
        </div>
        <span className="pl-count"><span className="num">{p.item_total ?? '—'}</span>
          {p.pending ? <span className="pending"><span className="num">{p.pending}</span> to sort</span> : <span className="faint">tracks</span>}</span>
        <div className={`seg pl-role ${saving === p.id ? 'saving' : ''}`} role="group" aria-label={`Role of ${p.name}`} aria-busy={saving === p.id}>
          {ROLES.map(([v, l]) => <button type="button" key={v} className={p.role === v ? 'on' : ''} aria-pressed={p.role === v}
            disabled={(v === 'target' && p.kind === 'liked') || saving === p.id} onClick={() => p.role !== v && patch(p, { role: v })}>{l}</button>)}
        </div>
        {p.role === 'intake' ? <label className={`toggle ${!editable ? 'off' : ''}`} title={editable ? 'Whether each track is removed from this playlist once it lands in a Target' : 'Other people’s playlists are never modified'}>
          <input type="checkbox" role="switch" checked={Boolean(p.remove_after_move)} disabled={!editable} aria-label={`Move tracks out of ${p.name} on apply`}
            onChange={e => patch(p, { remove_after_move: e.target.checked })} />
          <span className="track" aria-hidden="true" />
          <span className="tg-text">{editable
            ? <><b>{p.remove_after_move ? (p.kind === 'liked' ? 'Tracks are moved: unliked on apply' : 'Tracks are moved out on apply') : 'Tracks are copied: they stay here'}</b>
              {move === null ? null : <small>{Boolean(p.remove_after_move) === move ? `Same as the default (${move ? 'moved' : 'copied'})` : `Not the default (${move ? 'moved' : 'copied'})`}</small>}</>
            : <b>Tracks are copied: not your playlist</b>}</span>
        </label> : null}
      </li>
    })}
  </ul>
  </>
}

/* What the Deck offers (D053). Only undecided cards come and go: a decision survives any change here. */
function DeckSettings({ notify }) {
  const [prefs, setPrefs] = useState(null)
  const [failure, setFailure] = useState(null)
  const load = useCallback(live => { setFailure(null); api('/api/preferences', { live }).then(setPrefs).catch(err => setFailure(err.message)) }, [])
  useEffect(() => { load() }, [load])
  useReloadOnUndo(() => load(true))
  if (!prefs && failure) return <LoadError what="the Deck settings" message={failure} onRetry={() => load()} />
  if (!prefs) return <div className="skeleton" style={{ height: 80 }} />
  async function pick(choices) {
    if (choices === prefs.choices_per_track) return
    const before = prefs
    setPrefs({ ...prefs, choices_per_track: choices })
    try {
      await api('/api/preferences/choices', { method: 'PUT', body: { choices } })
      undoable(notify, `${choices} ${choices === 1 ? 'Target' : 'Targets'} per track: the deck updates in the background`,
        () => api('/api/preferences/choices', { method: 'PUT', body: { choices: before.choices_per_track } }))
    } catch (err) { setPrefs(before); notify(err.message, 'error') }
  }
  async function reject(change) {
    const next = { scope: prefs.reject_scope, source: prefs.reject_source, ...change }
    const before = prefs
    setPrefs({ ...prefs, reject_scope: next.scope, reject_source: next.source })
    const said = change.scope ? (next.scope === 'track' ? 'Next rejections ignore the track' : 'Next rejections apply to this match only')
      : next.source === 'remove' ? 'A rejected track now leaves its Inbox on apply' : 'A rejected track now stays in its Inbox'
    try {
      await api('/api/preferences/reject', { method: 'PUT', body: next })
      undoable(notify, said, () => api('/api/preferences/reject', { method: 'PUT', body: { scope: before.reject_scope, source: before.reject_source } }))
    } catch (err) { setPrefs(before); notify(err.message, 'error') }
  }
  async function askAgain(months) {
    if (months === prefs.review_after_months) return
    const before = prefs
    setPrefs({ ...prefs, review_after_months: months })
    try {
      await api('/api/preferences/review-after', { method: 'PUT', body: { months } })
      undoable(notify, months ? `Ask again after ${{ 6: '6 months', 12: '1 year', 24: '2 years' }[months]}` : 'Never ask again about tracks you placed',
        () => api('/api/preferences/review-after', { method: 'PUT', body: { months: before.review_after_months } }))
    } catch (err) { setPrefs(before); notify(err.message, 'error') }
  }
  const choice = (key, value, label) => <button type="button" className={prefs[`reject_${key}`] === value ? 'on' : ''}
    aria-pressed={prefs[`reject_${key}`] === value} onClick={() => prefs[`reject_${key}`] !== value && reject({ [key]: value })}>{label}</button>
  return <div className="deck-prefs">
    <div className="pref">
      <span className="ad-label" id="choices-label">Targets proposed for each track</span>
      <div className="seg" role="group" aria-labelledby="choices-label">
        {Array.from({ length: prefs.max_choices }, (_, i) => i + 1).map(n => <button type="button" key={n} className={prefs.choices_per_track === n ? 'on' : ''}
          aria-pressed={prefs.choices_per_track === n} onClick={() => pick(n)}>{n}</button>)}
      </div>
      <p className="muted">Each one is its own card, decided on its own. The deck shows every track’s first choice before any second one.
        This is the most: a track gets fewer when fewer Targets are likely enough.
        Changing this never touches what you have already decided.</p>
    </div>
    <div className="pref">
      <span className="ad-label" id="reject-scope-label">When you reject</span>
      <div className="seg" role="group" aria-labelledby="reject-scope-label">
        {choice('scope', 'proposal', 'This match only')}{choice('scope', 'track', 'Ignore the track')}
      </div>
      <p className="muted">{prefs.reject_scope === 'track' ? 'Stub stops proposing the track, from any Inbox to any Target, until you undo it from the history.'
        : 'The track is not proposed again from that Inbox for that Target. Its other matches stay in the deck.'}</p>
    </div>
    <div className="pref">
      <span className="ad-label" id="reject-source-label">A rejected track</span>
      <div className="seg" role="group" aria-labelledby="reject-source-label">
        {choice('source', 'keep', 'Stays in its Inbox')}{choice('source', 'remove', 'Leaves on apply')}
      </div>
      <p className="muted">{prefs.reject_source === 'remove' ? 'The removal waits in the Apply summary, where you can still cancel it. Playlists that are not yours are never changed.'
        : 'Nothing changes on Spotify.'} You can change both for a single rejection, right after it.</p>
    </div>
    <div className="pref">
      <span className="ad-label" id="review-after-label">Ask again about tracks you placed yourself</span>
      <div className="seg" role="group" aria-labelledby="review-after-label">
        {[[0, 'Never'], [6, '6 months'], [12, '1 year'], [24, '2 years']].map(([n, label]) => <button type="button" key={n}
          className={prefs.review_after_months === n ? 'on' : ''} aria-pressed={prefs.review_after_months === n} onClick={() => askAgain(n)}>{label}</button>)}
      </div>
      <p className="muted">Reviewing a Target skips what you put or confirmed there.{prefs.review_after_months ? ' After this long a track can come up again, only if another Target clearly fits it better. Nothing moves by itself.' : ''}</p>
    </div>
  </div>
}

function Vocabulary({ notify }) {
  const [tags, setTags] = useState(null)
  const [name, setName] = useState('')
  const [category, setCategory] = useState('custom')
  const [prompt, setPrompt] = useState('')
  const [failure, setFailure] = useState(null)
  const loaded = useRef(false)
  loaded.current = Boolean(tags)
  const load = useCallback(({ live = false, quiet = false } = {}) => { setFailure(null); return api('/api/vocabulary', { live }).then(d => setTags(d.tags)).catch(err => { setFailure(err.message); if (loaded.current && !quiet) notify(err.message, 'error') }) }, [notify])
  const list = useListView('settings.vocabulary', tags, { sorts: TAG_SORTS, defaultSort: 'name', filters: TAG_FILTERS,
    text: t => `${t.tag_name} ${t.prompt || ''}` })
  useEffect(() => { load() }, [load])
  useReloadOnUndo(() => load({ live: true, quiet: true }))

  async function save(item) {
    try { await api('/api/vocabulary', { method: 'PUT', body: item }); await load(); return true } catch (err) { notify(err.message, 'error'); return false }
  }
  async function toggle({ tag_name, category, prompt, enabled }) {
    const item = { tag_name, category, prompt, enabled: Boolean(enabled) }
    if (await save({ ...item, enabled: !enabled })) {
      undoable(notify, `${tag_name} is now ${enabled ? 'off' : 'on'}`, () => api('/api/vocabulary', { method: 'PUT', body: item }))
    }
  }
  async function add(e) {
    e.preventDefault()
    await save({ tag_name: name, category, prompt: prompt || undefined, enabled: true })
    setName(''); setPrompt('')
    notify('Tag added: the next analyses will use it')
  }

  if (!tags && failure) return <LoadError what="the tags" message={failure} onRetry={() => load()} />
  if (!tags) return <div className="skeleton" style={{ height: 120 }} />
  // grouped by category unless sorted by category itself (then one flat, ordered list reads better)
  const groups = list.sort === 'category'
    ? { '': list.view }
    : list.view.reduce((acc, t) => ({ ...acc, [t.category]: [...(acc[t.category] || []), t] }), {})
  return <div className="vocab-wrap">
    <ListTools list={list} sorts={TAG_SORTS} filters={TAG_FILTERS} placeholder="Search tags or prompts" label="tag" />
    {list.view.length === 0 ? <div className="empty-inline">No tags match these filters.</div> : null}
    {Object.entries(groups).map(([cat, items]) => <div key={cat || 'all'}>
      {cat ? <h3 className="cat">{cat[0].toUpperCase() + cat.slice(1)}</h3> : null}
      <div className="vocab">{items.map(t => <button key={t.tag_name} className={`chip ${t.enabled ? '' : 'off'}`} title={t.prompt}
        aria-pressed={Boolean(t.enabled)} onClick={() => toggle(t)}>{t.tag_name}</button>)}</div>
    </div>)}
    <form className="add-tag" onSubmit={add}>
      <input className="field" placeholder="New tag" value={name} onChange={e => setName(e.target.value)} aria-label="Tag name" />
      <select className="field" value={category} onChange={e => setCategory(e.target.value)} aria-label="Category">
        {CATEGORIES.map(c => <option key={c} value={c}>{c[0].toUpperCase() + c.slice(1)}</option>)}</select>
      <input className="field prompt" placeholder="What it sounds like (optional)" value={prompt} onChange={e => setPrompt(e.target.value)} aria-label="What it sounds like" />
      <button className="btn primary" disabled={!name.trim()}>Add</button>
    </form>
  </div>
}

function Jobs() {
  const [data, setData] = useState(null)
  const [conflicts, setConflicts] = useState([])
  const syncs = useListView('settings.syncs', data?.syncs, { sorts: SYNC_SORTS, defaultSort: 'when', filters: SYNC_FILTERS,
    text: s => `${s.trigger} ${s.status} ${s.error || ''}` })
  const audio = useListView('settings.audio', data?.audio, { sorts: AUDIO_SORTS, defaultSort: 'when', filters: AUDIO_FILTERS,
    text: a => `${a.title} ${a.artists} ${a.error_message || ''}` })
  const conflictTypes = [...new Set(conflicts.map(c => c.conflict_type || c.kind))]
  const conflictFilters = { type: { label: 'Type', options: [['', 'Any type'], ...conflictTypes.map(t => [t, CONFLICTS[t] || t])], test: (c, v) => (c.conflict_type || c.kind) === v } }
  const conflictList = useListView('settings.conflicts', conflicts, { sorts: CONFLICT_SORTS, defaultSort: 'when', filters: conflictFilters,
    text: c => `${c.title || ''} ${c.artists || ''} ${c.playlist_name || ''} ${c.conflict_type}` })
  const [failure, setFailure] = useState(null)
  const load = useCallback(() => Promise.all([api('/api/jobs'), api('/api/conflicts?limit=20')])
    .then(([j, c]) => { setFailure(null); setData(j); setConflicts(c.conflicts) }).catch(err => setFailure(err.message)), [])
  useEffect(() => {
    load()
    const timer = setInterval(load, 15000)
    return () => clearInterval(timer)
  }, [load])
  if (!data && failure) return <LoadError what="the jobs" message={failure} onRetry={load} />
  if (!data) return <div className="skeleton" style={{ height: 120 }} />
  const jobs = data.scheduler?.jobs || {}
  const failing = s => s.last_error && (!s.last_ok || s.last_error_at > s.last_ok)
  return <div className="jobs-wrap">
    <ul className="jobs">
      {Object.keys(jobs).length === 0 ? <li className="job"><span className="dot" /><b>Automatic jobs are off</b><span className="faint">Switched off on the server</span></li> : null}
      {Object.entries(jobs).map(([name, s]) => <li className="job" key={name}>
        <span className={`dot ${s.running ? 'busy' : failing(s) ? 'err' : 'ok'}`} aria-hidden="true" />
        <b>{JOB_NAMES[name] || name}</b>
        <span className="muted">{s.running ? 'running now' : failing(s) ? 'failed' : `ok ${fmt.ago(s.last_ok)}`}</span>
        {failing(s) ? <span className="job-err" title={s.last_error}>{s.last_error}</span> : null}
      </li>)}
    </ul>

    <div className="log-block">
      <h3>Syncs</h3>
      <ListTools list={syncs} sorts={SYNC_SORTS} filters={SYNC_FILTERS} placeholder="Search syncs" label="sync" compact />
      <ul className="log">
        {syncs.view.length === 0 ? <li className="empty-inline">No syncs match these filters.</li> : null}
        {syncs.view.map(s => <li key={s.id}>
          <span className="log-main"><b>{s.trigger === 'scheduler' ? 'Scheduled' : 'Manual'}</b>
            <span className="muted"><span className="num">+{s.new_tracks ?? 0}</span> tracks · <span className="num">{s.playlists_changed ?? 0}</span> playlists</span></span>
          <span className={`state ${s.status === 'completed' ? 'analyzed' : s.status}`}>{s.status === 'completed' ? 'Done' : s.status}</span>
          <span className="muted when">{fmt.ago(s.completed_at || s.started_at)}</span>
        </li>)}
      </ul>
    </div>

    <div className="log-block">
      <h3>Audio analyses</h3>
      <ListTools list={audio} sorts={AUDIO_SORTS} filters={AUDIO_FILTERS} placeholder="Search tracks or errors" label="audio analyses" compact />
      <ul className="log">
        {audio.view.length === 0 ? <li className="empty-inline">{data.audio.length ? 'No analyses match these filters.' : 'No analyses yet'}</li> : null}
        {audio.view.map(a => <li key={a.track_id} title={a.error_message || ''}>
          <span className="log-main"><b className="ellipsis">{a.title}</b>
            <span className="muted ellipsis">{a.artists} · <span className="num">{a.inference_time_ms ? `${(a.inference_time_ms / 1000).toFixed(1)} s` : '—'}</span> · <span className="num">{a.peak_rss_mb ? `${Math.round(a.peak_rss_mb)} MB peak` : '—'}</span></span></span>
          <span className={`state ${a.status}`}>{AUDIO_STATES[a.status] || a.status}</span>
          <span className="muted when">{fmt.ago(a.updated_at)}</span>
        </li>)}
      </ul>
    </div>

    {conflicts.length ? <div className="log-block">
      <h3>Apply conflicts</h3>
      <ListTools list={conflictList} sorts={CONFLICT_SORTS} filters={conflictFilters} placeholder="Search conflicts" label="conflicts" compact />
      <ul className="log">
        {conflictList.view.map(c => <li key={c.id}>
          <span className="log-main"><b className="ellipsis">{c.title ? `${c.title} · ${c.artists}` : c.playlist_name || 'A playlist'}</b>
            <span className="muted">{conflictLine(c)}</span></span>
          <span className={`state ${BROKEN.has(c.conflict_type) ? 'failed' : 'conflict'}`}>{CONFLICTS[c.conflict_type] || c.conflict_type || c.kind}</span>
          <span className="muted when">{fmt.ago(c.created_at)}</span>
        </li>)}
      </ul>
    </div> : null}
  </div>
}

export default function Settings({ notify, session, onChange, syncVersion }) {
  async function logout() {
    await flush()
    const left = await look()
    const n = decisions(left.waiting).length + left.refused.length
    if (n && !window.confirm(`${n === 1 ? '1 decision was' : `${n} decisions were`} not saved yet. Log out and lose ${n === 1 ? 'it' : 'them'}?`)) return
    try { await api('/auth/logout', { method: 'POST' }) } catch (err) { notify(`Still logged in. ${err.message}`, 'error'); return }
    await wipe().catch(() => {})
    window.location.reload()
  }
  const [tab, setTab] = useState(() => {
    try { const t = localStorage.getItem('curator.settings.tab'); return SETTINGS_TABS.some(([id]) => id === t) ? t : 'playlists' } catch { return 'playlists' }
  })
  const choose = id => { setTab(id); try { localStorage.setItem('curator.settings.tab', id) } catch { /* private mode */ } }
  function onKeys(e) {  // arrow keys, Home and End move between tabs, as on any tablist
    const i = SETTINGS_TABS.findIndex(([id]) => id === tab)
    const next = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: SETTINGS_TABS.length - 1 }[e.key]
    if (next === undefined) return
    e.preventDefault()
    const id = SETTINGS_TABS[(next + SETTINGS_TABS.length) % SETTINGS_TABS.length][0]
    choose(id)
    document.getElementById(`stab-${id}`)?.focus()
  }
  return <div className="settings">
    <div className="subtabs" role="tablist" aria-label="Settings sections" onKeyDown={onKeys}>
      {SETTINGS_TABS.map(([id, label]) => <button type="button" key={id} id={`stab-${id}`} role="tab" aria-selected={tab === id}
        aria-controls={`spanel-${id}`} tabIndex={tab === id ? 0 : -1} className={tab === id ? 'on' : ''} onClick={() => choose(id)}>{label}</button>)}
    </div>
    {tab === 'playlists' ? <section id="spanel-playlists" role="tabpanel" aria-labelledby="stab-playlists">
      <h2>Playlists and roles</h2>
      <p className="lede">Inboxes get sorted, Targets receive the tracks. Spotify lets Stub take tracks out of your own playlists and Liked Songs only; from the rest it copies.</p>
      <Playlists notify={notify} onChange={onChange} syncVersion={syncVersion} />
    </section> : null}
    {tab === 'deck' ? <section id="spanel-deck" role="tabpanel" aria-labelledby="stab-deck">
      <h2>Deck</h2>
      <p className="lede">How many Targets Stub suggests for a track, what a rejection does, and when a track you placed can come up again.</p>
      <DeckSettings notify={notify} />
      <FeedbackSettings notify={notify} />
    </section> : null}
    {tab === 'tags' ? <section id="spanel-tags" role="tabpanel" aria-labelledby="stab-tags">
      <h2>Tag vocabulary</h2>
      <p className="lede">Labels Stub listens for in every track. Tap one to turn it on or off; the description tells it what the sound is like.</p>
      <Vocabulary notify={notify} />
    </section> : null}
    {tab === 'jobs' ? <section id="spanel-jobs" role="tabpanel" aria-labelledby="stab-jobs">
      <h2>Background jobs</h2>
      <p className="lede">Sync every 30 minutes, audio analysis one track at a time, daily backup at 04:00.</p>
      <Jobs />
    </section> : null}
    {tab === 'account' ? <section id="spanel-account" role="tabpanel" aria-labelledby="stab-account">
      <h2>Account</h2>
      <div className="account">
        <p>{session?.user ? <>Connected as <b>{session.user.display_name || session.user.spotify_id}</b></> : 'No account connected.'}</p>
        <button type="button" className="btn" onClick={logout}>Log out</button>
      </div>
      {session?.spotify_app ? <details className="manual app-details">
        <summary>Spotify app</summary>
        {session.spotify_app.source === 'env' ? <p className="muted">The Client ID is pinned by the server’s <code>SPOTIFY_CLIENT_ID</code> variable.</p> : <>
          <p className="muted">The app this Stub logs in with. Its redirect URIs must include <Copyable text={session.spotify_app.redirect_uri} /></p>
          <SpotifyAppForm app={session.spotify_app} onSaved={() => { notify('Client ID saved'); onChange?.() }} notify={notify} />
        </>}
      </details> : null}
    </section> : null}
  </div>
}
