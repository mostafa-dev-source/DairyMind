
import { Activity, ArrowUpRight, Bot, CalendarClock, CircleAlert, CloudSun, Gauge, PackageCheck, Thermometer, Waves, Zap } from 'lucide-react';
import type { Snapshot } from './types';
import { Badge, Chart, Empty, Panel, Stat, capital, money, number, stamp } from './ui';
import Twin from './twin';

export default function Overview({data, go}: {data: Snapshot; go: (page: string) => void}) {
  const cold = data.zones.find(zone => zone.key === 'cold')!;
  const waiting = data.actions.filter(action => action.status === 'pending');
  const day = data.climate.hours.slice(0, 24);
  const plan = Object.values(data.production.optimized).reduce((a, b) => a + b, 0);
  const demand = Object.values(data.production.demand).reduce((a, b) => a + b, 0);
  return <>
    <div className="overview-line"><div><span className="location-dot"/>{data.company.name} <span className="divider">/</span> {data.company.region}, Qatar</div><span><CalendarClock size={15}/>{stamp(data.time)} AST</span></div>
    <div className="stat-grid four">
      <Stat label="Outdoor temperature" value={number(data.climate.current, 1)} unit="°C" foot={number(data.climate.peak, 1) + '°C next 72h peak'} icon={CloudSun} color="amber"/>
      <Stat label="Cold storage" value={cold.temperature === null ? '—' : number(cold.temperature, 1)} unit="°C" foot={cold.sensor ? capital(cold.band) + ' · ' + number(cold.limit, 1) + '°C risk limit' : 'Virtual sensor unavailable'} icon={Thermometer} color="blue"/>
      <Stat label="Demand forecast" value={number(demand)} unit="units" foot={number(plan) + ' units in proposed plan'} icon={PackageCheck}/>
      <Stat label="Electricity consumed" value={number(data.metrics.energy_kwh, 1)} unit="kWh" foot={money(data.metrics.energy_cost) + ' since reset'} icon={Zap} color="violet"/>
    </div>
    <div className="overview-grid">
      <Twin data={data} compact open={() => go('factory')}/>
      <Panel title="Supervisor action plan" subtitle="Cross-module priorities" icon={Bot} className="supervisor-panel" action={<Badge tone={data.action_plan.safety_hold ? 'red' : 'green'}>{data.action_plan.safety_hold ? 'Safety hold' : 'Active'}</Badge>}>
        <div className="plan-note"><Activity size={17}/><p>{data.action_plan.summary}</p></div>
        <div className="subhead"><h3>Pending decisions</h3><span>{waiting.length}</span></div>
        {waiting.length ? waiting.slice(0, 3).map(action => <button className="queue-row" key={action.id} onClick={() => go('decisions')}>
          <div className={'queue-mark ' + (action.risk === 'critical' ? 'red' : 'amber')}><CircleAlert size={16}/></div><div><strong>{action.title}</strong><small>{action.sources.slice(0, 2).join(' · ')}</small></div><ArrowUpRight size={16}/>
        </button>) : <Empty>No decisions awaiting review.</Empty>}
        <button className="wide-button" onClick={() => go('decisions')}>Open Decision Center</button>
      </Panel>
    </div>
    <div className="overview-grid lower">
      <Panel title="Outdoor temperature outlook" subtitle={data.climate.source + ' · Next 24 hours'} icon={Waves} action={<button onClick={() => go('climate')}>View climate</button>}>
        <Chart title="24-hour outdoor temperature forecast" labels={day.map(p => p.time.slice(11, 16))} unit="°" traces={[{name: 'Outdoor temperature', values: day.map(p => p.c), color: '#5dd8aa', area: true}]}/>
      </Panel>
      <Panel title="Operational exposure" icon={Gauge} className="exposure-panel">
        {[
          ['Raw milk gap', number(data.production.raw_shortage) + ' L', 'production'],
          ['Projected waste', number(data.waste.predicted_waste) + ' L-eq', 'waste'],
          ['Supply-chain risk', capital(data.crisis.risk), 'crisis'],
          ['Best recovery option', money(Math.max(0, ...data.recovery.map(r => r.net))), 'recovery'],
          ['Feasible marketplace offers', number(data.marketplace.matches.length), 'market']
        ].map(([label, value, page]) => <button className="exposure-row" key={page} onClick={() => go(page)}><span>{label}</span><strong>{value}</strong><ArrowUpRight size={14}/></button>)}
      </Panel>
    </div>
  </>;
}
