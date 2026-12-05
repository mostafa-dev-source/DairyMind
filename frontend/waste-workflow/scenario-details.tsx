import { Badge, Table, number } from '../ui';

type Projection = {balance: Record<string, number>; financial: Record<string, number | null>; loss: number; exposure: number | null};
export type Scenario = {
  id: string; label: string; status: 'evaluated' | 'insufficient'; kind: 'historical analogue' | 'hypothetical';
  observed: number; evidence: string; assumptions: string; sources: string[]; components: string[];
  inputs: Record<string, number | string | boolean> | null;
  baseline?: Projection; assisted?: Projection; cost_savings?: number | null; contribution_change?: number | null;
  interaction?: {baseline: number | null; assisted: number | null};
  daily_plan?: Record<string, number | string>[];
  policy_outcomes?: {policy: string; loss: number; unmet: number; implementation: number | null; cost: number | null; contribution: number | null}[];
  recovery?: {quantity: number; candidate_ids: string[]; remaining_spoiled: number};
};
export type Portfolio = {
  cases: Scenario[]; reference: string | null; selected_policy: string | null; unit: 'kg' | 'L-eq'; currency: string | null;
  objective?: string; regret_unit?: string | null; reference_basis: string; excluded_products?: string[];
  policy_ranking: {policy: string; max_regret: number; mean_regret: number; regret_by_case: Record<string, number>}[];
  method?: string[];
  rate_validation?: Record<string, {median_absolute_error_percentage_points: number; test_rows: number; test_start: string}>;
};

export const referenceLabel = (data: Portfolio) => data.cases.find(item => item.id === data.reference)?.label;
const amount = (value: number | null | undefined, unit: string | null) =>
  value == null || unit == null ? 'Unavailable' : (unit === 'kg' || unit === 'L-eq' ? number(value, 1) + ' ' + unit : unit + ' ' + number(value, 2));

export function PolicyRanking({data}: {data: Portfolio}) {
  return data.selected_policy && <>
    <p><strong>Selected plan</strong> {data.selected_policy}</p>
    <p className="help">{data.objective}</p>
    <Table columns={['Policy tested across scenarios', 'Worst-case regret', 'Mean regret']} rows={data.policy_ranking.map(row => [
      row.policy === data.selected_policy ? <strong>{row.policy}</strong> : row.policy,
      amount(row.max_regret, data.regret_unit ?? data.currency), amount(row.mean_regret, data.regret_unit ?? data.currency),
    ])}/>
  </>;
}

const physicalFields = [
  ['demand', 'Demand'], ['produced', 'Produced'], ['sold', 'Sold'], ['surplus', 'Remaining surplus'],
  ['spoiled', 'Spoiled'], ['unmet', 'Unmet demand'], ['expiry_exposure', 'Surplus at risk of expiry'],
];

export function ScenarioBalance({item, unit}: {item: Scenario; unit: Portfolio['unit']}) {
  const {baseline, assisted} = item;
  if (!baseline || !assisted) return null;
  return <Table columns={['Cohort balance', 'Conventional', 'AI-assisted']} rows={physicalFields.flatMap(([key, label]) => {
    const field = unit === 'kg' ? key + '_kg' : key;
    if (key === 'expiry_exposure' && !(baseline.balance[field] || assisted.balance[field])) return [];
    return [[label, amount(baseline.balance[field], unit), amount(assisted.balance[field], unit)]];
  })}/>;
}

function ScenarioEvidence({item, data}: {item: Scenario; data: Portfolio}) {
  const {baseline, assisted} = item;
  const finances = data.unit === 'kg'
    ? [['implementation', 'Priced implementation'], ['total_cost', 'Total cost'], ['contribution', 'Contribution']]
    : [['sales', 'Sales'], ['production', 'Production'], ['disposal', 'Disposition'], ['implementation', 'Implementation'],
      ['priced_operating_cost', 'Priced operating cost subtotal'], ['priced_contribution', 'Priced contribution subtotal']];
  const priced = data.unit === 'L-eq' ? 'Priced subtotal ' : '';
  return <>
    {item.evidence && <p><strong>Recorded evidence</strong> {number(item.observed)}. {item.evidence}</p>}
    <p><strong>Simulation assumptions</strong> {item.assumptions}</p>
    {Object.keys(item.inputs ?? {}).length > 0 && <Table columns={['Assumption input', 'Value']} rows={
      Object.entries(item.inputs ?? {}).map(([key, value]) => [key.replaceAll('_', ' '), String(value)])
    }/>}
    {item.sources.length > 0 && <p className="help">Sources {item.sources.join(', ')}.</p>}
    {item.components.length > 0 && <p className="help">Combined drivers {item.components.map(key =>
      data.cases.find(value => value.id === key)?.label ?? key).join(', ')}.</p>}
    {baseline && assisted && <>
      <ScenarioBalance item={item} unit={data.unit}/>
      <Table columns={['Measure', 'Conventional', 'AI-assisted']} rows={[
        ['Modeled milk loss', amount(baseline.loss, data.unit), amount(assisted.loss, data.unit)],
        ['Modeled loss exposure', amount(baseline.exposure, data.currency), amount(assisted.exposure, data.currency)],
        ...finances.map(([key, label]) => [label, amount(baseline.financial[key], data.currency), amount(assisted.financial[key], data.currency)]),
      ]}/>
      <p>{priced}cost savings {amount(item.cost_savings, data.currency)}. {priced}contribution change {amount(item.contribution_change, data.currency)}.</p>
      {item.interaction?.baseline != null && <p><strong>Loss interaction</strong> {amount(item.interaction.baseline, data.unit)} conventional and {amount(item.interaction.assisted, data.unit)} assisted. Each value measures the combined case's loss above the sum of single-driver changes from routine.</p>}
      {item.recovery && <p>Conditional recovery {amount(item.recovery.quantity, data.unit)}. Candidates {item.recovery.candidate_ids.join(', ') || 'none'}. Spoilage after proposed routes {amount(item.recovery.remaining_spoiled, data.unit)}.</p>}
      {!!item.policy_outcomes?.length && <details className="wf-detail"><summary>Compare prevention options for this scenario</summary>
        <div className="wf-detail-body"><Table columns={['Policy', 'Modeled loss', 'Unmet demand', 'Implementation',
          data.unit === 'kg' ? 'Cost' : 'Priced cost', data.unit === 'kg' ? 'Contribution' : 'Priced contribution']}
          rows={item.policy_outcomes.map(row => [row.policy === data.selected_policy ? <strong>{row.policy}</strong> : row.policy,
            amount(row.loss, data.unit), amount(row.unmet, data.unit), amount(row.implementation, data.currency),
            amount(row.cost, data.currency), amount(row.contribution, data.currency),
          ])}/></div></details>}
      {item.daily_plan?.length ? <details className="wf-detail"><summary>30-day demand and production for this scenario</summary>
        <div className="wf-detail-body"><Table columns={['Day', 'Forecast demand', 'Required before constraints', 'Planned production']} rows={item.daily_plan.map(row => [
          row.day, amount(Number(row.demand_kg ?? row.demand), data.unit),
          amount(Number(row.required_kg ?? row.required), data.unit), amount(Number(row.planned_kg ?? row.planned), data.unit),
        ])}/></div></details> : null}
    </>}
  </>;
}

export function ScenarioResults({data}: {data: Portfolio}) {
  const evaluated = data.cases.filter(item => item.status === 'evaluated').length;
  return <section className="wf-scenarios" aria-label="Automatic scenario results">
    <h3>Automatic scenario results</h3>
    <p>{evaluated} evaluated across {data.cases.length} cases. Archived observations are displayed separately from hypothetical replay results.</p>
    {data.reference && <p className="wf-callout"><strong>Report reference</strong> {referenceLabel(data)}. {data.reference_basis}</p>}
    {!!data.excluded_products?.length && <p className="help">Products outside quantitative replay coverage {data.excluded_products.join(', ')}.</p>}
    {data.cases.map(item => <details className="wf-detail" key={item.id}>
      <summary>{item.label} <Badge tone={item.status === 'insufficient' ? 'amber' : 'neutral'}>
        {item.status === 'insufficient' ? 'Insufficient data' : item.kind === 'hypothetical' ? 'Hypothetical' : 'Historical analogue'}
      </Badge>{data.reference === item.id && <Badge tone="teal">Report reference</Badge>}</summary>
      <div className="wf-detail-body"><ScenarioEvidence item={item} data={data}/></div>
    </details>)}
    {data.rate_validation && <details className="wf-detail"><summary>Chronological spoilage validation</summary>
      <div className="wf-detail-body"><Table columns={['Product', 'Median absolute error (percentage points)', 'Test records', 'Test start']}
        rows={Object.entries(data.rate_validation).map(([product, row]) => [
          product, number(row.median_absolute_error_percentage_points, 2), row.test_rows, row.test_start,
        ])}/></div></details>}
    {data.method && <details className="wf-detail"><summary>Calculation trace and coverage</summary>
      <ul>{data.method.map(line => <li key={line}>{line}</li>)}</ul></details>}
  </section>;
}
