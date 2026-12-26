import { defineConfig } from '@playwright/test'
declare const process: {env: Record<string,string|undefined>}
export default defineConfig({testDir:'./e2e',timeout:60000,expect:{timeout:15000},use:{baseURL:process.env.PHASE7B_E2E_BASE_URL || 'http://127.0.0.1:5173',browserName:'chromium',channel:'msedge',headless:true,viewport:{width:1440,height:900},trace:'retain-on-failure'},reporter:'list'})
