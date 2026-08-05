import { useState, useEffect, useRef, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  MessageSquare, Send, Sparkles, Loader2, Image as ImageIcon, Video, Music,
  ShieldQuestion, CircleCheck, CircleX, Film,
} from 'lucide-react';
import PageHeader from '../components/PageHeader';
import { API_BASE, WS_BASE } from '../config';

const cleanStep = (s) => s.replace(/^[\s»>-]+/, '').replace(/\s+/g, ' ').trim();

/* Pages the backend can ask the HUD to open (type: "open_page"). */
const OPEN_PAGE_ROUTES = {
  maps: '/app/maps',
  music: '/app/music',
  business: '/app/business',
  camera: '/app/aircam',
  code: '/app/code',
  viewer3d: '/app/forge',
  xray: '/app/xray',
  reminders: '/app/reminders',
};

const Chat = () => {
  const navigate = useNavigate();
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [status, setStatus] = useState('LINKING…');
  const [isTyping, setIsTyping] = useState(false);
  const [thinkSteps, setThinkSteps] = useState([]);
  const [confirm, setConfirm] = useState(null);   // {id, content}
  const [choice, setChoice] = useState(null);     // {id, content, options}
  const [pipeline, setPipeline] = useState(null); // {kind, percent, label, engine}
  const ws = useRef(null);
  const endRef = useRef(null);
  const inputRef = useRef(null);

  const castSend = useCallback((data) => {
    if (window.__jarvisCastSend) window.__jarvisCastSend(data);
  }, []);

  useEffect(() => {
    let closed = false;
    const connect = () => {
      ws.current = new WebSocket(`${WS_BASE}/ws/chat`);
      ws.current.onopen = () => setStatus('LINK ACTIVE');
      ws.current.onmessage = (event) => {
        const data = JSON.parse(event.data);
        switch (data.type) {
          case 'jarvis':
            setMessages(prev => [...prev, { role: 'jarvis', text: data.content }]);
            setIsTyping(false);
            setThinkSteps([]);
            setStatus('LINK ACTIVE');
            castSend({ type: 'chat_message', role: 'jarvis', content: data.content });
            break;
          case 'status':
            setStatus(String(data.content || '').toUpperCase());
            castSend({ type: 'status', content: data.content });
            break;
          case 'think':
            setThinkSteps(prev => [...prev, data.content]);
            castSend({ type: 'think', content: data.content });
            break;
          case 'image':
            setMessages(prev => [...prev, { role: 'jarvis', image: data.content }]);
            castSend({ type: 'image', content: data.content });
            break;
          case 'confirm':
            setConfirm({ id: data.id, content: data.content });
            break;
          case 'choice':
            setChoice({ id: data.id, content: data.content, options: data.options || [] });
            break;
          case 'choice_close':
            setChoice(c => (c && c.id === data.id ? null : c));
            break;
          case 'video_progress':
            setPipeline({ kind: 'video', percent: data.percent, label: data.label, engine: data.engine });
            if (data.percent >= 100) setTimeout(() => setPipeline(p => (p?.kind === 'video' ? null : p)), 1600);
            break;
          case 'music_progress':
            setPipeline({ kind: 'music', percent: data.percent, label: data.label, engine: data.engine });
            if (data.percent >= 100) setTimeout(() => setPipeline(p => (p?.kind === 'music' ? null : p)), 1600);
            break;
          case 'video_ready':
            setPipeline(null);
            setMessages(prev => [...prev, { role: 'jarvis', video: data.url, title: data.title }]);
            break;
          case 'music_ready':
            setPipeline(null);
            setMessages(prev => [...prev, { role: 'jarvis', audio: data.url, title: data.title, engine: data.engine }]);
            break;
          case 'open_page': {
            const route = OPEN_PAGE_ROUTES[data.content];
            if (route) navigate(route);
            break;
          }
          default:
            break;
        }
      };
      ws.current.onclose = () => {
        if (closed) return;
        setStatus('LINK DOWN — RETRYING');
        setTimeout(connect, 3000);
      };
    };
    connect();
    return () => { closed = true; if (ws.current) ws.current.close(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, thinkSteps, isTyping]);

  const send = () => {
    if (!input.trim() || !ws.current || ws.current.readyState !== WebSocket.OPEN) return;
    const text = input;
    setInput('');
    setMessages(prev => [...prev, { role: 'user', text }]);
    setIsTyping(true);
    setThinkSteps([]);
    ws.current.send(JSON.stringify({ type: 'user', content: text, is_screen_share: false }));
    castSend({ type: 'chat_message', role: 'user', content: text });
  };

  const answerConfirm = (approved) => {
    if (ws.current?.readyState === WebSocket.OPEN && confirm) {
      ws.current.send(JSON.stringify({ type: 'confirm_response', id: confirm.id, approved }));
    }
    setConfirm(null);
  };

  const answerChoice = (value) => {
    if (ws.current?.readyState === WebSocket.OPEN && choice) {
      ws.current.send(JSON.stringify({ type: 'choice_response', id: choice.id, value }));
    }
    setChoice(null);
  };

  const onKey = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  };

  const linkDown = status.includes('DOWN') || status.includes('LINKING');

  return (
    <div className="chat-wrap page-enter">
      <PageHeader
        icon={MessageSquare}
        title="Neural Link"
        sub="Direct channel to the JARVIS orchestrator — every skill, one conversation."
      >
        <span className={`chip ${linkDown ? 'err' : 'on'}`}>
          <span className={`dot ${linkDown ? 'err' : 'on'}`} /> {status}
        </span>
      </PageHeader>

      {pipeline && (
        <div className="pipeline-strip">
          {pipeline.kind === 'video' ? <Video size={15} color="var(--primary)" /> : <Music size={15} color="var(--primary)" />}
          <span className="hud-label bright">{pipeline.kind === 'video' ? 'RENDERING VIDEO' : 'COMPOSING TRACK'}</span>
          <div className="meter" style={{ flex: 1 }}><i style={{ width: `${pipeline.percent}%` }} /></div>
          <span className="mono" style={{ fontSize: 11.5, color: 'var(--text-dim)', minWidth: 130, textAlign: 'right' }}>
            {pipeline.percent}% {pipeline.label ? `· ${pipeline.label}` : ''}{pipeline.engine ? ` · ${pipeline.engine}` : ''}
          </span>
        </div>
      )}

      <div className="chat-scroll">
        {messages.length === 0 && !isTyping && (
          <div style={{ margin: 'auto', textAlign: 'center', color: 'var(--text-faint)', maxWidth: 420 }}>
            <Sparkles size={30} style={{ marginBottom: 12, color: 'var(--primary)', opacity: 0.7 }} />
            <p className="hud-label" style={{ marginBottom: 8 }}>CHANNEL OPEN</p>
            <p style={{ fontSize: 13.5 }}>
              Ask anything. Generate an image, build a video, control the machine, run a skill —
              the orchestrator hears you.
            </p>
          </div>
        )}

        {messages.map((msg, idx) => (
          <div key={idx} className={`msg ${msg.role}`}>
            <span className="who">{msg.role === 'user' ? 'OPERATOR' : 'JARVIS'}</span>
            {msg.text && <div className="bubble">{msg.text}</div>}
            {msg.image && <img className="gen" src={`data:image/png;base64,${msg.image}`} alt="Generated by JARVIS" />}
            {msg.video && (
              <div className="media-card">
                <video src={`${API_BASE}${msg.video}`} controls preload="metadata" />
                <div className="cap"><span><Film size={12} style={{ marginRight: 6, verticalAlign: -2 }} />{msg.title}</span></div>
              </div>
            )}
            {msg.audio && (
              <div className="media-card" style={{ padding: '14px 14px 10px' }}>
                <div className="cap" style={{ padding: '0 0 8px' }}>
                  <span><Music size={12} style={{ marginRight: 6, verticalAlign: -2 }} />{msg.title}</span>
                  {msg.engine && <span style={{ color: 'var(--text-faint)' }}>{msg.engine}</span>}
                </div>
                <audio src={`${API_BASE}${msg.audio}`} controls style={{ width: '100%' }} />
              </div>
            )}
          </div>
        ))}

        {(isTyping || thinkSteps.length > 0) && (
          <div className="think-card">
            <div className="think-head">
              <span className="hud-label bright" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <Sparkles size={13} /> ACTIVE TASK
              </span>
              <span className="hud-label" style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
                <Loader2 size={12} className="animate-spin" /> WORKING
              </span>
            </div>
            <div className="think-rows">
              {thinkSteps.length === 0 && (
                <div className="think-row now"><span className="n">›</span><span>Reading your request…</span></div>
              )}
              {thinkSteps.map((step, i) => {
                const label = cleanStep(step);
                if (!label) return null;
                const isNow = i === thinkSteps.length - 1;
                return (
                  <div className={`think-row ${isNow ? 'now' : ''}`} key={`${i}-${label.slice(0, 24)}`}>
                    <span className="n">{isNow ? '›' : i + 1}</span>
                    <span>{label}</span>
                  </div>
                );
              })}
            </div>
          </div>
        )}
        <div ref={endRef} />
      </div>

      <div className="composer frame">
        <span className="frame-b" />
        <textarea
          ref={inputRef}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={onKey}
          placeholder="Transmit a command to JARVIS…"
          rows={2}
        />
        <div className="row">
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button className="quick-chip" onClick={() => setInput('Create an image of ')}>
              <ImageIcon size={13} /> Image
            </button>
            <button className="quick-chip" onClick={() => setInput('Create a video about ')}>
              <Video size={13} /> Video
            </button>
            <button className="quick-chip" onClick={() => setInput('Generate music: ')}>
              <Music size={13} /> Music
            </button>
          </div>
          <button className="btn primary sm" onClick={send} disabled={!input.trim()} style={{ padding: '9px 22px' }}>
            Transmit <Send size={13} />
          </button>
        </div>
      </div>

      {/* permission gate */}
      {confirm && (
        <div className="modal-backdrop">
          <div className="modal frame">
            <span className="frame-b" />
            <div style={{ display: 'flex', gap: 14, alignItems: 'flex-start' }}>
              <div className="glyph" style={{ width: 42, height: 42, flexShrink: 0 }}>
                <ShieldQuestion size={20} />
              </div>
              <div>
                <div className="hud-label bright" style={{ marginBottom: 8 }}>AUTHORIZATION REQUIRED</div>
                <p style={{ fontSize: 14.5, lineHeight: 1.6 }}>{confirm.content}</p>
              </div>
            </div>
            <div style={{ display: 'flex', gap: 10, marginTop: 22, justifyContent: 'flex-end' }}>
              <button className="btn ghost" onClick={() => answerConfirm(false)}><CircleX size={15} /> Deny</button>
              <button className="btn primary" onClick={() => answerConfirm(true)}><CircleCheck size={15} /> Approve</button>
            </div>
          </div>
        </div>
      )}

      {/* choice gate (e.g. video engine picker) */}
      {choice && (
        <div className="modal-backdrop">
          <div className="modal frame" style={{ width: 'min(560px, 94vw)' }}>
            <span className="frame-b" />
            <div className="hud-label bright" style={{ marginBottom: 8 }}>SELECT PROTOCOL</div>
            <p style={{ fontSize: 14.5, marginBottom: 18 }}>{choice.content}</p>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {choice.options.map((opt) => (
                <button
                  key={opt.value}
                  className="panel sweep-hover"
                  onClick={() => answerChoice(opt.value)}
                  style={{ padding: '14px 16px', textAlign: 'left', cursor: 'pointer', color: 'var(--text)', width: '100%', background: 'rgba(53,214,255,0.04)' }}
                >
                  <div style={{ fontWeight: 600, fontSize: 14.5 }}>{opt.label}</div>
                  {opt.desc && <div style={{ fontSize: 12.5, color: 'var(--text-dim)', marginTop: 4 }}>{opt.desc}</div>}
                </button>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default Chat;
