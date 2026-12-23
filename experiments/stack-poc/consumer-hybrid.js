// What a Library row reads, in plain JavaScript as in src/, checked against the types generated from FastAPI.
/** @typedef {import('./schema.d.ts').components['schemas']['TrackPage']} TrackPage */
/** @typedef {import('./schema.d.ts').paths['/typed/tracks']['get']['parameters']['query']} TrackQuery */

/** @param {TrackQuery} query @returns {Promise<TrackPage>} */
export async function tracks(query) {
  const p = new URLSearchParams()
  for (const [key, value] of Object.entries(query ?? {})) for (const v of [value].flat()) if (v != null) p.append(key, String(v))
  return (await fetch(`/typed/tracks?${p}`)).json()
}

export async function rows() {
  const page = await tracks({ sort: 'bpm', dir: 'desc', curation: ['pending'] })
  return page.tracks.map(t => `${t.title} ${t.bpm?.toFixed(1) ?? '—'} ${t.curation_status === 'none' ? '' : t.curation_status} ${t.tags.join(', ')}`)
}
