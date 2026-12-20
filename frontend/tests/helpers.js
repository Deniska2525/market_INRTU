import { createPinia, setActivePinia } from 'pinia'

export function freshPinia() {
  const pinia = createPinia()
  setActivePinia(pinia)
  return pinia
}

// Ответ axios-ошибки без сети
export function httpError(status, detail, config = {}) {
  const error = new Error(`Request failed with status code ${status}`)
  error.isAxiosError = true
  error.config = config
  error.response = { status, data: detail === undefined ? {} : { detail }, config }
  return error
}

export const flush = () => new Promise(resolve => setTimeout(resolve, 0))
