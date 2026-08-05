import { useState } from 'react';
import { useNavigate, Link } from 'react-router-dom';
import { User, Lock, Loader2, Fingerprint, ArrowLeft } from 'lucide-react';
import Orb from '../components/Orb';
import { API_BASE } from '../config';

const Login = () => {
  const navigate = useNavigate();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const handleLogin = async (e) => {
    e.preventDefault();
    setLoading(true);
    setError('');
    try {
      const res = await fetch(`${API_BASE}/api/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password }),
      });
      const data = await res.json();
      if (data.success) navigate('/app');
      else setError(data.message || 'Access denied.');
    } catch {
      setError('Cannot reach the JARVIS core on this machine. Make sure JARVIS is running.');
    }
    setLoading(false);
  };

  return (
    <div className="login-wrap">
      <div className="login-card panel glowline frame page-enter">
        <span className="frame-b" />
        <div style={{ textAlign: 'center', marginBottom: 28 }}>
          <div style={{ display: 'flex', justifyContent: 'center', marginBottom: 18 }}>
            <Orb size={96} />
          </div>
          <div className="word">JARVIS</div>
          <div className="hud-label" style={{ marginTop: 8 }}>IDENTITY VERIFICATION REQUIRED</div>
        </div>

        <form onSubmit={handleLogin} style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
          <div>
            <label className="field-label" htmlFor="lg-user">Operator</label>
            <div style={{ position: 'relative' }}>
              <User size={15} style={{ position: 'absolute', left: 13, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-faint)' }} />
              <input
                id="lg-user"
                className="input"
                style={{ paddingLeft: 38 }}
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="system username"
                autoComplete="username"
                required
              />
            </div>
          </div>

          <div>
            <label className="field-label" htmlFor="lg-pass">Master Key</label>
            <div style={{ position: 'relative' }}>
              <Lock size={15} style={{ position: 'absolute', left: 13, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-faint)' }} />
              <input
                id="lg-pass"
                type="password"
                className="input"
                style={{ paddingLeft: 38 }}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="master decryption key"
                autoComplete="current-password"
                required
              />
            </div>
          </div>

          {error && (
            <div className="panel" style={{ padding: '11px 14px', borderColor: 'rgba(255,92,108,0.35)', background: 'var(--red-soft)', color: 'var(--red)', fontSize: 13 }}>
              {error}
            </div>
          )}

          <button type="submit" className="btn primary" disabled={loading} style={{ padding: 14, fontSize: 14 }}>
            {loading
              ? <><Loader2 size={16} className="animate-spin" /> Authenticating…</>
              : <><Fingerprint size={16} /> Authenticate & Sync</>}
          </button>
        </form>

        <div style={{ marginTop: 22, textAlign: 'center' }}>
          <Link to="/" style={{ color: 'var(--text-faint)', fontSize: 12.5, display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <ArrowLeft size={13} /> Return to briefing
          </Link>
        </div>
      </div>
    </div>
  );
};

export default Login;
