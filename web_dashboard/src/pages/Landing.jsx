import { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import {
  MessageSquare, Camera, Terminal, Map, Music, Briefcase, Shapes, MonitorPlay,
  BrainCircuit, Hand, BellRing, Clapperboard, ArrowRight, ChevronDown, Boxes,
  ScanEye, Blocks, Mic, Sparkles,
} from 'lucide-react';
import Orb from '../components/Orb';
import Reveal from '../components/Reveal';

const STRAPS = [
  'JUST A RATHER VERY INTELLIGENT SYSTEM',
  'VOICE · VISION · CODE · AUTONOMY',
  'YOUR MACHINE, UNDER NEW MANAGEMENT',
];

const FEATURES = [
  { icon: MessageSquare, name: 'Neural Link Chat', desc: 'Converse with the orchestrator in real time — live thinking traces, confirmations and generated media stream straight into the log.' },
  { icon: Mic, name: 'Voice Interface', desc: 'Wake-word listening, Gemini TTS speech and live speaking state, mirrored across every connected surface.' },
  { icon: Camera, name: 'Hand Cursor Control', desc: 'MediaPipe hand tracking drives your real OS cursor — pinch to click, fist to grab windows, two fingers to scroll.' },
  { icon: Hand, name: 'Air Typing & Light Writing', desc: 'Type on a projected keyboard in mid-air, or sketch with your fingertip and watch FLUX render it into art.' },
  { icon: MonitorPlay, name: 'Screen Intelligence', desc: 'Share any screen and JARVIS gains visual context — ask about anything you are looking at.' },
  { icon: Terminal, name: 'JARVIS Code Agent', desc: 'An autonomous coding agent with every skill registered — browses, edits, runs and reports with a live browser feed.' },
  { icon: Boxes, name: 'E2B Dev Sandbox', desc: 'Spin up real Linux containers, chat an app into existence, edit files and preview servers live.' },
  { icon: Map, name: 'Atlas Maps', desc: 'Key-free OpenStreetMap intelligence — search, nearby scan and routed directions on a cinematic MapLibre globe.' },
  { icon: Music, name: 'Music Lab', desc: 'Local music generation with Stable Audio and ACE-Step — prompts, lyrics, live job progress and a full library player.' },
  { icon: Briefcase, name: 'Business Builder', desc: 'A 24/7 multi-agent company studio: draft the plan, hire the team, watch them ship — with Stripe telemetry.' },
  { icon: Shapes, name: '3D Forge', desc: 'Photoreal TripoSR image-to-3D pipeline with an interactive GLB viewer, fast and detailed modes.' },
  { icon: Clapperboard, name: 'Video Pipeline', desc: 'Dual-engine video creation (HyperFrames + Remotion) with live progress and inline preview cards.' },
  { icon: BrainCircuit, name: 'Mind Control', desc: 'Neural-interface visualizations and cognitive stream monitoring for the full sci-fi cockpit.' },
  { icon: ScanEye, name: 'Biometric Gate', desc: 'Face-signature enrolment and verification guard the interface like a proper secure facility.' },
  { icon: BellRing, name: 'Reminders', desc: 'Natural-language scheduling wired to the reminder engine — set it, forget it, get pinged.' },
  { icon: Blocks, name: 'Connectors', desc: 'WhatsApp, Discord, Telegram, Spotify, GitHub, Notion, Slack — one status board for every bridge.' },
];

/* HashRouter owns the URL hash, so in-page anchors must scroll manually. */
const scrollToId = (id) => (e) => {
  e.preventDefault();
  document.getElementById(id)?.scrollIntoView({ behavior: 'smooth' });
};

const Landing = () => {
  const [scrolled, setScrolled] = useState(false);
  const [strap, setStrap] = useState('');
  const [strapIdx, setStrapIdx] = useState(0);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 30);
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  // typewriter strapline
  useEffect(() => {
    const target = STRAPS[strapIdx % STRAPS.length];
    let i = 0;
    let del = false;
    const id = setInterval(() => {
      if (!del) {
        i++;
        setStrap(target.slice(0, i));
        if (i >= target.length) {
          del = true;
          i = target.length + 18; // hold
        }
      } else {
        i--;
        if (i <= target.length) setStrap(target.slice(0, Math.max(i, 0)));
        if (i <= 0) {
          clearInterval(id);
          setStrapIdx(s => s + 1);
        }
      }
    }, 45);
    return () => clearInterval(id);
  }, [strapIdx]);

  return (
    <div className="landing">
      <nav className={`land-nav ${scrolled ? 'scrolled' : ''}`}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <Orb size={34} />
          <span className="display" style={{ letterSpacing: '0.32em', fontSize: 17, color: '#eafaff' }}>JARVIS</span>
        </div>
        <div className="land-links">
          <a href="#modules" onClick={scrollToId('modules')}>Modules</a>
          <a href="#agent" onClick={scrollToId('agent')}>Agent</a>
          <a href="#studios" onClick={scrollToId('studios')}>Studios</a>
          <a href="#access" onClick={scrollToId('access')}>Access</a>
        </div>
        <Link to="/login" className="btn sm primary">Initialize <ArrowRight size={14} /></Link>
      </nav>

      {/* ── HERO ── */}
      <header className="hero">
        <div className="hero-orb-wrap">
          <Orb size={230} />
        </div>
        <h1>J A R V I S</h1>
        <div className="strap caret">{strap}</div>
        <p className="lede">
          A fully local AI operating layer for your machine — voice, vision, gesture control,
          autonomous coding, generative studios and a 24/7 agent company. This is its command bridge.
        </p>
        <div className="hero-cta">
          <Link to="/login" className="btn primary" style={{ padding: '14px 30px', fontSize: 14 }}>
            <Sparkles size={16} /> Enter the Command Deck
          </Link>
          <a href="#modules" onClick={scrollToId('modules')} className="btn ghost" style={{ padding: '14px 26px' }}>Explore capabilities</a>
        </div>
        <a className="hero-scroll-hint" href="#modules" onClick={scrollToId('modules')} aria-label="Scroll to modules">
          SCROLL
          <ChevronDown size={15} />
        </a>
      </header>

      {/* ── STATS RIBBON ── */}
      <Reveal>
        <div className="ribbon">
          {[
            ['16+', 'Live Modules'],
            ['70+', 'API Endpoints'],
            ['9', 'WebSocket Channels'],
            ['24/7', 'Agent Uptime'],
            ['100%', 'Runs On Your Machine'],
          ].map(([num, lbl]) => (
            <div className="cell" key={lbl}>
              <div className="num">{num}</div>
              <div className="lbl">{lbl}</div>
            </div>
          ))}
        </div>
      </Reveal>

      {/* ── MODULE GRID ── */}
      <section className="land-sec" id="modules">
        <Reveal>
          <div className="sec-kicker">Systems Manifest</div>
          <h2>Every module. One bridge.</h2>
          <p className="sec-sub">
            Each capability of the desktop GUI has a dedicated station on the web deck —
            purpose-built, wired live to the JARVIS core over REST and WebSockets.
          </p>
        </Reveal>
        <div className="feat-grid">
          {FEATURES.map((f, i) => (
            <Reveal key={f.name} delay={(i % 4) * 70}>
              <div className="feat-card frame sweep-hover">
                <span className="frame-b" />
                <span className="fc-num">{String(i + 1).padStart(2, '0')}</span>
                <div className="fc-icon"><f.icon size={20} strokeWidth={1.7} /></div>
                <h3>{f.name}</h3>
                <p>{f.desc}</p>
              </div>
            </Reveal>
          ))}
        </div>
      </section>

      {/* ── AGENT SHOWCASE ── */}
      <section className="land-sec" id="agent">
        <Reveal>
          <div className="sec-kicker">Autonomy</div>
          <h2>An agent that actually does the work</h2>
        </Reveal>

        <Reveal>
          <div className="show-row">
            <div className="show-copy">
              <h3>JARVIS Code</h3>
              <p>
                The coding agent runs with the full skill registry — web search, image generation,
                PC control — and streams every thought, tool call and browser frame back to the deck.
              </p>
              <ul>
                <li>Live agent event log with typed tool traces</li>
                <li>Embedded live browser feed while it researches</li>
                <li>Model switching mid-session, stop control, working-directory pinning</li>
              </ul>
            </div>
            <div className="show-visual frame">
              <span className="frame-b" />
              <div className="term">
                <div className="t-head"><i /><i /><i /></div>
                <div><span className="p">jarvis@core</span>:~$ <span className="c">run "refactor the auth module"</span></div>
                <div>» plan: 4 steps identified</div>
                <div>» tool: read_file core/auth.py</div>
                <div>» tool: browser.search "fastapi session best practice"</div>
                <div>» edit: core/auth.py +42 −17</div>
                <div>» tests: 12 passed</div>
                <div className="p">✓ task complete — summary streamed to deck</div>
              </div>
            </div>
          </div>
        </Reveal>

        <Reveal>
          <div className="show-row flip">
            <div className="show-copy">
              <h3>Business Builder</h3>
              <p>
                Describe a company. JARVIS drafts the plan, hires a model-diverse agent team, and runs
                it around the clock — tasks, inbox, files and finances all visible from the deck.
              </p>
              <ul>
                <li>Six-model pool with automatic cooldown fallback</li>
                <li>Founder inbox and live lead-agent chat</li>
                <li>Stripe connect for real revenue telemetry</li>
              </ul>
            </div>
            <div className="show-visual frame">
              <span className="frame-b" />
              <div className="term">
                <div className="t-head"><i /><i /><i /></div>
                <div><span className="p">studio</span> » venture: "AI stock-photo marketplace"</div>
                <div>phase: PLAN → APPROVED</div>
                <div>hiring: PM · Engineer · Designer · Growth</div>
                <div>tasks: 14 queued · 3 in-flight</div>
                <div>inbox: 2 unread from lead</div>
                <div className="p">engine: 24/7 · autosaving workspace</div>
              </div>
            </div>
          </div>
        </Reveal>
      </section>

      {/* ── STUDIOS ── */}
      <section className="land-sec" id="studios">
        <Reveal>
          <div className="sec-kicker">Creation Studios</div>
          <h2>Generate music, video, worlds and maps</h2>
        </Reveal>
        <Reveal>
          <div className="show-row">
            <div className="show-copy">
              <h3>Local generative stack</h3>
              <p>
                Stable Audio and ACE-Step compose tracks locally in the Music Lab. The video pipeline
                renders with HyperFrames or Remotion. TripoSR forges photoreal 3D from a single image.
                The Atlas flies a MapLibre globe with fully key-free OSM data.
              </p>
              <ul>
                <li>Live generation progress over WebSockets</li>
                <li>Inline players and viewers for every artifact</li>
                <li>Everything saved to your library, replayable anytime</li>
              </ul>
            </div>
            <div className="show-visual frame" style={{ minHeight: 300 }}>
              <span className="frame-b" />
              <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 20, padding: 30 }}>
                <Orb size={130} />
                <div className="hud-label bright" style={{ textAlign: 'center' }}>MUSIC · VIDEO · 3D · MAPS</div>
                <div className="meter" style={{ width: 220 }}><i style={{ width: '68%' }} /></div>
                <div className="mono" style={{ fontSize: 11, color: 'var(--text-faint)' }}>rendering… 68% · eta 00:41</div>
              </div>
            </div>
          </div>
        </Reveal>
      </section>

      {/* ── FINAL CTA ── */}
      <section className="final-cta" id="access">
        <Reveal dir="zoom">
          <h2>The bridge is yours, Sir.</h2>
          <p style={{ color: 'var(--text-dim)', marginTop: 16, fontSize: 16 }}>
            Authenticate against your local JARVIS core and take command.
          </p>
          <div style={{ marginTop: 36 }}>
            <Link to="/login" className="btn primary" style={{ padding: '16px 40px', fontSize: 15 }}>
              Initialize Session <ArrowRight size={16} />
            </Link>
          </div>
        </Reveal>
      </section>

      <footer className="land-foot">
        <span>JARVIS // LOCAL AI OPERATING LAYER</span>
        <span>ALL SYSTEMS NOMINAL</span>
      </footer>
    </div>
  );
};

export default Landing;
