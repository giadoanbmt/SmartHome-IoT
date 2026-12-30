import { ApiError } from '@/api/client'
import type { AlertKind, AlertStatus, EventType, Severity } from '@/api/types'

const ERRORS: Record<string, string> = {
  invalid_credentials: 'Sai tên đăng nhập hoặc mật khẩu.',
  too_many_attempts: 'Đăng nhập sai quá nhiều lần. Vui lòng thử lại sau ít phút.',
  not_authenticated: 'Phiên đăng nhập đã hết hạn, vui lòng đăng nhập lại.',
  admin_required: 'Chỉ tài khoản admin mới được điều khiển thiết bị.',
  device_not_found: 'Không tìm thấy thiết bị.',
  device_offline: 'Thiết bị đang mất kết nối, lệnh chưa được gửi.',
  timeout: 'Thiết bị không phản hồi trong 5 giây. Kiểm tra lại trạng thái thiết bị.',
  mqtt_unavailable: 'Máy chủ đang mất kết nối tới broker MQTT, thử lại sau.',
  unsupported_actuator: 'Thiết bị này không có bộ phận đó.',
  gas_alarm_active: 'Không thể tắt quạt khi đang có báo động gas.',
  validation_error: 'Dữ liệu gửi đi không hợp lệ.',
  network_error: 'Không kết nối được tới máy chủ.',
  alert_resolved: 'Cảnh báo này đã tự kết thúc.',
  alert_not_found: 'Không tìm thấy cảnh báo.',
  range_too_large_for_bucket: 'Khoảng thời gian quá dài cho độ chi tiết này.',
  telegram_not_configured: 'Chưa cấu hình Telegram (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID trong backend/.env).',
}

const DEVICE_REJECTIONS = new Set(['invalid_action', 'invalid_on', 'invalid_color', 'unknown_command', 'invalid_json'])

export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    if (ERRORS[err.code]) return ERRORS[err.code]
    if (DEVICE_REJECTIONS.has(err.code)) return `Thiết bị từ chối lệnh (mã: ${err.code}).`
    if (err.status >= 500) return 'Máy chủ gặp lỗi, thử lại sau.'
    return `Lỗi không xác định (${err.code}).`
  }
  return 'Đã có lỗi xảy ra.'
}

export const EVENT_INFO: Record<EventType, { label: string; tone: 'danger' | 'warning' | 'success' | 'info' }> = {
  boot: { label: 'Thiết bị khởi động', tone: 'info' },
  gas_alarm: { label: 'Phát hiện rò rỉ khí gas', tone: 'danger' },
  gas_clear: { label: 'Nồng độ gas trở lại bình thường', tone: 'success' },
  presence_detected: { label: 'Phát hiện có người', tone: 'warning' },
  presence_cleared: { label: 'Người đã rời đi', tone: 'info' },
  sensor_error: { label: 'Lỗi cảm biến', tone: 'warning' },
  config_rejected: { label: 'Thiết bị từ chối cấu hình', tone: 'warning' },
}

export const DOOR_LABEL = { open: 'Đang mở', closed: 'Đang đóng', moving: 'Đang chuyển động' } as const

export const ALERT_KIND_LABEL: Record<AlertKind, string> = {
  gas_leak: 'Rò rỉ khí gas',
  high_temp: 'Nhiệt độ cao',
  high_humidity: 'Độ ẩm cao',
  device_offline: 'Mất kết nối thiết bị',
  presence: 'Phát hiện có người',
  sensor_error: 'Lỗi cảm biến',
}

export const SEVERITY_INFO: Record<Severity, { label: string; tone: 'danger' | 'warning' | 'info' }> = {
  critical: { label: 'Nghiêm trọng', tone: 'danger' },
  warning: { label: 'Cảnh báo', tone: 'warning' },
  info: { label: 'Thông báo', tone: 'info' },
}

export const ALERT_STATUS_LABEL: Record<AlertStatus, string> = {
  active: 'Đang diễn ra',
  acknowledged: 'Đã xác nhận',
  resolved: 'Đã kết thúc',
}
