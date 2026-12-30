import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api, configureApi, errorCode } from './client'

describe('errorCode', () => {
  it('maps every backend error shape to one code', () => {
    expect(errorCode(409, { detail: 'device_offline' })).toBe('device_offline')
    expect(errorCode(422, { detail: [{ loc: ['body', 'color'], msg: 'bad' }] })).toBe('validation_error')
    expect(errorCode(409, { detail: { id: 'x', status: 'failed', error: 'gas_alarm_active' } })).toBe(
      'gas_alarm_active',
    )
    expect(errorCode(504, { detail: { id: 'x', status: 'timeout', error: null } })).toBe('timeout')
    expect(errorCode(500, null)).toBe('http_500')
  })
})

function mockFetch(status: number, body: unknown) {
  const fn = vi.fn(async () => new Response(JSON.stringify(body), { status }))
  vi.stubGlobal('fetch', fn)
  return fn
}

describe('api', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('sends the bearer token and JSON body', async () => {
    configureApi({ getToken: () => 'tok', onUnauthorized: () => {} })
    const fetchMock = mockFetch(200, { ok: true })
    await expect(api('/devices/x/commands/relay', { method: 'POST', body: { on: true } })).resolves.toEqual({
      ok: true,
    })
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/devices/x/commands/relay')
    expect((init.headers as Record<string, string>).Authorization).toBe('Bearer tok')
    expect(init.body).toBe('{"on":true}')
  })

  it('calls onUnauthorized on 401 only when a token was sent', async () => {
    const onUnauthorized = vi.fn()
    configureApi({ getToken: () => 'tok', onUnauthorized })
    mockFetch(401, { detail: 'not_authenticated' })
    await expect(api('/auth/me')).rejects.toMatchObject({ status: 401, code: 'not_authenticated' })
    expect(onUnauthorized).toHaveBeenCalledOnce()

    configureApi({ getToken: () => null, onUnauthorized })
    mockFetch(401, { detail: 'invalid_credentials' })
    await expect(api('/auth/login', { method: 'POST', body: {} })).rejects.toBeInstanceOf(ApiError)
    expect(onUnauthorized).toHaveBeenCalledOnce() // a failed login is not a session expiry
  })

  it('turns a network failure into network_error', async () => {
    configureApi({ getToken: () => null, onUnauthorized: () => {} })
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new TypeError('Failed to fetch'))))
    await expect(api('/health')).rejects.toMatchObject({ status: 0, code: 'network_error' })
  })
})
