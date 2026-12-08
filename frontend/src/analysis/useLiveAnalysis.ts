import { useEffect, useRef, useState } from 'react'
import type { LiveMessage } from '../api/types'

export type LiveState =
  | { status: 'idle' }
  | { status: 'connecting' }
  | { status: 'lines'; fen: string; depth: number; lines: Extract<LiveMessage, { type: 'lines' }>['lines'] }
  | { status: 'game_over'; result: string; reason: string }
  | { status: 'error'; code: string; message: string }

function streamUrl(): string {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${proto}//${window.location.host}/api/analysis/stream`
}

/**
 * Phân tích trực tiếp qua `WS /api/analysis/stream`. Một kết nối khi đang bật; mỗi lần `fen` đổi gửi
 * lệnh analyze mới (backend tự hủy phân tích cũ). Kết quả gắn với FEN đã nhận, nên cập nhật muộn của
 * thế cờ cũ không bao giờ hiện cho thế cờ mới.
 */
export function useLiveAnalysis(fen: string | null, multipv = 3): LiveState {
  const [received, setReceived] = useState<{ fen: string | null; state: LiveState }>({
    fen: null,
    state: { status: 'idle' },
  })
  const wsRef = useRef<WebSocket | null>(null)
  const fenRef = useRef<string | null>(fen)
  const enabled = fen !== null

  useEffect(() => {
    if (!enabled) return
    const ws = new WebSocket(streamUrl())
    wsRef.current = ws
    ws.onopen = () => {
      if (fenRef.current) ws.send(JSON.stringify({ type: 'analyze', fen: fenRef.current, multipv }))
    }
    ws.onmessage = (ev: MessageEvent<string>) => {
      const msg = JSON.parse(ev.data) as LiveMessage
      if (msg.type === 'lines') {
        setReceived({ fen: msg.fen, state: { status: 'lines', fen: msg.fen, depth: msg.depth, lines: msg.lines } })
      } else if (msg.type === 'game_over') {
        setReceived({ fen: msg.fen, state: { status: 'game_over', result: msg.result, reason: msg.reason } })
      } else {
        setReceived({ fen: fenRef.current, state: { status: 'error', code: msg.code, message: msg.message } })
      }
    }
    ws.onerror = () =>
      setReceived({ fen: fenRef.current, state: { status: 'error', code: 'ws_error', message: 'WebSocket' } })
    return () => {
      wsRef.current = null
      ws.close()
    }
  }, [enabled, multipv])

  useEffect(() => {
    fenRef.current = fen
    const ws = wsRef.current
    if (fen !== null && ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'analyze', fen, multipv }))
    }
  }, [fen, multipv])

  if (fen === null) return { status: 'idle' }
  return received.fen === fen ? received.state : { status: 'connecting' }
}
