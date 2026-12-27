import { expect, test } from '@playwright/test'

test('Settings prioritizes suggested roles and keeps the card in place when confirmed', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const playlist = (id, name, extra = {}) => ({
    id, name, kind: 'playlist', origin: 'mine', role: 'intake', role_source: 'auto', owner: 'Luca', is_owned: true, ...extra,
  })
  const rows = [
    playlist(5, 'Zulu'),
    playlist(2, 'mix 10', { role: 'target' }),
    playlist(1, 'Mix 2'),
    playlist(6, 'Confirmed', { role_source: 'manual' }),
    playlist(7, 'Daily Mix', { origin: 'spotify' }),
    playlist(8, 'Liked Songs', { kind: 'liked' }),
    playlist(9, 'Removed', { removed_remotely_at: '2026-12-01' }),
  ]
  await page.route('**/api/playlists', route => route.fulfill({ json: { user_name: 'Luca', playlists: rows } }))
  await page.route('**/api/playlists/1', route => {
    expect(route.request().method()).toBe('PATCH')
    expect(route.request().postDataJSON()).toEqual({ role: 'intake' })
    rows.find(p => p.id === 1).role_source = 'manual'
    return route.fulfill({ json: { ok: true } })
  })
  await page.goto('/__e2e/login')
  await page.goto('/#settings')
  await expect(page.getByRole('link', { name: 'Settings' })).toHaveAttribute('aria-current', 'page')
  const names = page.locator('.pl-name b')
  const sort = page.getByLabel('Sort by', { exact: true })
  await expect(sort).toHaveValue('review')
  await expect(names).toHaveText(['Mix 2', 'mix 10', 'Zulu', 'Confirmed', 'Daily Mix', 'Liked Songs', 'Removed'])
  await expect(page.getByRole('button', { name: '3 suggested roles to review' })).toBeVisible()
  await page.getByRole('button', { name: 'Confirm the suggested role for Mix 2' }).click()
  await expect(page.getByRole('button', { name: '2 suggested roles to review' })).toBeVisible()
  await expect(names.first()).toHaveText('Mix 2')
  await expect(page.getByRole('button', { name: 'Confirm the suggested role for Mix 2' })).toHaveCount(0)
  await sort.selectOption('name')
  await expect(names.first()).toHaveText('Confirmed')
  await sort.selectOption('role')
  await expect(names.first()).toHaveText('mix 10')
  await sort.selectOption('review')
  await expect(names).toHaveText(['mix 10', 'Zulu', 'Confirmed', 'Daily Mix', 'Liked Songs', 'Mix 2', 'Removed'])
})

test('release notes can be opened and dismissed for the current release', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const banner = page.getByRole('complementary', { name: 'Stub changelog' })
  // Never where a decision is made: not on Connect, not on the Deck (it took their height).
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Connect Spotify' })).toBeVisible()
  await expect(banner).toHaveCount(0)
  await page.goto('/__e2e/login')
  await expect(page.locator('.deck')).toBeVisible()
  await expect(banner).toHaveCount(0)
  await page.goto('/#library')
  await expect(banner).toBeInViewport()
  await expect(banner.getByRole('list')).toBeHidden()
  await banner.locator('summary').click()
  await expect(banner.getByRole('listitem').first()).toBeVisible()
  await banner.getByRole('button', { name: 'Dismiss this release' }).click()
  await page.goto('/#settings')
  await expect(page.getByRole('tab', { name: 'Playlists' })).toBeVisible()
  await expect(banner).toHaveCount(0)
  await page.evaluate(() => localStorage.setItem('stub.release.dismissed', 'previous-release'))
  await page.reload()
  await expect(banner).toBeVisible()
})

for (const width of [390, 1440]) {
  test(`Settings tabs sit directly under the main navigation at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 })
    await page.goto('/__e2e/login')
    await page.getByRole('link', { name: 'Settings' }).click()
    const header = page.getByRole('banner')
    const section = page.getByRole('tab', { name: 'Playlists' })
    const changelog = page.getByRole('complementary', { name: 'Stub changelog' })
    await expect(section).toBeInViewport()
    await expect(changelog).toBeInViewport()
    await expect.poll(async () => {
      const { y, height } = await header.boundingBox()
      return (await section.boundingBox()).y - (y + height)
    }).toBeLessThanOrEqual(10)
  })
}

test('a long list of names wraps instead of being cut off', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const authors = ['Owner One', 'Collaborator Two', 'Collaborator Three 💫', 'Collaborator.Number.Four', 'Collaborator Five']
  await page.route('**/api/playlists', route => route.fulfill({ json: { user_name: 'Owner One', playlists: [
    { id: 1, name: 'Shared', kind: 'playlist', origin: 'mine', role: 'intake', role_source: 'manual', owner: 'Owner One', is_owned: true, authors },
  ] } }))
  await page.goto('/__e2e/login')
  await page.goto('/#settings')
  const shown = page.locator('.origin-shown')
  await expect(shown).toHaveText(authors.join(', '))
  const box = await shown.evaluate(e => ({ cut: e.scrollWidth > e.clientWidth, height: e.getBoundingClientRect().height, right: e.getBoundingClientRect().right }))
  expect(box.cut).toBe(false)
  expect(box.height).toBeGreaterThan(44)  // more than one line
  expect(box.right).toBeLessThanOrEqual(390)
})
