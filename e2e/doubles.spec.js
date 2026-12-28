import { expect, test } from '@playwright/test'

// Doubles (D057) against the real app and the fake Spotify: choose, review, remove, put back.
test.describe.configure({ mode: 'serial' })

const CSRF = { 'X-Curator-CSRF': '1' }
const PHONE = { width: 390, height: 844 }
const DESK = { width: 1440, height: 900 }
let errors, writes, ids
let others = []

const post = (page, url) => page.request.post(url, { headers: CSRF })
const remote = async (page, name) => (await (await page.request.get('/__e2e/state')).json()).playlists[ids[name]]
const calm = page => page.waitForTimeout(500)
const wide = page => page.evaluate(() => [document.scrollingElement, ...document.querySelectorAll('.pane, .review, .sheet-body')]
  .filter(e => e.scrollWidth > e.clientWidth + 1).map(e => e.className || 'page'))
const small = page => page.evaluate(() => [...document.querySelectorAll('.doubles button:not(:disabled)')]
  .filter(b => { const r = b.getBoundingClientRect(); return r.width && r.height < 38 }).map(b => b.textContent))

test.beforeEach(async ({ page }) => {
  errors = []; writes = []
  page.on('pageerror', e => errors.push(e.message))
  page.on('console', m => { if (m.type() === 'error' && !/409|422/.test(m.text())) errors.push(m.text()) })
  page.on('request', r => { if (r.method() === 'POST' && r.url().includes('/api/doubles/runs')) writes.push(r.url()) })
  await page.route('https://img.example/**', r => r.fulfill({ contentType: 'image/svg+xml', body: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><path fill="#5B4B5E" d="M0 0h10v10H0z"/><circle cx="6" cy="5" r="3" fill="#D8CDBB"/></svg>' }))
  await page.addInitScript(() => localStorage.setItem('stub.release.dismissed', '2026-12-28-settings-undo'))
  await page.goto('/__e2e/login')
})
test.afterEach(() => { expect(errors).toEqual([]) })

test.beforeAll(async ({ browser }) => {
  const page = await browser.newPage()
  await page.goto('/__e2e/login')
  await post(page, '/__e2e/doubles/seed')
  expect((await post(page, '/api/sync')).ok()).toBeTruthy()
  const { playlists } = await (await page.request.get('/api/playlists')).json()
  ids = Object.fromEntries(playlists.map(p => [p.name, p.id]))
  for (const p of playlists) {
    const role = ['Warm-up', 'Late set'].includes(p.name) ? 'target' : null
    if (role) expect((await page.request.patch(`/api/playlists/${p.id}`, { headers: CSRF, data: { role } })).ok()).toBeTruthy()
  }
  // Only the two of them, whatever the other specs did to the rest of the library.
  others = playlists.filter(p => p.role === 'target' && !['Warm-up', 'Late set'].includes(p.name)).map(p => p.id)
  for (const id of others) await page.request.put('/api/doubles/scope', { headers: CSRF, data: { playlist_id: id, mode: 'skip' } })
  await page.close()
})

test.afterAll(async ({ browser }) => {
  const page = await browser.newPage()
  await page.goto('/__e2e/login')
  await post(page, '/__e2e/doubles/clear')
  await post(page, '/api/sync')
  for (const id of others) await page.request.put('/api/doubles/scope', { headers: CSRF, data: { playlist_id: id, mode: 'change' } })
  await page.close()
})

test('phone: one rule, an exception, review, remove, put back', async ({ page }) => {
  await page.setViewportSize(PHONE)
  await page.goto('/#doubles')
  await expect(page.locator('.set')).toHaveCount(1)
  await expect(page.locator('.lede')).toContainText('7 tracks')
  await calm(page)
  await page.screenshot({ path: 'docs/ui/doubles-390.png' })
  await page.locator('.set').click()
  await expect(page.locator('.double')).toHaveCount(7)
  expect(await wide(page)).toEqual([])
  expect(await small(page)).toEqual([])

  await page.locator('.rule').getByRole('button', { name: 'Warm-up' }).click()
  await expect(page.locator('.dock')).toContainText('copies leave 1 playlist')
  const alike = page.getByRole('article', { name: 'Paper Lanterns' })
  await expect(alike).toContainText('Looks alike')
  await expect(alike.locator('.ticket.leaves')).toHaveCount(0)
  const kept = page.locator('.double').first()
  await expect(kept.getByRole('button', { name: /Warm-up.*Last copy/ })).toBeDisabled()
  await kept.getByRole('button', { name: /Late set.*Leaves/ }).first().click()
  await expect(kept.getByRole('button', { name: /Warm-up.*Stays/ })).toBeEnabled()
  await calm(page)
  await page.locator('.shelf').evaluate(e => e.scrollTo(0, 0))
  await page.screenshot({ path: 'docs/ui/doubles-tracks-390.png' })

  await page.reload()  // choices are saved
  const pending = Number(await page.locator('.dock .pile').textContent())
  expect(pending).toBeGreaterThan(3)
  await page.getByRole('button', { name: 'Review' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(`${pending} copies will leave 1 playlist`)
  await expect(page.locator('.slip summary')).toContainText('Late set')
  await page.locator('.slip summary').click()
  await calm(page)
  expect(await wide(page)).toEqual([])
  await page.screenshot({ path: 'docs/ui/doubles-review-390.png' })
  expect(writes).toEqual([])

  await post(page, '/__e2e/doubles/lose')
  const before = await remote(page, 'Late set')
  await page.getByRole('button', { name: /^Remove \d+ copies on Spotify/ }).click()
  await expect(page.getByRole('heading', { level: 1 })).toContainText('removed')
  await expect(page.locator('.ledger')).toContainText('no longer there')
  await calm(page)
  await page.screenshot({ path: 'docs/ui/doubles-report-390.png' })
  const after = await remote(page, 'Late set')
  expect(after).toHaveLength(before.length - (pending - 1))
  expect(after).toContain('tr0002')
  await page.getByRole('button', { name: /^Put .* back$/ }).click()
  await expect(page.getByRole('heading', { level: 1 })).toContainText('back')
  expect((await remote(page, 'Late set')).sort()).toEqual([...before].sort())
  expect(writes).toHaveLength(2)
})

test('desktop: the same track twice, by keyboard, keeps its place', async ({ page }) => {
  await page.setViewportSize(DESK)
  await page.goto('/#doubles')
  await page.getByRole('button', { name: 'Inside one playlist' }).click()
  await expect(page.getByRole('heading', { name: 'Repeated in Late set' })).toBeVisible()
  const card = page.locator('.double')
  await expect(card).toHaveCount(1)
  await card.focus()
  await page.keyboard.press('1')
  await expect(card.locator('.ticket').first()).toHaveClass(/leaves/)
  await expect(card).toContainText('Its date added becomes today')
  await calm(page)
  await page.screenshot({ path: 'docs/ui/doubles-1440.png' })
  expect(await wide(page)).toEqual([])
  const before = await remote(page, 'Late set')
  await page.getByRole('button', { name: 'Review' }).click()
  await page.getByRole('button', { name: 'Remove 1 copy on Spotify' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('1 copy removed')
  const twice = before.find((t, i) => before.indexOf(t) !== i)
  const at = before.indexOf(twice)
  expect(await remote(page, 'Late set')).toEqual(before.filter((_, i) => i !== at))
})

test('protected playlists lock, choices can be kept for good, and 320 px still fits', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 })
  await page.goto('/#doubles')
  await page.getByRole('button', { name: /^Looking in 2/ }).click()
  const sheet = page.getByRole('dialog', { name: 'Where to look' })
  await sheet.getByRole('group', { name: 'Late set' }).getByRole('button', { name: 'Protect' }).click()
  await calm(page)
  expect(await wide(page)).toEqual([])
  await expect(sheet.getByRole('group', { name: 'Release Radar' }).getByRole('button', { name: 'Can change' })).toBeDisabled()
  await sheet.getByRole('button', { name: /^Show/ }).click()
  await page.locator('.set').first().click()
  const card = page.locator('.double').first()
  await expect(card.getByRole('button', { name: /Late set.*Protected/ })).toBeDisabled()
  await card.getByRole('button', { name: 'Keep them all' }).click()
  await expect(card).toContainText('copies stay')
  expect(await wide(page)).toEqual([])
  expect(await small(page)).toEqual([])
  await page.reload()
  await expect(page.locator('.set-sub').first()).toContainText('1 decided')
})

test('an unreachable list says so and can be retried', async ({ page }) => {
  // Down until the click itself: the app also reloads the list on its own when the sync status arrives.
  await page.evaluate(() => addEventListener('click', () => { window.__retried = true }, true))
  await page.route('**/api/doubles/sets?**', async r => (await page.evaluate(() => window.__retried)
    ? r.continue() : r.fulfill({ status: 409, json: { detail: 'Try later' } })))
  await page.goto('/#doubles')
  await expect(page.getByRole('heading', { name: 'Doubles didn’t load' })).toBeVisible()
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.locator('.set').first()).toBeVisible()
})
