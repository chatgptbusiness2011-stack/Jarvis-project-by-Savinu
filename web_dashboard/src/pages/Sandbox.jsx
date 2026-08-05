/* eslint-disable react-hooks/exhaustive-deps */
import { useState, useEffect, useRef } from 'react';
import {
  Boxes, Folder, FolderOpen, FileCode, RotateCw, Save, RefreshCw, Send,
  Loader2, Lock, Globe, Terminal as TerminalIcon, MessageSquare, AlertCircle, Cpu,
} from 'lucide-react';
import PageHeader from '../components/PageHeader';
import { API_BASE, WS_BASE } from '../config';

/* E2B cloud-container developer studio: files · editor · preview · AI builder · terminal. */
const Sandbox = () => {
  const [apiKey, setApiKey] = useState(localStorage.getItem('e2b_api_key') || '');
  const [sandboxId, setSandboxId] = useState(localStorage.getItem('e2b_sandbox_id') || '');
  const [initialized, setInitialized] = useState(false);
  const [loading, setLoading] = useState(false);
  const [connError, setConnError] = useState('');

  const [files, setFiles] = useState([]);
  const [expanded, setExpanded] = useState({});
  const [activeFile, setActiveFile] = useState(null);
  const [fileContent, setFileContent] = useState('');
  const [fileOriginal, setFileOriginal] = useState('');
  const [savingFile, setSavingFile] = useState(false);

  const [tab, setTab] = useState('editor');
  const [previewPort, setPreviewPort] = useState('3000');
  const [previewUrl, setPreviewUrl] = useState('');
  const [previewLoading, setPreviewLoading] = useState(false);

  const [chat, setChat] = useState([
    { role: 'assistant', text: 'Sandbox Developer Studio online. Describe the app you want and I will draft a build plan.' },
  ]);
  const [chatInput, setChatInput] = useState('');
  const [thinking, setThinking] = useState(false);
  const [needsConfirm, setNeedsConfirm] = useState(false);
  const [buildStatus, setBuildStatus] = useState('Idle');

  const [termHistory, setTermHistory] = useState([{ type: 'system', text: 'Interactive sandbox terminal ready.' }]);
  const [termInput, setTermInput] = useState('');

  const chatWs = useRef(null);
  const termWs = useRef(null);
  const chatEnd = useRef(null);
  const termEnd = useRef(null);

  useEffect(() => {
    fetch(`${API_BASE}/api/sandbox/status`).then(r => r.json()).then(d => {
      if (d.active) {
        setSandboxId(d.sandbox_id);
        setInitialized(true);
        fetchFiles();
      }
    }).catch(() => {});
  }, []);

  useEffect(() => { chatEnd.current?.scrollIntoView({ behavior: 'smooth' }); }, [chat]);
  useEffect(() => { termEnd.current?.scrollIntoView({ behavior: 'smooth' }); }, [termHistory]);

  useEffect(() => {
    if (!initialized) return;
    let closed = false;

    const connectChat = () => {
      chatWs.current = new WebSocket(`${WS_BASE}/ws/sandbox/chat`);
      chatWs.current.onmessage = (event) => {
        const data = JSON.parse(event.data);
        if (data.type === 'message') {
          setChat(prev => [...prev, { role: 'assistant', text: data.content }]);
          setThinking(false);
          if (/confirm|approve/i.test(data.content)) setNeedsConfirm(true);
        } else if (data.type === 'status') setBuildStatus(data.content);
        else if (data.type === 'terminal_output') setTermHistory(prev => [...prev, { type: 'output', text: data.content }]);
        else if (data.type === 'file_written') fetchFiles();
        else if (data.type === 'build_finished') {
          setThinking(false);
          setNeedsConfirm(false);
          setBuildStatus('Finished');
          setChat(prev => [...prev, { role: 'assistant', text: `Build complete.\n\n${data.summary || ''}` }]);
          fetchFiles();
          loadPreview();
        } else if (data.type === 'error') {
          setThinking(false);
          setBuildStatus('Error');
          setChat(prev => [...prev, { role: 'system', text: `ERROR: ${data.content}` }]);
        }
      };
      chatWs.current.onclose = () => { if (!closed) setTimeout(connectChat, 3000); };
    };

    const connectTerm = () => {
      termWs.current = new WebSocket(`${WS_BASE}/ws/sandbox/terminal`);
      termWs.current.onmessage = (event) => {
        const data = JSON.parse(event.data);
        if (data.type === 'output') setTermHistory(prev => [...prev, { type: 'output', text: data.content }]);
        else if (data.type === 'exit') setTermHistory(prev => [...prev, { type: 'system', text: `exit ${data.exit_code}` }]);
      };
      termWs.current.onclose = () => { if (!closed) setTimeout(connectTerm, 3000); };
    };

    connectChat();
    connectTerm();
    return () => {
      closed = true;
      chatWs.current?.close();
      termWs.current?.close();
    };
  }, [initialized]);

  const post = (path, body) => fetch(`${API_BASE}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }).then(r => r.json());

  const connect = async (e) => {
    e.preventDefault();
    setLoading(true);
    setConnError('');
    try {
      const data = await post('/api/sandbox/init', { apiKey, sandboxId });
      if (data.success) {
        setSandboxId(data.sandbox_id);
        localStorage.setItem('e2b_api_key', apiKey);
        localStorage.setItem('e2b_sandbox_id', data.sandbox_id);
        setInitialized(true);
        setTimeout(fetchFiles, 1000);
      } else setConnError(data.error || 'Failed to connect to E2B.');
    } catch {
      setConnError('Cannot reach the JARVIS core.');
    }
    setLoading(false);
  };

  const resetSandbox = async () => {
    if (!window.confirm('Kill the current container and start fresh? Unsaved work is lost.')) return;
    setLoading(true);
    try {
      const data = await post('/api/sandbox/init', { apiKey, sandboxId: '' });
      if (data.success) {
        setSandboxId(data.sandbox_id);
        localStorage.setItem('e2b_sandbox_id', data.sandbox_id);
        setFiles([]);
        setActiveFile(null);
        setFileContent('');
        setTermHistory([{ type: 'system', text: 'Fresh sandbox session started.' }]);
        fetchFiles();
      } else alert('Reset failed: ' + data.error);
    } catch {
      alert('Network error resetting sandbox.');
    }
    setLoading(false);
  };

  const fetchFiles = async () => {
    try {
      const data = await post('/api/sandbox/files/list', { apiKey, path: '/home/user' });
      if (data.success) setFiles(data.files || []);
    } catch { /* ignore */ }
  };

  const readFile = async (path) => {
    try {
      const data = await post('/api/sandbox/files/read', { apiKey, path });
      if (data.success) {
        setActiveFile(path);
        setFileContent(data.content);
        setFileOriginal(data.content);
        setTab('editor');
      }
    } catch { /* ignore */ }
  };

  const saveFile = async () => {
    if (!activeFile) return;
    setSavingFile(true);
    try {
      const data = await post('/api/sandbox/files/write', { apiKey, path: activeFile, content: fileContent });
      if (data.success) {
        setFileOriginal(fileContent);
        setTermHistory(prev => [...prev, { type: 'system', text: `saved ${activeFile}` }]);
      } else alert('Save failed: ' + data.error);
    } catch {
      alert('Error saving file.');
    }
    setSavingFile(false);
  };

  const loadPreview = async () => {
    setPreviewLoading(true);
    try {
      const res = await fetch(`${API_BASE}/api/sandbox/preview/${previewPort}?apiKey=${encodeURIComponent(apiKey)}`);
      const data = await res.json();
      if (data.success) {
        setPreviewUrl(data.url);
        setTab('preview');
      } else setTermHistory(prev => [...prev, { type: 'system', text: `preview failed: ${data.error}` }]);
    } catch { /* ignore */ }
    setPreviewLoading(false);
  };

  const sendChat = () => {
    if (!chatInput.trim() || chatWs.current?.readyState !== WebSocket.OPEN) return;
    const msg = chatInput;
    setChatInput('');
    setChat(prev => [...prev, { role: 'user', text: msg }]);
    setThinking(true);
    setNeedsConfirm(false);
    setBuildStatus('Planning');
    chatWs.current.send(JSON.stringify({ action: 'message', content: msg, apiKey }));
  };

  const confirmBuild = () => {
    if (chatWs.current?.readyState !== WebSocket.OPEN) return;
    setNeedsConfirm(false);
    setThinking(true);
    setBuildStatus('Building');
    setChat(prev => [...prev, { role: 'system', text: 'Build confirmed — creating workspace…' }]);
    chatWs.current.send(JSON.stringify({ action: 'confirm', apiKey }));
  };

  const sendTerm = (e) => {
    if (e.key !== 'Enter' || !termInput.trim() || termWs.current?.readyState !== WebSocket.OPEN) return;
    setTermHistory(prev => [...prev, { type: 'cmd', text: `$ ${termInput}` }]);
    termWs.current.send(JSON.stringify({ command: termInput, apiKey }));
    setTermInput('');
  };

  const renderTree = (nodes, depth = 0) => nodes.map(node => {
    const isDir = node.type === 'dir';
    const open = expanded[node.path];
    return (
      <div key={node.path} style={{ marginLeft: depth ? 12 : 0 }}>
        <div
          onClick={() => (isDir ? setExpanded(p => ({ ...p, [node.path]: !p[node.path] })) : readFile(node.path))}
          style={{
            display: 'flex', alignItems: 'center', gap: 7, padding: '5px 8px',
            borderRadius: 7, cursor: 'pointer', fontSize: 12.5, userSelect: 'none',
            color: activeFile === node.path ? 'var(--primary)' : 'var(--text-dim)',
            background: activeFile === node.path ? 'var(--primary-soft)' : 'transparent',
          }}
        >
          {isDir
            ? (open ? <FolderOpen size={14} color="var(--primary)" /> : <Folder size={14} color="var(--primary)" />)
            : <FileCode size={14} color="var(--text-faint)" />}
          <span className={isDir ? '' : 'mono'} style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
            {node.name}
          </span>
        </div>
        {isDir && open && node.children && (
          <div style={{ borderLeft: '1px solid rgba(64,196,255,0.1)', marginLeft: 8 }}>
            {renderTree(node.children, depth + 1)}
          </div>
        )}
      </div>
    );
  });

  if (!initialized) {
    return (
      <div className="page-enter" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%' }}>
        <div className="panel glowline frame" style={{ width: 'min(460px, 94vw)', padding: 36 }}>
          <span className="frame-b" />
          <div style={{ textAlign: 'center', marginBottom: 24 }}>
            <div className="glyph" style={{ margin: '0 auto 16px' }}><Boxes size={26} /></div>
            <h2 className="display" style={{ fontWeight: 400, fontSize: 22, letterSpacing: '0.1em', textTransform: 'uppercase' }}>Dev Sandbox</h2>
            <p style={{ color: 'var(--text-dim)', fontSize: 13.5, marginTop: 8 }}>
              Spin up a real Linux container with E2B — live files, terminal and preview.
            </p>
          </div>
          <form onSubmit={connect} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <div>
              <label className="field-label">E2B API Key (uses .env when empty)</label>
              <div style={{ position: 'relative' }}>
                <Lock size={14} style={{ position: 'absolute', left: 12, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-faint)' }} />
                <input type="password" className="input" style={{ paddingLeft: 36 }}
                  value={apiKey} onChange={(e) => setApiKey(e.target.value)} placeholder="e2b_…" />
              </div>
            </div>
            <div>
              <label className="field-label">Session ID (optional reconnect)</label>
              <input className="input" value={sandboxId} onChange={(e) => setSandboxId(e.target.value)} placeholder="blank = fresh container" />
            </div>
            {connError && (
              <div className="panel" style={{ padding: '10px 13px', borderColor: 'rgba(255,92,108,0.35)', color: 'var(--red)', fontSize: 12.5, display: 'flex', gap: 8 }}>
                <AlertCircle size={15} style={{ flexShrink: 0 }} /> {connError}
              </div>
            )}
            <button type="submit" className="btn primary" disabled={loading} style={{ padding: 13 }}>
              {loading ? <><Loader2 size={15} className="animate-spin" /> Connecting…</> : <><Cpu size={15} /> Start Developer Container</>}
            </button>
          </form>
        </div>
      </div>
    );
  }

  return (
    <div className="page-enter" style={{ display: 'flex', flexDirection: 'column', height: '100%', gap: 14 }}>
      <PageHeader
        icon={Boxes}
        title="Dev Sandbox"
        sub={`Container ${sandboxId.substring(0, 14)}… · live Linux workspace`}
      >
        <span className="chip on"><span className="dot on" /> {buildStatus.toUpperCase()}</span>
        <button className="btn ghost sm" style={{ color: 'var(--amber)' }} onClick={resetSandbox} disabled={loading}>
          {loading ? <Loader2 size={13} className="animate-spin" /> : <RotateCw size={13} />} Reset
        </button>
      </PageHeader>

      <div style={{ flex: 1, display: 'grid', gridTemplateColumns: '215px minmax(0,1fr) 285px', gap: 14, minHeight: 0 }}>
        {/* files */}
        <div className="panel frame" style={{ display: 'flex', flexDirection: 'column', minHeight: 0 }}>
          <span className="frame-b" />
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '12px 14px 8px' }}>
            <span className="hud-label bright">FILES</span>
            <button className="btn ghost sm icon" onClick={fetchFiles}><RotateCw size={12} /></button>
          </div>
          <div style={{ flex: 1, overflowY: 'auto', padding: '0 8px 10px' }}>
            {files.length ? renderTree(files) : (
              <div style={{ textAlign: 'center', color: 'var(--text-faint)', fontSize: 12, paddingTop: 30 }}>
                <Loader2 size={14} className="animate-spin" style={{ marginBottom: 8 }} />
                <div>Awaiting workspace…</div>
              </div>
            )}
          </div>
        </div>

        {/* editor / preview */}
        <div className="panel frame" style={{ display: 'flex', flexDirection: 'column', minHeight: 0, overflow: 'hidden' }}>
          <span className="frame-b" />
          <div style={{ display: 'flex', alignItems: 'center', borderBottom: '1px solid var(--line)', padding: '0 12px' }}>
            {['editor', 'preview'].map(t => (
              <button key={t}
                onClick={() => { setTab(t); if (t === 'preview' && !previewUrl) loadPreview(); }}
                className="display"
                style={{
                  padding: '11px 14px', background: 'transparent', border: 'none',
                  borderBottom: tab === t ? '2px solid var(--primary)' : '2px solid transparent',
                  color: tab === t ? '#eafaff' : 'var(--text-faint)',
                  fontSize: 11.5, letterSpacing: '0.16em', textTransform: 'uppercase',
                }}>
                {t === 'editor' ? 'Editor' : 'Live Preview'}
              </button>
            ))}
            <div style={{ flex: 1 }} />
            {tab === 'editor' && activeFile && (
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span className="mono" style={{ fontSize: 11, color: 'var(--text-faint)' }}>{activeFile.split('/').pop()}</span>
                <button className="btn sm" onClick={saveFile} disabled={savingFile || fileContent === fileOriginal}>
                  {savingFile ? <Loader2 size={12} className="animate-spin" /> : <Save size={12} />} Save
                </button>
              </div>
            )}
            {tab === 'preview' && (
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span className="hud-label">PORT</span>
                <input className="input mono" style={{ width: 62, padding: '4px 8px', fontSize: 12, textAlign: 'center' }}
                  value={previewPort} onChange={(e) => setPreviewPort(e.target.value)} />
                <button className="btn ghost sm" onClick={loadPreview} disabled={previewLoading}>
                  {previewLoading ? <Loader2 size={12} className="animate-spin" /> : <RefreshCw size={12} />} Reload
                </button>
              </div>
            )}
          </div>
          <div style={{ flex: 1, minHeight: 0 }}>
            {tab === 'editor' ? (
              activeFile ? (
                <textarea value={fileContent} onChange={(e) => setFileContent(e.target.value)} spellCheck="false"
                  style={{
                    width: '100%', height: '100%', border: 'none', background: 'transparent',
                    color: '#dbe9f4', fontFamily: 'var(--font-mono)', fontSize: 13, padding: 16,
                    resize: 'none', outline: 'none', lineHeight: 1.6,
                  }} />
              ) : (
                <div style={{ height: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 8, color: 'var(--text-faint)' }}>
                  <FileCode size={30} />
                  <span style={{ fontSize: 13 }}>Select a file from the explorer</span>
                </div>
              )
            ) : previewUrl ? (
              <iframe src={previewUrl} title="Sandbox preview" style={{ width: '100%', height: '100%', border: 'none', background: '#fff' }} />
            ) : (
              <div style={{ height: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 8, color: 'var(--text-faint)' }}>
                <Globe size={30} />
                <span style={{ fontSize: 13 }}>Click Reload to map the preview URL</span>
              </div>
            )}
          </div>
        </div>

        {/* AI builder chat */}
        <div className="panel frame" style={{ display: 'flex', flexDirection: 'column', minHeight: 0 }}>
          <span className="frame-b" />
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '12px 14px', borderBottom: '1px solid var(--line)' }}>
            <MessageSquare size={14} color="var(--primary)" />
            <span className="hud-label bright">AI BUILDER</span>
            <span className={`chip ${buildStatus === 'Building' ? 'warn' : buildStatus === 'Error' ? 'err' : ''}`} style={{ marginLeft: 'auto' }}>
              {buildStatus.toUpperCase()}
            </span>
          </div>
          <div style={{ flex: 1, overflowY: 'auto', padding: 12, display: 'flex', flexDirection: 'column', gap: 10 }}>
            {chat.map((m, i) => (
              <div key={i} style={{
                alignSelf: m.role === 'user' ? 'flex-end' : 'flex-start',
                maxWidth: '88%', padding: '9px 12px', borderRadius: 11, fontSize: 12.5,
                lineHeight: 1.55, whiteSpace: 'pre-line',
                background: m.role === 'user' ? 'var(--primary-soft)' : 'rgba(9,18,32,0.85)',
                border: `1px solid ${m.role === 'user' ? 'rgba(53,214,255,0.3)' : 'var(--line)'}`,
                color: m.role === 'system' ? 'var(--amber)' : 'var(--text)',
              }}>
                {m.text}
              </div>
            ))}
            {thinking && (
              <div style={{ display: 'flex', gap: 8, alignItems: 'center', color: 'var(--text-faint)', fontSize: 12.5 }}>
                <Loader2 size={13} className="animate-spin" /> Thinking…
              </div>
            )}
            <div ref={chatEnd} />
          </div>
          {needsConfirm && (
            <div style={{ padding: '0 12px 10px' }}>
              <button className="btn primary" style={{ width: '100%' }} onClick={confirmBuild}>Confirm & Build</button>
            </div>
          )}
          <div style={{ display: 'flex', gap: 8, padding: 12, borderTop: '1px solid var(--line)' }}>
            <input className="input" style={{ fontSize: 12.5, padding: '9px 12px' }}
              placeholder="Build me a SaaS app…"
              value={chatInput} onChange={(e) => setChatInput(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && sendChat()} disabled={thinking} />
            <button className="btn sm icon" onClick={sendChat} disabled={thinking}><Send size={13} /></button>
          </div>
        </div>
      </div>

      {/* terminal */}
      <div className="panel frame" style={{ height: 168, display: 'flex', flexDirection: 'column', flexShrink: 0, overflow: 'hidden' }}>
        <span className="frame-b" />
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '8px 14px', borderBottom: '1px solid var(--line)' }}>
          <TerminalIcon size={13} color="var(--primary)" />
          <span className="mono" style={{ fontSize: 11.5, color: 'var(--text-faint)' }}>sandbox@e2b:~</span>
        </div>
        <div className="mono" style={{ flex: 1, overflowY: 'auto', padding: '10px 14px', fontSize: 12.5, lineHeight: 1.55 }}>
          {termHistory.map((l, i) => (
            <div key={i} style={{
              whiteSpace: 'pre-wrap',
              color: l.type === 'system' ? 'var(--primary)' : l.type === 'cmd' ? 'var(--teal)' : 'var(--text-dim)',
            }}>{l.text}</div>
          ))}
          <div ref={termEnd} />
        </div>
        <div style={{ display: 'flex', alignItems: 'center', padding: '8px 14px', borderTop: '1px solid var(--line)' }}>
          <span className="mono" style={{ color: 'var(--teal)', marginRight: 8 }}>$</span>
          <input value={termInput} onChange={(e) => setTermInput(e.target.value)} onKeyDown={sendTerm}
            placeholder="run shell commands…"
            style={{ flex: 1, background: 'transparent', border: 'none', outline: 'none', color: 'var(--text)', fontFamily: 'var(--font-mono)', fontSize: 13 }} />
        </div>
      </div>
    </div>
  );
};

export default Sandbox;
