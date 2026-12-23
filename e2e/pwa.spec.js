import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { expect, test } from '@playwright/test'

// What the installed app does without a connection (D061): it opens, shows what it had, and carries on after an update.
// Service workers are on here, so requests are not stubbed: the server is the real one with the fake Spotify.
test.describe.configure({ mode: 'serial' })
test.use({ serviceWorkers: 'allow', viewport: { width: 390, height: 844 } })
const CSRF = { 'X-Curator-CSRF': '1' }
const top = page => page.locator('.card.top')
const offline = page => page.getByRole('status').filter({ hasText: 'You’re offline' })
const ready = page => page.evaluate(() => navigator.serviceWorker.ready.then(() => true))
const card = async (page, id) => (await (await page.request.get(`/api/proposals/${id}`)).json()).proposal
const trail = async (page, id) => ((await (await page.request.get('/api/decisions')).json()).decisions.find(d => d.proposal_id === id)?.events || []).map(e => e.status)
const undecide = async page => {  // the specs share one library
  for (const d of (await (await page.request.get('/api/decisions')).json()).decisions) {
    if (['approved', 'rejected'].includes(d.status)) await page.request.patch(`/api/proposals/${d.proposal_id}`, { headers: CSRF, data: { status: 'pending' } })
  }
}
const first = async page => (await (await page.request.get('/api/proposals?status=pending&sort=deck&limit=1')).json()).proposals[0]

async function open(page) {
  await page.goto('/__e2e/login')
  await page.goto('/#board')
  await expect(top(page)).toBeVisible()
  await ready(page)
}

test('set up a synced and analyzed library', async ({ page }) => {
  await page.goto('/__e2e/login')
  expect((await page.request.post('/api/sync', { headers: CSRF })).ok()).toBeTruthy()
  expect((await page.request.post('/__e2e/analyze', { headers: CSRF })).ok()).toBeTruthy()
})

test('one visit is enough to open every section offline, and what needs Spotify says so', async ({ page, context }) => {
  await open(page)
  for (const [hash, content] of [['library', '.trow'], ['settings', '.pls .pl']]) {
    await page.goto(`/#${hash}`)
    await expect(page.locator(content).first()).toBeVisible()
  }
  await context.setOffline(true)
  await page.goto('/#board')
  await page.reload()
  await expect(offline(page)).toContainText('Decisions are kept here')
  await expect(offline(page)).toContainText('Updated')
  await expect(top(page)).toBeVisible()
  await page.locator('.sync').click()
  await expect(page.locator('.toast.error')).toHaveText('Syncing with Spotify needs the connection')
  await page.goto('/#library')
  await expect(page.locator('.trow').first()).toBeVisible()
  await page.locator('.trow').nth(5).click()
  await expect(page.getByText('The details of this track are not on this device')).toBeVisible()
  await page.goto('/#settings')
  await expect(page.locator('.pls .pl').first()).toBeVisible()
  await page.goto('/#doubles')
  await expect(page.getByText('Doubles didn’t load')).toBeVisible()
  await context.setOffline(false)
  await expect(offline(page)).toHaveCount(0)
})

test('decisions survive closing the browser, and reach the server once, without Background Sync and without applying', async ({ playwright, browserName, baseURL }) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'stub-profile-'))
  const launch = async () => {
    const context = await playwright[browserName].launchPersistentContext(dir, { baseURL, serviceWorkers: 'allow', viewport: { width: 390, height: 844 } })
    await context.addInitScript(() => { delete window.SyncManager; delete ServiceWorkerRegistration.prototype.sync })
    return [context, context.pages()[0] || await context.newPage()]
  }
  try {
    let [context, page] = await launch()
    await open(page)
    const spotify = await (await page.request.get('/__e2e/state')).json()
    const one = await first(page)
    const before = await trail(page, one.id)
    await context.setOffline(true)
    await page.locator('.tb.approve').click()
    await expect(offline(page)).toContainText('1 decision waiting')
    await page.locator('.tb.reject').click()
    await expect(offline(page)).toContainText('2 decisions waiting')
    await page.locator('.tb.approve').click()
    await page.keyboard.press('u')  // decided and taken back: nothing left to save
    await expect(offline(page)).toContainText('2 decisions waiting')
    await expect(page.locator('.stubs-n')).toHaveText('1')
    const title = await top(page).locator('h1').textContent()
    await context.close()

    ;[context, page] = await launch()
    await context.setOffline(true)
    await page.goto('/#board')
    await expect(offline(page)).toContainText('2 decisions waiting')
    await expect(top(page).locator('h1')).toHaveText(title)  // the decided cards do not come back
    await expect(page.locator('.stubs-n')).toHaveText('1')
    await page.locator('.stubs').click()
    await expect(page.getByText('Applying needs the connection')).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(page.locator('dialog[open]')).toHaveCount(0)
    await page.getByRole('button', { name: 'Show', exact: true }).click()
    await expect(page.locator('dialog[open] .history-list li')).toHaveCount(2)
    await page.keyboard.press('Escape')

    const applied = []
    page.on('request', r => { if (/\/(apply|runs|sync)/.test(r.url()) && r.method() === 'POST') applied.push(r.url()) })
    await context.setOffline(false)
    await expect(page.locator('.toast')).toContainText('decisions saved')
    await expect(offline(page)).toHaveCount(0)
    expect((await card(page, one.id)).status).toBe('approved')
    expect(await trail(page, one.id)).toEqual(['approved', ...before])
    await page.reload()
    await expect(top(page)).toBeVisible()
    expect(await trail(page, one.id)).toEqual(['approved', ...before])
    expect(applied).toEqual([])
    expect(await (await page.request.get('/__e2e/state')).json()).toEqual(spotify)
    await undecide(page)
    await context.close()
  } finally { fs.rmSync(dir, { recursive: true, force: true }) }
})

test('an update reaches an open app, keeps what waits, and opens offline', async ({ page, context }) => {
  await open(page)
  const entry = () => page.evaluate(() => document.querySelector('script[type="module"]').src)
  const before = await entry()
  const one = await first(page)
  await context.setOffline(true)
  await page.locator('.tb.approve').click()
  await expect(offline(page)).toContainText('1 decision waiting')
  // The server is down for the decision alone, so that it still waits when the new version arrives.
  await page.evaluate(() => { const real = window.fetch; window.fetch = (url, o) => (o?.method === 'PATCH' ? Promise.reject(new TypeError('down')) : real(url, o)) })
  await page.request.post('/__e2e/release', { headers: CSRF })
  await context.setOffline(false)
  await page.evaluate(() => navigator.serviceWorker.getRegistration().then(r => r.update()))
  const reload = page.getByRole('button', { name: 'Reload' })
  await expect(reload).toBeVisible({ timeout: 15000 })
  expect((await card(page, one.id)).status).toBe('pending')
  await reload.click()
  await expect.poll(entry).not.toBe(before)
  await expect.poll(async () => (await card(page, one.id)).status).toBe('approved')
  await context.setOffline(true)
  await page.reload()
  await expect(top(page)).toBeVisible()
  expect(await entry()).not.toBe(before)
  await undecide(page)
})

test('no answer and no audio is in the caches, and logging out empties the device', async ({ page }) => {
  await open(page)
  await page.evaluate(() => fetch('/api/tracks/any/snippet').catch(() => {}))
  const cached = await page.evaluate(async () => (await Promise.all((await caches.keys()).map(async k => (await (await caches.open(k)).keys()).map(r => new URL(r.url).pathname)))).flat())
  expect(cached).toContain('/')
  expect(cached.filter(p => /^\/(api|auth|mcp)/.test(p))).toEqual([])
  const kept = () => page.evaluate(() => new Promise(done => {
    const req = indexedDB.open('stub')
    req.onsuccess = () => { const all = req.result.transaction('answers').objectStore('answers').getAllKeys(); all.onsuccess = () => { req.result.close(); done(all.result) } }
  }))
  await expect.poll(async () => (await kept()).length).toBeGreaterThan(3)
  expect((await kept()).filter(k => /snippet|feedback|auth|decisions/.test(k))).toEqual([])
  await page.goto('/#settings')
  await page.getByRole('tab', { name: 'Account' }).click()
  await page.getByRole('button', { name: /log out/i }).click()
  await expect(page.locator('.tabs')).toHaveCount(0)
  expect(await kept()).toEqual([])
})
