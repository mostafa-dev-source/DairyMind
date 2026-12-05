
import { useEffect, useState } from 'react';
import { Activity, AlertTriangle, Archive, Boxes, CloudSun, Cpu, Factory, Flame, Package, PackageCheck, RefreshCw, Snowflake, Thermometer, TrendingUp, Truck, Waves, Zap } from 'lucide-react';
import type { Batch, Command, Snapshot } from './types';
import { Badge, Chart, Empty, Panel, Stat, Table, capital, money, number, stamp } from './ui';

type Props = {data: Snapshot; act: Command; operator: boolean; supervisor: boolean};

export function Climate({data, act, operator}: Props) {
  const [range, setRange] = useState('24');
  const [zone, setZone] = useState('cold');
  const [historical, setHistorical] = useState<{day: string; max_c: number}[]>([]);
  const [historyError, setHistoryError] = useState('');
  useEffect(() => {
    let live = true;
    fetch('/api/history/weather').then(r => { if (!r.ok) throw Error('Weather history is unavailable.'); return r.json(); })
      .then(r => {if (live) setHistorical(r.points);}).catch((e: Error) => {if (live) setHistoryError(e.message);});
    return () => {live = false;};
  }, []);
  const climate = data.climate;
  const points = climate.hours.slice(0, Number(range));
  const prediction = climate.projections;
  const spec = data.zones.find(z => z.key === zone)!;
  const history = climate.history.series?.map(p => ({day: p.date, max_c: p.max_c})) ?? historical;
  return <>
    <div className="stat-grid three">
      <Stat label="Outdoor temperature" value={number(climate.current, 1)} unit="°C" foot={climate.location} icon={CloudSun} color="amber"/>
      <Stat label="72-hour peak" value={number(climate.peak, 1)} unit="°C" foot={climate.heatwave ? 'Heatwave threshold triggered' : 'Below heatwave duration threshold'} icon={Flame} color="amber"/>
      <Stat label="Projected thermal load" value={number(Math.max(0, ...prediction.map(p => p.power_kw)), 1)} unit="kW" foot={climate.risk_zones.length + ' factory zones projected above limits'} icon={Zap}/>
    </div>
    <Panel title="Weather outlook" subtitle={climate.source + (climate.source.startsWith('Open-Meteo') ? ' · UTC' : ' · AST')} icon={CloudSun} action={<div className="inline">
      <select aria-label="Forecast horizon" value={range} onChange={e => setRange(e.target.value)}><option value="24">24 hours</option><option value="72">72 hours</option><option value="168">7 days</option></select>
      <button disabled={!operator} onClick={() => act('/api/external/weather?history=true', {}, 'Weather source refreshed')}><RefreshCw size={15}/> Refresh public weather</button>
    </div>}>
      <Chart title="Outdoor forecast and scenario band" labels={points.map(p => p.time.slice(5, 10) + ' ' + p.time.slice(11, 16))} unit="°"
        low={points.map((p, i) => p.c - 1.5 - i * 2.5 / 167)} high={points.map((p, i) => p.c + 1.5 + i * 2.5 / 167)}
        traces={[{name: 'Outdoor temperature', color: '#5dd8aa', values: points.map(p => p.c)}]}/>
      <p className="help">{climate.uncertainty} A heatwave warning requires three or more hours at 42°C or higher in the next 72 hours.</p>
    </Panel>
    <div className="two-up">
      <Panel title="Projected factory temperatures" icon={Thermometer} action={<select aria-label="Factory zone" value={zone} onChange={e => setZone(e.target.value)}>{data.zones.map(z => <option key={z.key} value={z.key}>{z.name}</option>)}</select>}>
        <Chart title={'Temperature projection for ' + spec.name} labels={prediction.map(p => p.time.slice(11, 16))} unit="°" threshold={spec.limit}
          traces={[{name: spec.name, color: '#62baf3', values: prediction.map(p => p.zones[zone])}]}/>
        <div className="inline">{climate.risk_zones.length ? climate.risk_zones.map(key => <Badge key={key} tone="amber">{data.zones.find(z => z.key === key)?.name} risk</Badge>) : <Badge tone="green">Within modeled limits</Badge>}</div>
      </Panel>
      <Panel title="Historical temperatures" subtitle={climate.history.source} icon={Archive}>
        {historyError && !history.length && <p className="danger">{historyError}</p>}
        <Chart title="Historical daily highs" labels={history.map(p => p.day)} unit="°" traces={[{name: 'Daily maximum', color: '#73b9f1', values: history.map(p => p.max_c)}]}/>
        <p className="help">{number(climate.history.days)} days · {number(climate.history.hot_days)} days ≥42°C · {number(climate.history.peak_c, 1)}°C peak</p>
      </Panel>
    </div>
  </>;
}

export function Cooling({data, act, operator}: Props) {
  const [zone, setZone] = useState('cold');
  const [duty, setDuty] = useState(75);
  const spec = data.zones.find(z => z.key === zone)!;
  return <>
    <div className="stat-grid three">
      <Stat label="Cooling draw" value={number(data.zones.reduce((total, z) => total + z.power, 0), 1)} unit="kW" foot="Most recent simulated hour" icon={Zap}/>
      <Stat label="Operating mode" value={capital(data.mode)} foot={data.emergency ? 'Emergency stop active' : 'Independent guardrails enabled'} icon={Cpu} color="violet"/>
      <Stat label="Temperature excursions" value={number(data.metrics.temperature_risk_hours)} unit="zone-h" foot="Accumulated time above zone limits" icon={Thermometer} color="blue"/>
    </div>
    <Panel title="Refrigeration and zone equipment" icon={Snowflake} subtitle="Simulated duty, capacity and electrical power">
      <Table columns={['Equipment', 'Temperature', 'Target / limit', 'Capacity', 'Effective capacity', 'Duty', 'Draw', 'Status']} rows={data.zones.map(z => [
        <strong>{z.name}<small>{z.equipment} · {z.kind}</small></strong>, z.temperature === null ? 'Unavailable' : number(z.temperature, 1) + '°C',
        number(z.target, 1) + ' / ' + number(z.limit, 1) + '°C', number(z.capacity_kw) + ' kW', number(z.efficiency * 100) + '%',
        number(z.duty * 100) + '%', number(z.power, 1) + ' kW', <Badge tone={z.efficiency < .65 || !z.sensor ? 'red' : 'green'}>{!z.sensor ? 'Sensor fault' : z.efficiency < .65 ? 'Degraded' : z.duty ? 'Running' : 'Idle'}</Badge>
      ])}/>
    </Panel>
    <Panel title="Manual cooling override" icon={Factory} subtitle="Limits still apply during operator control.">
      <form className="field-row" onSubmit={e => {e.preventDefault(); void act('/api/cooling', {mode: 'manual', zone, duty: duty / 100}, 'Simulated cooling override applied');}}>
        <label>Zone<select value={zone} onChange={e => setZone(e.target.value)}>{data.zones.map(z => <option key={z.key} value={z.key}>{z.name}</option>)}</select></label>
        <label>Simulated duty (%)<input type="number" min="0" max="100" required value={duty} onChange={e => setDuty(Number(e.target.value))}/></label>
        <button className="primary" disabled={!operator || data.emergency}>Apply override</button>
        <button type="button" disabled={!operator || data.emergency} onClick={() => act('/api/cooling', {mode: 'automatic'}, 'Predictive cooling enabled')}>Restore automatic</button>
      </form>
      <p className="help">{spec.name} target {number(spec.target, 1)}°C · upper risk limit {number(spec.limit, 1)}°C · permitted commands 0–100% subject to sensor and temperature checks.</p>
    </Panel>
  </>;
}

export function Sales({data}: {data: Snapshot}) {
  const [product, select] = useState('milk');
  const [period, setPeriod] = useState('weekly');
  const [modelTarget, setModel] = useState<'sales' | 'demand'>('sales');
  const card = data.model_card[modelTarget];
  const forecast = data.forecast[product];
  const hint = period === 'daily' ? 1 : period === 'weekly' ? 7 : 30;
  const future = forecast.days.slice(0, hint);
  const summary = forecast.horizons[period];
  return <>
    <div className="field-row toolbar"><label>Product<select value={product} onChange={e => select(e.target.value)}>{Object.keys(data.forecast).map(p => <option value={p} key={p}>{data.products[p].name}</option>)}</select></label>
      <label>Horizon<select value={period} onChange={e => setPeriod(e.target.value)}><option value="daily">Daily</option><option value="weekly">Weekly</option><option value="monthly">Monthly</option></select></label><Badge>{data.company.region}</Badge></div>
    <div className="stat-grid three">
      <Stat label="Demand forecast" value={number(summary.demand)} unit="units" foot={number(summary.low) + '–' + number(summary.high) + ' summed range'} icon={TrendingUp}/>
      <Stat label="Sales forecast" value={number(summary.forecast_sales)} unit="units" foot={number(summary.sales_low) + '–' + number(summary.sales_high) + ' summed range'} icon={PackageCheck} color="blue"/>
      <Stat label="Demand signal" value={forecast.unexpected ? 'Unexpected' : 'Within range'} foot="Compared with the recent 28-day median" icon={Activity} color={forecast.unexpected ? 'amber' : 'violet'}/>
    </div>
    <div className="two-up">
      <Panel title="Historical sales" subtitle="Synthetic transactions · Past 28 days" icon={Archive}>
        <Chart title="Historical sales and realized demand" labels={forecast.history.map(row => row.date.slice(5))} unit="" traces={[
          {name: 'Units sold', values: forecast.history.map(row => row.sold), color: '#5dd8aa'},
          {name: 'Observed demand', values: forecast.history.map(row => row.demand), color: '#7d9ede', dashed: true}
        ]}/>
      </Panel>
      <Panel title="Future sales and demand" subtitle="Demand interval based on calibration residuals" icon={TrendingUp}>
        <Chart title="Sales and demand forecast" labels={future.map(row => row.date.slice(5))} unit="" low={future.map(row => row.low)} high={future.map(row => row.high)} traces={[
          {name: 'Demand', values: future.map(row => row.demand), color: '#5dd8aa'}, {name: 'Sales', values: future.map(row => row.forecast_sales), color: '#73b9f1', dashed: true}
        ]}/>
      </Panel>
    </div>
    <Panel title="Forecast model scorecard" subtitle="Untouched chronological test window after model selection" icon={Cpu}
      action={<select aria-label="Evaluation target" value={modelTarget} onChange={e => setModel(e.target.value as 'sales' | 'demand')}><option value="sales">Sales model</option><option value="demand">Demand model</option></select>}>
      <Table columns={['Model','Validation WAPE','Test MAE','Test RMSE','Test WAPE','Test bias']} rows={Object.entries(card.metrics).map(([name, score]) => [
        <span>{name} {name === card.selected && <Badge tone="green">Selected</Badge>}</span>, number(score.validation.wape, 2) + '%', number(score.test.mae, 2),
        number(score.test.rmse, 2), number(score.test.wape, 2) + '%', number(score.test.bias, 2) + '%'
      ])}/>
      <p className="help">Training through {card.train_through} · validation through {card.validation_through} · held-out test through {card.test_through}.</p>
    </Panel>
  </>;
}

export function Production({data, go}: {data: Snapshot; go: (page: string) => void}) {
  const p = data.production;
  return <>
    <div className="stat-grid three">
      <Stat label="Released raw milk" value={number(p.raw_available)} unit="L" foot={number(p.expected_inbound) + ' L expected in 24h'} icon={Package}/>
      <Stat label="Raw milk gap" value={number(p.raw_shortage)} unit="L" foot="Against unconstrained net demand" icon={AlertTriangle} color="amber"/>
      <Stat label="Production cost estimate" value={number(p.cost, 0)} unit="QAR" foot={number(p.raw_allocated) + ' L raw milk allocated'} icon={Factory} color="blue"/>
    </div>
    <Panel title="Production allocation" subtitle="Demand, line capacity, released stock, cold storage and transport constraints" icon={Factory} action={<button className="primary" onClick={() => go('decisions')}>Review approval</button>}>
      <Table columns={['Product', 'Forecast demand', 'Net requirement', 'Conventional', 'Optimized', 'Inventory target']} rows={Object.keys(p.optimized).map(key => [
        <strong>{data.products[key].name}</strong>, number(p.demand[key]), number(p.needs[key]), number(p.conventional[key]), <b className="mint-text">{number(p.optimized[key])}</b>, number(p.inventory_targets[key])
      ])}/>
      <div className="zone-facts"><span><b>{number(p.capacity)}</b> line units remaining</span><span><b>{number(p.storage)}</b> free cold-storage units</span><span><b>{number(p.transport)}</b> transport units remaining</span></div>
      <p className="help">{number(p.produced_today)} units produced and {number(p.raw_used_today)} L of raw milk used this shift.</p>
    </Panel>
    <Panel title="Distribution and inbound feed" icon={Truck}>
      <Table columns={['Supplier', 'Route', 'Projected delivery', 'Lead time']} rows={data.crisis.suppliers.map(s => [s.name, s.route, number(s.available) + ' L', number(s.lead_hours, 1) + ' h'])}/>
    </Panel>
  </>;
}

export function Inventory({data, act, supervisor, waste = false}: Props & {waste?: boolean}) {
  const [batch, setBatch] = useState('');
  const [status, setStatus] = useState('all');
  const all = data.waste.batches;
  const selected = all.find(b => b.id === batch);
  const rows = all.filter(b => status === 'all' || b.status === status).sort((a, b) => a.remaining_hours - b.remaining_hours);
  const tone = (b: Batch) => b.status === 'unsafe' ? 'red' : b.status === 'released' ? 'green' : 'amber';
  return <>
    <div className="stat-grid three">
      <Stat label={waste ? 'Projected waste' : 'On-hand inventory'} value={number(waste ? data.waste.predicted_waste : all.reduce((n, b) => n + b.quantity, 0))} unit={waste ? 'L-eq' : 'units'} foot={waste ? 'Modeled expiration and temperature risk' : data.company.name} icon={Boxes}/>
      <Stat label={waste ? 'Potential losses' : 'Refrigerated storage capacity'} value={number(waste ? data.waste.loss : data.company.storage, 0)} unit={waste ? 'QAR' : 'units'} foot={waste ? 'Cost basis for projected at-risk inventory' : 'Scenario storage limit'} icon={waste ? AlertTriangle : Archive} color="amber"/>
      <Stat label="Batches under hold" value={number(all.filter(b => b.status === 'inspection required' || b.status === 'unsafe').length)} foot="Includes expired and QA-held batches" icon={Thermometer} color="blue"/>
    </div>
    <Panel title={waste ? 'Batch-level waste exposure' : 'Batch inventory and quality'} icon={Boxes} subtitle="Soonest expiration first" action={<select aria-label="Batch status" value={status} onChange={e => setStatus(e.target.value)}>{['all','released','expiring','inspection required','unsafe'].map(v => <option key={v} value={v}>{capital(v)}</option>)}</select>}>
      {!rows.length ? <Empty>No matching batches in this workspace.</Empty> : <Table columns={['Batch', 'Product', 'Quantity', 'Expires (AST)', 'Quality state', waste ? 'Projected waste / loss' : 'Storage zone']} rows={rows.map(b => [
        <button className="link-button" onClick={() => setBatch(b.id)}>{b.id}</button>, data.products[b.product].name, number(b.quantity), stamp(b.expires_at),
        <Badge tone={tone(b)}>{capital(b.status)}</Badge>, waste ? number(b.projected_waste) + ' / ' + money(b.estimated_loss) : data.zones.find(z => z.key === b.zone)?.name
      ])}/>}
      <p className="help">Temperature history estimates risk. Simulated QA release records control eligibility.</p>
    </Panel>
    {selected && <Panel title={selected.id} subtitle={data.products[selected.product].name + ' · ' + selected.documentation} icon={Thermometer}>
      <div className="zone-facts"><span><b>{stamp(selected.produced_at)}</b> produced AST</span><span><b>{number(selected.peak_c, 1)}°C</b> peak</span><span><b>{number(data.products[selected.product].risk_c, 1)}°C</b> material risk limit</span><span><b>{number(selected.exposure, 2)}°C-h</b> exposure</span><span><b>{number(selected.risk * 100)}%</b> estimated risk score</span></div>
      <Chart title="Batch temperature history" unit="°" threshold={data.products[selected.product].risk_c} labels={selected.temperature_history.map(p => 'H' + p.hour)} traces={[{name: 'Batch temperature', color: '#73b9f1', values: selected.temperature_history.map(p => p.c)}]}/>
      {supervisor && selected.status !== 'unsafe' && <div className="inline"><button onClick={() => act('/api/batches/' + selected.id + '/quality', {status: 'hold'}, 'Batch placed on QA hold')}>Place on hold</button>
        <button onClick={() => act('/api/batches/' + selected.id + '/quality', {status: 'released'}, 'Simulated QA release recorded')}>Record QA release</button>
        <button className="danger-button" onClick={() => act('/api/batches/' + selected.id + '/quality', {status: 'unsafe'}, 'Simulated QA failure recorded')}>Record QA failure</button></div>}
    </Panel>}
  </>;
}
