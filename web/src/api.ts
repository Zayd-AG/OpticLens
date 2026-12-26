export type Page<T> = { items:T[]; limit:number; offset:number; has_more:boolean }
export type Factory = { id:string; code:string; name:string; timezone:string }
export type Instrument = { id:string; factory_id:string; serial:string; instrument_type:string; status:string; installed_at:string; anomaly_count:number; last_calibration_at:string|null }
export type Anomaly = { id:string; instrument_id:string; metric_code:string; classification:string; window_start?:string; window_end:string; serial?:string; evidence_json?:Record<string,unknown> }
export type Investigation = { id:string; anomaly_report_id:string; instrument_id?:string; serial?:string; status:string; summary:string; created_at:string; classification?:string; metric_code?:string }
export type Task = { id:string; instrument_id:string; factory_id:string; serial:string; status:string; action_code:string; due_at:string|null; version:number; approved_by:string|null; scheduled_start_at:string|null }
export type IngestionWarehouse = {status:string;snapshot_at?:string;attempts:number|null;unique_attempts:number|null;duplicate_attempts:number|null;duplicate_deliveries:number|null;late_attempts:number|null;invalid_attempts:number|null;time_untrusted_attempts:number|null;last_ingest:string|null;conflicts_global:number|null;quarantine_reasons:{reason:string;n:number}[];metadata_completeness:{measurements:number;missing_operator:number;missing_batch:number;missing_environment:number}|null;schema_drift:{incidents:number;compatible_v2_attempts:number}|null}
export type Capability = {status:string;reason:string|null;n:number;unit:string|null;baseline_end:string|null;specification:{revision:string;lower_limit:string|null;upper_limit:string|null}|null;capability:{mean:number;within_sigma:number|null;cp:number|null;cpk:number|null;stability_signals:number;baseline_n:number}|null}
export type Forecast = {status:string;reason:string|null;n:number;unit:string|null;tolerance?:{tolerance:string;configured_by:string};classification?:string;forecast:{selected_method:string|null;predictions:number[];forecast_times:string[];crossing_step:number|null;warning:boolean;backtest:{test:Record<string,Record<string,{mae:number;rmse:number;false_warnings:number}>>}}|null}
export type Job = { id:string; investigation_id:string; method:string; status:string; attempt_count:number; max_attempts:number; result_run_id:string|null; error_code:string|null }
export type AgentRun = { id:string; method:string; report_json:Record<string,unknown>; model:string|null; provider:string|null; tool_call_count:number; input_tokens:number; output_tokens:number; latency_ms:number; created_at:string }
export type Overview = { operational:{factories:number;instruments:number;active_investigations:number;pending_maintenance:number;maintenance_instruments:number;expired_certificates:number;upcoming_calibrations:number;factories_with_reviews:number;suspected_instruments:number}; recent_anomalies:Anomaly[]; anomaly_screening?:{outcome:string;detail:string|null;finished_at:string|null}; ingestion:{status:string;attempts:number|null;last_ingest:string|null;invalid_attempts:number|null}; generated_at:string }
export type Measurement = { measurement_id:string;device_time:string;value:number;unit:string;reference_id:string|null;product_id:string|null;lot_id:string|null }
export type Statistics = { n:number;unit:string|null;data_through:string|null;points:Measurement[];control:{limits:{center:number;lower:number;upper:number;mr_upper:number};signals:{index:number;shift:boolean;variance:boolean;specification_breach:boolean|null}[];baseline_n:number;baseline_end:string;limit_kind:string;specification:null}|null;ewma:{index:number;value:number;lower:number;upper:number;alarm:boolean}[]|null;cusum:boolean[]|null;environment:Record<string,unknown>|null;limitations:string[] }

let token = ''
export function setToken(value:string) { token=value }
export function hasToken() { return !!token }
export async function api<T>(path:string, options:RequestInit = {}):Promise<T> {
  const controller = new AbortController()
  const timeout = window.setTimeout(()=>controller.abort(), 12000)
  try {
    const response = await fetch(path, { ...options, signal:controller.signal, headers: { 'Content-Type':'application/json', Authorization:`Bearer ${token}`, ...(options.headers || {}) } })
    if (!response.ok) {
      const detail = await response.json().catch(()=>({})) as {error?:{message?:string}}
      throw new Error(detail.error?.message || `Request failed (${response.status})`)
    }
    return await response.json() as T
  } finally { window.clearTimeout(timeout) }
}
export function qs(params:Record<string,string|number|undefined|null>) { const q=new URLSearchParams(); Object.entries(params).forEach(([k,v])=>{if(v!==undefined&&v!==null&&v!=='')q.set(k,String(v))});return `?${q}` }
