import { useState, useEffect, useRef } from 'react';
import { BrainCircuit, Zap, Activity, Waves } from 'lucide-react';
import PageHeader from '../components/PageHeader';
import Reveal from '../components/Reveal';
import Orb from '../components/Orb';

/* Neural-interface visualization: animated EEG-style waveform on canvas. */
const Mind = () => {
  const [active, setActive] = useState(false);
  const [load, setLoad] = useState(0);
  const canvasRef = useRef(null);
  const rafRef = useRef(null);

  useEffect(() => {
    if (!active) {
      setLoad(0);
      if (rafRef.current) cancelAnimationFrame(rafRef.current);
      const c = canvasRef.current;
      if (c) c.getContext('2d').clearRect(0, 0, c.width, c.height);
      return;
    }
    const id = setInterval(() => {
      setLoad(l => Math.min(96, l + Math.random() * 18));
    }, 500);

    const canvas = canvasRef.current;
    const ctx = canvas.getContext('2d');
    let t = 0;
    const draw = () => {
      t += 0.035;
      const { width: w, height: h } = canvas;
      ctx.clearRect(0, 0, w, h);
      const bands = [
        { amp: 16, f: 1.6, color: 'rgba(53,214,255,0.9)', off: 0 },
        { amp: 9, f: 3.1, color: 'rgba(0,255,200,0.55)', off: 2 },
        { amp: 22, f: 0.8, color: 'rgba(139,124,255,0.45)', off: 4 },
      ];
      for (const b of bands) {
        ctx.beginPath();
        for (let x = 0; x < w; x += 2) {
          const y = h / 2
            + Math.sin(x * 0.02 * b.f + t * 2 + b.off) * b.amp
            + Math.sin(x * 0.05 + t * 3.3 + b.off) * b.amp * 0.35;
          x === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
        }
        ctx.strokeStyle = b.color;
        ctx.lineWidth = 1.4;
        ctx.shadowColor = b.color;
        ctx.shadowBlur = 6;
        ctx.stroke();
      }
      rafRef.current = requestAnimationFrame(draw);
    };
    draw();
    return () => {
      clearInterval(id);
      if (rafRef.current) cancelAnimationFrame(rafRef.current);
    };
  }, [active]);

  return (
    <div className="page-enter">
      <PageHeader
        icon={BrainCircuit}
        title="Mind Control"
        sub="Neural interface simulation — cognitive stream monitoring."
      >
        <span className={`chip ${active ? 'on' : ''}`}>
          <span className={`dot ${active ? 'on' : ''}`} /> {active ? 'LINK ESTABLISHED' : 'LINK SEVERED'}
        </span>
      </PageHeader>

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 2fr) minmax(260px, 1fr)', gap: 18 }}>
        <Reveal>
          <div className="cam-stage frame" style={{ minHeight: 430, flexDirection: 'column', gap: 26, borderColor: active ? 'rgba(139,124,255,0.4)' : undefined }}>
            <span className="frame-b" />
            {active ? (
              <>
                <Orb size={190} />
                <canvas ref={canvasRef} width={760} height={130} style={{ width: '92%', height: 110 }} />
                <div className="hud-label" style={{ color: 'var(--violet)', letterSpacing: '0.4em' }}>
                  PROCESSING COGNITIVE STREAMS
                </div>
              </>
            ) : (
              <div style={{ textAlign: 'center', padding: 30 }}>
                <BrainCircuit size={52} style={{ color: 'var(--text-faint)', marginBottom: 16 }} />
                <p className="hud-label" style={{ marginBottom: 18 }}>NEURAL LINK OFFLINE</p>
                <button className="btn primary" onClick={() => setActive(true)}>
                  <Zap size={15} /> Establish Connection
                </button>
              </div>
            )}
          </div>
        </Reveal>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
          <Reveal delay={80}>
            <div className="panel frame pad">
              <span className="frame-b" />
              <div className="hud-label bright" style={{ marginBottom: 14, display: 'flex', gap: 8, alignItems: 'center' }}>
                <Activity size={13} /> COGNITIVE LOAD
              </div>
              <div className="meter"><i style={{ width: `${load}%`, background: 'linear-gradient(90deg, var(--violet), var(--primary))' }} /></div>
              <div className="mono" style={{ marginTop: 8, fontSize: 12, color: 'var(--text-dim)', textAlign: 'right' }}>{Math.round(load)}%</div>
              <div className="data-row" style={{ marginTop: 8 }}><span className="k">Alpha band</span><span className="v">{active ? '8–12 Hz' : '—'}</span></div>
              <div className="data-row"><span className="k">Beta band</span><span className="v">{active ? '13–30 Hz' : '—'}</span></div>
              <div className="data-row"><span className="k">Signal</span><span className="v">{active ? 'NOMINAL' : 'NONE'}</span></div>
            </div>
          </Reveal>

          <Reveal delay={140}>
            <div className="panel frame pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <span className="frame-b" />
              <div className="hud-label bright" style={{ marginBottom: 4, display: 'flex', gap: 8, alignItems: 'center' }}>
                <Waves size={13} /> CONTROLS
              </div>
              <button className={`btn ${active ? 'danger' : ''}`} onClick={() => setActive(!active)}>
                <Zap size={14} /> {active ? 'Sever Link' : 'Initialize Link'}
              </button>
            </div>
          </Reveal>
        </div>
      </div>
    </div>
  );
};

export default Mind;
