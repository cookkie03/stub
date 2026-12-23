import { createHash } from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The service worker precaches exactly the files of its build, under a name that changes with their content (D061).
function serviceWorker() {
  let out
  return {
    name: 'stub-service-worker',
    apply: 'build',
    configResolved(config) { out = path.resolve(config.root, config.build.outDir) },
    closeBundle() {
      const files = fs.readdirSync(out, { recursive: true, withFileTypes: true }).filter(f => f.isFile() && f.name !== 'sw.js')
        .map(f => path.join(f.parentPath, f.name)).sort()
      const source = fs.readFileSync('src/offline/sw.js', 'utf8')
      const hash = createHash('sha256').update(source)
      for (const file of files) hash.update(file.slice(out.length)).update(fs.readFileSync(file))
      const urls = files.map(f => f.slice(out.length).split(path.sep).join('/')).map(u => (u === '/index.html' ? '/' : u))
      fs.writeFileSync(path.join(out, 'sw.js'), source.replace('__VERSION__', hash.digest('hex').slice(0, 12)).replace('__FILES__', JSON.stringify(urls)))
    },
  }
}

export default defineConfig({
  plugins: [react(), serviceWorker()],
  server: {
    host: '127.0.0.1',
    proxy: { '/api': 'http://127.0.0.1:8000', '/auth': 'http://127.0.0.1:8000' },
  },
})
