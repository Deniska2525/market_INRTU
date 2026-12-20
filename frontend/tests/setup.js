import { afterEach, beforeEach, vi } from 'vitest'
import { config } from '@vue/test-utils'

// jsdom не знает matchMedia и ResizeObserver; приложение их использует (тема, шапка)
beforeEach(() => {
  window.matchMedia = vi.fn().mockImplementation(query => ({
    matches: false, media: query, addEventListener: vi.fn(), removeEventListener: vi.fn(),
    addListener: vi.fn(), removeListener: vi.fn(), onchange: null, dispatchEvent: vi.fn()
  }))
  globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} }
  window.scrollTo = vi.fn()
})

afterEach(() => {
  localStorage.clear()
  document.documentElement.removeAttribute('data-theme')
  document.body.className = ''
  document.body.innerHTML = ''
})

// <router-link> и <router-view> в юнит-тестах заменяются заглушками, если тест не ставит настоящий роутер
config.global.stubs = { RouterLink: { props: ['to'], template: '<a :href="typeof to === \'string\' ? to : to.path"><slot /></a>' }, RouterView: true }
