import { expect, test } from '@playwright/test'

// Desktop layout guard (#5): no page or block may need sideways scrolling, even with very long names.
// Truncation with an ellipsis is intentional and not flagged; blocks that grow past their column are.
const CSRF = { 'X-Curator-CSRF': '1' }
const SIZES = [[1024, 768], [1280, 800], [1920, 1080]]
const LONG = 'Extraordinarily long name with many words and a-very-long-unbroken-token-' + 'x'.repeat(40)
const KEYS = new Set(['name', 'title', 'artist', 'artists', 'album', 'tag_name', 'owner_name', 'prompt', 'playlist_name', 'error', 'detail'])
const stretch = v => Array.isArray(v) ? v.map(stretch) : v && typeof v === 'object'
  ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, typeof x === 'string' && KEYS.has(k) ? `${x} ${LONG}` : stretch(x)])) : v

const probe = () => {
  const W = document.documentElement.clientWidth, out = []
  const one = e => e.tagName.toLowerCase() + (typeof e.className === 'string' && e.className ? '.' + e.className.trim().split(/\s+/).slice(0, 3).join('.') : '')
  const desc = e => `${e.parentElement?.parentElement ? one(e.parentElement.parentElement) + ' > ' : ''}${e.parentElement ? one(e.parentElement) + ' > ' : ''}${one(e)}`
  // text truncated by an ancestor (overflow hidden + ellipsis) is intentional, not a block cut off
  const clipped = e => { for (let a = e.parentElement; a && a !== document.body; a = a.parentElement) if (getComputedStyle(a).overflowX !== 'visible' && a.getBoundingClientRect().right <= W + 1) return true; return false }
  if (document.documentElement.scrollWidth > W) out.push(`page scrolls sideways: ${document.documentElement.scrollWidth} > ${W}`)
  for (const e of document.querySelectorAll('body *')) {
    const cs = getComputedStyle(e), r = e.getBoundingClientRect()
    if (cs.display === 'none' || cs.visibility === 'hidden' || !r.width || !r.height || e.closest('[aria-hidden="true"]')) continue
    if (cs.position !== 'fixed' && (r.right > W + 1 || r.left < -1) && !clipped(e)) out.push(`${desc(e)} sticks out [${Math.round(r.left)}..${Math.round(r.right)}] of ${W}`)
    if (['auto', 'scroll'].includes(cs.overflowX) && e.scrollWidth > e.clientWidth + 1 && e.clientWidth > 0) out.push(`${desc(e)} scrolls sideways: ${e.scrollWidth} > ${e.clientWidth}`)
  }
  return [...new Set(out)].slice(0, 10)
}

test('desktop: no sideways scrolling or blocks cut off on any page, with very long names', async ({ page }) => {
  test.setTimeout(120_000)
  await page.route('**/api/**', async route => {
    const res = await route.fetch()
    if (!(res.headers()['content-type'] || '').includes('json')) return route.fulfill({ response: res })
    await route.fulfill({ response: res, body: JSON.stringify(stretch(await res.json())) })
  })
  await page.goto('/__e2e/login')
  expect((await page.request.post('/api/sync', { headers: CSRF })).ok()).toBeTruthy()
  for (const [w, h] of SIZES) {
    await page.setViewportSize({ width: w, height: h })
    const views = [
      ['deck', async () => { await page.goto('/#board'); await page.reload(); await page.locator('.card').first().waitFor() }],
      ['library', async () => { await page.goto('/#library'); await page.reload(); await page.locator('.trow').first().waitFor() }],
      ['library detail', async () => { await page.locator('.trow').first().click(); await page.locator('.detail').waitFor() }],
      ['library filters', async () => { await page.goto('/#library'); await page.reload(); await page.locator('.trow').first().waitFor(); await page.keyboard.press('f'); await page.getByRole('dialog', { name: 'Filters' }).waitFor() }],
      ['doubles', async () => { await page.goto('/#doubles'); await page.reload(); await page.locator('.doubles .lede, .doubles .none').first().waitFor() }],
      ['sets', async () => { await page.goto('/#sets'); await page.reload(); await page.locator('.sets .shapes').waitFor() }],
      ...['Playlists', 'Tags', 'Jobs', 'Account'].map(t => [`settings ${t}`, async () => { await page.goto('/#settings'); await page.reload(); await page.getByRole('tab', { name: t }).click() }]),
    ]
    for (const [label, open] of views) {
      await open()
      await page.waitForTimeout(300)
      expect(await page.evaluate(probe), `${w}x${h} ${label}`).toEqual([])
      await page.keyboard.press('Escape')
    }
  }
})

// The Deck toolbar (source menu, Shuffle, stubs counter) must never overlap, whatever an Inbox is called.
test('deck toolbar: source menu, Shuffle and counter stay inside the bar and apart', async ({ page }) => {
  await page.route('**/api/playlists', async route => {
    const res = await route.fetch()
    const data = await res.json()
    data.playlists.forEach(p => { if (p.role === 'intake') p.name = `${p.name} ${LONG}` })
    await route.fulfill({ response: res, json: data })
  })
  await page.goto('/__e2e/login')
  expect((await page.request.post('/api/sync', { headers: CSRF })).ok()).toBeTruthy()
  for (const [w, h] of [[390, 844], ...SIZES]) {
    await page.setViewportSize({ width: w, height: h })
    await page.goto('/#board'); await page.reload(); await page.locator('.deck-bar .shuffle').waitFor()
    const boxes = await page.evaluate(() => ['.deck-bar', '.source select', '.history-open', '.shuffle', '.stubs'].map(s => {
      const r = document.querySelector(`.deck-bar ${s}`)?.getBoundingClientRect() ?? document.querySelector(s).getBoundingClientRect()
      return [s, r.left, r.right]
    }))
    const [[, barL, barR], ...kids] = boxes
    for (const [s, l, r] of kids) expect(l >= barL - 1 && r <= barR + 1, `${w}px: ${s} [${l}..${r}] inside the bar [${barL}..${barR}]`).toBeTruthy()
    for (let i = 1; i < kids.length; i++) expect(kids[i - 1][2] <= kids[i][1] + 1, `${w}px: ${kids[i - 1][0]} overlaps ${kids[i][0]}`).toBeTruthy()
  }
})
