import { devices } from '@playwright/test'
import base from '../playwright.config.js'

// The offline specs in Safari's engine, by hand: npx playwright install webkit, then
// npx playwright test pwa outbox --config e2e/webkit.config.js
export default { ...base, testDir: '.', projects: [{ name: 'webkit', use: { ...devices['iPhone 14'] } }],
  webServer: { ...base.webServer, cwd: '..' } }
