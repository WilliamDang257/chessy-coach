import { afterEach, describe, expect, it, vi } from 'vitest'
import { applyTheme, initTheme, resolveTheme } from './theme'

function mockSystem(light: boolean) {
  const listeners: (() => void)[] = []
  const mq = {
    matches: light,
    addEventListener: (_: string, fn: () => void) => listeners.push(fn),
    removeEventListener: vi.fn(),
  }
  window.matchMedia = vi.fn(() => mq) as unknown as typeof window.matchMedia
  return { mq, fire: () => listeners.forEach((fn) => fn()) }
}

describe('theme', () => {
  afterEach(() => {
    window.localStorage.clear()
    // @ts-expect-error: jsdom không có matchMedia
    delete window.matchMedia
  })

  it('sets data-theme on <html> and caches the choice', () => {
    applyTheme('light')
    expect(document.documentElement.dataset.theme).toBe('light')
    expect(window.localStorage.getItem('ui.theme')).toBe('light')
    applyTheme('dark')
    expect(document.documentElement.dataset.theme).toBe('dark')
  })

  it('initTheme uses the cached choice, dark by default or when invalid', () => {
    initTheme()
    expect(document.documentElement.dataset.theme).toBe('dark')
    window.localStorage.setItem('ui.theme', 'light')
    initTheme()
    expect(document.documentElement.dataset.theme).toBe('light')
    window.localStorage.setItem('ui.theme', 'neon')
    initTheme()
    expect(document.documentElement.dataset.theme).toBe('dark')
  })

  it('system follows prefers-color-scheme and its changes', () => {
    const sys = mockSystem(true)
    expect(resolveTheme('system')).toBe('light')
    applyTheme('system')
    expect(document.documentElement.dataset.theme).toBe('light')
    sys.mq.matches = false
    sys.fire()
    expect(document.documentElement.dataset.theme).toBe('dark')
    applyTheme('light')
    expect(sys.mq.removeEventListener).toHaveBeenCalled()
  })

  it('system without matchMedia falls back to dark', () => {
    expect(resolveTheme('system')).toBe('dark')
  })
})
