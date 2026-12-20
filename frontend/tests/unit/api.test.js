import { beforeEach, describe, expect, test, vi } from 'vitest'
import api, { setAccessToken } from '../../src/services/api'
import { useNotificationStore } from '../../src/stores/notifications'
import { freshPinia } from '../helpers'

// Подменяем транспорт axios: сеть не нужна, а перехватчики (интерцепторы) работают как в боевом коде
function useAdapter(handler) {
  const calls = []
  api.defaults.adapter = async config => {
    calls.push({ method: config.method, url: config.url, auth: config.headers.Authorization, retried: !!config._retried })
    const result = await handler(config, calls)
    if (result.status >= 400) {
      const error = new Error('fail')
      error.isAxiosError = true
      error.config = config
      error.response = { ...result, config, headers: {} }
      throw error
    }
    return { ...result, config, headers: {}, statusText: 'OK' }
  }
  return calls
}

beforeEach(() => {
  freshPinia()
  setAccessToken(null)
})

describe('services/api: токен', () => {
  test('без токена заголовок Authorization не ставится', async () => {
    const calls = useAdapter(() => ({ status: 200, data: {} }))
    await api.get('/cards')
    expect(calls[0].auth).toBeUndefined()
  })

  test('токен подставляется в каждый запрос', async () => {
    const calls = useAdapter(() => ({ status: 200, data: {} }))
    setAccessToken('abc')
    await api.get('/cards')
    expect(calls[0].auth).toBe('Bearer abc')
  })

  test('базовый адрес — /api, cookie отправляются', () => {
    expect(api.defaults.baseURL).toBe('/api')
    expect(api.defaults.withCredentials).toBe(true)
  })
})

describe('services/api: перехватчик 401', () => {
  test('один refresh, затем исходный запрос повторяется с новым токеном', async () => {
    setAccessToken('old')
    const calls = useAdapter(config => {
      if (config.url === '/users/refresh') return { status: 200, data: { access_token: 'new' } }
      return config.headers.Authorization === 'Bearer new' ? { status: 200, data: { ok: true } } : { status: 401, data: {} }
    })
    const response = await api.get('/cards/manage')
    expect(response.data).toEqual({ ok: true })
    expect(calls.map(c => c.url)).toEqual(['/cards/manage', '/users/refresh', '/cards/manage'])
    expect(calls[2].auth).toBe('Bearer new')
  })

  test('параллельные 401 делят один общий refreshPromise', async () => {
    setAccessToken('old')
    let refreshes = 0
    const calls = useAdapter(async config => {
      if (config.url === '/users/refresh') {
        refreshes += 1
        await new Promise(r => setTimeout(r, 20))
        return { status: 200, data: { access_token: 'new' } }
      }
      return config.headers.Authorization === 'Bearer new' ? { status: 200, data: config.url } : { status: 401, data: {} }
    })
    const results = await Promise.all([api.get('/a'), api.get('/b'), api.get('/c')])
    expect(results.map(r => r.data)).toEqual(['/a', '/b', '/c'])
    expect(refreshes).toBe(1)
    expect(calls.filter(c => c.url === '/users/refresh')).toHaveLength(1)
  })

  test('после завершения refresh следующий 401 запускает новый', async () => {
    let refreshes = 0
    let valid = 'one'
    useAdapter(config => {
      if (config.url === '/users/refresh') {
        refreshes += 1
        valid = `t${refreshes}`
        return { status: 200, data: { access_token: valid } }
      }
      return config.headers.Authorization === `Bearer ${valid}` ? { status: 200, data: {} } : { status: 401, data: {} }
    })
    setAccessToken('stale')
    await api.get('/x')
    valid = 'rotated-elsewhere'
    await api.get('/y')
    expect(refreshes).toBe(2)
  })

  test('_retried: повторный 401 после refresh не зацикливается', async () => {
    setAccessToken('old')
    const calls = useAdapter(config => (config.url === '/users/refresh' ? { status: 200, data: { access_token: 'new' } } : { status: 401, data: {} }))
    await expect(api.get('/secret')).rejects.toMatchObject({ response: { status: 401 } })
    expect(calls.filter(c => c.url === '/secret')).toHaveLength(2)
    expect(calls.filter(c => c.url === '/users/refresh')).toHaveLength(1)
  })

  test.each(['/users/login', '/users/refresh', '/users/logout'])('401 на %s не запускает refresh', async url => {
    const calls = useAdapter(() => ({ status: 401, data: { detail: 'no' } }))
    await expect(api.post(url)).rejects.toBeTruthy()
    expect(calls).toHaveLength(1)
  })

  test('не-401 ошибки пробрасываются без refresh', async () => {
    const calls = useAdapter(() => ({ status: 500, data: {} }))
    await expect(api.get('/boom')).rejects.toMatchObject({ response: { status: 500 } })
    expect(calls).toHaveLength(1)
  })

  test('провал refresh у вошедшего: токен сброшен, показано предупреждение', async () => {
    setAccessToken('old')
    useAdapter(() => ({ status: 401, data: {} }))
    await expect(api.get('/users/me')).rejects.toBeTruthy()
    const toasts = useNotificationStore().toasts
    expect(toasts).toHaveLength(1)
    expect(toasts[0]).toMatchObject({ type: 'warning' })
    expect(toasts[0].message).toContain('Сессия истекла')
    // токен сброшен: следующий запрос уходит без заголовка
    const calls = useAdapter(() => ({ status: 200, data: {} }))
    await api.get('/cards')
    expect(calls[0].auth).toBeUndefined()
  })

  test('провал refresh у гостя: без уведомления', async () => {
    useAdapter(() => ({ status: 401, data: {} }))
    await expect(api.get('/users/me')).rejects.toBeTruthy()
    expect(useNotificationStore().toasts).toHaveLength(0)
  })

  test('ошибка без config (обрыв сети) пробрасывается как есть', async () => {
    api.defaults.adapter = () => Promise.reject(new Error('Network Error'))
    await expect(api.get('/x')).rejects.toThrow('Network Error')
  })
})

describe('services/university', () => {
  test('uploadMedia шлёт файл сырым телом и считает прогресс', async () => {
    const { default: service, apiUrl } = await import('../../src/services/university')
    let captured
    api.defaults.adapter = async config => {
      captured = config
      config.onUploadProgress({ loaded: 50, total: 200 })
      config.onUploadProgress({ loaded: 1, total: 0 })
      return { status: 201, data: { id: 1 }, config, headers: {} }
    }
    const progress = vi.fn()
    const file = new File(['x'], 'a.png', { type: 'image/png' })
    expect(await service.uploadMedia(file, 'image', progress)).toEqual({ id: 1 })
    expect(captured.params).toEqual({ filename: 'a.png', kind: 'image' })
    expect(captured.headers['Content-Type']).toBe('application/octet-stream')
    expect(progress).toHaveBeenCalledTimes(1)
    expect(progress).toHaveBeenCalledWith(25)
    expect(apiUrl('/media/5/file')).toBe('/api/media/5/file')
    expect(apiUrl(null)).toBe('')
  })

  test.each([
    ['getFaculties', [], 'get', '/faculties'],
    ['createFaculty', [{ name: 'x' }], 'post', '/faculties'],
    ['updateFaculty', [3, {}], 'put', '/faculties/3'],
    ['deleteFaculty', [3], 'delete', '/faculties/3'],
    ['getTags', [{ faculty_id: 1 }], 'get', '/tags'],
    ['deleteTag', [4], 'delete', '/tags/4'],
    ['getCards', [{ q: 'a' }], 'get', '/cards'],
    ['getCard', [5], 'get', '/cards/5'],
    ['aiSearch', ['робот'], 'post', '/ai-search/'],
    ['manageCards', [], 'get', '/cards/manage'],
    ['manageStats', [], 'get', '/cards/manage/stats'],
    ['createCard', [{}], 'post', '/cards'],
    ['updateCard', [5, {}], 'put', '/cards/5'],
    ['setCardStatus', [5, 'published'], 'put', '/cards/5/status'],
    ['deleteCard', [5], 'delete', '/cards/5'],
    ['createInquiry', [5, {}], 'post', '/cards/5/inquiries'],
    ['getInquiries', [], 'get', '/inquiries'],
    ['setInquiryStatus', [7, 'done'], 'put', '/inquiries/7/status'],
    ['deleteInquiry', [7], 'delete', '/inquiries/7'],
    ['listMedia', [], 'get', '/media'],
    ['deleteMedia', [8], 'delete', '/media/8'],
    ['getAdminStats', [], 'get', '/admin/stats'],
    ['getUsers', [], 'get', '/admin/users'],
    ['createFacultyAdmin', [{}], 'post', '/admin/users'],
    ['updateUser', [9, {}], 'put', '/admin/users/9'],
    ['deleteUser', [9], 'delete', '/admin/users/9']
  ])('%s -> %s %s', async (method, args, verb, url) => {
    const { default: service } = await import('../../src/services/university')
    const calls = useAdapter(() => ({ status: 200, data: { ok: 1 } }))
    expect(await service[method](...args)).toEqual({ ok: 1 })
    expect(calls[0]).toMatchObject({ method: verb, url })
  })
})
