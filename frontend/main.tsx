
import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Activity, AlertCircle, Atom, BarChart3, Bell, Bot, Box, ChevronDown, ClipboardCheck, CloudSun, Factory, FlaskConical, GitBranch, LayoutDashboard, Menu, Package, Play, Recycle, Settings, ShieldAlert, Snowflake, Store, TrendingUp, X } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import type { Command, Role, Session, Snapshot } from './types';
import { Badge, capital, stamp } from './ui';
import Overview from './overview';
import Twin from './twin';
import { Climate, Cooling, Inventory, Production, Sales } from './operations';
import { Agents, Crisis, Decisions, Marketplace, Recovery, Reports, Settings as WorkspaceSettings, Simulation } from './workflows';
import './style.css';

const WasteWorkflow = lazy(() => import('./waste-workflow'));

type Page = {id: string; label: string; icon: LucideIcon; subtitle: string};

const pages: [string, Page[]][] = [
  ['Command', [
    {id: 'overview', label: 'Executive Overview', icon: LayoutDashboard, subtitle: 'Factory conditions, demand forecasts and decisions awaiting approval.'},
    {id: 'factory', label: 'Live 3D Factory', icon: Box, subtitle: 'Inspect equipment, virtual telemetry and projected temperatures.'},
    {id: 'decisions', label: 'Decision Center', icon: ClipboardCheck, subtitle: 'Approve coordinated recommendations and inspect execution evidence.'},
    {id: 'simulation', label: 'Simulation Control', icon: FlaskConical, subtitle: 'Change factory conditions and advance the virtual operating clock.'},
  ]],
  ['Intelligence', [
    {id: 'climate', label: 'Climate Intelligence', icon: CloudSun, subtitle: 'Outdoor weather, heatwave warnings and factory thermal forecasts.'},
    {id: 'cooling', label: 'Intelligent Cooling', icon: Snowflake, subtitle: 'Virtual refrigeration performance and validated cooling controls.'},
    {id: 'sales', label: 'Sales Forecasting', icon: TrendingUp, subtitle: 'Product-level forecasts, uncertainty and model evaluation.'},
    {id: 'production', label: 'Production Planning', icon: Factory, subtitle: 'Balance demand, raw materials and available line capacity.'},
    {id: 'inventory', label: 'Inventory Management', icon: Package, subtitle: 'Track batch quantities, expiration and simulated QA status.'},
    {id: 'waste', label: 'Waste Intelligence', icon: Activity, subtitle: 'Monitor projected waste, temperature exposure and potential loss.'},
    {id: 'recovery', label: 'Smart Recovery', icon: Recycle, subtitle: 'Review ranked recovery options for eligible inventory.'},
    {id: 'crisis', label: 'Crisis Intelligence', icon: ShieldAlert, subtitle: 'Track GCC supply risks, supplier routes and modeled disruptions.'},
    {id: 'market', label: 'Industrial Marketplace', icon: Store, subtitle: 'Share eligible materials and review simulated intercompany transfers.'},
  ]],
  ['System', [
    {id: 'agents', label: 'AI Agent Activity', icon: Bot, subtitle: 'Inspect findings from the eight agents supporting the factory plan.'},
    {id: 'reports', label: 'Reports and Analytics', icon: BarChart3, subtitle: 'Compare conventional and AI-assisted operations under the same conditions.'},
    {id: 'settings', label: 'Settings', icon: Settings, subtitle: 'Manage the active fictional company and demo role.'},
  ]]
];
const pageMap = Object.fromEntries(pages.flatMap(([, group]) => group.map(page => [page.id, page])));
const currentPage = () => pageMap[location.hash.slice(1)]?.id ?? 'workflow';
const level: Record<Role, number> = {viewer: 0, operator: 1, supervisor: 2, administrator: 3};

type Demo = {companies: {id: string; name: string}[]; roles: Role[]; quick_start: boolean};

async function request<T>(path: string, body?: object): Promise<T> {
  const response = await fetch(path, body === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  if (!response.ok) {
    const result = await response.json().catch(() => ({}));
    const message = typeof result.detail === 'string' ? result.detail : Array.isArray(result.detail) ? result.detail.map((d: {msg: string}) => d.msg).join(' ') : 'Service returned HTTP ' + response.status + '.';
    throw Error(message);
  }
  return response.json() as Promise<T>;
}

function Logo() {
  return <div className="brand"><div className="brand-mark"><Atom size={22} strokeWidth={2}/></div><div><strong>DairyMind <span>AI</span></strong><small>Industrial intelligence</small></div></div>;
}

function SignIn({demo, signIn, error, busy, prior}: {demo: Demo; signIn: (company: string, role: Role, password: string) => void; error: string; busy: boolean; prior: Session | null}) {
  const [company, setCompany] = useState(prior?.company ?? 'hayat');
  const [role, setRole] = useState<Role>(prior?.role ?? 'supervisor');
  const [password, setPassword] = useState(demo.quick_start ? 'dairy-demo' : '');
  return <main className="auth-page"><div className="auth-card panel"><Logo/><h1>Open a factory workspace</h1><p className="muted">Select a fictional company and role for this local simulation.</p>
    <form className="stack-form" onSubmit={e => {e.preventDefault(); signIn(company, role, password);}}>
      <label>Company<select aria-label="Company" value={company} onChange={e => setCompany(e.target.value)}>{demo.companies.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
      <label>Demo role<select aria-label="Demo role" value={role} onChange={e => setRole(e.target.value as Role)}>{demo.roles.map(r => <option key={r} value={r}>{capital(r)}</option>)}</select></label>
      <label>Demo password<input type="password" autoComplete="current-password" required value={password} onChange={e => setPassword(e.target.value)}/></label>
      {error && <div className="error-strip" role="alert"><AlertCircle size={17}/>{error}</div>}
      <button className="primary" disabled={busy}>{busy ? 'Opening workspace…' : 'Open workspace'}</button>
    </form>
  </div></main>;
}

function App() {
  const [page, setPage] = useState(currentPage);
  const workflow = page === 'workflow';
  const [demo, setDemo] = useState<Demo>();
  const [session, setSession] = useState<Session | null>(null);
  const [prior, setPrior] = useState<Session | null>(null);
  const [data, setData] = useState<Snapshot>();
  const [notice, setNotice] = useState<{text: string; error: boolean} | null>(null);
  const [error, setError] = useState('');
  const [online, setOnline] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [drawer, setDrawer] = useState(false);
  const authentic = useRef<Session | null>(null);
  const writing = useRef(false);

  function setAuth(value: Session | null) {
    authentic.current = value; setSession(value);
  }

  useEffect(() => {
    const change = () => setPage(currentPage());
    window.addEventListener('hashchange', change);
    return () => window.removeEventListener('hashchange', change);
  }, []);

  useEffect(() => {
    let active = true;
    async function bootstrap() {
      try {
        const config = await request<Demo>('/api/demo');
        if (!active) return;
        setDemo(config);
        let value = await request<Session>('/api/session').catch(() => null);
        if (!value && config.quick_start && !sessionStorage.getItem('dairymind-signed-out')) {
          value = await request<Session>('/api/login', {company: 'hayat', role: 'supervisor', password: 'dairy-demo'});
        }
        if (active) setAuth(value);
      } catch (e) {if (active) setError((e as Error).message);}
      finally {if (active) setLoading(false);}
    }
    void bootstrap();
    return () => {active = false;};
  }, []);

  useEffect(() => {
    if (!session || workflow) return;
    let active = true;
    let socket: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    function accept(snapshot: Snapshot) {
      if (active && snapshot.company.id === session!.company) {
        setData(previous => previous?.company.id === snapshot.company.id && previous.revision > snapshot.revision ? previous : snapshot);
        setError('');
      }
    }
    async function load() {
      try {accept(await request<Snapshot>('/api/snapshot'));}
      catch (e) {if (active) setError((e as Error).message);}
    }
    function connect() {
      if (!active) return;
      socket = new WebSocket((location.protocol === 'https:' ? 'wss:' : 'ws:') + '//' + location.host + '/ws');
      socket.onopen = () => {if (active) setOnline(true);};
      socket.onmessage = event => {accept(JSON.parse(event.data) as Snapshot);};
      socket.onclose = () => {
        if (!active) return;
        setOnline(false);
        timer = setTimeout(() => {void load(); connect();}, 2500);
      };
    }
    void load(); connect();
    return () => {active = false; clearTimeout(timer); socket?.close(); setOnline(false);};
  }, [session, workflow]);

  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(null), notice.error ? 10000 : 5500);
    return () => clearTimeout(timer);
  }, [notice]);

  function go(id: string) {
    location.hash = id;
    setPage(id);
    setDrawer(false);
    window.scrollTo({top: 0});
  }

  async function switchCompany() {
    setPrior(session);
    try {
      await request('/api/logout', {});
      sessionStorage.setItem('dairymind-signed-out', 'yes');
      setAuth(null); setData(undefined); setNotice(null); setError('');
    } catch (e) {setNotice({text: (e as Error).message, error: true});}
  }

  async function signIn(company: string, role: Role, password: string) {
    try {
      setBusy(true); setError(''); setData(undefined);
      setAuth(await request<Session>('/api/login', {company, role, password}));
      sessionStorage.removeItem('dairymind-signed-out');
    } catch (e) {setError((e as Error).message);}
    finally {setBusy(false);}
  }

  const act: Command = async (path, body = {}, message) => {
    if (writing.current) return false;
    const actor = authentic.current;
    writing.current = true; setBusy(true);
    try {
      const outcome = await request<{status?: string}>(path, body);
      const updated = await request<Snapshot>('/api/snapshot');
      if (actor === authentic.current) {
        setData(previous => previous?.company.id === updated.company.id && previous.revision > updated.revision ? previous : updated);
        const detail = outcome.status === 'fallback' ? 'Public forecast unavailable. Cached or synthetic inputs are active.' :
          outcome.status === 'unavailable' ? 'Public feeds are unavailable. Scenario signals remain active.' :
          outcome.status === 'partial' ? 'One public feed was unavailable. Available headlines were screened.' : message;
        if (detail) setNotice({text: detail, error: false});
      }
      return true;
    } catch (e) {
      if (actor === authentic.current) setNotice({text: (e as Error).message, error: true});
      return false;
    } finally {writing.current = false; setBusy(false);}
  };

  if (loading || !demo || (session && !workflow && !data)) return <main className="auth-page"><div className="auth-card panel"><Logo/><h1>{error ? 'Workspace unavailable' : 'Loading workspace'}</h1>{error ? <><p role="alert">{error}</p><button onClick={() => location.reload()}>Retry connection</button></> : <div role="status" className="loading-track"/>}</div></main>;
  if (!session) return <SignIn demo={demo} signIn={signIn} error={error} busy={busy} prior={prior}/>;
  if (workflow) return <Suspense fallback={<main className="auth-page"><div role="status">Opening Waste Intelligence</div></main>}>
    <WasteWorkflow key={session.company} session={session} company={demo.companies.find(item => item.id === session.company)?.name ?? session.company}
      factory={() => go('overview')} switchCompany={switchCompany}/>
  </Suspense>;
  if (!data) return null;

  const screen = pageMap[page] ?? pageMap.overview;
  const operator = level[session.role] >= level.operator;
  const supervisor = level[session.role] >= level.supervisor;
  const waiting = data.actions.filter(d => d.status === 'pending').length;
  const shared = {data, act, operator, supervisor};
  const content = {
    overview: () => <Overview data={data} go={go}/>, factory: () => <Twin data={data}/>,
    climate: () => <Climate {...shared}/>, cooling: () => <Cooling {...shared}/>,
    sales: () => <Sales data={data}/>, production: () => <Production data={data} go={go}/>,
    inventory: () => <Inventory {...shared}/>, waste: () => <Inventory {...shared} waste/>,
    recovery: () => <Recovery {...shared} go={go}/>, crisis: () => <Crisis {...shared}/>,
    market: () => <Marketplace {...shared}/>, agents: () => <Agents data={data}/>, decisions: () => <Decisions {...shared}/>,
    simulation: () => <Simulation {...shared}/>, reports: () => <Reports data={data}/>,
    settings: () => <WorkspaceSettings data={data} session={session} switchCompany={switchCompany}/>,
  };

  return <div className="app-shell">
    {drawer && <button className="drawer-overlay" aria-label="Close navigation" onClick={() => setDrawer(false)}/>}
    <aside className={'sidebar' + (drawer ? ' sidebar-open' : '')}>
      <button className="brand-button" onClick={() => go('workflow')} aria-label="DairyMind home"><Logo/></button>
      <nav aria-label="Main navigation">{pages.map(([label, group]) => <div className="nav-group" key={label}><h2>{label}</h2>{group.map(item =>
        <a href={'#' + item.id} key={item.id} aria-current={page === item.id ? 'page' : undefined} className={page === item.id ? 'active' : ''} onClick={e => {e.preventDefault(); go(item.id);}}>
          <item.icon size={17}/><span>{item.label}</span>{item.id === 'decisions' && waiting > 0 && <b className="nav-count">{waiting}</b>}
        </a>)}</div>)}</nav>
      <div className="sidebar-bottom"><button className="company-switch" onClick={switchCompany}><span className="avatar">{data.company.name.split(' ').slice(0,2).map(v => v[0]).join('')}</span>
        <div><strong>{data.company.name}</strong><small>{capital(session.role)}</small></div><ChevronDown size={15}/></button></div>
    </aside>
    <div className="workspace">
      <header className="topbar"><div className="breadcrumb"><button className="icon-button nav-toggle" aria-label="Open navigation" onClick={() => setDrawer(true)}><Menu size={21}/></button><span>Operations</span><span className="divider">/</span><strong>{screen.label}</strong></div>
        <div className="top-actions"><button className="icon-button" aria-label="Open waste workflow" title="Open waste workflow" onClick={() => go('workflow')}><GitBranch size={17}/></button><span className={'connection' + (online ? ' online' : '')}><i/>{online ? 'Connected' : 'Reconnecting'}</span><Badge tone="blue">Simulation</Badge>
          <button className="icon-button bell" aria-label="Pending decisions" title="Pending decisions" onClick={() => go('decisions')}><Bell size={19}/>{waiting > 0 && <i/>}</button></div>
      </header>
      <main className="main-content">
        <div className="page-head"><div><h1>{screen.label}</h1><p>{screen.subtitle}</p></div><div className="heading-actions">
          <button title="Open scenario and clock settings" onClick={() => go('simulation')} className="scenario-pill"><i className={'status-dot ' + (data.emergency ? 'stop' : '')}/>{data.presets[data.scenario.preset] ?? 'Custom scenario'}</button>
          {page === 'overview' && <button className="primary" disabled={!operator || busy} onClick={async () => {
            if (await act('/api/scenario', {name: 'combined'}, 'Combined industrial crisis applied')) go('simulation');
          }}><Play size={15} fill="currentColor"/> Load crisis demo</button>}
        </div></div>
        {data.emergency && <div className="error-strip"><AlertCircle size={18}/> Simulation emergency stop is active.</div>}
        {error && <div className="error-strip" role="alert"><AlertCircle size={18}/>{error}</div>}
        <div className="page-panels" key={page + session.company}>{content[page as keyof typeof content]()}</div>
        <footer className="page-footer"><span>Virtual factory · Simulated industrial measurements and financial estimates</span><span>{stamp(data.time)} AST</span></footer>
      </main>
    </div>
    {notice && <div className={'toast ' + (notice.error ? 'error' : '')} role={notice.error ? 'alert' : 'status'}><AlertCircle size={18}/><span>{notice.text}</span><button className="icon-button" aria-label="Dismiss notification" onClick={() => setNotice(null)}><X size={16}/></button></div>}
  </div>;
}

createRoot(document.getElementById('root')!).render(<App/>);
