import { useState, useEffect } from 'react';
import { Outlet, NavLink, useNavigate } from 'react-router-dom';
import {
  LayoutGrid, MessageSquare, Camera, MonitorPlay, BrainCircuit, Terminal, Boxes,
  Map, Music, Briefcase, Shapes, ScanEye, Hand, BellRing, Clapperboard, Blocks,
  Settings2, LogOut, Volume2, VolumeX,
} from 'lucide-react';
import CastPanel from './CastPanel';
import Orb from './Orb';
import { API_BASE } from '../config';

const NAV = [
  { sec: 'Core' },
  { to: '/app', end: true, label: 'Command Deck', icon: LayoutGrid },
  { to: '/app/chat', label: 'Neural Link', icon: MessageSquare },
  { to: '/app/code', label: 'JARVIS Code', icon: Terminal },
  { to: '/app/sandbox', label: 'Dev Sandbox', icon: Boxes },
  { sec: 'Perception' },
  { to: '/app/vision', label: 'Hand Control', icon: Camera },
  { to: '/app/aircam', label: 'Air Camera', icon: Hand },
  { to: '/app/screen', label: 'Screen Intel', icon: MonitorPlay },
  { to: '/app/mind', label: 'Mind Control', icon: BrainCircuit },
  { to: '/app/xray', label: 'X-Ray Scan', icon: ScanEye },
  { sec: 'Studios' },
  { to: '/app/maps', label: 'Atlas Maps', icon: Map },
  { to: '/app/music', label: 'Music Lab', icon: Music },
  { to: '/app/business', label: 'Business Builder', icon: Briefcase },
  { to: '/app/forge', label: '3D Forge', icon: Shapes },
  { to: '/app/videos', label: 'Video Vault', icon: Clapperboard },
  { sec: 'Ops' },
  { to: '/app/reminders', label: 'Reminders', icon: BellRing },
  { to: '/app/connectors', label: 'Connectors', icon: Blocks },
  { to: '/app/system', label: 'System Core', icon: Settings2 },
];

const AppShell = () => {
  const navigate = useNavigate();
  const [stats, setStats] = useState(null);
  const [voice, setVoice] = useState(null);
  const [clock, setClock] = useState(new Date());

  useEffect(() => {
    const tick = setInterval(() => setClock(new Date()), 1000);
    return () => clearInterval(tick);
  }, []);

  useEffect(() => {
    let alive = true;
    const poll = async () => {
      try {
        const [s, v] = await Promise.all([
          fetch(`${API_BASE}/api/system/stats`).then(r => r.json()),
          fetch(`${API_BASE}/api/voice/status`).then(r => r.json()),
        ]);
        if (alive) { setStats(s); setVoice(v); }
      } catch { /* backend offline — the pages surface their own state */ }
    };
    poll();
    const id = setInterval(poll, 4000);
    return () => { alive = false; clearInterval(id); };
  }, []);

  const toggleMute = async () => {
    if (!voice) return;
    try {
      const res = await fetch(`${API_BASE}/api/voice/mute`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ muted: !voice.muted }),
      });
      const data = await res.json();
      if (data.success) setVoice({ ...voice, muted: data.muted });
    } catch { /* ignore */ }
  };

  return (
    <div className="shell">
      <aside className="side">
        <div className="side-brand">
          <Orb size={38} />
          <div>
            <div className="word">JARVIS</div>
            <div className="tag">COMMAND INTERFACE</div>
          </div>
        </div>

        <nav className="side-nav">
          {NAV.map((item, i) =>
            item.sec ? (
              <div className="side-sec" key={`sec-${i}`}>{item.sec}</div>
            ) : (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}
              >
                <item.icon size={16} strokeWidth={1.8} />
                {item.label}
              </NavLink>
            )
          )}
        </nav>

        <div className="side-foot">
          <CastPanel />
          <button className="btn ghost sm" style={{ color: 'var(--red)' }} onClick={() => navigate('/')}>
            <LogOut size={14} /> Disconnect
          </button>
        </div>
      </aside>

      <div className="main-col">
        <header className="topbar">
          <span className="tb-stat"><span className={`dot ${stats ? 'on' : 'err'}`} />{stats ? 'LINK ACTIVE' : 'LINK DOWN'}</span>
          {stats && (
            <>
              <span className="tb-stat">CPU <b>{Math.round(stats.cpu)}%</b></span>
              <span className="tb-stat">MEM <b>{Math.round(stats.mem_percent)}%</b></span>
              <span className="tb-stat">NET <b>↓{Math.round(stats.net_down_kbps)}</b> kb/s</span>
              {stats.battery_percent != null && (
                <span className="tb-stat">PWR <b>{stats.battery_percent}%</b></span>
              )}
            </>
          )}
          <div className="spacer" />
          {voice && (
            <button
              className="btn ghost sm icon"
              title={voice.muted ? 'Voice muted — click to unmute' : 'Voice active — click to mute'}
              onClick={toggleMute}
              style={{ color: voice.muted ? 'var(--red)' : 'var(--teal)' }}
            >
              {voice.muted ? <VolumeX size={15} /> : <Volume2 size={15} />}
            </button>
          )}
          <span className="tb-clock">
            {clock.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })}
          </span>
        </header>

        <main className="content" id="content-root">
          <Outlet />
        </main>
      </div>
    </div>
  );
};

export default AppShell;
