import { describe, expect, test, vi } from 'vitest'
import { defineComponent, h, nextTick, ref } from 'vue'
import { mount } from '@vue/test-utils'
import { freshPinia, httpError } from '../helpers'
import { useNotify } from '../../src/composables/useNotify'
import { useDialogA11y } from '../../src/composables/useDialogA11y'
import { useNotificationStore } from '../../src/stores/notifications'

describe('useNotify', () => {
  test('тосты четырёх типов и dismiss', () => {
    freshPinia()
    const notify = useNotify()
    const store = useNotificationStore()
    notify.success('a'); notify.error('b'); notify.warning('c'); notify.info('d', { title: 'T' })
    expect(store.toasts.map(t => t.type)).toEqual(['success', 'error', 'warning', 'info'])
    expect(store.toasts[3].title).toBe('T')
    notify.dismiss(store.toasts[0].id)
    expect(store.toasts).toHaveLength(3)
  })

  test('fail подставляет понятный текст ошибки', () => {
    freshPinia()
    const notify = useNotify()
    const store = useNotificationStore()
    notify.fail(httpError(409, 'Занято'), 'Не удалось удалить')
    notify.fail(new Error('boom'))
    notify.fail(null)
    expect(store.toasts.map(t => t.message)).toEqual(['Не удалось удалить: Занято', 'boom', 'Не удалось выполнить действие'])
  })

  test('confirm/alert/prompt открывают окна нужного вида', async () => {
    freshPinia()
    const notify = useNotify()
    const store = useNotificationStore()
    const c = notify.confirm({ title: 'C' })
    expect(store.dialog.kind).toBe('confirm')
    store.cancelDialog()
    expect(await c).toBe(false)
    const a = notify.alert({ title: 'A' })
    expect(store.dialog.kind).toBe('alert')
    await store.confirmDialog()
    await a
    const p = notify.prompt({ title: 'P' })
    expect(store.dialog.kind).toBe('prompt')
    store.cancelDialog()
    expect(await p).toBeNull()
  })
})

function makeDialog(options = {}) {
  const onEscape = vi.fn()
  const Comp = defineComponent({
    props: { active: { type: Object, default: null } },
    setup(props) {
      const panel = ref(null)
      useDialogA11y({ panel, active: props.active, onEscape, ...options })
      return () => h('div', { ref: panel, tabindex: -1, class: 'panel' }, [
        h('button', { class: 'first' }, 'one'),
        h('button', { class: 'second' }, 'two'),
        h('button', { class: 'dis', disabled: true }, 'off')
      ])
    }
  })
  return { Comp, onEscape }
}

const key = (k, extra = {}) => document.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true, ...extra }))

describe('useDialogA11y', () => {
  test('фокус внутрь, блокировка прокрутки, возврат фокуса и Esc', async () => {
    const opener = document.createElement('button')
    document.body.appendChild(opener)
    opener.focus()
    const { Comp, onEscape } = makeDialog()
    const wrapper = mount(Comp, { attachTo: document.body })
    await nextTick(); await nextTick()
    expect(document.activeElement.className).toBe('first')
    expect(document.body.classList.contains('modal-open')).toBe(true)
    key('Escape')
    expect(onEscape).toHaveBeenCalledTimes(1)
    wrapper.unmount()
    expect(document.body.classList.contains('modal-open')).toBe(false)
    expect(document.activeElement).toBe(opener)
    key('Escape')
    expect(onEscape).toHaveBeenCalledTimes(1)  // слушатель снят
  })

  test('Tab зациклен внутри окна, Shift+Tab — в обратную сторону', async () => {
    const { Comp } = makeDialog()
    const wrapper = mount(Comp, { attachTo: document.body })
    await nextTick(); await nextTick()
    const [first, second] = wrapper.findAll('button').map(b => b.element)
    second.focus()
    key('Tab')
    expect(document.activeElement).toBe(first)
    key('Tab', { shiftKey: true })
    expect(document.activeElement).toBe(second)
    document.body.focus()
    key('Tab')  // фокус вне окна — возвращается внутрь
    expect(wrapper.element.contains(document.activeElement)).toBe(true)
    key('a')    // прочие клавиши не трогаем
    wrapper.unmount()
  })

  test('в стеке окон Esc обрабатывает только верхнее', async () => {
    const a = makeDialog(); const b = makeDialog()
    const w1 = mount(a.Comp, { attachTo: document.body })
    await nextTick(); await nextTick()
    const w2 = mount(b.Comp, { attachTo: document.body })
    await nextTick(); await nextTick()
    key('Escape')
    expect(b.onEscape).toHaveBeenCalledTimes(1)
    expect(a.onEscape).not.toHaveBeenCalled()
    w2.unmount()
    key('Escape')
    expect(a.onEscape).toHaveBeenCalledTimes(1)
    w1.unmount()
  })

  test('initialFocus и режим active: окно открывается и закрывается по флагу', async () => {
    const active = ref(false)
    const { Comp } = makeDialog({ initialFocus: () => document.querySelector('.second') })
    const wrapper = mount(Comp, { props: { active }, attachTo: document.body })
    await nextTick()
    expect(document.body.classList.contains('modal-open')).toBe(false)
    active.value = true
    await nextTick(); await nextTick(); await nextTick()
    expect(document.body.classList.contains('modal-open')).toBe(true)
    expect(document.activeElement.className).toBe('second')
    active.value = false
    await nextTick(); await nextTick()
    expect(document.body.classList.contains('modal-open')).toBe(false)
    wrapper.unmount()
  })

  test('в окне без фокусируемых элементов Tab удерживает фокус на панели', async () => {
    const Empty = defineComponent({
      setup() {
        const panel = ref(null)
        useDialogA11y({ panel })
        return () => h('div', { ref: panel, tabindex: -1, class: 'empty' }, 'text')
      }
    })
    const wrapper = mount(Empty, { attachTo: document.body })
    await nextTick(); await nextTick()
    key('Tab')
    expect(document.activeElement).toBe(wrapper.element)
    wrapper.unmount()
  })
})
