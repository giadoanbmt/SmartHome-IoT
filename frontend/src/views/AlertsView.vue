<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import AlertItem from '@/components/AlertItem.vue'
import { useAlertStore } from '@/stores/alerts'
import { useAuthStore } from '@/stores/auth'
import { useToastStore } from '@/stores/toast'
import { errorMessage } from '@/utils/messages'

const auth = useAuthStore()
const alerts = useAlertStore()
const toast = useToastStore()

const tab = ref<'open' | 'history'>('open')
const busyId = ref<number | null>(null)
const testing = ref(false)
const loadingHistory = ref(false)

const list = computed(() => (tab.value === 'open' ? alerts.open : alerts.history))

watch(
  tab,
  async (t) => {
    if (t !== 'history') return
    loadingHistory.value = true
    try {
      await alerts.loadHistory()
    } catch (err) {
      toast.push('danger', errorMessage(err))
    } finally {
      loadingHistory.value = false
    }
  },
  { immediate: true },
)

async function ack(id: number): Promise<void> {
  busyId.value = id
  try {
    await alerts.acknowledge(id)
    toast.push('success', 'Đã xác nhận cảnh báo.')
  } catch (err) {
    toast.push('danger', errorMessage(err))
  } finally {
    busyId.value = null
  }
}

async function testTelegram(): Promise<void> {
  testing.value = true
  try {
    const r = await alerts.testNotification()
    if (r.sent) toast.push('success', 'Đã gửi tin nhắn thử tới Telegram.')
    else toast.push('danger', `Telegram từ chối (${r.error}). Kiểm tra token và chat id.`, 8000)
  } catch (err) {
    toast.push('danger', errorMessage(err), 8000)
  } finally {
    testing.value = false
  }
}
</script>

<template>
  <div class="stack">
    <div class="row">
      <div>
        <div class="eyebrow">Giám sát an toàn</div>
        <h1>Cảnh báo</h1>
        <p class="muted small">Cảnh báo tự kết thúc khi điều kiện hết; "xác nhận" chỉ ghi nhận đã có người xem.</p>
      </div>
      <span class="spacer" />
      <button v-if="auth.isAdmin" class="btn" type="button" :disabled="testing" @click="testTelegram">
        {{ testing ? 'Đang gửi…' : 'Gửi thử Telegram' }}
      </button>
    </div>

    <div class="tabs row" role="tablist">
      <button role="tab" class="tab" :aria-selected="tab === 'open'" @click="tab = 'open'">
        Đang mở <span v-if="alerts.open.length" class="count">{{ alerts.open.length }}</span>
      </button>
      <button role="tab" class="tab" :aria-selected="tab === 'history'" @click="tab = 'history'">Lịch sử</button>
    </div>

    <p v-if="tab === 'history' && loadingHistory" class="muted">Đang tải…</p>
    <div v-else-if="!list.length" class="card muted">
      {{ tab === 'open' ? 'Không có cảnh báo nào đang mở. Mọi thứ đều ổn.' : 'Chưa có cảnh báo nào.' }}
    </div>
    <div v-else class="stack list">
      <AlertItem
        v-for="a in list"
        :key="a.id"
        :alert="a"
        :can-ack="auth.isAdmin"
        :busy="busyId === a.id"
        @ack="ack"
      />
    </div>
  </div>
</template>

<style scoped>
.tabs {
  gap: 0.25rem;
  border-bottom: 1px solid var(--border);
}
.tab {
  font: inherit;
  font-weight: 600;
  padding: 0.5rem 0.9rem;
  border: none;
  background: none;
  color: var(--muted);
  border-bottom: 2px solid transparent;
  cursor: pointer;
}
.tab[aria-selected='true'] {
  color: var(--text);
  border-bottom-color: var(--primary);
}
.count {
  display: inline-block;
  min-width: 1.4em;
  padding: 0 0.35em;
  margin-left: 0.25rem;
  border-radius: 999px;
  background: var(--danger);
  color: #fff;
  font-size: 0.75rem;
  text-align: center;
}
.list {
  gap: 0.6rem;
}
</style>
