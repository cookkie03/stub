import { emit } from './net.js'

// Opening the app always loads the server's version (sw.js). An installed app is rarely reopened, though: it comes back
// from the background as it was. So it looks for a new version then, and offers to reload. What waits is in IndexedDB.

const HOUR = 3600_000

/** Whether the page the server has now is built from other files than the one that is open. */
async function outdated() {
  const mine = /** @type {HTMLScriptElement} */ (document.querySelector('script[type="module"][src]'))
  const html = await fetch('/', { cache: 'no-cache' }).then(r => (r.ok ? r.text() : null)).catch(() => null)
  return Boolean(mine && html && !html.includes(new URL(mine.src).pathname))
}

export function watchUpdates() {
  navigator.serviceWorker.register('/sw.js', { updateViaCache: 'none' }).then(worker => {
    const check = () => { if (!document.hidden && navigator.onLine) worker.update().catch(() => {}) }
    document.addEventListener('visibilitychange', check)
    setInterval(check, HOUR)
  }).catch(() => {})
  // The new worker takes over only when all its files are on the device, so the reload works even without a connection.
  navigator.serviceWorker.addEventListener('controllerchange', async () => { if (await outdated()) emit('update') })
}
