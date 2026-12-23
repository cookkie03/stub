// Walks the prototype and saves the main steps next to it: node docs/ui/prototypes/doubles/shots.mjs
import { chromium } from '@playwright/test'
import { fileURLToPath } from 'node:url'

const here = new URL('.', import.meta.url)
const page_ = new URL('index.html', here).href
const out = name => fileURLToPath(new URL(`shots/${name}.png`, here))
const browser = await chromium.launch()
const problems = []

for (const [size, viewport, touch] of [['390', { width: 390, height: 844 }, true], ['1440', { width: 1440, height: 900 }, false]]) {
  const page = await (await browser.newContext({ viewport, hasTouch: touch, isMobile: touch, deviceScaleFactor: touch ? 2 : 1 })).newPage()
  page.on('pageerror', e => problems.push(`${size}: ${e.message}`))
  const shot = async name => {
    await page.waitForTimeout(450)
    const over = await page.evaluate(() => Math.max(document.documentElement.scrollWidth - innerWidth, ...[...document.querySelectorAll('.pane, .review, .sheet-body')].map(e => e.scrollWidth - e.clientWidth)))
    if (over > 0) problems.push(`${size} ${name}: ${over}px wider than the screen`)
    const small = await page.evaluate(() => [...document.querySelectorAll('button:not(:disabled)')].filter(b => { const r = b.getBoundingClientRect(); return r.width && r.height < 38 }).map(b => b.textContent.trim()))
    if (small.length) problems.push(`${size} ${name}: small buttons ${small}`)
    await page.screenshot({ path: out(`${name}-${size}`) })
  }
  const tap = name => page.getByRole('button', { name }).first().click()
  await page.goto(page_)
  await page.evaluate(() => document.fonts.ready)
  await shot('1-sets')
  await tap(/Looking in/); await shot('2-where-to-look')
  await page.getByRole('group', { name: 'Low tide' }).getByRole('button', { name: 'Protect' }).click()
  await page.getByRole('group', { name: 'Low tide' }).getByRole('button', { name: 'Can change' }).click()
  await tap(/^Show \d+/)
  await page.locator('.set').first().click()
  await page.locator('[data-copy="0.1"] .t-stub').click(); await shot('3-tracks')
  await page.locator('.rule .choice', { hasText: 'Night bus' }).click(); await page.waitForTimeout(5400); await shot('4-one-rule')
  await page.locator('.double[data-r="2"]').scrollIntoViewIfNeeded(); await page.locator('.double[data-r="2"] .listen').first().click(); await page.locator('.double[data-r="2"]').evaluate(e => e.scrollIntoView({ block: 'center' })); await shot('4b-looks-alike')
  if (touch) await tap('All doubles')
  await tap('Inside one playlist')
  await page.locator('.set').first().click()
  await page.locator('.double .t-stub').nth(1).click(); await shot('5-inside-one-playlist')
  await tap('Review'); await page.locator('.claim summary').first().click(); await shot('6-review')
  await page.getByRole('button', { name: /^Remove \d+/ }).click()
  await page.getByRole('heading', { name: /removed$/ }).waitFor(); await shot('7-report')
  await page.getByRole('button', { name: /^Put the/ }).click()
  await page.getByRole('heading', { name: 'Copies are back' }).waitFor()
}
await browser.close()
console.log(problems.length ? problems.join('\n') : 'No page errors, overflow or small buttons')
process.exit(problems.length ? 1 : 0)
