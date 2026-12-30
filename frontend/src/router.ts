import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

declare module 'vue-router' {
  interface RouteMeta {
    public?: boolean
    title?: string
  }
}

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', component: () => import('@/views/LoginView.vue'), meta: { public: true, title: 'Đăng nhập' } },
    { path: '/', component: () => import('@/views/DashboardView.vue'), meta: { title: 'Tổng quan' } },
    { path: '/control', component: () => import('@/views/ControlView.vue'), meta: { title: 'Điều khiển' } },
    { path: '/alerts', component: () => import('@/views/AlertsView.vue'), meta: { title: 'Cảnh báo' } },
    { path: '/history', component: () => import('@/views/HistoryView.vue'), meta: { title: 'Lịch sử' } },
    { path: '/settings', component: () => import('@/views/SettingsView.vue'), meta: { title: 'Cài đặt' } },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach((to) => {
  const auth = useAuthStore()
  if (!to.meta.public && !auth.isAuthenticated) {
    return { path: '/login', query: to.fullPath !== '/' ? { redirect: to.fullPath } : {} }
  }
  if (to.path === '/login' && auth.isAuthenticated) return { path: '/' }
})

router.afterEach((to) => {
  document.title = to.meta.title ? `${to.meta.title} · Smart Home` : 'Smart Home'
})
