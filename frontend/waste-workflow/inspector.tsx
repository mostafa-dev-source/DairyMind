
import { useState } from 'react';
import { Check, Download, FileWarning, X } from 'lucide-react';
import type { FormEvent } from 'react';
import { Badge, Chart, DownloadButton, Empty, Table, capital, number } from '../ui';
import { stages } from './canvas';
import { IndustrialDetails } from './industrial-details';
import { PolicyRanking, ScenarioBalance, ScenarioResults, referenceLabel } from './scenario-details';
import type { Portfolio, Scenario } from './scenario-details';
import type { Batch, BranchResult, ClassificationResult, DatasetResult, Decision, Latest, PredictionResult, PreventionResult, RecoveryResult, Report, RunEvent, Step } from './types';
import { duration, statusText } from './types';

const labels = (value: string) => capital(value.replaceAll('_', ' '));
const liters = (value: number) => number(value, 1) + ' L-eq';
const forecastNames: Record<string, string> = {
  waste_l: 'Total milk loss', surplus_l: 'Closing surplus', spoilage_l: 'Spoilage loss', surplus_loss_l: 'Surplus write-off', demand_l: 'Customer demand',
};
const currencyText = (currency: string | null, value: number | null | undefined) => currency && value != null ? currency + ' ' + number(value, 2) : 'Unavailable';
const nullable = (value: number | null, suffix = '') => value == null ? '—' : number(value, 2) + suffix;

function Summary({items}: {items: [string, string][]}) {
  return <dl className="wf-metrics">{items.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>;
}

function Intake({data}: {data: DatasetResult}) {
  return <>
    <Summary items={[
      ['Provenance', data.source === 'industrial360' ? 'Dataset 360 · Synthetic benchmark' : data.source === 'synthetic' ? 'Synthetic simulation' : 'Uploaded records'],
      ['Dataset cutoff', data.as_of ?? 'Unavailable'],
      ['Records accepted', number(Object.values(data.counts).reduce((sum, count) => sum + count, 0))],
      ['Validation findings', number(data.issue_count)],
    ]}/>
    <Table columns={['Analysis', 'Input coverage', 'Requirement']} rows={data.analyses.map(row => [
      <strong>{row.name}</strong>, <Badge tone={row.available ? 'green' : 'amber'}>{row.available ? 'Inputs available' : 'Insufficient'}</Badge>, row.requirement,
    ])}/>
    <details className="wf-detail"><summary>Linked tables and field coverage</summary>
      <div className="wf-detail-body"><Table columns={['Table', 'Accepted rows']} rows={Object.entries(data.counts).map(([table, count]) => [labels(table), number(count)])}/>
        <Table columns={['Daily field', 'Observed rows']} rows={Object.entries(data.coverage).map(([field, count]) => [field, number(count)])}/>
      </div>
    </details>
    {data.issue_count > 0 && <details className="wf-detail" open><summary>{data.issue_count} validation findings</summary>
      <ul>{data.issues.map((issue, index) => <li key={index}>{issue}</li>)}</ul>
      {data.issue_count > data.issues.length && <p className="help">Showing {data.issues.length} of {data.issue_count} findings.</p>}
    </details>}
    <p className="help wf-hash">Dataset fingerprint <code>{data.fingerprint}</code></p>
  </>;
}

function Forecast({data, candidates}: {data: PredictionResult; candidates: Batch[]}) {
  const [target, chooseTarget] = useState('');
  const [product, chooseProduct] = useState('');
  const keys = (data.unit === 'kg' ? ['total_loss_kg', 'surplus_kg', 'spoiled_kg', 'demand_kg'] :
    ['waste_l', 'surplus_l', 'spoilage_l', 'surplus_loss_l', 'demand_l']).filter(key => key in data.targets);
  const unit = data.unit === 'kg' ? 'kg' : 'L-eq';
  const volume = (value: number) => number(value, 1) + ' ' + unit;
  const value = data.targets[target] ?? data.targets[keys[0]];
  const horizon = value?.horizon ?? data.horizon;
  const modelProduct = value?.products[product] ?? (value ? Object.values(value.products)[0] : undefined);
  const chosenProduct = value && (product in value.products ? product : Object.keys(value.products)[0]);
  const targetKey = data.targets[target] ? target : keys[0];
  return <>
    {value && <>
      <div className="wf-fields"><label>Forecast measure<select aria-label="Forecast measure" value={targetKey} onChange={e => {chooseTarget(e.target.value); chooseProduct('');}}>
        {keys.map(key => <option value={key} key={key}>{data.targets[key].title}</option>)}
      </select></label>
      <label>Model and product<select aria-label="Model and product" value={chosenProduct ?? ''} onChange={e => chooseProduct(e.target.value)}>
        {Object.keys(value.products).map(key => <option value={key} key={key}>{labels(key)}</option>)}
      </select></label></div>
      <Summary items={[
        [targetKey === 'surplus_l' ? `Day ${horizon} closing surplus` : horizon === 7 ? 'Expected over seven days' : 'Expected over ' + horizon + ' days', volume(value.summary.estimate)],
        ['Estimated planning range', volume(value.summary.low) + ' – ' + volume(value.summary.high)],
        ['Product coverage', number(Object.keys(value.products).length) + (value.partial ? ' · Partial coverage' : ' modeled')],
        ...(targetKey === 'waste_l' || targetKey === 'total_loss_kg' ? [['Predicted financial exposure', currencyText(data.exposure.currency, data.exposure.range?.estimate)] as [string, string]] : []),
      ]}/>
      <Chart title={value.title + ' and uncertainty range'} unit={' ' + unit} labels={value.daily.map(row => row.day.slice(5))}
        traces={[{name: value.title, color: '#71e7bf', values: value.daily.map(row => row.estimate)}]}
        low={value.daily.map(row => row.low)} high={value.daily.map(row => row.high)}/>
      <Table columns={['Expected date', 'Predicted ' + unit, 'Lower bound', 'Upper bound']} rows={value.daily.map(row => [
        row.day, number(row.estimate, 1), number(row.low, 1), number(row.high, 1),
      ])}/>
      {modelProduct && <details className="wf-detail" open><summary>Held-out model comparison · {labels(chosenProduct!)}</summary>
        <div className="wf-detail-body"><Table columns={['Model', 'Validation MAE', 'Test MAE', 'Test RMSE', 'WAPE', 'Bias (' + unit + ')', 'Interval coverage']} rows={Object.entries(modelProduct.models).map(([name, score]) => [
          <span>{name} {name === modelProduct.selected && <Badge tone="green">Selected</Badge>}</span>, number(score.validation.mae, 2), number(score.test.mae, 2), number(score.test.rmse, 2),
          nullable(score.test.wape, '%'), number(score.test.bias, 2), nullable(score.test.coverage, '%'),
        ])}/><p className="help">Train through {modelProduct.splits.train_end} · Validation through {modelProduct.splits.validation_end} · Held-out test through {modelProduct.splits.test_end}. Selection uses lowest validation MAE.</p></div>
      </details>}
      <p className="help">{data.interval_note}</p>
      {candidates.length > 0 && <details className="wf-detail"><summary>Potentially affected batches</summary>
        <div className="wf-detail-body"><Table columns={['Batch', 'Product', 'Candidate date', 'Screened volume']} rows={candidates.map(batch => [
          batch.batch_id, labels(batch.product_id), batch.candidate_date ?? 'Requires review', liters(batch.at_risk_l),
        ])}/><p className="help">These are current batches matched to modeled products. The dates also use reported expiry and quality evidence where available.</p></div>
      </details>}
    </>}
    {!value && <Empty>No trained forecast is available for this dataset.</Empty>}
    {data.unavailable_count > 0 && <details className="wf-detail" open={!value}><summary>{data.unavailable_count} unsupported product and target combinations</summary>
      <div className="wf-detail-body"><Table columns={['Product', 'Target', 'Consecutive days', 'Missing requirement']} rows={data.unavailable.map(row => [
        labels(row.product_id), forecastNames[row.target] ?? labels(row.target), row.available_days, row.reason,
      ])}/></div>
    </details>}
  </>;
}

function Triage({data}: {data: ClassificationResult}) {
  return <>
    <Summary items={[
      ['Potentially usable surplus', number(data.counts.surplus)],
      ['Unsuitable or expired', number(data.counts.spoilage)],
      ['Requires quality review', number(data.counts.quality)],
      ['Candidates linked to a product forecast', number(data.forecast_linked)],
    ]}/>
    <p className="help">Batch status refers to the supplied snapshot. Affected dates are screening candidates. Quality staff make the physical disposition.</p>
    {data.out_of_snapshot > 0 && <p className="wf-callout">{data.out_of_snapshot} positive-stock records were excluded because a current snapshot date could not be established for those batches.</p>}
  </>;
}

function Branch({data, step}: {data: BranchResult; step: Step}) {
  return <>
    <Summary items={[
      ['Current candidate batches', number(data.count)],
      [step === 'surplus' ? 'Reported eligible surplus' : 'Screened volume', liters(data.quantity_l)],
      ['Supported hypotheses', number(data.causes.filter(cause => cause.supported).length)],
    ]}/>
    {data.batches.length ? <Table columns={['Batch', 'Product', 'Quantity', 'Candidate date', 'Evidence']} rows={data.batches.map(batch => [
      <strong>{batch.batch_id}</strong>, labels(batch.product_id), liters(batch.at_risk_l), batch.candidate_date ?? 'Unresolved',
      <details><summary>View evidence</summary><p>{batch.evidence}</p><p>{batch.candidate_basis}</p>
        <p>Quality record {batch.inspection_id ?? 'unavailable'} · Peak {nullable(batch.peak_c, '°C')} · Limit {nullable(batch.limit_c, '°C')}</p>
        <p>{[batch.room_id, batch.equipment_id, batch.supplier_id].filter(Boolean).join(' · ')}</p></details>
    ])}/> : <Empty>No current batches for this branch.</Empty>}
    {data.count > data.batches.length && <p className="help">Showing {data.batches.length} of {data.count} batch records.</p>}
    {data.causes.length > 0 && <details className="wf-detail" open><summary>Root-cause evidence</summary>
      <div className="wf-detail-body"><Table columns={['Hypothesis', 'Matching observations', 'Linked incidents', 'Observed difference', 'Evidence']} rows={data.causes.map(cause => [
        <strong>{cause.name}</strong>, cause.checked ? cause.matched + ' / ' + cause.checked : '—', cause.event_checked ? cause.event_records + ' / ' + cause.event_checked : '—',
        nullable(cause.loss_difference_l, ' L-eq'), cause.supported ? cause.examples.join(' • ') || 'No matching records' : <Badge tone="amber">Insufficient data</Badge>,
      ])}/>
      <p className="help">Differences compare observed days with and without a signal. They support investigation and do not establish causality.</p></div>
    </details>}
  </>;
}

function Prevention({data}: {data: PreventionResult}) {
  return <>
    {data.portfolio && <PolicyRanking data={data.portfolio}/>}
    {data.actions.length ? <Table columns={['Proposed action', 'Evidence', 'Review volume', 'Conditions']} rows={data.actions.map(action => [
      <strong>{action.title}</strong>, action.evidence, action.quantity_l == null ? '—' : liters(action.quantity_l), action.basis,
    ])}/> : !data.portfolio?.selected_policy && <Empty>No prevention action was supported by the supplied evidence.</Empty>}
    {data.portfolio && <ScenarioResults data={data.portfolio}/>}
  </>;
}

function Recovery({data}: {data: RecoveryResult}) {
  return <>
    <p className="help">{data.reason}</p>
    {data.lines.length > 0 && <>
      <Summary items={[
        ['Allocated volume', liters(data.lines.reduce((sum, line) => sum + line.quantity_l, 0))],
        ['Estimated revenue', currencyText(data.currency, data.lines.reduce((sum, line) => sum + line.revenue, 0))],
        ['Estimated route cost', currencyText(data.currency, data.lines.reduce((sum, line) => sum + line.cost, 0))],
      ]}/>
      <Table columns={['Batch', 'Route', 'Quantity', 'Lead time', 'Estimated net', 'Documentation']} rows={data.lines.map(line => [
        line.batch_id, <span>{line.route}<small>{capital(line.channel)}</small></span>, liters(line.quantity_l), number(line.lead_days, 1) + ' days',
        currencyText(data.currency, line.net), line.documentation,
      ])}/>
    </>}
    {data.excluded_pairs > 0 && <p className="help">{number(data.excluded_pairs)} possible batch and route pairs fell outside the bounded solver input.</p>}
    {data.lines.length > 0 && data.current_stock_l && data.after_proposed_routes_l &&
      <Table columns={['Current stock', 'Recorded', 'After proposed routes']} rows={Object.entries(data.current_stock_l).map(([key, value]) => [
        labels(key), liters(value), liters(data.after_proposed_routes_l![key]),
      ])}/>}
  </>;
}

function Finance({data}: {data: Report}) {
  const route = data.offered_route_scenario;
  return <>
    <Summary items={[
      ['Predicted loss exposure', currencyText(data.currency, data.forecast_exposure?.estimate)],
      ['Proposed recovery and disposal net', currencyText(data.currency, route?.net)],
      ['Approved planning scenario', data.approved_route_scenario ? currencyText(data.currency, data.approved_route_scenario.net) : '—'],
      ...(data.reference_impact ? [
        ['Priced operating cost savings', currencyText(data.currency, data.reference_impact.cost_savings)],
        ['Priced contribution change', currencyText(data.currency, data.reference_impact.contribution_change)],
      ] as [string, string][] : []),
      ['Verified savings', 'Unverified'],
    ]}/>
    {data.forecast_exposure && <p className="wf-callout">Estimated exposure range {currencyText(data.currency, data.forecast_exposure.low)}–{currencyText(data.currency, data.forecast_exposure.high)}. {data.valued_products.length} products valued. {data.exposure_partial ? 'Coverage is partial.' : ''}</p>}
    {route && <Table columns={['Scenario', 'Volume', 'Revenue', 'Cost', 'Net']} rows={[[
      'Documented route allocation', liters(route.quantity_l), currencyText(data.currency, route.revenue), currencyText(data.currency, route.cost), currencyText(data.currency, route.net),
    ]]}/>}
    {data.remaining_current_stock_l && <Table columns={['Current stock planning balance', 'Remaining']} rows={
      Object.entries(data.remaining_current_stock_l).map(([key, value]) => [labels(key), liters(value)])
    }/>}
    <p>Decision <strong>{data.decision.answer === 'not_required' ? 'Review not required' : data.decision.answer === 'approve' ? 'Plan approved' : 'Plan declined'}</strong>
      {data.decision.actor && ' · ' + data.decision.actor}. {data.decision.quality_holds === 1 ? '1 quality hold remains unresolved. ' :
        data.decision.quality_holds ? data.decision.quality_holds + ' quality holds remain unresolved. ' : ''}{data.actual_transactions} actual transactions.</p>
    {data.decision.notes && <p className="help">{data.decision.notes}</p>}
    <ul className="method">{data.method.map(method => <li key={method}>{method}</li>)}</ul>
    {data.portfolio && <ScenarioResults data={data.portfolio}/>}
    <div className="wf-actions"><Download size={16}/><DownloadButton report={data} name="dairymind-waste-impact.json"/></div>
  </>;
}

function Approval({event, portfolio, canReview, busy, approve}: {event: RunEvent; portfolio?: Portfolio; canReview: boolean; busy: boolean; approve: (answer: 'approve' | 'decline', notes: string) => void}) {
  const [notes, setNotes] = useState('');
  if (event.status !== 'decision') {
    const decision = event.data as Decision | null;
    return decision?.actor ? <p>Reviewed by <strong>{decision.actor}</strong> at {decision.at}. {decision.notes}</p> : <p>{event.summary}</p>;
  }
  const data = event.data as {quality_holds: number; prevention_actions: number; route_lines: number; reference?: string};
  function submit(e: FormEvent) {e.preventDefault(); approve('approve', notes);}
  return <>
    <Summary items={[
      ['Proposed prevention actions', number(data.prevention_actions)], ['Route allocations', number(data.route_lines)], ['Unresolved QA holds', number(data.quality_holds)],
    ]}/>
    <p>Approval records the plan for the financial report. Material on quality hold stays on hold.</p>
    {portfolio?.reference && <p className="help">Report reference {referenceLabel(portfolio)}. {portfolio.unit === 'kg' ?
      'Conditional recovery approval covers this case.' : 'Recovery decisions apply to eligible material in the current stock snapshot.'}</p>}
    {canReview ? <form className="wf-review-form" onSubmit={submit}>
      <label>Decision notes <span className="muted">Optional</span><textarea maxLength={600} value={notes} onChange={e => setNotes(e.target.value)} placeholder="Record your reasoning"/></label>
      <div className="wf-actions"><button className="primary" disabled={busy}><Check size={16}/> Approve plan</button>
        <button type="button" disabled={busy} onClick={() => approve('decline', notes)}><X size={16}/> Decline plan</button></div>
    </form> : <p className="wf-callout">A Supervisor or Administrator can record the decision.</p>}
  </>;
}

export default function Inspector({step, event, candidates, industrial, latest, canReview, reviewing, approve}: {
  step: Step; event?: RunEvent; canReview: boolean; reviewing: boolean;
  candidates: Batch[];
  industrial: boolean; latest: Latest;
  approve: (answer: 'approve' | 'decline', notes: string) => void;
}) {
  const stage = stages[step];
  const Icon = stage.icon;
  const portfolio = (latest.prevention?.data as PreventionResult | undefined)?.portfolio;
  const body = () => {
    if (!event) return <Empty>This node is waiting for its inputs.</Empty>;
    if (event.status === 'failed' || !event.data) return <div className="wf-callout"><FileWarning size={17}/>{event.summary}</div>;
    if (industrial && !['dataset', 'prediction', 'approval'].includes(step)) {
      return <>{step === 'demand' && <Forecast data={event.data as PredictionResult} candidates={[]}/>}
        <IndustrialDetails step={step} data={event.data} latest={latest}/></>;
    }
    switch (step) {
      case 'dataset': return <Intake data={event.data as DatasetResult}/>;
      case 'prediction': return <Forecast data={event.data as PredictionResult} candidates={candidates}/>;
      case 'demand': return <><Forecast data={event.data as PredictionResult} candidates={[]}/>{portfolio?.reference && <ScenarioResults data={portfolio}/>}</>;
      case 'classification': return <Triage data={event.data as ClassificationResult}/>;
      case 'surplus':
      case 'spoilage':
      case 'quality': return <Branch data={event.data as BranchResult} step={step}/>;
      case 'prevention': return <Prevention data={event.data as PreventionResult}/>;
      case 'benchmark': return <ScenarioResults data={event.data as Portfolio}/>;
      case 'remaining': {
        const data = event.data as {case: Scenario | null; snapshot: Record<string, number> | null};
        return <>{data.case && <><p>Projected material for {data.case.label}.</p><ScenarioBalance item={data.case} unit="L-eq"/></>}
          {data.snapshot ? <Summary items={Object.entries(data.snapshot).map(([branch, qty]) => [labels(branch) + ' at the cutoff', liters(qty)])}/>
            : <Empty>Current stock is unknown without a dated batch snapshot.</Empty>}</>;
      }
      case 'recovery': return <Recovery data={event.data as RecoveryResult}/>;
      case 'approval': return <Approval event={event} portfolio={portfolio} canReview={canReview} busy={reviewing} approve={approve}/>;
      case 'report': return <Finance data={event.data as Report}/>;
    }
  };
  return <section className="wf-inspector" aria-labelledby="wf-node-title">
    <header><span className={'wf-inspector-icon wf-node-' + stage.color}><Icon size={20}/></span><div><h2 id="wf-node-title">{stage.title}</h2>
      <p>{event?.summary ?? stage.detail}</p></div><div className="wf-inspector-state">
        {event?.duration_ms != null && <span>{duration(event.duration_ms)}</span>}
        <span className={'wf-status wf-' + (event?.status ?? 'waiting')}>{statusText[event?.status ?? 'waiting']}</span>
      </div>
    </header><div className="wf-inspector-body">{body()}</div>
  </section>;
}
