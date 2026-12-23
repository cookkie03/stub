import { expect, test } from '@playwright/test'

// The Library's order and filters (#6), on a phone and on desktop, against the real server.
const CSRF = { 'X-Curator-CSRF': '1' }

async function openLibrary(page, width) {
  await page.setViewportSize({ width, height: 844 })
  await page.route('https://img.example/**', route => route.fulfill({ status: 204 }))
  await page.goto('/__e2e/login')
  expect((await page.request.post('/api/sync', { headers: CSRF })).ok()).toBeTruthy()
  expect((await page.request.post('/__e2e/analyze', { headers: CSRF })).ok()).toBeTruthy()
  await page.goto('/#library')
  await expect(page.locator('.trow').first()).toBeVisible()
}

const list = async (page, params) => (await page.request.get(`/api/tracks?limit=500&${new URLSearchParams(params)}`)).json()
const titles = page => page.locator('.trow .tt b').allTextContents()

for (const width of [390, 1280]) {
  test(`filters combine, survive a detail and a reload, and clear one by one at ${width}px`, async ({ page }) => {
    await openLibrary(page, width)
    const count = page.locator('.lib-meta .total .num')
    const all = await count.textContent()
    await page.getByRole('button', { name: 'Filters (F)' }).click()
    const sheet = page.getByRole('dialog', { name: 'Filters' })

    // Two artists widen, the tempo range narrows; the button counts what will show.
    await sheet.getByRole('button', { name: /^Artist/ }).click()
    await sheet.getByRole('button', { name: /^Fisher/ }).click()
    await sheet.getByRole('button', { name: /^Bonobo/ }).click()
    await sheet.getByLabel('Minimum BPM').fill('110')
    const expected = await list(page, [['artist', 'Fisher'], ['artist', 'Bonobo'], ['bpm_min', '110']])
    expect(expected.total).toBeGreaterThan(0)
    await expect(sheet.locator('.cta')).toHaveText(`Show ${expected.total} ${expected.total === 1 ? 'track' : 'tracks'}`)
    await expect(sheet.locator('.picker-head', { hasText: 'Artist' })).toContainText('Fisher +1')
    // No sideways scrolling, and every control is a thumb wide.
    expect(await sheet.locator('.sheet-body').evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0)
    const small = await sheet.locator('.filters-body button').evaluateAll(els => els.filter(e => e.offsetHeight && e.offsetHeight < 38).length)
    expect(small).toBe(0)
    await sheet.locator('.cta').click()
    await expect(sheet).toBeHidden()
    await expect(count).toHaveText(String(expected.total))

    // Opening a track and coming back, another section, a reload: the criteria hold.
    await page.locator('.trow').first().click()
    const detail = page.getByRole(width >= 1000 ? 'complementary' : 'dialog', { name: 'Track detail' })
    await expect(detail.getByRole('heading', { level: 2 })).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(detail).toBeHidden()
    await expect(count).toHaveText(String(expected.total))
    await page.goto('/#settings')
    await page.goto('/#library')
    await expect(count).toHaveText(String(expected.total))
    await page.reload()
    await expect(count).toHaveText(String(expected.total))
    await expect(page.locator('.fchip')).toHaveCount(2)

    await page.getByRole('button', { name: 'Remove filter Fisher +1' }).click()
    await expect(page.locator('.fchip')).toHaveCount(1)
    await expect(count).toHaveText(String((await list(page, { bpm_min: 110 })).total))
    await page.getByRole('button', { name: 'Remove filter ≥ 110 BPM' }).click()
    await expect(count).toHaveText(all)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
  })

  test(`a second order settles ties, and the order in force is on the bar at ${width}px`, async ({ page }) => {
    await openLibrary(page, width)
    // On the desktop the table head already shows the order by title, so the bar does not repeat it.
    if (width >= 1000) {
      await expect(page.locator('.lib-order')).toHaveCount(0)
      await page.keyboard.press('f')
    } else await page.getByRole('button', { name: /^Sorted by Title, ascending/ }).click()
    const sheet = page.getByRole('dialog', { name: 'Filters' })
    await sheet.getByLabel('Sort by', { exact: true }).selectOption('duration')
    await sheet.getByLabel('Then by', { exact: true }).selectOption('bpm')
    await sheet.getByRole('button', { name: 'Ascending: reverse' }).last().click()
    await sheet.locator('.cta').click()
    await expect(page.getByRole('button', { name: 'Sorted by Duration, ascending, then BPM, descending. Change' })).toBeVisible()
    const { tracks } = await list(page, { sort: 'duration', dir: 'asc', then: 'bpm', then_dir: 'desc' })
    await expect.poll(async () => (await titles(page)).slice(0, 8)).toEqual(tracks.slice(0, 8).map(t => t.title))
    await expect(page.locator('.trow').first()).toContainText('3:00')  // the figure it is sorted by is in sight
    await page.reload()
    await expect(page.getByRole('button', { name: /^Sorted by Duration, ascending, then BPM/ })).toBeVisible()
  })
}

test('options that lead nowhere are off, and curation and playlists filter', async ({ page }) => {
  await openLibrary(page, 390)
  await page.keyboard.press('f')
  const sheet = page.getByRole('dialog', { name: 'Filters' })
  await sheet.getByRole('button', { name: /^No proposal/ }).click()
  await sheet.getByRole('button', { name: /^Other playlists/ }).click()
  const { total } = await list(page, { curation: 'none' })
  await expect(sheet.locator('.cta')).toHaveText(`Show ${total} tracks`)
  await sheet.getByRole('button', { name: /^mīdnįght røōm/ }).click()
  await expect(sheet.locator('.cta')).toHaveText(/^Show 3\d tracks$/)
  await sheet.getByLabel('Minimum BPM').fill('300')
  await expect(sheet.locator('.cta')).toHaveText('Show 0 tracks')
  await sheet.getByRole('button', { name: /^Camelot keys/ }).click()
  await expect(sheet.getByRole('button', { name: '8A', exact: true })).toBeDisabled()
  await expect(sheet.getByRole('button', { name: /^mīdnįght røōm/ })).toBeEnabled()  // a chosen one can always be undone
  await sheet.locator('.cta').click()
  await expect(page.getByRole('heading', { name: 'No tracks' })).toBeVisible()
  await page.getByRole('button', { name: 'Clear filters' }).click()
  await expect(page.locator('.trow').first()).toBeVisible()
})

test('loading, failing and finding nothing look different', async ({ page }) => {
  await openLibrary(page, 390)
  let mode = 'hold', release
  const held = new Promise(resolve => { release = resolve })
  await page.route('**/api/tracks?*', async route => {
    if (mode === 'hold') await held
    if (mode === 'fail') return route.fulfill({ status: 500, json: { detail: 'Database is busy' } })
    return route.continue()
  })
  await page.reload()
  await expect(page.locator('.rows-skeleton')).toBeVisible()
  await expect(page.getByText('Couldn’t load the tracks')).toBeHidden()
  mode = 'fail'
  release()
  const alert = page.getByRole('alert').filter({ hasText: 'Couldn’t load the tracks' })
  await expect(alert).toContainText('Database is busy')
  await expect(page.locator('.rows-skeleton')).toHaveCount(0)
  mode = 'pass'
  await alert.getByRole('button', { name: 'Try again' }).click()
  await expect(page.locator('.trow').first()).toBeVisible()
  await page.getByRole('searchbox', { name: 'Search', exact: true }).fill('no such track')
  await expect(page.getByRole('heading', { name: 'No tracks' })).toBeVisible()
})

test('a failed later page keeps the rows and can be retried', async ({ page }) => {
  await page.goto('/__e2e/login')
  let fail = true
  const tracks = Array.from({ length: 300 }, (_, i) => ({ id: `page-${i}`, title: `Catalog track ${i}`, artists: 'Artist' }))
  await page.route('**/api/tracks?*', route => {
    const offset = Number(new URL(route.request().url()).searchParams.get('offset'))
    if (offset && fail) return route.fulfill({ status: 500, json: { detail: 'Busy' } })
    return route.fulfill({ json: { total: 300, tracks: tracks.slice(offset, offset + 200) } })
  })
  await page.goto('/#library')
  const grid = page.getByRole('grid', { name: 'Tracks' })
  await expect(grid.getByText('Catalog track 0', { exact: true })).toBeVisible()
  await grid.evaluate(el => { el.scrollTop = el.scrollHeight })
  const alert = grid.getByRole('alert')
  await expect(alert).toBeVisible()
  await expect(grid.getByText('Catalog track 199', { exact: true })).toBeVisible()
  fail = false
  await alert.getByRole('button', { name: 'Try again' }).click()
  await expect(alert).toBeHidden()
  await expect.poll(() => grid.evaluate(el => { el.scrollTop = el.scrollHeight; return el.textContent.includes('Catalog track 299') })).toBe(true)
})

test('desktop: Shift-click on a column sorts by it second', async ({ page }) => {
  await openLibrary(page, 1280)
  await page.locator('.thead button', { hasText: 'BPM' }).click()
  await page.locator('.thead button', { hasText: 'Key' }).click({ modifiers: ['Shift'] })
  await expect(page.getByRole('button', { name: 'Sorted by BPM, ascending, then Key, ascending. Change' })).toBeVisible()
})

for (const width of [390, 1280]) {
  test(`the detail tells numbers, tags and metadata apart, and a decade filters at ${width}px`, async ({ page }) => {
    await openLibrary(page, width)
    await page.locator('.trow').first().click()
    const detail = page.getByRole(width >= 1000 ? 'complementary' : 'dialog', { name: 'Track detail' })
    await expect(detail.getByRole('group', { name: 'Artists' })).toBeVisible()
    await expect(detail.locator('.facts')).toContainText('Released')
    await expect(detail.locator('.estimates li', { hasText: 'Danceability' })).toContainText(/[01]\.\d\d/)
    await expect(detail.locator('.tag-groups dt').first()).toBeVisible()
    await expect(detail.locator('.tag-groups')).not.toContainText(/\d+ ?(bpm|%)/)
    const block = detail.locator('.classification')
    expect(await block.evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0)
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/top-${width}.png` })
    await block.evaluate(el => el.scrollIntoView())
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/class-${width}.png` })
    await page.keyboard.press('Escape')

    await page.getByRole('button', { name: 'Filters (F)' }).click()
    const sheet = page.getByRole('dialog', { name: 'Filters' })
    await sheet.getByRole('button', { name: /^Decade/ }).click()
    const option = sheet.getByRole('group', { name: 'decades' }).getByRole('button').first()
    const decade = parseInt(await option.locator('.opt-name').textContent(), 10)
    await option.click()
    await sheet.locator('.cta').click()
    await expect(page.locator('.fchip')).toHaveText(new RegExp(`${decade}s`))
    await expect(page.locator('.lib-meta .total .num')).toHaveText(String((await list(page, { decade })).total))
  })
}
