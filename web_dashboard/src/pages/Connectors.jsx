import { useState, useEffect, useCallback, useRef } from 'react';
import {
  Blocks, RefreshCw, CheckCircle2, XCircle, AlertTriangle, Loader2,
  MessageSquare, Music, GitBranch, FileText, Send, Mail,
} from 'lucide-react';
import PageHeader from '../components/PageHeader';
import Reveal from '../components/Reveal';
import { API_BASE } from '../config';

// Presentation only — the backend is the source of truth for which
// connectors exist and what state they're in.
const LOOK = {
  whatsapp: { icon: MessageSquare, color: '#25D366' },
  discord:  { icon: Blocks,        color: '#5865F2' },
  telegram: { icon: Send,          color: '#0088cc' },
  spotify:  { icon: Music,         color: '#1DB954' },
  github:   { icon: GitBranch,     color: '#e6edf3' },
  notion:   { icon: FileText,      color: '#e6edf3' },
  slack:    { icon: MessageSquare, color: '#E01E5A' },
  google:   { icon: Mail,          color: '#EA4335' },
};

const STATE_TEXT = {
  connected: 'CONNECTED',
  connecting: 'CONNECTING',
  awaiting_qr: 'SCAN QR',
  disconnected: 'OFFLINE',
  error: 'ERROR',
};

const Connectors = () => {
  const [connectors, setConnectors] = useState([]);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(null);
  const [offline, setOffline] = useState(false);
  const [tokens, setTokens] = useState({});
  const socketRef = useRef(null);

  const fetchConnectors = useCallback(async () => {
    setLoading(true);
    try {
      const data = await fetch(`${API_BASE}/api/connectors`).then(r => r.json());
      if (data.success) {
        setConnectors(data.connectors || []);
        setOffline(false);
      } else {
        setOffline(true);
      }
    } catch {
      setOffline(true);
    }
    setLoading(false);
  }, []);

  useEffect(() => { fetchConnectors(); }, [fetchConnectors]);

  // Live push from the core so QR codes and failures appear without a refresh.
  useEffect(() => {
    let closed = false;
    let retry;
    const open = () => {
      if (closed) return;
      try {
        const url = API_BASE.replace(/^http/, 'ws') + '/ws/connectors';
        const sock = new WebSocket(url);
        socketRef.current = sock;
        sock.onmessage = (ev) => {
          try {
            const msg = JSON.parse(ev.data);
            if (msg.type === 'connectors') {
              setConnectors(msg.connectors || []);
              setOffline(false);
            }
          } catch { /* ignore malformed frame */ }
        };
        sock.onclose = () => { socketRef.current = null; retry = setTimeout(open, 4000); };
        sock.onerror = () => { try { sock.close(); } catch { /* already closed */ } };
      } catch { retry = setTimeout(open, 4000); }
    };
    open();
    return () => { closed = true; clearTimeout(retry); try { socketRef.current?.close(); } catch { /* noop */ } };
  }, []);

  const act = async (id, action, body) => {
    setBusy(id);
    try {
      const data = await fetch(`${API_BASE}/api/connectors/${id}/${action}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body || {}),
      }).then(r => r.json());
      if (data.connectors) setConnectors(data.connectors);
      else await fetchConnectors();
    } catch {
      setOffline(true);
    }
    setBusy(null);
  };

  const liveCount = connectors.filter(c => c.state === 'connected').length;

  return (
    <div className="page-enter">
      <PageHeader
        icon={Blocks}
        title="Connectors"
        sub="Bridges between JARVIS and the outside world — status straight from the core."
      >
        <span className={`chip ${liveCount ? 'on' : ''}`}>{liveCount} LIVE</span>
        <button className="btn ghost sm" onClick={fetchConnectors} disabled={loading}>
          <RefreshCw size={13} className={loading ? 'animate-spin' : ''} /> Sync
        </button>
      </PageHeader>

      {offline && (
        <div className="feat-card frame" style={{ marginBottom: 16, borderColor: 'rgba(255,77,94,0.4)' }}>
          <p style={{ margin: 0 }}>
            JARVIS core is not reachable on {API_BASE}. Start it, then hit Sync.
          </p>
        </div>
      )}

      <div className="feat-grid" style={{ marginTop: 0 }}>
        {connectors.map((c, i) => {
          const look = LOOK[c.id] || { icon: Blocks, color: '#e6edf3' };
          const Icon = look.icon;
          const connected = c.state === 'connected';
          const errored = c.state === 'error';
          const pending = c.state === 'connecting' || c.state === 'awaiting_qr' || busy === c.id;

          return (
            <Reveal key={c.id} delay={(i % 3) * 60}>
              <div
                className="feat-card frame sweep-hover"
                style={{
                  borderColor: connected ? 'rgba(0,255,200,0.28)'
                    : errored ? 'rgba(255,77,94,0.35)' : undefined,
                }}
              >
                <span className="frame-b" />
                <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
                  <div className="fc-icon" style={{ marginBottom: 0, color: look.color }}>
                    <Icon size={20} strokeWidth={1.7} />
                  </div>
                  <div style={{ flex: 1 }}>
                    <h3>{c.name}</h3>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 3 }}>
                      {pending ? <Loader2 size={13} className="animate-spin" color="var(--amber, #ffb454)" />
                        : connected ? <CheckCircle2 size={13} color="var(--teal)" />
                        : errored ? <AlertTriangle size={13} color="var(--red)" />
                        : <XCircle size={13} color="var(--text-faint)" />}
                      <span
                        className="hud-label"
                        style={{
                          color: connected ? 'var(--teal)' : errored ? 'var(--red)' : undefined,
                        }}
                      >
                        {busy === c.id ? 'WORKING' : (STATE_TEXT[c.state] || 'UNKNOWN')}
                      </span>
                      {c.account && (
                        <span className="hud-label" style={{ opacity: 0.6 }}>· {c.account}</span>
                      )}
                    </div>
                  </div>
                </div>

                <p style={{ marginTop: 12 }}>{c.detail || c.desc}</p>

                {c.error && (
                  <p style={{ marginTop: 8, color: 'var(--red)', fontSize: 12, lineHeight: 1.5 }}>
                    {c.error}
                  </p>
                )}

                {c.id === 'whatsapp' && c.qr && (
                  <div style={{ marginTop: 12, textAlign: 'center' }}>
                    <img
                      src={c.qr}
                      alt="WhatsApp pairing QR code"
                      style={{
                        width: '100%', maxWidth: 200, background: '#fff',
                        border: '6px solid #fff', imageRendering: 'pixelated',
                      }}
                    />
                    <p style={{ marginTop: 8, fontSize: 12 }}>
                      WhatsApp → Settings → Linked devices → Link a device
                    </p>
                  </div>
                )}

                {c.auth === 'token' && (
                  <div style={{ display: 'flex', gap: 8, marginTop: 12 }}>
                    <input
                      type="password"
                      className="input sm"
                      style={{ flex: 1, minWidth: 0 }}
                      placeholder={c.has_token ? 'Token saved — paste to replace' : (c.token_label || 'Token')}
                      value={tokens[c.id] || ''}
                      autoComplete="off"
                      onChange={e => setTokens(t => ({ ...t, [c.id]: e.target.value }))}
                    />
                    <button
                      className="btn ghost sm"
                      disabled={!(tokens[c.id] || '').trim() || busy === c.id}
                      onClick={() => {
                        act(c.id, 'token', { token: tokens[c.id] });
                        setTokens(t => ({ ...t, [c.id]: '' }));
                      }}
                    >
                      Save
                    </button>
                  </div>
                )}

                {c.auth === 'token' && c.token_help && (
                  <p style={{ marginTop: 6, fontSize: 11, opacity: 0.65 }}>{c.token_help}</p>
                )}

                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 12 }}>
                  {connected ? (
                    <button className="btn ghost sm" disabled={busy === c.id}
                            onClick={() => act(c.id, 'disconnect')}>
                      {c.kind === 'live' ? 'Disconnect' : 'Unlink'}
                    </button>
                  ) : (
                    <button className="btn sm" disabled={busy === c.id}
                            onClick={() => act(c.id, 'connect', tokens[c.id] ? { token: tokens[c.id] } : {})}>
                      {c.kind === 'live' ? (errored ? 'Reconnect' : 'Connect') : 'Link account'}
                    </button>
                  )}
                  {c.id === 'whatsapp' && (
                    <button className="btn ghost sm" disabled={busy === c.id}
                            onClick={() => act(c.id, 'reset')}>
                      Reset session
                    </button>
                  )}
                </div>
              </div>
            </Reveal>
          );
        })}
      </div>
    </div>
  );
};

export default Connectors;
