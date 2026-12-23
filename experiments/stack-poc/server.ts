// TypeScript option: the same Library slice on Node, Hono and node:sqlite, ported from backend/app/track_query.py.
//   node server.ts DATA_DIR PORT
import { DatabaseSync, type SQLInputValue } from 'node:sqlite'
import { serve } from '@hono/node-server'
import { zValidator } from '@hono/zod-validator'
import { Hono } from 'hono'
import { z } from 'zod'

const [dataDir, port] = process.argv.slice(2)

const list = <T extends z.ZodType>(item: T) => z.union([z.array(item), item.transform(v => [v])]).optional().transform(v => (v ?? []) as z.output<T>[])
const num = z.coerce.number().optional()
const int = z.coerce.number().int().optional()
const CurationState = z.enum(['pending', 'approved', 'rejected', 'applied', 'skipped', 'none'])
const AnalysisState = z.enum(['analyzed', 'queued', 'streaming', 'failed', 'unmatched', 'none'])
const TrackQuery = z.object({
  q: z.string().default(''),
  bpm_min: num, bpm_max: num, duration_min: int, duration_max: int,
  camelot: list(z.string()), genre: list(z.string()), mood: list(z.string()), tag: list(z.string()),
  artist: list(z.string()), album: list(z.string()), playlist: list(z.coerce.number().int()),
  role: list(z.enum(['target', 'intake', 'archive'])), analysis: list(AnalysisState), curation: list(CurationState),
  sort: z.string().default('title'), dir: z.enum(['asc', 'desc']).optional(),
  then: z.string().optional(), then_dir: z.enum(['asc', 'desc']).optional(),
  limit: z.coerce.number().int().min(1).max(500).default(100), offset: z.coerce.number().int().min(0).default(0),
})
type Query = z.infer<typeof TrackQuery>

const BASE = 'FROM tracks t LEFT JOIN track_audio_features f ON f.track_id=t.id LEFT JOIN audio_analysis_runs r ON r.track_id=t.id'
const CURATION = `COALESCE((SELECT c.status FROM proposals c WHERE c.track_id=t.id AND c.spotify_user_id=? AND c.kind='intake'
  ORDER BY CASE c.status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 WHEN 'rejected' THEN 2 WHEN 'applied' THEN 3 ELSE 4 END LIMIT 1), 'none')`
const ADDED_AT = `(SELECT MAX(i.added_at) FROM playlist_items i JOIN playlists p ON p.id=i.playlist_id WHERE i.track_id=t.id AND p.spotify_user_id=?)`
const rank = (expr: string, ...states: string[]) => `CASE ${expr} ${states.map((s, i) => `WHEN '${s}' THEN ${i}`).join(' ')} END`
const SORTS: Record<string, [string, 'asc' | 'desc']> = {
  title: ['t.title COLLATE NOCASE', 'asc'], artists: ['t.artists COLLATE NOCASE', 'asc'],
  album: ["NULLIF(t.album_name, '') COLLATE NOCASE", 'asc'], bpm: ['f.bpm', 'asc'],
  camelot: ["CAST(f.camelot_key AS INTEGER) * 2 + (f.camelot_key LIKE '%B')", 'asc'],
  loudness: ['f.loudness_lufs', 'asc'], range: ['f.loudness_range_lra', 'asc'], danceability: ['f.danceability', 'desc'],
  duration: ['t.duration_ms', 'asc'], added: [ADDED_AT, 'desc'], analyzed: ['f.analyzed_at', 'desc'],
  analysis: [rank("COALESCE(r.status, 'none')", 'failed', 'unmatched', 'streaming', 'queued', 'none', 'analyzed'), 'asc'],
  curation: [rank(CURATION, 'pending', 'approved', 'rejected', 'applied', 'skipped'), 'asc'],
}

function orderBy(uid: string, criteria: [string | undefined, string | undefined][]): [string, SQLInputValue[]] {
  const terms: string[] = [], params: SQLInputValue[] = [], used = new Set<string>()
  for (const [key, direction] of criteria) {
    if (!key || !Object.hasOwn(SORTS, key) || used.has(key)) continue
    used.add(key)
    const [expr, fallback] = SORTS[key]!
    terms.push(`${expr} ${(direction ?? fallback) === 'desc' ? 'DESC' : 'ASC'} NULLS LAST`)
    for (const _ of expr.matchAll(/\?/g)) params.push(uid)
  }
  if (!used.has('title')) terms.push('t.title COLLATE NOCASE')
  return [[...terms, 't.id'].join(', '), params]
}

function whereOf(f: Query, uid: string): [string, SQLInputValue[]] {
  const inLibrary = (extra: string) => `EXISTS (SELECT 1 FROM playlist_items i JOIN playlists p ON p.id=i.playlist_id WHERE i.track_id=t.id AND p.spotify_user_id=?${extra})`
  const clauses = [inLibrary('')], params: SQLInputValue[] = [uid]
  const oneOf = (sql: (inList: string) => string, values: SQLInputValue[], ...before: SQLInputValue[]) => {
    if (!values.length) return
    clauses.push(sql(`IN (${values.map(() => '?').join(',')})`))
    params.push(...before, ...values)
  }
  for (const term of f.q.split(/\s+/).filter(Boolean)) {
    const like = `%${term.replace(/[\\%_]/g, '\\$&')}%`
    clauses.push("(t.title LIKE ? ESCAPE '\\' OR t.artists LIKE ? ESCAPE '\\' OR t.album_name LIKE ? ESCAPE '\\')")
    params.push(like, like, like)
  }
  for (const [sql, value] of [['f.bpm >= ?', f.bpm_min], ['f.bpm <= ?', f.bpm_max], ['t.duration_ms >= ?', f.duration_min], ['t.duration_ms <= ?', f.duration_max]] as const) {
    if (value !== undefined) { clauses.push(sql); params.push(value) }
  }
  oneOf(s => `f.camelot_key ${s}`, f.camelot.flatMap(k => k.split(',')).map(k => k.trim().toUpperCase()).filter(Boolean))
  for (const name of ['genre', 'mood', 'tag'] as const) {
    const category = name === 'tag' ? '' : ` AND g.category='${name}'`
    oneOf(s => `EXISTS (SELECT 1 FROM track_tags g WHERE g.track_id=t.id${category} AND g.tag_name ${s})`, f[name])
  }
  oneOf(s => `EXISTS (SELECT 1 FROM json_each(t.artists_json) a WHERE json_extract(a.value, '$.name') ${s})`, f.artist)
  oneOf(s => `t.album_name ${s}`, f.album)
  oneOf(s => inLibrary(` AND p.role ${s}`), f.role, uid)
  oneOf(s => inLibrary(` AND p.id ${s}`), f.playlist, uid)
  oneOf(s => `COALESCE(r.status, 'none') ${s}`, f.analysis)
  oneOf(s => `${CURATION} ${s}`, f.curation, uid)
  return [`WHERE ${clauses.join(' AND ')}`, params]
}

// SQLite returns untyped rows in TypeScript too: this shape is asserted by hand, exactly as contract.py declares it.
export type TrackRow = {
  id: string; title: string; artists: string; album_name: string | null; album_artwork_url: string | null
  duration_ms: number | null; release_date: string | null; bpm: number | null; camelot_key: string | null
  loudness_lufs: number | null; loudness_range_lra: number | null; danceability: number | null; instrumentalness: number | null
  analyzed_at: string | null; analysis_status: Exclude<z.infer<typeof AnalysisState>, 'none'> | null; has_snippet: boolean
  added_at: string | null; curation_status: z.infer<typeof CurationState>; playlists: string | null; target_ids: number[]; tags: string[]
}

function session<T>(work: (db: DatabaseSync, uid: string) => T): T {
  const db = new DatabaseSync(`${dataDir}/curator.db`, { readOnly: true, timeout: 30_000 })  // one per request, like backend/app/db.py
  try {
    const user = db.prepare('SELECT spotify_id FROM spotify_users LIMIT 2').all()
    return work(db, user[0]!.spotify_id as string)
  } finally { db.close() }
}

function trackPage(f: Query) {
  return session((db, uid) => {
    const [where, params] = whereOf(f, uid)
    const [order, orderParams] = orderBy(uid, [[f.sort, f.dir], [f.then, f.then_dir]])
    const total = db.prepare(`SELECT COUNT(*) AS n ${BASE} ${where}`).get(...params)!.n as number
    const page = db.prepare(`SELECT t.id ${BASE} ${where} ORDER BY ${order} LIMIT ? OFFSET ?`).all(...params, ...orderParams, f.limit, f.offset).map(r => r.id as string)
    const rows = db.prepare(`SELECT t.id, t.title, t.artists, t.album_name, t.album_artwork_url, t.duration_ms, t.release_date,
        f.bpm, f.camelot_key, f.loudness_lufs, f.loudness_range_lra, f.danceability, f.instrumentalness, f.analyzed_at,
        r.status AS analysis_status, t.ytdlp_video_id IS NOT NULL AS has_snippet, ${ADDED_AT} AS added_at, ${CURATION} AS curation_status,
        (SELECT group_concat(p.name, ' · ') FROM playlist_items i JOIN playlists p ON p.id=i.playlist_id WHERE i.track_id=t.id AND p.spotify_user_id=?) AS playlists,
        (SELECT json_group_array(p.id) FROM playlist_items i JOIN playlists p ON p.id=i.playlist_id WHERE i.track_id=t.id AND p.spotify_user_id=? AND p.role='target') AS target_ids,
        (SELECT json_group_array(tag_name) FROM (SELECT tag_name FROM track_tags g WHERE g.track_id=t.id GROUP BY tag_name ORDER BY MAX(confidence) DESC LIMIT 5)) AS tags
      ${BASE} WHERE t.id IN (${page.map(() => '?').join(',')})`).all(uid, uid, uid, uid, ...page)
    const byId = new Map(rows.map(r => [r.id, { ...r, has_snippet: !!r.has_snippet, target_ids: JSON.parse(r.target_ids as string), tags: JSON.parse(r.tags as string) } as unknown as TrackRow]))
    return { total, tracks: page.map(id => byId.get(id)!) }
  })
}

function similar(trackId: string, k = 8) {
  return session(db => {
    const model = 'clap-laion-music'
    const me = db.prepare('SELECT embedding FROM track_embeddings WHERE track_id=? AND model_name=?').get(trackId, model)
    if (!me) return []
    const floats = (blob: unknown) => { const b = blob as Uint8Array; return new Float32Array(b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength)) }
    const query = floats(me.embedding)
    return db.prepare('SELECT e.track_id, e.embedding, t.title, t.artists FROM track_embeddings e JOIN tracks t ON t.id=e.track_id WHERE e.model_name=? AND e.track_id != ?')
      .all(model, trackId)
      .map(r => {
        const v = floats(r.embedding)
        let dot = 0
        for (let i = 0; i < query.length; i++) dot += query[i]! * v[i]!
        return { id: r.track_id as string, title: r.title as string, artists: r.artists as string, similarity: dot }
      })
      .sort((a, b) => b.similarity - a.similarity).slice(0, k)
      .map(r => ({ ...r, similarity: Math.round(r.similarity * 1000) / 1000 }))
  })
}

const app = new Hono()
  .get('/typed/tracks', zValidator('query', TrackQuery, (r, c) => { if (!r.success) return c.json({ detail: r.error.issues }, 422) }), c => c.json(trackPage(c.req.valid('query'))))
  .get('/typed/tracks/:id/similar', c => c.json({ similar: similar(c.req.param('id')) }))
export type App = typeof app

if (import.meta.main) serve({ fetch: app.fetch, hostname: '127.0.0.1', port: Number(port) })
