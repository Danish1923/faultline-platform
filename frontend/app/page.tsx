'use client';
import { useEffect, useRef, useState } from 'react';
import { Activity, AlertTriangle, Box, CheckCircle2, ChevronRight, CircleDot, FileText, Layers, LogOut, Radio, RefreshCw, Search, Shield, Terminal, Zap } from 'lucide-react';

type Incident = { id: string; service: string; title: string; status: string; severity: string; created: string; findings: Record<string, unknown> };
type Event = { id: string; service: string; kind: string; severity: string; message: string; created: string };
type Overview = { events: number; incidents: number; active: number; services: string[] };
type View = 'Overview' | 'Incidents' | 'Telemetry' | 'Services' | 'Audit';
const navigation = [{name:'Overview', icon:Layers}, {name:'Incidents', icon:AlertTriangle}, {name:'Telemetry', icon:Activity}, {name:'Services', icon:Box}, {name:'Audit', icon:Shield}] as const;
const date = (s: string) => new Date(s).toLocaleString();

export default function Home() {
  const [token, setToken] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [view, setView] = useState<View>('Overview');
  const [overview, setOverview] = useState<Overview | null>(null);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [events, setEvents] = useState<Event[]>([]);
  const [edges, setEdges] = useState<{source:string; target:string}[]>([]);
  const [audit, setAudit] = useState<{actor:string; action:string; target:string; created:string}[]>([]);
  const [selected, setSelected] = useState<Incident | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [query, setQuery] = useState('');
  const session = useRef(0);

  async function api(path: string, auth = token, body?: unknown) {
    const r = await fetch('/api' + path, {method: body === undefined ? 'GET' : 'POST',
      headers: {'Content-Type':'application/json', ...(auth ? {Authorization:'Bearer ' + auth} : {})},
      ...(body === undefined ? {} : {body:JSON.stringify(body)})});
    if (!r.ok) throw new Error('Request failed (' + r.status + ')');
    return r.json();
  }
  async function refresh(auth = token) {
    const generation = session.current;
    setBusy(true); setError('');
    try {
      const [o, i, e] = await Promise.all([api('/overview',auth),api('/incidents',auth),api('/events',auth)]);
      if (session.current !== generation) return;
      setOverview(o); setIncidents(i); setEvents(e);
      if (view === 'Services') { const result = await api('/dependencies',auth); if (session.current === generation) setEdges(result); }
      if (view === 'Audit') { const result = await api('/audit',auth); if (session.current === generation) setAudit(result); }
    } catch (e) { if (session.current === generation) setError(String(e)); }
    finally { if (session.current === generation) setBusy(false); }
  }
  useEffect(() => {
    if (!token) return;
    void refresh(token);
    const timer = setInterval(() => void refresh(token), 30000);
    return () => clearInterval(timer);
    // Refresh when the active session or view changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, view]);
  async function login(e: React.FormEvent) {
    e.preventDefault(); setError('');
    try { const r = await api('/auth/login','',{email,password}); session.current++; setToken(r.access_token); setPassword(''); }
    catch (e) { setError(String(e)); }
  }
  async function action(kind: 'investigate' | 'resolve') {
    if (!selected) return;
    const generation = session.current;
    setBusy(true); setError('');
    try { const i = await api('/incidents/' + selected.id + '/' + kind, token, {});
      if (session.current === generation) { setSelected(i); await refresh(); } }
    catch (e) { if (session.current === generation) setError(String(e)); }
    finally { if (session.current === generation) setBusy(false); }
  }
  const filtered = incidents.filter(i => (i.title + ' ' + i.service).toLowerCase().includes(query.toLowerCase()));
  function incidentList(items: Incident[]) {
    return <div className="rows">{items.length ? items.map(i => <button className="incident-row" key={i.id} onClick={() => setSelected(i)}>
      <span className="incident-icon"><AlertTriangle size={18}/></span>
      <span className="row-main"><strong>{i.title}</strong><small>{i.service} · {date(i.created)}</small></span>
      <span className={'badge ' + i.status}>{i.status}</span><ChevronRight size={16}/>
    </button>) : <p className="empty">No incidents to display.</p>}</div>;
  }
  if (!token) return <main className="login-screen"><form className="login-card" onSubmit={login}>
    <div className="brand-mark"><Zap size={23}/></div><h1>FAULTLINE</h1><p>Investigation console</p>
    <label>Email<input type="email" required value={email} onChange={e=>setEmail(e.target.value)} /></label>
    <label>Password<input type="password" required value={password} onChange={e=>setPassword(e.target.value)} /></label>
    {error && <p role="alert" className="error">{error}</p>}<button className="primary">Sign in</button>
  </form></main>;
  return <div className="shell">
    <aside><div className="brand"><div className="brand-mark"><Zap size={22}/></div><div><b>FAULTLINE</b><small>ENGINEERING CONSOLE</small></div></div>
      <div className="nav-label">WORKSPACE</div>
      <nav>{navigation.map(({name,icon:Icon}) => <button key={name} className={view===name?'active':''} onClick={()=>{setView(name);setSelected(null);setQuery('');}}><Icon size={18}/>{name}</button>)}</nav>
      <button className="logout" onClick={()=>{session.current++;setToken('');setSelected(null);setOverview(null);setIncidents([]);setEvents([]);setAudit([]);setEdges([]);setBusy(false);setView('Overview');setError('');}}><LogOut size={17}/> Sign out</button>
    </aside>
    <main className="workspace">
      <header><div className="eyebrow"><span className="live-dot"/> INVESTIGATION WORKSPACE</div>
        <button className="outline" disabled={busy} onClick={()=>void refresh()}><RefreshCw size={15}/> Refresh</button></header>
      {error && <p role="alert" className="error">{error}</p>}
      <div className="heading"><div><h1>{view}</h1><p>{({Overview:'Application reliability at a glance.',Incidents:'Investigate and resolve service failures.',Telemetry:'Recent logs, metrics, traces and deployments.',Services:'Services reporting telemetry.',Audit:'Recorded operator activity.'})[view]}</p></div></div>
      {view === 'Overview' && <>
        <div className="stats">{[
          {label:'Active incidents', value:overview?.active, icon:AlertTriangle, tone:'amber'},
          {label:'Services', value:overview?.services.length, icon:Box, tone:'blue'},
          {label:'Telemetry events', value:overview?.events, icon:Radio, tone:'violet'},
          {label:'Total incidents', value:overview?.incidents, icon:CheckCircle2, tone:'green'}
        ].map(({label,value,icon:Icon,tone})=><div className="stat" key={label}><span className={'stat-icon '+tone}><Icon size={19}/></span><small>{label}</small><strong>{value ?? '—'}</strong></div>)}</div>
        <section className="panel"><div className="panel-head"><div><h2>Recent incidents</h2><p>Latest detected failures</p></div><button className="link" onClick={()=>setView('Incidents')}>View all <ChevronRight size={15}/></button></div>{incidentList(incidents.slice(0,6))}</section>
      </>}
      {view === 'Incidents' && <section className="panel"><div className="panel-head"><h2>Incident queue</h2><label className="search"><Search size={16}/><input placeholder="Filter incidents" value={query} onChange={e=>setQuery(e.target.value)}/></label></div>{incidentList(filtered)}</section>}
      {(view === 'Overview' || view === 'Telemetry') && <section className="panel"><div className="panel-head"><div><h2>Telemetry stream</h2><p>Most recent signals</p></div><Activity size={19}/></div>
        <div className="rows">{events.slice(0,view==='Overview'?5:100).map(e=><div className="event-row" key={e.id}><CircleDot size={15}/><span className="row-main"><strong>{e.message}</strong><small>{e.service} · {date(e.created)}</small></span><span className={'badge '+e.severity}>{e.kind}</span></div>)}
        {!events.length && <p className="empty">No telemetry received.</p>}</div></section>}
      {view==='Services' && <><section className="panel"><div className="panel-head"><h2>Service inventory</h2></div>{overview?.services.map(s=><div className="event-row" key={s}><Box size={18}/><strong>{s}</strong><span className="badge">Reporting</span></div>)}</section>
        <section className="panel"><div className="panel-head"><h2>Service dependencies</h2></div>
          {edges.map(e=><div className="event-row" key={e.source+':'+e.target}><span>{e.source}</span><ChevronRight size={16}/><strong>{e.target}</strong></div>)}
          {!edges.length && <p className="empty">No peer attributes observed in recent traces.</p>}</section></>}
      {view==='Audit' && <section className="panel"><div className="panel-head"><h2>Audit log</h2></div>{audit.map((a,n)=><div className="event-row" key={n}><FileText size={16}/><span className="row-main"><strong>{a.action} · {a.actor}</strong><small>{a.target} · {date(a.created)}</small></span></div>)}</section>}
    </main>
    {selected && <div className="overlay" onClick={()=>setSelected(null)}><section className="drawer" onClick={e=>e.stopPropagation()}>
      <button className="outline close" onClick={()=>setSelected(null)}>Close</button><div className="eyebrow">INCIDENT DETAILS</div>
      <h2>{selected.title}</h2><p>{selected.service} · {selected.status}</p>
      <div className="actions"><button className="primary" disabled={busy || selected.status==='resolved'} onClick={()=>void action('investigate')}><Terminal size={16}/> Investigate</button>
      <button className="outline" disabled={busy || selected.status==='resolved'} onClick={()=>void action('resolve')}>Resolve</button></div>
      <h3>Investigation report</h3><pre>{Object.keys(selected.findings || {}).length ? JSON.stringify(selected.findings,null,2) : 'Run an investigation to generate findings.'}</pre>
    </section></div>}
  </div>;
}
