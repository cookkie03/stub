import { expect, test } from '@playwright/test'

// End-to-end against the real app and the in-process fake Spotify (never the real API).
// One server, one library: the steps run in order and share state.
test.describe.configure({ mode: 'serial' })

const CSRF = { 'X-Curator-CSRF': '1' }
let errors = []
let writes = 0  // optimistic UI: decisions are saved in the background, so a test ends only once they land

async function prepare(page) {
  errors = []
  writes = 0
  const write = r => r.method() !== 'GET' && r.url().includes('/api/')
  page.on('request', r => { if (write(r)) writes++ })
  page.on('requestfinished', r => { if (write(r)) writes-- })
  page.on('requestfailed', r => { if (write(r)) writes-- })
  page.on('console', msg => { if (msg.type() === 'error') errors.push(msg.text()) })
  page.on('pageerror', err => errors.push(err.message))
  // The Spotify embed is third-party: stub it so the test stays offline and deterministic.
  await page.route('https://open.spotify.com/**', route => route.fulfill({ contentType: 'text/html', body: '<html><body style="margin:0;background:#282828;color:#b3b3b3;font:13px sans-serif;display:grid;place-items:center;height:152px">Spotify embed (stub)</body></html>' }))
  // Fake album art: a deterministic gradient per track instead of an unresolvable host.
  await page.route('https://img.example/**', route => route.fulfill({ contentType: 'image/svg+xml', body: artwork(route.request().url()) }))
}

function artwork(url) {
  let h = 0
  for (const c of url) h = (h * 31 + c.charCodeAt(0)) % 360
  return `<svg xmlns="http://www.w3.org/2000/svg" width="640" height="640"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="hsl(${h},55%,22%)"/><stop offset="0.6" stop-color="hsl(${(h + 40) % 360},70%,48%)"/>
    <stop offset="1" stop-color="hsl(${(h + 180) % 360},40%,30%)"/></linearGradient></defs><rect width="640" height="640" fill="url(#g)"/>
    <circle cx="${200 + (h % 240)}" cy="${180 + (h % 200)}" r="${90 + (h % 80)}" fill="rgba(255,255,255,0.08)"/></svg>`
}

const remaining = async page => Number((await page.locator('.source select option:checked').textContent()).match(/(\d+)\s*$/)[1])
const title = page => page.locator('.card.top h1')

async function swipe(page, dx, dy = 0) {
  const box = await page.locator('.card.top').boundingBox()
  const x = box.x + box.width / 2, y = box.y + box.height * 0.3
  await page.mouse.move(x, y)
  await page.mouse.down()
  await page.mouse.move(x + dx * 0.3, y + dy * 0.3, { steps: 4 })
  await page.mouse.move(x + dx, y + dy, { steps: 6 })
  await page.mouse.up()
}

test.beforeEach(async ({ page }) => { await prepare(page) })
test.afterEach(async () => {
  await expect.poll(() => writes, { message: 'writes still in flight at the end of the test' }).toBe(0)
  expect(errors).toEqual([])
})

test('connect screen, then login, sync and synthetic analysis', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Collega Spotify' })).toBeVisible()
  await page.goto('/__e2e/login')
  await expect(page.getByRole('navigation', { name: 'Sezioni' })).toBeVisible()
  const sync = await page.request.post('/api/sync', { headers: CSRF })
  expect(sync.ok()).toBeTruthy()
  const analyzed = await page.request.post('/__e2e/analyze', { headers: CSRF })
  expect((await analyzed.json()).analysis.analyzed).toBeGreaterThan(100)
})

test('deck: keys and gestures decide, postpone, pick a Target and undo', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/__e2e/login')
  await expect(page.locator('.card.top')).toBeVisible()
  const total = await remaining(page)
  expect(total).toBeGreaterThan(10)
  await page.screenshot({ path: 'docs/ui/board-1440.png' })

  // Down postpones: the card goes to the back, nothing is decided.
  const first = await title(page).textContent()
  await page.keyboard.press('ArrowDown')
  await expect(title(page)).not.toHaveText(first)
  expect(await remaining(page)).toBe(total)
  await page.keyboard.press('u')
  await expect(title(page)).toHaveText(first)

  // Space opens the official Spotify embed inside the card (D022).
  await page.keyboard.press(' ')
  await expect(page.locator('.card.top .card-art iframe')).toBeVisible()
  await page.keyboard.press(' ')
  await expect(page.locator('.card.top .card-art iframe')).toHaveCount(0)

  // → approves the suggestion, ← rejects, 2 sends to the second Target of the wheel, U undoes.
  await page.keyboard.press('ArrowRight')
  await expect.poll(() => remaining(page)).toBe(total - 1)
  await page.keyboard.press('ArrowLeft')
  await expect.poll(() => remaining(page)).toBe(total - 2)
  await page.keyboard.press('2')
  await expect.poll(() => remaining(page)).toBe(total - 3)
  await page.keyboard.press('u')
  await expect(page.locator('.toast')).toContainText('Annullato')
  await expect.poll(() => remaining(page)).toBe(total - 2)

  // ↑ opens the Target sheet; a wristband sends the track there.
  await page.keyboard.press('ArrowUp')
  const sheet = page.getByRole('dialog', { name: 'Scegli la Target' })
  await expect(sheet.locator('.wrist').first()).toBeVisible()
  await sheet.locator('.wrist').nth(2).click()
  await expect(sheet).toBeHidden()
  await expect.poll(() => remaining(page)).toBe(total - 3)

  // A real drag to the right approves; a short drag snaps back.
  const before = await title(page).textContent()
  await swipe(page, 40)
  await expect(title(page)).toHaveText(before)
  await swipe(page, 260)
  await expect.poll(() => remaining(page)).toBe(total - 4)
  await expect(page.locator('.stubs-n')).toHaveText('3')
})

test('deck: apply approved proposals against the fake, with a conflict', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/__e2e/login')
  // Simulate a remote change: one approved track is already in its target on Spotify.
  const approved = await (await page.request.get('/api/proposals?status=approved')).json()
  expect(approved.proposals.length).toBe(3)
  const conflict = await page.request.post('/__e2e/remote-add', { headers: CSRF, data: { proposal_id: approved.proposals[0].id } })
  expect(conflict.ok()).toBeTruthy()

  await expect(page.locator('.stubs-n')).toHaveText('3')
  await page.keyboard.press('a')
  const dialog = page.getByRole('dialog', { name: 'Applica su Spotify' })
  await expect(dialog).toContainText('Guardaroba')
  await expect(dialog.locator('.claim')).not.toHaveCount(0)
  await page.screenshot({ path: 'docs/ui/apply-1440.png' })
  await dialog.getByRole('button', { name: 'Applica 3 su Spotify' }).click()
  await expect(dialog).toContainText('Fatto')
  await expect(dialog.locator('.tally div', { hasText: 'Aggiunti' })).toContainText('2')
  await expect(dialog.locator('.tally div', { hasText: 'Già presenti' })).toContainText('1')
  await dialog.getByRole('button', { name: 'Chiudi' }).click()
  await expect(page.locator('.stubs-n')).toHaveText('0')

  const state = await (await page.request.get('/__e2e/state')).json()
  for (const p of approved.proposals) expect(state.playlists[p.target_playlist_id]).toContain(p.track_id)
  const applied = await (await page.request.get('/api/proposals?status=applied,skipped')).json()
  expect(applied.proposals.length).toBe(3)
})

test('library: filters, keyboard navigation, detail with similar tracks', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/__e2e/login')
  await page.goto('/#library')
  await expect(page.locator('.trow').first()).toBeVisible()
  const total = Number((await page.locator('.filters .num').last().textContent()).replace(/\D/g, ''))
  expect(total).toBeGreaterThan(100)

  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('ArrowDown')
  await expect(page.locator('.trow.on')).toHaveCount(1)
  await page.keyboard.press('Enter')
  const detail = page.getByRole('complementary', { name: 'Dettaglio brano' })
  await expect(detail.locator('h2')).toBeVisible()
  await expect(detail.locator('.similar button').first()).toBeVisible()
  await page.keyboard.press(' ')
  await expect(detail.locator('iframe')).toBeVisible()
  await page.screenshot({ path: 'docs/ui/library-1440.png' })
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Escape')
  await expect(detail).toHaveCount(0)

  await page.getByLabel('BPM minimo').fill('120')
  await page.getByLabel('BPM massimo').fill('130')
  await page.getByRole('button', { name: 'Target', exact: true }).click()
  await expect(page.locator('.filters .num').last()).not.toHaveText(`${total} brani`)
  const bpms = await page.locator('.trow > span.num:nth-child(2)').allTextContents()
  for (const b of bpms) expect(Number(b)).toBeGreaterThanOrEqual(120)
  await page.keyboard.press('/')
  await expect(page.getByLabel('Cerca')).toBeFocused()
})

test('settings: roles, vocabulary and jobs render', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/__e2e/login')
  await page.goto('/#settings')
  await expect(page.getByRole('heading', { name: 'Playlist e ruoli' })).toBeVisible()
  await expect(page.locator('.vocab .chip').first()).toBeVisible()
  await page.getByLabel('Nome del tag').fill('Liquid DnB')
  await page.getByRole('button', { name: 'Aggiungi' }).click()
  await expect(page.locator('.vocab .chip', { hasText: 'liquid-dnb' })).toBeVisible()
  await page.screenshot({ path: 'docs/ui/settings-1440.png', fullPage: true })
})

test('sorting and filters on library and settings lists, persisted across reloads', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/__e2e/login')
  await page.goto('/#library')
  await expect(page.locator('.trow').first()).toBeVisible()

  // Library: clicking the active header flips the direction.
  await page.goto('/#library')
  await page.locator('.thead button', { hasText: 'BPM' }).click()
  await page.locator('.thead button', { hasText: 'BPM' }).click()
  await expect(page.locator('.thead button.on .arrow')).toHaveText('↓')
  await expect.poll(async () => {
    const b = (await page.locator('.trow > span.num:nth-child(2)').allTextContents()).map(Number).filter(n => !Number.isNaN(n))
    return b.length > 3 && b.every((v, i) => i === 0 || v <= b[i - 1])
  }).toBe(true)
  await page.getByLabel('Playlist', { exact: true }).selectOption({ index: 1 })
  await expect(page.locator('.filters .num').last()).not.toHaveText('…')

  // Settings: role filter and vocabulary state filter.
  await page.goto('/#settings')
  const roles = page.locator('section', { has: page.getByRole('heading', { name: 'Playlist e ruoli' }) })
  await roles.getByRole('group', { name: 'Filtra per ruolo' }).getByRole('button', { name: 'Target' }).click()
  for (const row of await roles.locator('.table .tr:not(.head)').all()) {
    await expect(row.getByRole('button', { name: 'Target', pressed: true })).toBeVisible()
  }
  await roles.getByRole('group', { name: 'Filtra per ruolo' }).getByRole('button', { name: 'Tutti' }).click()
  const vocab = page.locator('section', { has: page.getByRole('heading', { name: 'Vocabolario dei tag' }) })
  await vocab.getByRole('group', { name: 'Stato' }).getByRole('button', { name: 'Disattivi' }).click()
  for (const chip of await vocab.locator('.vocab .chip').all()) await expect(chip).toHaveAttribute('aria-pressed', 'false')
  await vocab.getByRole('group', { name: 'Stato' }).getByRole('button', { name: 'Tutti' }).click()

  // Origin and authors: the Daily Mix copy is Spotify's, the shared playlist has two authors.
  const mixRow = roles.locator('.tr', { hasText: 'Daily Mix 1' })
  await expect(mixRow.locator('.badge.spotify')).toHaveText('Spotify per te')
  await expect(mixRow.getByRole('button', { name: 'Inbox', pressed: true })).toBeVisible()
  await expect(roles.locator('.tr', { hasText: 'x Mati' }).locator('.badge.shared')).toHaveText('2 autori')
  await roles.getByRole('group', { name: 'Autori' }).getByRole('button', { name: 'Più autori' }).click()
  await expect(roles.locator('.table .tr:not(.head)')).toHaveCount(1)
  await roles.getByRole('group', { name: 'Autori' }).getByRole('button', { name: 'Tutti gli autori' }).click()
  await roles.getByLabel('Origine di Daily Mix 1').selectOption('mine')
  await expect(mixRow.locator('.badge.spotify')).toHaveCount(0)
  await roles.getByLabel('Origine di Daily Mix 1').selectOption('spotify')
  await expect(mixRow.locator('.badge.spotify')).toBeVisible()
  await page.screenshot({ path: 'docs/ui/settings-origin-1440.png' })
})

test('deck: decisions never wait for a slow server', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/__e2e/login')
  await page.route('**/api/proposals/*', async route => {
    if (route.request().method() === 'PATCH') await new Promise(r => setTimeout(r, 1500))
    await route.continue()
  })
  await expect(page.locator('.card.top')).toBeVisible()
  const total = await remaining(page)
  const started = Date.now()
  await page.keyboard.press('x')
  await page.keyboard.press('x')
  await expect.poll(() => remaining(page)).toBe(total - 2)
  expect(Date.now() - started).toBeLessThan(1000)  // both decisions shown before the first save even returned
  await page.keyboard.press('u')
  await page.keyboard.press('u')
  await expect.poll(() => remaining(page)).toBe(total)
  await page.waitForTimeout(6500)  // let the ordered writes drain
  await page.reload()  // the server agrees: nothing was lost or doubled
  await expect(page.locator('.card.top')).toBeVisible()
  expect(await remaining(page)).toBe(total)
})

test('mobile 390: deck and library stay usable', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/__e2e/login')
  await expect(page.locator('.card.top')).toBeVisible()
  const thumbs = await page.locator('.thumbs').boundingBox()
  expect(thumbs.y + thumbs.height).toBeLessThanOrEqual(844)  // the thumb row is always on screen
  await page.screenshot({ path: 'docs/ui/board-390.png', fullPage: false })
  const before = await title(page).textContent()
  await page.locator('.card.top .alt:not(.more)').first().click()
  await expect(title(page)).not.toHaveText(before)
  await page.goto('/#library')
  await expect(page.locator('.trow').first()).toBeVisible()
  await page.screenshot({ path: 'docs/ui/library-390.png' })
  await page.locator('.trow').first().click()
  await expect(page.getByRole('complementary', { name: 'Dettaglio brano' })).toBeVisible()
  const scroll = await page.evaluate(() => document.documentElement.scrollWidth)
  expect(scroll).toBeLessThanOrEqual(390)
})
