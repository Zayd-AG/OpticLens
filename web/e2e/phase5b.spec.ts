import { test, expect } from '@playwright/test'

test('capability, forecast, completeness and alerts render real API values',async({page,request})=>{
  const token=process.env.PHASE5_E2E_TOKEN
  if(!token)throw new Error('PHASE5_E2E_TOKEN is required')
  const headers={Authorization:`Bearer ${token}`}
  await page.goto('/')
  await page.getByLabel('Local API bearer token').fill(token)
  await page.getByText('Open dashboard').click()
  await page.getByRole('button',{name:'Statistical analytics'}).click()
  await page.getByRole('combobox').nth(1).selectOption({label:'F901-W00728-PRIMARY'})
  await expect(page.getByText('Process capability')).toBeVisible()
  const inventory=await request.get('http://127.0.0.1:8000/dashboard/instruments?search=F901-W00728-PRIMARY',{headers})
  expect(inventory.ok()).toBeTruthy()
  const instrument=(await inventory.json()).items[0].id as string
  const query='metric_code=optical_transmission&start=2025-01-01T00%3A00%3A00Z&end=2025-12-28T23%3A59%3A59Z'
  const capability=await request.get(`http://127.0.0.1:8000/dashboard/instruments/${instrument}/capability?${query}`,{headers})
  expect(capability.ok()).toBeTruthy()
  const cap=await capability.json() as {status:string;reason:string}
  await expect(page.getByText(cap.reason)).toBeVisible()
  const forecast=await request.get(`http://127.0.0.1:8000/dashboard/instruments/${instrument}/forecast?${query}`,{headers})
  expect(forecast.ok()).toBeTruthy()
  const predicted=await forecast.json() as {status:string;reason:string}
  await expect(page.getByText(predicted.reason)).toBeVisible()
  await page.getByRole('button',{name:'Ingestion health'}).click()
  const health=await request.get('http://127.0.0.1:8000/dashboard/ingestion?start=2025-01-01T00%3A00%3A00Z&end=2025-12-28T23%3A59%3A59Z',{headers})
  const count=(await health.json()).warehouse.metadata_completeness.measurements as number
  await expect(page.getByText('Usable measurements').locator('..').locator('strong')).toHaveText(new Intl.NumberFormat().format(count))
  await page.getByRole('button',{name:'Calibration & maintenance'}).click()
  await expect(page.getByText('Calibration and maintenance alerts')).toBeVisible()
  const alerts=await request.get('http://127.0.0.1:8000/dashboard/calibration-alerts?limit=30',{headers})
  const first=(await alerts.json()).items[0] as {kind:string;serial:string}
  expect(first).toBeTruthy()
  await expect(page.getByText(first.serial).first()).toBeVisible()
})
