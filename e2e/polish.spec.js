import { expect, test } from '@playwright/test'

// Fixes from docs/ui/REVIEW-2026-12.md, F07 to F21. Every change made here is undone at the end of its test.
test.describe.configure({ mode: 'serial' })
const CSRF = { 'X-Curator-CSRF': '1' }
const top = page => page.locator('.card.top')
const inboxes = async page => (await (await page.request.get('/api/playlists')).json()).playlists
  .filter(p => p.role === 'intake' && (p.is_owned || p.kind === 'liked')).map(p => [p.id, Boolean(p.remove_after_move)])

test.beforeEach(async ({ page }) => {
  await page.route('https://img.example/**', route => route.fulfill({ status: 204 }))
  await page.route('**/api/tracks/*/snippet', route => route.fulfill({ status: 204 }))
  await page.goto('/__e2e/login')
})
test.afterEach(async ({ page }) => { await page.unrouteAll({ behavior: 'ignoreErrors' }) })

test('set up a synced and analyzed library', async ({ page }) => {
  expect((await page.request.post('/api/sync', { headers: CSRF })).ok()).toBeTruthy()
  expect((await page.request.post('/__e2e/analyze', { headers: CSRF })).ok()).toBeTruthy()
})

test('F07, F08: details have a button, the sheet a way out, and the handle can be caught while opening', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/#board')
  await top(page).getByRole('button', { name: 'Track details (I)' }).click()
  const sheet = page.getByRole('dialog', { name: 'Track details' })
  await expect(sheet.getByRole('heading')).toBeVisible()
  await expect(sheet).not.toContainText('CLAP')
  const close = sheet.getByRole('button', { name: 'Dismiss' })
  const box = await close.boundingBox()
  expect(Math.min(box.width, box.height)).toBeGreaterThanOrEqual(44)
  await close.click()
  await expect(sheet).toBeHidden()

  await page.keyboard.press('ArrowUp')
  const panel = page.locator('dialog[open] .sheet-panel')
  await page.waitForTimeout(150)  // still on its way up
  const caught = await page.locator('dialog[open] .sheet-handle').evaluate(el => {
    el.setPointerCapture = () => {}
    const r = el.getBoundingClientRect()
    el.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, clientX: r.x + 20, clientY: r.y + 10, pointerId: 1 }))
    return el.getBoundingClientRect().y
  })
  await page.waitForTimeout(300)
  expect(Math.abs((await panel.boundingBox()).y - caught)).toBeLessThan(20)  // it waits for the finger
  await page.locator('dialog[open] .sheet-handle').dispatchEvent('pointercancel')
  await page.keyboard.press('Escape')
  await expect(panel).toHaveCount(0)
})

test('F10: tabs, segments and buttons can be hit over 44 px', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/#settings')
  await expect(page.locator('.pls .pl').first()).toBeVisible()
  const small = await page.locator('.tabs a, .settings .btn, .settings .seg').evaluateAll(els => els.filter(e => e.offsetHeight && e.offsetHeight < 44).map(e => e.className + e.textContent))
  expect(small).toEqual([])
})

test('F11: the toast leaves the tabs free and goes away on a tap', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/#board')
  await expect(top(page)).toBeVisible()
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press('u')
  const toast = page.locator('.toast')
  await expect(toast).toContainText('Undone')
  const tabs = await page.locator('.tabs').boundingBox()
  expect((await toast.boundingBox()).y).toBeGreaterThanOrEqual(tabs.y + tabs.height)
  await toast.click()
  await expect(toast).toHaveCount(0, { timeout: 1500 })
})

test('F12: the next card grows into place after a key decision', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/#board')
  await expect(top(page)).toBeVisible()
  await page.waitForTimeout(400)
  const full = (await top(page).boundingBox()).width
  const widths = await page.evaluate(() => new Promise(done => {
    const seen = [], before = document.querySelector('.card.top h1').textContent, end = performance.now() + 700
    const look = () => {
      const card = document.querySelector('.card.top')
      if (card && card.querySelector('h1').textContent !== before) seen.push(card.getBoundingClientRect().width)
      if (performance.now() < end) requestAnimationFrame(look); else done(seen)
    }
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft' }))
    requestAnimationFrame(look)
  }))
  expect(widths[0]).toBeLessThan(full * 0.99)
  expect(widths.at(-1)).toBeCloseTo(full, 0)
  await page.keyboard.press('u')
  await expect(page.locator('.toast')).toContainText('Undone')
})

test('F13: the global move or copy can be undone, back to each Inbox’s own choice', async ({ page }) => {
  const start = await inboxes(page)
  const [first, moves] = start[0]
  await page.request.patch(`/api/playlists/${first}`, { headers: CSRF, data: { remove_after_move: !moves } })  // one that differs
  const before = await inboxes(page)
  await page.goto('/#settings')
  const choice = page.getByRole('group', { name: 'On apply, a track' })
  await expect(choice.locator('.on')).toHaveCount(1)
  await choice.locator('button:not(.on)').click()
  await expect(page.locator('.toast')).toContainText(`${before.length} Inboxes`)
  expect(await inboxes(page)).not.toEqual(before)
  await page.locator('.toast').getByRole('button', { name: 'Undo' }).click()
  await expect(page.locator('.toast')).toContainText('Undone')
  expect(await inboxes(page)).toEqual(before)
  await page.request.patch(`/api/playlists/${first}`, { headers: CSRF, data: { remove_after_move: moves } })
})

test('F14, F17: on desktop the filters sit beside the results, and the table does not repeat itself', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/#library')
  await expect(page.locator('.trow').first()).toBeVisible()
  await expect(page.locator('.library')).not.toHaveClass(/cursor/)
  await expect(page.locator('.thead')).not.toContainText('Analysis')
  await expect(page.locator('.lib-order')).toHaveCount(0)
  expect((await page.locator('.tagline').allTextContents()).join(' ')).not.toMatch(/\d+bpm/)
  await page.keyboard.press('f')
  const panel = page.getByRole('dialog', { name: 'Filters' })
  await expect(panel).toBeVisible()
  const table = await page.locator('.viewport').boundingBox()
  expect(table.x + table.width).toBeLessThanOrEqual((await panel.boundingBox()).x + 1)
  const total = await page.locator('.lib-meta .total .num').textContent()
  await panel.getByRole('button', { name: /^Artist/ }).click()
  await panel.getByRole('button', { name: /^Fisher/ }).click()
  await expect(page.locator('.lib-meta .total .num')).not.toHaveText(total)
  await expect(page.locator('.trow .who').first()).toContainText('Fisher')
  await panel.getByRole('searchbox').press('Escape')  // also from a field, and the focus goes back where it was
  await expect(panel).toHaveCount(0)
  await expect(page.getByRole('button', { name: /^Filters/ })).toBeFocused()
  await page.keyboard.press('f')
  await expect(panel).toBeVisible()
  await page.locator('.trow').first().click()  // a track takes the panel's place
  await expect(panel).toHaveCount(0)
  await expect(page.locator('.detail h2')).toBeVisible()
  await page.locator('.fchip').click()
})

test('F15: the review button shows only the suggested roles, and a confirmed one stays in place', async ({ page }) => {
  const playlist = (id, name, extra = {}) => ({ id, name, kind: 'playlist', origin: 'mine', role: 'intake', role_source: 'auto', owner: 'Me', is_owned: true, ...extra })
  const rows = [playlist(1, 'One'), playlist(2, 'Two'), playlist(3, 'Done', { role_source: 'manual' })]
  await page.route('**/api/playlists', route => route.fulfill({ json: { user_name: 'Me', playlists: rows } }))
  await page.route('**/api/playlists/1', route => { rows[0].role_source = 'manual'; return route.fulfill({ json: { ok: true } }) })
  await page.goto('/#settings')
  const names = page.locator('.pl-name b')
  await expect(names).toHaveCount(3)
  await expect(page.getByRole('group', { name: 'Filter by role' })).toHaveCount(0)
  await page.getByRole('button', { name: '2 suggested roles to review' }).click()
  await expect(names).toHaveText(['One', 'Two'])
  await page.getByRole('button', { name: 'Confirm the suggested role for One' }).click()
  await expect(page.locator('.pl-confirmed')).toHaveCount(1)
  await expect(names).toHaveText(['One', 'Two'])
  await page.getByRole('button', { name: 'Show all playlists' }).click()
  await expect(names).toHaveCount(3)
})

test('F16: before the first sync, and while listening, the empty deck says what comes next', async ({ page }) => {
  let overview = { last_sync: null, audio_queue: {}, proposals: {}, tracks: 0 }
  await page.route('**/api/overview', route => route.fulfill({ json: overview }))
  await page.route('**/api/proposals?*', route => route.fulfill({ json: { proposals: [], total: 0 } }))
  await page.goto('/#board')
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Your deck starts with a sync' })).toBeVisible()
  await expect(page.locator('.thumbs')).toHaveCount(0)
  overview = { ...overview, tracks: 40, audio_queue: { analyzed: 12, queued: 28 } }
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Listening to your tracks' })).toBeVisible()
  await expect(page.locator('.deck-empty')).toContainText('12 done, 28 to go')
})

test('F19, F20: one logo on Connect, a title and a heading per page', async ({ page }) => {
  for (const [hash, name] of [['library', 'Library'], ['sets', 'Sets'], ['doubles', 'Doubles'], ['settings', 'Settings']]) {
    await page.goto(`/#${hash}`)
    await expect(page.getByRole('heading', { level: 1, name, exact: true })).toHaveCount(1)
    await expect(page).toHaveTitle(`${name} · Stub`)
  }
  await page.route('**/api/session', async route => route.fulfill({ json: { ...(await (await route.fetch()).json()), user: null } }))
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Connect Spotify' })).toBeVisible()
  await expect(page.locator('.topbar')).toHaveCount(0)
  await expect(page).toHaveTitle('Connect · Stub')
})

test('F21: reduced motion keeps the skeleton alive', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.route('**/api/proposals?*', () => {})  // never answers
  await page.goto('/#board')
  await page.reload()
  await expect(page.locator('.deck .skeleton').first()).toHaveCSS('animation-name', 'breathe')
})
