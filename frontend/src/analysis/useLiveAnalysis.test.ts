import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useLiveAnalysis } from './useLiveAnalysis'

class FakeSocket {
  static instances: FakeSocket[] = []
  static OPEN = 1
  readyState = 0
  sent: unknown[] = []
  onopen: (() => void) | null = null
  onmessage: ((ev: { data: string }) => void) | null = null
  onerror: (() => void) | null = null
  closed = false
  url: string
  constructor(url: string) {
    this.url = url
    FakeSocket.instances.push(this)
  }
  send(data: string) {
    this.sent.push(JSON.parse(data))
  }
  close() {
    this.closed = true
  }
  open() {
    this.readyState = 1
    this.onopen?.()
  }
  receive(msg: unknown) {
    this.onmessage?.({ data: JSON.stringify(msg) })
  }
}

const A = '8/8/8/8/8/8/8/K6k w - - 0 1'
const B = '8/8/8/8/8/8/8/K6k b - - 0 1'

describe('useLiveAnalysis', () => {
  beforeEach(() => {
    FakeSocket.instances = []
    vi.stubGlobal('WebSocket', FakeSocket)
  })
  afterEach(() => vi.unstubAllGlobals())

  it('sends analyze for each position and ignores stale updates', () => {
    const { result, rerender, unmount } = renderHook(({ fen }) => useLiveAnalysis(fen), {
      initialProps: { fen: A as string | null },
    })
    const ws = FakeSocket.instances[0]
    expect(ws.url).toMatch(/\/api\/analysis\/stream$/)
    act(() => ws.open())
    expect(ws.sent).toEqual([{ type: 'analyze', fen: A, multipv: 3 }])
    expect(result.current.status).toBe('connecting')

    const line = { rank: 1, cp: 10, mate: null, pv_uci: ['a1a2'], pv_san: ['Ka2'] }
    act(() => ws.receive({ type: 'lines', fen: A, depth: 12, lines: [line] }))
    expect(result.current).toMatchObject({ status: 'lines', depth: 12 })

    rerender({ fen: B })
    expect(ws.sent).toHaveLength(2)
    act(() => ws.receive({ type: 'lines', fen: A, depth: 13, lines: [line] })) // cũ, phải bỏ qua
    expect(result.current.status).toBe('connecting')

    rerender({ fen: null })
    expect(result.current.status).toBe('idle')
    expect(ws.closed).toBe(true)
    unmount()
  })
})
