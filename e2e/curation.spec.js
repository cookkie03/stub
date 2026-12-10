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

test('board: keyboard triage with 1–9, Enter, X, Space, arrows and undo', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/__e2e/login')
  const card = page.locator('.focus-card')
  await expect(card).toBeVisible()
  const counter = card.locator('.label').first()
  const total = Number((await counter.textContent()).split('/')[1].split('·')[0].trim())
  expect(total).toBeGreaterThan(10)
  await expect(page.locator('.target')).toHaveCount(3)
  await page.screenshot({ path: 'docs/ui/board-1440.png' })

  // Arrows move the focus without deciding.
  const first = await card.locator('h1').textContent()
  await page.keyboard.press('ArrowDown')
  await expect(card.locator('h1')).not.toHaveText(first)
  await page.keyboard.press('ArrowUp')
  await expect(card.locator('h1')).toHaveText(first)

  // Space opens the official Spotify embed (D022).
  await page.keyboard.press(' ')
  await expect(page.locator('.embed iframe')).toBeVisible()
  await page.keyboard.press(' ')
  await expect(page.locator('.embed iframe')).toHaveCount(0)

  // Enter approves the suggestion, X rejects, 2 sends to the second target, U undoes.
  await page.keyboard.press('Enter')
  await expect(page.locator('.toast')).toContainText('→')
  await page.keyboard.press('x')
  await expect(page.locator('.toast')).toContainText('Scartato')
  const second = await page.locator('.target').nth(1).locator('.name').textContent()
  await page.keyboard.press('2')
  await expect(page.locator('.toast')).toContainText(second)
  await page.keyboard.press('u')
  await expect(page.locator('.toast')).toContainText('Annullato')
  await expect(counter).toContainText(`/ ${total - 2}`)

  // Approve a few more with digits so the apply has several targets (one decision at a time).
  await page.keyboard.press('1')
  await expect(counter).toContainText(`/ ${total - 3}`)
  await page.keyboard.press('3')
  await expect(counter).toContainText(`/ ${total - 4}`)
  await expect(page.getByRole('button', { name: /^Applica \d+$/ })).toHaveText('Applica 3')
})

test('board: apply approved proposals against the fake, with a conflict', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/__e2e/login')
  // Simulate a remote change: one approved track is already in its target on Spotify.
  const approved = await (await page.request.get('/api/proposals?status=approved')).json()
  expect(approved.proposals.length).toBe(3)
  const conflict = await page.request.post('/__e2e/remote-add', { headers: CSRF, data: { proposal_id: approved.proposals[0].id } })
  expect(conflict.ok()).toBeTruthy()

  await expect(page.getByRole('button', { name: /^Applica \d+$/ })).toHaveText('Applica 3')
  await page.keyboard.press('a')
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('Applica su Spotify')
  await expect(dialog.getByRole('button', { name: 'Applica 3' })).toBeFocused()
  await page.screenshot({ path: 'docs/ui/apply-1440.png' })
  await page.keyboard.press('Enter')
  await expect(dialog).toContainText('Fatto')
  await expect(dialog.locator('tr', { hasText: 'Brani aggiunti' })).toContainText('2')
  await expect(dialog.locator('tr', { hasText: 'Già presenti' })).toContainText('1')
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)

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

test('sorting and filters on every list, persisted across reloads', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/__e2e/login')
  const queue = page.locator('.queue-head .listtools')
  await expect(queue).toBeVisible()
  const total = Number((await queue.locator('.lt-count').textContent()).replace(/\D/g, ''))

  // Queue: server-side sort by title, ascending, then flipped.
  await queue.getByLabel('Ordina per').selectOption('title')
  const titles = async () => (await page.locator('.qrow .t').allTextContents()).map(t => t.split(' · ')[0].trim())
  await expect.poll(async () => { const t = await titles(); const key = x => x.toLowerCase(); return t.length > 1 && t.every((v, i) => i === 0 || key(t[i - 1]) <= key(v)) }).toBe(true) // SQLite NOCASE order
  const firstAsc = (await titles())[0]
  await queue.getByRole('button', { name: /inverti/ }).click()
  await expect.poll(async () => (await titles())[0]).not.toBe(firstAsc)

  // Queue: text search and minimum confidence.
  await queue.getByLabel('Cerca in coda').fill(firstAsc)
  await expect(queue.locator('.lt-count')).toContainText(`/ `)
  await expect.poll(async () => {
    const rows = await titles()
    return rows.length > 0 && rows.length < total && rows.every(t => t.toLowerCase().includes(firstAsc.toLowerCase()))
  }).toBe(true)
  await queue.getByLabel('Azzera filtri').click()
  await expect(queue.locator('.lt-count')).toHaveText(String(total))
  await queue.getByRole('group', { name: 'Fiducia minima' }).getByRole('button', { name: '≥ 60%' }).click()
  await expect(queue.getByRole('button', { name: '≥ 60%' })).toHaveAttribute('aria-pressed', 'true')
  await expect.poll(async () => (await page.locator('.qrow .pct').allTextContents()).every(p => Number(p.replace('%', '')) >= 60)).toBe(true)
  await queue.getByRole('group', { name: 'Fiducia minima' }).getByRole('button', { name: 'Ogni fiducia' }).click()

  // Target rack: filtering re-maps key 1 to the first visible Target.
  const rack = page.locator('.targets-col .listtools')
  const names = await page.locator('.target .name').allTextContents()
  await rack.getByLabel('Cerca in Target').fill(names[names.length - 1])
  await expect(page.locator('.target')).toHaveCount(1)
  await expect(page.locator('.target kbd')).toHaveText('1')
  const card = page.locator('.focus-card h1')
  const before = await card.textContent()
  await page.locator('body').click({ position: { x: 5, y: 5 } })
  await page.keyboard.press('1')
  await expect(page.locator('.toast').last()).toContainText(names[names.length - 1])
  await expect(card).not.toHaveText(before)
  await page.keyboard.press('u')
  await expect(card).toHaveText(before)
  await rack.getByLabel('Cerca in Target').fill('')

  // Persisted: the queue sort survives a reload.
  await page.reload()
  await expect(page.locator('.queue-head').getByLabel('Ordina per')).toHaveValue('title')
  await page.screenshot({ path: 'docs/ui/board-filters-1440.png' })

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

test('board: keys never wait for a slow server', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/__e2e/login')
  await page.route('**/api/proposals/*', async route => {
    if (route.request().method() === 'PATCH') await new Promise(r => setTimeout(r, 1500))
    await route.continue()
  })
  const card = page.locator('.focus-card')
  const counter = card.locator('.label').first()
  await expect(card).toBeVisible()
  const total = Number((await counter.textContent()).split('/')[1].split('·')[0].trim())
  const started = Date.now()
  await page.keyboard.press('x')
  await page.keyboard.press('x')
  await expect(counter).toContainText(`/ ${total - 2}`)
  expect(Date.now() - started).toBeLessThan(1000)  // both decisions shown before the first save even returned
  await expect(counter).toContainText('salvo')
  await page.keyboard.press('u')
  await page.keyboard.press('u')
  await expect(counter).toContainText(`/ ${total}`)
  await expect(counter).not.toContainText('salvo', { timeout: 10000 })
  await page.reload()  // the server agrees once the queue drained: nothing was lost or doubled
  await expect(page.locator('.focus-card .label').first()).toContainText(`/ ${total}`)
})

test('mobile 390: board and library stay usable', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/__e2e/login')
  await expect(page.locator('.focus-card')).toBeVisible()
  await page.screenshot({ path: 'docs/ui/board-390.png', fullPage: false })
  const before = await page.locator('.focus-card h1').textContent()
  await page.locator('.target').first().click()
  await expect(page.locator('.focus-card h1')).not.toHaveText(before)
  await page.goto('/#library')
  await expect(page.locator('.trow').first()).toBeVisible()
  await page.screenshot({ path: 'docs/ui/library-390.png' })
  await page.locator('.trow').first().click()
  await expect(page.getByRole('complementary', { name: 'Dettaglio brano' })).toBeVisible()
  const scroll = await page.evaluate(() => document.documentElement.scrollWidth)
  expect(scroll).toBeLessThanOrEqual(390)
})
