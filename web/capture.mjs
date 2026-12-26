import { chromium } from '@playwright/test'
import { mkdir } from 'node:fs/promises'
import path from 'node:path'

const token=process.env.PHASE5_E2E_TOKEN
if(!token)throw new Error('PHASE5_E2E_TOKEN is required')
const dir=process.env.PHASE5_SCREENSHOT_DIR||path.resolve('../data/phase5/screenshots')
await mkdir(dir,{recursive:true})
const browser=await chromium.launch({channel:'msedge',headless:true})
const page=await browser.newPage({viewport:{width:1440,height:900},deviceScaleFactor:1})
await page.goto('http://127.0.0.1:5173/')
await page.getByLabel('Local API bearer token').fill(token)
await page.getByText('Open dashboard').click()
await page.getByText('Registered instruments').waitFor()
const shots=[
  ['01-operations-overview.png','Operations overview'],
  ['02-instruments.png','Instruments'],
  ['03-statistical-analytics.png','Statistical analytics'],
  ['04-investigations.png','Investigations'],
  ['05-ingestion-health.png','Ingestion health'],
  ['06-calibration-maintenance.png','Calibration & maintenance'],
]
for(const [file,label] of shots){
  if(label!=='Operations overview')await page.getByRole('button',{name:label,exact:true}).click()
  if(label==='Instruments'){
    await page.getByText('Instrument inventory').waitFor()
    await page.getByRole('button',{name:/Open F901-/}).first().click()
    await page.getByText('Measurement trend').waitFor()
  }
  if(label==='Statistical analytics'){
    await page.getByRole('combobox').nth(1).selectOption({label:'F901-W00728-PRIMARY'})
    await page.getByText('EWMA alarms').waitFor()
  }
  if(label==='Investigations'){
    await page.getByRole('button',{name:/Review investigation/}).first().click()
    await page.getByText('Evidence catalog').waitFor()
  }
  await page.waitForTimeout(1000)
  await page.screenshot({path:path.join(dir,file),fullPage:true})
  console.log(path.join(dir,file))
}
await browser.close()
