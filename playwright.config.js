import fs from 'node:fs'
import { defineConfig, devices } from '@playwright/test'

const python = process.env.PYTHON || (fs.existsSync('.venv/bin/python') ? '.venv/bin/python' : 'python')
// Parallel checkouts each need their own server: E2E_PORT=8771 npm run test:e2e
const port = Number(process.env.E2E_PORT || 8765)

export default defineConfig({
  testDir: './e2e',
  workers: 1,  // every spec shares one server and one library: specs must not run side by side
  timeout: 30_000,
  // Service workers would take requests away from page.route stubs; the PWA test opts back in.
  use: { baseURL: `http://127.0.0.1:${port}`, trace: 'retain-on-failure', serviceWorkers: 'block' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: `${python} backend/scripts/e2e_server.py ${port}`,
    url: `http://127.0.0.1:${port}/api/health`,
    reuseExistingServer: false,
    timeout: 30_000,
  },
})
