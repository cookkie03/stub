import { expect, test } from '@playwright/test'

// Decisions between the device and the server (D061): lost answers, refusals, failures. Every decision is undone at the end.
test.describe.configure({ mode: 'serial' })
const CSRF = { 'X-Curator-CSRF': '1' }
const top = page => page.locator('.card.top')
const waits = page => page.getByRole('status').filter({ hasText: 'waiting.' })
const card = async (page, id) => (await (await page.request.get(`/api/proposals/${id}`)).json()).proposal
const first = async page => (await (await page.request.get('/api/proposals?status=pending&sort=deck&limit=1')).json()).proposals[0]
const decide = (page, id, data) => page.request.patch(`/api/proposals/${id}`, { headers: CSRF, data })
const trail = async (page, id) => ((await (await page.request.get('/api/decisions')).json()).decisions.find(d => d.proposal_id === id)?.events || []).map(e => e.status)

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

test('a decision whose answer got lost is sent again, lands once, and the undo behind it still works', async ({ page }) => {
  await page.goto('/#board')
  await expect(top(page)).toBeVisible()
  const { id } = await first(page)
  const before = await trail(page, id)
  let lost = 0
  await page.route('**/api/proposals/*', async route => {
    if (route.request().method() !== 'PATCH' || lost++) return route.continue()
    await route.fetch()  // it arrives, but the answer does not
    return route.abort()
  })
  await page.locator('.tb.approve').click()
  await expect.poll(() => lost).toBeGreaterThan(0)
  await page.keyboard.press('u')
  await expect.poll(async () => (await trail(page, id)).length, { timeout: 20000 }).toBe(before.length + 2)
  expect((await card(page, id)).status).toBe('pending')
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('a decision made meanwhile on another device wins, and the user is told', async ({ page, context }) => {
  await page.goto('/#board')
  await expect(top(page)).toBeVisible()
  const { id, title } = await first(page)
  await context.setOffline(true)
  await page.locator('.tb.approve').click()
  await expect(waits(page)).toContainText('1 decision')
  expect((await decide(page, id, { status: 'rejected' })).ok()).toBeTruthy()
  await context.setOffline(false)
  const alert = page.getByRole('alert').filter({ hasText: '1 decision could not be saved' })
  await expect(alert).toBeVisible()
  expect((await card(page, id)).status).toBe('rejected')
  await page.reload()  // it stays until it has been read
  await alert.getByRole('button', { name: 'Show' }).click()
  const row = page.locator('dialog[open] .history-list li')
  await expect(row).toContainText(title)
  await expect(row).toContainText('decided somewhere else')
  await row.getByRole('button', { name: /Got it/ }).click()
  await expect(alert).toHaveCount(0)
  await decide(page, id, { status: 'pending' })
})

test('a waiting decision can be taken back before it is sent', async ({ page, context }) => {
  await page.goto('/#board')
  await expect(top(page)).toBeVisible()
  const { id, title } = await first(page)
  await context.setOffline(true)
  await page.locator('.tb.approve').click()
  await waits(page).getByRole('button', { name: 'Show' }).click()
  await page.getByRole('button', { name: `Take back ${title}` }).click()
  await expect(page.getByText('Nothing is waiting')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(top(page).locator('h1')).toHaveText(title)
  await expect(page.locator('.stubs-n')).toHaveText('0')
  await context.setOffline(false)
  await expect(page.getByRole('status').filter({ hasText: 'You’re offline' })).toHaveCount(0)
  await expect.poll(async () => (await trail(page, id)).slice(0, 2)).toEqual(['pending', 'approved'])
})

test('with signal but no way to the server, the deck comes from the device', async ({ page }) => {
  await page.goto('/#board')
  await expect(top(page)).toBeVisible()
  const title = await top(page).locator('h1').textContent()
  await page.route('**/api/**', route => route.abort())
  await page.reload()
  await expect(top(page).locator('h1')).toHaveText(title)
  await expect(page.getByRole('status').filter({ hasText: 'Stub can’t be reached.' })).toBeVisible()
})

test('a server in trouble does not lose the decision', async ({ page }) => {
  await page.goto('/#board')
  await expect(top(page)).toBeVisible()
  const { id } = await first(page)
  let failing = true
  await page.route('**/api/proposals/*', route => (failing && route.request().method() === 'PATCH'
    ? route.fulfill({ status: 500, json: { detail: 'database is locked.' } }) : route.continue()))
  await page.locator('.tb.approve').click()
  await expect(page.getByRole('status').filter({ hasText: '1 decision not saved yet: database is locked. Stub keeps trying.' })).toBeVisible()
  failing = false
  await page.evaluate(() => window.dispatchEvent(new Event('online')))
  await expect.poll(async () => (await card(page, id)).status).toBe('approved')
  await decide(page, id, { status: 'pending' })
})

test('on a full device the copies make room; with no storage at all, nothing is promised', async ({ page, context }) => {
  await page.addInitScript(() => {
    const add = IDBObjectStore.prototype.add
    IDBObjectStore.prototype.add = function (...args) {
      if (window.__full) { window.__full -= 1; throw new DOMException('full', 'QuotaExceededError') }
      return add.apply(this, args)
    }
  })
  await page.goto('/#board')
  await page.reload()  // the hash alone does not load the page again, and the script above runs on load
  await expect(top(page)).toBeVisible()
  const { id } = await first(page)
  await context.setOffline(true)
  await page.evaluate(() => { window.__full = 1 })
  await page.locator('.tb.approve').click()
  await expect(waits(page)).toContainText('1 decision')
  await context.setOffline(false)
  await expect.poll(async () => (await card(page, id)).status).toBe('approved')
  await expect(page.locator('.toast')).toContainText('saved')

  await context.setOffline(true)
  const title = await top(page).locator('h1').textContent()
  await page.evaluate(() => { window.__full = Infinity })
  await page.locator('.tb.approve').click()
  await expect(page.locator('.toast.error')).toContainText('Not saved.')
  await expect(top(page).locator('h1')).toHaveText(title)
  await context.setOffline(false)
  await decide(page, id, { status: 'pending' })
})
