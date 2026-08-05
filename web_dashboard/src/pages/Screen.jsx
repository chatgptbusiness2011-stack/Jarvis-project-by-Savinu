import { useState, useRef, useEffect } from 'react';
import { MonitorPlay, Scan, Maximize, Square, MessageSquare } from 'lucide-react';
import { Link } from 'react-router-dom';
import PageHeader from '../components/PageHeader';
import Reveal from '../components/Reveal';

const Screen = () => {
  const [sharing, setSharing] = useState(false);
  const videoRef = useRef(null);

  useEffect(() => () => {
    if (videoRef.current?.srcObject) {
      videoRef.current.srcObject.getTracks().forEach(t => t.stop());
    }
  }, []);

  const start = async () => {
    try {
      const stream = await navigator.mediaDevices.getDisplayMedia({ video: true });
      videoRef.current.srcObject = stream;
      videoRef.current.play();
      setSharing(true);
      stream.getVideoTracks()[0].onended = () => setSharing(false);
    } catch (err) {
      console.error('Screen share error:', err);
    }
  };

  const stop = () => {
    if (videoRef.current?.srcObject) {
      videoRef.current.srcObject.getTracks().forEach(t => t.stop());
      videoRef.current.srcObject = null;
    }
    setSharing(false);
  };

  return (
    <div className="page-enter">
      <PageHeader
        icon={MonitorPlay}
        title="Screen Intelligence"
        sub="Give JARVIS visual context of anything on your screen."
      >
        <span className={`chip ${sharing ? 'warn' : ''}`}>
          <span className={`dot ${sharing ? 'warn' : ''}`} /> {sharing ? 'FEED ACTIVE' : 'NO FEED'}
        </span>
      </PageHeader>

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 2.2fr) minmax(250px, 1fr)', gap: 18 }}>
        <Reveal>
          <div className="cam-stage frame" style={{ minHeight: 420, borderColor: sharing ? 'rgba(255,181,71,0.5)' : undefined }}>
            <span className="frame-b" />
            <video ref={videoRef} autoPlay playsInline muted
              style={{ width: '100%', height: '100%', objectFit: 'contain', display: sharing ? 'block' : 'none' }} />
            {sharing && <div className="cam-scanline" style={{ background: 'linear-gradient(90deg, transparent, var(--amber), transparent)', boxShadow: '0 0 16px rgba(255,181,71,0.6)' }} />}
            {!sharing && (
              <div style={{ textAlign: 'center', padding: 30 }}>
                <MonitorPlay size={52} style={{ color: 'var(--text-faint)', marginBottom: 16 }} />
                <p className="hud-label" style={{ marginBottom: 18 }}>AWAITING SCREEN SOURCE</p>
                <button className="btn primary" onClick={start}>
                  <Scan size={15} /> Activate Screen Intelligence
                </button>
              </div>
            )}
          </div>
        </Reveal>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
          <Reveal delay={80}>
            <div className="panel frame pad">
              <span className="frame-b" />
              <div className="hud-label bright" style={{ marginBottom: 12 }}>VISUAL ANALYSIS</div>
              {sharing ? (
                <div className="mono" style={{ fontSize: 12.5, display: 'flex', flexDirection: 'column', gap: 8 }}>
                  <span style={{ color: 'var(--green)' }}>&gt; Stream capture active</span>
                  <span style={{ color: 'var(--green)' }}>&gt; OCR engine ready</span>
                  <span style={{ color: 'var(--green)' }}>&gt; UI element detection ready</span>
                  <p style={{ color: 'var(--text-dim)', fontFamily: 'var(--font-body)', fontSize: 13, marginTop: 8 }}>
                    Ask about what's on screen from the <Link to="/app/chat">Neural Link</Link> — JARVIS now has eyes.
                  </p>
                </div>
              ) : (
                <p style={{ color: 'var(--text-faint)', fontSize: 13 }}>
                  Start sharing to enable real-time visual analysis of your screen.
                </p>
              )}
            </div>
          </Reveal>

          <Reveal delay={140}>
            <div className="panel frame pad" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <span className="frame-b" />
              <div className="hud-label bright" style={{ marginBottom: 4 }}>CONTROLS</div>
              <button className={`btn ${sharing ? 'danger' : ''}`} onClick={sharing ? stop : start}>
                {sharing ? <><Square size={14} /> Stop feed</> : <><Scan size={14} /> Activate</>}
              </button>
              <button className="btn ghost" disabled={!sharing} onClick={() => videoRef.current?.requestFullscreen()}>
                <Maximize size={14} /> Fullscreen
              </button>
              <Link to="/app/chat" className="btn ghost">
                <MessageSquare size={14} /> Open Neural Link
              </Link>
            </div>
          </Reveal>
        </div>
      </div>
    </div>
  );
};

export default Screen;
