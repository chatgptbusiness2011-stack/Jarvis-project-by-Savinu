import { useState, useEffect } from 'react';
import { BellRing, Plus, Trash2, Loader2, Clock } from 'lucide-react';
import PageHeader from '../components/PageHeader';
import Reveal from '../components/Reveal';
import { API_BASE } from '../config';

const Reminders = () => {
  const [reminders, setReminders] = useState([]);
  const [message, setMessage] = useState('');
  const [time, setTime] = useState('');
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState('');

  const load = async () => {
    try {
      const d = await fetch(`${API_BASE}/api/reminders`).then(r => r.json());
      setReminders(d.reminders || []);
    } catch { /* offline */ }
  };

  useEffect(() => { load(); }, []);

  const create = async (e) => {
    e.preventDefault();
    if (!message.trim() || !time.trim()) return;
    setBusy(true);
    setNote('');
    try {
      const d = await fetch(`${API_BASE}/api/reminders`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message, time }),
      }).then(r => r.json());
      setNote(d.message || d.error || (d.success ? 'Reminder scheduled.' : 'Failed.'));
      if (d.success) {
        setMessage('');
        setTime('');
        load();
      }
    } catch {
      setNote('Cannot reach the JARVIS core.');
    }
    setBusy(false);
  };

  const remove = async (index) => {
    try {
      await fetch(`${API_BASE}/api/reminders/${index}`, { method: 'DELETE' });
      load();
    } catch { /* ignore */ }
  };

  return (
    <div className="page-enter">
      <PageHeader
        icon={BellRing}
        title="Reminders"
        sub="Natural-language scheduling wired straight into the reminder engine."
      >
        <span className="chip">{reminders.length} SCHEDULED</span>
      </PageHeader>

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(300px, 1fr) minmax(0, 1.6fr)', gap: 18, alignItems: 'start' }}>
        <Reveal>
          <form className="panel glowline frame pad" onSubmit={create} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <span className="frame-b" />
            <div className="hud-label bright">NEW DIRECTIVE</div>
            <div>
              <label className="field-label" htmlFor="rm-msg">Message</label>
              <input id="rm-msg" className="input" value={message} onChange={(e) => setMessage(e.target.value)}
                placeholder="Call the workshop about the suit" />
            </div>
            <div>
              <label className="field-label" htmlFor="rm-time">When</label>
              <input id="rm-time" className="input" value={time} onChange={(e) => setTime(e.target.value)}
                placeholder='e.g. "in 20 minutes", "tomorrow 9am", "18:30"' />
            </div>
            {note && <div style={{ fontSize: 12.5, color: 'var(--text-dim)' }}>{note}</div>}
            <button type="submit" className="btn primary" disabled={busy || !message.trim() || !time.trim()}>
              {busy ? <Loader2 size={14} className="animate-spin" /> : <Plus size={14} />} Schedule
            </button>
          </form>
        </Reveal>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          {reminders.length === 0 && (
            <Reveal>
              <div className="panel pad" style={{ textAlign: 'center', color: 'var(--text-faint)', padding: 42 }}>
                <Clock size={26} style={{ marginBottom: 10, opacity: 0.6 }} />
                <div className="hud-label">NO ACTIVE REMINDERS</div>
              </div>
            </Reveal>
          )}
          {reminders.map((r, i) => (
            <Reveal key={i} delay={i * 50}>
              <div className="panel frame sweep-hover" style={{ padding: '14px 18px', display: 'flex', alignItems: 'center', gap: 14 }}>
                <span className="frame-b" />
                <div className="glyph" style={{ width: 38, height: 38, flexShrink: 0 }}><BellRing size={16} /></div>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontSize: 14.5, fontWeight: 600 }}>{r.message || r.text || String(r)}</div>
                  <div className="mono" style={{ fontSize: 12, color: 'var(--primary)', marginTop: 2 }}>
                    {r.time || r.when || ''}
                  </div>
                </div>
                <button className="btn ghost sm icon" style={{ color: 'var(--red)' }} onClick={() => remove(i)} title="Delete">
                  <Trash2 size={14} />
                </button>
              </div>
            </Reveal>
          ))}
        </div>
      </div>
    </div>
  );
};

export default Reminders;
