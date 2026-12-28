import { expect, test } from '@playwright/test'

// Sets (D058) against the real app and the fake Spotify: brief, build, change by hand, create, and what can go wrong.
test.describe.configure({ mode: 'serial' })

const CSRF = { 'X-Curator-CSRF': '1' }
const PHONE = { width: 390, height: 844 }
const DESK = { width: 1440, height: 900 }
let errors, creates

const post = (page, url, data) => page.request.post(url, { headers: CSRF, data })
const created = async page => (await (await page.request.get('/__e2e/created')).json()).playlists
const calm = page => page.waitForTimeout(600)
const wide = page => page.evaluate(() => [document.scrollingElement, ...document.querySelectorAll('.pane, .review, .sheet-body, .sheet-panel, .dock')]
  .filter(e => e.scrollWidth > e.clientWidth + 1).map(e => e.className || 'page'))
/** Buttons a finger would miss, counting the invisible area around them. */
const small = page => page.evaluate(() => [...document.querySelectorAll('.sets button:not(:disabled), .sets a')]
  .filter(b => {
    const r = b.getBoundingClientRect(), more = Number.parseFloat(getComputedStyle(b, '::before').top) || 0
    return r.width && r.height - 2 * Math.min(0, more) < 43.5
  }).map(b => `${b.textContent || b.getAttribute('aria-label')} ${Math.round(b.getBoundingClientRect().height)}`))
const nameless = page => page.evaluate(() => [...document.querySelectorAll('.sets button, .sets input, .sets textarea, .sets a')]
  .filter(e => !(e.getAttribute('aria-label') || e.textContent.trim() || e.labels?.length)).map(e => e.outerHTML.slice(0, 80)))
const titles = page => page.locator('.tk .who b').allTextContents()
const saved = page => page.waitForResponse(r => r.request().method() === 'PATCH' && /\/api\/sets\/\d+\/versions/.test(r.url()))
const target = (page, name = 'garage club') => page.getByRole('group', { name: 'Sounds like' }).getByRole('button', { name })

test.beforeEach(async ({ page }) => {
  errors = []; creates = []
  page.on('pageerror', e => errors.push(e.message))
  page.on('console', m => { if (m.type() === 'error' && !/409|ERR_INTERNET_DISCONNECTED|ERR_FAILED/.test(m.text())) errors.push(m.text()) })
  page.on('request', r => { if (r.method() === 'POST' && /\/api\/sets\/\d+\/create/.test(r.url())) creates.push(r.url()) })
  await page.route('https://img.example/**', r => r.fulfill({ contentType: 'image/svg+xml', body: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><path fill="#5B4B5E" d="M0 0h10v10H0z"/><circle cx="6" cy="5" r="3" fill="#D8CDBB"/></svg>' }))
  await page.addInitScript(() => localStorage.setItem('stub.release.dismissed', '2026-12-28-settings-undo'))
  await page.goto('/__e2e/login')
})
test.afterEach(() => { expect(errors).toEqual([]) })

test.beforeAll(async ({ browser }) => {
  const page = await browser.newPage()
  await page.goto('/__e2e/login')
  expect((await post(page, '/api/sync')).ok()).toBeTruthy()
  expect((await post(page, '/__e2e/analyze')).ok()).toBeTruthy()
  const { playlists } = await (await page.request.get('/api/playlists')).json()
  for (const p of playlists.filter(p => ['garage club', 'slow tide', 'mīdnįght røōm'].includes(p.name))) {
    expect((await page.request.patch(`/api/playlists/${p.id}`, { headers: CSRF, data: { role: 'target' } })).ok()).toBeTruthy()
  }
  await page.close()
})

test.afterAll(async ({ browser }) => {
  const page = await browser.newPage()
  await page.goto('/__e2e/login')
  await post(page, '/__e2e/sets/heal')
  await post(page, '/__e2e/sets/clear')
  for (const s of (await (await page.request.get('/api/sets')).json()).sets) await page.request.delete(`/api/sets/${s.id}`, { headers: CSRF })
  await post(page, '/api/sync')
  await page.close()
})

test('phone: brief, build, change by hand, create and read back', async ({ page }) => {
  await page.setViewportSize(PHONE)
  await page.goto('/#sets')
  await expect(page.locator('.dock')).toContainText('Choose a playlist, a tag or a sentence')
  await expect(page.getByRole('button', { name: 'Build the set' })).toBeDisabled()
  await target(page).click()
  await page.getByRole('button', { name: '45 min' }).click()
  await expect(page.locator('.dock')).toContainText('tracks fit')
  await calm(page)
  await page.screenshot({ path: 'docs/ui/sets-brief-390.png' })
  expect(await wide(page)).toEqual([])
  expect(await small(page)).toEqual([])
  expect(await nameless(page)).toEqual([])

  await page.getByRole('button', { name: 'Build the set' }).click()
  await expect(page.getByRole('heading', { name: 'garage club, full night' })).toBeFocused()
  await expect(page.locator('.tk').first()).toBeVisible()
  await calm(page)
  await page.screenshot({ path: 'docs/ui/sets-390.png' })
  expect(await wide(page)).toEqual([])
  expect(await small(page)).toEqual([])
  expect(await nameless(page)).toEqual([])

  // The keyboard moves a track, pins it, and Undo puts it back.
  const before = await titles(page)
  let done = saved(page)
  await page.locator('.tk .grip').first().focus()
  await page.keyboard.press('ArrowDown')
  await done
  expect(await titles(page)).toEqual([before[1], before[0], ...before.slice(2)])
  await expect(page.locator('.tk').nth(1).locator('.grip')).toBeFocused()
  await expect(page.locator('.tk').nth(1)).toHaveClass(/pinned/)
  done = saved(page)
  await page.locator('.toast').getByRole('button', { name: 'Undo' }).click()
  await done
  expect(await titles(page)).toEqual(before)

  // A finger does the same.
  done = saved(page)
  const grip = await page.locator('.tk .grip').nth(2).boundingBox(), goal = await page.locator('.tk .grip').nth(0).boundingBox()
  await page.mouse.move(grip.x + 20, grip.y + 30)
  await page.mouse.down()
  await page.mouse.move(grip.x + 20, goal.y + 20, { steps: 8 })
  await page.mouse.up()
  await done
  expect((await titles(page))[0]).toBe(before[2])

  // A track's sheet: why it is here, a swap, and the pins hold when the rest is rebuilt.
  await page.locator('.open-tk').nth(3).click()
  const sheet = page.getByRole('dialog', { name: 'Track' })
  await expect(sheet).toContainText('Chosen for the sound of garage club')
  await expect(sheet.locator('.cand').first()).toBeVisible()
  await calm(page)
  await page.screenshot({ path: 'docs/ui/sets-track-390.png' })
  expect(await small(page)).toEqual([])
  const other = await sheet.locator('.cand b').first().textContent()
  done = saved(page)
  await sheet.locator('.cand').first().click()
  await done
  expect((await titles(page))[3]).toBe(other)
  await page.getByRole('button', { name: 'Rebuild the rest' }).click()
  await expect(page.getByRole('group', { name: 'Versions' }).getByRole('button')).toHaveCount(2)
  const again = await titles(page)
  expect([again[0], again[3]]).toEqual([before[2], other])
  expect(await created(page)).toEqual([])

  // Spotify only after the preview and a second, explicit button.
  await page.getByRole('button', { name: 'Create…' }).click()
  await expect(page.locator('.plan li')).toHaveCount(again.length)
  await calm(page)
  await page.screenshot({ path: 'docs/ui/sets-create-390.png' })
  expect(await wide(page)).toEqual([])
  expect(await small(page)).toEqual([])
  expect(creates).toEqual([])
  await page.getByLabel('Name').fill('Invented evening')
  await page.getByRole('button', { name: 'Create it on Spotify' }).click()
  await expect(page.getByRole('heading', { name: '“Invented evening” is on Spotify' })).toBeFocused()
  await expect(page.locator('.review')).toContainText(`${again.length} of ${again.length} tracks, in the right order`)
  await calm(page)
  await page.screenshot({ path: 'docs/ui/sets-report-390.png' })
  expect(await wide(page)).toEqual([])
  const [list] = await created(page)
  const { sets } = await (await page.request.get('/api/sets')).json()
  const set = await (await page.request.get(`/api/sets/${sets[0].id}`)).json()
  expect(list).toMatchObject({ name: 'Invented evening', public: false, tracks: set.version.items.map(t => t.track_id) })
  expect(creates).toHaveLength(1)
  await page.getByRole('button', { name: 'See if it changed on Spotify' }).click()
  await expect(page.locator('.review')).toContainText('still exactly as Stub made it')

  // Ears have the last word: a join can be rated once the playlist exists.
  await page.getByRole('button', { name: 'Back to the set' }).click()
  await page.locator('.open-tk').first().click()
  await sheet.getByRole('button', { name: 'It worked' }).click()
  await expect(sheet.getByRole('button', { name: 'It worked' })).toHaveAttribute('aria-pressed', 'true')
  await expect.poll(async () => (await (await page.request.get(`/api/sets/${sets[0].id}`)).json()).version.joins[0].worked).toBe(true)
  await page.keyboard.press('Escape')
  await expect(sheet).toBeHidden()

  // A change afterwards makes a new version and leaves the playlist alone.
  done = saved(page)
  await page.locator('.tk .grip').nth(1).focus()
  await page.keyboard.press('ArrowDown')
  await done
  await expect(page.getByRole('group', { name: 'Versions' }).getByRole('button')).toHaveCount(3)
  expect((await created(page))[0].tracks).toEqual(list.tracks)
})

test('tags keep tracks in or out, limits say what they cost', async ({ page }) => {
  await page.setViewportSize(PHONE)
  await page.goto('/#sets')
  await page.getByRole('button', { name: 'Tags to include or leave out' }).click()
  const sheet = page.getByRole('dialog', { name: 'Tags' })
  const [first, second] = await sheet.locator('.taglist li b').allTextContents()
  await sheet.getByRole('button', { name: `Include ${first}`, exact: true }).click()
  await sheet.getByRole('button', { name: `Leave out ${second}`, exact: true }).click()
  await expect(sheet.getByRole('button', { name: `Include ${first}`, exact: true })).toHaveAttribute('aria-pressed', 'true')
  await calm(page)
  await page.screenshot({ path: 'docs/ui/sets-tags-390.png' })
  expect(await wide(page)).toEqual([])
  expect(await small(page)).toEqual([])
  await sheet.getByRole('button', { name: 'Done' }).click()
  await expect(page.getByRole('button', { name: `Stop asking for ${first}` })).toBeVisible()
  await expect(page.getByRole('button', { name: `Stop leaving out ${second}` })).toBeVisible()
  await expect(page.locator('.dock')).toContainText(/tracks? fit/)

  await page.getByRole('button', { name: /^Limits/ }).click()
  const limits = page.getByRole('dialog', { name: 'Limits' })
  await limits.getByRole('textbox', { name: 'From' }).fill('179')
  await calm(page)
  expect(await wide(page)).toEqual([])
  expect(await small(page)).toEqual([])
  await limits.getByRole('button', { name: 'Done' }).click()
  await expect(page.locator('.dock')).toContainText(/Only \d+ tracks? fit, of about/)
  await expect(page.getByRole('button', { name: 'Build the set' })).toBeDisabled()
})

test('a sentence says how long it takes, ranks without excluding, and can be left out', async ({ page }) => {
  await page.setViewportSize(PHONE)
  await page.goto('/#sets')
  await target(page).click()
  await expect(page.locator('.dock')).toContainText('tracks fit')
  const fits = await page.locator('.dock p').textContent()
  await page.getByLabel('In your own words, optional').fill('warm evening house')
  await expect(page.locator('#sentence-note')).toContainText('20 to 45 s')
  await page.getByRole('button', { name: 'Read it' }).click()
  await expect(page.locator('#sentence-note')).toContainText('Reading it')
  await expect(page.getByRole('button', { name: 'Build the set' })).toBeDisabled()
  await expect(page.locator('#sentence-note')).toContainText('Closest to it', { timeout: 15_000 })
  await expect(page.locator('.dock p')).toHaveText(fits)
  await page.getByRole('button', { name: 'Build the set' }).click()
  await expect(page.locator('.tk').first()).toBeVisible()

  await page.reload()  // a sentence read before is known at once
  await expect(page.getByRole('button', { name: 'Try another' })).toBeEnabled()

  await page.getByRole('button', { name: 'Change the brief' }).click()
  await page.getByLabel('In your own words, optional').fill('unreadable words')
  await page.getByRole('button', { name: 'Read it' }).click()
  await expect(page.locator('#sentence-note')).toContainText('could not read it', { timeout: 15_000 })
  await page.getByRole('button', { name: 'Without it' }).click()
  await expect(page.getByRole('group', { name: 'Versions' }).getByRole('button')).toHaveCount(2)
  await page.getByRole('button', { name: 'Change the brief' }).click()
  await expect(page.getByLabel('In your own words, optional')).toHaveValue('')
})

test('a lost answer never makes a second playlist by itself, and a stop goes on where it was', async ({ page }) => {
  await post(page, '/__e2e/sets/clear')
  await page.setViewportSize(PHONE)
  await page.goto('/#sets')
  await target(page, 'slow tide').click()
  await page.getByRole('button', { name: '45 min' }).click()
  await page.getByRole('button', { name: 'Build the set' }).click()
  await page.getByRole('button', { name: 'Create…' }).click()
  await page.getByLabel('Name').fill('Twice shy')
  await post(page, '/__e2e/sets/lose-answer')
  await page.getByRole('button', { name: 'Create it on Spotify' }).click()
  await expect(page.getByRole('heading', { name: 'Spotify did not confirm the playlist' })).toBeVisible()
  expect(await created(page)).toHaveLength(1)
  await post(page, '/__e2e/sets/break-filling')
  await page.getByRole('button', { name: 'Fill “Twice shy”' }).click()
  await expect(page.getByRole('heading', { name: 'Stopped halfway' })).toBeVisible()
  await calm(page)
  await page.screenshot({ path: 'docs/ui/sets-paused-390.png' })
  expect(await small(page)).toEqual([])
  await page.reload()  // nothing is only in this window
  await page.getByRole('button', { name: 'Look at it' }).click()
  await post(page, '/__e2e/sets/heal')
  await page.getByRole('button', { name: 'Go on' }).click()
  await expect(page.getByRole('heading', { name: '“Twice shy” is on Spotify' })).toBeVisible()
  const lists = await created(page)
  expect(lists).toHaveLength(1)
  expect(new Set(lists[0].tracks).size).toBe(lists[0].tracks.length)
})

test('without a connection a set can be read, and nothing is queued', async ({ page, context }) => {
  await page.setViewportSize(PHONE)
  await page.goto('/#sets')
  await page.locator('.old .row').first().click()
  await expect(page.locator('.tk').first()).toBeVisible()
  await context.setOffline(true)
  await page.locator('.open-tk').first().click()  // the first request without an answer says that we are offline
  await expect(page.locator('.dock')).toContainText('Reading only, without a connection')
  await page.keyboard.press('Escape')
  await expect(page.getByRole('button', { name: 'Create…' })).toBeDisabled()
  await expect(page.locator('.grip').first()).toBeDisabled()
  await page.getByRole('button', { name: 'Change the brief' }).click()
  await expect(page.locator('.dock')).toContainText('Building a set needs the connection')
  await expect(page.locator('.dock .cta')).toBeDisabled()
  await context.setOffline(false)
  await expect(page.locator('.dock .cta')).toBeEnabled({ timeout: 15_000 })
  expect(creates).toEqual([])
})

test('small phone, desktop and reduced motion', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/#sets')
  for (const width of [390, 375, 360, 320]) {  // five sections and Sync, none of them cut off
    await page.setViewportSize({ width, height: 640 })
    expect(await page.locator('.topbar').evaluate(e => e.scrollWidth - e.clientWidth), `${width}px`).toBeLessThanOrEqual(0)
  }
  await expect(page.locator('.old .row').first()).toBeVisible()
  expect(await wide(page)).toEqual([])
  await page.locator('.old .row').last().click()
  await expect(page.locator('.tk').first()).toBeVisible()
  expect(await wide(page)).toEqual([])
  await page.screenshot({ path: 'test-results/sets-320.png' })
  expect(await page.locator('.dock .cta').first().evaluate(e => getComputedStyle(e).transitionDuration)).toBe('0s')

  await page.setViewportSize(DESK)
  await expect(page.getByRole('region', { name: 'Brief' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Set', exact: true })).toBeVisible()
  await calm(page)
  await page.screenshot({ path: 'docs/ui/sets-1440.png' })
  expect(await wide(page)).toEqual([])
  await page.getByRole('button', { name: 'Compare versions' }).click()
  const compare = page.getByRole('dialog', { name: 'Compare versions' })
  await expect(compare.locator('tbody tr')).toHaveCount(7)
  await page.keyboard.press('Escape')
  await expect(page.getByRole('link', { name: 'Settings' })).toHaveAttribute('href', '#settings')
})
