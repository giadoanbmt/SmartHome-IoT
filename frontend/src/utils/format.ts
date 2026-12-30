import { ref } from 'vue'

/** Ticks every second: use in computeds that show "x giây trước" or detect stale data. */
export const now = ref(Date.now())
setInterval(() => (now.value = Date.now()), 1000)

export function fmtNumber(v: number | null | undefined, digits = 1): string {
  return v === null || v === undefined ? '--' : v.toFixed(digits)
}

export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return '--'
  return new Date(iso).toLocaleString('vi-VN', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    day: '2-digit',
    month: '2-digit',
  })
}

export function fmtAgo(iso: string | null | undefined, at: number = now.value): string {
  if (!iso) return 'chưa có dữ liệu'
  const s = Math.max(0, Math.round((at - Date.parse(iso)) / 1000))
  if (s < 5) return 'vừa xong'
  if (s < 60) return `${s} giây trước`
  if (s < 3600) return `${Math.floor(s / 60)} phút trước`
  if (s < 86400) return `${Math.floor(s / 3600)} giờ trước`
  return fmtTime(iso)
}

export function ageSeconds(iso: string | null | undefined, at: number = now.value): number {
  return iso ? (at - Date.parse(iso)) / 1000 : Infinity
}
