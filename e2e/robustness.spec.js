import { expect, test } from '@playwright/test'

// Fixes from docs/ui/REVIEW-2026-12.md, F01 to F06. Every decision made here is undone at the end of its test.
test.describe.configure({ mode: 'serial' })
const CSRF = { 'X-Curator-CSRF': '1' }
const top = page => page.locator('.card.top')
const pending = async page => (await (await page.request.get('/api/proposals?limit=1&status=pending')).json()).total
const down = route => route.fulfill({ status: 500, json: { detail: 'database is locked' } })

test.beforeEach(async ({ page }) => {
  await page.route('https://img.example/**', route => route.fulfill({ status: 204 }))
  await page.route('**/api/tracks/*/snippet', route => route.fulfill({ status: 204 }))
  await page.goto('/__e2e/login')
})
test.afterEach(async ({ page }) => { await page.unrouteAll({ behavior: 'ignoreErrors' }) })

test('set up a synced and analyzed library', async ({ page }) => {
  expect((await page.request.post('/api/sync', { headers: CSRF })).ok()).toBeTruthy()
  expect((await page.request.post('/__e2e/analyze', { headers: CSRF })).ok()).toBeTruthy()
})

test('F01: Enter and Space press the button the keyboard is on, and only that one', async ({ page }) => {
  await page.goto('/#board')
  await expect(top(page)).toBeVisible()
  const total = await pending(page)
  const statuses = []
  page.on('request', r => { if (r.method() === 'PATCH') statuses.push(r.postDataJSON().status) })

  await page.keyboard.press('Tab')  // the focus is now a keyboard one
  const name = await top(page).locator('h1').textContent()
  await page.locator('.tb.small').last().focus()  // Move to the end
  await page.keyboard.press('Enter')
  await expect(top(page).locator('h1')).not.toHaveText(name)
  expect(statuses).toEqual([])
  await page.keyboard.press('u')

  for (const key of ['Enter', 'Space']) {
    statuses.length = 0
    await page.locator('.tb.reject').focus()
    await page.keyboard.press(key)
    await expect.poll(() => statuses).toEqual(['rejected'])
    await page.keyboard.press('u')
    await expect.poll(() => pending(page)).toBe(total)
  }

  statuses.length = 0
  await page.getByRole('link', { name: 'Library' }).focus()
  await page.keyboard.press('Enter')
  await expect(page.locator('.library')).toBeVisible()
  expect(statuses).toEqual([])
})

test('F01: after a click the shortcuts still answer: Space is the sound, not the button again', async ({ page }) => {
  await page.goto('/#board')
  await expect(top(page)).toBeVisible()
  const total = await pending(page)
  await page.locator('.tb.approve').click()
  await expect.poll(() => pending(page)).toBe(total - 1)
  await page.keyboard.press('Space')
  await expect(top(page).locator('.listen')).toHaveAttribute('aria-pressed', 'true')
  await page.keyboard.press('Space')
  expect(await pending(page)).toBe(total - 1)
  await page.keyboard.press('u')
  await expect.poll(() => pending(page)).toBe(total)
})

test('F01: in the Library Enter opens what has the focus: the filters, or the row', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/#library')
  await expect(page.locator('.trow').first()).toBeVisible()
  await page.keyboard.press('Tab')
  await page.getByRole('button', { name: /^Filters/ }).focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog', { name: 'Filters' })).toBeVisible()
  await expect(page.locator('.detail h2', { hasNotText: 'Sort and filter' })).toHaveCount(0)
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog', { name: 'Filters' })).toBeHidden()
  await expect(page.getByRole('button', { name: /^Filters/ })).toBeFocused()

  await expect(page.locator('.trow[tabindex="0"]')).toHaveCount(1)
  await page.locator('.trow[tabindex="0"]').focus()
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('ArrowDown')
  await expect(page.locator('.trow[data-i="2"]')).toBeFocused()
  const name = await page.locator('.trow[data-i="2"] b').textContent()
  await page.keyboard.press('Enter')
  await expect(page.locator('.detail h2')).toHaveText(name)
})

for (const [width, height] of [[320, 568], [375, 667], [390, 844], [568, 320], [667, 375], [844, 390], [1024, 768]]) {
  test(`F02: the whole card fits at ${width}x${height}, also after a rejection`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await page.goto('/#board')
    await expect(top(page).locator('.alts')).toBeVisible()
    const cut = () => page.evaluate(() => {
      const card = document.querySelector('.card.top').getBoundingClientRect(), out = []
      const inside = (sel, box, e = document.querySelector(sel)) => {
        const r = e.getBoundingClientRect()
        if (r.top < box.top - 1 || r.bottom > box.bottom + 1 || r.left < box.left - 1 || r.right > box.right + 1 || !r.height) out.push(`${sel} [${r.top}..${r.bottom}] of [${box.top}..${box.bottom}]`)
      }
      for (const s of ['.listen', '.band', 'h1', '.artist', '.specs', '.alts']) inside(`.card.top ${s}`, card)
      const screen = { top: 0, left: 0, right: innerWidth, bottom: innerHeight }
      document.querySelectorAll('.thumbs .tb, .slip button').forEach(e => inside(e.className, screen, e))
      if (document.querySelector('.card.top .toggle-from')?.getBoundingClientRect().width < 60) out.push('the Inbox switch collapsed')
      const hit = (a, b) => a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1
      const all = ['.deck-bar', '.slip', '.thumbs .tb', '.card.top h1', '.card.top .artist', '.card.top .toggle-from', '.card.top .alts .alt'].flatMap(s => [...document.querySelectorAll(s)]).map(e => [e.className, e.getBoundingClientRect()])
      all.forEach(([n, a], i) => all.slice(i + 1).forEach(([m, b]) => { if (hit(a, b)) out.push(`${n} overlaps ${m}`) }))
      const thumbs = document.querySelector('.tb.approve').getBoundingClientRect()
      if (card.bottom > thumbs.top + 1 && card.right > thumbs.left + 1) out.push('the card covers the buttons')
      return out
    })
    await expect.poll(cut).toEqual([])
    const approveAt = await page.locator('.tb.approve').boundingBox()
    const total = await pending(page)
    await page.locator('.tb.reject').click()
    await expect(page.locator('.slip')).toBeVisible()
    await expect(page.locator('.card.leaving')).toHaveCount(0)
    await expect.poll(cut).toEqual([])
    expect(await page.locator('.tb.approve').boundingBox()).toEqual(approveAt)  // the thumb does not have to look for it
    await expect.poll(() => pending(page)).toBeLessThan(total)
    await page.keyboard.press('u')
    await expect.poll(() => pending(page)).toBe(total)
  })
}

test('F03: offline, the banner is readable and a decision waits for the connection', async ({ page, context }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/#board')
  await expect(top(page)).toBeVisible()
  const name = await top(page).locator('h1').textContent()
  await context.setOffline(true)
  const banner = page.getByRole('status').filter({ hasText: 'You’re offline' })
  await expect(banner).toContainText('Decisions are kept here')
  const box = await banner.boundingBox()
  expect(box.y + box.height).toBeLessThanOrEqual((await page.locator('.deck-bar').boundingBox()).y)
  await page.locator('.tb.approve').click()
  await expect(banner).toContainText('1 decision waiting')
  // On a small phone, with the slip of a rejection below, the banner still leaves room for the whole card.
  await page.setViewportSize({ width: 375, height: 667 })
  await page.locator('.tb.reject').click()
  await expect(page.locator('.slip')).toBeVisible()
  await expect(page.locator('.card.leaving')).toHaveCount(0)
  const bottom = async at => { const b = await page.locator(at).boundingBox(); return b.y + b.height }
  expect(await bottom('.card.top .alts')).toBeLessThanOrEqual(await bottom('.card.top') + 1)
  await page.keyboard.press('u')
  await context.setOffline(false)
  await expect(banner).toHaveCount(0)
  await expect(page.locator('.toast')).toHaveText('Back online: 1 decision saved')
  const total = await pending(page)
  await page.keyboard.press('u')
  await expect(top(page).locator('h1')).toHaveText(name)
  await expect.poll(() => pending(page)).toBe(total + 1)
})

test('F04: a failed first load says so and can be tried again', async ({ page }) => {
  const cases = [
    ['/#board', '**/api/proposals?*', 'Couldn’t load the deck', '.card.top'],
    ['/#settings', '**/api/playlists', 'Couldn’t load the playlists', '.pls .pl', 'Playlists'],
    ['/#settings', '**/api/preferences', 'Couldn’t load the Deck settings', '.deck-prefs', 'Deck'],
    ['/#settings', '**/api/vocabulary', 'Couldn’t load the tags', '.vocab .chip', 'Tags'],
    ['/#settings', '**/api/jobs', 'Couldn’t load the jobs', '.jobs .job', 'Jobs'],
  ]
  for (const [url, api, message, content, tab] of cases) {
    await page.route(api, down)
    await page.goto('about:blank')
    await page.goto(url)
    if (tab) await page.getByRole('tab', { name: tab }).click()
    const alert = page.getByRole('alert').filter({ hasText: message })
    await expect(alert).toBeVisible()
    await expect(page.locator('main .skeleton')).toHaveCount(0)
    await page.unroute(api)
    await alert.getByRole('button', { name: 'Try again' }).click()
    await expect(page.locator(content).first()).toBeVisible()
    await expect(alert).toHaveCount(0)
  }
})

test('F06: beside the detail the titles stay readable at 1024 px', async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 768 })
  await page.goto('/#library')
  await page.locator('.trow').first().click()
  await expect(page.locator('.detail h2')).toBeVisible()
  expect((await page.locator('.trow .cell-track').first().boundingBox()).width).toBeGreaterThan(380)
  await expect(page.locator('.thead > :visible')).toHaveCount(3)
})
