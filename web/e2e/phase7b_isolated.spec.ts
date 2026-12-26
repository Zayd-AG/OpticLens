import { test, expect } from '@playwright/test'

test('isolated dashboard renders real inventory and ingestion status',async({page,request})=>{
  const token=process.env.PHASE7B_E2E_TOKEN
  const api=process.env.PHASE7B_E2E_API_URL
  test.skip(!token || !api,'isolated Phase 7B API and token required')
  const headers={Authorization:`Bearer ${token}`}
  const source=await request.get(`${api}/dashboard/overview`,{headers})
  expect(source.ok()).toBeTruthy()
  const instruments=(await source.json()).operational.instruments as number
  await page.goto('/')
  await page.getByLabel('Local API bearer token').fill(token!)
  await page.getByText('Open dashboard').click()
  await expect(page.getByText('Registered instruments').locator('..').locator('strong')).toHaveText(new Intl.NumberFormat().format(instruments))
  await page.getByRole('button',{name:'Instruments',exact:true}).click()
  await expect(page.getByText('Instrument inventory')).toBeVisible()
  await page.getByRole('button',{name:'Ingestion health'}).click()
  await expect(page.getByText('Attempt ledger rows')).toBeVisible()
})
