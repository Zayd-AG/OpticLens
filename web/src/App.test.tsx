import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import App, { screeningText } from './App'
import { setToken } from './api'

afterEach(()=>{cleanup();vi.unstubAllGlobals()})

const page=(items:unknown[]=[])=>({items,limit:25,offset:0,has_more:false})

describe('screening outcome',()=>{
  const at='2025-12-01T00:00:00Z'
  it('never presents an aborted, skipped, failed or missing scan as clean',()=>{
    expect(screeningText({outcome:'completed',detail:null,finished_at:at})).toContain('All candidate cohorts were screened')
    expect(screeningText({outcome:'completed_with_skips',detail:null,finished_at:at})).toContain('not screened')
    expect(screeningText({outcome:'aborted',detail:'cohort_cap_exceeded',finished_at:at})).toContain('none were screened')
    expect(screeningText({outcome:'failed',detail:'TimeoutError',finished_at:at})).toContain('Coverage is unknown')
    expect(screeningText(undefined)).toContain('not a clean result')
  })
})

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

describe('matched-part peer selection',()=>{
  const instrument=(id:string,factory_id='f')=>({id,factory_id,serial:id,instrument_type:'optical',status:'active',installed_at:'2025-01-01T00:00:00Z',anomaly_count:0,last_calibration_at:null})
  function openAnalytics(instruments:unknown[],agreementStatus='available'){
    const fetcher=vi.fn(async (input:RequestInfo|URL)=>{
      const path=String(input)
      if(!path.includes('/dashboard/factories')&&!path.includes('/dashboard/instruments?')&&!path.includes('/agreement?'))
        return await new Promise<Response>(()=>{})
      const body=path.includes('/dashboard/factories')?page([{id:'f',code:'F901',name:'Factory 901',timezone:'UTC'}])
        :path.includes('/dashboard/instruments?')?page(instruments)
        :path.includes('/agreement?')?{status:agreementStatus,result:agreementStatus==='available'?{n:3,pearson_r:0.9,mean_difference:0.2,bland_altman_limits:[-0.1,0.5],paired_p:0.1}:null,unit:'percent'}
        :path.includes('/dashboard/overview')?{operational:{factories:1,instruments:instruments.length,active_investigations:0,pending_maintenance:0},recent_anomalies:[],ingestion:{status:'unavailable'},generated_at:'2025-12-01T00:00:00Z'}
        :page([])
      return {ok:true,json:async()=>body} as Response
    })
    vi.stubGlobal('fetch',fetcher)
    setToken('test-token')
    render(<App/>)
    fireEvent.click(screen.getByRole('button',{name:/Statistical analytics/}))
    return fetcher
  }

  it('withholds agreement for one instrument without a serial naming suffix',async()=>{
    const fetcher=openAnalytics([instrument('STATION_001')])
    await waitFor(()=>expect(screen.getByText('Insufficient evidence: no distinct peer instrument is available in this factory.')).toBeTruthy())
    expect((screen.getByLabelText('Peer instrument') as HTMLSelectElement).disabled).toBe(true)
    expect(fetcher.mock.calls.some(([path])=>String(path).includes('/agreement?'))).toBe(false)
  })

  it('uses distinct canonical peer IDs and retains available matched statistics',async()=>{
    const fetcher=openAnalytics([instrument('STATION_001'),instrument('Station-2')])
    await waitFor(()=>expect(screen.getByText('Matched parts')).toBeTruthy())
    expect((screen.getByLabelText('Peer instrument') as HTMLSelectElement).value).toBe('Station-2')
    expect(fetcher.mock.calls.some(([path])=>String(path).includes('/instruments/STATION_001/agreement?')&&String(path).includes('peer_id=Station-2'))).toBe(true)
    expect(screen.getByText('3')).toBeTruthy()
  })

  it('withholds agreement when the only other instrument belongs to another factory',async()=>{
    const fetcher=openAnalytics([instrument('STATION_001'),instrument('Station-2','other')])
    await waitFor(()=>expect(screen.getByText('Insufficient evidence: no distinct peer instrument is available in this factory.')).toBeTruthy())
    expect(fetcher.mock.calls.some(([path])=>String(path).includes('/agreement?'))).toBe(false)
  })
})
