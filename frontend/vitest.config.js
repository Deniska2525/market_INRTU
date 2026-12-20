import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vitest/config'
import vue from '@vitejs/plugin-vue'

// Отдельный конфиг, чтобы тесты не зависели от прокси разработки из vite.config.js.
export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) }
  },
  test: {
    environment: 'jsdom',
    globals: false,
    setupFiles: ['./tests/setup.js'],
    include: ['src/**/*.test.js', 'tests/**/*.test.js'],
    restoreMocks: true,
    coverage: {
      provider: 'v8',
      include: ['src/**/*.{js,vue}'],
      exclude: ['src/**/*.test.js', 'src/assets/**'],
      reporter: ['text', 'text-summary', 'lcov'],
      // Порог: сборка падает, если покрытие ниже. Поднимайте его по мере роста тестов.
      thresholds: { lines: 70, statements: 70, functions: 70, branches: 70 }
    }
  }
})
