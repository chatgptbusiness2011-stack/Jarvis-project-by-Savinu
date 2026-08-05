import { useState } from 'react';
import { Loader2, ExternalLink, RotateCw } from 'lucide-react';
import { API_BASE } from '../config';

/* Full-bleed embed of one of the cinematic HUD apps served by the backend
   at /hud/<page>.html — same origin, fully wired to the same APIs. */
const HudEmbed = ({ page, icon: Icon, title, sub, query = '' }) => {
  const [loaded, setLoaded] = useState(false);
  const [nonce, setNonce] = useState(0);
  const src = `${API_BASE}/hud/${page}${query}${query ? '&' : '?'}r=${nonce}`;

  return (
    <div className="embed-fill">
      <div className="embed-bar">
        {Icon && <Icon size={17} color="var(--primary)" strokeWidth={1.8} />}
        <span className="display" style={{ fontSize: 13, letterSpacing: '0.18em', textTransform: 'uppercase', color: '#eafaff' }}>
          {title}
        </span>
        <span style={{ fontSize: 12, color: 'var(--text-faint)' }}>{sub}</span>
        <div style={{ flex: 1 }} />
        {!loaded && <Loader2 size={15} className="animate-spin" color="var(--primary)" />}
        <button className="btn ghost sm icon" title="Reload module" onClick={() => { setLoaded(false); setNonce(n => n + 1); }}>
          <RotateCw size={14} />
        </button>
        <a className="btn ghost sm icon" title="Open standalone" href={`${API_BASE}/hud/${page}${query}`} target="_blank" rel="noreferrer">
          <ExternalLink size={14} />
        </a>
      </div>
      <iframe
        key={nonce}
        src={src}
        title={title}
        allow="camera; microphone; fullscreen; geolocation"
        onLoad={() => setLoaded(true)}
      />
    </div>
  );
};

export default HudEmbed;
