
import { lazy, Suspense, useState } from 'react';
import { Badge, Chart, DownloadButton, Table, number } from '../ui';
import type { Latest, Step } from './types';
import type { ThermalData } from './thermal360';
import { PolicyRanking, ScenarioResults, referenceLabel } from './scenario-details';
import type { Portfolio } from './scenario-details';

const Thermal360 = lazy(() => import('./thermal360'));
const kg = (value: number) => number(value, 1) + ' kg';
const qar = (value: number) => 'QAR ' + number(value, 2);
const title = (value: string) => value.replaceAll('_', ' ');
const moneyKeys: Record<string, string> = {
  sales: 'Normal sales', customer_revenue: 'Conditional customer revenue', production: 'Production',
  electricity: 'Electricity', routine_transport: 'Routine transport', maintenance: 'Routine maintenance',
  disposal: 'Disposition provision', implementation: 'Priced implementation', route_transport: 'Recovery transport',
  route_processing: 'Recovery processing', revenue: 'Total revenue', total_cost: 'Total cost', contribution: 'Contribution',
};
const balanceKeys: Record<string, string> = {
  demand_kg: 'Demand', produced_kg: 'Produced', sold_kg: 'Sold', surplus_kg: 'Surplus',
  spoiled_kg: 'Spoilage', unmet_kg: 'Unmet demand', raw_l: 'Raw milk used',
};
type Money = Record<string, number>;
type Balance = Record<string, number>;
type Cohort = {batch_id: string; product_id: string; qa: string; expires_on: string; surplus_kg: number; spoiled_kg: number;
  uncertain_kg: number; eligible_surplus_kg: number; room: string; truck: string; supplier: string; max_room_c: number; max_truck_c: number;
  recorded_causes: string[]; forecast_30_day_loss_kg: number; movement: {asset_id: string; timestamp: string}[]};
type Branch = {
  branch: 'surplus' | 'spoilage' | 'quality'; quantity_kg: number; rows: Cohort[];
  causes: {name: string; associated_kg: number; cohorts: number; examples: string[]}[];
  signals: {name: string; target: string; flagged: number; comparison: number; mean_difference_kg: number | null}[];
  unsupported: string[]; basis: string;
};
type TriageData = {day: string; rows: Cohort[]; totals: Record<'surplus_kg' | 'spoiled_kg' | 'uncertain_kg' | 'eligible_surplus_kg', number>};
type PlanLine = {day: string; product_id: string; demand_kg: number; required_kg: number; planned_kg: number; simulated_produced_kg: number; raw_l: number};
type Policy = {name: string; services: string[]; balance: Balance; financial: Money};
type Prevention = {selected: string; production_plan: PlanLine[]; alternatives: Policy[]; model_basis: string; planning_basis: string;
  portfolio?: Portfolio;
  capacity: {product_kg: Record<string, number>; total_kg: number; expected_raw_l: number};
  implementation: {name: string; asset: string; cost_qar: number | null; observations: number}[]; quality_actions: string[]};
type Score = {mae: number; rmse: number; wape: number | null; bias: number};
type Evaluation = {cutoff: string; from: string; through: string; source: string; rows: number; policy: string; error?: string;
  results: Record<string, {model: Score; seasonal_naive: Score; coverage_pct: number; observations: number}>};
type Daily = {day: string; analogue: string; produced_kg: number; surplus_kg: number; spoiled_kg: number; raw_available_l: number; raw_l: number};
type Replay = {baseline: Policy & {daily: Daily[]}; assisted: Policy & {daily: Daily[]}; analogue_from: string; analogue_through: string; evaluation: Evaluation;
  prevention_cost_savings_qar: number; prevention_contribution_change_qar: number; portfolio?: Portfolio};
type Remaining = {baseline: Balance; assisted: Balance; cutoff: TriageData['totals']};
type Recovery = {policy: string; reference?: string; unreleased_surplus_kg: number; remaining_spoiled_kg: number; actual_transactions: number;
  totals: {quantity_kg: number; revenue: number; transport: number; processing: number; disposal_released: number; net_incremental: number};
  customers: {customer_id: string; industry: string; accepted_class: string; daily_capacity_kg: number; price_qar_per_kg: number;
    transport_qar_per_kg: number; processing_qar_per_kg: number; qualification_required: string; verified_real_buyer: string}[];
  lines: {day: string; product_id: string; customer_id: string; industry: string; quantity_kg: number; qualification: string}[]};
type Finance = {scenario: string; forecast_exposure: {estimate: number; low: number; high: number}; expected_cost_savings: number;
  portfolio?: Portfolio;
  expected_contribution_change: number; conventional: Money; ai_prevention_only: Money; ai_with_approved_conditional_recovery: Money | null;
  remaining: {surplus_kg: number; spoiled_kg: number}; baseline_balance: Balance; assisted_balance: Balance; actual_transactions: number;
  calculation_trace: {line: string; formula: string; sources: string}[];
  approved_plan: {answer: string; notes?: string; actor?: string; quality_holds: number}; fingerprint: string; evaluation: Evaluation};

function Metrics({items}: {items: [string, string][]}) {
  return <dl className="wf-metrics">{items.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>;
}

function Balances({baseline, assisted}: {baseline: Balance; assisted: Balance}) {
  return <Table columns={['Cohort balance', 'Conventional', 'AI-assisted', 'Difference']} rows={Object.entries(balanceKeys).map(([key, label]) => {
    const format = key === 'raw_l' ? (amount: number) => number(amount, 1) + ' L' : kg;
    return [label, format(baseline[key]), format(assisted[key]), format(assisted[key] - baseline[key])];
  })}/>;
}

function Cohorts({rows}: {rows: Cohort[]}) {
  return <Table columns={['Cohort', 'Surplus', 'Spoiled', 'Awaiting QA clearance', 'QA record and evidence']} rows={rows.map(row => [
    <strong>{row.batch_id}</strong>, kg(row.surplus_kg), kg(row.spoiled_kg), kg(row.uncertain_kg),
    <details><summary>{title(row.qa)}</summary><p>{row.recorded_causes.map(title).join(' · ')}</p>
      <p>{row.room} {number(row.max_room_c, 2)}°C · {row.truck} {number(row.max_truck_c, 2)}°C · Supplier {row.supplier} · Expiry {row.expires_on}</p>
      <p>{row.movement.map(record => record.asset_id + ' at ' + record.timestamp.slice(11, 16)).join(' → ')}</p>
      <p>Modeled 30-day loss for this product {kg(row.forecast_30_day_loss_kg)}.</p>
    </details>,
  ])}/>;
}

function Triage({data}: {data: TriageData}) {
  return <><Metrics items={[
    ['Recorded surplus', kg(data.totals.surplus_kg)], ['Recorded spoilage', kg(data.totals.spoiled_kg)],
    ['Surplus awaiting QA clearance', kg(data.totals.uncertain_kg)], ['Released surplus', kg(data.totals.eligible_surplus_kg)],
  ]}/><p className="help">{data.day} · Synthetic cohort and QA records.</p>
    <p className="help">The amount awaiting QA clearance is included in recorded surplus. A documented QA decision is required before it can enter recovery matching.</p>
    <Cohorts rows={data.rows}/></>;
}

function BranchEvidence({data}: {data: Branch}) {
  return <>
    <Metrics items={[[data.branch === 'quality' ? 'Awaiting QA clearance' : 'Cutoff cohort quantity', kg(data.quantity_kg)]]}/>
    <Cohorts rows={data.rows}/>
    {data.causes.length > 0 && <Table columns={['Recorded cause', 'Linked historical cohorts', 'Associated quantity', 'Example cohort IDs']} rows={data.causes.map(row => [
      row.name, number(row.cohorts), kg(row.associated_kg), row.examples.join(', '),
    ])}/>}
    {data.signals.length > 0 && <details className="wf-detail" open><summary>Historical associations</summary>
      <Table columns={['Signal', 'Flagged cohorts', 'Comparison cohorts', 'Mean difference']} rows={data.signals.map(row => [
        row.name, row.flagged, row.comparison, row.mean_difference_kg === null ? 'Not estimable' : kg(row.mean_difference_kg),
      ])}/></details>}
    <p className="help">{data.basis} Unsupported analyses include {data.unsupported.join(', ')}.</p>
  </>;
}

function ProductionPlan({data}: {data: Prevention}) {
  const [filter, setFilter] = useState('');
  const products = [...new Set(data.production_plan.map(line => line.product_id))];
  const lines = data.production_plan.filter(line => !filter || line.product_id === filter);
  return <>
    <div className="inline"><strong>30-day production plan</strong><select aria-label="Plan product" value={filter} onChange={event => setFilter(event.target.value)}>
      <option value="">All products</option>{products.map(product => <option key={product}>{product}</option>)}
    </select></div>
    <Metrics items={[
      ['Scenario demand', kg(lines.reduce((sum, line) => sum + line.demand_kg, 0))],
      ['Required before constraints', kg(lines.reduce((sum, line) => sum + line.required_kg, 0))],
      ['Planned output', kg(lines.reduce((sum, line) => sum + line.planned_kg, 0))],
      ['Planned raw milk', number(lines.reduce((sum, line) => sum + line.raw_l, 0), 1) + ' L'],
    ]}/>
    <details className="wf-detail"><summary>Daily product plan · {data.selected}</summary><Table columns={['Date', 'Product', 'Demand', 'Required', 'Ordered', 'Simulated output', 'Planned raw milk']}
      rows={lines.map(row => [row.day, row.product_id, kg(row.demand_kg), kg(row.required_kg), kg(row.planned_kg), kg(row.simulated_produced_kg), number(row.raw_l, 1) + ' L'])}/>
    </details>
    <p className="help">{data.planning_basis}</p>
  </>;
}

function Interventions({data}: {data: Prevention}) {
  return <>
    {data.portfolio ? <PolicyRanking data={data.portfolio}/> : <p><strong>Selected policy</strong> {data.selected}</p>}
    {data.portfolio && <p className="help">The options below apply to the report reference case, {referenceLabel(data.portfolio)}.</p>}
    <Table columns={['Policy in reference case', 'Priced implementation', 'Cost', 'Contribution', 'Unmet demand']} rows={data.alternatives.map(row => [
      row.name, qar(row.financial.implementation), qar(row.financial.total_cost), qar(row.financial.contribution), kg(row.balance.unmet_kg),
    ])}/>
    {data.implementation.length > 0 && <Table columns={['Service option', 'Asset', 'Median repair proxy', 'Recorded cost observations']}
      rows={data.implementation.map(row => [row.name, row.asset, row.cost_qar === null ? 'Unpriced' : qar(row.cost_qar), row.observations])}/>}
    <p className="help">QA investigation also covers {data.quality_actions.join(', ')}. The dataset supplies no measured effects or cost for these QA interventions.</p>
    <p className="help">{data.model_basis}</p>
    <ProductionPlan data={data}/>
    {data.portfolio && <ScenarioResults data={data.portfolio}/>}
  </>;
}

function Holdout({data}: {data: Evaluation}) {
  if (data.error) return <p className="wf-callout">Holdout scoring unavailable. {data.error}</p>;
  return <>
    <p className="help">Historical cutoff {data.cutoff} · Future holdout {data.from} to {data.through} · {data.rows} product-day rows.</p>
    <Table columns={['Target', 'Estimate', 'MAE (kg)', 'RMSE (kg)', 'WAPE', 'Bias (kg)', 'Interval coverage']} rows={Object.entries(data.results).flatMap(([target, values]) =>
      ([['Selected model', values.model], ['Seasonal naive', values.seasonal_naive]] as [string, Score][]).map(([name, stats]) => [
        title(target), name, number(stats.mae, 2), number(stats.rmse, 2), stats.wape === null ? '—' : number(stats.wape, 2) + '%',
        number(stats.bias, 2), name === 'Selected model' ? number(values.coverage_pct, 1) + '%' : '—',
      ]))}/>
    <p className="help">{data.policy} The seasonal-naive score uses the last seven historical values.</p>
  </>;
}

function Benchmark({data}: {data: Replay}) {
  return <>
    <p className="help">Both policies use the {data.analogue_from} to {data.analogue_through} recorded analogue{data.portfolio ? ` for ${referenceLabel(data.portfolio)}` : ''}.</p>
    <Metrics items={[
      ['Priced implementation', qar(data.assisted.financial.implementation)],
      ['Modeled cost savings before recovery', qar(data.prevention_cost_savings_qar)],
      ['Modeled contribution change before recovery', qar(data.prevention_contribution_change_qar)],
    ]}/>
    <Balances baseline={data.baseline.balance} assisted={data.assisted.balance}/>
    <Chart title="Simulated daily surplus and spoilage comparison" unit=" kg" labels={data.baseline.daily.map(row => row.day.slice(5))}
      traces={[
        {name: 'Conventional loss', color: '#ff9d92', values: data.baseline.daily.map(row => row.surplus_kg + row.spoiled_kg)},
        {name: 'AI-assisted loss', color: '#77e2b9', values: data.assisted.daily.map(row => row.surplus_kg + row.spoiled_kg)},
      ]}/>
    <details className="wf-detail" open><summary>Future holdout accuracy · Evaluation only</summary><div className="wf-detail-body"><Holdout data={data.evaluation}/></div></details>
    {data.portfolio && <ScenarioResults data={data.portfolio}/>}
  </>;
}

function Matches({data}: {data: Recovery}) {
  const grouped = Object.values(data.lines.reduce<Record<string, {id: string; industry: string; amount: number; days: Set<string>}>>((index, line) => {
    const group = index[line.customer_id] ??= {id: line.customer_id, industry: line.industry, amount: 0, days: new Set()};
    group.amount += line.quantity_kg; group.days.add(line.day);
    return index;
  }, {}));
  return <>
    <Metrics items={[
      ['Conditionally matched spoilage', kg(data.totals.quantity_kg)], ['Surplus still on hold', kg(data.unreleased_surplus_kg)],
      ['Spoilage left after conditional routes', kg(data.remaining_spoiled_kg)], ['Conditional contribution', qar(data.totals.net_incremental)],
    ]}/>
    <p className="wf-callout">{data.policy}</p>
    {data.reference && <p className="help">Approval scope covers this report reference case. Other hypothetical cases show their own conditional matches under Paired comparison.</p>}
    <Table columns={['Fictional customer', 'Industry', 'Accepted class', 'Daily capacity', 'Price / kg', 'Proposed kg', 'Qualification']}
      rows={data.customers.map(customer => [
        customer.customer_id, title(customer.industry), title(customer.accepted_class), kg(customer.daily_capacity_kg),
        qar(customer.price_qar_per_kg), grouped.find(row => row.id === customer.customer_id) ? kg(grouped.find(row => row.id === customer.customer_id)!.amount) : '—',
        <Badge tone="amber">{customer.accepted_class === 'surplus' ? 'Surplus held' : 'Pending qualification'}</Badge>,
      ])}/>
    {data.lines.length > 0 && <details className="wf-detail"><summary>Daily conditional allocations</summary>
      <Table columns={['Day', 'Product', 'Customer', 'Class', 'Quantity']} rows={data.lines.map(line => [
        line.day, line.product_id, line.customer_id, title(line.industry), kg(line.quantity_kg),
      ])}/></details>}
  </>;
}

function FinanceReport({data}: {data: Finance}) {
  return <>
    <Metrics items={[
      ['Modeled cost savings', qar(data.expected_cost_savings)], ['Modeled contribution change', qar(data.expected_contribution_change)],
      ['Unrecovered surplus', kg(data.remaining.surplus_kg)], ['Remaining spoiled material', kg(data.remaining.spoiled_kg)],
      ['Predicted loss exposure', qar(data.forecast_exposure.estimate)],
    ]}/>
    <p className="wf-callout">Synthetic report reference · {data.portfolio ? referenceLabel(data.portfolio) : title(data.scenario)} · {data.approved_plan.answer === 'approve' ? 'Conditional plan approved' : 'Recovery plan declined'}. Verified savings are unavailable. {data.actual_transactions} actual transactions.</p>
    <Table columns={['Cash flow', 'Conventional', 'AI prevention', 'AI with approved conditional recovery']} rows={Object.entries(moneyKeys).map(([key, label]) => [
      label, qar(data.conventional[key]), qar(data.ai_prevention_only[key]),
      data.ai_with_approved_conditional_recovery ? qar(data.ai_with_approved_conditional_recovery[key]) : '—',
    ])}/>
    <p className="help">Predicted loss exposure range {qar(data.forecast_exposure.low)} to {qar(data.forecast_exposure.high)}. Exposure and replay cash flow use separate scopes. They are never booked together.</p>
    <details className="wf-detail" open><summary>Financial calculation trace</summary><div className="wf-detail-body">
      <Table columns={['Line', 'Calculation', 'Sources and assumptions']} rows={data.calculation_trace.map(row => [row.line, row.formula, row.sources])}/>
      <p className="wf-hash help">Historical source fingerprint <code>{data.fingerprint}</code></p></div></details>
    <details className="wf-detail"><summary>Future holdout scorecard</summary><div className="wf-detail-body"><Holdout data={data.evaluation}/></div></details>
    {data.portfolio && <ScenarioResults data={data.portfolio}/>}
    {data.approved_plan.notes && <p>Supervisor notes · {data.approved_plan.notes}</p>}
    <div><DownloadButton report={data} name="dairymind-industrial360-impact.json"/></div>
  </>;
}

export function IndustrialDetails({step, data, latest}: {step: Step; data: unknown; latest: Latest}) {
  switch (step) {
    case 'classification': return <Triage data={data as TriageData}/>;
    case 'surplus':
    case 'spoilage':
    case 'quality': return <BranchEvidence data={data as Branch}/>;
    case 'thermal': return <Suspense fallback={<p role="status">Opening 3D thermal replay…</p>}><Thermal360 initial={data as ThermalData}/></Suspense>;
    case 'prevention': return <Interventions data={data as Prevention}/>;
    case 'benchmark': return <Benchmark data={data as Replay}/>;
    case 'remaining': {
      const remaining = data as Remaining;
      return <><Balances baseline={remaining.baseline} assisted={remaining.assisted}/><p className="help">Amounts are summed across daily independent cohorts. The archive's cutoff contains {kg(remaining.cutoff.uncertain_kg)} of recorded surplus awaiting QA clearance.</p></>;
    }
    case 'recovery': return <Matches data={data as Recovery}/>;
    case 'report': return <FinanceReport data={data as Finance}/>;
    case 'demand': return latest.prevention?.data ? <ProductionPlan data={latest.prevention.data as Prevention}/> : null;
    default: return null;
  }
}
