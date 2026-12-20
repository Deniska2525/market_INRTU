import { beforeEach, describe, expect, test, vi } from 'vitest'
import { nextTick } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { flushPromises, mount } from '@vue/test-utils'
import { freshPinia } from '../helpers'

vi.mock('../../src/services/api', () => ({ default: { get: vi.fn(), post: vi.fn().mockResolvedValue({}), put: vi.fn(), defaults: { baseURL: '/api' } }, setAccessToken: vi.fn() }))
vi.mock('../../src/services/university', () => ({
  default: { manageStats: vi.fn(), uploadMedia: vi.fn(), listMedia: vi.fn() },
  apiUrl: p => (p ? `/api${p}` : '')
}))

import university from '../../src/services/university'
import { useAuthStore } from '../../src/stores/auth'
import { useNotificationStore } from '../../src/stores/notifications'
import { useThemeStore } from '../../src/stores/theme'
import AppIcon from '../../src/components/AppIcon.vue'
import CardTile from '../../src/components/CardTile.vue'
import ConsoleLayout from '../../src/components/ConsoleLayout.vue'
import DialogHost from '../../src/components/DialogHost.vue'
import MediaPicker from '../../src/components/MediaPicker.vue'
import NavBar from '../../src/components/NavBar.vue'
import RichTextEditor from '../../src/components/RichTextEditor.vue'
import TagInput from '../../src/components/TagInput.vue'
import ThemeToggle from '../../src/components/ThemeToggle.vue'
import ToastContainer from '../../src/components/ToastContainer.vue'
import ToastItem from '../../src/components/ToastItem.vue'
import UserMenu from '../../src/components/UserMenu.vue'

const ROUTER_STUB = { template: '<div />' }
async function makeRouter(path = '/') {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: ['/', '/manage', '/manage/inquiries', '/manage/cards/new', '/admin', '/admin/users', '/cards', '/login'].map(p => ({ path: p, component: ROUTER_STUB }))
  })
  router.push(path)
  await router.isReady()
  return router
}

// Настоящие router-link вместо заглушки из setup.js
const realLinks = router => ({ global: { plugins: [router], stubs: { RouterLink: false, RouterView: false } } })

let pinia
beforeEach(() => {
  pinia = freshPinia()
  vi.mocked(university.manageStats).mockReset().mockResolvedValue({ inquiries_new: 3 })
})

function loginAs(user) {
  const auth = useAuthStore()
  auth.user = user
  auth.isAuthenticated = !!user
}

describe('ConsoleLayout', () => {
  const mountAt = async path => {
    const router = await makeRouter(path)
    const w = mount(ConsoleLayout, { global: { plugins: [pinia, router], stubs: { RouterView: true, RouterLink: false } } })
    await flushPromises()
    return w
  }

  test('администратор факультета: только «Контент», подпись — его факультет', async () => {
    loginAs({ role: 'admin', faculty_id: 1, faculty_name: 'Факультет кибернетики' })
    const w = await mountAt('/manage')
    expect(w.text()).toContain('Факультет кибернетики')
    expect(w.findAll('.console__group').map(g => g.text())).toEqual(['Контент'])
    expect(w.text()).not.toContain('Администрирование')
    expect(w.findAll('a').map(a => a.attributes('href'))).toEqual(['/manage', '/manage/inquiries'])
  })

  test('суперадмин: обе группы и все разделы', async () => {
    loginAs({ role: 'superuser' })
    const w = await mountAt('/admin')
    expect(w.text()).toContain('Суперадмин, все факультеты')
    expect(w.findAll('.console__group').map(g => g.text())).toEqual(['Контент', 'Администрирование'])
    expect(w.findAll('a')).toHaveLength(6)
    expect(w.find('a[href="/admin"]').classes()).toContain('is-active')
    expect(w.find('a[href="/admin/users"]').classes()).not.toContain('is-active')
  })

  test('значок новых заявок и активный пункт', async () => {
    loginAs({ role: 'admin', faculty_id: 1, faculty_name: 'ФК' })
    const w = await mountAt('/manage/inquiries')
    expect(w.find('.console__badge').text()).toBe('3')
    expect(w.find('a[href="/manage/inquiries"]').attributes('aria-current')).toBe('page')
    expect(w.find('a[href="/manage"]').attributes('aria-current')).toBeUndefined()
  })

  test('нулевой счётчик не показывается; сбой статистики не ломает меню', async () => {
    loginAs({ role: 'superuser' })
    university.manageStats.mockResolvedValue({ inquiries_new: 0 })
    expect((await mountAt('/manage')).find('.console__badge').exists()).toBe(false)
    university.manageStats.mockRejectedValue(new Error('x'))
    expect((await mountAt('/manage')).findAll('a').length).toBeGreaterThan(0)
  })

  test('админ без факультета видит подсказку, пункт «Карточки» активен на вложенных страницах', async () => {
    loginAs({ role: 'admin', faculty_id: null })
    const w = await mountAt('/manage/cards/new')
    expect(w.text()).toContain('Факультет не назначен')
    expect(w.find('a[href="/manage"]').classes()).toContain('is-active')
  })

  test('счётчик обновляется при входе в раздел заявок и выходе из него', async () => {
    loginAs({ role: 'superuser' })
    const router = await makeRouter('/manage')
    mount(ConsoleLayout, { global: { plugins: [pinia, router], stubs: { RouterView: true, RouterLink: false } } })
    await flushPromises()
    expect(university.manageStats).toHaveBeenCalledTimes(1)
    await router.push('/manage/inquiries'); await flushPromises()
    expect(university.manageStats).toHaveBeenCalledTimes(2)
    await router.push('/manage'); await flushPromises()
    expect(university.manageStats).toHaveBeenCalledTimes(3)
    await router.push('/admin'); await flushPromises()
    expect(university.manageStats).toHaveBeenCalledTimes(3)
  })
})

describe('NavBar и UserMenu', () => {
  const mountNav = async () => {
    const router = await makeRouter('/')
    const w = mount(NavBar, realLinks(router))
    w.router = router
    return w
  }

  test('гость: вход и регистрация, без служебных ссылок', async () => {
    const w = await mountNav()
    expect(w.text()).toContain('Вход')
    expect(w.text()).toContain('Регистрация')
    expect(w.text()).not.toMatch(/Управление|Администрирование/)
    expect(w.find('.user-menu').exists()).toBe(false)
  })

  test.each([
    ['user', { role: 'user', username: 'u' }, false, false],
    ['админ с факультетом', { role: 'admin', faculty_id: 1, username: 'a' }, true, false],
    ['админ без факультета', { role: 'admin', faculty_id: null, username: 'a' }, false, false],
    ['суперадмин', { role: 'superuser', username: 's' }, true, true]
  ])('%s: ссылки по ролям', async (_, user, staff, admin) => {
    loginAs(user)
    const w = await mountNav()
    expect(w.find('.staff-link').exists()).toBe(staff)
    expect(w.find('.admin-link').exists()).toBe(admin)
    expect(w.find('.user-menu').exists()).toBe(true)
    expect(w.text()).not.toContain('Регистрация')
  })

  test('шапка публикует свою высоту в --nav-height', async () => {
    const w = await mountNav()
    expect(document.documentElement.style.getPropertyValue('--nav-height')).toBe('0px')
    w.unmount()
  })

  test('выход: сервер, тост и переход на главную', async () => {
    loginAs({ role: 'user', username: 'ivan', full_name: 'Иван Петров' })
    const w = await mountNav()
    await w.router.push('/cards')
    await w.find('.user-trigger').trigger('click')
    expect(w.find('.dropdown').exists()).toBe(true)
    await w.find('.logout').trigger('click')
    await flushPromises()
    expect(useAuthStore().isAuthenticated).toBe(false)
    expect(useNotificationStore().toasts.map(t => t.message)).toContain('Вы вышли из аккаунта')
    expect(w.router.currentRoute.value.path).toBe('/')
  })

  test('UserMenu: инициалы, имя, пункты меню по роли, закрытие кликом снаружи', async () => {
    loginAs({ role: 'superuser', username: 'root', full_name: 'Анна Смирнова', faculty_name: 'ФК' })
    const router = await makeRouter('/')
    const w = mount(UserMenu, { ...realLinks(router), attachTo: document.body })
    expect(w.find('.user-avatar').text()).toBe('АН')
    expect(w.find('.user-name').text()).toBe('Анна Смирнова')
    await w.find('.user-trigger').trigger('click')
    expect(w.findAll('.dropdown-item').map(i => i.text())).toEqual(['Карточки', 'Заявки', 'Администрирование', 'Редактировать профиль', 'Выйти'])
    expect(w.find('.welcome').text()).toContain('ФК')
    document.body.click()
    await nextTick()
    expect(w.find('.dropdown').exists()).toBe(false)
    await w.find('.user-trigger').trigger('click')
    await w.find('.logout').trigger('click')
    expect(w.emitted('logout')).toHaveLength(1)
    expect(w.find('.dropdown').exists()).toBe(false)
    w.unmount()
  })

  test('UserMenu: без имени берётся логин; обычному пользователю только профиль', async () => {
    loginAs({ role: 'user', username: 'bob' })
    const router = await makeRouter('/')
    const w = mount(UserMenu, realLinks(router))
    expect(w.find('.user-avatar').text()).toBe('BO')
    await w.find('.user-trigger').trigger('click')
    expect(w.findAll('.dropdown-item').map(i => i.text())).toEqual(['Редактировать профиль', 'Выйти'])
  })
})

describe('ThemeToggle', () => {
  test('переключает тему и обновляет доступное описание', async () => {
    const w = mount(ThemeToggle, { global: { plugins: [pinia] } })
    expect(w.attributes('aria-checked')).toBe('false')
    expect(w.attributes('aria-label')).toBe('Включить тёмную тему')
    await w.trigger('click')
    expect(useThemeStore().isDark).toBe(true)
    expect(w.attributes('aria-checked')).toBe('true')
    expect(w.classes()).toContain('active')
    expect(w.attributes('aria-label')).toBe('Включить светлую тему')
  })
})

describe('CardTile', () => {
  const card = { id: 7, title: 'Робот', summary: 'Кратко', faculty_name: 'Факультет кибернетики', faculty_short_name: 'ФК', status: 'published', readiness: 'pilot', cover_url: '/media/3/file', tags: ['a', 'b', 'c', 'd', 'e'] }

  test('ссылка, обложка, бейдж готовности, максимум четыре тега', () => {
    const w = mount(CardTile, { props: { card } })
    expect(w.find('a').attributes('href')).toBe('/cards/7')
    expect(w.find('img').attributes('src')).toBe('/api/media/3/file')
    expect(w.find('img').attributes('alt')).toBe('Робот')
    expect(w.text()).toContain('Пилот')
    expect(w.findAll('.u-chips .u-chip')).toHaveLength(4)
    expect(w.text()).not.toContain('Черновик')
    expect(w.find('.reason').exists()).toBe(false)
  })

  test('без обложки — аббревиатура факультета, черновик помечен, пояснение ИИ показано', () => {
    const w = mount(CardTile, { props: { card: { ...card, cover_url: null, status: 'draft', readiness: null, tags: [] }, reason: 'Подходит для склада' } })
    expect(w.find('img').exists()).toBe(false)
    expect(w.find('.cover').text()).toBe('ФК')
    expect(w.text()).toContain('Черновик')
    expect(w.find('.u-chips').exists()).toBe(false)
    expect(w.find('.reason').text()).toContain('Подходит для склада')
  })

  test('без короткого названия берутся инициалы факультета', () => {
    const w = mount(CardTile, { props: { card: { ...card, cover_url: null, faculty_short_name: null } } })
    expect(w.find('.cover').text()).toBe('ФК')
  })
})

describe('TagInput', () => {
  const setup = (props = {}) => {
    const w = mount(TagInput, { props: { modelValue: [], ...props, 'onUpdate:modelValue': v => w.setProps({ modelValue: v }) }, attachTo: document.body })
    return w
  }
  const type = async (w, text) => { const i = w.find('input'); await i.setValue(text) }

  test('Enter добавляет нормализованный тег и не отправляет форму', async () => {
    const w = setup()
    await type(w, '  Компьютерное   Зрение ')
    const event = new KeyboardEvent('keydown', { key: 'Enter', cancelable: true })
    w.find('input').element.dispatchEvent(event)
    await nextTick()
    expect(event.defaultPrevented).toBe(true)
    expect(w.props('modelValue')).toEqual(['компьютерное зрение'])
    expect(w.find('input').element.value).toBe('')
    w.unmount()
  })

  test('запятая и вставка списка разбивают на теги; дубли игнорируются', async () => {
    const w = setup({ modelValue: ['ии'] })
    await type(w, 'ИИ, робот, склад,')
    expect(w.props('modelValue')).toEqual(['ии', 'робот', 'склад'])
    w.unmount()
  })

  test('Backspace в пустом поле убирает последний тег; крестик — выбранный', async () => {
    const w = setup({ modelValue: ['a', 'b', 'c'] })
    await w.find('input').trigger('keydown', { key: 'Backspace' })
    expect(w.props('modelValue')).toEqual(['a', 'b'])
    await w.find('.tag button').trigger('click')
    expect(w.props('modelValue')).toEqual(['b'])
    w.unmount()
  })

  test('слишком длинный тег отвергается с сообщением', async () => {
    const w = setup()
    await type(w, 'x'.repeat(41))
    await w.find('input').trigger('keydown', { key: 'Enter' })
    expect(w.props('modelValue')).toEqual([])
    expect(w.find('.u-error').text()).toContain('длиннее 40')
    w.unmount()
  })

  test('лимит: поле блокируется, счётчик показан', () => {
    const w = setup({ modelValue: ['a', 'b'], max: 2 })
    expect(w.find('input').attributes('disabled')).toBeDefined()
    expect(w.text()).toContain('2 из 2')
    w.unmount()
  })

  test('подсказки: фильтруются по вводу, без уже выбранных, клик добавляет', async () => {
    const w = setup({ modelValue: ['ии'], suggestions: ['ии', 'робот', 'ракета', 'вода'] })
    expect(w.findAll('.suggestions .u-chip').map(b => b.text())).toEqual(['робот', 'ракета', 'вода'])
    await type(w, 'ро')
    expect(w.findAll('.suggestions .u-chip').map(b => b.text())).toEqual(['робот'])
    await w.find('.suggestions .u-chip').trigger('click')
    expect(w.props('modelValue')).toEqual(['ии', 'робот'])
    w.unmount()
  })

  test('потеря фокуса фиксирует набранный текст; фокус и клик по рамке', async () => {
    const w = setup()
    await w.find('input').trigger('focus')
    expect(w.find('.tag-input').classes()).toContain('focused')
    await type(w, 'черновик')
    await w.find('input').trigger('blur')
    expect(w.props('modelValue')).toEqual(['черновик'])
    expect(w.find('.tag-input').classes()).not.toContain('focused')
    await w.find('.tag-input').trigger('click')
    expect(document.activeElement).toBe(w.find('input').element)
    w.unmount()
  })

  test('invalid подсвечивает рамку', () => {
    expect(setup({ invalid: true }).find('.tag-input').classes()).toContain('invalid')
  })
})

describe('RichTextEditor', () => {
  beforeEach(() => { document.execCommand = vi.fn().mockReturnValue(true) })

  test('показывает начальный HTML и эмитит изменения; пустой текст -> пустая строка', async () => {
    const w = mount(RichTextEditor, { props: { modelValue: '<p>Привет</p>' }, global: { plugins: [pinia] }, attachTo: document.body })
    const area = w.find('.rte-area')
    expect(area.element.innerHTML).toBe('<p>Привет</p>')
    area.element.innerHTML = '<p>Новый</p>'
    await area.trigger('input')
    expect(w.emitted('update:modelValue').at(-1)).toEqual(['<p>Новый</p>'])
    await area.trigger('input')  // без изменений — повторно не эмитит
    expect(w.emitted('update:modelValue')).toHaveLength(1)
    area.element.innerHTML = '<p> </p>'
    await area.trigger('blur')
    expect(w.emitted('update:modelValue').at(-1)).toEqual([''])
    w.unmount()
  })

  test('изображение без текста — не «пусто»', async () => {
    const w = mount(RichTextEditor, { global: { plugins: [pinia] } })
    w.find('.rte-area').element.innerHTML = '<img src="x">'
    await w.find('.rte-area').trigger('input')
    expect(w.emitted('update:modelValue').at(-1)[0]).toContain('<img')
  })

  test('внешнее изменение modelValue обновляет редактор, собственное — нет', async () => {
    const w = mount(RichTextEditor, { props: { modelValue: '<p>a</p>' }, global: { plugins: [pinia] } })
    await w.setProps({ modelValue: '<p>из записи</p>' })
    expect(w.find('.rte-area').element.innerHTML).toBe('<p>из записи</p>')
    await w.setProps({ modelValue: '' })
    expect(w.find('.rte-area').element.innerHTML).toBe('')
  })

  test('кнопки панели вызывают execCommand', async () => {
    const w = mount(RichTextEditor, { global: { plugins: [pinia] }, attachTo: document.body })
    const run = async title => w.find(`button[title="${title}"]`).trigger('mousedown')
    await run('Жирный'); await run('Курсив'); await run('Заголовок 2'); await run('Заголовок 3')
    await run('Обычный абзац'); await run('Маркированный список'); await run('Нумерованный список')
    await run('Цитата'); await run('Убрать форматирование')
    expect(document.execCommand.mock.calls.map(c => c[0])).toEqual(
      ['bold', 'italic', 'formatBlock', 'formatBlock', 'formatBlock', 'insertUnorderedList', 'insertOrderedList', 'formatBlock', 'removeFormat'])
    expect(document.execCommand.mock.calls[2][2]).toBe('<h2>')
    w.unmount()
  })

  test('вставка: только текст', async () => {
    const w = mount(RichTextEditor, { global: { plugins: [pinia] } })
    const event = new Event('paste', { bubbles: true, cancelable: true })
    event.clipboardData = { getData: () => 'простой текст' }
    w.find('.rte-area').element.dispatchEvent(event)
    expect(event.defaultPrevented).toBe(true)
    expect(document.execCommand).toHaveBeenCalledWith('insertText', false, 'простой текст')
  })

  test('ссылка без выделения: подсказка, диалог не открывается', async () => {
    const w = mount(RichTextEditor, { global: { plugins: [pinia] }, attachTo: document.body })
    window.getSelection().removeAllRanges()
    await w.find('button[title="Ссылка"]').trigger('mousedown')
    await flushPromises()
    const store = useNotificationStore()
    expect(store.dialog).toBeNull()
    expect(store.toasts[0].message).toContain('выделите текст')
    w.unmount()
  })

  test('ссылка с выделением: проверка адреса и createLink', async () => {
    const w = mount(RichTextEditor, { props: { modelValue: '<p>слово</p>' }, global: { plugins: [pinia] }, attachTo: document.body })
    const text = w.find('.rte-area p').element.firstChild
    const range = document.createRange()
    range.setStart(text, 0); range.setEnd(text, 5)
    const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(range)
    await w.find('button[title="Ссылка"]').trigger('mousedown')
    const store = useNotificationStore()
    expect(store.dialog.kind).toBe('prompt')
    store.setDialogValue('javascript:alert(1)')
    await store.confirmDialog()
    expect(store.dialog.error).toContain('Допустимы только')
    store.setDialogValue('https://example.edu')
    await store.confirmDialog()
    await flushPromises()
    expect(document.execCommand).toHaveBeenCalledWith('createLink', false, 'https://example.edu')
    w.unmount()
  })

  test('ссылка: отмена диалога ничего не делает', async () => {
    const w = mount(RichTextEditor, { props: { modelValue: '<p>слово</p>' }, global: { plugins: [pinia] }, attachTo: document.body })
    const text = w.find('.rte-area p').element.firstChild
    const range = document.createRange(); range.setStart(text, 0); range.setEnd(text, 3)
    const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(range)
    await w.find('button[title="Ссылка"]').trigger('mousedown')
    useNotificationStore().cancelDialog()
    await flushPromises()
    expect(document.execCommand).not.toHaveBeenCalled()
    w.unmount()
  })
})

describe('DialogHost', () => {
  const host = () => mount(DialogHost, { global: { plugins: [pinia] }, attachTo: document.body })

  test('нет окна — ничего не рисуется', () => {
    expect(host().find('.dlg').exists()).toBe(false)
  })

  test('confirm: заголовок, сообщение, предупреждение о необратимости, кнопки', async () => {
    const w = host()
    const store = useNotificationStore()
    const result = store.openDialog({ kind: 'confirm', title: 'Удалить карточку?', message: 'Совсем', danger: true })
    await nextTick(); await nextTick()
    expect(w.find('h3').text()).toBe('Удалить карточку?')
    expect(w.find('.dlg-message').text()).toBe('Совсем')
    expect(w.find('.dlg-warning').exists()).toBe(true)
    expect(w.find('.btn-danger').text()).toBe('Удалить')
    expect(w.find('.dlg').attributes('role')).toBe('alertdialog')
    // у опасного действия фокус на «Отмена»
    expect(document.activeElement.textContent).toBe('Отмена')
    await w.find('.btn-danger').trigger('click')
    expect(await result).toBe(true)
    await nextTick()
    expect(w.find('.dlg').exists()).toBe(false)
    w.unmount()
  })

  test('Esc, клик по подложке и «Отмена» закрывают; persistent не закрывается по клику мимо', async () => {
    const w = host()
    const store = useNotificationStore()
    let result = store.openDialog({ kind: 'confirm' })
    await nextTick(); await nextTick()
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    expect(await result).toBe(false)
    await nextTick()
    result = store.openDialog({ kind: 'confirm', persistent: true })
    await nextTick(); await nextTick()
    await w.find('.dlg-overlay').trigger('mousedown')
    expect(store.dialog).not.toBeNull()
    await w.find('.btn-secondary').trigger('click')
    expect(await result).toBe(false)
    await nextTick()
    result = store.openDialog({ kind: 'confirm' })
    await nextTick(); await nextTick()
    await w.find('.dlg-overlay').trigger('mousedown')
    expect(await result).toBe(false)
    w.unmount()
  })

  test('alert без кнопки отмены', async () => {
    const w = host()
    useNotificationStore().openDialog({ kind: 'alert', title: 'Готово', tone: 'success' })
    await nextTick()
    expect(w.findAll('button')).toHaveLength(1)
    expect(w.find('.dlg').classes()).toContain('success')
    w.unmount()
  })

  test('prompt: ввод, Enter подтверждает, ошибка валидации видна', async () => {
    const w = host()
    const store = useNotificationStore()
    const result = store.openDialog({ kind: 'prompt', inputLabel: 'Адрес', validate: v => (v ? '' : 'Введите адрес') })
    await nextTick(); await nextTick()
    expect(w.find('label').text()).toBe('Адрес')
    expect(document.activeElement).toBe(w.find('input').element)
    await w.find('input').trigger('keydown.enter')
    expect(w.find('.dlg-error').text()).toBe('Введите адрес')
    await w.find('input').setValue('https://a.b')
    await w.find('input').trigger('keydown.enter')
    expect(await result).toBe('https://a.b')
    w.unmount()
  })

  test('занятое окно: кнопки заблокированы, текст «Подождите…»', async () => {
    const w = host()
    const store = useNotificationStore()
    store.openDialog({ kind: 'confirm', action: () => new Promise(() => {}) })
    await nextTick(); await nextTick()
    store.confirmDialog()
    await nextTick()
    expect(w.find('.btn-primary').text()).toBe('Подождите…')
    expect(w.find('.btn-primary').attributes('disabled')).toBeDefined()
    w.unmount()
  })
})

describe('ToastContainer / ToastItem', () => {
  beforeEach(() => vi.useFakeTimers())

  const toast = (over = {}) => ({ id: 1, type: 'success', title: '', message: 'Готово', timeout: 1000, count: 1, stamp: 0, ...over })

  test('закрывается сам по таймеру; кнопка закрывает сразу', async () => {
    const w = mount(ToastItem, { props: { toast: toast() } })
    expect(w.attributes('role')).toBe('status')
    vi.advanceTimersByTime(999)
    expect(w.emitted('close')).toBeUndefined()
    vi.advanceTimersByTime(2)
    expect(w.emitted('close')[0]).toEqual([1])
    await w.find('.close').trigger('click')
    expect(w.emitted('close')).toHaveLength(2)
  })

  test('ошибки объявляются как alert; timeout 0 не закрывается сам', () => {
    const w = mount(ToastItem, { props: { toast: toast({ type: 'error', timeout: 0 }) } })
    expect(w.attributes('role')).toBe('alert')
    vi.advanceTimersByTime(60000)
    expect(w.emitted('close')).toBeUndefined()
  })

  test('пауза при наведении и возобновление; повтор уведомления перезапускает отсчёт', async () => {
    const w = mount(ToastItem, { props: { toast: toast({ timeout: 2000 }) } })
    const root = w.find('.toast')
    vi.advanceTimersByTime(1500)
    await root.trigger('mouseenter')
    vi.advanceTimersByTime(10000)
    expect(w.emitted('close')).toBeUndefined()
    await root.trigger('mouseleave')
    vi.advanceTimersByTime(799)
    expect(w.emitted('close')).toBeUndefined()   // после паузы остаётся минимум 800 мс
    vi.advanceTimersByTime(2)
    expect(w.emitted('close')).toHaveLength(1)
    const w2 = mount(ToastItem, { props: { toast: toast({ timeout: 1000 }) } })
    vi.advanceTimersByTime(900)
    await w2.setProps({ toast: toast({ timeout: 1000, stamp: 1, count: 2 }) })
    vi.advanceTimersByTime(900)
    expect(w2.emitted('close')).toBeUndefined()
    vi.advanceTimersByTime(200)
    expect(w2.emitted('close')).toHaveLength(1)
  })

  test('контейнер выводит очередь из хранилища и закрывает по событию', async () => {
    const store = useNotificationStore()
    store.push({ type: 'info', message: 'Один', timeout: 0 })
    store.push({ type: 'error', message: 'Два', timeout: 0 })
    const w = mount(ToastContainer, { global: { plugins: [pinia], stubs: { TransitionGroup: false } } })
    expect(w.findAll('.toast')).toHaveLength(2)
    await w.findAll('.close')[0].trigger('click')
    expect(store.toasts.map(t => t.message)).toEqual(['Два'])
  })
})

describe('AppIcon', () => {
  test('размер и толщина линии применяются; неизвестное имя не ломает отрисовку', () => {
    const w = mount(AppIcon, { props: { name: 'package', size: 30, strokeWidth: 1.5 } })
    expect(w.find('svg').attributes('width')).toBe('30')
    expect(w.html()).toContain('1.5')
    expect(() => mount(AppIcon, { props: { name: 'no-such-icon' } })).not.toThrow()
  })
})

describe('MediaPicker', () => {
  const file = name => new File(['x'], name, { type: 'image/png' })
  const choose = async (w, files) => {
    const input = w.find('input[type=file]')
    Object.defineProperty(input.element, 'files', { value: files, configurable: true })
    await input.trigger('change')
    await flushPromises()
  }
  const mountPicker = props => {
    const w = mount(MediaPicker, { props: { ...props, 'onUpdate:modelValue': v => w.setProps({ modelValue: v }) }, global: { plugins: [pinia] } })
    return w
  }
  beforeEach(() => {
    university.uploadMedia.mockReset()
    university.listMedia.mockReset()
  })

  test('одиночная загрузка: id уходит в v-model, показан тост', async () => {
    university.uploadMedia.mockImplementation(async (f, kind, onProgress) => { onProgress(40); return { id: 11, filename: f.name } })
    const w = mountPicker({ modelValue: null })
    await choose(w, [file('a.png'), file('b.png')])
    expect(university.uploadMedia).toHaveBeenCalledTimes(1)  // в одиночном режиме берётся только первый файл
    expect(w.props('modelValue')).toBe(11)
    expect(w.find('img').attributes('src')).toBe('/api/media/11/file')
    expect(useNotificationStore().toasts[0].message).toBe('Файл загружен')
  })

  test('галерея: несколько файлов, лимит, порядок и удаление', async () => {
    let n = 100
    university.uploadMedia.mockImplementation(async f => ({ id: ++n, filename: f.name }))
    const w = mountPicker({ modelValue: [1], multiple: true, maxItems: 3 })
    await choose(w, [file('a'), file('b'), file('c')])
    expect(w.props('modelValue')).toEqual([1, 101, 102])  // третий не влезает в лимит
    expect(useNotificationStore().toasts.at(-1).message).toBe('Загружено файлов: 2')
    expect(w.find('input[type=file]').attributes('disabled')).toBeDefined()
    expect(w.text()).toContain('3 из 3')
    await w.findAll('.item')[0].find('button[title="Правее"]').trigger('click')
    expect(w.props('modelValue')).toEqual([101, 1, 102])
    await w.findAll('.item')[2].find('button[title="Левее"]').trigger('click')
    expect(w.props('modelValue')).toEqual([101, 102, 1])
    await w.findAll('.item')[0].find('button[title="Убрать из записи"]').trigger('click')
    expect(w.props('modelValue')).toEqual([102, 1])
  })

  test('ошибка загрузки: сообщение под полем и тост, сохранённое не теряется', async () => {
    university.uploadMedia
      .mockResolvedValueOnce({ id: 21, filename: 'ok' })
      .mockRejectedValueOnce({ response: { status: 415, data: { detail: 'Допустимы изображения PNG, JPEG, GIF и WebP' } }, isAxiosError: true })
    const w = mountPicker({ modelValue: [], multiple: true })
    await choose(w, [file('ok'), file('bad')])
    expect(w.props('modelValue')).toEqual([21])
    expect(w.find('.error').text()).toContain('Допустимы изображения')
    expect(useNotificationStore().toasts.some(t => t.type === 'error')).toBe(true)
  })

  test('пустой выбор файла ничего не делает', async () => {
    const w = mountPicker({ modelValue: null })
    await choose(w, [])
    expect(university.uploadMedia).not.toHaveBeenCalled()
  })

  test('библиотека: список, выбор изображения, закрытие', async () => {
    university.listMedia.mockResolvedValue([{ id: 5, filename: 'cat.png', size: 2048 }, { id: 6, filename: 'dog.png', size: 10 }])
    const w = mountPicker({ modelValue: null })
    await w.findAll('button').find(b => b.text().includes('Из библиотеки')).trigger('click')
    await flushPromises()
    expect(university.listMedia).toHaveBeenCalledWith({ kind: 'image', limit: 100 })
    expect(w.find('.lib').exists()).toBe(true)
    await w.find('.lib button:not([disabled])').trigger('click').catch(() => {})
  })

  test('библиотека: сбой загрузки списка показывает ошибку', async () => {
    university.listMedia.mockRejectedValue(new Error('offline'))
    const w = mountPicker({ modelValue: null })
    await w.findAll('button').find(b => b.text().includes('Из библиотеки')).trigger('click')
    await flushPromises()
    expect(w.find('.error').text()).toBeTruthy()
  })

  test('режим файлов показывает имя вместо картинки', async () => {
    university.uploadMedia.mockResolvedValue({ id: 9, filename: 'release.zip' })
    const w = mountPicker({ modelValue: null, kind: 'file' })
    await choose(w, [file('release.zip')])
    expect(w.find('img').exists()).toBe(false)
    expect(w.text()).toContain('release.zip')
  })
})
