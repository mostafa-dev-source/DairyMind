
export type Role = 'viewer' | 'operator' | 'supervisor' | 'administrator';
export type Session = { company: string; role: Role; user: string };
export type Company = { id: string; name: string; region: string };
export type Scenario = {
  preset: string; ambient: number; heatwave: number; demand: number; capacity: number;
  efficiency: number; electricity: number; raw_supply: number; disruption: number; delay: number;
  surplus: number; sensor_fault: boolean; location: string;
};
export type Zone = {
  key: string; name: string; equipment: string; kind: string; temperature: number | null;
  sensor: boolean; target: number; limit: number; band: string; health: number; efficiency: number;
  duty: number; power: number; capacity_kw: number; fill: number;
};
export type Point = { time: string; c: number };
export type Projection = { time: string; hour: number; ambient: number; zones: Record<string, number | null>; power_kw: number };
export type Frame = { hour: number; time: string; ambient: number; kwh: number; zones: Record<string, { temperature: number | null; health: number; duty: number; tank_fill: number | null }> };
export type ForecastDay = { date: string; demand: number; forecast_sales: number; low: number; high: number; sales_low: number; sales_high: number };
export type Forecast = { days: ForecastDay[]; history: { date: string; sold: number; demand: number; surplus: number }[]; horizons: Record<string, Omit<ForecastDay, 'date'>>; unexpected: boolean };
export type Scores = { mae: number; rmse: number; wape: number; bias: number };
export type Model = { selected: string; metrics: Record<string, {validation: Scores; test: Scores}>; interval: number; train_through: string; validation_through: string; test_through: string };
export type Batch = {
  id: string; product: string; quantity: number; zone: string; inspection: string; exposure: number;
  peak_c: number; status: string; risk: number; projected_waste: number; estimated_loss: number;
  remaining_hours: number; produced_at: string; expires_at: string; documentation: string;
  temperature_history: { hour: number; c: number | null }[];
};
export type Decision = {
  id: string; timestamp: string; expires: number; title: string; kind: string; status: string; risk: string;
  explanation: string; cost: number; benefit: string; sources: string[]; uncertainty: string;
  approval: string; evidence: Record<string, unknown>; execution?: unknown;
};
export type Agent = { agent: string; module: string; risk: string; summary: string; evidence: Record<string, unknown>; confidence: string };
export type Match = {id: string; seller: string; seller_name: string; product: string; quantity: number; available: number; price: number; total: number; score: number; quality: string; distance_km: number; hours: number; remaining_hours: number; cold_chain: string; reliability: number };
export type Trade = { id: string; listing: string; buyer: string; seller: string; requester: string; quantity: number; total_cents: number; status: string };
export type Listing = {id: string; batch: string; quantity: number; price: number; audience: string[]};
export type MaterialNeed = {id: string; buyer: string; buyer_name: string; product: string; quantity: number; max_price: number; audience?: string[]};
export type CrisisEvent = { description: string; location: string; source: string; url?: string; published: string | null; indexed?: string | null; origin: string; category: string; supplier: string; route: string; consequence: string; risk: string; uncertainty: string; credibility: string; response: string };
export type Snapshot = {
  company: Company & { capacity: number; supply: number; storage: number; transport: number };
  companies: Company[]; products: Record<string, {name: string; price: number; shelf: number; raw: number; risk_c: number}>;
  source: string; revision: number; hour: number; time: string; scenario: Scenario; use_weather: boolean;
  presets: Record<string, string>; locations: string[]; running: boolean; speed: number; emergency: boolean;
  mode: string; manual: Record<string, number>; zones: Zone[]; timeline: Frame[];
  events: {hour: number; type: string; detail: unknown}[]; actions: Decision[];
  action_plan: { summary: string; updated: string; safety_hold: boolean }; agents: Agent[];
  metrics: Record<string, number>; finance_qar: number; model_card: Record<'demand' | 'sales', Model>;
  climate: {source: string; location: string; current: number; peak: number; heatwave: boolean; hours: Point[]; projections: Projection[];
    risk_zones: string[]; uncertainty: string; history: {days: number; peak_c: number; hot_days: number; source: string; series?: {date: string; max_c: number}[]}};
  forecast: Record<string, Forecast>;
  production: { optimized: Record<string, number>; conventional: Record<string, number>; needs: Record<string, number>;
    demand: Record<string, number>; inventory_targets: Record<string, number>; capacity: number; raw_available: number;
    expected_inbound: number; raw_shortage: number; storage: number; transport: number; cost: number; raw_allocated: number;
    produced_today: number; raw_used_today: number };
  crisis: {risk: string; events: CrisisEvent[]; feed_status: string; advisory: string;
    suppliers: {id: string; name: string; route: string; available: number; lead_hours: number; reliability: number}[] };
  waste: {batches: Batch[]; predicted_waste: number; surplus: Record<string, number>; loss: number};
  recovery: {batch: string; action: string; quantity: number; net: number; avoided: number; reason: string}[];
  marketplace: {matches: Match[]; listings: Listing[]; requirements: MaterialNeed[]; trades: Trade[];
    ledger: {trade: string; signed_cents: number; quantity: number}[]};
  audit: {at: string; actor: string; event: string; details: unknown}[];
};
export type Report = {company: string; scenario: string; hours: number; date: string;
  rows: {key: string; label: string; unit: string; conventional: number | null; ai: number | null; change: number | null; percent: number | null}[];
  series: Record<'conventional' | 'predictive', {hour: number; cold: number; tank: number; energy: number}[]>;
  assumptions: string[];
};
export type Command = (path: string, body?: object, success?: string) => Promise<boolean>;
