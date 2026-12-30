import { createPinia } from 'pinia'
import { createApp, watch } from 'vue'
import { configureApi } from '@/api/client'
import App from '@/App.vue'
import { router } from '@/router'
import { useAuthStore } from '@/stores/auth'
import { useDeviceStore } from '@/stores/devices'
import './style.css'

async function bootstrap(): Promise<void> {
  const app = createApp(App)
  app.use(createPinia())

  const auth = useAuthStore()
  const devices = useDeviceStore()
  configureApi({ getToken: () => auth.token, onUnauthorized: () => auth.logout('expired') })
  await auth.restore()

  // Realtime connection follows the session; logging out (manually or on expiry) goes back to /login.
  watch(
    () => auth.isAuthenticated,
    (loggedIn) => {
      if (loggedIn) {
        devices.connect()
      } else {
        devices.disconnect()
        if (!router.currentRoute.value.meta.public) void router.replace('/login')
      }
    },
    { immediate: true },
  )

  app.use(router)
  app.mount('#app')
}

void bootstrap()
