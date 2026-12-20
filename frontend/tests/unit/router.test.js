import { beforeEach, describe, expect, test, vi } from 'vitest'
import { freshPinia } from '../helpers'

vi.mock('../../src/services/api', () => ({ default: { get: vi.fn(), post: vi.fn(), put: vi.fn() }, setAccessToken: vi.fn() }))
// Экраны подгружаются лениво; для проверки охранника они не нужны
vi.mock('../../src/services/university', () => ({
  default: new Proxy({}, { get: () => vi.fn().mockResolvedValue([]) }),
  apiUrl: p => p
}))

import router from '../../src/router'
import { useAuthStore } from '../../src/stores/auth'
import { useNotificationStore } from '../../src/stores/notifications'

const ROLES = {
  visitor: null,
  user: { role: 'user' },
  admin: { role: 'admin', faculty_id: 3, faculty_name: 'ФК' },
  adminNoFaculty: { role: 'admin', faculty_id: null },
  superuser: { role: 'superuser' }
}

function loginAs(role) {
  const auth = useAuthStore()
  auth.user = ROLES[role]
  auth.isAuthenticated = role !== 'visitor'
}

async function visit(path) {
  await router.push('/').catch(() => {})
  await router.push(path).catch(() => {})
  return router.currentRoute.value.path
}

beforeEach(async () => {
  freshPinia()
  loginAs('visitor')
  await router.push('/')
})

// ожидаемая итоговая страница при переходе: роль × адрес
const MATRIX = [
  ['/cards', { visitor: '/cards', user: '/cards', admin: '/cards', adminNoFaculty: '/cards', superuser: '/cards' }],
  ['/faculties', { visitor: '/faculties', user: '/faculties', admin: '/faculties', adminNoFaculty: '/faculties', superuser: '/faculties' }],
  ['/login', { visitor: '/login', user: '/', admin: '/', adminNoFaculty: '/', superuser: '/' }],
  ['/register', { visitor: '/register', user: '/', admin: '/', adminNoFaculty: '/', superuser: '/' }],
  ['/profile', { visitor: '/login', user: '/profile', admin: '/profile', adminNoFaculty: '/profile', superuser: '/profile' }],
  ['/manage', { visitor: '/login', user: '/', admin: '/manage', adminNoFaculty: '/', superuser: '/manage' }],
  ['/manage/cards/new', { visitor: '/login', user: '/', admin: '/manage/cards/new', adminNoFaculty: '/', superuser: '/manage/cards/new' }],
  ['/manage/cards/12', { visitor: '/login', user: '/', admin: '/manage/cards/12', adminNoFaculty: '/', superuser: '/manage/cards/12' }],
  ['/manage/inquiries', { visitor: '/login', user: '/', admin: '/manage/inquiries', adminNoFaculty: '/', superuser: '/manage/inquiries' }],
  ['/admin', { visitor: '/login', user: '/', admin: '/', adminNoFaculty: '/', superuser: '/admin' }],
  ['/admin/faculties', { visitor: '/login', user: '/', admin: '/', adminNoFaculty: '/', superuser: '/admin/faculties' }],
  ['/admin/users', { visitor: '/login', user: '/', admin: '/', adminNoFaculty: '/', superuser: '/admin/users' }],
  ['/admin/tags', { visitor: '/login', user: '/', admin: '/', adminNoFaculty: '/', superuser: '/admin/tags' }]
]

describe('router.beforeEach: роль × маршрут', () => {
  for (const [path, expected] of MATRIX) {
    test.each(Object.keys(ROLES))(`${path} для %s`, async role => {
      loginAs(role)
      expect(await visit(path)).toBe(expected[role])
    })
  }
})

describe('router: прочее', () => {
  test('админу без факультета объясняют, почему не пустили', async () => {
    loginAs('adminNoFaculty')
    await visit('/manage')
    const toasts = useNotificationStore().toasts
    expect(toasts).toHaveLength(1)
    expect(toasts[0].message).toContain('не назначен факультет')
  })

  test('обычному пользователю уведомление не показывают', async () => {
    loginAs('user')
    await visit('/manage')
    expect(useNotificationStore().toasts).toHaveLength(0)
  })

  test('карточка открывается только по числовому id, остальное — 404', async () => {
    expect(await visit('/cards/42')).toBe('/cards/42')
    expect(router.currentRoute.value.name).toBe('card')
    await visit('/cards/abc')
    expect(router.currentRoute.value.name).toBe('not-found')
    await visit('/no/such/page')
    expect(router.currentRoute.value.name).toBe('not-found')
  })

  test('scrollBehavior: сохранённая позиция или верх страницы', () => {
    const { scrollBehavior } = router.options
    expect(scrollBehavior({}, {}, { top: 120 })).toEqual({ top: 120 })
    expect(scrollBehavior({}, {}, null)).toEqual({ top: 0 })
  })

  test('имена маршрутов рабочей области', () => {
    const names = router.getRoutes().map(r => r.name).filter(Boolean)
    expect(names).toEqual(expect.arrayContaining(['manage', 'manage-card-new', 'manage-card-edit', 'manage-inquiries', 'admin', 'admin-faculties', 'admin-users', 'admin-tags']))
  })
})
