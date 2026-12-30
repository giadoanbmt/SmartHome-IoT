/** Thin fetch wrapper for /api: adds the bearer token and turns error bodies into ApiError(code). */

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly detail: unknown

  constructor(status: number, code: string, detail: unknown = null) {
    super(code)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.detail = detail
  }
}

interface ApiHooks {
  getToken: () => string | null
  onUnauthorized: () => void
}

let hooks: ApiHooks = { getToken: () => null, onUnauthorized: () => {} }

export function configureApi(h: ApiHooks): void {
  hooks = h
}

/** Maps the backend's error shapes to a single machine-readable code. */
export function errorCode(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail
  if (typeof detail === 'string') return detail // e.g. device_offline, invalid_credentials
  if (Array.isArray(detail)) return 'validation_error' // FastAPI 422 list
  if (detail && typeof detail === 'object' && 'status' in detail) {
    // command result: failed -> device error code, timeout -> "timeout"
    const d = detail as { status: string; error: string | null }
    return d.error ?? d.status
  }
  return `http_${status}`
}

export async function api<T>(path: string, init: { method?: string; body?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  const token = hooks.getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  if (init.body !== undefined) headers['Content-Type'] = 'application/json'

  let res: Response
  try {
    res = await fetch(`/api${path}`, {
      method: init.method ?? 'GET',
      headers,
      body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
    })
  } catch {
    throw new ApiError(0, 'network_error')
  }
  const body: unknown = res.status === 204 ? null : await res.json().catch(() => null)
  if (!res.ok) {
    if (res.status === 401 && token) hooks.onUnauthorized()
    throw new ApiError(res.status, errorCode(res.status, body), body)
  }
  return body as T
}
