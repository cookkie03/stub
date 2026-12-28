import { expect, test } from '@playwright/test'

// One card per track, Inbox and Target (D053), on a phone and on desktop, against the real server and the fake Spotify.
test.describe.configure({ mode: 'serial' })
const CSRF = { 'X-Curator-CSRF': '1' }

const cards = async (page, status = 'pending') =>
  (await (await page.request.get(`/api/proposals?limit=1000&status=${status}`)).json()).proposals
const remaining = async page => Number((await page.locator('.source select option:checked').textContent()).match(/(\d+)\s*$/)[1])
const place = c => `${c.track_id}/${c.source_playlist_id}`
const patch = async (page, id, data) => expect((await page.request.patch(`/api/proposals/${id}`, { headers: CSRF, data })).ok()).toBeTruthy()

// The deck opens on this card: the server's own order is covered by the backend tests.
async function openOn(page, id) {
  await page.unroute('**/api/proposals?*')
  await page.route('**/api/proposals?*', async route => {
    const response = await route.fetch()
    const data = await response.json()
    data.proposals.sort((a, b) => (b.id === id) - (a.id === id))
    await route.fulfill({ response, json: data })
  })
  await page.goto('about:blank')
  await page.goto('/#board')
  await expect(page.locator('.card.top')).toBeVisible()
}

async function setUp(page, width) {
  await page.setViewportSize({ width, height: 844 })
  await page.route('https://img.example/**', route => route.fulfill({ status: 204 }))
  await page.route('**/api/tracks/*/snippet', route => route.fulfill({ status: 204 }))
  await page.goto('/__e2e/login')
  expect((await page.request.post('/api/sync', { headers: CSRF })).ok()).toBeTruthy()
  // Earlier specs move playlists between roles: these need the three seeded Targets.
  const { playlists } = await (await page.request.get('/api/playlists')).json()
  for (const p of playlists.filter(p => ['mīdnįght røōm', 'garage club', 'slow tide'].includes(p.name) && p.role !== 'target')) {
    expect((await page.request.patch(`/api/playlists/${p.id}`, { headers: CSRF, data: { role: 'target' } })).ok()).toBeTruthy()
  }
  expect((await page.request.put('/api/preferences/choices', { headers: CSRF, data: { choices: 3 } })).ok()).toBeTruthy()
  expect((await page.request.post('/__e2e/analyze', { headers: CSRF })).ok()).toBeTruthy()
}

// A track whose three choices are all still open, in an Inbox Stub can take it out of.
async function openTrack(page) {
  const waiting = await cards(page)
  const first = waiting.find(c => c.choice === 1 && c.source.editable && waiting.filter(o => place(o) === place(c)).length === 3)
  const mine = waiting.filter(o => place(o) === place(first)).sort((a, b) => a.choice - b.choice)
  return { waiting, first, second: mine[1], third: mine[2] }
}

test.afterEach(async ({ page }) => { await page.unrouteAll({ behavior: 'ignoreErrors' }) })

for (const width of [390, 1280]) {
  test(`approving a card leaves the same track's other choices, each with its own figure, at ${width}px`, async ({ page }) => {
    await setUp(page, width)
    const { waiting, first, second } = await openTrack(page)
    await openOn(page, first.id)
    expect(await remaining(page)).toBe(waiting.length)
    await expect(page.locator('.card.top .band > .band-label small')).toHaveCount(0)
    await page.locator('.tb.approve').click()
    await expect.poll(() => remaining(page)).toBe(waiting.length - 1)
    await expect.poll(async () => (await cards(page)).filter(c => place(c) === place(first)).length).toBe(2)

    // The second choice comes back as its own card: it says what it is and where the track already goes.
    await openOn(page, second.id)
    const band = page.locator('.card.top .band > .band-label')
    const target = await page.locator('.tb.approve').getAttribute('aria-label')
    await expect(band.locator('small')).toContainText(/^2nd choice · also for /)
    await expect(page.locator('.card.top .band > .band-fit')).toHaveText(second.confidence < 1 ? '<1%' : `${Math.round(second.confidence)}%`)
    expect(target).not.toContain(await band.locator('small').textContent())
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    // The Target it is approved for cannot be picked twice.
    await page.keyboard.press('ArrowUp')
    const taken = page.getByRole('dialog', { name: 'Pick a Target' }).locator('.wrist:disabled')
    await expect(taken).toHaveCount(1)
    await expect(taken).toContainText('Already approved')
    await page.keyboard.press('Escape')

    // Rejecting the second choice does not take the approval back.
    await expect(page.getByRole('dialog', { name: 'Pick a Target' })).toBeHidden()
    await page.locator('.tb.reject').click()
    await expect.poll(async () => (await cards(page, 'rejected')).map(c => c.id)).toContain(second.id)
    expect((await cards(page, 'approved')).map(c => c.id)).toContain(first.id)

    // The third is still undecided: the summary says that moving the track closes it.
    await page.locator('.stubs').click()
    const sheet = page.getByRole('dialog', { name: 'Apply on Spotify' })
    await expect(sheet.locator('.apply-note')).toContainText('will leave the deck')
    await sheet.getByRole('button', { name: 'Not now' }).click()
    for (const c of [first, second]) await patch(page, c.id, { status: 'pending' })
  })

  test(`sending a card to another Target settles both cards, and undo brings both back, at ${width}px`, async ({ page }) => {
    await setUp(page, width)
    const { waiting, first, second } = await openTrack(page)
    await openOn(page, first.id)
    await page.locator('.card.top .alt:not(.more)').first().click()
    await expect.poll(() => remaining(page)).toBe(waiting.length - 2)
    await expect.poll(async () => (await cards(page, 'approved')).map(c => c.id)).toContain(second.id)
    await expect(page.locator('.stubs-n')).toHaveText(String((await cards(page, 'approved')).length))
    await page.keyboard.press('u')
    await expect.poll(() => remaining(page)).toBe(waiting.length)
    await expect.poll(async () => (await cards(page)).length).toBe(waiting.length)
    await expect(page.locator('.card.top h1')).toHaveText(first.title)
  })

  test(`the number of choices is set in Settings and never drops a decision, at ${width}px`, async ({ page }) => {
    await setUp(page, width)
    const { waiting, third } = await openTrack(page)
    await patch(page, third.id, { status: 'approved' })
    await page.goto('/#settings')
    await page.getByRole('tab', { name: 'Deck' }).click()
    const choices = page.getByRole('group', { name: 'Targets proposed for each track' })
    await expect(choices.getByRole('button', { name: '3' })).toHaveAttribute('aria-pressed', 'true')
    await choices.getByRole('button', { name: '1' }).click()
    await expect(page.locator('.toast')).toContainText('1 Target per track')
    await expect.poll(async () => (await cards(page)).length).toBeLessThan(waiting.length / 2)
    expect((await cards(page, 'approved')).map(c => c.id)).toContain(third.id)
    await choices.getByRole('button', { name: '3' }).click()
    await expect.poll(async () => (await cards(page)).length).toBe(waiting.length - 1)
    await page.reload()
    await expect(choices.getByRole('button', { name: '3' })).toHaveAttribute('aria-pressed', 'true')
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    await patch(page, third.id, { status: 'pending' })
  })
}
