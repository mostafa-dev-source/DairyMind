
import { memo, useEffect, useMemo, useState } from 'react';
import { Activity, Box, CircleCheck, CirclePause, CircleX, ClipboardCheck, Database, FileBarChart2, GitBranch, Minus, Plus, Recycle, ScanLine, ShieldCheck, ShieldQuestion, Thermometer, TrendingUp, TriangleAlert, Wrench, Scale } from 'lucide-react';
import { Background, BackgroundVariant, Handle, MarkerType, Position, ReactFlow, ReactFlowProvider, useReactFlow } from '@xyflow/react';
import type { Edge, Node, NodeProps } from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import type { Latest, RunEvent, Status, Step } from './types';
import { duration, statusText } from './types';

export const stages = {
  dataset: {title: 'Dataset intake', icon: Database, detail: 'Validate inputs', color: 'teal', x: 0, y: 143, mobile: [0, 0]},
  prediction: {title: 'Waste prediction', icon: Activity, detail: 'Train & compare', color: 'cyan', x: 192, y: 143, mobile: [0, 134]},
  classification: {title: 'Material triage', icon: GitBranch, detail: 'Split by QA evidence', color: 'violet', x: 384, y: 143, mobile: [0, 268]},
  surplus: {title: 'Surplus candidates', icon: Box, detail: 'Investigate excess', color: 'teal', x: 595, y: 0, mobile: [-186, 421]},
  spoilage: {title: 'Unsuitable stock', icon: TriangleAlert, detail: 'Investigate losses', color: 'rust', x: 595, y: 143, mobile: [0, 421]},
  quality: {title: 'Quality review', icon: ShieldQuestion, detail: 'Check unresolved lots', color: 'amber', x: 595, y: 286, mobile: [186, 421]},
  thermal: {title: 'Factory temperatures', icon: Thermometer, detail: '3D sensor replay', color: 'cyan', x: 806, y: 143, mobile: [0, 565]},
  demand: {title: 'Demand & production', icon: TrendingUp, detail: 'Plan the next 30 days', color: 'violet', x: 1017, y: 143, mobile: [0, 700]},
  prevention: {title: 'Prevention plan', icon: Wrench, detail: 'Select feasible actions', color: 'cyan', x: 806, y: 69, mobile: [-94, 565]},
  benchmark: {title: 'Paired comparison', icon: Scale, detail: 'Compare scenarios', color: 'violet', x: 806, y: 440, mobile: [0, 970]},
  remaining: {title: 'Remaining material', icon: Box, detail: 'Reconcile cohort quantities', color: 'cyan', x: 612, y: 440, mobile: [0, 1105]},
  recovery: {title: 'Recovery routes', icon: Recycle, detail: 'Optimize allocation', color: 'teal', x: 806, y: 218, mobile: [94, 565]},
  approval: {title: 'Human approval', icon: ClipboardCheck, detail: 'Authorize the plan', color: 'amber', x: 1017, y: 143, mobile: [0, 710]},
  report: {title: 'Financial report', icon: FileBarChart2, detail: 'Value the outcome', color: 'teal', x: 1209, y: 143, mobile: [0, 844]},
} as const;

const links: [Step, Step][] = [
  ['dataset', 'prediction'], ['prediction', 'classification'], ['classification', 'surplus'], ['classification', 'spoilage'], ['classification', 'quality'],
  ['surplus', 'prevention'], ['spoilage', 'prevention'], ['quality', 'prevention'], ['surplus', 'recovery'], ['spoilage', 'recovery'],
  ['prevention', 'approval'], ['recovery', 'approval'], ['approval', 'report'],
];
const links360: [Step, Step][] = [
  ...links.slice(0, 5), ['surplus', 'thermal'], ['spoilage', 'thermal'], ['quality', 'thermal'],
  ['thermal', 'demand'], ['demand', 'prevention'], ['prevention', 'benchmark'], ['benchmark', 'remaining'],
  ['remaining', 'recovery'], ['recovery', 'approval'], ['approval', 'report'],
];
const lower360: Step[] = ['prevention', 'benchmark', 'remaining', 'recovery', 'approval', 'report'];
const uploadLinks: [Step, Step][] = [
  ...links.slice(0, 5), ['surplus', 'demand'], ['spoilage', 'demand'], ['quality', 'demand'], ...links360.slice(9),
];
const expandedOnly: Step[] = ['demand', 'benchmark', 'remaining'];
export const visibleStages = (industrial: boolean, uploaded: boolean) => (Object.keys(stages) as Step[])
  .filter(step => industrial || (step !== 'thermal' && (uploaded || !expandedOnly.includes(step))));
const progressIcons = {waiting: CirclePause, running: Activity, completed: CircleCheck, decision: ShieldCheck, insufficient: TriangleAlert, failed: CircleX, skipped: Minus};
type StageNode = Node<{step: Step; entry?: RunEvent; chosen: boolean; incoming: Position; outgoing: Position; inspect: (step: Step) => void}, 'stage'>;

const StageCard = memo(function StageCard({data}: NodeProps<StageNode>) {
  const {step, chosen, entry, incoming, outgoing, inspect} = data;
  const stage = stages[step];
  const Icon = stage.icon;
  const status = entry?.status ?? 'waiting';
  const StatusIcon = progressIcons[status];
  return <div className={'wf-node-shell wf-node-' + stage.color}>
    {step !== 'dataset' && <Handle type="target" position={incoming}/>}
    <button className={'wf-node nodrag nopan wf-' + status + (chosen ? ' chosen' : '')} onClick={() => inspect(step)}
      aria-label={stage.title + ' · ' + statusText[status]} aria-expanded={chosen}>
      <span className="wf-node-main"><span className="wf-node-icon"><Icon size={17}/></span><span><strong>{stage.title}</strong><small>{stage.detail}</small></span></span>
      <span className="wf-node-state"><StatusIcon size={12}/><span>{statusText[status]}</span>{entry?.duration_ms != null && <time>{duration(entry.duration_ms)}</time>}</span>
    </button>
    {step !== 'report' && <Handle type="source" position={outgoing}/>}
  </div>;
});
const nodeTypes = {stage: StageCard};

function Flow({latest, selected, inspect, running, industrial, uploaded}: {
  latest: Latest; selected: Step; inspect: (step: Step) => void; running: boolean; industrial: boolean; uploaded: boolean;
}) {
  const [compact, setCompact] = useState(() => window.innerWidth < 730);
  const expanded = industrial || uploaded;
  const instance = useReactFlow();
  useEffect(() => {
    const query = window.matchMedia('(max-width: 729px)');
    const change = (event: MediaQueryListEvent) => setCompact(event.matches);
    query.addEventListener('change', change);
    return () => query.removeEventListener('change', change);
  }, []);
  const nodes: StageNode[] = visibleStages(industrial, uploaded).map(step => {
    const stage = stages[step];
    const lower = expanded ? lower360.indexOf(step) : -1;
    const position = lower >= 0 ? (compact ? {x: 0, y: (uploaded ? 700 : 835) + lower * 135} : {x: 1017 - lower * 194, y: 440})
      : {x: compact ? stage.mobile[0] : stage.x, y: compact ? (uploaded && step === 'demand' ? 565 : stage.mobile[1]) : stage.y};
    const incoming = compact || expanded && step === 'prevention' ? Position.Top : lower >= 0 ? Position.Right : Position.Left;
    const outgoing = compact || expanded && step === 'demand' ? Position.Bottom : lower >= 0 ? Position.Left : Position.Right;
    return {id: step, type: 'stage', width: 169, height: 90, draggable: false, selectable: false, focusable: false, style: {pointerEvents: 'auto'},
      position, data: {step, entry: latest[step], chosen: selected === step, incoming, outgoing, inspect}};
  });
  const edges = useMemo<Edge[]>(() => (industrial ? links360 : uploaded ? uploadLinks : links).map(([source, target]) => {
    const a = latest[source]?.status ?? 'waiting';
    const b = latest[target]?.status ?? 'waiting';
    const traversed = (a === 'completed' || a === 'decision') && b !== 'waiting' && b !== 'skipped';
    return {id: source + '-' + target, source, target, type: 'smoothstep', animated: running && traversed && b === 'running',
      focusable: false, selectable: false, className: traversed ? 'wf-edge-traversed' : 'wf-edge-idle',
      markerEnd: expanded ? {type: MarkerType.ArrowClosed, color: traversed ? '#70c8b2' : '#526478', width: 13, height: 13} : undefined};
  }), [latest, running, industrial, uploaded, expanded]);
  useEffect(() => {
    const frame = window.requestAnimationFrame(() => {if (instance.viewportInitialized) void instance.fitView({padding: .14, maxZoom: 1.1});});
    return () => window.cancelAnimationFrame(frame);
  }, [compact, industrial, uploaded, instance.fitView, instance.viewportInitialized]);
  function fit() {void instance.fitView({padding: .14, maxZoom: 1.1, duration: 160});}
  return <>
    <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} fitView fitViewOptions={{padding: .14, maxZoom: 1.1}} minZoom={.24} maxZoom={2.2}
      colorMode="dark" nodesConnectable={false} nodesDraggable={false} elementsSelectable={false} panOnDrag zoomOnScroll={false}
      zoomOnPinch preventScrolling={false} zoomActivationKeyCode="Control" proOptions={{hideAttribution: true}}>
      <Background variant={BackgroundVariant.Dots} gap={23} size={1.2} color="#2c3e50"/>
    </ReactFlow>
    <div className="wf-canvas-controls" aria-label="Graph viewport">
      <button aria-label="Zoom in" title="Zoom in" onClick={() => void instance.zoomIn({duration: 120})}><Plus size={17}/></button>
      <button aria-label="Zoom out" title="Zoom out" onClick={() => void instance.zoomOut({duration: 120})}><Minus size={17}/></button>
      <button aria-label="Fit workflow to screen" title="Fit workflow to screen" onClick={fit}><ScanLine size={17}/></button>
    </div>
  </>;
}

export default function Canvas(props: Parameters<typeof Flow>[0]) {
  return <div className={'wf-graph' + (props.industrial || props.uploaded ? ' wf-graph-industrial' : '')} role="region" aria-label="Connected waste intelligence workflow"><ReactFlowProvider><Flow {...props}/></ReactFlowProvider></div>;
}
