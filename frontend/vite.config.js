import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// В разработке запросы к /api проксируются на backend, как это делает nginx в продакшене:
// один origin, без CORS и cross-site cookie. Адрес backend: DEV_API_URL (по умолчанию localhost:8000).
export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': '/src'
    }
  },
  server: {
    proxy: {
      '/api': {
        target: process.env.DEV_API_URL || 'http://localhost:8000',
        changeOrigin: true,
        rewrite: path => path.replace(/^\/api/, '')
      }
    }
  }
})
