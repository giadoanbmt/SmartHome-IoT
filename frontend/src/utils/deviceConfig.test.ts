import { describe, expect, it } from 'vitest'
import type { DeviceConfigBody } from '@/api/types'
import { rejectionText, validateConfig, visibleFields } from './deviceConfig'

const GOOD: DeviceConfigBody = {
  gas_threshold: 1500,
  gas_hysteresis: 200,
  auto_light: true,
  light_threshold_pct: 25,
  auto_fan_on_gas: true,
  presence_distance_cm: 30,
  auto_open_gate: false,
  telemetry_interval_ms: 2000,
}

describe('validateConfig', () => {
  it('accepts the firmware defaults', () => {
    expect(validateConfig(GOOD)).toEqual({})
  })

  it('applies the firmware ranges and integer rules', () => {
    const e = validateConfig({ ...GOOD, gas_threshold: 50, light_threshold_pct: 12.5, telemetry_interval_ms: Number.NaN })
    expect(Object.keys(e).sort()).toEqual(['gas_threshold', 'light_threshold_pct', 'telemetry_interval_ms'])
    expect(validateConfig({ ...GOOD, presence_distance_cm: 12.5 })).toEqual({}) // float allowed here
  })

  it('requires the gas hysteresis to stay below the threshold', () => {
    expect(validateConfig({ ...GOOD, gas_hysteresis: 1500 }).gas_hysteresis).toMatch(/nhỏ hơn/)
  })
})

describe('rejectionText', () => {
  it('translates device rejection codes', () => {
    expect(rejectionText('out_of_range:gas_threshold')).toBe('Ngưỡng báo động gas ngoài phạm vi cho phép')
    expect(rejectionText('gas_hysteresis_ge_threshold')).toMatch(/độ trễ/)
    expect(rejectionText(null)).toBe('không rõ lý do')
  })
})

describe('visibleFields', () => {
  it('shows everything for a full home node or unknown capabilities', () => {
    const v = visibleFields({ capabilities: undefined })
    expect(v.num).toContain('presence_distance_cm')
    expect(v.num).toContain('light_threshold_pct')
    expect(v.bool).toContain('auto_open_gate')
  })

  it('hides gate, presence and light-percent fields on a room without SRF05', () => {
    const v = visibleFields({ capabilities: ['light_digital', 'rgb', 'relay', 'buzzer', 'lcd'] })
    expect(v.num).not.toContain('presence_distance_cm')
    expect(v.num).not.toContain('light_threshold_pct')
    expect(v.bool).not.toContain('auto_open_gate')
    expect(v.num).toContain('gas_threshold')
  })

  it('keeps presence distance but not auto-open-gate on a room with SRF05', () => {
    const v = visibleFields({ capabilities: ['presence', 'light_digital', 'rgb', 'relay', 'buzzer', 'lcd'] })
    expect(v.num).toContain('presence_distance_cm')
    expect(v.bool).not.toContain('auto_open_gate')
  })
})
