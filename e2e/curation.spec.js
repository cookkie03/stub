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
  // Snippets come from YouTube in production; here every one is a short generated tone (D038).
  await page.route('**/api/tracks/*/snippet', route => route.fulfill({ contentType: 'audio/wav', body: TONE }))
  // Fake album art: a deterministic gradient per track instead of an unresolvable host.
  await page.route('https://img.example/**', route => route.fulfill({ contentType: 'image/svg+xml', body: artwork(route.request().url()) }))
}

// 3 s of a 440 Hz tone, 8 kHz mono 16-bit PCM.
const TONE = (() => {
  const rate = 8000, n = rate * 3, buf = Buffer.alloc(44 + n * 2)
  buf.write('RIFF', 0); buf.writeUInt32LE(36 + n * 2, 4); buf.write('WAVEfmt ', 8); buf.writeUInt32LE(16, 16)
  buf.writeUInt16LE(1, 20); buf.writeUInt16LE(1, 22); buf.writeUInt32LE(rate, 24); buf.writeUInt32LE(rate * 2, 28)
  buf.writeUInt16LE(2, 32); buf.writeUInt16LE(16, 34); buf.write('data', 36); buf.writeUInt32LE(n * 2, 40)
  for (let i = 0; i < n; i++) buf.writeInt16LE(Math.round(Math.sin(2 * Math.PI * 440 * i / rate) * 6000), 44 + i * 2)
  return buf
})()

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
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Connect Spotify' })).toBeVisible()
  await page.screenshot({ path: 'docs/ui/connect-390.png' })
  await page.goto('/__e2e/login')
  await expect(page.getByRole('navigation', { name: 'Sections' })).toBeVisible()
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

  // Muted by default: nothing streams. Space turns the sound on, and every later card plays on its own (D038, D041).
  const snippets = []
  page.on('request', r => { if (r.method() === 'GET' && r.url().endsWith('/snippet')) snippets.push(r.url()) })
  const sound = page.locator('.card.top .listen')
  await expect(sound).toHaveAttribute('aria-pressed', 'false')
  expect(snippets).toHaveLength(0)
  await page.keyboard.press(' ')
  await expect(sound).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('.card.top .listen.snip.playing')).toBeVisible()
  await page.keyboard.press('ArrowDown')
  await expect.poll(() => new Set(snippets).size).toBeGreaterThanOrEqual(2)
  await expect(page.locator('.card.top .listen.snip.playing')).toBeVisible()
  await page.reload()
  await expect(page.locator('.card.top .listen')).toHaveAttribute('aria-pressed', 'true')  // persists
  await page.keyboard.press('u')
  await expect(title(page)).toHaveText(first)
  await page.keyboard.press(' ')
  await expect(sound).toHaveAttribute('aria-pressed', 'false')
  await expect(page.locator('.card.top .listen.snip')).toHaveCount(0)
  expect(await page.evaluate(() => localStorage.getItem('deck.sound'))).toBe('off')

  // → approves the suggestion, ← rejects, 2 sends to the second Target of the wheel, U undoes.
  await page.keyboard.press('ArrowRight')
  await expect.poll(() => remaining(page)).toBe(total - 1)
  await page.keyboard.press('ArrowLeft')
  await expect.poll(() => remaining(page)).toBe(total - 2)
  await page.keyboard.press('2')  // the Target's own card, when it was waiting, is settled with it (D053)
  await expect.poll(() => remaining(page)).toBeLessThan(total - 2)
  await page.keyboard.press('u')
  await expect(page.locator('.toast')).toContainText('Undone')
  await expect.poll(() => remaining(page)).toBe(total - 2)

  // ↑ opens the Target sheet; a wristband sends the track there.
  await page.keyboard.press('ArrowUp')
  const sheet = page.getByRole('dialog', { name: 'Pick a Target' })
  await expect(sheet.locator('.wrist').first()).toBeVisible()
  await sheet.locator('.wrist').nth(2).click()
  await expect(sheet).toBeHidden()
  await expect.poll(() => remaining(page)).toBeLessThan(total - 2)
  const left = await remaining(page)

  // A real drag to the right approves; a short drag snaps back.
  const before = await title(page).textContent()
  await swipe(page, 40)
  await expect(title(page)).toHaveText(before)
  await swipe(page, 260)
  await expect.poll(() => remaining(page)).toBe(left - 1)
  await expect(page.locator('.stubs-n')).toHaveText('3')
})

test('deck: shuffle draws a new queue, keeps decisions and undo, works on a phone too (#11)', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/__e2e/login')
  await expect(page.locator('.card.top')).toBeVisible()
  const total = await remaining(page)
  const shuffle = page.getByRole('button', { name: /Shuffle/ })

  // A decision made before the shuffle stays made: the card is not pending, so it never comes back.
  const decided = await title(page).textContent()
  await page.keyboard.press('x')
  await expect(title(page)).not.toHaveText(decided)
  expect(await remaining(page)).toBe(total - 1)
  await shuffle.click()
  await expect(page.locator('.toast')).toHaveText(/Shuffled|Nothing else to show/)
  await expect(shuffle).toBeEnabled()
  expect(await remaining(page)).toBe(total - 1)
  await expect(title(page)).not.toHaveText(decided)
  await page.keyboard.press('s')  // the keyboard shortcut does the same
  await expect(page.locator('.toast')).toBeVisible()
  await expect(shuffle).toBeEnabled()
  await expect(title(page)).not.toHaveText(decided)

  // Undo still reaches back past the shuffle.
  await page.keyboard.press('u')
  await expect(title(page)).toHaveText(decided)
  expect(await remaining(page)).toBe(total)

  // On a phone the button is an icon: named, and big enough to tap.
  await page.setViewportSize({ width: 390, height: 844 })
  const box = await shuffle.boundingBox()
  expect(box.width).toBeGreaterThanOrEqual(44)
  expect(box.height).toBeGreaterThanOrEqual(44)
  await expect(shuffle.locator('span')).toBeHidden()
  await shuffle.click()
  await expect(page.locator('.toast')).toBeVisible()
  expect(await remaining(page)).toBe(total)
})

test('deck: a track without a snippet keeps the sound switch and stays quiet', async ({ page }) => {
  await page.route('**/api/proposals?*', async route => {
    const response = await route.fetch()
    const data = await response.json()
    for (const p of data.proposals) p.has_snippet = false
    await route.fulfill({ response, json: data })
  })
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/__e2e/login')
  await expect(page.locator('.card.top')).toBeVisible()
  await page.keyboard.press(' ')
  await expect(page.locator('.card.top .listen')).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('.card.top .listen.snip')).toHaveCount(0)
  await expect(page.locator('.card.top .card-art iframe')).toHaveCount(0)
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
  const dialog = page.getByRole('dialog', { name: 'Apply on Spotify' })
  await expect(dialog).toContainText('Cloakroom')
  await expect(dialog.locator('.claim')).not.toHaveCount(0)
  await page.screenshot({ path: 'docs/ui/apply-1440.png' })
  await dialog.getByRole('button', { name: 'Apply 3 on Spotify' }).click()
  await expect(dialog).toContainText('Done')
  await expect(dialog.locator('.tally div', { hasText: 'Added' })).toContainText('2')
  await expect(dialog.locator('.tally div', { hasText: 'Already there' })).toContainText('1')
  await dialog.getByRole('button', { name: 'Close' }).click()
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
  const count = page.locator('.lib-meta .total .num')
  const total = Number((await count.textContent()).replace(/\D/g, ''))
  expect(total).toBeGreaterThan(100)
  await expect(page.locator('.trow .bands i').first()).toBeVisible()  // Targets a track wears show their hue

  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('ArrowDown')
  await expect(page.locator('.trow.on')).toHaveCount(1)
  await page.keyboard.press('Enter')
  const detail = page.getByRole('complementary', { name: 'Track detail' })
  await expect(detail.locator('h2')).toBeVisible()
  await expect(detail.locator('.similar button').first()).toBeVisible()
  await page.keyboard.press(' ')  // Space plays the 30 s snippet (D038)
  await expect(detail.locator('.d-listen.snip.playing')).toBeVisible()
  await page.screenshot({ path: 'docs/ui/library-1440.png' })
  await page.keyboard.press(' ')
  await expect(detail.locator('.d-listen.snip.paused')).toBeVisible()
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Escape')
  await expect(detail).toHaveCount(0)

  // F opens the filter sheet; the count updates live and the chips stay on the bar.
  await page.keyboard.press('f')
  const sheet = page.getByRole('dialog', { name: 'Filters' })
  await sheet.getByLabel('Minimum BPM').fill('120')
  await sheet.getByLabel('Maximum BPM').fill('130')
  await sheet.getByRole('button', { name: 'Targets', exact: true }).click()
  await expect(sheet.locator('.cta')).not.toHaveText(`Show ${total} tracks`)
  await sheet.locator('.cta').click()
  await expect(sheet).toBeHidden()
  await expect(page.locator('.fchip')).toHaveCount(2)
  await expect(page.locator('.lib-filter .count')).toHaveText('2')
  const bpms = await page.locator('.trow > span.num:nth-child(2)').allTextContents()
  for (const b of bpms) expect(Number(b)).toBeGreaterThanOrEqual(120)
  await page.locator('.fchip').first().click()
  await expect(page.locator('.fchip')).toHaveCount(1)
  await page.keyboard.press('/')
  await expect(page.getByLabel('Search')).toBeFocused()
})

test('settings: roles, vocabulary and jobs render', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/__e2e/login')
  await page.goto('/#settings')
  await expect(page.getByRole('heading', { name: 'Playlists and roles' })).toBeVisible()
  await page.screenshot({ path: 'docs/ui/settings-1440.png', fullPage: true })
  await page.getByRole('tab', { name: 'Tags' }).click()
  await expect(page.locator('.vocab .chip').first()).toBeVisible()
  await page.getByLabel('Tag name').fill('Liquid DnB')
  await page.getByRole('button', { name: 'Add' }).click()
  await expect(page.locator('.vocab .chip', { hasText: 'liquid-dnb' })).toBeVisible()
  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByRole('tab', { name: 'Playlists' }).click()
  await expect(page.locator('.pls .pl').first()).toBeVisible()
  await page.screenshot({ path: 'docs/ui/settings-390.png' })
  await page.getByRole('tab', { name: 'Jobs' }).click()
  await expect(page.getByRole('heading', { name: 'Background jobs' })).toBeVisible()
  await page.screenshot({ path: 'docs/ui/settings-jobs-390.png' })
})

test('settings subtabs: every category is visible on open, one panel at a time, remembered, keyboard-navigable', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/__e2e/login')
  await page.goto('/#settings')
  const tabs = page.getByRole('tablist', { name: 'Settings sections' })
  for (const name of ['Playlists', 'Deck', 'Tags', 'Jobs', 'Account']) {
    const t = tabs.getByRole('tab', { name })
    await expect(t).toBeVisible()
    await expect(t).toBeInViewport({ ratio: 1 })  // no scrolling needed to discover it
  }
  await expect(tabs.getByRole('tab', { name: 'Playlists' })).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByRole('tabpanel')).toHaveCount(1)
  await tabs.getByRole('tab', { name: 'Account' }).click()
  await expect(page.getByRole('heading', { name: 'Account' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Playlists and roles' })).toHaveCount(0)
  await page.reload()
  await expect(tabs.getByRole('tab', { name: 'Account' })).toHaveAttribute('aria-selected', 'true')  // remembered
  await tabs.getByRole('tab', { name: 'Account' }).focus()
  await page.keyboard.press('ArrowRight')  // wraps to the first tab
  await expect(tabs.getByRole('tab', { name: 'Playlists' })).toBeFocused()
  await expect(page.getByRole('heading', { name: 'Playlists and roles' })).toBeVisible()
  await page.keyboard.press('End')
  await expect(tabs.getByRole('tab', { name: 'Account' })).toHaveAttribute('aria-selected', 'true')
})

test('playlist covers (#10): beside names in Settings, the Target sheet and the Library filters, with a clean fallback', async ({ page }) => {
  await page.route('https://img.example/pl-p-mix*', route => route.abort())  // a cover that fails to load
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/__e2e/login')
  expect((await page.request.post('/api/sync', { headers: CSRF })).ok()).toBeTruthy()
  await page.goto('/#settings')
  await expect(page.locator('.pls .pl').first()).toBeVisible()
  const row = name => page.locator('.pls .pl').filter({ has: page.locator('b', { hasText: new RegExp(`^${name}$`) }) })

  // A playlist with a cover shows it; one Spotify sent without an image, a broken one and Liked Songs show the fallback.
  await expect(row('garage club').locator('.cover img')).toHaveAttribute('src', /img\.example\/pl-.*\.jpg$/)
  await expect(row('x Nico').locator('.cover.empty svg')).toBeVisible()
  await expect(row('Daily Mix 1').locator('.cover.empty svg')).toBeVisible()
  await expect(row('Liked Songs').locator('.cover.empty svg')).toBeVisible()
  // The box is the same size with or without an image: no layout shift, and it never squeezes the name.
  const sizes = await page.locator('.pls .pl .cover').evaluateAll(els => els.map(e => Math.round(e.getBoundingClientRect().width)))
  expect(new Set(sizes)).toEqual(new Set([48]))
  await expect(row('garage club').locator('.cover')).toHaveAttribute('aria-hidden', 'true')  // the name is the label

  // The Target sheet on the deck and the Library's playlist filters carry covers too.
  await page.goto('/#board')
  await page.locator('.card.top').waitFor()
  await page.keyboard.press('ArrowUp')
  await expect(page.locator('.wrist .cover').first()).toBeVisible()
  await page.keyboard.press('Escape')
  await page.goto('/#library')
  await page.locator('.trow').first().waitFor()
  await page.keyboard.press('f')
  await expect(page.getByRole('dialog', { name: 'Filters' }).locator('.fband .cover').first()).toBeVisible()
  errors = errors.filter(e => !/Failed to load resource/.test(e))  // the cover we broke on purpose is the only expected one
})

test('settings on a phone: a role change keeps the card in place, confirms, persists; each playlist links to Spotify', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/__e2e/login')
  expect((await page.request.post('/api/sync', { headers: CSRF })).ok()).toBeTruthy()
  await page.goto('/#settings')
  const card = () => page.locator('.pls .pl').first()
  await expect(card()).toBeVisible()
  await page.getByRole('combobox', { name: 'Sort by' }).selectOption('role')
  const name = await card().locator('.pl-name b').textContent()
  const mine = () => page.locator('.pls .pl').filter({ has: page.locator('b', { hasText: new RegExp(`^${name}$`) }) })
  await expect(mine().locator('.pl-open')).toHaveAttribute('href', /^https:\/\/open\.spotify\.com\/(playlist\/|collection\/tracks)/)
  const next = mine().locator('.pl-role button:not(.on):not([disabled])').first()
  await next.scrollIntoViewIfNeeded()
  const before = (await mine().boundingBox()).y
  const label = await next.textContent()
  await next.click()
  await expect(mine().locator('.pl-role button.on')).toHaveText(label)
  expect(Math.abs((await mine().boundingBox()).y - before)).toBeLessThan(2)  // it did not jump away
  await expect(page.getByText(`${name} is now ${label}`)).toBeVisible()
  await page.reload()
  await expect(mine().locator('.pl-role button.on')).toHaveText(label)       // persisted
})

test('settings: an Inbox switch says in words whether its tracks are moved or copied, and how that compares with the default', async ({ page }) => {
  await page.goto('/__e2e/login')
  expect((await page.request.post('/api/sync', { headers: CSRF })).ok()).toBeTruthy()
  await page.goto('/#settings')
  const row = page.locator('.pls .pl').filter({ has: page.locator('b', { hasText: /^Inbox$/ }) })
  const sw = row.getByRole('switch')
  const word = row.locator('.tg-text')
  await expect(row).toBeVisible()
  const dflt = page.locator('.apply-default .seg')
  try {
    await dflt.getByRole('button', { name: 'Moves' }).click()
    await expect(sw).toBeChecked()
    await expect(word).toContainText('Tracks are moved out on apply')
    await expect(word).toContainText('Same as the default (moved)')
    await row.locator('label.toggle').click()                       // turn it off: now copies
    await expect(sw).not.toBeChecked()
    await expect(word).toContainText('Tracks are copied: they stay here')
    await expect(word).toContainText('Not the default (moved)')
    await dflt.getByRole('button', { name: 'Is copied' }).click()   // the global default follows: all Inboxes copy
    await expect(sw).not.toBeChecked()
    await expect(word).toContainText('Same as the default (copied)')
    await row.locator('label.toggle').click()
    await expect(word).toContainText('Tracks are moved out on apply')
    await expect(word).toContainText('Not the default (copied)')
  } finally {  // the default is shared by the specs that follow: put it back whatever happened, and wait until it has landed
    expect((await page.request.put('/api/preferences/apply', { headers: CSRF, data: { move: true } })).ok()).toBeTruthy()
  }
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
  await expect(page.locator('.thead button.on .arrow')).toHaveAttribute('data-dir', 'desc')
  await expect.poll(async () => {
    const b = (await page.locator('.trow > span.num:nth-child(2)').allTextContents()).map(Number).filter(n => !Number.isNaN(n))
    return b.length > 3 && b.every((v, i) => i === 0 || v <= b[i - 1])
  }).toBe(true)
  await page.keyboard.press('f')
  await page.getByRole('dialog', { name: 'Filters' }).getByRole('button', { name: /^Other playlists/ }).click()
  await page.getByRole('dialog', { name: 'Filters' }).getByRole('button', { name: /^Release Radar/ }).click()
  await page.getByRole('dialog', { name: 'Filters' }).locator('.cta').click()
  await expect(page.locator('.lib-meta .total .num')).not.toHaveText('…')

  // Settings: role filter and vocabulary state filter.
  await page.goto('/#settings')
  const roles = page.locator('section', { has: page.getByRole('heading', { name: 'Playlists and roles' }) })
  await roles.getByRole('button', { name: 'Filters' }).click()
  await roles.getByRole('group', { name: 'Filter by role' }).getByRole('button', { name: 'Target' }).click()
  for (const row of await roles.locator('.pls .pl').all()) {
    await expect(row.getByRole('button', { name: 'Target', pressed: true })).toBeVisible()
  }
  await roles.getByRole('group', { name: 'Filter by role' }).getByRole('button', { name: 'All' }).click()
  await page.getByRole('tab', { name: 'Tags' }).click()
  const vocab = page.locator('section', { has: page.getByRole('heading', { name: 'Tag vocabulary' }) })
  await vocab.getByRole('group', { name: 'Status' }).getByRole('button', { name: 'Off' }).click()
  for (const chip of await vocab.locator('.vocab .chip').all()) await expect(chip).toHaveAttribute('aria-pressed', 'false')
  await vocab.getByRole('group', { name: 'Status' }).getByRole('button', { name: 'All' }).click()

  await page.getByRole('tab', { name: 'Playlists' }).click()
  // Credits read as Spotify words them: the Daily Mix copy is "Made for you · Spotify", the shared playlist names both authors.
  const mixRow = roles.locator('.pl', { hasText: 'Daily Mix 1' })
  const credit = row => row.locator('.origin-select option:checked')
  await expect(credit(mixRow)).toHaveText('Made for Luca · Spotify')
  await expect(mixRow.getByRole('button', { name: 'Inbox', pressed: true })).toBeVisible()
  await expect(credit(roles.locator('.pl', { hasText: 'x Nico' }))).toHaveText('Luca, Mati')
  await roles.getByRole('button', { name: 'Filters' }).click()
  await roles.getByRole('group', { name: 'Authors' }).getByRole('button', { name: 'Several authors' }).click()
  await expect(roles.locator('.pls .pl')).toHaveCount(1)
  await roles.getByRole('group', { name: 'Authors' }).getByRole('button', { name: 'Any authors' }).click()
  await roles.getByLabel('Credit of Daily Mix 1').selectOption('mine')
  await expect(credit(mixRow)).toHaveText('Luca')
  await roles.getByLabel('Credit of Daily Mix 1').selectOption('spotify')
  await expect(credit(mixRow)).toHaveText('Made for Luca · Spotify')
  await page.screenshot({ path: 'docs/ui/settings-origin-1440.png' })
})

test('deck: decisions never wait for a slow server', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/__e2e/login')
  await page.route('**/api/proposals/*', async route => {
    if (route.request().method() === 'PATCH') await new Promise(r => setTimeout(r, 1500))
    await route.continue()
  })
  let saved = 0
  page.on('response', r => { if (r.request().method() === 'PATCH' && r.url().includes('/api/proposals/')) saved++ })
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
  await expect.poll(() => saved, { timeout: 15000 }).toBe(4)  // the ordered writes have drained: 1.5 s each, one after the other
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
  const sheet = page.getByRole('dialog', { name: 'Track detail' })
  await expect(sheet.locator('h2')).toBeVisible()
  await page.waitForTimeout(600)
  await page.screenshot({ path: 'docs/ui/library-detail-390.png' })
  await page.keyboard.press('Escape')
  await expect(sheet).toBeHidden()
  await page.getByRole('button', { name: /^Filters/ }).click()
  await expect(page.getByRole('dialog', { name: 'Filters' })).toBeVisible()
  await page.waitForTimeout(600)
  await page.screenshot({ path: 'docs/ui/library-filters-390.png' })
  await page.keyboard.press('Escape')
  const scroll = await page.evaluate(() => document.documentElement.scrollWidth)
  expect(scroll).toBeLessThanOrEqual(390)
})

test('deck: move or copy per track, on the card and before applying (D042)', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/__e2e/login')
  // The owned "Inbox": Stub may take tracks out of it, so the card offers the switch.
  const select = page.locator('.source select')
  const inbox = await select.locator('option', { hasText: /^Inbox ·/ }).getAttribute('value')
  await select.selectOption(inbox)
  const from = page.locator('.card.top .toggle-from')
  await expect(from).toBeVisible()
  await expect(from).toContainText('Leaves')
  await from.click()
  await expect(from).toContainText('Stays in')
  await expect(from).toHaveAttribute('aria-pressed', 'true')
  await page.keyboard.press('k')
  await expect(from).toContainText('Leaves')
  await page.keyboard.press('k')
  const title = await page.locator('.card.top h1').textContent()
  await page.keyboard.press('ArrowRight')
  await page.locator('.stubs').click()
  const sheet = page.getByRole('dialog', { name: 'Apply on Spotify' })
  await expect(sheet.locator('.claim-items summary').first()).toBeVisible()  // .all() does not wait for the preview to load
  for (const summary of await sheet.locator('.claim-items summary').all()) await summary.click()
  const row = sheet.locator('.claim-items li', { hasText: title.trim() })
  await expect(row.locator('.toggle-from')).toContainText('Stays in')
  await row.locator('.toggle-from').click()
  await expect(row.locator('.toggle-from')).toContainText('Leaves')
})
