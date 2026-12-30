import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '@/api/client'
import type { TokenOut, User } from '@/api/types'

const STORAGE_KEY = 'smarthome.auth'
const MAX_TIMEOUT = 2 ** 31 - 1

interface Saved {
  token: string
  user: User
  expiresAt: number
}

export const useAuthStore = defineStore('auth', () => {
  const token = ref<string | null>(null)
  const user = ref<User | null>(null)
  const expiresAt = ref<number | null>(null)
  /** Shown on the login page after an automatic logout. */
  const notice = ref<string | null>(null)
  let timer: number | undefined

  const isAuthenticated = computed(() => token.value !== null)
  const isAdmin = computed(() => user.value?.role === 'admin')

  function apply(saved: Saved | null): void {
    window.clearTimeout(timer)
    token.value = saved?.token ?? null
    user.value = saved?.user ?? null
    expiresAt.value = saved?.expiresAt ?? null
    if (saved) {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(saved))
      timer = window.setTimeout(() => logout('expired'), Math.min(saved.expiresAt - Date.now(), MAX_TIMEOUT))
    } else {
      localStorage.removeItem(STORAGE_KEY)
    }
  }

  async function login(username: string, password: string): Promise<void> {
    const t = await api<TokenOut>('/auth/login', { method: 'POST', body: { username, password } })
    notice.value = null
    apply({ token: t.access_token, user: t.user, expiresAt: Date.parse(t.expires_at) })
  }

  function logout(reason: 'manual' | 'expired' = 'manual'): void {
    if (reason === 'expired' && token.value) notice.value = 'Phiên đăng nhập đã hết hạn, vui lòng đăng nhập lại.'
    apply(null)
  }

  /** Restores a saved session, then re-checks it with the server (user may be deactivated or role changed). */
  async function restore(): Promise<void> {
    let saved: Saved | null = null
    try {
      saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? 'null') as Saved | null
    } catch {
      saved = null
    }
    if (!saved || saved.expiresAt <= Date.now()) {
      apply(null)
      return
    }
    apply(saved)
    try {
      const me = await api<User>('/auth/me')
      apply({ ...saved, user: me })
    } catch {
      // 401 is handled by the api hook (logout); a network error keeps the session for now.
    }
  }

  return { token, user, expiresAt, notice, isAuthenticated, isAdmin, login, logout, restore }
})
