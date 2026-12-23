// Walks the prototype and saves the main steps next to it: node docs/ui/prototypes/sets/shots.mjs
import { chromium } from '@playwright/test'
import { fileURLToPath } from 'node:url'

const here = new URL('.', import.meta.url)
const browser = await chromium.launch()
const problems = []

for (const [size, viewport, touch] of [['390', { width: 390, height: 844 }, true], ['1440', { width: 1440, height: 900 }, false], ['320', { width: 320, height: 640 }, true]]) {
  const page = await (await browser.newContext({ viewport, hasTouch: touch, isMobile: touch, deviceScaleFactor: size === '390' ? 2 : 1 })).newPage()
  page.on('pageerror', e => problems.push(`${size}: ${e.message}`))
  const shot = async name => {
    await page.waitForTimeout(450)
    const over = await page.evaluate(() => Math.max(document.documentElement.scrollWidth - innerWidth, ...[...document.querySelectorAll('.topbar, .pane, .review, .sheet-body, .dock')].map(e => e.scrollWidth - e.clientWidth)))
    if (over > 0) problems.push(`${size} ${name}: ${over}px wider than the screen`)
    const small = await page.evaluate(() => [...document.querySelectorAll('button:not(:disabled), a')].filter(b => { const r = b.getBoundingClientRect(); return r.width && r.height < 38 }).map(b => b.textContent.trim()))
    if (small.length) problems.push(`${size} ${name}: small buttons ${small}`)
    if (size !== '320') await page.screenshot({ path: fileURLToPath(new URL(`shots/${name}-${size}.png`, here)) })
  }
  const tap = name => page.getByRole('button', { name }).first().click()
  const ids = () => page.locator('.tk').evaluateAll(l => l.map(e => e.dataset.t))
  await page.goto(new URL('index.html', here).href)
  await page.evaluate(() => document.fonts.ready)
  await shot('1-brief')
  await tap(/^Limits/); await shot('2-limits'); await tap('Done')
  await tap('Build the set'); await shot('3-set')
  const gap = page.locator('.gap').first()
  if (await gap.count()) { await gap.evaluate(e => e.scrollIntoView({ block: 'center' })); await shot('4-rough-join'); await gap.click(); await shot('5-fix-a-join'); await page.locator('.cand').first().click() }
  else problems.push(`${size}: no rough join to show`)
  await page.locator('.tk .open').nth(3).click(); await shot('6-track'); await tap(/^Pin at 4/); await page.locator('.sheet-handle').click()
  const before = await ids(); await page.locator('.grip').nth(6).focus(); await page.keyboard.press('ArrowUp')
  if ((await ids())[5] !== before[6]) problems.push(`${size}: the arrow key did not move the track`)
  const held = await page.locator('.tk.pinned').evaluateAll(l => l.map(e => `${e.dataset.t}@${[...document.querySelectorAll('.tk')].indexOf(e)}`))
  await tap('Rebuild the rest')
  const after = await ids()
  for (const h of held) { const [t, i] = h.split('@'); if (after[i] !== t) problems.push(`${size}: pinned ${h} moved`) }
  await page.locator('.shelf').evaluate(e => { e.scrollTop = 0 }); await page.waitForTimeout(5200); await shot('7-rebuilt')
  await tap('Compare versions'); await shot('8-compare'); await page.locator('.sheet-handle').click()
  await tap('Create…'); await shot('9-create'); await tap('Create it on Spotify'); await shot('10-report')
  await tap('Rate the joins'); await shot('11-rate'); await page.locator('.sheet-handle').click()
  await tap('Start another set'); await page.getByRole('button', { name: /Sunday kitchen/ }).click(); await shot('12-changed-on-spotify')
}
await browser.close()
console.log(problems.length ? problems.join('\n') : 'No page errors, overflow, small buttons or moved pins')
process.exit(problems.length ? 1 : 0)
