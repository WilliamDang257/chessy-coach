import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'
import '../i18n'

// Không bật globals của Vitest nên Testing Library không tự dọn DOM giữa các test.
afterEach(cleanup)

// jsdom không có ResizeObserver (react-chessboard dùng để đo kích thước bàn cờ).
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver
