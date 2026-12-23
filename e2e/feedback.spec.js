import { expect, test } from '@playwright/test'

// Feedback on a track (#17, D052): given and taken back in the Library, explained there, listed and switched off in Settings.
const CSRF = { 'X-Curator-CSRF': '1' }

for (const width of [390, 1280]) {
  test(`feedback changes the fit, says so, and can be taken back at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 })
    await page.route('https://img.example/**', route => route.fulfill({ status: 204 }))
    await page.goto('/__e2e/login')
    expect((await page.request.post('/api/sync', { headers: CSRF })).ok()).toBeTruthy()
    expect((await page.request.post('/__e2e/analyze', { headers: CSRF })).ok()).toBeTruthy()
    await page.goto('/#library')
    await page.locator('.trow').first().click()
    const box = page.getByRole('region', { name: 'Your feedback' })

    const like = box.getByRole('button', { name: 'Like', exact: true })
    await expect(like).toHaveAttribute('aria-pressed', 'false')
    await like.click()
    await expect(like).toHaveAttribute('aria-pressed', 'true')
    await like.click()
    await expect(like).toHaveAttribute('aria-pressed', 'false')

    await box.getByText('Where does it fit?').click()
    const best = box.locator('.fits li').first()
    const name = await best.locator('b').textContent()
    await best.getByRole('button', { name: 'Doesn’t fit' }).click()
    const refused = box.locator('.fits li', { has: page.getByRole('group', { name: `Does it fit ${name}?` }) })
    await expect(refused).toContainText('You said it does not fit here')
    await expect(refused).toContainText('Without your feedback: number 1')
    await expect(box.locator('.fits li b').first()).not.toHaveText(name)
    await refused.getByRole('button', { name: 'Tempo' }).click()
    await expect(refused.getByRole('button', { name: 'Tempo' })).toHaveAttribute('aria-pressed', 'true')
    expect(await box.evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0)
    if (process.env.SHOTS) { await refused.scrollIntoViewIfNeeded(); await page.screenshot({ path: `${process.env.SHOTS}/fb-${width}.png` }) }

    await page.goto('/#settings')
    await page.reload()
    await page.getByRole('tab', { name: 'Deck' }).click()
    const panel = page.getByRole('region', { name: 'Your feedback' })
    await expect(panel.locator('.log').first()).toContainText(name)
    await panel.getByText('History').click()
    await expect(panel).toContainText('Took back liking')
    await panel.getByText('Use it to rank the Targets').click()
    await expect(panel.getByRole('checkbox')).not.toBeChecked()
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/fbs-${width}.png` })
    await expect.poll(async () => (await (await page.request.get('/api/feedback')).json()).use).toBe(false)

    // Leave the shared server as it was.
    await page.request.put('/api/feedback/use', { headers: CSRF, data: { use: true } })
    for (const e of (await (await page.request.get('/api/feedback')).json()).recent.filter(e => e.value)) {
      await page.request.post(`/api/tracks/${e.track_id}/feedback`, { headers: CSRF, data: { kind: e.kind, subject: e.subject, playlist_id: e.playlist_id, value: null } })
    }
  })
}

for (const width of [390, 1280]) {
  test(`a rejection can say why, and says nothing unless asked, at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 })
    await page.route('https://img.example/**', route => route.fulfill({ status: 204 }))
    await page.route('**/api/tracks/*/snippet', route => route.fulfill({ status: 204 }))
    await page.goto('/__e2e/login')
    expect((await page.request.post('/api/sync', { headers: CSRF })).ok()).toBeTruthy()
    expect((await page.request.post('/__e2e/analyze', { headers: CSRF })).ok()).toBeTruthy()
    await page.goto('/#board')
    await page.reload()
    const events = async () => (await (await page.request.get('/api/feedback/export')).json()).events
    const before = (await events()).length
    await page.locator('.tb.reject').click()
    const slip = page.locator('.slip')
    await expect(slip).toBeVisible()
    expect((await events()).length).toBe(before)
    await slip.getByRole('button', { name: 'Why?' }).click()
    const tempo = slip.getByRole('button', { name: 'Tempo' })
    await tempo.click()
    await expect(tempo).toHaveAttribute('aria-pressed', 'true')
    const [last] = await events()
    expect([last.kind, last.subject, last.value, last.origin]).toEqual(['reason', 'tempo', 'against', 'deck'])
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/why-${width}.png` })
    await tempo.click()
    await expect(tempo).toHaveAttribute('aria-pressed', 'false')
    await page.keyboard.press('u')
    await expect(slip).toBeHidden()
  })
}
