import { describe, expect, it } from 'vitest'
import { capsOf, FULL_HOME, hasCap, isDigitalLight, lampName, lightWord } from './capabilities'

describe('capabilities', () => {
  it('treats missing capabilities as a full home node', () => {
    expect(capsOf(null)).toEqual(FULL_HOME)
    expect(hasCap({} as never, 'door')).toBe(true)
    expect(hasCap({ capabilities: undefined } as never, 'presence')).toBe(true)
  })

  it('honours an announced list', () => {
    const room = { capabilities: ['light_digital', 'rgb', 'relay', 'buzzer', 'lcd'] }
    expect(hasCap(room, 'door')).toBe(false)
    expect(hasCap(room, 'presence')).toBe(false)
    expect(hasCap(room, 'rgb')).toBe(true)
    expect(isDigitalLight(room)).toBe(true)
    expect(isDigitalLight(null)).toBe(false)
  })

  it('names light and lamp', () => {
    expect(lightWord(0)).toBe('Tối')
    expect(lightWord(100)).toBe('Sáng')
    expect(lightWord(null)).toBeUndefined()
    expect(lampName({ variant: 'room' })).toBe('Đèn ngủ')
    expect(lampName({ variant: 'home' })).toBe('Đèn sân')
    expect(lampName(null)).toBe('Đèn sân')
  })
})
