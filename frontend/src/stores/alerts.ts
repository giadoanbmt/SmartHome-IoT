import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '@/api/client'
import type { Alert } from '@/api/types'

const SEVERITY_ORDER = { critical: 0, warning: 1, info: 2 } as const

/** Open alerts sorted by severity, then newest first. */
export function sortOpen(list: Alert[]): Alert[] {
  return [...list].sort(
    (a, b) =>
      SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity] || Date.parse(b.started_at) - Date.parse(a.started_at),
  )
}

export const useAlertStore = defineStore('alerts', () => {
  /** Alerts known to the UI, keyed by id: open ones from REST + live updates, plus loaded history. */
  const byId = ref<Record<number, Alert>>({})
  const history = ref<Alert[]>([])

  const open = computed(() => sortOpen(Object.values(byId.value).filter((a) => a.status !== 'resolved')))
  const unacknowledged = computed(() => open.value.filter((a) => a.status === 'active'))

  function apply(alert: Alert): void {
    const prev = byId.value[alert.id]
    // Ignore out-of-order updates (REST reload racing a WebSocket message).
    if (prev && Date.parse(prev.updated_at) > Date.parse(alert.updated_at)) return
    byId.value[alert.id] = alert
    const i = history.value.findIndex((a) => a.id === alert.id)
    if (i >= 0) history.value[i] = alert
    else if (alert.status === 'resolved') history.value.unshift(alert)
  }

  async function loadOpen(): Promise<void> {
    const list = await api<Alert[]>('/alerts?status=open&limit=200')
    const ids = new Set(list.map((a) => a.id))
    // Open alerts that are no longer open on the server were resolved while we were disconnected.
    for (const a of Object.values(byId.value)) {
      if (a.status !== 'resolved' && !ids.has(a.id)) delete byId.value[a.id]
    }
    list.forEach(apply)
  }

  async function loadHistory(): Promise<void> {
    history.value = await api<Alert[]>('/alerts?status=all&limit=100')
  }

  async function acknowledge(id: number): Promise<void> {
    apply(await api<Alert>(`/alerts/${id}/ack`, { method: 'POST' }))
  }

  async function testNotification(): Promise<{ sent: boolean; error: string | null }> {
    return api('/alerts/test-notification', { method: 'POST' })
  }

  function clear(): void {
    byId.value = {}
    history.value = []
  }

  return { byId, history, open, unacknowledged, apply, loadOpen, loadHistory, acknowledge, testNotification, clear }
})
