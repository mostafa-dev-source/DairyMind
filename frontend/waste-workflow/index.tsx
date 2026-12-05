
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AlertCircle, Atom, Clock3, Database, Download, Factory, FileSpreadsheet, Maximize, Minimize, Upload, UserRound } from 'lucide-react';
import type { ChangeEvent, DragEvent } from 'react';
import type { Session } from '../types';
import { Badge, stamp } from '../ui';
import Canvas, { stages, visibleStages } from './canvas';
import Inspector from './inspector';
import type { BranchResult, Latest, Run, RunEvent, RunState, RunStatus, Step } from './types';
import { duration, statusText } from './types';
import './style.css';

const base = '/api/waste-workflow';
const runLabel: Record<RunStatus, string> = {running: 'Analysis running', review: 'Awaiting human decision', completed: 'Run complete', failed: 'Run failed'};
const formats = ['.csv', '.json', '.jsonl', '.xlsx'];

async function read<T>(response: Response): Promise<T> {
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw Error(typeof body.detail === 'string' ? body.detail : 'The workflow request failed.');
  return body;
}

export default function WasteWorkflow({session, company, factory, switchCompany}: {
  session: Session; company: string; factory: () => void; switchCompany: () => void;
}) {
  const [run, setRun] = useState<Run | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [selected, setSelected] = useState<Step>('dataset');
  const [loading, setLoading] = useState(true);
  const [starting, setStarting] = useState(false);
  const [reviewing, setReviewing] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [presentation, setPresentation] = useState(false);
  const [error, setError] = useState('');
  const [streaming, setStreaming] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const root = useRef<HTMLDivElement>(null);
  const details = useRef<HTMLDivElement>(null);
  const latest = useMemo(() => Object.fromEntries(events.map(event => [event.node, event])) as Latest, [events]);
  const industrial = !run || run.source === 'industrial360';
  const uploaded = run?.source === 'uploaded';
  const candidates = (['surplus', 'quality'] as const).flatMap(step => (latest[step]?.data as BranchResult | undefined)?.batches ?? [])
    .filter(batch => batch.forecast_linked).slice(0, 24);
  const canRun = session.role !== 'viewer';
  const canReview = ['supervisor', 'administrator'].includes(session.role);

  function install(state: RunState) {
    setRun(state.run);
    setEvents(state.events);
  }

  useEffect(() => {
    const abort = new AbortController();
    fetch(base + '/runs/latest', {signal: abort.signal}).then(read<RunState>).then(install)
      .catch((error: Error) => {if (!abort.signal.aborted) setError(error.message);})
      .finally(() => {if (!abort.signal.aborted) setLoading(false);});
    return () => abort.abort();
  }, []);

  useEffect(() => {
    if (!run || run.status !== 'running') return;
    const key = run.id;
    const stream = new EventSource(base + '/runs/' + key + '/events');
    const abort = new AbortController();
    let timer: number | undefined;
    function receive(event: MessageEvent<string>) {
      const entry = JSON.parse(event.data) as RunEvent;
      setEvents(previous => previous.some(item => item.seq === entry.seq) ? previous : [...previous, entry]);
    }
    stream.onopen = () => setStreaming(true);
    stream.onmessage = receive;
    stream.addEventListener('state', (event: MessageEvent<string>) => {
      stream.close();
      setStreaming(false);
      const state = JSON.parse(event.data) as {status: RunStatus};
      setRun(previous => previous?.id === key ? {...previous, status: state.status} : previous);
    });
    async function poll() {
      try {
        const state = await fetch(base + '/runs/' + key, {signal: abort.signal}).then(read<RunState>);
        if (abort.signal.aborted) return;
        install(state);
        if (state.run?.status !== 'running') return;
      } catch (error) {
        if (!abort.signal.aborted) setError((error as Error).message);
      }
      if (!abort.signal.aborted) timer = window.setTimeout(poll, 1100);
    }
    stream.onerror = () => {
      stream.close();
      setStreaming(false);
      void poll();
    };
    return () => {stream.close(); abort.abort(); window.clearTimeout(timer); setStreaming(false);};
  }, [run?.id, run?.status]);

  useEffect(() => {
    function changed() {if (!document.fullscreenElement) setPresentation(false);}
    function escape(event: KeyboardEvent) {if (event.key === 'Escape' && !document.fullscreenElement) setPresentation(false);}
    document.addEventListener('fullscreenchange', changed);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('fullscreenchange', changed);
      document.removeEventListener('keydown', escape);
    };
  }, []);

  const inspect = useCallback((step: Step) => {
    setSelected(step);
    window.requestAnimationFrame(() => details.current?.scrollIntoView({behavior: 'smooth', block: 'nearest'}));
  }, []);

  async function start(file?: File, legacy = false) {
    if (!canRun || starting || loading || run?.status === 'running') return;
    setError('');
    if (file && (!formats.some(extension => file.name.toLowerCase().endsWith(extension)) || file.size > 8 * 1024 * 1024 || file.size === 0)) {
      setError('Choose a nonempty CSV, JSON, JSONL or Excel .xlsx file up to 8 MB.');
      return;
    }
    setStarting(true);
    try {
      const path = file ? '?source=upload&filename=' + encodeURIComponent(file.name) :
        legacy ? '?source=builtin' : '?source=industrial360';
      const accepted = await fetch(base + '/runs' + path, {method: 'POST', body: file}).then(read<Run>);
      setEvents([]); setSelected('dataset'); setRun(accepted);
    } catch (error) {setError((error as Error).message);}
    finally {setStarting(false);}
  }

  function fileChange(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (file) void start(file);
  }

  function dropped(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    if (event.dataTransfer.files.length > 1) {setError('Select one dataset per run.'); return;}
    if (event.dataTransfer.files[0]) void start(event.dataTransfer.files[0]);
  }

  async function review(answer: 'approve' | 'decline', notes: string) {
    if (!run || reviewing || !canReview) return;
    setReviewing(true); setError('');
    try {
      install(await fetch(base + '/runs/' + run.id + '/review', {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({answer, notes}),
      }).then(read<RunState>));
      inspect('report');
    } catch (error) {setError((error as Error).message);}
    finally {setReviewing(false);}
  }

  async function togglePresentation() {
    if (presentation) {
      if (document.fullscreenElement === root.current) await document.exitFullscreen().catch(() => {});
      setPresentation(false);
    } else {
      setPresentation(true);
      await root.current?.requestFullscreen?.().catch(() => {});
    }
  }

  const disableStart = starting || loading || run?.status === 'running' || !canRun;
  return <div className={'wf-app' + (presentation ? ' wf-present' : '')} ref={root}>
    <header className="wf-top">
      <div className="wf-brand"><span><Atom size={23}/></span><strong>DairyMind <b>AI</b></strong></div>
      <div className="wf-top-actions">
        <button type="button" onClick={factory} title="Open the existing factory tools"><Factory size={16}/> Factory tools</button>
        <button type="button" onClick={switchCompany} aria-label={'Switch company, currently ' + company}><UserRound size={16}/> <span>{company}</span></button>
      </div>
    </header>
    <main className="wf-main">
      <div className="wf-heading">
        <div><h1>Industrial Waste Intelligence</h1><p>Load one dataset to investigate losses, compare all supported scenarios, and review one business impact report.</p></div>
        <button className="wf-presentation" onClick={() => void togglePresentation()} aria-pressed={presentation}>
          {presentation ? <Minimize size={16}/> : <Maximize size={16}/>} {presentation ? 'Exit presentation' : 'Presentation'}
        </button>
      </div>
      <section className="wf-source" aria-label="Select dataset">
        <div className="wf-example wf-primary-source">
          <span className="wf-source-icon"><FileSpreadsheet size={21}/></span>
          <div><strong>DairyMind Industrial Dataset 360</strong><p>Synthetic Qatar benchmark · 730 historical days</p></div>
          <button className="primary" onClick={() => void start()} disabled={disableStart}><Database size={15}/> Load Dataset 360</button>
        </div>
        <div className={'wf-drop' + (dragging ? ' dragging' : '')} onDragOver={e => {e.preventDefault(); if (!disableStart) setDragging(true);}} onDragLeave={() => setDragging(false)} onDrop={dropped}>
          <span className="wf-source-icon"><Upload size={21}/></span>
          <div><strong>Upload a dataset</strong><p>Drop a CSV, JSON, JSONL or Excel file · Up to 8 MB</p></div>
          <input ref={fileInput} type="file" accept={formats.join(',')} onChange={fileChange} aria-label="Upload dataset file" disabled={disableStart} hidden/>
          <div className="wf-source-actions"><button type="button" onClick={() => fileInput.current?.click()} disabled={disableStart}>Choose file</button>
            <button type="button" className="link-button" onClick={() => void start(undefined, true)} disabled={disableStart}>Load legacy demo</button></div>
        </div>
      </section>
      {!canRun && <p className="wf-callout">An Operator or Supervisor can start an analysis. This role can inspect existing runs.</p>}
      {error && <div className="error-strip" role="alert"><AlertCircle size={18}/>{error}</div>}
      <section className="wf-flow" aria-labelledby="wf-canvas-title">
        <header className="wf-flow-header"><div><h2 id="wf-canvas-title">Analysis workflow</h2>
          <p>{run ? run.title : loading ? 'Checking for the latest run…' : 'Choose a dataset to begin.'}</p></div>
          <div className="wf-flow-actions">
            {run && <Badge tone={run.source === 'uploaded' ? 'neutral' : 'blue'}>{run.source === 'uploaded' ? 'Uploaded source' : 'Synthetic source'}</Badge>}
            <span className={'wf-status wf-run-' + (run?.status ?? 'waiting')} role="status">
              {starting ? 'Submitting dataset' : run ? runLabel[run.status] : 'Ready to start'}
            </span>
          </div>
        </header>
        <Canvas latest={latest} selected={selected} inspect={inspect} running={run?.status === 'running'} industrial={industrial} uploaded={uploaded}/>
        <footer className="wf-flow-footer">
          <span>Drag to pan · Use + and − to zoom</span>
          {run?.status === 'running' ? <span><Clock3 size={14}/>{streaming ? 'Live execution events' : 'Following run events'}</span> :
            run?.source === 'synthetic' ? <a href={base + '/dataset'} download><Download size={14}/> Download source dataset</a> :
              industrial ? <a href={base + '/industrial360/notes'} target="_blank" rel="noreferrer">Dataset source notes</a> : <span>Select a node to inspect its evidence</span>}
        </footer>
        <label className="wf-mobile-nodes">Inspect node
          <select aria-label="Inspect workflow node" value={selected} onChange={event => inspect(event.target.value as Step)}>
            {visibleStages(industrial, uploaded).map(key => <option value={key} key={key}>{stages[key].title}</option>)}
          </select>
        </label>
      </section>
      {run?.status === 'review' && <section className="wf-review-notice"><div><strong>Supervisor decision required</strong><p>Review the proposed actions and quality holds before generating the financial report.</p></div>
        <button className="primary" onClick={() => inspect('approval')}>Review plan</button></section>}
      {run?.status === 'completed' && selected !== 'report' && <section className="wf-review-notice">
        <div><strong>Financial report ready</strong><p>{latest.report?.status === 'insufficient' ? 'See which inputs are missing for a monetary estimate.' :
          'Review estimated exposure and the planning outcome.'}</p></div><button onClick={() => inspect('report')}>Open report</button>
      </section>}
      <div ref={details}><Inspector key={(run?.id ?? '') + ':' + selected} step={selected} event={latest[selected]} candidates={candidates} industrial={run?.source === 'industrial360'} latest={latest} canReview={canReview} reviewing={reviewing} approve={(answer, notes) => void review(answer, notes)}/></div>
      {events.length > 0 && <details className="wf-log"><summary>Execution log · {events.length} events</summary><ol>{events.map(event => <li key={event.seq}>
        <time dateTime={event.occurred}>{stamp(event.occurred)} UTC</time>
        <button className="link-button" onClick={() => inspect(event.node)}>{stages[event.node].title}</button>
        <span>{statusText[event.status]}</span><span>{event.summary}</span>{event.duration_ms != null && <span>{duration(event.duration_ms)}</span>}
      </li>)}</ol></details>}
    </main>
  </div>;
}
