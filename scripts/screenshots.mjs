// Regenerates the README screenshots in docs/screenshots/.
// Runs the real app against the in-process fake Spotify (backend/scripts/e2e_server.py): fake
// library, fake artwork, no network. Usage: npm run build && node scripts/screenshots.mjs
import fs from 'node:fs'
import { spawn } from 'node:child_process'
import { chromium } from '@playwright/test'

const PORT = 8766
const BASE = `http://127.0.0.1:${PORT}`
const OUT = 'docs/screenshots'
const python = process.env.PYTHON || (fs.existsSync('.venv/bin/python') ? '.venv/bin/python' : 'python')
const CSRF = { 'X-Curator-CSRF': '1' }

fs.mkdirSync(OUT, { recursive: true })
const server = spawn(python, ['backend/scripts/e2e_server.py', String(PORT)], { stdio: 'inherit' })
const stop = () => server.kill()
process.on('exit', stop)

async function up() {
  for (let i = 0; i < 60; i++) {
    try { if ((await fetch(`${BASE}/api/health`)).ok) return } catch {}
    await new Promise(r => setTimeout(r, 500))
  }
  throw new Error('server did not start')
}

// Fake album art: a deterministic gradient per track.
function artwork(url) {
  let h = 0
  for (const c of url) h = (h * 31 + c.charCodeAt(0)) % 360
  return `<svg xmlns="http://www.w3.org/2000/svg" width="640" height="640"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="hsl(${h},55%,22%)"/><stop offset="0.6" stop-color="hsl(${(h + 40) % 360},70%,48%)"/>
    <stop offset="1" stop-color="hsl(${(h + 180) % 360},40%,30%)"/></linearGradient></defs><rect width="640" height="640" fill="url(#g)"/>
    <circle cx="${200 + (h % 240)}" cy="${180 + (h % 200)}" r="${90 + (h % 80)}" fill="rgba(255,255,255,0.08)"/></svg>`
}

try {
  await up()
  const browser = await chromium.launch()
  const context = async (width, height, scale) => {
    const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: scale, serviceWorkers: 'block' })
    await ctx.route('https://img.example/**', r => r.fulfill({ contentType: 'image/svg+xml', body: artwork(r.request().url()) }))
    await ctx.route('https://open.spotify.com/**', r => r.abort())
    return ctx
  }
  const settle = page => page.waitForTimeout(900)  // let entrance animations finish

  // Seed the library once: login, sync, synthetic analysis.
  const seed = await context(1440, 900, 1)
  const sp = await seed.newPage()
  await sp.goto(`${BASE}/__e2e/login`)
  await sp.request.post(`${BASE}/api/sync`, { headers: CSRF })
  await sp.request.post(`${BASE}/__e2e/analyze`, { headers: CSRF })
  await seed.close()

  // Mobile: deck, Target picker, library detail.
  {
    const ctx = await context(390, 844, 2)
    const page = await ctx.newPage()
    await page.goto(`${BASE}/__e2e/login`)
    await page.locator('.card.top').waitFor()
    await settle(page)
    await page.screenshot({ path: `${OUT}/deck-mobile.png` })

    await page.keyboard.press('ArrowUp')
    const sheet = page.getByRole('dialog', { name: 'Pick a Target' })
    await sheet.locator('.wrist').first().waitFor()
    await settle(page)
    await page.screenshot({ path: `${OUT}/targets-mobile.png` })
    await page.keyboard.press('Escape')

    await page.goto(`${BASE}/#library`)
    await page.locator('.trow').first().waitFor()
    await page.locator('.trow').nth(2).click()
    await page.getByRole('dialog', { name: 'Track detail' }).locator('h2').waitFor()
    await settle(page)
    await page.screenshot({ path: `${OUT}/library-mobile.png` })
    await ctx.close()
  }

  // Desktop: deck, apply review, library, settings.
  {
    const ctx = await context(1440, 900, 1)
    const page = await ctx.newPage()
    await page.goto(`${BASE}/__e2e/login`)
    await page.locator('.card.top').waitFor()
    await settle(page)
    await page.screenshot({ path: `${OUT}/deck-desktop.png` })

    // Approve a few tracks, then open the reviewed apply sheet.
    for (let i = 0; i < 4; i++) { await page.keyboard.press('ArrowRight'); await page.waitForTimeout(450) }
    await page.keyboard.press('a')
    const dialog = page.getByRole('dialog', { name: 'Apply on Spotify' })
    await dialog.locator('.claim').first().waitFor()
    await settle(page)
    await page.screenshot({ path: `${OUT}/apply-desktop.png` })
    await page.keyboard.press('Escape')

    await page.goto(`${BASE}/#library`)
    await page.locator('.trow').first().waitFor()
    await page.locator('.trow').nth(2).click()
    await page.getByRole('complementary', { name: 'Track detail' }).locator('.similar button').first().waitFor()
    await settle(page)
    await page.screenshot({ path: `${OUT}/library-desktop.png` })

    await page.goto(`${BASE}/#settings`)
    await page.locator('.pls .pl').first().waitFor()
    await settle(page)
    await page.screenshot({ path: `${OUT}/settings-desktop.png` })
    await ctx.close()
  }
  await browser.close()
} finally {
  stop()
}
