import { beforeEach, describe, expect, test, vi } from 'vitest'
import { freshPinia, httpError } from '../helpers'

vi.mock('../../src/services/api', () => ({
  default: { get: vi.fn(), post: vi.fn(), put: vi.fn() },
  setAccessToken: vi.fn()
}))

import api, { setAccessToken } from '../../src/services/api'
import { useAuthStore } from '../../src/stores/auth'
import { useThemeStore } from '../../src/stores/theme'
import { useNotificationStore } from '../../src/stores/notifications'

const ADMIN = { id: 2, username: 'adm', full_name: 'Админ', role: 'admin', faculty_id: 4, faculty_name: 'ФК' }

beforeEach(() => {
  freshPinia()
  vi.mocked(api.get).mockReset()
  vi.mocked(api.post).mockReset()
  vi.mocked(api.put).mockReset()
  vi.mocked(setAccessToken).mockReset()
})

describe('auth store', () => {
  test('геттеры ролей', () => {
    const s = useAuthStore()
    expect(s.welcomeMessage).toBe('')
    expect([s.isSuperuser, s.isFacultyAdmin, s.isStaff, s.facultyName]).toEqual([false, false, false, ''])
    s.user = { ...ADMIN }
    expect([s.isSuperuser, s.isFacultyAdmin, s.isStaff, s.userRole, s.facultyName]).toEqual([false, true, true, 'admin', 'ФК'])
    expect(s.welcomeMessage).toBe('Приветствую, Админ!')
    s.user = { ...ADMIN, faculty_id: null, full_name: '' }  // админ без факультета — не сотрудник
    expect([s.isFacultyAdmin, s.isStaff]).toEqual([false, false])
    expect(s.welcomeMessage).toBe('Приветствую, adm!')
    s.user = { role: 'superuser' }
    expect([s.isSuperuser, s.isStaff]).toEqual([true, true])
    s.user = { role: 'user' }
    expect(s.isStaff).toBe(false)
  })

  test('login: токен, пользователь, флаг', async () => {
    api.post.mockResolvedValue({ data: { access_token: 'tok' } })
    api.get.mockResolvedValue({ data: ADMIN })
    const s = useAuthStore()
    expect(await s.login('adm', 'pw')).toEqual({ success: true })
    expect(api.post).toHaveBeenCalledWith('/users/login', { username: 'adm', password: 'pw' })
    expect(setAccessToken).toHaveBeenCalledWith('tok')
    expect(s.isAuthenticated).toBe(true)
    expect(s.user).toEqual(ADMIN)
  })

  test('login: текст ошибки сервера и запасной текст', async () => {
    const s = useAuthStore()
    api.post.mockRejectedValueOnce(httpError(401, 'Incorrect username or password'))
    expect(await s.login('a', 'b')).toEqual({ success: false, message: 'Incorrect username or password' })
    api.post.mockRejectedValueOnce(new Error('network'))
    expect(await s.login('a', 'b')).toEqual({ success: false, message: 'Ошибка входа' })
    expect(s.isAuthenticated).toBe(false)
  })

  test('init восстанавливает сессию по refresh-cookie', async () => {
    api.post.mockResolvedValue({ data: { access_token: 'r' } })
    api.get.mockResolvedValue({ data: ADMIN })
    const s = useAuthStore()
    await s.init()
    expect(api.post).toHaveBeenCalledWith('/users/refresh')
    expect([s.isAuthenticated, s.user.username]).toEqual([true, 'adm'])
  })

  test('init без сессии: гость, токен сброшен, ошибки не видно', async () => {
    api.post.mockRejectedValue(httpError(401, 'No refresh token'))
    const s = useAuthStore()
    await expect(s.init()).resolves.toBeUndefined()
    expect(s.isAuthenticated).toBe(false)
    expect(setAccessToken).toHaveBeenLastCalledWith(null)
  })

  test('init: refresh прошёл, но /users/me упал — тоже гость', async () => {
    api.post.mockResolvedValue({ data: { access_token: 'r' } })
    api.get.mockRejectedValue(httpError(400, 'Inactive user'))
    const s = useAuthStore()
    await s.init()
    expect(s.isAuthenticated).toBe(false)
    expect(s.user).toBeNull()
  })

  test('register: успех и разбор ошибок pydantic', async () => {
    const s = useAuthStore()
    api.post.mockResolvedValueOnce({ data: {} })
    expect(await s.register({ username: 'u' })).toEqual({ success: true })
    api.post.mockRejectedValueOnce(httpError(422, [{ msg: 'слишком короткий' }, { msg: 'нет цифр' }]))
    expect(await s.register({})).toEqual({ success: false, message: 'слишком короткий; нет цифр' })
    api.post.mockRejectedValueOnce(httpError(400, 'Username or email already registered'))
    expect((await s.register({})).message).toBe('Username or email already registered')
    api.post.mockRejectedValueOnce(new Error('x'))
    expect((await s.register({})).message).toBe('Ошибка регистрации')
  })

  test('updateUser', async () => {
    const s = useAuthStore()
    api.put.mockResolvedValueOnce({ data: { ...ADMIN, bio: 'b' } })
    expect(await s.updateUser({ bio: 'b' })).toMatchObject({ success: true, data: { bio: 'b' } })
    expect(s.user.bio).toBe('b')
    api.put.mockRejectedValueOnce(httpError(400, 'Email already registered'))
    expect(await s.updateUser({})).toEqual({ success: false, message: 'Email already registered' })
  })

  test('logout чистит состояние, даже если сервер недоступен', async () => {
    const s = useAuthStore()
    s.user = ADMIN
    s.isAuthenticated = true
    api.post.mockRejectedValue(new Error('offline'))
    await s.logout()
    expect([s.user, s.isAuthenticated]).toEqual([null, false])
    expect(setAccessToken).toHaveBeenLastCalledWith(null)
    expect(api.post).toHaveBeenCalledWith('/users/logout')
  })

  test('fetchUser при ошибке разлогинивает', async () => {
    const s = useAuthStore()
    s.isAuthenticated = true
    api.get.mockRejectedValue(httpError(401))
    api.post.mockResolvedValue({})
    await expect(s.fetchUser()).rejects.toThrow('Session expired')
    await vi.waitFor(() => expect(s.isAuthenticated).toBe(false))
  })
})

describe('theme store', () => {
  test('по умолчанию светлая; сохранённая тёмная читается из localStorage', () => {
    expect(useThemeStore().isDark).toBe(false)
    localStorage.setItem('theme', 'dark')
    freshPinia()
    expect(useThemeStore().isDark).toBe(true)
  })

  test('учитывает системную тёмную тему, если пользователь не выбирал', () => {
    window.matchMedia = vi.fn().mockReturnValue({ matches: true })
    expect(useThemeStore().isDark).toBe(true)
    localStorage.setItem('theme', 'light')
    freshPinia()
    expect(useThemeStore().isDark).toBe(false)
  })

  test('toggle/set меняют атрибут документа и localStorage', () => {
    const s = useThemeStore()
    s.toggleTheme()
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
    expect(localStorage.getItem('theme')).toBe('dark')
    s.setTheme(false)
    expect(document.documentElement.hasAttribute('data-theme')).toBe(false)
    expect(localStorage.getItem('theme')).toBe('light')
    s.setTheme(true)
    s.isDark = true
    s.init()
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
  })
})

describe('notifications store', () => {
  test('toasts: push, дубли, dismiss, clear', () => {
    const n = useNotificationStore()
    n.push({ type: 'success', message: 'ok' })
    n.push({ type: 'success', message: 'ok' })
    expect(n.toasts).toHaveLength(1)
    expect(n.toasts[0].count).toBe(2)
    n.push({ type: 'error', message: 'bad' })
    n.dismiss(n.toasts[0].id)
    expect(n.toasts.map(t => t.message)).toEqual(['bad'])
    n.clearToasts()
    expect(n.toasts).toEqual([])
  })

  test('confirm: true по подтверждению, false по отмене', async () => {
    const n = useNotificationStore()
    const yes = n.openDialog({ kind: 'confirm', title: 'Удалить?' })
    expect(n.dialog).toMatchObject({ kind: 'confirm', title: 'Удалить?' })
    await n.confirmDialog()
    expect(await yes).toBe(true)
    const no = n.openDialog({ kind: 'confirm' })
    n.cancelDialog()
    expect(await no).toBe(false)
    expect(n.dialog).toBeNull()
  })

  test('alert: undefined в обоих случаях', async () => {
    const n = useNotificationStore()
    const a = n.openDialog({ kind: 'alert', message: 'm' })
    await n.confirmDialog()
    expect(await a).toBeUndefined()
    const b = n.openDialog({ kind: 'alert' })
    n.cancelDialog()
    expect(await b).toBeUndefined()
  })

  test('prompt: валидация, значение и отмена', async () => {
    const n = useNotificationStore()
    const p = n.openDialog({ kind: 'prompt', validate: v => (v ? '' : 'Введите значение') })
    await n.confirmDialog()
    expect(n.dialog.error).toBe('Введите значение')
    n.setDialogValue('  https://a.b  ')
    expect(n.dialog.error).toBe('')
    await n.confirmDialog()
    expect(await p).toBe('https://a.b')
    const c = n.openDialog({ kind: 'prompt' })
    n.cancelDialog()
    expect(await c).toBeNull()
    n.setDialogValue('игнорируется без окна')  // нет активного окна — не падает
  })

  test('confirm с action: busy, ошибка внутри окна, повтор, успех', async () => {
    const n = useNotificationStore()
    const action = vi.fn()
      .mockRejectedValueOnce(httpError(409, 'Факультет используется'))
      .mockResolvedValueOnce(undefined)
    const result = n.openDialog({ kind: 'confirm', action, danger: true })
    await n.confirmDialog()
    expect(n.dialog).toMatchObject({ busy: false, error: 'Факультет используется' })
    await n.confirmDialog()
    expect(await result).toBe(true)
    expect(action).toHaveBeenCalledTimes(2)
  })

  test('во время выполнения action отмена и повторное подтверждение игнорируются', async () => {
    const n = useNotificationStore()
    let release
    const action = vi.fn(() => new Promise(r => { release = r }))
    const result = n.openDialog({ kind: 'confirm', action })
    const first = n.confirmDialog()
    expect(n.dialog.busy).toBe(true)
    n.cancelDialog()
    await n.confirmDialog()
    expect(action).toHaveBeenCalledTimes(1)
    expect(n.dialog).not.toBeNull()
    release()
    await first
    expect(await result).toBe(true)
  })

  test('окна идут по очереди', async () => {
    const n = useNotificationStore()
    const first = n.openDialog({ kind: 'confirm', title: 'Первое' })
    const second = n.openDialog({ kind: 'confirm', title: 'Второе' })
    expect(n.dialog.title).toBe('Первое')
    n.cancelDialog()
    expect(await first).toBe(false)
    expect(n.dialog.title).toBe('Второе')
    await n.confirmDialog()
    expect(await second).toBe(true)
    await n.confirmDialog()  // без окна ничего не происходит
    n.cancelDialog()
  })
})
