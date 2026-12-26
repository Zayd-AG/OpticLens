import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import App from './App'

afterEach(()=>{cleanup();vi.unstubAllGlobals()})

const page=(items:unknown[]=[])=>({items,limit:25,offset:0,has_more:false})

describe('dashboard shell',()=>{
  it('requires a token and navigates with real API response shapes',async()=>{
    const fetcher=vi.fn(async (input:RequestInfo|URL)=>{
      const path=String(input)
      const body=path.includes('/dashboard/factories')?page([{id:'f',code:'F901',name:'Factory 901',timezone:'UTC'}])
        :path.includes('/dashboard/overview')?{operational:{factories:1,instruments:2,active_investigations:0,pending_maintenance:0},recent_anomalies:[],ingestion:{status:'available',attempts:3,last_ingest:null,invalid_attempts:0},generated_at:'2025-12-01T00:00:00Z'}
        :path.includes('/dashboard/ingestion')?{warehouse:{status:'unavailable',attempts:null,unique_attempts:null,duplicate_attempts:null,invalid_attempts:null,last_ingest:null},collector_backlog:{status:'unavailable'},stream_lag:{status:'unavailable'},processing_failures:{status:'unavailable'},scope:{start:'2025-01-01T00:00:00Z',end:'2025-12-28T00:00:00Z'}}
        :page([])
      return {ok:true,json:async()=>body} as Response
    })
    vi.stubGlobal('fetch',fetcher)
    render(<App/>)
    expect(screen.getByLabelText('Local API bearer token')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Local API bearer token'),{target:{value:'test-token'}})
    fireEvent.click(screen.getByText('Open dashboard'))
    await waitFor(()=>expect(screen.getByText('Registered instruments')).toBeTruthy())
    expect(screen.getByText('2')).toBeTruthy()
    fireEvent.click(screen.getByRole('button',{name:/Ingestion health/}))
    await waitFor(()=>expect(screen.getByText('Measurement ingestion health')).toBeTruthy())
    expect(screen.getAllByText('Unavailable').length).toBeGreaterThan(0)
    expect(fetcher).toHaveBeenCalled()
  })
})
