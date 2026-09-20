import { defineConfig } from 'vitest/config'
import vue from '@vitejs/plugin-vue'
export default defineConfig({
  plugins: [vue()],
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8765',
      '/engine': 'http://127.0.0.1:8765',
      '/shared': 'http://127.0.0.1:8765',
    },
  },
  build: { target: 'es2022', sourcemap: false },
  test: { environment: 'jsdom', include: ['tests/frontend/**/*.test.ts'] },
})
