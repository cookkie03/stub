import { expect, test } from '@playwright/test'

// Every one-tap setting can be taken back from its message (issue #52). Each test ends where it started.
test.describe.configure({ mode: 'serial' })
const CSRF = { 'X-Curator-CSRF': '1' }
const toast = page => page.locator('.toast')
const undo = page => toast(page).getByRole('button', { name: 'Undo' })
const playlists = async page => (await (await page.request.get('/api/playlists')).json()).playlists
const byId = async (page, id) => (await playlists(page)).find(p => p.id === id)
const card = (page, name) => page.locator('.pl').filter({ has: page.locator('.pl-name b').getByText(name, { exact: true }) })

async function takeBack(page, said) {
  await expect(toast(page)).toContainText(said)
  await undo(page).click()
  await expect(toast(page)).toHaveText('Undone')
}

test.beforeEach(async ({ page }) => {
  await page.route('https://img.example/**', route => route.fulfill({ status: 204 }))
  await page.goto('/__e2e/login')
  expect((await page.request.post('/api/sync', { headers: CSRF })).ok()).toBeTruthy()
})

test('a role goes back to what it was, still automatic if it was automatic', async ({ page }) => {
  const p = (await playlists(page)).find(x => x.role_source === 'auto' && x.is_owned && x.kind === 'playlist' && x.role !== 'archive')
  await page.goto('/#settings')
  await card(page, p.name).getByRole('button', { name: 'Archive', exact: true }).click()
  await expect(card(page, p.name)).toContainText('role set by you')
  await expect(toast(page)).toContainText(`${p.name} is now Archive`)
  expect((await undo(page).boundingBox()).height).toBeGreaterThanOrEqual(44)
  await undo(page).focus()
  await page.keyboard.press('Enter')
  await expect(toast(page)).toHaveText('Undone')
  await expect(card(page, p.name)).not.toContainText('role set by you')
  await page.reload()
  await expect(card(page, p.name)).toBeVisible()
  expect(await byId(page, p.id)).toMatchObject({ role: p.role, role_source: 'auto' })
})

test('a credit goes back together with the role that moved with it', async ({ page }) => {
  const p = (await playlists(page)).find(x => x.origin_source === 'auto' && x.is_owned && x.kind === 'playlist' && x.origin !== 'others')
  await page.goto('/#settings')
  await page.getByLabel(`Credit of ${p.name}`, { exact: true }).selectOption('others')
  await expect.poll(async () => (await byId(page, p.id)).origin).toBe('others')
  await takeBack(page, `${p.name} is now credited to Someone else`)
  expect(await byId(page, p.id)).toMatchObject({ role: p.role, role_source: p.role_source, origin: p.origin, origin_source: 'auto' })
})

test('a switch can be taken back after leaving Settings, and again from a screen opened meanwhile', async ({ page }) => {
  const p = (await playlists(page)).find(x => x.role === 'intake' && x.kind === 'liked')
  const name = `Move tracks out of ${p.name} on apply`
  await page.goto('/#settings')
  const toggle = page.getByRole('switch', { name })
  await expect(toggle).toBeChecked({ checked: Boolean(p.remove_after_move) })
  await toggle.click({ force: true })
  await expect(toast(page)).toContainText('on apply')
  await page.getByRole('link', { name: 'Library' }).click()
  await takeBack(page, 'on apply')
  expect((await byId(page, p.id)).remove_after_move).toBe(p.remove_after_move)

  await page.getByRole('link', { name: 'Settings' }).click()
  await toggle.click({ force: true })
  await page.getByRole('link', { name: 'Library' }).click()
  await page.getByRole('link', { name: 'Settings' }).click()  // a new screen, showing the change
  await expect(toggle).toBeChecked({ checked: !p.remove_after_move })
  await takeBack(page, 'on apply')
  await expect(toggle).toBeChecked({ checked: Boolean(p.remove_after_move) })
})

test('Deck preferences, a tag and the feedback switch can be taken back', async ({ page }) => {
  const prefs = async () => (await page.request.get('/api/preferences')).json()
  const before = await prefs()
  await page.goto('/#settings')
  await page.getByRole('button', { name: 'Deck', exact: true }).or(page.getByRole('tab', { name: 'Deck' })).first().click()
  const group = name => page.getByRole('group', { name })
  for (const [name, said] of [['Targets proposed for each track', 'per track'], ['When you reject', 'Next rejections'],
    ['A rejected track', 'A rejected track'], ['Ask again about tracks you placed yourself', /ask again/i]]) {
    const was = await group(name).locator('button[aria-pressed="true"]').textContent()
    await group(name).locator('button[aria-pressed="false"]').first().click()
    await takeBack(page, said)
    await expect(group(name).locator('button[aria-pressed="true"]')).toHaveText(was)
  }
  expect(await prefs()).toEqual(before)

  const use = page.getByRole('checkbox', { name: 'Use it to rank the Targets' })
  await page.getByText('Use it to rank the Targets').click()
  await takeBack(page, 'rank')
  await expect(use).toBeChecked()

  await page.getByRole('button', { name: 'Tags', exact: true }).or(page.getByRole('tab', { name: 'Tags' })).first().click()
  const chip = page.locator('.vocab .chip[aria-pressed="true"]').first()
  const tag = await chip.textContent()
  await chip.click()
  await takeBack(page, `${tag} is now off`)
  await expect(page.locator('.vocab').getByRole('button', { name: tag, exact: true })).toHaveAttribute('aria-pressed', 'true')
})

test('an Undo that fails says so and shows what the server has', async ({ page }) => {
  await page.goto('/#settings')
  await page.getByRole('button', { name: 'Deck', exact: true }).or(page.getByRole('tab', { name: 'Deck' })).first().click()
  const group = page.getByRole('group', { name: 'Targets proposed for each track' })
  const pressed = group.locator('button[aria-pressed="true"]')
  const was = await pressed.textContent()
  await group.locator('button[aria-pressed="false"]').first().click()
  await expect(toast(page)).toContainText('per track')
  const now = await pressed.textContent()
  await page.route('**/api/preferences/choices', route => route.fulfill({ status: 500, json: { detail: 'Broken on purpose' } }))
  await undo(page).click()
  await expect(toast(page)).toHaveText('Not undone. Broken on purpose')
  await expect(pressed).toHaveText(now)
  await page.unrouteAll({ behavior: 'ignoreErrors' })
  await group.getByRole('button', { name: was, exact: true }).click()
})

test('an Undo that only half works does not say nothing was undone', async ({ page }) => {
  const inbox = (await playlists(page)).find(p => p.role === 'intake' && (p.is_owned || p.kind === 'liked'))
  await page.goto('/#settings')
  const group = page.getByRole('group', { name: 'On apply, a track' })
  const was = await group.locator('button[aria-pressed="true"]').textContent()
  const before = was === 'Moves'
  // One Inbox set differently from the default, so that the Undo has to write it back on its own.
  const differs = await page.request.patch(`/api/playlists/${inbox.id}`, { headers: CSRF, data: { remove_after_move: !before } })
  expect(differs.ok()).toBeTruthy()
  await page.reload()
  await group.locator('button[aria-pressed="false"]').click()
  await expect(toast(page)).toContainText('Tracks now')
  await page.route(`**/api/playlists/${inbox.id}`, route => route.fulfill({ status: 500, json: { detail: 'Broken on purpose' } }))
  await undo(page).click()
  await expect(toast(page)).toHaveText('Not everything was undone. Broken on purpose')
  await expect(group.locator('button[aria-pressed="true"]')).toHaveText(was)
  await page.unrouteAll({ behavior: 'ignoreErrors' })
  await page.request.patch(`/api/playlists/${inbox.id}`, { headers: CSRF, data: { remove_after_move: Boolean(inbox.remove_after_move) } })
})
