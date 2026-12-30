// Mirrors backend/app/schemas.py and docs/mqtt-contract.md. Keep in sync.

export type Role = 'admin' | 'viewer'

export interface User {
  id: number
  username: string
  role: Role
}

export interface TokenOut {
  access_token: string
  token_type: 'bearer'
  expires_at: string
  user: User
}

export interface DeviceState {
  /** Absent on devices without the `door` capability. */
  door?: 'open' | 'closed' | 'moving'
  door_angle?: number | null
  relay: boolean
  rgb: string
  rgb_brightness: number
  buzzer: boolean
  gas_alarm: boolean
  presence: boolean
  yard_light: boolean
  auto_light: boolean
  config_version: number
}

export interface Telemetry {
  temp_c: number | null
  humidity: number | null
  gas_raw: number | null
  light_raw: number | null
  light_pct: number | null
  distance_cm: number | null
  gas_warmup: boolean
  rssi: number | null
  uptime_s: number | null
}

export interface Device {
  id: string
  name: string
  online: boolean
  last_seen_at: string | null
  state: DeviceState | null
  state_updated_at: string | null
  telemetry: Telemetry | null
  telemetry_updated_at: string | null
  /** `home` | `room` (free string); null for devices that never announced one. */
  variant?: string | null
  /** Effective capability list (backend returns the full home set when unknown). */
  capabilities?: string[]
}

export type EventType =
  | 'boot'
  | 'gas_alarm'
  | 'gas_clear'
  | 'presence_detected'
  | 'presence_cleared'
  | 'sensor_error'
  | 'config_rejected'

export interface DeviceEvent {
  id: number
  ts: string
  type: EventType
  value: number | null
  detail: string | null
}

export type Actuator = 'door' | 'relay' | 'rgb' | 'buzzer'

export interface CommandBodies {
  door: { action: 'open' | 'close' }
  relay: { on: boolean }
  rgb: { color: string; brightness?: number }
  buzzer: { on: boolean }
}

export interface CommandResult {
  id: string
  status: 'ok' | 'failed' | 'timeout'
  error: string | null
}

type Stamped<T> = T & { ts: string }

export type WsMessage =
  | { type: 'snapshot'; data: Device[] }
  | { type: 'telemetry'; device_id: string; data: Stamped<Telemetry> }
  | { type: 'state'; device_id: string; data: Stamped<DeviceState & { variant?: string | null; capabilities?: string[] | null }> }
  | { type: 'event'; device_id: string; data: DeviceEvent }
  | { type: 'status'; device_id: string; data: { online: boolean; last_seen_at: string | null } }
  | { type: 'command'; device_id: string; data: CommandResult }
  | { type: 'alert'; device_id: string; data: Alert }

export type AlertKind = 'gas_leak' | 'high_temp' | 'high_humidity' | 'device_offline' | 'presence' | 'sensor_error'
export type Severity = 'critical' | 'warning' | 'info'
export type AlertStatus = 'active' | 'acknowledged' | 'resolved'

export interface Alert {
  id: number
  device_id: string
  kind: AlertKind
  severity: Severity
  status: AlertStatus
  message: string
  value: number | null
  started_at: string
  updated_at: string
  acknowledged_at: string | null
  acknowledged_by: string | null
  resolved_at: string | null
  notified: boolean
}

export interface AlertRule {
  kind: AlertKind
  enabled: boolean
  severity: Severity
  threshold: number | null
  hysteresis: number
  duration_s: number
  notify: boolean
}

export type Bucket = 'raw' | '1m' | '5m' | '15m' | '1h' | '1d'

export interface ReadingPoint {
  ts: string
  temp_c: number | null
  humidity: number | null
  gas_raw: number | null
  gas_max: number | null
  light_pct: number | null
  distance_cm: number | null
}

export interface ReadingsOut {
  device_id: string
  bucket: Bucket
  points: ReadingPoint[]
}

/** Mirrors backend DeviceConfigIn / firmware DeviceConfig. */
export interface DeviceConfigBody {
  gas_threshold: number
  gas_hysteresis: number
  auto_light: boolean
  light_threshold_pct: number
  auto_fan_on_gas: boolean
  presence_distance_cm: number
  auto_open_gate: boolean
  telemetry_interval_ms: number
}

export interface DeviceConfigStatus {
  device_id: string
  config: DeviceConfigBody & { version: number }
  is_default: boolean
  applied_version: number | null
  synced: boolean
  updated_at: string | null
  updated_by: string | null
  rejected: { detail: string | null; at: string } | null
}
