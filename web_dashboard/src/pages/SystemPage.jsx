import { useState, useEffect } from 'react';
import {
  Settings2, Cpu, Volume2, VolumeX, ScanFace, CheckCircle2, XCircle, Loader2, ExternalLink,
} from 'lucide-react';
import PageHeader from '../components/PageHeader';
import Reveal from '../components/Reveal';
import { API_BASE } from '../config';

const SystemPage = () => {
  const [models, setModels] = useState(null);
  const [selecting, setSelecting] = useState(false);
  const [voice, setVoice] = useState(null);
  const [face, setFace] = useState(null);
  const [stats, setStats] = useState(null);

  const loadAll = async () => {
    try {
      const [m, v, f, s] = await Promise.all([
        fetch(`${API_BASE}/api/models`).then(r => r.json()),
        fetch(`${API_BASE}/api/voice/status`).then(r => r.json()),
        fetch(`${API_BASE}/api/face/status`).then(r => r.json()),
        fetch(`${API_BASE}/api/system/stats`).then(r => r.json()),
      ]);
      setModels(m); setVoice(v); setFace(f); setStats(s);
    } catch { /* offline */ }
  };

  useEffect(() => {
    loadAll();
    const id = setInterval(async () => {
      try { setStats(await fetch(`${API_BASE}/api/system/stats`).then(r => r.json())); } catch { /* ignore */ }
    }, 4000);
    return () => clearInterval(id);
  }, []);

  const selectModel = async (model) => {
    setSelecting(true);
    try {
      const d = await fetch(`${API_BASE}/api/models/select`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model }),
      }).then(r => r.json());
      if (d.success) setModels(m => ({ ...m, active: d.active }));
    } catch { /* ignore */ }
    setSelecting(false);
  };

  const toggleMute = async () => {
    if (!voice) return;
    try {
      const d = await fetch(`${API_BASE}/api/voice/mute`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ muted: !voice.muted }),
      }).then(r => r.json());
      if (d.success) setVoice({ ...voice, muted: d.muted });
    } catch { /* ignore */ }
  };

  return (
    <div className="page-enter">
      <PageHeader
        icon={Settings2}
        title="System Core"
        sub="Brain model, voice systems, biometric gate and machine telemetry."
      />

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: 18 }}>
        {/* brain */}
        <Reveal>
          <div className="panel glowline frame pad">
            <span className="frame-b" />
            <div className="hud-label bright" style={{ marginBottom: 14, display: 'flex', alignItems: 'center', gap: 8 }}>
              <Cpu size={13} /> BRAIN MODEL
            </div>
            {models ? (
              <>
                <div className="data-row"><span className="k">Active</span><span className="v" style={{ color: 'var(--teal)' }}>{models.active || '—'}</span></div>
                <label className="field-label" style={{ marginTop: 14 }}>Switch model</label>
                <div style={{ display: 'flex', gap: 8 }}>
                  <select className="input" value={models.active || ''} onChange={(e) => selectModel(e.target.value)} disabled={selecting}>
                    {(models.chat || []).map(m => <option key={m} value={m}>{m}</option>)}
                  </select>
                  {selecting && <Loader2 size={16} className="animate-spin" style={{ alignSelf: 'center', color: 'var(--primary)' }} />}
                </div>
                <p style={{ fontSize: 12, color: 'var(--text-faint)', marginTop: 10 }}>
                  Self-healing fallback chain stays active — if a model errors, the core auto-switches.
                </p>
              </>
            ) : <Loader2 size={16} className="animate-spin" color="var(--primary)" />}
          </div>
        </Reveal>

        {/* voice */}
        <Reveal delay={60}>
          <div className="panel glowline frame pad">
            <span className="frame-b" />
            <div className="hud-label bright" style={{ marginBottom: 14, display: 'flex', alignItems: 'center', gap: 8 }}>
              {voice?.muted ? <VolumeX size={13} /> : <Volume2 size={13} />} VOICE SYSTEMS
            </div>
            {voice ? (
              <>
                <div className="data-row"><span className="k">Engine</span><span className="v">{voice.enabled ? 'ENABLED' : 'DISABLED'}</span></div>
                <div className="data-row"><span className="k">Listening</span><span className="v">{voice.listening ? 'YES' : 'NO'}</span></div>
                <div className="data-row"><span className="k">Speaking</span><span className="v">{voice.speaking ? 'YES' : 'NO'}</span></div>
                <div className="data-row"><span className="k">Muted</span><span className="v" style={{ color: voice.muted ? 'var(--red)' : 'var(--teal)' }}>{voice.muted ? 'YES' : 'NO'}</span></div>
                <button className={`btn ${voice.muted ? 'primary' : 'danger'}`} style={{ width: '100%', marginTop: 14 }} onClick={toggleMute}>
                  {voice.muted ? <><Volume2 size={14} /> Unmute JARVIS</> : <><VolumeX size={14} /> Mute JARVIS</>}
                </button>
              </>
            ) : <Loader2 size={16} className="animate-spin" color="var(--primary)" />}
          </div>
        </Reveal>

        {/* biometric */}
        <Reveal delay={120}>
          <div className="panel glowline frame pad">
            <span className="frame-b" />
            <div className="hud-label bright" style={{ marginBottom: 14, display: 'flex', alignItems: 'center', gap: 8 }}>
              <ScanFace size={13} /> BIOMETRIC GATE
            </div>
            {face ? (
              <>
                <div className="data-row"><span className="k">Operator</span><span className="v">{face.user || '—'}</span></div>
                <div className="data-row">
                  <span className="k">Face signature</span>
                  <span className="v" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    {face.enrolled
                      ? <><CheckCircle2 size={13} color="var(--teal)" /> ENROLLED</>
                      : <><XCircle size={13} color="var(--amber)" /> NOT ENROLLED</>}
                  </span>
                </div>
                <a className="btn ghost" style={{ width: '100%', marginTop: 14 }}
                  href={`${API_BASE}/hud/idscan.html`} target="_blank" rel="noreferrer">
                  <ScanFace size={14} /> {face.enrolled ? 'Re-enroll face' : 'Enroll face'} <ExternalLink size={12} />
                </a>
              </>
            ) : <Loader2 size={16} className="animate-spin" color="var(--primary)" />}
          </div>
        </Reveal>

        {/* telemetry */}
        <Reveal delay={180}>
          <div className="panel glowline frame pad">
            <span className="frame-b" />
            <div className="hud-label bright" style={{ marginBottom: 14 }}>MACHINE TELEMETRY</div>
            {stats ? (
              <>
                <div className="data-row"><span className="k">CPU</span><span className="v">{Math.round(stats.cpu)}%</span></div>
                <div className="meter" style={{ marginBottom: 6 }}><i style={{ width: `${stats.cpu}%` }} /></div>
                <div className="data-row"><span className="k">Memory</span><span className="v">{stats.mem_used_gb.toFixed(1)} / {stats.mem_total_gb.toFixed(1)} GB</span></div>
                <div className="meter" style={{ marginBottom: 6 }}><i style={{ width: `${stats.mem_percent}%`, background: 'linear-gradient(90deg, var(--teal), var(--primary))' }} /></div>
                <div className="data-row"><span className="k">Disk</span><span className="v">{Math.round(stats.disk_percent)}%</span></div>
                <div className="meter" style={{ marginBottom: 6 }}>
                  <i style={{ width: `${stats.disk_percent}%`, background: stats.disk_percent > 90 ? 'linear-gradient(90deg, var(--red), var(--amber))' : undefined }} />
                </div>
                {stats.disk_percent > 90 && (
                  <p style={{ fontSize: 12, color: 'var(--amber)', marginTop: 6 }}>
                    Disk critically full — renders may fail. Consider clearing caches.
                  </p>
                )}
              </>
            ) : <Loader2 size={16} className="animate-spin" color="var(--primary)" />}
          </div>
        </Reveal>
      </div>
    </div>
  );
};

export default SystemPage;
