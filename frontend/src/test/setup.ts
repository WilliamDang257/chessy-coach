import '@testing-library/jest-dom/vitest'
import '../i18n'

// jsdom không có ResizeObserver (react-chessboard dùng để đo kích thước bàn cờ).
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver
