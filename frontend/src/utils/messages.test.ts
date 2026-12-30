import { describe, expect, it } from 'vitest'
import { ApiError } from '@/api/client'
import { errorMessage } from './messages'

describe('errorMessage', () => {
  it('explains known codes in Vietnamese', () => {
    expect(errorMessage(new ApiError(409, 'gas_alarm_active'))).toContain('báo động gas')
    expect(errorMessage(new ApiError(409, 'device_offline'))).toContain('mất kết nối')
    expect(errorMessage(new ApiError(504, 'timeout'))).toContain('không phản hồi')
    expect(errorMessage(new ApiError(409, 'unsupported_actuator'))).toContain('không có bộ phận')
    expect(errorMessage(new ApiError(403, 'admin_required'))).toContain('admin')
  })

  it('falls back sensibly', () => {
    expect(errorMessage(new ApiError(409, 'invalid_color'))).toContain('invalid_color')
    expect(errorMessage(new ApiError(502, 'http_502'))).toContain('Máy chủ')
    expect(errorMessage(new Error('boom'))).toBe('Đã có lỗi xảy ra.')
  })
})
