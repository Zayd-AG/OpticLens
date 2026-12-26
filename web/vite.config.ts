import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
declare const process: {env: Record<string,string|undefined>}
const apiTarget=process.env.OPTITRACE_VITE_API_TARGET || 'http://127.0.0.1:8000'
export default defineConfig({ plugins: [react()], server: { proxy: { '/dashboard': apiTarget, '/investigations': apiTarget, '/investigation-jobs': apiTarget, '/maintenance-tasks': apiTarget, '/anomalies': apiTarget, '/health': apiTarget } }, test: { include:['src/**/*.test.{ts,tsx}'], environment: 'jsdom', globals: true } })
