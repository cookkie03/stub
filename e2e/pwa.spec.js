import { expect, test } from '@playwright/test'

test.use({ serviceWorkers: 'allow' })

test('pwa: the app shell opens offline and says so', async ({ page, context }) => {
  await page.goto('/')
  await expect(page.locator('#root')).not.toBeEmpty()
  await page.evaluate(() => navigator.serviceWorker.ready.then(() => true))
  await page.reload()  // the worker now controls the page and has cached the shell
  await context.setOffline(true)
  await page.reload()
  await expect(page.locator('.brand')).toContainText('Stub')
  await expect(page.getByRole('status').filter({ hasText: 'You’re offline' })).toBeVisible()
  await context.setOffline(false)
})
