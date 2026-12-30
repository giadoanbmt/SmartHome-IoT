<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, RouterView, useRoute } from 'vue-router'
import AppIcon from '@/components/AppIcon.vue'
import { useAlertStore } from '@/stores/alerts'
import { useAuthStore } from '@/stores/auth'
import { useDeviceStore } from '@/stores/devices'
import { useToastStore } from '@/stores/toast'
import { fmtAgo } from '@/utils/format'

const route = useRoute()
const auth = useAuthStore()
const store = useDeviceStore()
const toast = useToastStore()
const alerts = useAlertStore()

const NAV = [
  { to: '/', label: 'Tổng quan', icon: 'dashboard' },
  { to: '/control', label: 'Điều khiển', icon: 'sliders' },
  { to: '/history', label: 'Lịch sử', icon: 'chart' },
  { to: '/alerts', label: 'Cảnh báo', icon: 'bell' },
  { to: '/settings', label: 'Cài đặt', icon: 'gear' },
] as const

const conn = computed(() => {
  if (store.wsStatus === 'open') {
    const d = store.current
    if (!d) return { tone: 'warning', text: 'Chưa có thiết bị', live: false }
    return d.online
      ? { tone: 'success', text: 'Trực tuyến', live: true }
      : { tone: 'danger', text: 'Mất kết nối', live: false }
  }
  if (store.wsStatus === 'reconnecting') return { tone: 'warning', text: 'Đang nối lại máy chủ…', live: false }
  return { tone: 'info', text: 'Đang kết nối…', live: false }
})
const deviceList = computed(() => Object.values(store.devices).sort((a, b) => a.id.localeCompare(b.id)))
function onPick(e: Event): void {
  store.select((e.target as HTMLSelectElement).value)
}
const unack = computed(() => alerts.unacknowledged.length)
const initials = computed(() => (auth.user?.username ?? '?').slice(0, 2).toUpperCase())
</script>

<template>
  <RouterView v-if="route.meta.public" />
  <div v-else class="shell">
    <aside class="sidebar">
      <RouterLink to="/" class="brand">
        <span class="logo"><AppIcon name="home" :size="20" /></span>
        <span>
          <strong>Smart Home</strong>
          <span class="brand-sub">IoT Control Center</span>
        </span>
      </RouterLink>

      <nav class="nav" aria-label="Điều hướng chính">
        <RouterLink v-for="n in NAV" :key="n.to" :to="n.to" class="nav-item">
          <AppIcon :name="n.icon" />
          <span class="nav-label">{{ n.label }}</span>
          <span v-if="n.to === '/alerts' && unack" class="count" :aria-label="`${unack} chưa xác nhận`">{{ unack }}</span>
        </RouterLink>
      </nav>

      <div class="side-foot">
        <div class="device-mini">
          <div class="row">
            <AppIcon name="cpu" :size="18" />
            <select
              v-if="deviceList.length > 1"
              class="device-pick mono small"
              aria-label="Chọn thiết bị"
              :value="store.current?.id"
              @change="onPick"
            >
              <option v-for="d in deviceList" :key="d.id" :value="d.id">{{ d.id }}{{ d.online ? '' : ' (offline)' }}</option>
            </select>
            <span v-else class="mono small">{{ store.current?.id ?? 'esp32' }}</span>
          </div>
          <span class="badge" :class="[`tone-${conn.tone}`, { live: conn.live }]" aria-live="polite">{{ conn.text }}</span>
          <span v-if="store.current?.last_seen_at" class="small faint">Dữ liệu {{ fmtAgo(store.current.last_seen_at) }}</span>
        </div>
        <div class="user row">
          <span class="avatar" aria-hidden="true">{{ initials }}</span>
          <span class="user-text">
            <strong class="small">{{ auth.user?.username }}</strong>
            <span class="faint small">{{ auth.isAdmin ? 'Quản trị' : 'Chỉ xem' }}</span>
          </span>
          <button class="btn btn-icon" type="button" title="Đăng xuất" @click="auth.logout()">
            <AppIcon name="logout" :size="18" /><span class="sr-only">Đăng xuất</span>
          </button>
        </div>
      </div>
    </aside>

    <!-- compact top bar on phones; navigation moves to the bottom tab bar -->
    <header class="mobile-top">
      <RouterLink to="/" class="brand">
        <span class="logo"><AppIcon name="home" :size="18" /></span>
        <strong>Smart Home</strong>
      </RouterLink>
      <span class="spacer" />
      <select
        v-if="deviceList.length > 1"
        class="device-pick mono small"
        aria-label="Chọn thiết bị"
        :value="store.current?.id"
        @change="onPick"
      >
        <option v-for="d in deviceList" :key="d.id" :value="d.id">{{ d.id }}</option>
      </select>
      <span class="badge" :class="[`tone-${conn.tone}`, { live: conn.live }]">{{ conn.text }}</span>
      <button class="btn btn-icon" type="button" title="Đăng xuất" @click="auth.logout()">
        <AppIcon name="logout" :size="18" /><span class="sr-only">Đăng xuất</span>
      </button>
    </header>

    <main class="page">
      <RouterView />
    </main>
  </div>

  <div class="toasts" aria-live="polite">
    <div v-for="t in toast.toasts" :key="t.id" class="toast" :class="`toast-${t.tone}`" @click="toast.dismiss(t.id)">
      {{ t.text }}
    </div>
  </div>
</template>

<style scoped>
.shell {
  min-height: 100vh;
  padding-left: var(--sidebar-w);
}

/* ---------- sidebar ---------- */
.sidebar {
  position: fixed;
  inset: 0 auto 0 0;
  width: var(--sidebar-w);
  display: flex;
  flex-direction: column;
  gap: 1.5rem;
  padding: 1.25rem 0.9rem;
  background: var(--surface);
  border-right: 1px solid var(--border);
  backdrop-filter: blur(16px);
  -webkit-backdrop-filter: blur(16px);
  z-index: 20;
}
.brand {
  display: flex;
  align-items: center;
  gap: 0.7rem;
  padding: 0 0.4rem;
  color: var(--text);
  text-decoration: none;
}
.brand strong {
  display: block;
  font-size: 1rem;
  letter-spacing: -0.01em;
}
.brand-sub {
  display: block;
  font-size: 0.7rem;
  color: var(--muted);
  letter-spacing: 0.06em;
  text-transform: uppercase;
}
.logo {
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  border-radius: 11px;
  background: linear-gradient(135deg, var(--primary), var(--accent-2));
  color: #fff;
  box-shadow: var(--glow);
}

.nav {
  display: flex;
  flex-direction: column;
  gap: 0.2rem;
}
.nav-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 0.75rem;
  padding: 0.6rem 0.75rem;
  border-radius: 11px;
  color: var(--muted);
  font-weight: 600;
  text-decoration: none;
  transition:
    background 0.15s,
    color 0.15s;
}
.nav-item:hover {
  background: var(--surface-2);
  color: var(--text);
}
.nav-item.router-link-exact-active {
  background: var(--primary-soft);
  color: var(--primary);
}
.nav-item.router-link-exact-active::before {
  content: '';
  position: absolute;
  left: -0.9rem;
  top: 22%;
  bottom: 22%;
  width: 3px;
  border-radius: 0 3px 3px 0;
  background: var(--primary);
  box-shadow: 0 0 12px var(--primary);
}
.nav-label {
  flex: 1;
}
.count {
  min-width: 1.45em;
  padding: 0 0.4em;
  border-radius: 999px;
  background: var(--danger);
  color: #fff;
  font-size: 0.72rem;
  font-weight: 700;
  line-height: 1.45em;
  text-align: center;
  box-shadow: 0 0 12px -2px var(--danger);
}

.side-foot {
  margin-top: auto;
  display: flex;
  flex-direction: column;
  gap: 0.8rem;
}
.device-pick {
  font: inherit;
  color: var(--text);
  background: var(--surface-2);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 0.2rem 0.4rem;
  max-width: 11rem;
}
.device-mini {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 0.45rem;
  padding: 0.8rem;
  border-radius: 12px;
  border: 1px solid var(--border);
  background: var(--surface-2);
  color: var(--muted);
}
.faint {
  color: var(--faint);
}
.user {
  flex-wrap: nowrap;
  gap: 0.6rem;
  padding: 0 0.2rem;
}
.user-text {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  line-height: 1.25;
}
.user-text strong {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.avatar {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: 50%;
  background: var(--surface-3);
  color: var(--text);
  font-size: 0.75rem;
  font-weight: 700;
  flex: none;
}

.mobile-top {
  display: none;
}

/* ---------- phones/tablets: top bar + bottom tab bar ---------- */
@media (max-width: 900px) {
  .shell {
    padding-left: 0;
  }
  .mobile-top {
    position: sticky;
    top: 0;
    z-index: 20;
    display: flex;
    align-items: center;
    gap: 0.6rem;
    padding: 0.6rem 1rem;
    background: var(--surface);
    border-bottom: 1px solid var(--border);
    backdrop-filter: blur(16px);
    -webkit-backdrop-filter: blur(16px);
  }
  .mobile-top .logo {
    width: 30px;
    height: 30px;
    border-radius: 9px;
  }
  .sidebar {
    inset: auto 0 0 0;
    width: auto;
    padding: 0.35rem 0.5rem calc(0.35rem + env(safe-area-inset-bottom));
    border-right: none;
    border-top: 1px solid var(--border);
  }
  .sidebar .brand,
  .side-foot {
    display: none;
  }
  .nav {
    flex-direction: row;
    justify-content: space-around;
  }
  .nav-item {
    flex: 1;
    flex-direction: column;
    gap: 0.15rem;
    padding: 0.4rem 0.2rem;
    font-size: 0.7rem;
    text-align: center;
  }
  .nav-item.router-link-exact-active::before {
    left: 30%;
    right: 30%;
    top: -0.36rem;
    bottom: auto;
    width: auto;
    height: 3px;
    border-radius: 0 0 3px 3px;
  }
  .nav-label {
    flex: none;
  }
  .count {
    position: absolute;
    top: 0.1rem;
    left: calc(50% + 4px);
  }
}

/* ---------- toasts ---------- */
.toasts {
  position: fixed;
  right: 1.25rem;
  bottom: 1.25rem;
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  z-index: 50;
  max-width: min(380px, calc(100vw - 2rem));
}
.toast {
  padding: 0.75rem 1rem;
  border-radius: 12px;
  border: 1px solid var(--border-strong);
  border-left: 4px solid var(--info);
  background: var(--surface-solid);
  box-shadow: var(--shadow);
  cursor: pointer;
}
.toast-success {
  border-left-color: var(--success);
}
.toast-danger {
  border-left-color: var(--danger);
}
.toast-warning {
  border-left-color: var(--warning);
}
@media (max-width: 900px) {
  .toasts {
    bottom: 5rem;
    right: 1rem;
  }
}
</style>
