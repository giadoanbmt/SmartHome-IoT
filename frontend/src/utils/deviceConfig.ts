import type { DeviceConfigBody } from '@/api/types'
import { hasCap } from './capabilities'

export type NumKey = {
  [K in keyof DeviceConfigBody]: DeviceConfigBody[K] extends number ? K : never
}[keyof DeviceConfigBody]
export type BoolKey = Exclude<keyof DeviceConfigBody, NumKey>

/** Same ranges as firmware configFromJson and backend DeviceConfigIn. */
export const NUM_FIELDS: Record<
  NumKey,
  { label: string; help: string; min: number; max: number; step: number; integer: boolean; unit: string }
> = {
  gas_threshold: {
    label: 'Ngưỡng báo động gas',
    help: 'Giá trị MQ-2 (0–4095) từ đó ESP8266 bật còi, quạt và báo trên LCD.',
    min: 100,
    max: 4095,
    step: 10,
    integer: true,
    unit: '',
  },
  gas_hysteresis: {
    label: 'Độ trễ tắt báo động gas',
    help: 'Báo động chỉ tắt khi gas xuống dưới (ngưỡng − độ trễ), tránh bật/tắt liên tục.',
    min: 0,
    max: 4095,
    step: 10,
    integer: true,
    unit: '',
  },
  light_threshold_pct: {
    label: 'Ngưỡng trời tối',
    help: 'Đèn sân tự bật khi ánh sáng dưới mức này (nếu bật chế độ tự động).',
    min: 0,
    max: 100,
    step: 1,
    integer: true,
    unit: '%',
  },
  presence_distance_cm: {
    label: 'Khoảng cách phát hiện người',
    help: 'Cảm biến siêu âm coi là "có người" khi vật ở gần hơn khoảng này.',
    min: 2,
    max: 400,
    step: 1,
    integer: false,
    unit: 'cm',
  },
  telemetry_interval_ms: {
    label: 'Chu kỳ gửi dữ liệu',
    help: 'Bao lâu ESP8266 gửi số đo một lần. Dài hơn thì ít dữ liệu hơn nhưng biểu đồ thưa hơn.',
    min: 500,
    max: 60000,
    step: 500,
    integer: true,
    unit: 'ms',
  },
}

export const BOOL_FIELDS: Record<BoolKey, { label: string; help: string }> = {
  auto_light: { label: 'Tự bật đèn sân khi trời tối', help: 'Dùng LED RGB làm đèn sân theo cảm biến ánh sáng.' },
  auto_fan_on_gas: { label: 'Tự bật quạt khi có gas', help: 'Relay quạt bật ngay khi báo động gas.' },
  auto_open_gate: {
    label: 'Tự mở cổng khi có người',
    help: 'Cẩn thận: cổng sẽ mở cho bất kỳ ai đứng trước cảm biến.',
  },
}

/** Which config fields make sense for a device with these capabilities (absent = full home node). */
export function visibleFields(device: Parameters<typeof hasCap>[0]): { num: NumKey[]; bool: BoolKey[] } {
  const num = (Object.keys(NUM_FIELDS) as NumKey[]).filter((k) => {
    if (k === 'presence_distance_cm') return hasCap(device, 'presence')
    if (k === 'light_threshold_pct') return !hasCap(device, 'light_digital') || hasCap(device, 'light_analog')
    return true
  })
  const bool = (Object.keys(BOOL_FIELDS) as BoolKey[]).filter((k) => {
    if (k === 'auto_open_gate') return hasCap(device, 'presence') && hasCap(device, 'door')
    return true
  })
  return { num, bool }
}

/** Returns a Vietnamese message per invalid field (empty object = valid). */
export function validateConfig(c: DeviceConfigBody): Partial<Record<NumKey, string>> {
  const errors: Partial<Record<NumKey, string>> = {}
  for (const [key, f] of Object.entries(NUM_FIELDS) as [NumKey, (typeof NUM_FIELDS)[NumKey]][]) {
    const v = c[key]
    if (typeof v !== 'number' || Number.isNaN(v)) errors[key] = 'Bắt buộc nhập số.'
    else if (f.integer && !Number.isInteger(v)) errors[key] = 'Phải là số nguyên.'
    else if (v < f.min || v > f.max) errors[key] = `Trong khoảng ${f.min}–${f.max}.`
  }
  if (!errors.gas_hysteresis && !errors.gas_threshold && c.gas_hysteresis >= c.gas_threshold) {
    errors.gas_hysteresis = 'Phải nhỏ hơn ngưỡng báo động gas.'
  }
  return errors
}

const REJECTION: Record<string, string> = {
  invalid_json: 'dữ liệu không phải JSON',
  not_an_object: 'dữ liệu không đúng dạng',
  gas_hysteresis_ge_threshold: 'độ trễ gas không nhỏ hơn ngưỡng',
}

/** Device `config_rejected` detail ("out_of_range:gas_threshold", ...) to Vietnamese. */
export function rejectionText(detail: string | null): string {
  if (!detail) return 'không rõ lý do'
  if (REJECTION[detail]) return REJECTION[detail]
  const [kind, key] = detail.split(':')
  const label = (NUM_FIELDS as Record<string, { label: string }>)[key]?.label ?? key
  if (kind === 'out_of_range') return `${label} ngoài phạm vi cho phép`
  if (kind === 'bad_type') return `${label} sai kiểu dữ liệu`
  return detail
}
