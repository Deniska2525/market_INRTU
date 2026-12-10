<template>
  <div class="console">
    <aside class="console__side">
      <div class="console__scope">
        <div class="console__scope-title">Панель управления</div>
        <div class="console__scope-sub">{{ scopeLabel }}</div>
      </div>

      <nav class="console__nav" aria-label="Разделы управления">
        <div v-for="group in groups" :key="group.title">
          <p class="console__group">{{ group.title }}</p>
          <ul class="console__list">
            <li v-for="item in group.items" :key="item.to">
              <router-link
                :to="item.to"
                class="console__link"
                :class="{ 'is-active': isActive(item) }"
                :aria-current="isActive(item) ? 'page' : undefined"
              >
                <AppIcon :name="item.icon" :size="18" />
                <span>{{ item.label }}</span>
                <span v-if="item.badge" class="console__badge" :title="`Новых: ${item.badge}`">{{ item.badge }}</span>
              </router-link>
            </li>
          </ul>
        </div>
      </nav>
    </aside>

    <section class="console__main">
      <router-view />
    </section>
  </div>
</template>

<script setup>
import { computed, ref, watch, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import AppIcon from './AppIcon.vue'
import { useAuthStore } from '../stores/auth'
import universityService from '../services/university'

const route = useRoute()
const authStore = useAuthStore()
const newInquiries = ref(0)

const scopeLabel = computed(() =>
  authStore.isSuperuser ? 'Суперадмин, все факультеты' : (authStore.facultyName || 'Факультет не назначен')
)

const groups = computed(() => {
  const list = [
    {
      title: 'Контент',
      items: [
        { to: '/manage', label: 'Карточки', icon: 'package', match: (p) => p === '/manage' || p.startsWith('/manage/cards') },
        { to: '/manage/inquiries', label: 'Заявки', icon: 'inbox', badge: newInquiries.value, match: (p) => p.startsWith('/manage/inquiries') }
      ]
    }
  ]
  if (authStore.isSuperuser) {
    list.push({
      title: 'Администрирование',
      items: [
        { to: '/admin', label: 'Обзор', icon: 'bar-chart', match: (p) => p === '/admin' },
        { to: '/admin/faculties', label: 'Факультеты', icon: 'landmark', match: (p) => p.startsWith('/admin/faculties') },
        { to: '/admin/users', label: 'Пользователи', icon: 'users', match: (p) => p.startsWith('/admin/users') },
        { to: '/admin/tags', label: 'Теги', icon: 'tag', match: (p) => p.startsWith('/admin/tags') }
      ]
    })
  }
  return list
})

function isActive(item) {
  return item.match(route.path.replace(/\/+$/, '') || '/')
}

// Счётчик новых заявок рядом с пунктом меню; обновляем при входе в раздел заявок и выходе из него
async function loadBadge() {
  try {
    const stats = await universityService.manageStats()
    newInquiries.value = stats?.inquiries_new || 0
  } catch (e) { /* счётчик не критичен */ }
}

onMounted(loadBadge)
watch(() => route.path, (to, from) => {
  if (to.startsWith('/manage/inquiries') || from.startsWith('/manage/inquiries')) loadBadge()
})
</script>
