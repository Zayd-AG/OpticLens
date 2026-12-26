import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
export default defineConfig({ plugins: [react()], server: { proxy: { '/dashboard': 'http://127.0.0.1:8000', '/investigations': 'http://127.0.0.1:8000', '/investigation-jobs': 'http://127.0.0.1:8000', '/maintenance-tasks': 'http://127.0.0.1:8000', '/anomalies': 'http://127.0.0.1:8000', '/health': 'http://127.0.0.1:8000' } }, test: { include:['src/**/*.test.{ts,tsx}'], environment: 'jsdom', globals: true } })
