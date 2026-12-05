
import { useState } from 'react';
import { Activity, AlertOctagon, Beaker, Bot, Building2, CalendarClock, CircleAlert, ClipboardCheck, Clock3, Database, FileBarChart2, FlaskConical, Globe2, HelpCircle, PackageOpen, Pause, Play, RefreshCw, Settings2, Snowflake, StepForward, Store, Timer, Truck } from 'lucide-react';
import type { Command, Report, Scenario, Session, Snapshot } from './types';
import { Badge, Chart, DownloadButton, Empty, Json, Panel, Stat, Table, capital, money, number, stamp } from './ui';

type Props = {data: Snapshot; act: Command; operator: boolean; supervisor: boolean};

export function Crisis({data, act, operator}: Props) {
  return <>
    <div className="stat-grid three">
      <Stat label="Supply-chain risk" value={capital(data.crisis.risk)} foot="Scenario and screened headlines" icon={CircleAlert} color="amber"/>
      <Stat label="Affected-route signal" value={data.crisis.events.length} unit="events" foot={'Public feeds ' + data.crisis.feed_status} icon={Globe2} color="blue"/>
      <Stat label="24-hour inbound supply" value={number(data.production.expected_inbound)} unit="L" foot="Modeled leads and supplier availability" icon={Truck}/>
    </div>
    <Panel title="Event assessments" icon={Globe2} subtitle={data.crisis.advisory} action={<button disabled={!operator} onClick={() => act('/api/external/news', {}, 'Public news screening finished')}><RefreshCw size={15}/> Refresh public news</button>}>
      {!data.crisis.events.length ? <Empty>No active scenario alerts or screened public events.</Empty> :
        <div className="cards">{data.crisis.events.map((e, i) => <article className="record" key={i}><div className="split"><Badge tone={e.risk === 'high' ? 'red' : 'amber'}>{capital(e.risk)} risk</Badge><span className="muted">{e.origin}</span></div>
          <h3>{e.description}</h3><p>{e.location} · {capital(e.category)}</p><p>{e.supplier} · {e.route}</p><p>{e.consequence}</p><div className="callout">{e.response}</div>
          <p className="help">{e.credibility} · {e.uncertainty}</p><p className="help">{e.published ? 'Published ' + stamp(e.published) : e.indexed ? 'Indexed ' + stamp(e.indexed) : 'Publication time unavailable'} {e.url && <a href={e.url} target="_blank" rel="noopener noreferrer"> · {e.source}</a>}</p>
        </article>)}</div>}
    </Panel>
    <Panel title="Modeled supplier exposure" icon={Truck}><Table columns={['Supplier', 'Route', 'Raw availability', 'Lead hours', 'Historical reliability']}
      rows={data.crisis.suppliers.map(s => [s.name, s.route, number(s.available) + ' L', number(s.lead_hours, 1) + ' h', number(s.reliability * 100) + '%'])}/></Panel>
  </>;
}

export function Recovery({data, act, supervisor, go}: Props & {go: (page: string) => void}) {
  return <>
    <div className="stat-grid three">
      <Stat label="Ranked recovery opportunities" value={data.recovery.length} foot="Released inventory or documented disposal" icon={PackageOpen}/>
      <Stat label="Highest estimated net value" value={number(Math.max(0, ...data.recovery.map(r => r.net)))} unit="QAR" foot="Individual options can share the same batch" icon={Activity} color="blue"/>
      <Stat label="Recovery net booked" value={number(data.metrics.recovery_revenue, 2)} unit="QAR" foot="Approved simulated recovery only" icon={ClipboardCheck} color="violet"/>
    </div>
    <Panel title="Batch recovery recommendations" icon={Beaker} subtitle="Ranked by disposal priority, modeled net value and diverted volume">
      {!data.recovery.length ? <Empty>No eligible recovery recommendations at this time.</Empty> :
        <Table columns={['Strategy', 'Batch', 'Quantity', 'Estimated net', 'Reason', 'Review']} rows={data.recovery.map(r => [
          <strong>{capital(r.action)}</strong>, r.batch, number(r.quantity), money(r.net), r.reason,
          <button disabled={!supervisor} onClick={async () => {if (await act('/api/recovery', {batch: r.batch, action: r.action}, 'Recovery decision queued')) go('decisions');}}>Queue review</button>
        ])}/>}
    </Panel>
  </>;
}

export function Marketplace({data, act, supervisor}: Props) {
  const [search, setSearch] = useState('');
  const [offer, setOffer] = useState('');
  const [requirement, setRequirement] = useState('');
  const [batch, setBatch] = useState('');
  const [product, setProduct] = useState('raw');
  const [audience, setAudience] = useState<string[]>([]);
  const [quantity, setQuantity] = useState(1000);
  const [price, setPrice] = useState(2.5);
  const [kind, setKind] = useState<'listing' | 'requirement'>('listing');
  const [requestQuantity, setRequestQuantity] = useState(0);
  const matches = data.marketplace.matches.filter(m => (m.seller_name + ' ' + data.products[m.product].name).toLowerCase().includes(search.toLowerCase()));
  const match = data.marketplace.matches.find(m => m.id === offer);
  const selectedNeed = data.marketplace.requirements.find(r => r.id === requirement);
  const batches = data.waste.batches.filter(b => b.status === 'released' || b.status === 'expiring');
  return <>
    <div className="stat-grid three">
      <Stat label="Feasible offers" value={data.marketplace.matches.length} foot="Shared with this company" icon={Store}/>
      <Stat label="Pending transactions" value={data.marketplace.trades.filter(t => t.status === 'pending').length} foot="Second company approval required" icon={ClipboardCheck} color="blue"/>
      <Stat label="Simulated recovery and trade balance" value={number(data.finance_qar, 2)} unit="QAR" foot="Posted receipts less simulated purchases" icon={Building2} color="violet"/>
    </div>
    <Panel title="Shared material offers" subtitle="Ranked by capacity, price, distance, shelf life and reliability" icon={Store} action={<input aria-label="Search offers" type="search" placeholder="Search supplier or product" value={search} onChange={e => setSearch(e.target.value)}/>}>
      {!matches.length ? <Empty>No feasible shared material offers match the search.</Empty> :
        <div className="cards">{matches.map(m => <article className="record" key={m.id}><div className="split"><Badge tone="green">{number(m.score * 100)} match score</Badge><span className="muted">{m.distance_km} km</span></div>
          <h3>{data.products[m.product].name}</h3><p>{m.seller_name}</p><div className="zone-facts"><span><b>{number(m.available)} L</b> listed</span><span><b>{money(m.price)}</b> per unit</span><span><b>{number(m.hours, 1)} h</b> route</span><span><b>{m.remaining_hours} h</b> shelf life</span></div>
          <details><summary>Quality documentation</summary><p>{m.quality} · {m.cold_chain} · {number(m.reliability * 100)}% supplier reliability</p></details>
          <button disabled={!supervisor} onClick={() => {setOffer(m.id); setRequestQuantity(m.quantity);}}>Prepare purchase request</button>
        </article>)}</div>}
      {match && <form className="field-row purchase-form" onSubmit={e => {e.preventDefault(); void act('/api/market/trades', {listing: match.id, quantity: requestQuantity}, 'Purchase request sent for counterparty review').then(success => {if (success) setOffer('');});}}>
        <label>Quantity from {match.seller_name}<input type="number" min="1" max={match.quantity} value={requestQuantity} onChange={e => setRequestQuantity(Number(e.target.value))}/></label>
        <button className="primary" disabled={!supervisor}>Submit purchase request</button><button type="button" onClick={() => setOffer('')}>Cancel</button>
      </form>}
    </Panel>
    <Panel title="Bilateral transaction review" icon={ClipboardCheck} subtitle="Inventory and both company ledger entries post together after the second approval.">
      {!data.marketplace.trades.length ? <Empty>No transactions for this company.</Empty> : <Table columns={['Transaction','Buyer','Seller','Quantity','Value','Status','Review']} rows={data.marketplace.trades.map(t => [
        <strong>{t.id}</strong>, data.companies.find(c => c.id === t.buyer)?.name, data.companies.find(c => c.id === t.seller)?.name, number(t.quantity), money(t.total_cents / 100),
        <Badge tone={t.status === 'complete' ? 'green' : t.status === 'pending' ? 'amber' : 'neutral'}>{capital(t.status)}</Badge>,
        t.status === 'pending' && <div className="inline">{t.requester !== data.company.id && <button className="primary" disabled={!supervisor} onClick={() => act('/api/market/trades/' + t.id, {approve: true}, 'Transaction approved')}>Approve transfer</button>}
          <button disabled={!supervisor} onClick={() => act('/api/market/trades/' + t.id, {approve: false}, 'Request rejected')}>{t.requester === data.company.id ? 'Withdraw' : 'Reject'}</button></div>
      ])}/>}
    </Panel>
    <div className="two-up">
      <Panel title="Publish a listing or requirement" icon={Store}>
        <form className="stack-form" onSubmit={e => {
          e.preventDefault();
          const body = {quantity, price_cents: Math.round(price * 100), audience, ...(kind === 'listing' ? {batch} : {product})};
          void act('/api/market/' + (kind === 'listing' ? 'listings' : 'requirements'), body, 'Shared with selected companies');
        }}>
          <label>Post type<select value={kind} onChange={e => setKind(e.target.value as typeof kind)}><option value="listing">Released surplus listing</option><option value="requirement">Material requirement</option></select></label>
          {kind === 'listing' ? <label>Released batch<select required value={batch} onChange={e => setBatch(e.target.value)}><option value="">Select batch</option>{batches.map(b => <option key={b.id} value={b.id}>{b.id} · {number(b.quantity)}</option>)}</select></label> :
            <label>Material<select value={product} onChange={e => setProduct(e.target.value)}>{Object.entries(data.products).map(([k, p]) => <option key={k} value={k}>{p.name}</option>)}</select></label>}
          <div className="two-up mini"><label>Quantity<input type="number" min="1" max="25000" required value={quantity} onChange={e => setQuantity(Number(e.target.value))}/></label>
            <label>Price per unit (QAR)<input type="number" min=".01" max="500" step=".01" required value={price} onChange={e => setPrice(Number(e.target.value))}/></label></div>
          <fieldset><legend>Share with companies</legend>{data.companies.filter(c => c.id !== data.company.id).map(c => <label className="check" key={c.id}><input type="checkbox" checked={audience.includes(c.id)} onChange={e => setAudience(e.target.checked ? [...audience, c.id] : audience.filter(x => x !== c.id))}/>{c.name}</label>)}</fieldset>
          <button className="primary" disabled={!supervisor || !audience.length}>Publish shared post</button>
        </form>
      </Panel>
      <Panel title="Material requirements and own offers" icon={Truck}>
        {data.marketplace.requirements.length ? <Table columns={['Buyer','Material','Quantity','Max price','Respond']} rows={data.marketplace.requirements.map(r => [
          r.buyer_name, data.products[r.product].name, number(r.quantity), money(r.max_price),
          data.company.id !== r.buyer && <button disabled={!supervisor} onClick={() => {setRequirement(r.id); setRequestQuantity(r.quantity);}}>Respond</button>
        ])}/> : <Empty>No requirements have been shared with this company.</Empty>}
        {selectedNeed && <form className="stack-form purchase-form" onSubmit={e => {
          e.preventDefault();
          void act('/api/market/trades', {listing: offer, requirement: selectedNeed.id, quantity: requestQuantity}, 'Offer sent for buyer approval').then(success => {if (success) setRequirement('');});
        }}><label>Listing already shared with {selectedNeed.buyer_name}<select required value={offer} onChange={e => setOffer(e.target.value)}><option value="">Choose listing</option>{data.marketplace.listings.filter(l => l.audience.includes(selectedNeed.buyer) && data.waste.batches.find(b => b.id === l.batch)?.product === selectedNeed.product).map(l => <option key={l.id} value={l.id}>{l.id}</option>)}</select></label>
          <label>Quantity<input type="number" min="1" max={selectedNeed.quantity} value={requestQuantity} onChange={e => setRequestQuantity(Number(e.target.value))}/></label><button className="primary">Propose transfer</button><button type="button" onClick={() => setRequirement('')}>Cancel</button></form>}
        {data.marketplace.listings.length > 0 && <Table columns={['Own listing','Available','Price','Shared with']} rows={data.marketplace.listings.map(l => [
          l.batch, number(l.quantity), money(l.price), l.audience.map(key => data.companies.find(c => c.id === key)?.name).join(', ')
        ])}/>}
        {data.marketplace.ledger.length > 0 && <Table columns={['Ledger entry','Quantity','Signed balance']} rows={data.marketplace.ledger.map(l => [l.trade, number(l.quantity), money(l.signed_cents / 100)])}/>}
      </Panel>
    </div>
  </>;
}

export function Decisions({data, act, supervisor}: Props) {
  const [filter, setFilter] = useState('pending');
  const [explain, setExplain] = useState<{id: string; text: string; source: string} | null>(null);
  const [error, setError] = useState('');
  const list = data.actions.filter(d => filter === 'all' || d.status === filter);
  return <>
    <section className="highlight"><Bot size={25}/><div><h2>Coordinated action plan</h2><p>{data.action_plan.summary}</p></div><Badge tone={data.action_plan.safety_hold ? 'red' : 'green'}>{data.action_plan.safety_hold ? 'Safety hold' : 'Guardrails active'}</Badge></section>
    <Panel title="Decision queue" icon={ClipboardCheck} subtitle={'Simulation time · ' + stamp(data.action_plan.updated)} action={<select aria-label="Decision status" value={filter} onChange={e => setFilter(e.target.value)}>{['pending', 'scheduled', 'awaiting counterparty', 'executed', 'all'].map(f => <option key={f} value={f}>{capital(f)}</option>)}</select>}>
      {!list.length ? <Empty>No decisions match this status.</Empty> : <div className="cards">{list.map(d => <article className="record decision" key={d.id}>
        <div className="split"><Badge tone={d.risk === 'critical' || d.risk === 'high' ? 'red' : d.risk === 'moderate' ? 'amber' : 'green'}>{capital(d.risk)} risk</Badge><Badge>{capital(d.status)}</Badge></div>
        <h3>{d.title}</h3><p>{d.explanation}</p><p><b>{d.benefit}</b></p><p className="help">{d.sources.join(' · ')}</p>
        <div className="zone-facts"><span><b>{money(d.cost)}</b> cost estimate</span><span><b>{d.approval}</b></span></div>
        <details><summary>Evidence and audit details</summary><p>{d.id} · {stamp(d.timestamp)} · expires at simulation hour {d.expires}</p><p>{d.uncertainty}</p><Json value={d.evidence}/>{d.execution !== undefined && <Json value={d.execution}/>}</details>
        <div className="inline">{d.status === 'pending' && <><button className="primary" disabled={!supervisor} onClick={() => act('/api/decisions/' + d.id, {approve: true}, 'Decision approved')}>Approve</button><button disabled={!supervisor} onClick={() => act('/api/decisions/' + d.id, {approve: false}, 'Decision rejected')}>Reject</button></>}
          <button onClick={async () => {
            try {
              setError('');
              const response = await fetch('/api/decisions/' + d.id + '/explain', {method: 'POST'});
              if (!response.ok) throw Error('Decision explanation is unavailable.');
              const body = await response.json();
              setExplain({id: d.id, text: body.text, source: body.source});
            } catch (e) {setError((e as Error).message);}
          }}><HelpCircle size={15}/> Explain</button></div>
        {explain?.id === d.id && <div className="callout"><p>{explain.text}</p><small>{explain.source}</small></div>}
      </article>)}</div>}
      {error && <p className="danger" role="alert">{error}</p>}
    </Panel>
    <Panel title="Audit trail" icon={Database} subtitle="Authenticated decisions and simulated executions">
      {!data.audit.length ? <Empty>No operator actions recorded yet.</Empty> : <Table columns={['Recorded UTC','Actor','Action','Details']} rows={data.audit.map(a => [
        stamp(a.at), a.actor, a.event, <details><summary>View record</summary><Json value={a.details}/></details>
      ])}/>}
    </Panel>
  </>;
}

export function Agents({data}: {data: Snapshot}) {
  return <Panel title="Structured agent findings" subtitle={'Last coordinated at ' + stamp(data.action_plan.updated) + ' AST'} icon={Bot}>
    <div className="cards">{data.agents.map(a => <article className="record agent" key={a.agent}>
      <div className="split"><span className="stat-icon mint"><Bot size={19}/></span><Badge tone={a.risk === 'critical' || a.risk === 'high' ? 'red' : a.risk === 'moderate' ? 'amber' : 'green'}>{capital(a.risk)} risk</Badge></div>
      <h3>{a.agent}</h3><p className="muted">{a.module}</p><p>{a.summary}</p><details><summary>Evidence · {a.confidence} confidence</summary><Json value={a.evidence}/></details>
    </article>)}</div>
  </Panel>;
}

type Numeric = Exclude<keyof Scenario, 'preset' | 'location' | 'sensor_fault'>;
const controls: [Numeric, string, number, number, number, string][] = [
  ['ambient','External peak temperature',10,60,1,'°C'], ['heatwave','Heatwave increase',0,14,.5,'°C'], ['demand','Customer demand',.25,2,.01,'×'],
  ['capacity','Line capacity',.2,1.35,.01,'×'], ['efficiency','Refrigeration efficiency',.25,1,.01,'×'], ['electricity','Electricity price',.01,2,.01,' QAR/kWh'],
  ['raw_supply','Raw material availability',0,1.3,.01,'×'], ['disruption','Supply disruption severity',0,1,.01,'×'],
  ['delay','Transport delay',0,72,.5,' h'], ['surplus','Added surplus stock',0,15000,100,' L']
];

export function Simulation({data, act, operator, supervisor}: Props) {
  const [scenario, setScenario] = useState(data.scenario);
  return <>
    <div className="stat-grid three">
      <Stat label="Simulation clock" value={'H+' + data.hour} foot={stamp(data.time) + ' AST'} icon={Clock3}/>
      <Stat label="Operating state" value={data.emergency ? 'Stopped' : data.running ? 'Running' : 'Paused'} foot={data.presets[data.scenario.preset] ?? 'Custom scenario'} icon={Timer} color={data.emergency ? 'amber' : 'blue'}/>
      <Stat label="Simulation speed" value={data.speed + '×'} foot="1× advances one virtual hour every two seconds" icon={Activity} color="violet"/>
    </div>
    <Panel title="Simulation controls" icon={Settings2}>
      <div className="inline sim-buttons">
        <button className="primary" disabled={!operator || data.emergency} onClick={() => act('/api/simulation', {action: data.running ? 'pause' : 'resume'})}>{data.running ? <Pause size={16}/> : <Play size={16}/>} {data.running ? 'Pause' : 'Resume'}</button>
        <button disabled={!operator || data.emergency} onClick={() => act('/api/simulation', {action: 'step', value: 1})}><StepForward size={16}/> Step 1 hour</button>
        <button disabled={!operator || data.emergency} onClick={() => act('/api/simulation', {action: 'step', value: 6})}><StepForward size={16}/> Step 6 hours</button>
        <label className="inline">Speed<select value={data.speed} disabled={!operator} onChange={e => act('/api/simulation', {action: 'speed', value: Number(e.target.value)})}>{[1,2,5,10,20].map(v => <option key={v} value={v}>{v}×</option>)}</select></label>
        <button disabled={!supervisor} onClick={() => {if (window.confirm('Reset this simulated factory and close its pending marketplace posts?')) void act('/api/simulation', {action: 'reset'}, 'Simulation reset');}}><RefreshCw size={15}/> Reset</button>
        <button className="danger-button" disabled={data.emergency ? !supervisor : !operator} onClick={() => act('/api/simulation', {action: data.emergency ? 'clear' : 'stop'})}><AlertOctagon size={16}/> {data.emergency ? 'Clear stop' : 'Emergency stop'}</button>
      </div>
    </Panel>
    <Panel title="Scenario presets" subtitle="Apply a scenario to cooling, demand, supply, inventory and the marketplace." icon={FlaskConical}>
      <div className="preset-grid">{Object.entries(data.presets).map(([key, title]) => <button key={key} className={data.scenario.preset === key ? 'picked' : ''} disabled={!operator} onClick={async () => {
        if (await act('/api/scenario', {name: key}, title + ' applied')) {
          const active = await fetch('/api/snapshot').then(r => r.ok ? r.json() as Promise<Snapshot> : null).catch(() => null);
          if (active) setScenario(active.scenario);
        }
      }}>
        {title}{data.scenario.preset === key && <Badge tone="green">Active</Badge>}
      </button>)}</div>
    </Panel>
    <Panel title="Custom operating conditions" icon={Settings2} action={<button onClick={() => setScenario(data.scenario)}>Load current conditions</button>}>
      <form onSubmit={e => {e.preventDefault(); void act('/api/scenario', {custom: {...scenario, preset: 'custom'}}, 'Custom conditions applied');}}>
        <div className="input-grid">{controls.map(([key, label, min, max, step, unit]) => <label key={key}><span>{label}<b>{scenario[key]}{unit}</b></span>
          <input type="range" min={min} max={max} step={step} value={scenario[key]} onChange={e => setScenario({...scenario, [key]: Number(e.target.value)})}/></label>)}
          <label>GCC location<select value={scenario.location} onChange={e => setScenario({...scenario, location: e.target.value})}>{data.locations.map(city => <option key={city}>{city}</option>)}</select></label>
          <label className="check"><input type="checkbox" checked={scenario.sensor_fault} onChange={e => setScenario({...scenario, sensor_fault: e.target.checked})}/> Inject cold-storage sensor failure</label></div>
        <button className="primary" disabled={!operator}>Apply custom conditions</button>
      </form>
    </Panel>
    <Panel title="Simulation event log" icon={CalendarClock}>
      {!data.events.length ? <Empty>Run or step the simulation to generate events.</Empty> : <Table columns={['Simulation hour','Event','Details']} rows={[...data.events].reverse().map(e => [e.hour, capital(e.type), typeof e.detail === 'string' ? e.detail : <Json value={e.detail}/>])}/>}
    </Panel>
  </>;
}
export function Reports({data}: {data: Snapshot}) {
  const [report, setReport] = useState<Report | null>(null);
  const [hours, setHours] = useState('48');
  const [scenario, setScenario] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function run() {
    try {
      setBusy(true); setError('');
      const response = await fetch('/api/evaluation?hours=' + hours + (scenario ? '&scenario=' + scenario : ''));
      if (!response.ok) throw Error('The comparison could not be generated.');
      setReport(await response.json());
    } catch (e) {setError((e as Error).message);} finally {setBusy(false);}
  }
  return <>
    <Panel title="Reproducible operations comparison" subtitle="Identical simulated operating conditions for both replay strategies" icon={FileBarChart2}>
      <div className="field-row"><label>Scenario<select value={scenario} onChange={e => setScenario(e.target.value)}><option value="">Current operating inputs</option>{Object.entries(data.presets).map(([k,v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        <label>Duration<select value={hours} onChange={e => setHours(e.target.value)}>{[24,48,72,96].map(h => <option key={h} value={h}>{h} hours</option>)}</select></label>
        <button className="primary" disabled={busy} onClick={run}>{busy ? 'Running simulation…' : 'Run comparison'}</button>{report && <DownloadButton report={report} name="dairymind-simulated-comparison.json"/>}</div>
      {error && <p role="alert" className="danger">{error}</p>}
    </Panel>
    {report ? <>
      <Panel title="Simulated performance" subtitle={report.company + ' · ' + (data.presets[report.scenario] ?? 'Custom scenario') + ' · ' + report.hours + ' hours'} icon={Activity}>
        <Table columns={['Metric','Unit','Conventional','AI optimized','AI − conventional','Change %']} rows={report.rows.map(row => [
          <strong>{row.label}</strong>, row.unit, row.conventional === null ? '—' : number(row.conventional, 2), row.ai === null ? '—' : number(row.ai, 2),
          row.change === null ? '—' : number(row.change, 2), row.percent === null ? '—' : number(row.percent, 2) + '%'
        ])}/>
      </Panel>
      <div className="two-up">
        <Panel title="Cold-storage temperature" icon={Snowflake}><Chart title="Simulation cold-storage comparison" labels={report.series.predictive.map(r => '+' + r.hour + 'h')} unit="°"
          threshold={data.zones.find(z => z.key === 'cold')?.limit} traces={[
            {name: 'Conventional', color: '#8ea4c6', values: report.series.conventional.map(r => r.cold), dashed: true},
            {name: 'AI optimized', color: '#5dd8aa', values: report.series.predictive.map(r => r.cold)}
          ]}/></Panel>
        <Panel title="Calculation assumptions" icon={Database}><ul className="method">{report.assumptions.map(s => <li key={s}>{s}</li>)}</ul></Panel>
      </div>
    </> : <Panel title="Comparison results"><Empty>Choose a scenario and run a comparison.</Empty></Panel>}
  </>;
}

export function Settings({data, session, switchCompany}: {data: Snapshot; session: Session; switchCompany: () => void}) {
  return <>
    <Panel title="Company workspace" subtitle="Fictional demonstration accounts" icon={Building2} action={<button onClick={switchCompany}>Switch company or role</button>}>
      <div className="zone-facts"><span><b>{data.company.name}</b> company</span><span><b>{data.company.region}, Qatar</b> region</span><span><b>{capital(session.role)}</b> permission</span><span><b>{data.climate.source}</b> weather input</span></div>
    </Panel>
    <Panel title="Permissions" icon={ClipboardCheck}><Table columns={['Role','Workspace capability']} rows={[
      ['Viewer','View private company and explicitly shared data.'],['Operator','Run scenarios, refresh public data and use the bounded cooling controls.'],
      ['Supervisor','Approve production, quality, recovery and bilateral trades; reset the factory.'],['Administrator','All capabilities of the local demo workspace.']
    ]}/></Panel>
  </>;
}
