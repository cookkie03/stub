import { expect, test } from '@playwright/test'

for (const width of [1024, 390]) {
  test(`Library keeps its scroll position at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 780 })
    await page.goto('/__e2e/login')
    expect((await page.request.post('/api/sync', { headers: { 'X-Curator-CSRF': '1' } })).ok()).toBeTruthy()
    await page.route('https://img.example/**', route => route.fulfill({ status: 204 }))
    await page.goto('/#library')
    const grid = page.getByRole('grid', { name: 'Tracks' })
    const scrollTop = () => grid.evaluate(el => el.scrollTop)
    await expect(grid.locator('.trow').first()).toBeVisible()
    await grid.evaluate(el => { el.scrollTop = 3200 })
    await expect.poll(scrollTop).toBe(3200)
    await grid.locator('.trow').filter({ visible: true }).nth(10).click()
    const detail = page.getByRole(width >= 1000 ? 'complementary' : 'dialog', { name: 'Track detail' })
    await expect(detail.getByRole('heading', { level: 2 })).toBeVisible()
    await expect.poll(() => grid.evaluate(el => el.scrollWidth - el.clientWidth)).toBe(0)
    await page.keyboard.press('Escape')
    await expect(detail).toBeHidden()
    await expect.poll(scrollTop).toBe(3200)

    await page.getByRole('button', { name: 'Filters (F)' }).click()
    const filters = page.getByRole('dialog', { name: 'Filters' })
    await expect(filters.getByRole('heading', { name: 'Sort and filter' })).toBeFocused()
    // Typing keeps the focus and every letter while the results refresh underneath.
    await filters.getByRole('button', { name: /^Artist/ }).click()
    const find = filters.getByRole('searchbox', { name: 'Find in artists' })
    await find.pressSequentially('olafur', { delay: 50 })
    await expect(find).toHaveValue('olafur')
    await expect(find).toBeFocused()
    await filters.getByRole('button', { name: /^Ólafur Arnalds/ }).click()
    await expect.poll(scrollTop).toBe(0)
    const cleared = page.waitForResponse(response => response.url().includes('/api/tracks?') && !response.url().includes('artist=') && response.ok())
    await filters.getByRole('button', { name: 'Clear all' }).click()
    await cleared
    await expect(grid.getByText('Ólafur Arnalds').first()).toBeHidden()
    await filters.getByRole('button', { name: /^Show/ }).click()
    await expect(filters).toBeHidden()
    await expect(grid.locator('.trow').first()).toBeVisible()

    await grid.evaluate(el => { el.scrollTop = 3200 })
    await expect.poll(scrollTop).toBe(3200)
    const refreshed = page.waitForResponse(response => response.url().includes('/api/tracks?') && response.ok())
    await page.getByRole('button', { name: /^Sync now/ }).click()
    await refreshed
    await expect.poll(scrollTop).toBe(3200)
  })
}

test('a late Library page cannot append to a new search', async ({ page }) => {
  await page.goto('/__e2e/login')
  let releasePage
  const heldPage = new Promise(resolve => { releasePage = resolve })
  const tracks = Array.from({ length: 420 }, (_, i) => ({ id: `page-${i}`, title: `Catalog track ${i}`, artists: 'Artist' }))
  const match = { id: 'match', title: 'Search match', artists: 'Artist' }
  await page.route('**/api/tracks?*', async route => {
    const params = new URL(route.request().url()).searchParams
    const offset = Number(params.get('offset'))
    if (params.get('q')) return route.fulfill({ json: { total: 1, tracks: [match] } })
    if (offset >= 400) await heldPage
    return route.fulfill({ json: { total: tracks.length, tracks: tracks.slice(offset, offset + 200) } })
  })
  await page.goto('/#library')
  const grid = page.getByRole('grid', { name: 'Tracks' })
  await expect(grid.getByText('Catalog track 0', { exact: true })).toBeVisible()
  await grid.evaluate(el => { el.scrollTop = el.scrollHeight })
  await expect.poll(() => grid.evaluate(el => el.scrollHeight)).toBeGreaterThan(20000)
  const latePage = page.waitForRequest(request => new URL(request.url()).searchParams.get('offset') === '400')
  await grid.evaluate(el => { el.scrollTop = el.scrollHeight })
  await latePage
  try {
    await page.getByRole('searchbox', { name: 'Search', exact: true }).fill('match')
    await expect(grid.getByText('Search match')).toBeVisible()
  } finally {
    releasePage()
  }
  await expect.poll(() => grid.evaluate(el => el.scrollTop)).toBe(0)
  await expect(grid.getByRole('row')).toHaveCount(1)
  await expect(grid.getByRole('row')).toHaveText(/Search match/)
})
