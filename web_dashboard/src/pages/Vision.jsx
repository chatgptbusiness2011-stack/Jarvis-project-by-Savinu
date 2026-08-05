/* eslint-disable react-hooks/exhaustive-deps */
import { useState, useEffect, useRef } from 'react';
import { Camera, Power, Crosshair, Radio } from 'lucide-react';
import { HandLandmarker, FilesetResolver } from '@mediapipe/tasks-vision';
import PageHeader from '../components/PageHeader';
import Reveal from '../components/Reveal';
import { API_BASE, WS_BASE } from '../config';

const GESTURES = [
  ['FIST', 'Grab & drag the window under the cursor'],
  ['OPEN PALM', 'Drop the grabbed window'],
  ['INDEX PINCH', 'Left click'],
  ['PINKY PINCH', 'Right click'],
  ['TWO FINGERS', 'Scroll up / down'],
  ['POINT', 'Precision cursor move'],
];

const Vision = () => {
  const [isActive, setIsActive] = useState(false);
  const [fps, setFps] = useState(0);
  const [gesture, setGesture] = useState('—');
  const [modelReady, setModelReady] = useState(false);

  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const wsRef = useRef(null);
  const landmarkerRef = useRef(null);
  const rafRef = useRef(null);
  const activeRef = useRef(false);
  const cursorRef = useRef({ x: null, y: null, lastScrollY: null });
  const fpsRef = useRef({ t: performance.now(), n: 0 });

  useEffect(() => {
    wsRef.current = new WebSocket(`${WS_BASE}/ws/cursor`);
    (async () => {
      try {
        const vision = await FilesetResolver.forVisionTasks(
          'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@latest/wasm'
        );
        // Prefer the model served by the local backend; fall back to Google CDN.
        let modelAssetPath = `${API_BASE}/models/hand_landmarker.task`;
        try {
          const head = await fetch(modelAssetPath, { method: 'HEAD' });
          if (!head.ok) throw new Error('local model missing');
        } catch {
          modelAssetPath =
            'https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task';
        }
        landmarkerRef.current = await HandLandmarker.createFromOptions(vision, {
          baseOptions: { modelAssetPath, delegate: 'GPU' },
          runningMode: 'VIDEO',
          numHands: 1,
        });
        setModelReady(true);
      } catch (err) {
        console.error('MediaPipe init failed:', err);
      }
    })();
    return () => {
      activeRef.current = false;
      if (wsRef.current) wsRef.current.close();
      if (rafRef.current) cancelAnimationFrame(rafRef.current);
    };
  }, []);

  const detectGesture = (lm) => {
    const d = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
    const up = [
      lm[4].y < lm[3].y, lm[8].y < lm[5].y, lm[12].y < lm[9].y,
      lm[16].y < lm[13].y, lm[20].y < lm[17].y,
    ];
    if (!up[1] && !up[2] && !up[3] && !up[4]) return 'GRAB';
    if (d(lm[4], lm[8]) < 0.07) return 'INDEX_PINCH';
    if (d(lm[4], lm[20]) < 0.07) return 'PINKY_PINCH';
    if (up[1] && up[2] && !up[3] && !up[4]) return 'SCROLL';
    if (up[1] && !up[2] && !up[3] && !up[4] && !up[0]) return 'POINT';
    if (up[1] && up[2] && up[3] && up[4]) return up[0] ? 'DROP' : 'WAVE';
    return null;
  };

  const loop = () => {
    if (!activeRef.current) return;
    const video = videoRef.current;
    const canvas = canvasRef.current;
    const lmk = landmarkerRef.current;
    if (!video || !canvas || !lmk || video.videoWidth === 0) {
      rafRef.current = requestAnimationFrame(loop);
      return;
    }

    const now = performance.now();
    fpsRef.current.n++;
    if (now - fpsRef.current.t >= 1000) {
      setFps(fpsRef.current.n);
      fpsRef.current = { t: now, n: 0 };
    }

    const ctx = canvas.getContext('2d');
    ctx.save();
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.translate(canvas.width, 0);
    ctx.scale(-1, 1);
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    ctx.restore();

    let results;
    try {
      results = lmk.detectForVideo(video, now);
    } catch {
      rafRef.current = requestAnimationFrame(loop);
      return;
    }

    if (results?.landmarks?.length) {
      const lm = results.landmarks[0];

      // draw mirrored landmarks + connective glow
      ctx.save();
      ctx.translate(canvas.width, 0);
      ctx.scale(-1, 1);
      for (const p of lm) {
        ctx.beginPath();
        ctx.arc(p.x * canvas.width, p.y * canvas.height, 3.4, 0, Math.PI * 2);
        ctx.fillStyle = '#35d6ff';
        ctx.shadowColor = '#35d6ff';
        ctx.shadowBlur = 8;
        ctx.fill();
      }
      ctx.restore();

      const g = detectGesture(lm);
      setGesture(g || 'TRACKING');

      const avgX = lm.reduce((s, p) => s + p.x, 0) / lm.length;
      const avgY = lm.reduce((s, p) => s + p.y, 0) / lm.length;
      const cx = (1 - avgX) * window.screen.width * 1.5 - window.screen.width * 0.25;
      const cy = avgY * window.screen.height * 1.5 - window.screen.height * 0.25;

      const a = 0.4;
      const cur = cursorRef.current;
      cur.x = cur.x === null ? cx : cur.x * (1 - a) + cx * a;
      cur.y = cur.y === null ? cy : cur.y * (1 - a) + cy * a;

      let scrollAmt = 0;
      if (g === 'SCROLL') {
        const y = lm[8].y;
        if (cur.lastScrollY !== null && Math.abs(cur.lastScrollY - y) > 0.01) {
          scrollAmt = Math.round((cur.lastScrollY - y) * 1500);
          cur.lastScrollY = y;
        } else if (cur.lastScrollY === null) cur.lastScrollY = y;
      } else cur.lastScrollY = null;

      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({
          x: Math.round(cur.x), y: Math.round(cur.y), gesture: g, scroll_amt: scrollAmt,
        }));
      }
    } else {
      setGesture('—');
    }

    rafRef.current = requestAnimationFrame(loop);
  };

  const start = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480 } });
      videoRef.current.srcObject = stream;
      await videoRef.current.play();
      setIsActive(true);
      activeRef.current = true;
      rafRef.current = requestAnimationFrame(loop);
    } catch (err) {
      console.error('Camera error:', err);
      alert('Allow camera access to use Hand Control.');
    }
  };

  const stop = () => {
    activeRef.current = false;
    if (videoRef.current?.srcObject) {
      videoRef.current.srcObject.getTracks().forEach(t => t.stop());
      videoRef.current.srcObject = null;
    }
    setIsActive(false);
    setGesture('—');
    if (rafRef.current) cancelAnimationFrame(rafRef.current);
  };

  return (
    <div className="page-enter">
      <PageHeader
        icon={Camera}
        title="Hand Control"
        sub="MediaPipe hand tracking mapped onto your real OS cursor."
      >
        <span className={`chip ${isActive ? 'on' : ''}`}>
          <span className={`dot ${isActive ? 'on' : ''}`} /> {isActive ? 'TRACKING' : 'STANDBY'}
        </span>
      </PageHeader>

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 2fr) minmax(260px, 1fr)', gap: 18 }}>
        <Reveal>
          <div className="cam-stage frame" style={{ aspectRatio: '4 / 3' }}>
            <span className="frame-b" />
            <video ref={videoRef} style={{ display: 'none' }} playsInline muted />
            <canvas ref={canvasRef} width={640} height={480} style={{ display: isActive ? 'block' : 'none' }} />
            {isActive && <div className="cam-scanline" />}
            {isActive && (
              <div style={{ position: 'absolute', top: 14, left: 16, display: 'flex', gap: 10 }}>
                <span className="chip on"><span className="dot on" /> LIVE</span>
                <span className="chip">{fps} FPS</span>
                <span className="chip warn">{gesture}</span>
              </div>
            )}
            {!isActive && (
              <div style={{ textAlign: 'center', padding: 30 }}>
                <div style={{
                  width: 96, height: 96, margin: '0 auto 18px', borderRadius: '50%',
                  border: '1.5px dashed var(--line-strong)', display: 'flex',
                  alignItems: 'center', justifyContent: 'center', color: 'var(--text-faint)',
                  animation: 'spin 22s linear infinite',
                }}>
                  <Crosshair size={34} style={{ animation: 'spin-rev 22s linear infinite' }} />
                </div>
                <p className="hud-label" style={{ marginBottom: 18 }}>VISUAL CORTEX OFFLINE</p>
                <button className="btn primary" onClick={start} disabled={!modelReady}>
                  <Power size={15} /> {modelReady ? 'Initialize Visual Cortex' : 'Loading model…'}
                </button>
              </div>
            )}
          </div>
        </Reveal>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
          <Reveal delay={80}>
            <div className="panel frame pad">
              <span className="frame-b" />
              <div className="hud-label bright" style={{ marginBottom: 10 }}>GESTURE PROTOCOLS</div>
              {GESTURES.map(([g, desc]) => (
                <div className="gesture-row" key={g}>
                  <span className="g">{g}</span>
                  <span style={{ color: 'var(--text-dim)', fontSize: 12.5 }}>{desc}</span>
                </div>
              ))}
            </div>
          </Reveal>

          <Reveal delay={140}>
            <div className="panel frame pad">
              <span className="frame-b" />
              <div className="hud-label bright" style={{ marginBottom: 10 }}>DIAGNOSTICS</div>
              <div className="data-row"><span className="k">Model</span><span className="v">{modelReady ? 'LOADED' : 'LOADING'}</span></div>
              <div className="data-row"><span className="k">Uplink</span><span className="v">/ws/cursor</span></div>
              <div className="data-row"><span className="k">Frame rate</span><span className="v">{fps} fps</span></div>
              <div className="data-row"><span className="k">Gesture</span><span className="v">{gesture}</span></div>
              <button className={`btn ${isActive ? 'danger' : ''}`} style={{ width: '100%', marginTop: 14 }} onClick={isActive ? stop : start} disabled={!modelReady}>
                <Radio size={15} /> {isActive ? 'Deactivate' : 'Activate'}
              </button>
            </div>
          </Reveal>
        </div>
      </div>
    </div>
  );
};

export default Vision;
