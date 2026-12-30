import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Alert } from '@/api/types'
import { configureApi } from '@/api/client'
import { useAlertStore } from './alerts'

const alert = (id: number, over: Partial<Alert> = {}): Alert => ({
  id,
  device_id: 'esp32-01',
  kind: 'high_temp',
  severity: 'warning',
  status: 'active',
  message: 'x',
  value: null,
  started_at: '2026-01-01T10:00:00Z',
  updated_at: '2026-01-01T10:00:00Z',
  acknowledged_at: null,
  acknowledged_by: null,
  resolved_at: null,
  notified: false,
  ...over,
})

describe('alert store', () => {
  beforeEach(() => setActivePinia(createPinia()))
  afterEach(() => vi.unstubAllGlobals())

  it('sorts open alerts by severity then newest, and counts unacknowledged', () => {
    const s = useAlertStore()
    s.apply(alert(1, { severity: 'info', started_at: '2026-01-01T12:00:00Z' }))
    s.apply(alert(2, { severity: 'critical', kind: 'gas_leak' }))
    s.apply(alert(3, { started_at: '2026-01-01T11:00:00Z', status: 'acknowledged' }))
    s.apply(alert(4, { started_at: '2026-01-01T09:00:00Z' }))
    expect(s.open.map((a) => a.id)).toEqual([2, 3, 4, 1])
    expect(s.unacknowledged.map((a) => a.id)).toEqual([2, 4, 1])
  })

  it('ignores stale updates and drops resolved alerts from the open list', () => {
    const s = useAlertStore()
    s.apply(alert(1, { status: 'resolved', updated_at: '2026-01-01T10:05:00Z' }))
    s.apply(alert(1, { status: 'active', updated_at: '2026-01-01T10:00:00Z' })) // older, out of order
    expect(s.open).toEqual([])
    expect(s.history.map((a) => a.id)).toEqual([1])
  })

  it('loadOpen forgets alerts that were resolved while disconnected', async () => {
    const s = useAlertStore()
    s.apply(alert(1))
    s.apply(alert(2))
    configureApi({ getToken: () => 't', onUnauthorized: () => {} })
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify([alert(2)]), { status: 200 })))
    await s.loadOpen()
    expect(s.open.map((a) => a.id)).toEqual([2])
  })
})
