
export type Step = 'dataset' | 'prediction' | 'classification' | 'surplus' | 'spoilage' | 'quality' | 'thermal' | 'demand' | 'prevention' | 'benchmark' | 'remaining' | 'recovery' | 'approval' | 'report';
export type Status = 'waiting' | 'running' | 'completed' | 'decision' | 'insufficient' | 'failed' | 'skipped';
export type RunStatus = 'running' | 'review' | 'completed' | 'failed';
export type Run = {id: string; company: string; title: string; source: 'synthetic' | 'uploaded' | 'industrial360'; status: RunStatus; created: string; actor: string};
export type RunEvent = {seq: number; node: Step; status: Status; occurred: string; duration_ms: number | null; summary: string; data: unknown};
export type RunState = {run: Run | null; events: RunEvent[]};
export type Latest = Partial<Record<Step, RunEvent>>;
export type DatasetResult = {
  source: string; currency: string | null; as_of: string | null; fingerprint: string;
  counts: Record<string, number>; coverage: Record<string, number>; issues: string[]; issue_count: number;
  analyses: {name: string; available: boolean; requirement: string}[];
};
export type Range = {estimate: number; low: number; high: number};
export type Daily = Range & {day: string};
export type Score = {mae: number; rmse: number; wape: number | null; bias: number; coverage: number; points: number};
export type Product = {
  selected: string; daily: Daily[]; recent: {day: string; actual: number}[]; models: Record<string, {validation: Score; test: Score}>;
  splits: {train_end: string; validation_end: string; test_end: string; observations: number; calibration_windows: number};
};
export type PredictionResult = {
  unit?: 'kg';
  targets: Record<string, {title: string; products: Record<string, Product>; daily: Daily[]; summary: Range; aggregation: string; horizon?: number; partial: boolean}>;
  unavailable: {product_id: string; target: string; available_days: number; reason: string}[]; unavailable_count: number;
  horizon: number; interval_note: string;
  exposure: {currency: string | null; range: Range | null; products: string[]; partial: boolean};
};
export type ClassificationResult = {counts: Record<'surplus' | 'spoilage' | 'quality', number>; out_of_snapshot: number; forecast_linked: number};
export type Batch = {
  batch_id: string; product_id: string; remaining_l: number; at_risk_l: number; days_left: number | null; candidate_date: string | null;
  candidate_basis: string; room_id?: string; equipment_id?: string; supplier_id?: string; peak_c: number | null; limit_c: number | null; forecast_linked: boolean;
  evidence: string; inspection_id?: string;
};
export type Cause = {
  name: string; checked: number; matched: number; event_records: number; event_checked: number; loss_difference_l: number | null;
  supported: boolean; examples: string[];
};
export type BranchResult = {count: number; quantity_l: number; batches: Batch[]; causes: Cause[]};
export type PreventionResult = {actions: {title: string; evidence: string; quantity_l: number | null; basis: string}[]; verified_savings: null; portfolio?: Portfolio};
export type Route = {batch_id: string; product_id: string; route: string; channel: string; route_id: string; quantity_l: number;
  lead_days: number; documentation: string; revenue: number; cost: number; net: number; disposal: boolean};
export type RecoveryResult = {lines: Route[]; currency: string | null; reason: string; excluded_pairs: number;
  current_stock_l?: Record<string, number>; after_proposed_routes_l?: Record<string, number>};
export type Decision = {answer: 'approve' | 'decline' | 'not_required'; notes?: string; actor?: string; at?: string; quality_holds?: number};
export type RouteEconomics = {revenue: number; cost: number; net: number; quantity_l: number};
export type Report = {
  currency: string | null; source: string; dataset_fingerprint: string; forecast_exposure: Range | null; valued_products: string[];
  exposure_partial: boolean; offered_route_scenario: RouteEconomics | null; approved_route_scenario: RouteEconomics | null;
  decision: Decision; verified_savings: null; actual_transactions: number; prevention_actions: number; method: string[];
  portfolio?: Portfolio | null;
  reference_impact?: {cost_savings: number | null; contribution_change: number | null} | null;
  remaining_current_stock_l?: Record<string, number> | null;
};

export const statusText: Record<Status, string> = {
  waiting: 'Waiting', running: 'Running', completed: 'Completed', decision: 'Needs decision',
  insufficient: 'Insufficient data', failed: 'Failed', skipped: 'Skipped',
};

export function duration(ms: number) {
  if (ms < 1) return '<1 ms';
  if (ms < 1000) return Math.round(ms) + ' ms';
  if (ms < 60000) return (ms / 1000).toFixed(1) + ' s';
  return (ms / 60000).toFixed(1) + ' min';
}
import type { Portfolio } from './scenario-details';

