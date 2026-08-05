import { useState, useEffect, useRef } from 'react';
import {
  Terminal, Send, Square, Loader2, Globe, FolderCog, Cpu,
} from 'lucide-react';
import PageHeader from '../components/PageHeader';
import { API_BASE, WS_BASE } from '../config';

/* Live console for the autonomous JARVIS Code agent (/ws/code). */
const CodeAgent = () => {
  const [events, setEvents] = useState([]);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [connected, setConnected] = useState(false);
  const [models, setModels] = useState([]);
  const [model, setModel] = useState('');
  const [cwd, setCwd] = useState('');
  const [browserFrame, setBrowserFrame] = useState(null); // {image, url}
  const ws = useRef(null);
  const endRef = useRef(null);

  useEffect(() => {
    fetch(`${API_BASE}/api/models`).then(r => r.json())
      .then(d => setModels(d.code || [])).catch(() => {});

    let closed = false;
    const connect = () => {
      ws.current = new WebSocket(`${WS_BASE}/ws/code`);
      ws.current.onopen = () => setConnected(true);
      ws.current.onmessage = (e) => {
        const data = JSON.parse(e.data);
        if (data.type === 'agent') {
          setEvents(prev => [...prev, { kind: data.kind || 'log', content: data.content, tool: data.tool, image: data.image }]);
        } else if (data.type === 'final') {
          setEvents(prev => [...prev, { kind: 'final', content: data.content }]);
        } else if (data.type === 'busy') {
          setBusy(!!data.busy);
        } else if (data.type === 'browser') {
          setEvents(prev => [...prev, { kind: 'browser', content: `${data.event}: ${data.detail}` }]);
          if (data.event === 'closed') setBrowserFrame(null);
        } else if (data.type === 'browser_frame') {
          setBrowserFrame({ image: data.image, url: data.url });
        }
      };
      ws.current.onclose = () => {
        setConnected(false);
        if (!closed) setTimeout(connect, 3000);
      };
    };
    connect();
    return () => { closed = true; if (ws.current) ws.current.close(); };
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [events]);

  const sendAction = (action, content) => {
    if (ws.current?.readyState === WebSocket.OPEN) {
      ws.current.send(JSON.stringify({ action, content }));
    }
  };

  const run = () => {
    if (!input.trim() || busy) return;
    setEvents(prev => [...prev, { kind: 'user', content: input }]);
    sendAction('run_command', input);
    setInput('');
  };

  const tagFor = (kind) => ({
    user: 'CMD', thought: 'THINK', tool: 'TOOL', system: 'SYS',
    final: 'DONE', browser: 'WEB', log: 'LOG',
  }[kind] || kind.toUpperCase());

  return (
    <div className="page-enter" style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      <PageHeader
        icon={Terminal}
        title="JARVIS Code"
        sub="Autonomous coding agent with the full skill registry — watch it think, browse and build."
      >
        <span className={`chip ${connected ? 'on' : 'err'}`}>
          <span className={`dot ${connected ? 'on' : 'err'}`} /> {connected ? 'AGENT ONLINE' : 'OFFLINE'}
        </span>
        {busy && <span className="chip warn"><Loader2 size={11} className="animate-spin" /> EXECUTING</span>}
      </PageHeader>

      <div style={{ display: 'flex', gap: 14, marginBottom: 14, flexWrap: 'wrap' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <Cpu size={14} color="var(--primary)" />
          <select
            className="input"
            style={{ width: 260, padding: '8px 12px', fontSize: 13 }}
            value={model}
            onChange={(e) => { setModel(e.target.value); sendAction('set_model', e.target.value); }}
          >
            <option value="">Model — default</option>
            {models.map(m => <option key={m} value={m}>{m}</option>)}
          </select>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flex: 1, minWidth: 240 }}>
          <FolderCog size={14} color="var(--primary)" />
          <input
            className="input"
            style={{ padding: '8px 12px', fontSize: 13 }}
            placeholder="Working directory (optional) — press Enter to pin"
            value={cwd}
            onChange={(e) => setCwd(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && cwd.trim() && sendAction('set_cwd', cwd.trim())}
          />
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: browserFrame ? 'minmax(0,1.5fr) minmax(0,1fr)' : '1fr', gap: 14, flex: 1, minHeight: 0 }}>
        {/* agent event log */}
        <div className="panel frame" style={{ display: 'flex', flexDirection: 'column', minHeight: 320 }}>
          <span className="frame-b" />
          <div className="code-log" style={{ flex: 1, overflowY: 'auto', padding: '16px 18px' }}>
            {events.length === 0 && (
              <div style={{ color: 'var(--text-faint)', padding: '28px 0', textAlign: 'center' }}>
                <Terminal size={26} style={{ marginBottom: 10, opacity: 0.6 }} />
                <div className="hud-label">AGENT IDLE — ISSUE A DIRECTIVE BELOW</div>
              </div>
            )}
            {events.map((ev, i) => (
              <div className={`ev ${ev.kind}`} key={i}>
                <span className="tag">{tagFor(ev.kind)}</span>
                <div style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word', color: ev.kind === 'final' ? 'var(--teal)' : ev.kind === 'user' ? '#eafaff' : undefined }}>
                  {ev.tool && <span style={{ color: 'var(--amber)' }}>[{ev.tool}] </span>}
                  {ev.content}
                  {ev.image && (
                    <img src={`data:image/png;base64,${ev.image}`} alt="Agent output"
                      style={{ display: 'block', maxWidth: 380, borderRadius: 10, border: '1px solid var(--line-strong)', marginTop: 8 }} />
                  )}
                </div>
              </div>
            ))}
            <div ref={endRef} />
          </div>

          <div style={{ display: 'flex', gap: 10, padding: 14, borderTop: '1px solid var(--line)' }}>
            <input
              className="input mono"
              style={{ fontSize: 13.5 }}
              placeholder='Directive — e.g. "build a snake game in python and run it"'
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && run()}
              disabled={!connected}
            />
            {busy ? (
              <button className="btn danger" onClick={() => sendAction('stop')}><Square size={14} /> Stop</button>
            ) : (
              <button className="btn primary" onClick={run} disabled={!connected || !input.trim()}><Send size={14} /> Run</button>
            )}
          </div>
        </div>

        {/* live browser feed */}
        {browserFrame && (
          <div className="panel frame" style={{ display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
            <span className="frame-b" />
            <div style={{ display: 'flex', alignItems: 'center', gap: 9, padding: '10px 14px', borderBottom: '1px solid var(--line)' }}>
              <Globe size={13} color="var(--primary)" />
              <span className="mono" style={{ fontSize: 11.5, color: 'var(--text-dim)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                {browserFrame.url}
              </span>
              <span className="chip on" style={{ marginLeft: 'auto', flexShrink: 0 }}>LIVE</span>
            </div>
            <div style={{ flex: 1, overflow: 'auto', background: '#02060c' }}>
              <img src={`data:image/png;base64,${browserFrame.image}`} alt="Agent browser feed" style={{ width: '100%', display: 'block' }} />
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

export default CodeAgent;
