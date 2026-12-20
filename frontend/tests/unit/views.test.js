// Обзорные тесты страниц: настоящий роутер и хранилища, подставной слой сервисов (без сети).
import { beforeEach, describe, expect, test, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { freshPinia, httpError } from '../helpers'

vi.mock('../../src/services/api', () => ({
  default: { get: vi.fn(), post: vi.fn(), put: vi.fn(), defaults: { baseURL: '/api' } },
  setAccessToken: vi.fn()
}))
vi.mock('../../src/services/university', () => {
  const names = ['getFaculties', 'createFaculty', 'updateFaculty', 'deleteFaculty', 'getTags', 'deleteTag', 'getCards', 'getCard',
    'aiSearch', 'manageCards', 'manageStats', 'createCard', 'updateCard', 'setCardStatus', 'deleteCard', 'createInquiry',
    'getInquiries', 'setInquiryStatus', 'deleteInquiry', 'listMedia', 'uploadMedia', 'deleteMedia', 'getAdminStats',
    'getUsers', 'createFacultyAdmin', 'updateUser', 'deleteUser']
  return { default: Object.fromEntries(names.map(n => [n, vi.fn()])), apiUrl: p => (p ? `/api${p}` : '') }
})

import api from '../../src/services/api'
import service from '../../src/services/university'
import router from '../../src/router'
import { useAuthStore } from '../../src/stores/auth'
import { useNotificationStore } from '../../src/stores/notifications'

const FACULTY = { id: 1, name: 'Факультет кибернетики', short_name: 'ФК', description: 'ИИ и роботы', cards_count: 2 }
const CARD = {
  id: 1, title: 'Компьютерное зрение', summary: 'Распознавание объектов', faculty_id: 1, faculty_name: FACULTY.name,
  faculty_short_name: 'ФК', status: 'published', readiness: 'pilot', cover_url: null, tags: ['робот', 'нейросети'],
  published_at: '2026-01-01T10:00:00', updated_at: '2026-01-02T10:00:00'
}
const DETAIL = { ...CARD, description: '<p>Подробное описание разработки</p>', gallery_urls: [], gallery_media_ids: [], cover_media_id: null,
  contact_name: 'Иван Петров', contact_email: 'i@example.edu', contact_phone: null, website: 'https://example.edu', can_manage: false, created_at: '2026-01-01T09:00:00' }
const INQUIRY = { id: 5, card_id: 1, card_title: CARD.title, faculty_id: 1, name: 'Заказчик', email: 'c@example.com', phone: null, organization: 'ООО Ромашка', message: 'Нужна разработка для склада', status: 'new', created_at: '2026-01-03T10:00:00' }
const USER = { id: 9, username: 'ivan', email: 'ivan@example.com', full_name: 'Иван Иванов', role: 'user', is_active: true, faculty_id: null, faculty_name: null, created_at: '2026-01-01T00:00:00', last_login: null, bio: null }

const USERS = {
  user: { ...USER },
  admin: { ...USER, id: 2, username: 'adm', role: 'admin', faculty_id: 1, faculty_name: FACULTY.name },
  superuser: { ...USER, id: 3, username: 'root', full_name: 'Суперадмин', role: 'superuser' }
}

function loginAs(role) {
  const auth = useAuthStore()
  auth.user = role ? USERS[role] : null
  auth.isAuthenticated = !!role
}

async function open(path, role = null) {
  loginAs(role)
  await router.push('/').catch(() => {})
  await router.push(path)
  const w = mount({ template: '<RouterView />' }, { attachTo: document.body, global: { stubs: { RouterLink: false, RouterView: false }, plugins: [router] } })
  w.unmountLater = () => w.unmount()
  await flushPromises()
  return w
}


beforeEach(async () => {
  freshPinia()
  for (const fn of Object.values(service)) fn.mockReset()
  api.get.mockReset(); api.post.mockReset(); api.put.mockReset()
  service.getFaculties.mockResolvedValue([FACULTY])
  service.getTags.mockResolvedValue([{ id: 1, name: 'робот', count: 3 }, { id: 2, name: 'нейросети', count: 1 }])
  service.getCards.mockResolvedValue([CARD])
  service.getCard.mockResolvedValue(DETAIL)
  service.aiSearch.mockResolvedValue({ mode: 'ai', message: 'Нашёл подходящее', terms: ['зрение'], results: [{ card: CARD, reason: 'Видит окружение' }] })
  service.manageCards.mockResolvedValue([{ ...CARD, status: 'draft' }])
  service.manageStats.mockResolvedValue({ cards_total: 3, cards_published: 2, cards_draft: 1, inquiries_new: 4 })
  service.getInquiries.mockResolvedValue([INQUIRY])
  service.getAdminStats.mockResolvedValue({ faculties: 5, cards_total: 11, cards_published: 10, inquiries_new: 4, users_total: 7, admins_total: 2 })
  service.getUsers.mockResolvedValue([USERS.user, USERS.admin])
  service.listMedia.mockResolvedValue([])
})

describe('публичные страницы', () => {
  test('главная: факультеты и свежие карточки', async () => {
    const w = await open('/')
    expect(w.find('h1').text()).toContain('Найдите разработку вуза')
    expect(w.text()).toContain(FACULTY.name)
    expect(w.text()).toContain(CARD.title)
    expect(service.getCards).toHaveBeenCalled()
  })

  test('главная: ИИ-подбор показывает результаты с пояснением, «Сбросить» возвращает исходный вид', async () => {
    const w = await open('/')
    await w.find('form.search textarea').setValue('нужен робот для склада')
    await w.find('form.search').trigger('submit')
    await flushPromises()
    expect(service.aiSearch).toHaveBeenCalledWith('нужен робот для склада')
    expect(w.text()).toContain('Результаты подбора')
    expect(w.text()).toContain('Видит окружение')
    expect(w.text()).toContain('зрение')
    await w.findAll('button').find(b => b.text() === 'Сбросить').trigger('click')
    expect(w.text()).not.toContain('Результаты подбора')
  })

  test('главная: пример запроса подставляется в поле; сбой поиска сообщается тостом', async () => {
    service.aiSearch.mockRejectedValue(httpError(500))
    const w = await open('/')
    await w.find('.example').trigger('click')
    await flushPromises()
    expect(w.find('form.search textarea').element.value).not.toBe('')
    expect(useNotificationStore().toasts.some(t => t.type === 'error')).toBe(true)
  })

  test('главная: пустой запрос не уходит на сервер', async () => {
    const w = await open('/')
    await w.find('form.search').trigger('submit')
    await flushPromises()
    expect(service.aiSearch).not.toHaveBeenCalled()
  })

  test('каталог: карточки, теги, фильтры уходят в запрос', async () => {
    const w = await open('/cards')
    expect(w.find('h1').text()).toBe('Каталог разработок')
    expect(w.text()).toContain(CARD.title)
    service.getCards.mockClear()
    await w.find('#catalog-q').setValue('зрение')
    await w.find('form.u-filters').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.query.q).toBe('зрение')
    expect(service.getCards).toHaveBeenCalled()
    expect(service.getCards.mock.calls.at(-1)[0]).toMatchObject({ q: 'зрение' })
  })

  test('каталог: пустая выдача и ошибка загрузки', async () => {
    service.getCards.mockResolvedValue([])
    expect((await open('/cards')).findAll('.tile')).toHaveLength(0)
    service.getCards.mockRejectedValue(httpError(500))
    const w = await open('/cards')
    expect(w.find('.u-alert').exists()).toBe(true)
  })

  test('каталог: фильтры из адреса попадают в запрос', async () => {
    await open('/cards?faculty_id=1&readiness=pilot&tag=робот')
    expect(service.getCards.mock.calls.at(-1)[0]).toMatchObject({ faculty_id: '1', readiness: 'pilot', tag: 'робот' })
  })

  test('карточка: заголовок, описание, контакты, теги', async () => {
    const w = await open('/cards/1')
    expect(w.find('h1').text()).toBe(CARD.title)
    expect(w.text()).toContain('Подробное описание разработки')
    expect(w.text()).toContain('Иван Петров')
    expect(service.getCard).toHaveBeenCalledWith('1')
  })

  test('карточка: не найдена — без падения и без содержимого', async () => {
    service.getCard.mockRejectedValue(httpError(404, 'Card not found'))
    const w = await open('/cards/999')
    expect(w.find('h1').exists() ? w.find('h1').text() : '').not.toBe(CARD.title)
  })

  test('факультеты: список с числом карточек', async () => {
    const w = await open('/faculties')
    expect(w.find('h1').text()).toContain('Факультет')
    expect(w.text()).toContain(FACULTY.name)
  })

  test('404', async () => {
    expect((await open('/нет/такой')).find('h1').text()).toBe('Страница не найдена')
  })
})

describe('вход и регистрация', () => {
  test('вход: успех -> главная и тост', async () => {
    api.post.mockResolvedValue({ data: { access_token: 't' } })
    api.get.mockResolvedValue({ data: USERS.user })
    const w = await open('/login')
    const inputs = w.findAll('input')
    await inputs[0].setValue('ivan')
    await inputs[1].setValue('Passw0rd1')
    await w.find('form').trigger('submit')
    await flushPromises()
    expect(api.post).toHaveBeenCalledWith('/users/login', { username: 'ivan', password: 'Passw0rd1' })
    expect(router.currentRoute.value.path).toBe('/')
    expect(useNotificationStore().toasts[0].message).toContain('Вы вошли')
  })

  test('вход: ошибка сервера показывается под формой, остаёмся на странице', async () => {
    api.post.mockRejectedValue(httpError(401, 'Incorrect username or password'))
    const w = await open('/login')
    await w.findAll('input')[0].setValue('ivan')
    await w.findAll('input')[1].setValue('bad')
    await w.find('form').trigger('submit')
    await flushPromises()
    expect(w.text()).toContain('Incorrect username or password')
    expect(router.currentRoute.value.path).toBe('/login')
  })

  test('вошедшего со страницы входа возвращает на главную', async () => {
    await open('/login', 'user')
    expect(router.currentRoute.value.path).toBe('/')
  })

  test('регистрация: отправка формы и показ ошибки', async () => {
    api.post.mockRejectedValue(httpError(400, 'Username or email already registered'))
    const w = await open('/register')
    const [username, email, fullName, password, confirm] = w.findAll('input')
    await username.setValue('ivan'); await email.setValue('ivan@example.com'); await fullName.setValue('Иван')
    await password.setValue('Passw0rd1')
    if (confirm) await confirm.setValue('Passw0rd1')
    await w.find('form').trigger('submit')
    await flushPromises()
    expect(api.post).toHaveBeenCalledWith('/users/register', expect.objectContaining({ username: 'ivan', email: 'ivan@example.com' }))
    expect(w.text()).toContain('Username or email already registered')
  })

  test('профиль: данные пользователя, гость уходит на вход', async () => {
    const w = await open('/profile', 'user')
    expect(w.findAll('input').some(i => i.element.value === 'Иван Иванов')).toBe(true)
    await open('/profile')
    expect(router.currentRoute.value.path).toBe('/login')
  })
})

describe('рабочая область сотрудников', () => {
  test('карточки: список и счётчики для админа факультета', async () => {
    const w = await open('/manage', 'admin')
    expect(w.find('h1').text()).toBe('Карточки разработок')
    expect(w.text()).toContain(CARD.title)
    expect(service.manageCards).toHaveBeenCalled()
    expect(w.text()).toContain('Заявки')  // меню консоли
  })

  test('карточки: у суперадмина загружаются факультеты для фильтра', async () => {
    await open('/manage', 'superuser')
    expect(service.getFaculties).toHaveBeenCalled()
  })

  test('карточки: ошибка загрузки не роняет страницу', async () => {
    service.manageCards.mockRejectedValue(httpError(500))
    const w = await open('/manage', 'admin')
    expect(w.find('h1').text()).toBe('Карточки разработок')
  })

  test('форма новой карточки', async () => {
    const w = await open('/manage/cards/new', 'admin')
    expect(w.find('h1').text()).not.toBe('')
    expect(w.find('input').exists()).toBe(true)
    expect(service.getTags).toHaveBeenCalled()
  })

  test('форма редактирования подгружает карточку', async () => {
    service.getCard.mockResolvedValue({ ...DETAIL, can_manage: true })
    const w = await open('/manage/cards/1', 'admin')
    expect(Number(service.getCard.mock.calls.at(-1)[0])).toBe(1)
    expect(w.find('h1').text()).toContain('Редактирование')
    expect(w.findAll('input').some(i => i.element.value === CARD.title)).toBe(true)
  })

  test('заявки: список', async () => {
    const w = await open('/manage/inquiries', 'admin')
    expect(w.find('h1').text()).toBe('Заявки')
    expect(w.text()).toContain('Заказчик')
    expect(w.text()).toContain('Нужна разработка для склада')
  })

  test('обычного пользователя в рабочую область не пускает', async () => {
    await open('/manage', 'user')
    expect(router.currentRoute.value.path).toBe('/')
    expect(service.manageCards).not.toHaveBeenCalled()
  })
})

describe('администрирование (суперадмин)', () => {
  test('обзор: числа из статистики', async () => {
    const w = await open('/admin', 'superuser')
    expect(w.find('h1').text()).toBe('Обзор')
    expect(w.text()).toContain('11')
    expect(service.getAdminStats).toHaveBeenCalled()
  })

  test('факультеты', async () => {
    const w = await open('/admin/faculties', 'superuser')
    expect(w.find('h1').text()).toBe('Факультеты')
    expect(w.text()).toContain(FACULTY.name)
  })

  test('пользователи: список с ролями', async () => {
    const w = await open('/admin/users', 'superuser')
    expect(w.find('h1').text()).toBe('Пользователи')
    expect(w.text()).toContain('ivan')
    expect(w.text()).toContain('adm')
    expect(service.getUsers).toHaveBeenCalled()
  })

  test('теги', async () => {
    const w = await open('/admin/tags', 'superuser')
    expect(w.find('h1').text()).toBe('Теги')
    expect(w.text()).toContain('робот')
  })

  test.each(['/admin', '/admin/faculties', '/admin/users', '/admin/tags'])('%s закрыт для админа факультета', async path => {
    await open(path, 'admin')
    expect(router.currentRoute.value.path).toBe('/')
  })
})

// ---------------------------------------------------------------- действия на страницах
import App from '../../src/App.vue'
import ManageCardsView from '../../src/views/ManageCardsView.vue'
import ManageInquiriesView from '../../src/views/ManageInquiriesView.vue'
import AdminTags from '../../src/views/AdminTags.vue'
import AdminFaculties from '../../src/views/AdminFaculties.vue'
import AdminUsers from '../../src/views/AdminUsers.vue'
import CardDetailView from '../../src/views/CardDetailView.vue'
import ProfileView from '../../src/views/ProfileView.vue'

const vmOf = (w, comp) => w.findComponent(comp).vm
// Подтверждение окна, открытого действием страницы
async function confirmOpenDialog() {
  await flushPromises()
  const store = useNotificationStore()
  expect(store.dialog).not.toBeNull()
  await store.confirmDialog()
  await flushPromises()
}

describe('действия на страницах', () => {
  test('App: шапка, содержимое, контейнер уведомлений и окна', async () => {
    await router.push('/faculties')
    const w = mount(App, { global: { plugins: [router], stubs: { RouterLink: false, RouterView: false } } })
    await flushPromises()
    expect(w.find('nav.navbar').exists()).toBe(true)
    expect(w.find('main').text()).toContain(FACULTY.name)
    useNotificationStore().push({ type: 'info', message: 'Привет', timeout: 0 })
    await flushPromises()
    expect(w.text()).toContain('Привет')
  })

  test('карточки: публикация/снятие, удаление с подтверждением, страницы', async () => {
    service.setCardStatus.mockResolvedValue({})
    service.deleteCard.mockResolvedValue({ message: 'ok' })
    const w = await open('/manage', 'admin')
    const vm = vmOf(w, ManageCardsView)
    await vm.toggleStatus({ ...CARD, status: 'draft' })
    await flushPromises()
    expect(service.setCardStatus).toHaveBeenCalledWith(1, 'published')
    await vm.toggleStatus({ ...CARD, status: 'published' })
    await flushPromises()
    expect(service.setCardStatus).toHaveBeenLastCalledWith(1, 'draft')
    vm.askDelete(CARD)
    await confirmOpenDialog()
    expect(service.deleteCard).toHaveBeenCalledWith(1)
    vm.goPage(1); vm.goPage(-1); vm.reload()
    await flushPromises()
  })

  test('карточки: сбой смены статуса и удаления сообщается пользователю', async () => {
    service.setCardStatus.mockRejectedValue(httpError(403, 'Нет прав'))
    service.deleteCard.mockRejectedValue(httpError(409, 'Нельзя'))
    const w = await open('/manage', 'admin')
    const vm = vmOf(w, ManageCardsView)
    await vm.toggleStatus({ ...CARD, status: 'draft' })
    await flushPromises()
    expect(useNotificationStore().toasts.some(t => t.message.includes('Нет прав'))).toBe(true)
    vm.askDelete(CARD)
    await confirmOpenDialog()
    expect(useNotificationStore().dialog.error).toBe('Нельзя')  // ошибка внутри окна, окно не закрылось
  })

  test('заявки: смена статуса, удаление, фильтр, страницы', async () => {
    service.setInquiryStatus.mockResolvedValue({ ...INQUIRY, status: 'done' })
    service.deleteInquiry.mockResolvedValue({})
    const w = await open('/manage/inquiries', 'admin')
    const vm = vmOf(w, ManageInquiriesView)
    await vm.changeStatus(INQUIRY, 'done')
    await flushPromises()
    expect(service.setInquiryStatus).toHaveBeenCalledWith(5, 'done')
    vm.askDelete(INQUIRY)
    await confirmOpenDialog()
    expect(service.deleteInquiry).toHaveBeenCalledWith(5)
    vm.setStatus('done'); vm.goPage(1); vm.goPage(-1)
    await flushPromises()
    expect(service.getInquiries.mock.calls.at(-1)[0]).toBeDefined()
    service.setInquiryStatus.mockRejectedValue(httpError(500))
    await vm.changeStatus(INQUIRY, 'new')
    await flushPromises()
    expect(useNotificationStore().toasts.some(t => t.type === 'error')).toBe(true)
  })

  test('теги: удаление с подтверждением', async () => {
    service.deleteTag.mockResolvedValue({})
    const w = await open('/admin/tags', 'superuser')
    vmOf(w, AdminTags).askDelete({ id: 1, name: 'робот', count: 3 })
    await confirmOpenDialog()
    expect(service.deleteTag).toHaveBeenCalledWith(1)
  })

  test('факультеты: создание, правка, удаление, окно закрывается', async () => {
    service.createFaculty.mockResolvedValue({ ...FACULTY, id: 2 })
    service.updateFaculty.mockResolvedValue(FACULTY)
    service.deleteFaculty.mockResolvedValue({})
    const w = await open('/admin/faculties', 'superuser')
    const vm = vmOf(w, AdminFaculties)
    vm.openCreate()
    await flushPromises()
    await vm.save()                       // пустая форма — до сервера не доходит
    expect(service.createFaculty).not.toHaveBeenCalled()
    vm.form.name = 'Энергетика'
    await vm.save()
    await flushPromises()
    expect(service.createFaculty).toHaveBeenCalledWith(expect.objectContaining({ name: 'Энергетика' }))
    vm.openEdit(FACULTY)
    vm.form.name = 'Кибернетика и ИИ'
    await vm.save()
    await flushPromises()
    expect(service.updateFaculty).toHaveBeenCalledWith(1, expect.objectContaining({ name: 'Кибернетика и ИИ' }))
    vm.openCreate(); vm.closeModal()
    vm.askDelete(FACULTY)
    await confirmOpenDialog()
    expect(service.deleteFaculty).toHaveBeenCalledWith(1)
  })

  test('факультеты: ошибка сохранения показывается', async () => {
    service.createFaculty.mockRejectedValue(httpError(409, 'Факультет с таким названием уже есть'))
    const w = await open('/admin/faculties', 'superuser')
    const vm = vmOf(w, AdminFaculties)
    vm.openCreate()
    vm.form.name = 'Кибернетика'
    await vm.save()
    await flushPromises()
    expect(w.text()).toContain('уже есть')
  })

  test('пользователи: создание админа, правка, удаление', async () => {
    service.createFacultyAdmin.mockResolvedValue({ ...USERS.admin, id: 20 })
    service.updateUser.mockResolvedValue(USERS.admin)
    service.deleteUser.mockResolvedValue({})
    const w = await open('/admin/users', 'superuser')
    const vm = vmOf(w, AdminUsers)
    vm.openCreate()
    await flushPromises()
    await vm.save()
    expect(service.createFacultyAdmin).not.toHaveBeenCalled()
    Object.assign(vm.form, { username: 'newadm', email: 'n@example.com', password: 'Passw0rd-x', faculty_id: 1 })
    await vm.save()
    await flushPromises()
    expect(service.createFacultyAdmin).toHaveBeenCalled()
    vm.openEdit(USERS.admin)
    await vm.save()
    await flushPromises()
    expect(service.updateUser).toHaveBeenCalledWith(2, expect.any(Object))
    vm.closeModal()
    vm.askDelete(USERS.user)
    await confirmOpenDialog()
    expect(service.deleteUser).toHaveBeenCalledWith(9)
  })

  test('карточка: форма заявки открывается, валидируется и отправляется', async () => {
    service.createInquiry.mockResolvedValue({ message: 'Заявка отправлена' })
    const w = await open('/cards/1')
    const vm = vmOf(w, CardDetailView)
    vm.openForm()
    await flushPromises()
    await vm.submit()                    // пустая форма не отправляется
    expect(service.createInquiry).not.toHaveBeenCalled()
    Object.assign(vm.form, { name: 'Иван', email: 'i@example.com', message: 'Нужна разработка для склада' })
    await vm.submit()
    await flushPromises()
    expect(service.createInquiry).toHaveBeenCalledWith(1, expect.objectContaining({ name: 'Иван', email: 'i@example.com' }))
    vm.closeForm()
  })

  test('профиль: сохранение и отмена правки', async () => {
    api.put.mockResolvedValue({ data: { ...USERS.user, full_name: 'Новое Имя' } })
    const w = await open('/profile', 'user')
    const vm = vmOf(w, ProfileView)
    vm.form.full_name = 'Новое Имя'
    await vm.handleUpdate()
    await flushPromises()
    expect(api.put).toHaveBeenCalledWith('/users/me', expect.objectContaining({ full_name: 'Новое Имя' }))
    expect(useAuthStore().user.full_name).toBe('Новое Имя')
    vm.cancelEdit()
    api.put.mockRejectedValue(httpError(400, 'Email already registered'))
    await vm.handleUpdate()
    await flushPromises()
    expect(w.text()).toContain('Email already registered')
  })
})
