// The same row, checked against the types Hono infers from server.ts.
import { client } from './client.ts'

export async function rows() {
  const response = await client.typed.tracks.$get({ query: { sort: 'bpm', dir: 'desc', curation: ['pending'] } })
  if (!response.ok) throw new Error(String(response.status))
  const page = await response.json()
  return page.tracks.map(t => `${t.title} ${t.bpm?.toFixed(1) ?? '—'} ${t.curation_status === 'none' ? '' : t.curation_status} ${t.tags.join(', ')}`)
}
