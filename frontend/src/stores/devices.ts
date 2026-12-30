import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '@/api/client'
import type { Actuator, CommandBodies, CommandResult, Device, DeviceEvent, ReadingsOut, WsMessage } from '@/api/types'
import { useAlertStore } from './alerts'
import { useAuthStore } from './auth'

const MAX_EVENTS = 50
const CLOSE_UNAUTHORIZED = 4401
const SELECTED_KEY = 'smarthome.device'

export type WsStatus = 'idle' | 'connecting' | 'open' | 'reconnecting'

function blankDevice(id: string): Device {
  return {
    id,
    name: id,
    online: false,
    last_seen_at: null,
    state: null,
    state_updated_at: null,
    telemetry: null,
    telemetry_updated_at: null,
  }
}

export interface TrendPoint {
  t: number
  temp_c: number | null
  humidity: number | null
  gas_raw: number | null
  light_pct: number | null
  distance_cm: number | null
}
const TREND_WINDOW_MS = 10 * 60_000

function pickTrend(x: Partial<Record<keyof Omit<TrendPoint, 't'>, number | null>>): Omit<TrendPoint, 't'> {
  return {
    temp_c: x.temp_c ?? null,
    humidity: x.humidity ?? null,
    gas_raw: x.gas_raw ?? null,
    light_pct: x.light_pct ?? null,
    distance_cm: x.distance_cm ?? null,
  }
}

export const useDeviceStore = defineStore('devices', () => {
  const devices = ref<Record<string, Device>>({})
  const events = ref<Record<string, DeviceEvent[]>>({})
  const wsStatus = ref<WsStatus>('idle')
  const pending = ref<Record<string, boolean>>({})
  /** Recent telemetry per device for sparklines (live WebSocket + a REST seed), oldest first. */
  const trend = ref<Record<string, TrendPoint[]>>({})

  /** Device chosen in the sidebar/top bar (remembered per browser). */
  const selectedId = ref<string | null>(localStorage.getItem(SELECTED_KEY))
  /** Pages show the selected device; without a (valid) choice the first online one, else the first. */
  const current = computed<Device | null>(() => {
    const list = Object.values(devices.value)
    if (selectedId.value && devices.value[selectedId.value]) return devices.value[selectedId.value]
    return list.find((d) => d.online) ?? list[0] ?? null
  })
  function select(id: string): void {
    selectedId.value = id
    localStorage.setItem(SELECTED_KEY, id)
  }

  // ---------- realtime ----------

  function ensure(id: string): Device {
    return (devices.value[id] ??= blankDevice(id))
  }

  function addEvent(deviceId: string, ev: DeviceEvent): void {
    const list = (events.value[deviceId] ??= [])
    if (list.some((e) => e.id === ev.id)) return
    list.unshift(ev)
    list.sort((a, b) => Date.parse(b.ts) - Date.parse(a.ts) || b.id - a.id)
    list.splice(MAX_EVENTS)
  }

  function applyMessage(msg: WsMessage): void {
    switch (msg.type) {
      case 'snapshot':
        devices.value = Object.fromEntries(msg.data.map((d) => [d.id, d]))
        useAlertStore().loadOpen().catch(() => {}) // (re)sync alerts on every (re)connect; next snapshot retries
        return
      case 'telemetry': {
        const d = ensure(msg.device_id)
        const { ts, ...telemetry } = msg.data
        d.telemetry = telemetry
        d.telemetry_updated_at = ts
        pushTrend(msg.device_id, { t: Date.parse(ts), ...pickTrend(telemetry) })
        d.online = true
        d.last_seen_at = new Date().toISOString()
        return
      }
      case 'state': {
        const d = ensure(msg.device_id)
        const { ts, variant, capabilities, ...state } = msg.data
        d.state = state
        if (typeof variant === 'string') d.variant = variant
        if (Array.isArray(capabilities)) d.capabilities = capabilities
        d.state_updated_at = ts
        return
      }
      case 'status': {
        const d = ensure(msg.device_id)
        d.online = msg.data.online
        d.last_seen_at = msg.data.last_seen_at ?? d.last_seen_at
        return
      }
      case 'event':
        addEvent(msg.device_id, msg.data)
        return
      case 'alert':
        useAlertStore().apply(msg.data)
        return
      case 'command':
        return // results arrive through the HTTP response of sendCommand
    }
  }

  let ws: WebSocket | null = null
  let retries = 0
  let retryTimer: number | undefined
  let wanted = false

  function open(): void {
    const auth = useAuthStore()
    if (!auth.token) return
    wsStatus.value = retries === 0 ? 'connecting' : 'reconnecting'
    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    const socket = new WebSocket(`${proto}://${location.host}/api/ws?token=${encodeURIComponent(auth.token)}`)
    ws = socket
    socket.onopen = () => {
      retries = 0
      wsStatus.value = 'open'
    }
    socket.onmessage = (e) => applyMessage(JSON.parse(e.data as string) as WsMessage)
    socket.onclose = (e) => {
      if (ws !== socket) return // superseded by a newer connection
      ws = null
      if (e.code === CLOSE_UNAUTHORIZED) {
        auth.logout('expired')
        return
      }
      if (!wanted) {
        wsStatus.value = 'idle'
        return
      }
      wsStatus.value = 'reconnecting'
      const delay = Math.min(30_000, 1000 * 2 ** retries++)
      retryTimer = window.setTimeout(open, delay)
    }
  }

  function connect(): void {
    if (wanted) return
    wanted = true
    retries = 0
    open()
  }

  function disconnect(): void {
    wanted = false
    window.clearTimeout(retryTimer)
    const socket = ws
    ws = null
    socket?.close(1000)
    wsStatus.value = 'idle'
    devices.value = {}
    events.value = {}
    trend.value = {}
    useAlertStore().clear()
  }

  // ---------- REST ----------

  async function loadEvents(deviceId: string): Promise<void> {
    const list = await api<DeviceEvent[]>(`/devices/${encodeURIComponent(deviceId)}/events?limit=${MAX_EVENTS}`)
    for (const ev of list) addEvent(deviceId, ev)
  }

  function isPending(deviceId: string, actuator: Actuator): boolean {
    return !!pending.value[`${deviceId}:${actuator}`]
  }

  /** Resolves on ack ok; throws ApiError (device_offline, gas_alarm_active, timeout, ...). */
  async function sendCommand<A extends Actuator>(
    deviceId: string,
    actuator: A,
    body: CommandBodies[A],
  ): Promise<CommandResult> {
    const key = `${deviceId}:${actuator}`
    pending.value[key] = true
    try {
      return await api<CommandResult>(`/devices/${encodeURIComponent(deviceId)}/commands/${actuator}`, {
        method: 'POST',
        body,
      })
    } finally {
      pending.value[key] = false
    }
  }

  function pushTrend(deviceId: string, p: TrendPoint): void {
    const list = (trend.value[deviceId] ??= [])
    if (list.length && list[list.length - 1].t >= p.t) return
    list.push(p)
    const cutoff = p.t - TREND_WINDOW_MS
    while (list.length && list[0].t < cutoff) list.shift()
  }

  /** Fills the sparklines with the last minutes of raw readings, e.g. after a page reload. */
  async function seedTrend(deviceId: string): Promise<void> {
    if ((trend.value[deviceId]?.length ?? 0) > 5) return
    const to = new Date()
    const q = new URLSearchParams({
      from: new Date(to.getTime() - TREND_WINDOW_MS).toISOString(),
      to: to.toISOString(),
      bucket: 'raw',
    })
    const r = await api<ReadingsOut>(`/devices/${encodeURIComponent(deviceId)}/readings?${q}`)
    const live = trend.value[deviceId] ?? []
    const firstLive = live[0]?.t ?? Infinity
    const seeded = r.points.map((p) => ({ t: Date.parse(p.ts), ...pickTrend(p) })).filter((p) => p.t < firstLive)
    trend.value[deviceId] = [...seeded, ...live]
  }

  return {
    devices,
    events,
    trend,
    seedTrend,
    wsStatus,
    current,
    selectedId,
    select,
    applyMessage,
    connect,
    disconnect,
    loadEvents,
    isPending,
    sendCommand,
  }
})
