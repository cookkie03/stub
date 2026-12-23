import { expect, test } from '@playwright/test'

// Decision history (D054): find a decision after a reload, reopen it in the Deck, correct it. Phone and desktop.
test.describe.configure({ mode: 'serial' })
const CSRF = { 'X-Curator-CSRF': '1' }

const cards = async (page, status = 'pending') =>
  (await (await page.request.get(`/api/proposals?limit=1000&status=${status}`)).json()).proposals
const one = async (page, id) => (await (await page.request.get(`/api/proposals/${id}`)).json()).proposal
const patch = async (page, id, data) => expect((await page.request.patch(`/api/proposals/${id}`, { headers: CSRF, data })).ok()).toBeTruthy()
const remaining = async page => Number((await page.locator('.source select option:checked').textContent()).match(/(\d+)\s*$/)[1])

async function setUp(page, width) {
  await page.setViewportSize({ width, height: 844 })
  await page.route('https://img.example/**', route => route.fulfill({ status: 204 }))
  await page.route('**/api/tracks/*/snippet', route => route.fulfill({ status: 204 }))
  await page.goto('/__e2e/login')
  expect((await page.request.post('/api/sync', { headers: CSRF })).ok()).toBeTruthy()
  expect((await page.request.post('/__e2e/analyze', { headers: CSRF })).ok()).toBeTruthy()
  await page.goto('about:blank')
  await page.goto('/#board')
  await expect(page.locator('.card.top')).toBeVisible()
}

async function openHistory(page) {
  await page.getByRole('button', { name: 'Decision history (H)' }).click()
  const sheet = page.getByRole('dialog', { name: 'Decision history' })
  await expect(sheet.locator('.history-list > li').first()).toBeVisible()
  return sheet
}

for (const width of [390, 1280]) {
  test(`a decision is found after a reload, reopened in the deck and corrected, at ${width}px`, async ({ page }) => {
    await setUp(page, width)
    const [first] = await cards(page)
    const total = await remaining(page)
    await page.locator('.tb.approve').click()
    await expect.poll(async () => (await one(page, first.id)).status).toBe('approved')
    await page.reload()  // nothing of it lives in the page
    await expect(page.locator('.card.top')).toBeVisible()
    const waiting = await page.locator('.card.top h1').textContent()

    let sheet = await openHistory(page)
    const row = () => sheet.locator('.history-list > li').first()
    await expect(row()).toContainText(first.title)
    await expect(row()).toContainText('Approved')
    expect(await sheet.locator('.sheet-body').evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0)
    await row().locator('.h-review').click()
    await expect(sheet).toBeHidden()

    // The same card and controls; the queue underneath has not moved.
    await expect(page.locator('.review-bar')).toContainText('Reviewing')
    await expect(page.locator('.card.top h1')).toHaveText(first.title)
    await page.keyboard.press('Escape')
    await expect(page.locator('.card.top h1')).toHaveText(waiting)
    expect(await remaining(page)).toBe(total - 1)

    // Reject it instead, take that back, then reject it again.
    const approved = Number(await page.locator('.stubs-n').textContent())
    sheet = await openHistory(page)
    await row().locator('.h-review').click()
    await expect(page.locator('.review-bar')).toBeVisible()
    await page.locator('.tb.reject').click()
    await expect(page.locator('.stubs-n')).toHaveText(String(approved - 1))
    await expect.poll(async () => (await one(page, first.id)).status).toBe('rejected')
    await page.keyboard.press('u')
    await expect.poll(async () => (await one(page, first.id)).status).toBe('approved')  // what it was, not undecided
    await expect(page.locator('.stubs-n')).toHaveText(String(approved))
    expect(await remaining(page)).toBe(total - 1)

    // Undecide: it waits in the deck again, and every step is still on record.
    sheet = await openHistory(page)
    await row().locator('.h-review').click()
    await page.getByRole('button', { name: 'Undecide' }).click()
    await expect.poll(async () => (await one(page, first.id)).status).toBe('pending')
    await expect.poll(() => remaining(page)).toBe(total)
    sheet = await openHistory(page)
    await expect(row()).toContainText(/\d+ changes/)
    await row().locator('summary').click()
    const trail = await row().locator('ol > li').allTextContents()  // latest first; earlier runs may have left more below
    for (const [i, step] of [/^Back in the deck/, /^Approved.*undone by you/, /^Rejected/, /^Approved/].entries()) expect(trail[i]).toMatch(step)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
  })

  test(`a card decided on another screen is refused, not overwritten, at ${width}px`, async ({ page }) => {
    await setUp(page, width)
    const [first] = await cards(page)
    await patch(page, first.id, { status: 'approved' })
    await page.locator('.tb.reject').click()
    await expect(page.locator('.toast')).toContainText('decided somewhere else')
    await expect(page.locator('.stubs-n')).toHaveText(String((await cards(page, 'approved')).length))
    expect((await one(page, first.id)).status).toBe('approved')
    await patch(page, first.id, { status: 'pending' })
  })
}

test('what Spotify already has is marked, and offers no undo', async ({ page }) => {
  await setUp(page, 390)
  const [first] = await cards(page)
  await patch(page, first.id, { status: 'approved' })
  expect((await page.request.post('/api/proposals/apply', { headers: CSRF })).ok()).toBeTruthy()
  await page.keyboard.press('h')
  const sheet = page.getByRole('dialog', { name: 'Decision history' })
  await sheet.getByRole('button', { name: 'Applied' }).click()
  const row = sheet.locator('.history-list > li', { hasText: first.title }).first()
  await expect(row).toContainText('On Spotify')
  await expect(row.locator('.h-review')).toHaveCount(0)
  await row.locator('summary').click()
  await expect(row).toContainText('cannot be undone here')
})
