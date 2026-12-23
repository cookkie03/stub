import { useEffect, useId, useState } from 'react'
import { api } from './api.js'
import { IconCheck, IconChevron, IconSearch } from './icons.jsx'
import { CURATION, ROLES, SORTS, STATES, summary } from './libraryQuery.js'
import { SortControl } from './ListTools.jsx'
import { PlaylistCover } from './PlaylistCover.jsx'

// The Library's sort and filter sheet. Every option comes from the library itself, counted by the server under
// the other active filters (D048), so a choice that would lead nowhere shows as such before it is made.

const KEYS = ['A', 'B'].flatMap(letter => Array.from({ length: 12 }, (_, i) => `${i + 1}${letter}`))
const count = n => n.toLocaleString('en-US')

function focusFilterHeading(el) {
  if (el) requestAnimationFrame(() => { if (el.isConnected) el.focus({ preventScroll: true }) })
}

/** One facet's options for the current filters. The last answer stays up while the next one loads. */
function useFacet(facet, params, find = '') {
  const [state, setState] = useState({ options: /** @type {import('./answers').FacetOptions['options'] | null} */ (null), total: 0, error: false })
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    const request = new AbortController()
    const query = new URLSearchParams(params)
    if (find.trim()) query.set('find', find.trim())
    const timer = setTimeout(() => {
      api(`/api/library/facets/${facet}?${query}`, { signal: request.signal })
        .then(d => setState({ options: d.options, total: d.total, error: false }))
        .catch(() => { if (!request.signal.aborted) setState(s => ({ ...s, error: true })) })
    }, find ? 200 : 0)
    return () => { clearTimeout(timer); request.abort() }
  }, [facet, params, find, attempt])
  return { ...state, retry: () => setAttempt(n => n + 1) }
}

/** @param {{ label: string, hideLabel?: boolean, children: any }} props */
function Group({ label, hideLabel, children }) {
  return <div className="fgroup" role="group" aria-label={label}>{hideLabel ? null : <span className="flabel">{label}</span>}{children}</div>
}

function Range({ label, unit, name, min, max, onChange }) {
  const field = (value, key, placeholder, aria) => <input className="field" inputMode="decimal" placeholder={placeholder} aria-label={aria} value={value}
    onChange={e => onChange(key, e.target.value.replace(/,/g, '.').replace(/[^\d.]/g, '').replace(/(\..*)\./g, '$1'))} />
  return <Group label={label}>
    <div className="frow">
      {field(min, 'Min', 'From', `Minimum ${name}`)}
      <span className="faint">–</span>
      {field(max, 'Max', 'To', `Maximum ${name}`)}
      <span className="unit">{unit}</span>
    </div>
  </Group>
}

/**
 * A short, fixed set of values, all in sight. Those with no track left step back but keep their place.
 * @param {{ label: string, hideLabel?: boolean, facet: string, params: string, options: [string, string][], selected: string[],
 *   onToggle: (value: string) => void, className?: string }} props
 */
function Toggles({ label, hideLabel, facet, params, options, selected, onToggle, className = 'ftogs' }) {
  const { options: found } = useFacet(facet, params)
  const counts = found && Object.fromEntries(found.map(o => [o.value, o.count]))
  return <Group label={label} hideLabel={hideLabel}>
    <div className={className}>
      {options.map(([value, text]) => {
        const on = selected.includes(value), n = counts ? counts[value] || 0 : null
        return <button type="button" key={value} className={`ftog ${on ? 'on' : ''}`} aria-pressed={on} disabled={n === 0 && !on}
          onClick={() => onToggle(value)}>{text}{n !== null && className === 'ftogs' ? <span className="num">{count(n)}</span> : null}</button>
      })}
    </div>
  </Group>
}

/**
 * An open-ended set (artists, albums, tags…): folded to one row, searchable once open. `children` take the place of its list.
 * @param {{ label: string, selected: string[], plural?: string, facet?: string, params?: string, onToggle?: (value: string) => void,
 *   nameOf?: (value: string) => string, exclude?: Set<string>, children?: any }} props
 */
function Picker({ label, plural, facet, params, selected, onToggle, nameOf, exclude, children }) {
  const [open, setOpen] = useState(false)
  const id = useId()
  const chosen = summary(selected, nameOf)
  return <div className="picker">
    <button type="button" className="picker-head" aria-expanded={open} aria-controls={id} onClick={() => setOpen(v => !v)}>
      <span className="flabel">{label}</span>
      <span className={`picker-sum ${chosen ? 'on' : ''}`}>{chosen || 'Any'}</span>
      <IconChevron size={18} />
    </button>
    <div id={id} hidden={!open}>
      {open ? children || <PickerList {...{ plural, facet, params, selected, onToggle, nameOf, exclude }} /> : null}
    </div>
  </div>
}

function PickerList({ plural, facet, params, selected, onToggle, nameOf = v => v, exclude }) {
  const [find, setFind] = useState('')
  const { options, total, error, retry } = useFacet(facet, params, find)
  // What was chosen when the list opened leads it, so it can be undone without searching; later picks stay where they are.
  const [pinned] = useState(selected)
  const known = Object.fromEntries((options || []).map(o => [o.value, o]))
  const lead = find.trim() ? [] : pinned.map(value => known[value] || { value, label: nameOf(value), count: null })
  const rest = (options || []).filter(o => !(exclude?.has(o.value)) && !lead.some(l => l.value === o.value))
  const rows = [...lead, ...rest]
  return <div className="picker-body">
    <label className="picker-find"><IconSearch size={16} />
      <input type="search" value={find} onChange={e => setFind(e.target.value)} placeholder={`Find in ${plural}`} aria-label={`Find in ${plural}`} enterKeyHint="search" /></label>
    {error ? <p className="picker-note" role="alert">Couldn’t load the {plural}. <button type="button" className="btn" onClick={retry}>Retry</button></p>
      : options === null ? <div className="picker-list" aria-busy="true">{[62, 48, 70].map(w => <div key={w} className="opt"><span className="skeleton" style={{ height: 14, width: `${w}%` }} /></div>)}</div>
        : !rows.length ? <p className="picker-note">{find.trim() ? `No ${plural} match “${find.trim()}”.` : `No ${plural} among these tracks.`}</p>
          : <div className="picker-list" role="group" aria-label={plural}>
            {rows.map(o => {
              const on = selected.includes(o.value)
              return <button type="button" key={o.value} className={`opt ${on ? 'on' : ''}`} aria-pressed={on} onClick={() => onToggle(o.value)}>
                <span className="tick" aria-hidden="true">{on ? <IconCheck size={14} /> : null}</span>
                <span className="opt-name">{o.label}{o.detail && o.detail !== o.label ? <small>{o.detail}</small> : null}</span>
                <span className="num">{o.count === null ? '' : count(o.count)}</span>
              </button>
            })}
            {total > options.length ? <p className="picker-note">{count(options.length)} of {count(total)} {plural}. Type to find the others.</p> : null}
          </div>}
  </div>
}

/** @param {{ targets: import('./answers').Target[], [prop: string]: any }} props */
function TargetBands({ targets, hues, params, selected, onToggle }) {
  const { options } = useFacet('playlist', params)
  const counts = options && Object.fromEntries(options.map(o => [o.value, o.count]))
  return <div className="fbands" role="group" aria-label="Target playlists">
    {targets.map(t => {
      const value = String(t.id), on = selected.includes(value), n = counts ? counts[value] || 0 : null
      return <button type="button" key={t.id} className={`fband ${on ? 'on' : ''}`} aria-pressed={on} disabled={n === 0 && !on}
        style={{ '--hue': hues[t.id]?.bg, '--hue-ink': hues[t.id]?.ink }} onClick={() => onToggle(value)}>
        <i aria-hidden="true" /><PlaylistCover url={t.image_url} size={26} />{t.name}{n !== null ? <span className="num">{count(n)}</span> : null}</button>
    })}
  </div>
}

/** @param {{ targets: import('./answers').Target[], [prop: string]: any }} props */
export default function LibraryFilters({ f, set, params, targets, hues, playlistName, total, sortState, thenState, onClear, onDone }) {
  const toggle = key => value => set(key, f[key].includes(value) ? f[key].filter(v => v !== value) : [...f[key], value])
  const list = key => ({ facet: key, params, selected: f[key], onToggle: toggle(key) })
  const targetIds = new Set(targets.map(t => String(t.id)))
  const { [sortState.sort]: _, ...otherSorts } = SORTS
  return <div className="sheet-body filters-body">
    {/* Focus the title, not the first field: on a phone a focused field opens the keyboard over the sheet. */}
    <h2 tabIndex={-1} ref={focusFilterHeading}>Sort and filter</h2>
    <div className="fsorts">
      <div className="fgroup lib-sort"><span className="flabel" aria-hidden="true">Sort by</span><SortControl list={sortState} sorts={SORTS} /></div>
      <div className="fgroup lib-sort"><span className="flabel" aria-hidden="true">Then by</span><SortControl label="Then by" list={thenState} sorts={{ '': { label: 'Nothing else' }, ...otherSorts }} /></div>
    </div>
    <div className="pickers">
      <Picker label="Genre" plural="genres" {...list('genre')} />
      <Picker label="Mood" plural="moods" {...list('mood')} />
      <Picker label="Other tags" plural="tags" {...list('tag')} />
      <Picker label="Artist" plural="artists" {...list('artist')} />
      <Picker label="Decade" plural="decades" {...list('decade')} />
      <Picker label="Album" plural="albums" {...list('album')} />
      <Picker label="Camelot keys" selected={f.camelot}>
        <div className="picker-body"><Toggles label="Camelot keys" hideLabel className="fkeys" options={KEYS.map(k => /** @type {[string, string]} */ ([k, k]))} {...list('camelot')} /></div>
      </Picker>
    </div>
    <Range label="Tempo" unit="BPM" name="BPM" min={f.bpmMin} max={f.bpmMax} onChange={(end, v) => set(`bpm${end}`, v)} />
    <Group label="Playlist role">
      <div className="seg">
        {ROLES.map(([v, l]) => <button type="button" key={v} className={f.role === v ? 'on' : ''} aria-pressed={f.role === v} onClick={() => set('role', v)}>{l}</button>)}
      </div>
    </Group>
    <Group label="Playlist">
      {targets.length ? <TargetBands targets={targets} hues={hues} params={params} selected={f.playlist} onToggle={toggle('playlist')} /> : null}
      <div className="pickers"><Picker label={targets.length ? 'Other playlists' : 'Playlists'} plural="playlists" {...list('playlist')}
        selected={f.playlist.filter(id => !targetIds.has(id))} nameOf={playlistName} exclude={targetIds} /></div>
    </Group>
    <Toggles label="Curation" options={Object.entries(CURATION)} {...list('curation')} />
    <Toggles label="Analysis" options={Object.entries(STATES)} {...list('analysis')} />
    <Range label="Length" unit="MIN" name="length" min={f.lenMin} max={f.lenMax} onChange={(end, v) => set(`len${end}`, v)} />
    <div className="filters-foot">
      <button type="button" className="btn ghost" onClick={onClear}>Clear all</button>
      <button type="button" className="cta" onClick={onDone}>{total === null ? 'Show tracks' : `Show ${count(total)} ${total === 1 ? 'track' : 'tracks'}`}</button>
    </div>
  </div>
}
