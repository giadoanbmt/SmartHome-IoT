<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppIcon from '@/components/AppIcon.vue'
import { useAuthStore } from '@/stores/auth'
import { errorMessage } from '@/utils/messages'

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()

const username = ref('')
const password = ref('')
const error = ref<string | null>(null)
const busy = ref(false)

async function submit(): Promise<void> {
  error.value = null
  busy.value = true
  try {
    await auth.login(username.value.trim(), password.value)
    // Only same-app paths: "/x" yes, "//evil.example" or "https://..." no.
    const r = route.query.redirect
    const redirect = typeof r === 'string' && r.startsWith('/') && !r.startsWith('//') ? r : '/'
    await router.replace(redirect)
  } catch (err) {
    error.value = errorMessage(err)
    password.value = ''
  } finally {
    busy.value = false
  }
}

const FEATURES = [
  { icon: 'activity', text: 'Theo dõi cảm biến theo thời gian thực' },
  { icon: 'sliders', text: 'Điều khiển cửa, quạt, đèn từ xa' },
  { icon: 'bell', text: 'Cảnh báo gas, nhiệt độ qua web và Telegram' },
] as const
</script>

<template>
  <div class="wrap">
    <section class="intro" aria-hidden="true">
      <div class="orbit">
        <span class="ring r1" />
        <span class="ring r2" />
        <span class="ring r3" />
        <span class="core"><AppIcon name="home" :size="40" /></span>
        <span class="node n1"><AppIcon name="thermometer" :size="18" /></span>
        <span class="node n2"><AppIcon name="flame" :size="18" /></span>
        <span class="node n3"><AppIcon name="bulb" :size="18" /></span>
        <span class="node n4"><AppIcon name="door" :size="18" /></span>
      </div>
      <ul class="features">
        <li v-for="f in FEATURES" :key="f.text"><AppIcon :name="f.icon" :size="18" /> {{ f.text }}</li>
      </ul>
    </section>

    <form class="card login" @submit.prevent="submit">
      <div class="brand">
        <span class="logo"><AppIcon name="home" :size="22" /></span>
        <div>
          <h1>Smart Home</h1>
          <span class="eyebrow">IoT Control Center</span>
        </div>
      </div>
      <p class="muted">Đăng nhập để theo dõi và điều khiển thiết bị trong nhà.</p>

      <div v-if="auth.notice && !error" class="msg tone-info" role="status">{{ auth.notice }}</div>
      <div v-if="error" class="msg tone-danger" role="alert">{{ error }}</div>

      <label class="field">
        Tên đăng nhập
        <input v-model="username" type="text" autocomplete="username" required autofocus />
      </label>
      <label class="field">
        Mật khẩu
        <input v-model="password" type="password" autocomplete="current-password" required />
      </label>
      <button class="btn btn-primary submit" type="submit" :disabled="busy || !username || !password">
        {{ busy ? 'Đang đăng nhập…' : 'Đăng nhập' }}
      </button>
      <p class="small faint">ESP8266 · MQTT · FastAPI · Vue</p>
    </form>
  </div>
</template>

<style scoped>
.wrap {
  min-height: 100vh;
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 420px);
  align-items: center;
  gap: 3rem;
  max-width: 1040px;
  margin: 0 auto;
  padding: 2rem 1.5rem;
}
@media (max-width: 860px) {
  .wrap {
    grid-template-columns: minmax(0, 1fr);
    justify-items: center;
  }
  .intro {
    display: none;
  }
}

/* animated "connected home" illustration */
.intro {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2.5rem;
}
.orbit {
  position: relative;
  width: 320px;
  height: 320px;
}
.ring {
  position: absolute;
  inset: 0;
  margin: auto;
  border-radius: 50%;
  border: 1px dashed color-mix(in srgb, var(--primary) 35%, transparent);
}
.r1 {
  width: 140px;
  height: 140px;
}
.r2 {
  width: 230px;
  height: 230px;
  animation: spin 40s linear infinite;
}
.r3 {
  width: 320px;
  height: 320px;
  border-style: solid;
  border-color: var(--border);
}
.core {
  position: absolute;
  inset: 0;
  margin: auto;
  width: 92px;
  height: 92px;
  display: grid;
  place-items: center;
  border-radius: 28px;
  color: #fff;
  background: linear-gradient(135deg, var(--primary), var(--accent-2));
  box-shadow:
    0 0 60px -6px var(--primary),
    var(--glow);
}
.node {
  position: absolute;
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  border-radius: 14px;
  background: var(--surface-solid);
  border: 1px solid var(--border-strong);
  color: var(--primary);
  box-shadow: var(--shadow);
  animation: float 4s ease-in-out infinite;
}
.n1 {
  top: 18px;
  left: 50%;
  margin-left: -22px;
}
.n2 {
  right: 18px;
  top: 50%;
  margin-top: -22px;
  animation-delay: -1s;
  color: var(--warning);
}
.n3 {
  bottom: 18px;
  left: 50%;
  margin-left: -22px;
  animation-delay: -2s;
}
.n4 {
  left: 18px;
  top: 50%;
  margin-top: -22px;
  animation-delay: -3s;
}
@keyframes float {
  50% {
    transform: translateY(-6px);
  }
}
.features {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 0.7rem;
  color: var(--muted);
}
.features li {
  display: flex;
  align-items: center;
  gap: 0.6rem;
}
.features :deep(svg) {
  color: var(--primary);
}

/* form */
.login {
  width: min(420px, 100%);
  padding: 2.2rem;
  display: flex;
  flex-direction: column;
  gap: 1rem;
}
.login p {
  margin: 0;
}
.brand {
  display: flex;
  align-items: center;
  gap: 0.8rem;
}
.logo {
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  border-radius: 13px;
  color: #fff;
  background: linear-gradient(135deg, var(--primary), var(--accent-2));
  box-shadow: var(--glow);
}
.msg {
  padding: 0.6rem 0.8rem;
  border-radius: 10px;
  font-weight: 600;
}
.submit {
  min-height: 44px;
  margin-top: 0.3rem;
}
.faint {
  color: var(--faint);
  text-align: center;
}
</style>
