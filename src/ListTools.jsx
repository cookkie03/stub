import { useCallback, useEffect, useMemo, useState } from 'react'

// Sorting and filtering for every list in the app: one control, one behaviour.
// Client-side lists use useListView; server-side lists (queue, library) drive <ListTools> with their own state.

export function usePersisted(key, initial) {
  const storageKey = `curator.list.${key}`
  const [value, setValue] = useState(() => {
    try {
      const raw = localStorage.getItem(storageKey)
      return raw === null ? initial : JSON.parse(raw)
    } catch { return initial }
  })
  useEffect(() => {
    try { localStorage.setItem(storageKey, JSON.stringify(value)) } catch { /* private mode: keep it in memory */ }
  }, [storageKey, value])
  return [value, setValue]
}

const collator = new Intl.Collator('en', { sensitivity: 'base', numeric: true })

function compare(a, b) {
  const na = a === null || a === undefined || a === ''
  const nb = b === null || b === undefined || b === ''
  if (na || nb) return na === nb ? 0 : na ? 1 : -1
  if (typeof a === 'number' && typeof b === 'number') return a - b
  return collator.compare(String(a), String(b))
}

/** Sort/direction state shared by client- and server-side lists; picking the active column again flips it. */
export function useSortState(id, sorts, defaultSort) {
  const [sort, setSortKey] = usePersisted(`${id}.sort`, defaultSort)
  const [dir, setDir] = usePersisted(`${id}.dir`, sorts[defaultSort]?.dir || 'asc')
  const active = sorts[sort] ? sort : defaultSort
  const setSort = useCallback(key => {
    if (key === active) setDir(d => (d === 'asc' ? 'desc' : 'asc'))
    else { setSortKey(key); setDir(sorts[key]?.dir || 'asc') }
  }, [active, sorts, setSortKey, setDir])
  const flip = useCallback(() => setDir(d => (d === 'asc' ? 'desc' : 'asc')), [setDir])
  return { sort: active, dir, setSort, flip }
}

/**
 * items -> filtered, sorted view.
 * sorts:   { key: { label, get(item), dir? } }   (dir = default direction for that key)
 * filters: { group: { label, options: [[value, label]], test(item, value) } }   ('' = no filter)
 * text:    item -> searchable string
 */
export function useListView(id, items, { sorts, defaultSort, filters = {}, text }) {
  const [q, setQ] = useState('')
  const sortState = useSortState(id, sorts, defaultSort)
  const [chosen, setChosen] = usePersisted(`${id}.filters`, {})
  const setFilter = useCallback((group, value) => setChosen(c => ({ ...c, [group]: value })), [setChosen])
  const { sort, dir } = sortState

  const view = useMemo(() => {
    let out = items || []
    const needle = q.trim().toLowerCase()
    if (needle && text) out = out.filter(it => text(it).toLowerCase().includes(needle))
    for (const [group, spec] of Object.entries(filters)) {
      const value = chosen[group]
      if (value) out = out.filter(it => spec.test(it, value))
    }
    const get = sorts[sort]?.get
    if (get) {
      const sign = dir === 'desc' ? -1 : 1
      const { tieBreak } = sorts[sort]
      out = [...out].sort((a, b) => {
        const va = get(a), vb = get(b)
        const empty = va === null || va === undefined || va === '' || vb === null || vb === undefined || vb === ''
        const order = empty ? compare(va, vb) : sign * compare(va, vb) // empty values stay last in both directions
        return order || tieBreak?.(a, b) || 0
      })
    }
    return out
  }, [items, q, text, filters, chosen, sorts, sort, dir])

  const active = Boolean(q.trim()) || Object.keys(filters).some(g => chosen[g])
  const reset = useCallback(() => { setQ(''); setChosen({}) }, [setChosen])
  return { view, q, setQ, ...sortState, chosen, setFilter, active, reset, total: (items || []).length }
}

export function SortArrow({ dir, size = 12 }) {
  return <svg width={size} height={size} viewBox="0 0 12 12" aria-hidden="true" style={{ transform: dir === 'desc' ? 'scaleY(-1)' : undefined }}>
    <path d="M6 1.5v9M2.5 5 6 1.5 9.5 5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
}

/** Sort field + direction toggle; also used on its own by the Library's filter sheet. Without `flip` there is no direction. */
export function SortControl({ list, sorts, label = 'Sort by' }) {
  return <div className="lt-sort">
    <select className="field" value={list.sort} onChange={e => list.setSort(e.target.value)} aria-label={label}>
      {Object.entries(sorts).map(([key, s]) => <option key={key} value={key}>{s.label}</option>)}
    </select>
    {list.flip && <button type="button" className="btn lt-dir" onClick={list.flip} aria-label={list.dir === 'asc' ? 'Ascending: reverse' : 'Descending: reverse'}
      title={list.dir === 'asc' ? 'Ascending' : 'Descending'}>
      <SortArrow dir={list.dir} />
    </button>}
  </div>
}

/**
 * The control. `list` is a useListView result, or any object with the same fields for server-side lists.
 * @param {{ list: any, sorts: any, filters?: any, placeholder?: string, compact?: boolean, fold?: boolean, count?: number, total?: number,
 *   label?: string }} props
 */
export function ListTools({ list, sorts, filters = {}, placeholder = 'Filter', compact = false, fold = false, count, total, label }) {
  // `fold`: the filters wait behind one button, which says how many are on.
  const [open, setOpen] = useState(false)
  const on = Object.keys(filters).filter(g => list.chosen[g]).length
  const shown = count ?? list.view?.length ?? 0
  const all = total ?? list.total ?? shown
  const groups = Object.entries(filters).map(([group, spec]) => spec.options.length <= 4 && !compact
      ? <div key={group} className="segmented" role="group" aria-label={spec.label}>
        {spec.options.map(([v, l]) => <button key={v} type="button" className={(list.chosen[group] || '') === v ? 'on' : ''}
          aria-pressed={(list.chosen[group] || '') === v} onClick={() => list.setFilter(group, v)}>{l}</button>)}
      </div>
      : <select key={group} className="field lt-select" value={list.chosen[group] || ''} onChange={e => list.setFilter(group, e.target.value)} aria-label={spec.label}>
        {spec.options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>)
  return <div className={`listtools ${compact ? 'compact' : ''}`} role="search" aria-label={label ? `Sort and filter ${label}` : undefined}>
    <input className="field lt-search" type="search" placeholder={placeholder} value={list.q} aria-label={`Search${label ? ` ${label}` : ''}`}
      onChange={e => list.setQ(e.target.value)} onKeyDown={e => { if (e.key === 'Escape') { e.currentTarget.blur(); list.setQ('') } }} />
    <SortControl list={list} sorts={sorts} />
    {fold ? <button type="button" className={`btn lt-filter ${on ? 'on' : ''}`} aria-expanded={open} onClick={() => setOpen(v => !v)}>Filters{on ? <span className="num">{on}</span> : null}</button> : null}
    {fold && open ? <div className="lt-group">{groups}</div> : fold ? null : groups}
    {compact && !list.active ? null : <span className="lt-count num faint">{list.active ? `${shown.toLocaleString('en-US')} / ${all.toLocaleString('en-US')}` : all.toLocaleString('en-US')}
      {list.active ? <button type="button" className="lt-reset" onClick={list.reset} aria-label="Clear filters">
        <svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M6.5 6.5l11 11M17.5 6.5l-11 11" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" /></svg></button> : null}</span>}
  </div>
}
