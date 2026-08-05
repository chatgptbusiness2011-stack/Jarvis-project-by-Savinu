import { useState, useEffect, useRef } from 'react';
import { Cast, Wifi, QrCode, Copy, Check, X, Loader2, MonitorSmartphone, Unplug } from 'lucide-react';
import { API_BASE, WS_BASE } from '../config';

/* Mirrors the live chat to any TV / phone / tablet on the LAN. */
const CastPanel = () => {
  const [castState, setCastState] = useState('idle'); // idle | creating | active
  const [sessionId, setSessionId] = useState(null);
  const [displayUrl, setDisplayUrl] = useState('');
  const [displayCount, setDisplayCount] = useState(0);
  const [copied, setCopied] = useState(false);
  const [showQR, setShowQR] = useState(false);
  const castWs = useRef(null);

  useEffect(() => {
    if (castState !== 'active' || !sessionId) return;
    castWs.current = new WebSocket(`${WS_BASE}/ws/cast/host/${sessionId}`);
    castWs.current.onmessage = (event) => {
      const data = JSON.parse(event.data);
      if (data.type === 'display_connected' || data.type === 'display_disconnected') {
        setDisplayCount(data.count);
      }
    };
    return () => { if (castWs.current) castWs.current.close(); };
  }, [castState, sessionId]);

  // Expose the forwarder used by the chat page.
  useEffect(() => {
    window.__jarvisCastSend = (data) => {
      if (castWs.current && castWs.current.readyState === WebSocket.OPEN) {
        try { castWs.current.send(JSON.stringify(data)); } catch { /* ignore */ }
      }
    };
    window.__jarvisCastActive = castState === 'active';
    return () => {
      window.__jarvisCastSend = null;
      window.__jarvisCastActive = false;
    };
  }, [castState]);

  const startCasting = async () => {
    setCastState('creating');
    try {
      const res = await fetch(`${API_BASE}/api/cast/create`, { method: 'POST' });
      const data = await res.json();
      if (data.success) {
        setSessionId(data.session_id);
        setDisplayUrl(data.display_url);
        setCastState('active');
      } else setCastState('idle');
    } catch {
      setCastState('idle');
    }
  };

  const stopCasting = () => {
    if (castWs.current) castWs.current.close();
    setCastState('idle');
    setSessionId(null);
    setDisplayUrl('');
    setDisplayCount(0);
    setShowQR(false);
  };

  const copyUrl = () => {
    navigator.clipboard.writeText(displayUrl);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  if (castState !== 'active') {
    return (
      <button className="btn ghost" style={{ width: '100%' }} onClick={startCasting} disabled={castState === 'creating'}>
        {castState === 'creating'
          ? <><Loader2 size={15} className="animate-spin" /> Linking…</>
          : <><Cast size={15} /> Cast to device</>}
      </button>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <span className="chip on"><span className="dot on" /> Casting</span>
        <button className="btn ghost sm icon" onClick={stopCasting} title="Stop casting"><X size={13} /></button>
      </div>

      <div className="panel" style={{ padding: '9px 12px', display: 'flex', flexDirection: 'column', gap: 6, fontSize: 12 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <Wifi size={13} color="var(--primary)" />
          <span style={{ color: 'var(--text-faint)', flex: 1 }}>Session</span>
          <span className="mono">{sessionId}</span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <MonitorSmartphone size={13} color="var(--teal)" />
          <span style={{ color: 'var(--text-faint)', flex: 1 }}>Displays</span>
          <span className="mono" style={{ color: displayCount > 0 ? 'var(--teal)' : 'var(--text-faint)' }}>{displayCount}</span>
        </div>
      </div>

      <div className="panel" style={{ padding: '8px 10px', display: 'flex', alignItems: 'center', gap: 8 }}>
        <span className="mono" style={{ flex: 1, fontSize: 10.5, color: 'var(--primary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
          {displayUrl}
        </span>
        <button className="btn ghost sm icon" onClick={copyUrl} title="Copy URL">
          {copied ? <Check size={12} color="var(--teal)" /> : <Copy size={12} />}
        </button>
        <button className="btn ghost sm icon" onClick={() => setShowQR(!showQR)} title="QR code">
          <QrCode size={12} />
        </button>
      </div>

      {showQR && (
        <div className="panel" style={{ padding: 14, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8 }}>
          <img
            src={`https://api.qrserver.com/v1/create-qr-code/?size=170x170&data=${encodeURIComponent(displayUrl)}&bgcolor=040a14&color=35d6ff&format=svg`}
            alt="Cast QR code"
            style={{ width: 150, height: 150, borderRadius: 10 }}
          />
          <span style={{ fontSize: 11, color: 'var(--text-faint)' }}>Scan on the TV's browser</span>
        </div>
      )}

      <button className="btn danger sm" onClick={stopCasting}><Unplug size={13} /> Stop casting</button>
    </div>
  );
};

export default CastPanel;
