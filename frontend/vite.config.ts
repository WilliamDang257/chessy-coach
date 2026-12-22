/// <reference types="vitest/config" />
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const backend = 'http://127.0.0.1:8765'

// Dev: Vite (5173) chuyển /api (kể cả WebSocket) và /auth sang backend `python -m backend.app --dev`.
// Build: xuất file tĩnh vào backend/ui để FastAPI phục vụ khi đóng gói.
export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    proxy: {
      '/api': { target: backend, ws: true, changeOrigin: false },
      '/auth': { target: backend, changeOrigin: false },
    },
  },
  build: {
    outDir: '../backend/ui',
    emptyOutDir: true,
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    css: false,
    // Test bấm bàn cờ (userEvent) chậm khi máy bận, ví dụ release.ps1 chạy ngay sau pytest/build:
    // mốc mặc định 5 s gây lỗi chập chờn.
    testTimeout: 20_000,
  },
})
