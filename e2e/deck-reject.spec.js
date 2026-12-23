import { expect, test } from '@playwright/test'

// Reject options (D055): defaults in Settings, changed for one rejection right after it. Phone and desktop.
test.describe.configure({ mode: 'serial' })
const CSRF = { 'X-Curator-CSRF': '1' }
const cards = async (page, status = 'pending') =>
  (await (await page.request.get(`/api/proposals?limit=1000&status=${status}`)).json()).proposals
const one = async (page, id) => (await (await page.request.get(`/api/proposals/${id}`)).json()).proposal
const patch = (page, id, data) => page.request.patch(`/api/proposals/${id}`, { headers: CSRF, data })
const defaults = (page, scope, source) => page.request.put('/api/preferences/reject', { headers: CSRF, data: { scope, source } })
const slip = page => page.locator('.slip')
const remaining = async page => Number((await page.locator('.source select option:checked').textContent()).match(/(\d+)\s*$/)[1])

async function openOn(page, id) {
  // Put one known card on top: the queue is served as is, only its order changes.
  await page.unrouteAll({ behavior: 'ignoreErrors' })
  await page.route('https://img.example/**', route => route.fulfill({ status: 204 }))
  await page.route('**/api/tracks/*/snippet', route => route.fulfill({ status: 204 }))
  await page.route('**/api/proposals?**', async route => {
    const res = await route.fetch()
    const data = await res.json()
    if (data.proposals) data.proposals.sort((a, b) => (b.id === id) - (a.id === id))
    await route.fulfill({ response: res, json: data })
  })
  await page.goto('about:blank')
  await page.goto('/#board')
  await expect(page.locator('.card.top')).toBeVisible()
}

async function setUp(page, width) {
  await page.setViewportSize({ width, height: 844 })
  await page.goto('/__e2e/login')
  expect((await page.request.post('/api/sync', { headers: CSRF })).ok()).toBeTruthy()
  expect((await page.request.post('/__e2e/analyze', { headers: CSRF })).ok()).toBeTruthy()
  await defaults(page, 'proposal', 'keep')
}

test.afterEach(async ({ page }) => {
  await page.unrouteAll({ behavior: 'ignoreErrors' })
  await defaults(page, 'proposal', 'keep')
})

for (const width of [390, 1280]) {
  test(`the slip starts from the defaults and changes one rejection only, at ${width}px`, async ({ page }) => {
    await setUp(page, width)
    const all = await cards(page)
    const card = all.find(c => c.source.editable && all.filter(o => o.track_id === c.track_id).length > 1)
    const same = all.filter(c => c.track_id === card.track_id)
    await openOn(page, card.id)
    const total = await remaining(page)
    await page.locator('.tb.reject').click()
    await expect(slip(page)).toContainText(card.title)
    await expect(slip(page)).toContainText(card.source.name)
    await expect(slip(page).getByText('This match only')).toBeVisible()
    await expect(slip(page).getByText(`Stays in ${card.source.name}`)).toBeVisible()
    await expect.poll(async () => (await one(page, card.id)).status).toBe('rejected')
    expect(await remaining(page)).toBe(total - 1)

    await slip(page).getByRole('button', { name: /Tap to ignore the whole track/ }).click()
    await slip(page).getByRole('button', { name: /Tap to take it out on apply/ }).click()
    await expect(slip(page).getByText('Track ignored')).toBeVisible()
    await expect(slip(page).getByText(`Leaves ${card.source.name}`)).toBeVisible()
    await expect.poll(async () => { const c = await one(page, card.id); return [c.reject_scope, c.removal] }).toEqual(['track', 'queued'])
    await expect.poll(() => remaining(page)).toBe(total - same.length)
    expect((await cards(page)).some(c => c.track_id === card.track_id)).toBeFalsy()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    const saved = await (await page.request.get('/api/preferences')).json()
    expect([saved.reject_scope, saved.reject_source]).toEqual(['proposal', 'keep'])

    // Persistent, and one undo takes all of it back.
    await page.keyboard.press('u')
    await expect(slip(page)).toBeHidden()
    await expect.poll(async () => { const c = await one(page, card.id); return [c.status, c.reject_scope, c.removal] }).toEqual(['pending', null, null])
    await expect.poll(() => remaining(page)).toBe(total)
    expect((await cards(page)).filter(c => c.track_id === card.track_id)).toHaveLength(same.length)
  })
}

test('defaults are set in Settings and used by the next rejection, which survives a reload', async ({ page }) => {
  await setUp(page, 390)
  await page.goto('/#settings')
  await page.getByRole('tab', { name: 'Deck' }).or(page.getByRole('button', { name: 'Deck', exact: true })).last().click()
  await page.getByRole('button', { name: 'Ignore the track' }).click()
  await page.getByRole('button', { name: 'Leaves on apply' }).click()
  await expect.poll(async () => { const p = await (await page.request.get('/api/preferences')).json(); return [p.reject_scope, p.reject_source] }).toEqual(['track', 'remove'])
  const card = (await cards(page)).find(c => c.source.editable)
  await openOn(page, card.id)
  await page.locator('.tb.reject').click()
  await expect(slip(page).getByText('Track ignored')).toBeVisible()
  await expect(slip(page).getByText(`Leaves ${card.source.name}`)).toBeVisible()
  await expect.poll(async () => (await one(page, card.id)).status).toBe('rejected')
  await openOn(page, 0)
  await page.keyboard.press('h')
  const row = page.getByRole('dialog', { name: 'Decision history' }).locator('.history-list > li').first()
  await expect(row).toContainText(`track ignored, leaves ${card.source.name} on apply`)
  expect((await patch(page, card.id, { status: 'pending' })).ok()).toBeTruthy()
})

test('on a short phone the slip leaves the next card readable', async ({ page }) => {
  await setUp(page, 390)
  await page.setViewportSize({ width: 320, height: 640 })
  const card = (await cards(page))[0]
  await openOn(page, card.id)
  await page.locator('.tb.reject').click()
  await expect(slip(page)).toBeVisible()
  await expect.poll(() => page.evaluate(() => {
    const title = document.querySelector('.card.top h1').getBoundingClientRect()
    return title.bottom <= document.querySelector('.slip').getBoundingClientRect().top
  })).toBeTruthy()
  await expect.poll(async () => (await one(page, card.id)).status).toBe('rejected')
  await page.screenshot({ path: process.env.SHOT || 'test-results/slip-short.png' })
  await patch(page, card.id, { status: 'pending' })
})

test('a source that is not yours offers no removal', async ({ page }) => {
  await setUp(page, 390)
  await defaults(page, 'proposal', 'remove')
  const card = (await cards(page)).find(c => !c.source.editable)
  await openOn(page, card.id)
  await page.locator('.tb.reject').click()
  await expect(slip(page)).toContainText('not your playlist')
  await expect(slip(page).locator('button.slip-pick')).toHaveCount(1)
  await expect.poll(async () => (await one(page, card.id)).status).toBe('rejected')
  expect((await one(page, card.id)).removal).toBeNull()
  await patch(page, card.id, { status: 'pending' })
})

test('planned removals have their own place in the summary: one is cancelled, one is applied', async ({ page }) => {
  await setUp(page, 390)
  const mine = (await cards(page)).filter(c => c.source.editable)
  const first = mine[0], second = mine.find(c => c.track_id !== first.track_id)
  for (const c of [first, second]) expect((await patch(page, c.id, { status: 'rejected', reject_source: 'remove' })).ok()).toBeTruthy()
  await openOn(page, 0)
  await page.locator('.stubs').click()
  const list = page.locator('.reject-list')
  await expect(list.locator('li')).toHaveCount(2)
  await page.getByRole('button', { name: `Keep ${first.title} in ${first.source.name}` }).click()
  await expect(list.locator('li')).toHaveCount(1)
  await expect(list).toContainText(second.title)
  expect((await one(page, first.id)).status).toBe('rejected')
  await page.getByRole('button', { name: 'Apply 1 on Spotify' }).click()
  await expect.poll(async () => (await one(page, second.id)).removal).toBe('done')
  expect((await one(page, first.id)).removal).toBeNull()
  await patch(page, first.id, { status: 'pending' })
})
