import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import type { Device, DeviceEvent, DeviceState } from '@/api/types'
import { useDeviceStore } from './devices'

const STATE: DeviceState = {
  door: 'closed',
  door_angle: 0,
  relay: false,
  rgb: '#FF8800',
  rgb_brightness: 80,
  buzzer: false,
  gas_alarm: false,
  presence: false,
  yard_light: false,
  auto_light: true,
  config_version: 0,
}

const device = (over: Partial<Device> = {}): Device => ({
  id: 'esp32-01',
  name: 'esp32-01',
  online: false,
  last_seen_at: null,
  state: null,
  state_updated_at: null,
  telemetry: null,
  telemetry_updated_at: null,
  ...over,
})

const ev = (id: number, ts: string, type: DeviceEvent['type'] = 'boot'): DeviceEvent => ({
  id,
  ts,
  type,
  value: null,
  detail: null,
})

describe('device store applyMessage', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('snapshot replaces all devices', () => {
    const s = useDeviceStore()
    s.applyMessage({ type: 'snapshot', data: [device({ id: 'old' })] })
    s.applyMessage({ type: 'snapshot', data: [device()] })
    expect(Object.keys(s.devices)).toEqual(['esp32-01'])
    expect(s.current?.id).toBe('esp32-01')
  })

  it('telemetry updates readings, strips ts and marks the device online', () => {
    const s = useDeviceStore()
    s.applyMessage({ type: 'snapshot', data: [device()] })
    s.applyMessage({
      type: 'telemetry',
      device_id: 'esp32-01',
      data: {
        ts: '2026-01-01T10:00:00Z',
        temp_c: 28.5,
        humidity: 60,
        gas_raw: 400,
        light_raw: 3000,
        light_pct: 73,
        distance_cm: 120,
        gas_warmup: false,
        rssi: -60,
        uptime_s: 10,
      },
    })
    const d = s.devices['esp32-01']
    expect(d.telemetry?.temp_c).toBe(28.5)
    expect(d.telemetry).not.toHaveProperty('ts')
    expect(d.telemetry_updated_at).toBe('2026-01-01T10:00:00Z')
    expect(d.online).toBe(true)
  })

  it('state and status messages update the device; unknown devices are created', () => {
    const s = useDeviceStore()
    s.applyMessage({ type: 'state', device_id: 'new-node', data: { ...STATE, door: 'open', ts: 't1' } })
    expect(s.devices['new-node'].state?.door).toBe('open')
    s.applyMessage({ type: 'status', device_id: 'new-node', data: { online: true, last_seen_at: 't2' } })
    expect(s.devices['new-node'].online).toBe(true)
    s.applyMessage({ type: 'status', device_id: 'new-node', data: { online: false, last_seen_at: null } })
    expect(s.devices['new-node'].online).toBe(false)
    expect(s.devices['new-node'].last_seen_at).toBe('t2') // kept when the server sends none
  })

  it('events are de-duplicated, newest first and capped at 50', () => {
    const s = useDeviceStore()
    s.applyMessage({ type: 'event', device_id: 'esp32-01', data: ev(1, '2026-01-01T10:00:00Z') })
    s.applyMessage({ type: 'event', device_id: 'esp32-01', data: ev(1, '2026-01-01T10:00:00Z') })
    s.applyMessage({ type: 'event', device_id: 'esp32-01', data: ev(3, '2026-01-01T10:00:05Z', 'gas_alarm') })
    s.applyMessage({ type: 'event', device_id: 'esp32-01', data: ev(2, '2026-01-01T10:00:02Z') })
    expect(s.events['esp32-01'].map((e) => e.id)).toEqual([3, 2, 1])

    for (let i = 10; i < 70; i++) {
      s.applyMessage({ type: 'event', device_id: 'esp32-01', data: ev(i, new Date(Date.UTC(2026, 1, 1, 0, 0, i)).toISOString()) })
    }
    expect(s.events['esp32-01']).toHaveLength(50)
    expect(s.events['esp32-01'][0].id).toBe(69)
  })

  it('accepts a room state without door fields', () => {
    const s = useDeviceStore()
    s.applyMessage({ type: 'snapshot', data: [device({ id: 'room-01', variant: 'room', capabilities: ['rgb'] })] })
    const { door: _d, door_angle: _a, ...roomState } = STATE
    s.applyMessage({ type: 'state', device_id: 'room-01', data: { ...roomState, ts: '2026-01-01T00:00:00Z' } })
    expect(s.devices['room-01'].state?.door).toBeUndefined()
    expect(s.devices['room-01'].state?.relay).toBe(false)
  })

  it('merges variant and capabilities from state only when present', () => {
    const s = useDeviceStore()
    s.applyMessage({ type: 'snapshot', data: [device({ id: 'room-01' })] })
    s.applyMessage({
      type: 'state',
      device_id: 'room-01',
      data: { ...STATE, variant: 'room', capabilities: ['rgb'], ts: '2026-01-01T00:00:00Z' },
    })
    expect(s.devices['room-01'].variant).toBe('room')
    expect(s.devices['room-01'].capabilities).toEqual(['rgb'])
    s.applyMessage({ type: 'state', device_id: 'room-01', data: { ...STATE, ts: '2026-01-01T00:00:05Z' } })
    expect(s.devices['room-01'].variant).toBe('room')
    expect(s.devices['room-01'].capabilities).toEqual(['rgb'])
    expect((s.devices['room-01'].state as Record<string, unknown>).capabilities).toBeUndefined()
  })
})
