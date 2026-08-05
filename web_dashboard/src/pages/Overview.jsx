import { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import {
  LayoutGrid, MessageSquare, Camera, Terminal, Map, Music, Briefcase, Shapes,
  MonitorPlay, BrainCircuit, Hand, BellRing, Clapperboard, Blocks, Boxes,
  ScanEye, Settings2, Lightbulb, Cpu, MemoryStick, HardDrive, ArrowDownUp,
} from 'lucide-react';
import PageHeader from '../components/PageHeader';
import Reveal from '../components/Reveal';
import { API_BASE } from '../config';

const MODULES = [
  { to: '/app/chat', icon: MessageSquare, name: 'Neural Link', desc: 'Talk to the orchestrator' },
  { to: '/app/code', icon: Terminal, name: 'JARVIS Code', desc: 'Autonomous coding agent' },
  { to: '/app/sandbox', icon: Boxes, name: 'Dev Sandbox', desc: 'E2B Linux containers' },
  { to: '/app/vision', icon: Camera, name: 'Hand Control', desc: 'Gesture cursor control' },
  { to: '/app/aircam', icon: Hand, name: 'Air Camera', desc: 'Air typing · light writing' },
  { to: '/app/screen', icon: MonitorPlay, name: 'Screen Intel', desc: 'Live screen analysis' },
  { to: '/app/mind', icon: BrainCircuit, name: 'Mind Control', desc: 'Neural interface HUD' },
  { to: '/app/xray', icon: ScanEye, name: 'X-Ray Scan', desc: 'Vision deep-scan' },
  { to: '/app/maps', icon: Map, name: 'Atlas Maps', desc: 'Global OSM intelligence' },
  { to: '/app/music', icon: Music, name: 'Music Lab', desc: 'Local track generation' },
  { to: '/app/business', icon: Briefcase, name: 'Business Builder', desc: '24/7 agent company' },
  { to: '/app/forge', icon: Shapes, name: '3D Forge', desc: 'Image → photoreal 3D' },
  { to: '/app/videos', icon: Clapperboard, name: 'Video Vault', desc: 'Rendered video library' },
  { to: '/app/reminders', icon: BellRing, name: 'Reminders', desc: 'Scheduled alerts' },
  { to: '/app/connectors', icon: Blocks, name: 'Connectors', desc: 'Messaging bridges' },
  { to: '/app/system', icon: Settings2, name: 'System Core', desc: 'Models · voice · biometrics' },
];

const Ring = ({ value = 0, label, icon: Icon, color = 'var(--primary)' }) => {
  const r = 34;
  const c = 2 * Math.PI * r;
  const pct = Math.max(0, Math.min(100, value));
  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
      <div className="ring-wrap">
        <svg width="92" height="92" viewBox="0 0 92 92">
          <circle cx="46" cy="46" r={r} fill="none" stroke="rgba(64,196,255,0.1)" strokeWidth="6" />
          <circle
            cx="46" cy="46" r={r} fill="none"
            stroke={color} strokeWidth="6" strokeLinecap="round"
            strokeDasharray={c}
            strokeDashoffset={c - (c * pct) / 100}
            transform="rotate(-90 46 46)"
            style={{ transition: 'stroke-dashoffset 0.9s cubic-bezier(0.16,1,0.3,1)', filter: `drop-shadow(0 0 6px ${color})` }}
          />
        </svg>
        <span className="ring-val">{Math.round(pct)}%</span>
      </div>
      <div className="ring-cap">
        <div className="hud-label" style={{ display: 'flex', alignItems: 'center', gap: 6, justifyContent: 'center' }}>
          <Icon size={11} /> {label}
        </div>
      </div>
    </div>
  );
};

const fmtUptime = (sec) => {
  if (!sec) return '—';
  const d = Math.floor(sec / 86400), h = Math.floor((sec % 86400) / 3600), m = Math.floor((sec % 3600) / 60);
  return `${d ? d + 'd ' : ''}${h}h ${m}m`;
};

const Overview = () => {
  const [stats, setStats] = useState(null);
  const [suggestions, setSuggestions] = useState([]);
  const [models, setModels] = useState(null);

  useEffect(() => {
    let alive = true;
    const poll = async () => {
      try {
        const s = await fetch(`${API_BASE}/api/system/stats`).then(r => r.json());
        if (alive) setStats(s);
      } catch { /* offline */ }
    };
    poll();
    const id = setInterval(poll, 3000);

    fetch(`${API_BASE}/api/suggestions`).then(r => r.json())
      .then(d => alive && setSuggestions(d.suggestions || [])).catch(() => {});
    fetch(`${API_BASE}/api/models`).then(r => r.json())
      .then(d => alive && setModels(d)).catch(() => {});

    return () => { alive = false; clearInterval(id); };
  }, []);

  return (
    <div>
      <PageHeader
        icon={LayoutGrid}
        title="Command Deck"
        sub="System overview — live telemetry, intelligence and module launch."
      >
        {models?.active && <span className="chip on">BRAIN · {models.active}</span>}
      </PageHeader>

      {/* telemetry */}
      <Reveal>
        <div className="panel glowline frame pad" style={{ marginBottom: 18 }}>
          <span className="frame-b" />
          <div className="hud-label bright" style={{ marginBottom: 18 }}>LIVE TELEMETRY</div>
          <div style={{ display: 'flex', gap: 34, flexWrap: 'wrap', alignItems: 'center' }}>
            <Ring value={stats?.cpu ?? 0} label="CPU" icon={Cpu} />
            <Ring value={stats?.mem_percent ?? 0} label="Memory" icon={MemoryStick} color="var(--teal)" />
            <Ring value={stats?.disk_percent ?? 0} label="Disk" icon={HardDrive} color="var(--violet)" />
            <div style={{ flex: 1, minWidth: 240 }}>
              <div className="data-row"><span className="k">Net Down</span><span className="v">{Math.round(stats?.net_down_kbps ?? 0)} kb/s</span></div>
              <div className="data-row"><span className="k">Net Up</span><span className="v">{Math.round(stats?.net_up_kbps ?? 0)} kb/s</span></div>
              <div className="data-row"><span className="k">Memory</span><span className="v">{stats ? `${stats.mem_used_gb.toFixed(1)} / ${stats.mem_total_gb.toFixed(1)} GB` : '—'}</span></div>
              <div className="data-row"><span className="k">Uptime</span><span className="v">{fmtUptime(stats?.uptime_sec)}</span></div>
              {stats?.battery_percent != null && (
                <div className="data-row"><span className="k">Power</span><span className="v">{stats.battery_percent}% {stats.on_ac ? '· AC' : '· BATT'}</span></div>
              )}
            </div>
          </div>
        </div>
      </Reveal>

      {/* suggestions */}
      {suggestions.length > 0 && (
        <Reveal>
          <div className="panel frame pad" style={{ marginBottom: 18, borderColor: 'rgba(255,181,71,0.25)' }}>
            <span className="frame-b" />
            <div className="hud-label" style={{ color: 'var(--amber)', marginBottom: 12, display: 'flex', alignItems: 'center', gap: 8 }}>
              <Lightbulb size={13} /> PREDICTIVE INTELLIGENCE
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {suggestions.slice(0, 4).map((s, i) => (
                <div key={i} style={{ fontSize: 13.5, color: 'var(--text-dim)', display: 'flex', gap: 10 }}>
                  <span style={{ color: 'var(--amber)' }}>▸</span>
                  {typeof s === 'string' ? s : s.text || s.suggestion || JSON.stringify(s)}
                </div>
              ))}
            </div>
          </div>
        </Reveal>
      )}

      {/* module launcher */}
      <Reveal>
        <div className="hud-label bright" style={{ margin: '8px 0 14px', display: 'flex', alignItems: 'center', gap: 10 }}>
          <ArrowDownUp size={12} /> MODULE LAUNCH
        </div>
      </Reveal>
      <div className="tile-grid">
        {MODULES.map((m, i) => (
          <Reveal key={m.to} delay={(i % 4) * 55}>
            <Link to={m.to} className="tile frame sweep-hover">
              <span className="frame-b" />
              <m.icon size={22} strokeWidth={1.7} className="t-icon" />
              <span className="t-name">{m.name}</span>
              <span className="t-desc">{m.desc}</span>
            </Link>
          </Reveal>
        ))}
      </div>
    </div>
  );
};

export default Overview;
