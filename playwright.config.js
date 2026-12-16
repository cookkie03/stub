import fs from 'node:fs'
import { defineConfig, devices } from '@playwright/test'

const python = process.env.PYTHON || (fs.existsSync('.venv/bin/python') ? '.venv/bin/python' : 'python')

export default defineConfig({
  testDir: './e2e',
  workers: 1,  // every spec shares one server and one library: specs must not run side by side
  timeout: 30_000,
  // Service workers would take requests away from page.route stubs; the PWA test opts back in.
  use: { baseURL: 'http://127.0.0.1:8765', trace: 'retain-on-failure', serviceWorkers: 'block' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: `${python} backend/scripts/e2e_server.py 8765`,
    url: 'http://127.0.0.1:8765/api/health',
    reuseExistingServer: false,
    timeout: 30_000,
  },
})
