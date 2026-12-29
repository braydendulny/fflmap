import { defineConfig } from 'vite'
import { fileURLToPath } from 'node:url'

const p = (f) => fileURLToPath(new URL(f, import.meta.url))
export default defineConfig({
  root: 'web', base: './',
  build: { outDir: '../dist', emptyOutDir: true, target: 'es2022', chunkSizeWarningLimit: 1500, rolldownOptions: { input: [p('./web/index.html'), p('./web/admin.html')] } },
  test: { root: '.', include: ['tests/*.test.js'] },
})
