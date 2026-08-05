import { useState, useEffect } from 'react';
import { Clapperboard, Play, RefreshCw, Film } from 'lucide-react';
import PageHeader from '../components/PageHeader';
import Reveal from '../components/Reveal';
import { API_BASE } from '../config';

const fmtSize = (b) => (b > 1e9 ? `${(b / 1e9).toFixed(1)} GB` : b > 1e6 ? `${(b / 1e6).toFixed(1)} MB` : `${Math.round(b / 1e3)} KB`);

const Videos = () => {
  const [videos, setVideos] = useState([]);
  const [active, setActive] = useState(null);
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    try {
      const d = await fetch(`${API_BASE}/api/videos`).then(r => r.json());
      setVideos(d.videos || []);
    } catch { /* offline */ }
    setLoading(false);
  };

  useEffect(() => { load(); }, []);

  return (
    <div className="page-enter">
      <PageHeader
        icon={Clapperboard}
        title="Video Vault"
        sub="Every video the pipeline has rendered — HyperFrames and Remotion."
      >
        <span className="chip">{videos.length} RENDERS</span>
        <button className="btn ghost sm" onClick={load}><RefreshCw size={13} className={loading ? 'animate-spin' : ''} /> Rescan</button>
      </PageHeader>

      {active && (
        <Reveal>
          <div className="panel glowline frame" style={{ marginBottom: 20, overflow: 'hidden' }}>
            <span className="frame-b" />
            <video
              key={active.filename}
              src={`${API_BASE}/api/videos/${encodeURIComponent(active.filename)}`}
              controls autoPlay
              style={{ width: '100%', maxHeight: '58vh', display: 'block', background: '#000' }}
            />
            <div style={{ padding: '12px 18px', display: 'flex', justifyContent: 'space-between', gap: 12 }}>
              <span className="mono" style={{ fontSize: 13, color: 'var(--primary)' }}>{active.filename}</span>
              <span className="mono" style={{ fontSize: 12, color: 'var(--text-faint)' }}>{fmtSize(active.size || 0)}</span>
            </div>
          </div>
        </Reveal>
      )}

      {!loading && videos.length === 0 && (
        <div className="panel pad" style={{ textAlign: 'center', color: 'var(--text-faint)', padding: 48 }}>
          <Film size={28} style={{ marginBottom: 12, opacity: 0.6 }} />
          <div className="hud-label" style={{ marginBottom: 8 }}>VAULT EMPTY</div>
          <p style={{ fontSize: 13 }}>Ask JARVIS to create a video from the Neural Link — renders land here.</p>
        </div>
      )}

      <div className="tile-grid">
        {videos.map((v, i) => (
          <Reveal key={v.filename} delay={(i % 4) * 55}>
            <button
              className="tile frame sweep-hover"
              onClick={() => setActive(v)}
              style={{ width: '100%', cursor: 'pointer', textAlign: 'left', borderColor: active?.filename === v.filename ? 'var(--primary)' : undefined }}
            >
              <span className="frame-b" />
              <div style={{
                aspectRatio: '16 / 9', borderRadius: 9, background: 'rgba(2,8,16,0.8)',
                border: '1px solid var(--line)', display: 'flex', alignItems: 'center', justifyContent: 'center',
              }}>
                <Play size={26} color="var(--primary)" />
              </div>
              <span className="t-name mono" style={{ fontSize: 12.5, wordBreak: 'break-all' }}>{v.filename}</span>
              <span className="t-desc">{fmtSize(v.size || 0)} · {v.modified ? new Date(v.modified * 1000).toLocaleString() : ''}</span>
            </button>
          </Reveal>
        ))}
      </div>
    </div>
  );
};

export default Videos;
