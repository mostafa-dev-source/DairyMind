
import { useState } from 'react';
import type { ReactNode } from 'react';
import { CircleDot, Inbox } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

export const number = (n: number, digits = 0) => new Intl.NumberFormat('en', { maximumFractionDigits: digits, minimumFractionDigits: digits }).format(n);
export const money = (n: number) => 'QAR ' + number(n, 2);
export const stamp = (time: string) => time.slice(0, 10) + (time.length > 10 ? ' · ' + time.slice(11, 16) : '');
export const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export function Badge({children, tone = 'neutral'}: {children: ReactNode; tone?: string}) {
  return <span className={'badge ' + tone}>{children}</span>;
}
export function Panel({title, subtitle, icon: Icon, action, children, className = ''}: {title: string; subtitle?: string; icon?: LucideIcon; action?: ReactNode; children: ReactNode; className?: string}) {
  return <section className={'panel ' + className}><header className="panel-head"><div className="panel-title">{Icon && <div className="panel-icon"><Icon size={17}/></div>}<div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div></div>{action}</header><div className="panel-content">{children}</div></section>;
}
export function Empty({children}: {children: ReactNode}) {
  return <div className="empty"><Inbox size={23}/><p>{children}</p></div>;
}
export function Stat({label, value, unit, foot, icon: Icon, color = 'mint'}: {label: string; value: ReactNode; unit?: string; foot: ReactNode; icon: LucideIcon; color?: string}) {
  return <article className="stat"><div className="stat-top"><span className={'stat-icon ' + color}><Icon size={18}/></span><span>{label}</span></div><div className="stat-value">{value}{unit && <span> {unit}</span>}</div><div className="stat-foot"><CircleDot size={11}/>{foot}</div></article>;
}
export function Table({columns, rows, label}: {columns: string[]; rows: ReactNode[][]; label?: string}) {
  return <div className="table-scroll"><table aria-label={label}><thead><tr>{columns.map((c, i) => <th key={i} scope="col">{c}</th>)}</tr></thead><tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody></table></div>;
}
export function Json({value}: {value: unknown}) {
  return <pre className="json">{typeof value === 'string' ? value : JSON.stringify(value, null, 2)}</pre>;
}

type Trace = { name: string; color: string; values: (number | null)[]; dashed?: boolean; area?: boolean };

export function Chart({traces, labels, unit, low, high, threshold, title}: {traces: Trace[]; labels: string[]; unit: string; low?: number[]; high?: number[]; threshold?: number; title: string}) {
  const [index, setIndex] = useState<number | null>(null);
  const width = 720, height = 228, left = 57, top = 14, right = 14, bottom = 198;
  const all = [...traces.flatMap(t => t.values.filter((v): v is number => v !== null)), ...(low ?? []), ...(high ?? []), ...(threshold === undefined ? [] : [threshold])];
  if (!all.length || !labels.length) return <Empty>No readings yet.</Empty>;
  const lower = Math.min(...all), upper = Math.max(...all);
  const pad = Math.max(upper - lower, 1) * .13;
  const min = lower >= 0 ? Math.max(0, lower - pad) : lower - pad;
  const max = upper + pad;
  const span = max - min;
  const X = (i: number) => left + i / Math.max(1, labels.length - 1) * (width - left - right);
  const Y = (v: number) => bottom - (v - min) / span * (bottom - top);
  const points = [0, .25, .5, .75, 1];
  function line(values: (number | null)[]) {
    return values.map((v, i) => v === null ? '' : (i === 0 || values[i - 1] === null ? 'M' : 'L') + X(i) + ',' + Y(v)).join(' ');
  }
  const hovered = index !== null ? Math.min(index, labels.length - 1) : null;
  return <div className="chart">
    <svg role="img" aria-label={title} viewBox={'0 0 ' + width + ' ' + height} onPointerMove={e => {
      const bounds = e.currentTarget.getBoundingClientRect();
      const proportion = ((e.clientX - bounds.x) / bounds.width * width - left) / (width - left - right);
      setIndex(Math.max(0, Math.min(labels.length - 1, Math.round(proportion * (labels.length - 1)))));
    }} onPointerLeave={() => setIndex(null)}>
      {points.map(f => {const value = min + f * span; return <g key={f}><line x1={left} y1={Y(value)} x2={width - right} y2={Y(value)} className="grid-line"/><text x={left - 7} y={Y(value) + 4} textAnchor="end">{number(value, span < 12 ? 1 : 0)}{unit}</text></g>;})}
      {threshold !== undefined && <line x1={left} x2={width - right} y1={Y(threshold)} y2={Y(threshold)} stroke="#f29b72" strokeWidth="1.35" strokeDasharray="5 5"/>}
      {low && high && <path d={line(high) + ' ' + [...low].reverse().map((v, i) => 'L' + X(low.length - 1 - i) + ',' + Y(v)).join(' ') + ' Z'} fill={traces[0].color} opacity=".14"/>}
      {traces.map(trace => <g key={trace.name}>
        {trace.area && trace.values.every(v => v !== null) && <path d={line(trace.values) + ' L' + X(labels.length - 1) + ',' + bottom + ' L' + left + ',' + bottom + ' Z'} fill={trace.color} opacity=".10"/>}
        <path d={line(trace.values)} fill="none" stroke={trace.color} strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" strokeDasharray={trace.dashed ? '6 5' : undefined}/>
        {trace.values.length === 1 && trace.values[0] !== null && <circle cx={X(0)} cy={Y(trace.values[0])} r="4" fill={trace.color}/>}
      </g>)}
      {points.map(f => Math.round(f * (labels.length - 1))).filter((i, pos, values) => values.indexOf(i) === pos).map(i => <text key={i} x={X(i)} y="220" textAnchor={i === 0 ? 'start' : i === labels.length - 1 ? 'end' : 'middle'}>{labels[i]}</text>)}
      {hovered !== null && <line x1={X(hovered)} x2={X(hovered)} y1={top} y2={bottom} stroke="#91a0af" strokeDasharray="3 5"/>}
    </svg>
    <div className="legend chart-key">{traces.map(t => <span key={t.name}><i style={{background: t.color}}/>{t.name}{hovered !== null && t.values[hovered] !== null ? ' · ' + number(t.values[hovered]!, 1) + unit : ''}</span>)}{threshold !== undefined && <span><i style={{background: '#f29b72'}}/>Risk limit</span>}{low && <span><i style={{background: '#3f645b'}}/>Uncertainty range</span>}</div>
  </div>;
}

export function DownloadButton({report, name}: {report: object; name: string}) {
  function download() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], {type: 'application/json'}));
    const anchor = document.createElement('a'); anchor.href = url; anchor.download = name; anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <button onClick={download}>Download JSON</button>;
}
