// Stub's service worker: the app shell opens offline (D061). It knows nothing about the API: answers and waiting decisions
// live in IndexedDB, in the page, where a browser without service workers has them too. Audio is an API answer, so it is
// never cached. The build fills in the two constants (vite.config.js); every build is a cache of its own.
const VERSION = 'stub-__VERSION__'
const FILES = __FILES__
const PATIENCE = 3000  // a phone with signal but no way to the server waits for ever: open what is here instead

self.addEventListener('install', /** @param {any} event */ event => {
  // All or nothing: until every file of the new build is here, the old one keeps working offline.
  event.waitUntil(caches.open(VERSION).then(cache => cache.addAll(FILES.map(f => new Request(f, { cache: 'reload' })))).then(() => /** @type {any} */ (self).skipWaiting()))
})

self.addEventListener('activate', /** @param {any} event */ event => {
  // The build before this one stays: a page still open on it may ask for one of its files.
  event.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(k => k.startsWith('stub-') && k !== VERSION).slice(0, -1).map(k => caches.delete(k))))
    .then(() => /** @type {any} */ (self).clients.claim()))
})

const mine = file => caches.open(VERSION).then(cache => cache.match(file))

// Network first, so opening the app always gives the version the server has now.
async function open(req, url) {
  const live = url.pathname === '/' ? fetch(url.href, { cache: 'no-cache', credentials: 'same-origin' }) : fetch(req)
  live.catch(() => {})
  const late = new Promise(done => { setTimeout(done, PATIENCE) })
  const answer = await Promise.race([live, late]).catch(() => null)
  if (answer && answer.status < 500) return answer
  return (await mine('/')) || live
}

self.addEventListener('fetch', /** @param {any} event */ event => {
  const req = event.request
  const url = new URL(req.url)
  if (req.method !== 'GET' || url.origin !== self.location.origin) return
  if (/^\/(api|auth|mcp|__)/.test(url.pathname)) return
  if (req.mode === 'navigate') event.respondWith(open(req, url))
  else if (url.pathname !== '/' && (url.pathname.startsWith('/assets/') || FILES.includes(url.pathname))) {
    event.respondWith(mine(req).then(hit => hit || caches.match(req)).then(hit => hit || fetch(req)))
  }
})
