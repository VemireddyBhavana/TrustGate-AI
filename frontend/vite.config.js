import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
  const { DEV_BACKEND_ORIGIN: target = 'http://127.0.0.1:8000' } = loadEnv(mode, process.cwd(), 'DEV_')
  const backend = new URL(target)
  if (backend.protocol !== 'http:' || backend.hostname !== '127.0.0.1' || backend.origin !== target) {
    throw new Error('DEV_BACKEND_ORIGIN must be a loopback HTTP origin such as http://127.0.0.1:8000.')
  }

  return {
    plugins: [react(), tailwindcss()],
    server: {
      host: '127.0.0.1',
      port: 5173,
      strictPort: true,
      headers: {
        'Referrer-Policy': 'no-referrer',
        'X-Content-Type-Options': 'nosniff',
        'X-Frame-Options': 'DENY',
        'Content-Security-Policy': "frame-ancestors 'none'",
      },
      proxy: { '/api': { target, changeOrigin: true } },
    },
    test: { environment: 'jsdom', testTimeout: 15000 },
  }
})
