import type { Device } from '@/api/types'

export type Capability =
  | 'door'
  | 'presence'
  | 'light_analog'
  | 'light_digital'
  | 'rgb'
  | 'rgb_3color'
  | 'relay'
  | 'buzzer'
  | 'lcd'

/** What an ESP32 home node has; devices that announce nothing are treated as this. */
export const FULL_HOME: readonly string[] = ['door', 'presence', 'light_analog', 'rgb', 'relay', 'buzzer', 'lcd']

type CapSource = Pick<Device, 'capabilities'> | null | undefined

export function capsOf(device: CapSource): readonly string[] {
  return Array.isArray(device?.capabilities) ? device.capabilities : FULL_HOME
}

export function hasCap(device: CapSource, cap: Capability): boolean {
  return capsOf(device).includes(cap)
}

/** True when the device reports light only as bright/dark (0 or 100 %) instead of a percentage. */
export function isDigitalLight(device: CapSource): boolean {
  return hasCap(device, 'light_digital') && !hasCap(device, 'light_analog')
}

/** Digital light sensors report 0 (dark) or 100 (bright). */
export function lightWord(pct: number | null | undefined): string | undefined {
  if (pct === null || pct === undefined || Number.isNaN(pct)) return undefined
  return pct < 50 ? 'Tối' : 'Sáng'
}

export function lampName(device: { variant?: string | null } | null | undefined): string {
  return device?.variant === 'room' ? 'Đèn ngủ' : 'Đèn sân'
}

/**
 * Channels of a 3-LED lamp (`rgb_3color`). `hex` is what the device understands (firmware snaps any colour to
 * one of these); `display`/`label` describe the LED actually fitted: room-01's `#FFFF00` LED (D6) is blue.
 */
export const THREE_COLOR_PRESETS = [
  { hex: '#FF0000', label: 'Đỏ', display: '#FF0000' },
  { hex: '#FFFF00', label: 'Xanh dương', display: '#2563EB' },
  { hex: '#00FF00', label: 'Xanh lá', display: '#00FF00' },
] as const

function preset(hex: string | null | undefined) {
  return THREE_COLOR_PRESETS.find((p) => p.hex.toLowerCase() === hex?.toLowerCase())
}

/** Name of a 3-LED lamp channel (falls back to the hex). */
export function threeColorLabel(hex: string | null | undefined): string {
  return preset(hex)?.label ?? hex ?? '--'
}

/** Colour to paint for a device-reported lamp colour (3-LED channels show the fitted LED's colour). */
export function lampDisplayColor(device: CapSource, hex: string | null | undefined): string | undefined {
  if (!hex || !hasCap(device, 'rgb_3color')) return hex ?? undefined
  return preset(hex)?.display ?? hex
}
