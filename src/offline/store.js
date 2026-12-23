// What Stub keeps on the device (D061): `answers`, copies of what the server said, which can go at any time; and `outbox`,
// decisions the server does not have yet, which cannot. An upgrade may rebuild the first and must carry over the second.

const NAME = 'stub'
const DB_VERSION = 1
export const SHAPE = 1  // raise it when the screens can no longer read answers saved by an older build
const MAX_AGE = 30 * 86400_000  // as long as a login lasts
const MAX_TRACKS = 60           // pages and details of the Library, the only answers whose number grows

let opened = null
function open() {
  opened ||= new Promise((resolve, reject) => {
    const req = indexedDB.open(NAME, DB_VERSION)
    req.onupgradeneeded = () => {
      const db = req.result
      if (!db.objectStoreNames.contains('answers')) db.createObjectStore('answers', { keyPath: 'path' }).createIndex('at', 'at')
      if (!db.objectStoreNames.contains('outbox')) db.createObjectStore('outbox', { keyPath: 'seq', autoIncrement: true })
    }
    req.onsuccess = () => {
      const db = req.result
      db.onversionchange = () => { db.close(); opened = null }  // a newer Stub in another tab must not be blocked
      db.onclose = () => { opened = null }
      resolve(db)
    }
    req.onerror = () => reject(req.error)
  }).catch(err => { opened = null; throw err })
  return opened
}

export const done = req => new Promise((resolve, reject) => { req.onsuccess = () => resolve(req.result); req.onerror = () => reject(req.error) })

/** Run `work(...stores)` in one transaction; what it returns arrives only once everything is on disk. */
export async function tx(names, mode, work, again = true) {
  let t
  try {
    t = (await open()).transaction(names, mode, { durability: 'strict' })
  } catch (err) {
    if (!again || err.name !== 'InvalidStateError') throw err
    opened = null  // iOS drops the connection of an app left in the background
    return tx(names, mode, work, false)
  }
  const finished = new Promise((resolve, reject) => { t.oncomplete = resolve; t.onabort = () => reject(t.error); t.onerror = () => reject(t.error) })
  finished.catch(() => {})
  const result = await work(...names.map(n => t.objectStore(n)))
  await finished
  return result
}

let closed = false  // after a logout nothing more is written, not even an answer already on its way

export async function saveAnswer(path, data) {
  if (closed) return
  await tx(['answers'], 'readwrite', async answers => {
    answers.put({ path, shape: SHAPE, at: new Date().toISOString(), data })
    if (!path.startsWith('/api/tracks')) return
    const kept = (await done(answers.index('at').getAllKeys())).filter(k => k.startsWith('/api/tracks'))
    kept.slice(0, -MAX_TRACKS).forEach(k => answers.delete(k))
  })
}

export async function savedAnswer(path) {
  const hit = await tx(['answers'], 'readonly', answers => done(answers.get(path))).catch(() => null)
  return hit && hit.shape === SHAPE && Date.now() - Date.parse(hit.at) < MAX_AGE ? { ...hit.data, saved_at: hit.at } : null
}

/** Drop the copies. `session`, who is logged in, was read a moment ago when it is given. */
export const forgetAnswers = session => tx(['answers'], 'readwrite', async answers => {
  for (const path of await done(answers.getAllKeys())) if (path !== session) answers.delete(path)
})
export const wipe = () => { closed = true; return tx(['answers', 'outbox'], 'readwrite', (answers, outbox) => { answers.clear(); outbox.clear() }) }
