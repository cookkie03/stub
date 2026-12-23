import { expect, test } from '@playwright/test'

// Reviewing tracks already in a Target (D056): keep, move, put off, and what holds afterwards. Phone and desktop.
test.describe.configure({ mode: 'serial' })
const CSRF = { 'X-Curator-CSRF': '1' }
const reviews = async page => (await (await page.request.get('/api/proposals?kind=review&limit=1000')).json()).proposals
const one = async (page, id) => (await (await page.request.get(`/api/proposals/${id}`)).json()).proposal
const post = async (page, url) => expect((await page.request.post(url, { headers: CSRF })).ok()).toBeTruthy()
const menu = page => page.locator('.source select')

async function setUp(page, width) {
  await page.setViewportSize({ width, height: 844 })
  await page.route('https://img.example/**', route => route.fulfill({ status: 204 }))
  await page.route('**/api/tracks/*/snippet', route => route.fulfill({ status: 204 }))
  await page.goto('/__e2e/login')
  await post(page, '/__e2e/strays/add')
  await post(page, '/api/sync')
  await post(page, '/__e2e/analyze')
  await post(page, '/api/reviews/refresh')
  await expect.poll(async () => { const s = await (await page.request.get('/api/reviews')).json(); return s.due || s.running }).toBe(false)
  await page.goto('about:blank')
  await page.goto('/#board')
  await expect(page.locator('.card.top')).toBeVisible()
}

test.afterAll(async ({ browser }) => {  // the library goes back to what the other specs expect
  const page = await browser.newPage()
  await page.goto('/__e2e/login')
  await post(page, '/__e2e/strays/remove')
  await post(page, '/api/sync')
  await page.close()
})

for (const width of [390, 1280]) {
  test(`a misplaced track can be kept, and is not asked about again, at ${width}px`, async ({ page }) => {
    await setUp(page, width)
    const before = await reviews(page)
    expect(before.length).toBeGreaterThan(0)
    expect(before.every(c => c.title.startsWith('Stray Song'))).toBeTruthy()
    await expect(page.locator('.card.top h1')).not.toContainText('Stray')  // the Inboxes are a queue of their own
    await menu(page).selectOption('review')
    const top = page.locator('.card.top')
    await expect(top.locator('h1')).toContainText('Stray Song')
    await expect(top.locator('.band').first()).toContainText('Now in garage club')
    await expect(top).toContainText('Leaves garage club')
    await expect(menu(page).locator('option:checked')).toHaveText(`Review · ${before.length}`)
    const title = await top.locator('h1').textContent()
    const card = before.find(c => c.title === title)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)

    await top.getByRole('button', { name: /^Keep in garage club/ }).click()
    await expect(menu(page).locator('option:checked')).toHaveText(`Review · ${before.length - 1}`)
    await expect(page.locator('.stubs-n')).toHaveText('0')  // nothing to write
    await expect.poll(async () => (await one(page, card.id)).status).toBe('replaced')
    await page.keyboard.press('h')
    const row = page.getByRole('dialog', { name: 'Decision history' }).locator('.history-list > li').first()
    await expect(row).toContainText(title)
    await expect(row).toContainText('Kept')
    await page.keyboard.press('Escape')
    await post(page, '/api/reviews/refresh')
    await expect.poll(async () => (await reviews(page)).length).toBe(before.length - 1)

    // Undo puts the question back.
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await page.keyboard.press('u')
    await expect.poll(async () => (await one(page, card.id)).status).toBe('pending')
    await expect(top.locator('h1')).toHaveText(title)
  })
}

test('a look already under way is waited for, then its cards appear', async ({ page }) => {
  await setUp(page, 390)
  let asked = 0
  await page.route('**/api/reviews', async route => {
    const res = await route.fetch()
    await route.fulfill({ response: res, json: { ...await res.json(), running: ++asked < 3 } })
  })
  await page.route('**/api/proposals?**kind=review**', async route => {
    if (asked >= 3) return route.continue()
    await route.fulfill({ json: { total: 0, proposals: [] } })
  })
  await menu(page).selectOption('review')
  await expect(page.locator('.deck-empty')).toContainText('Looking through your Targets')
  await expect(page.locator('.card.top h1')).toContainText('Stray Song')
})

test('a move is applied, the Target stays a Target, and an empty review says why', async ({ page }) => {
  await setUp(page, 390)
  await menu(page).selectOption('review')
  const top = page.locator('.card.top h1')
  await expect(top).toContainText('Stray Song')
  const [first, ...rest] = await reviews(page)
  await expect(top).toHaveText(first.title)
  await page.locator('.tb.approve').click()
  await expect(page.locator('.stubs-n')).toHaveText('1')
  for (const c of rest) {
    await expect(top).toHaveText(c.title)
    await page.locator('.tb.reject').click()
    await expect(page.locator('.slip')).toContainText(c.title)
    await expect(page.locator('.slip')).toContainText('Stays in garage club')
  }
  await expect(page.locator('.deck-empty')).toContainText('Nothing to question')
  await page.locator('.stubs').click()
  await expect(page.locator('.claim')).toContainText('All leave their playlist')
  await page.getByRole('button', { name: 'Apply 1 on Spotify' }).click()
  await expect(page.locator('.tally')).toBeVisible()
  expect((await one(page, first.id)).status).toBe('applied')
  await post(page, '/api/sync')
  const { playlists } = await (await page.request.get('/api/playlists')).json()
  expect(playlists.find(p => p.name === 'garage club').role).toBe('target')
  await post(page, '/api/reviews/refresh')
  await expect.poll(async () => (await reviews(page)).length).toBe(0)
})
