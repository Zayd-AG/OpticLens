import { test, expect } from '@playwright/test'
import { readFileSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'

const artifact=resolve('..','data','phase6','supplemental_phase5b_dashboard.json')
const output=resolve('..','data','phase6','supplemental_phase5b_render.json')

test('rendered ingestion completeness matches independent warehouse at every size',async({page})=>{
  const token=process.env.PHASE6_BENCHMARK_TOKEN
  if(!token)throw new Error('PHASE6_BENCHMARK_TOKEN is required')
  const workload=JSON.parse(readFileSync(artifact,'utf8')) as {sizes:{primary_events:number;factory_id:string;event_start:string;event_end:string;independent_warehouse:{measurements:number;missing_operator:number;missing_batch:number;missing_environment:number}}[]}
  await page.goto('/')
  await page.getByLabel('Local API bearer token').fill(token)
  await page.getByText('Open dashboard').click()
  await page.getByRole('button',{name:'Ingestion health'}).click()
  const results: {primary_events:number;expected:number;rendered:string;filter_to_render_ms:number}[]=[]
  for(const item of workload.sizes){
    const started=performance.now()
    await page.getByLabel('Factory filter').selectOption(item.factory_id)
    await page.getByLabel('Start date').fill(item.event_start.slice(0,10))
    // UI date filters include the selected end day; the API artifact uses an
    // exclusive midnight end, so both must select the same single day.
    await page.getByLabel('End date').fill(item.event_start.slice(0,10))
    const number=new Intl.NumberFormat()
    const expected=item.independent_warehouse
    for(const [label,value] of [
      ['Usable measurements',expected.measurements],
      ['Missing operator',expected.missing_operator],
      ['Missing batch',expected.missing_batch],
      ['Missing environment',expected.missing_environment],
    ] as const){
      await expect(page.getByText(label,{exact:true}).locator('..').locator('strong')).toHaveText(number.format(value),{timeout:15000})
    }
    results.push({primary_events:item.primary_events,expected:expected.measurements,
      rendered:number.format(expected.measurements),filter_to_render_ms:performance.now()-started})
  }
  writeFileSync(output,JSON.stringify({results},null,2)+'\n')
})
