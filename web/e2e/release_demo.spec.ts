import { test, expect } from '@playwright/test'

async function settled(page: import('@playwright/test').Page) {
  await expect(page.getByText('Loading verified records…')).toHaveCount(0, { timeout: 30000 })
  await page.waitForLoadState('networkidle')
}

test('release demo shows six real synthetic dashboard views', async ({ page, request }) => {
  const token = process.env.OPTICLENS_DEMO_TOKEN
  const api = process.env.OPTICLENS_DEMO_API_URL
  const output = process.env.OPTICLENS_DEMO_SCREENSHOT_DIR
  test.skip(!token || !api || !output, 'isolated release-demo API, token and output required')
  const headers = { Authorization: `Bearer ${token}` }
  const response = await request.get(`${api}/dashboard/overview`, { headers })
  expect(response.ok()).toBeTruthy()
  expect((await response.json()).operational.instruments).toBe(1)

  await page.goto('/')
  await page.getByLabel('Local API bearer token').fill(token!)
  await page.getByText('Open dashboard').click()
  await page.getByLabel('Start date').fill(process.env.OPTICLENS_DEMO_START || '2026-12-25')
  await page.getByLabel('End date').fill(process.env.OPTICLENS_DEMO_END || '2026-12-27')
  await expect(page.getByText('RELEASE-DEMO-01').first()).toBeVisible()
  await settled(page)
  await page.screenshot({ path: `${output}/01-overview.png`, fullPage: true })

  await page.getByRole('button', { name: 'Instruments', exact: true }).click()
  await expect(page.getByText('Instrument inventory')).toBeVisible()
  await page.getByRole('button', { name: 'Open RELEASE-DEMO-01' }).click()
  await expect(page.getByText('Measurement trend')).toBeVisible()
  await expect(page.getByRole('img', { name: /Measurement chart with/ }).first()).toBeVisible()
  await settled(page)
  await page.screenshot({ path: `${output}/02-instruments.png`, fullPage: true })

  await page.getByRole('button', { name: 'Statistical analytics' }).click()
  await expect(page.getByText('Individuals control chart')).toBeVisible()
  await expect(page.getByText('Observations', { exact: true })).toBeVisible()
  await expect(page.getByText('Insufficient evidence: no distinct peer instrument is available in this factory.')).toBeVisible()
  await expect(page.getByLabel('Peer instrument')).toBeDisabled()
  await settled(page)
  await page.screenshot({ path: `${output}/03-analytics.png`, fullPage: true })

  await page.getByRole('button', { name: 'Investigations' }).click()
  await expect(page.getByText('Start an investigation')).toBeVisible()
  await page.getByRole('button', { name: /Review investigation/ }).first().click()
  await expect(page.getByText('Evidence catalog')).toBeVisible()
  await settled(page)
  await page.screenshot({ path: `${output}/04-investigations.png`, fullPage: true })

  await page.getByRole('button', { name: 'Ingestion health' }).click()
  await expect(page.getByText('Attempt ledger rows')).toBeVisible()
  await settled(page)
  await page.screenshot({ path: `${output}/05-ingestion.png`, fullPage: true })

  await page.getByRole('button', { name: 'Calibration & maintenance' }).click()
  await expect(page.getByText('Maintenance actions')).toBeVisible()
  await settled(page)
  await page.screenshot({ path: `${output}/06-maintenance.png`, fullPage: true })
})
