/* The JARVIS arc-reactor orb — pure SVG/CSS, no assets. */
const Orb = ({ size = 220, active = true, className = '' }) => (
  <div
    className={`orb ${active ? 'active' : ''} ${className}`}
    style={{ width: size, height: size }}
    aria-hidden="true"
  >
    <svg viewBox="0 0 200 200" width="100%" height="100%">
      <defs>
        <radialGradient id="orb-core" cx="50%" cy="50%" r="50%">
          <stop offset="0%" stopColor="#eafcff" stopOpacity="0.95" />
          <stop offset="28%" stopColor="#35d6ff" stopOpacity="0.85" />
          <stop offset="62%" stopColor="#0e7490" stopOpacity="0.35" />
          <stop offset="100%" stopColor="#020409" stopOpacity="0" />
        </radialGradient>
      </defs>

      {/* core */}
      <circle cx="100" cy="100" r="34" fill="url(#orb-core)" className="orb-core" />
      <circle cx="100" cy="100" r="20" fill="none" stroke="#9ceeff" strokeWidth="0.8" opacity="0.9" />

      {/* rotating rings */}
      <g className="orb-ring slow">
        <circle cx="100" cy="100" r="52" fill="none" stroke="#35d6ff" strokeWidth="1.4"
          strokeDasharray="8 10 40 10" opacity="0.8" />
      </g>
      <g className="orb-ring rev">
        <circle cx="100" cy="100" r="66" fill="none" stroke="#35d6ff" strokeWidth="0.8"
          strokeDasharray="2 6" opacity="0.55" />
      </g>
      <g className="orb-ring fast">
        <circle cx="100" cy="100" r="80" fill="none" stroke="#00ffc8" strokeWidth="1"
          strokeDasharray="60 14 6 14" opacity="0.45" />
      </g>
      <g className="orb-ring slower">
        <circle cx="100" cy="100" r="93" fill="none" stroke="#35d6ff" strokeWidth="0.6"
          strokeDasharray="1 4" opacity="0.4" />
      </g>

      {/* ticks */}
      <g className="orb-ring rev" opacity="0.7">
        {Array.from({ length: 24 }).map((_, i) => {
          const a = (i / 24) * Math.PI * 2;
          const x1 = 100 + Math.cos(a) * 44, y1 = 100 + Math.sin(a) * 44;
          const x2 = 100 + Math.cos(a) * (i % 6 === 0 ? 48 : 46), y2 = 100 + Math.sin(a) * (i % 6 === 0 ? 48 : 46);
          return <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} stroke="#9ceeff" strokeWidth="0.8" />;
        })}
      </g>
    </svg>
  </div>
);

export default Orb;
