import { defineConfig } from 'vite'

export default defineConfig({
  server: {
    allowedHosts: ['lucas-macbook-air.tail234659.ts.net'],
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
})
