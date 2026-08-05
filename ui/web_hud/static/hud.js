/* ═══════════════════════════════════════════════════════════
   J.A.R.V.I.S. HUD — logic layer
   Generates ring geometry, runs the boot sequence, and bridges
   to the Python backend (FastAPI on :5000) for chat + stats.
   ═══════════════════════════════════════════════════════════ */
"use strict";

const SVG_NS = "http://www.w3.org/2000/svg";
const API = `${location.protocol}//${location.hostname}:5000`;
const WS  = `ws://${location.hostname}:5000`;

const $ = (id) => document.getElementById(id);

/* ────────────────────────────────────────────
   SVG helpers
   ──────────────────────────────────────────── */
function el(tag, attrs, parent) {
  const n = document.createElementNS(SVG_NS, tag);
  for (const k in attrs) n.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(n);
  return n;
}

function polar(cx, cy, r, deg) {
  const a = (deg - 90) * Math.PI / 180;
  return [cx + r * Math.cos(a), cy + r * Math.sin(a)];
}

function arcPath(cx, cy, r, a0, a1) {
  const [x0, y0] = polar(cx, cy, r, a0);
  const [x1, y1] = polar(cx, cy, r, a1);
  const large = (a1 - a0) > 180 ? 1 : 0;
  return `M ${x0} ${y0} A ${r} ${r} 0 ${large} 1 ${x1} ${y1}`;
}

/* ────────────────────────────────────────────
   Ring cluster generation (center stage)
   ──────────────────────────────────────────── */
function buildRings() {
  const C = 500;

  // outer tick ring — 120 fine ticks, every 5th longer
  const gT = $("g-ticks-outer");
  for (let i = 0; i < 120; i++) {
    const deg = i * 3;
    const long = i % 5 === 0;
    const [x0, y0] = polar(C, C, long ? 448 : 454, deg);
    const [x1, y1] = polar(C, C, 462, deg);
    el("line", {
      x1: x0, y1: y0, x2: x1, y2: y1,
      stroke: long ? "rgba(0,229,255,0.85)" : "rgba(0,229,255,0.4)",
      "stroke-width": long ? 2.5 : 1.5,
    }, gT);
  }

  // segmented heavy arc ring — 8 arcs with gaps
  const gS = $("g-segments");
  for (let i = 0; i < 8; i++) {
    const a0 = i * 45 + 6, a1 = i * 45 + 39;
    el("path", {
      d: arcPath(C, C, 420, a0, a1),
      stroke: i % 2 ? "rgba(0,229,255,0.55)" : "url(#arcGrad)",
      "stroke-width": i % 2 ? 7 : 18,
      fill: "none",
    }, gS);
  }
  // soft halo behind the heavy arcs (cheap glow — no filter)
  for (let i = 0; i < 8; i += 2) {
    const a0 = i * 45 + 4, a1 = i * 45 + 41;
    el("path", {
      d: arcPath(C, C, 420, a0, a1),
      stroke: "rgba(0,229,255,0.12)", "stroke-width": 30, fill: "none",
    }, gS);
  }
  // small node dots between segments
  for (let i = 0; i < 8; i++) {
    const [x, y] = polar(C, C, 420, i * 45);
    el("circle", { cx: x, cy: y, r: 7, fill: "rgba(0,229,255,0.25)" }, gS);
    el("circle", { cx: x, cy: y, r: 4, fill: "#00e5ff" }, gS);
  }

  // mid dashed ring
  const gD = $("g-dash-mid");
  el("circle", {
    cx: C, cy: C, r: 372, fill: "none",
    stroke: "rgba(0,229,255,0.6)", "stroke-width": 2.5,
    "stroke-dasharray": "26 14 4 14",
  }, gD);
  el("circle", {
    cx: C, cy: C, r: 358, fill: "none",
    stroke: "rgba(0,229,255,0.15)", "stroke-width": 1,
    "stroke-dasharray": "2 6",
  }, gD);

  // blade ring — 36 trapezoid blades (shield-style)
  const gB = $("g-blades");
  for (let i = 0; i < 36; i++) {
    const a = i * 10;
    const [x0, y0] = polar(C, C, 306, a - 3.2);
    const [x1, y1] = polar(C, C, 306, a + 3.2);
    const [x2, y2] = polar(C, C, 336, a + 2.2);
    const [x3, y3] = polar(C, C, 336, a - 2.2);
    el("polygon", {
      points: `${x0},${y0} ${x1},${y1} ${x2},${y2} ${x3},${y3}`,
      fill: i % 3 === 0 ? "rgba(0,229,255,0.7)" : "rgba(0,229,255,0.24)",
    }, gB);
  }

  // bright fast arc — comet style
  const gA = $("g-arc-bright");
  el("path", {
    d: arcPath(C, C, 262, 0, 96),
    stroke: "rgba(0,229,255,0.25)", "stroke-width": 12, fill: "none",
    "stroke-linecap": "round",
  }, gA);
  el("path", {
    d: arcPath(C, C, 262, 0, 96),
    stroke: "#8ef4ff", "stroke-width": 4, fill: "none",
    "stroke-linecap": "round",
  }, gA);
  el("path", {
    d: arcPath(C, C, 262, 180, 224),
    stroke: "rgba(0,229,255,0.45)", "stroke-width": 2, fill: "none",
  }, gA);
  const [hx, hy] = polar(C, C, 262, 96);
  el("circle", { cx: hx, cy: hy, r: 12, fill: "rgba(180,246,255,0.3)" }, gA);
  el("circle", { cx: hx, cy: hy, r: 7, fill: "#eaffff" }, gA);

  // inner tick ring — 60 ticks
  const gI = $("g-ticks-inner");
  for (let i = 0; i < 60; i++) {
    const deg = i * 6;
    const [x0, y0] = polar(C, C, 208, deg);
    const [x1, y1] = polar(C, C, 222, deg);
    el("line", {
      x1: x0, y1: y0, x2: x1, y2: y1,
      stroke: "rgba(0,229,255,0.5)", "stroke-width": i % 10 === 0 ? 3 : 1.5,
    }, gI);
  }
  el("circle", {
    cx: C, cy: C, r: 190, fill: "none",
    stroke: "rgba(0,229,255,0.2)", "stroke-width": 1,
    "stroke-dasharray": "60 30",
  }, $("g-ticks-inner"));

  // orbiting satellite nodes (JS-animated for varied speed)
  const gO = $("g-orbits");
  window._orbits = [];
  [[478, 0.12, 3.5], [340, -0.2, 2.5], [235, 0.3, 3]].forEach(([r, sp, sz]) => {
    const halo = el("circle", { r: sz * 2.4, fill: "rgba(189,246,255,0.25)" }, gO);
    const c = el("circle", { r: sz, fill: "#bdf6ff" }, gO);
    window._orbits.push({ node: c, halo, r, sp, a: Math.random() * 360 });
  });

  // arc reactor coils — 10 rounded segments
  const gC = $("g-coils");
  for (let i = 0; i < 10; i++) {
    const a = i * 36;
    const [x0, y0] = polar(C, C, 104, a - 11);
    const [x1, y1] = polar(C, C, 104, a + 11);
    const [x2, y2] = polar(C, C, 138, a + 8);
    const [x3, y3] = polar(C, C, 138, a - 8);
    el("polygon", {
      points: `${x0},${y0} ${x1},${y1} ${x2},${y2} ${x3},${y3}`,
      fill: "rgba(160,240,255,0.9)", stroke: "#04222e", "stroke-width": 2,
    }, gC);
  }

  requestAnimationFrame(orbitLoop);
}

function orbitLoop(t) {
  for (const o of window._orbits) {
    o.a += o.sp;
    const [x, y] = polar(500, 500, o.r, o.a);
    o.node.setAttribute("cx", x);
    o.node.setAttribute("cy", y);
    o.halo.setAttribute("cx", x);
    o.halo.setAttribute("cy", y);
  }
  requestAnimationFrame(orbitLoop);
}

/* ────────────────────────────────────────────
   Blueprint decorations (arc-reactor schematic)
   ──────────────────────────────────────────── */
function buildBlueprint(svg, variant) {
  const C = 200, thin = { fill: "none", "stroke-width": 0.8 };
  [170, 150, 96, 60, 28].forEach((r) =>
    el("circle", { cx: C, cy: C, r, ...thin, stroke: "currentColor" }, svg));
  // coil spokes
  for (let i = 0; i < 10; i++) {
    const a = i * 36 + (variant === 2 ? 18 : 0);
    const [x0, y0] = polar(C, C, 100, a - 10);
    const [x1, y1] = polar(C, C, 100, a + 10);
    const [x2, y2] = polar(C, C, 146, a + 7);
    const [x3, y3] = polar(C, C, 146, a - 7);
    el("polygon", {
      points: `${x0},${y0} ${x1},${y1} ${x2},${y2} ${x3},${y3}`,
      fill: "none", stroke: "currentColor", "stroke-width": 0.8,
    }, svg);
  }
  // dimension arc + leader lines (draftsman detail)
  el("path", { d: arcPath(C, C, 186, -40, 30), stroke: "currentColor", ...thin }, svg);
  for (const a of [-40, 30]) {
    const [x0, y0] = polar(C, C, 150, a);
    const [x1, y1] = polar(C, C, 192, a);
    el("line", { x1: x0, y1: y0, x2: x1, y2: y1, stroke: "currentColor", "stroke-width": 0.8 }, svg);
  }
  const [tx, ty] = polar(C, C, 196, -5);
  const label = el("text", {
    x: tx, y: ty, fill: "currentColor", "font-size": 9,
    "font-family": "Consolas, monospace",
  }, svg);
  label.textContent = variant === 2 ? "MK-III / 7.2GJ" : "Ø 146.0";
  // crosshairs
  el("line", { x1: C - 180, y1: C, x2: C + 180, y2: C, stroke: "currentColor", "stroke-width": 0.4, "stroke-dasharray": "10 6 2 6" }, svg);
  el("line", { x1: C, y1: C - 180, x2: C, y2: C + 180, stroke: "currentColor", "stroke-width": 0.4, "stroke-dasharray": "10 6 2 6" }, svg);
}

/* ────────────────────────────────────────────
   Operator greeting → boot sequence
   ──────────────────────────────────────────── */
const BOOT_LINES = [
  "STARK INDUSTRIES UNIFIED OS  //  BUILD 42.0.7",
  "> initializing arc reactor interface .......... [OK]",
  "> loading neural heuristics ................... [OK]",
  "> mounting sensor arrays ...................... [OK]",
  "> calibrating holographic emitters ............ [OK]",
  "> establishing uplink :5000 ................... [OK]",
  "> voice synthesis module ...................... [OK]",
  "> all systems nominal",
];

/* split text into per-letter spans with a stagger delay */
function splitLetters(node, text, stepMs, baseDelayMs = 0) {
  node.innerHTML = "";
  [...text].forEach((ch, i) => {
    const s = document.createElement("span");
    s.textContent = ch === " " ? " " : ch;
    s.style.animationDelay = `${baseDelayMs + i * stepMs}ms, ${2200 + i * 137}ms`;
    node.appendChild(s);
  });
}

/* speak the greeting: backend Gemini TTS first, speechSynthesis fallback */
async function speakGreeting(text) {
  try {
    const r = await fetch(`${API}/api/greet/tts?text=${encodeURIComponent(text)}`);
    if (!r.ok) throw new Error("tts " + r.status);
    const audio = new Audio(URL.createObjectURL(await r.blob()));
    audio.volume = 0.9;
    await audio.play();
    return;
  } catch { /* fall through */ }
  try {
    const u = new SpeechSynthesisUtterance(text);
    u.rate = 0.95; u.pitch = 0.8;
    const voices = speechSynthesis.getVoices();
    u.voice = voices.find((v) => /en[-_](GB|UK)/i.test(v.lang) && /male|george|ryan/i.test(v.name))
           || voices.find((v) => /en[-_]GB/i.test(v.lang)) || null;
    speechSynthesis.speak(u);
  } catch { /* silent greeting */ }
}

async function greetingSequence() {
  const qs = new URLSearchParams(location.search);
  if (qs.has("noboot") || qs.has("nogreet")) {
    $("greet-screen").classList.add("off");
    return;
  }
  // who just logged in
  let name = "SIR";
  try {
    const s = await (await fetch(`${API}/api/face/status`)).json();
    if (s.user) name = String(s.user).toUpperCase();
  } catch { /* backend warming up — greet generically */ }

  splitLetters($("greet-name"), name, 90, 780);
  speakGreeting(`Welcome back, ${name.toLowerCase()}. All systems are online and at your command.`);

  // a personalized hint if the insight engine has one
  try {
    const r = await (await fetch(`${API}/api/suggestions`)).json();
    if (r.suggestions?.length) $("greet-hint").textContent = "› " + r.suggestions[0];
  } catch { /* optional */ }

  await sleep(4600);
  $("greet-screen").classList.add("fade");
  setTimeout(() => $("greet-screen").remove(), 1000);
}

async function bootSequence() {
  if (new URLSearchParams(location.search).has("noboot")) {
    $("boot-screen").remove();
    $("hud").classList.remove("hidden");
    setMode("ONLINE");
    return;
  }
  await greetingSequence();
  splitLetters($("boot-title"), "J.A.R.V.I.S.", 70, 250);
  const log = $("boot-log");
  for (const line of BOOT_LINES) {
    const div = document.createElement("div");
    div.innerHTML = line.replace("[OK]", '<span class="ok">[OK]</span>');
    log.appendChild(div);
    await sleep(170);
  }
  await sleep(2400);
  $("boot-screen").classList.add("fade");
  $("hud").classList.remove("hidden");
  setMode("ONLINE");
  procLog("J.A.R.V.I.S. interface rendered", true);
  setTimeout(() => $("boot-screen").remove(), 1500);
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/* ────────────────────────────────────────────
   Clock
   ──────────────────────────────────────────── */
function tickClock() {
  const now = new Date();
  const t = now.toLocaleTimeString("en-GB");
  $("clock-time").textContent = t;
  $("core-time-mini").textContent = t;
  $("clock-date").textContent = now
    .toLocaleDateString("en-GB", { weekday: "long", day: "2-digit", month: "long", year: "numeric" })
    .toUpperCase();
}

/* ────────────────────────────────────────────
   Gauges + stats
   ──────────────────────────────────────────── */
const GAUGE_CIRC = 2 * Math.PI * 48;

function buildGauges() {
  document.querySelectorAll(".gauge svg").forEach((svg) => {
    el("circle", { cx: 60, cy: 60, r: 48, class: "track" }, svg);
    const f = el("circle", {
      cx: 60, cy: 60, r: 48, class: "fill",
      "stroke-dasharray": GAUGE_CIRC,
      "stroke-dashoffset": GAUGE_CIRC,
      transform: "rotate(-90 60 60)",
    }, svg);
    svg.parentElement._fill = f;
  });
}

function setGauge(id, pct) {
  const g = document.querySelector(`.gauge[data-id="${id}"]`);
  if (!g) return;
  g._fill.setAttribute("stroke-dashoffset", GAUGE_CIRC * (1 - pct / 100));
  g._fill.classList.toggle("warn", pct >= 70 && pct < 90);
  g._fill.classList.toggle("crit", pct >= 90);
  g.querySelector(".g-val").textContent = Math.round(pct) + "%";
}

function fmtUptime(s) {
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  return d > 0 ? `${d}d ${h}h ${m}m` : `${h}h ${m}m`;
}

let statsOnline = false;
async function pollStats() {
  try {
    const r = await fetch(`${API}/api/system/stats`, { signal: AbortSignal.timeout(1800) });
    const s = await r.json();
    setGauge("cpu", s.cpu);
    setGauge("mem", s.mem_percent);
    setGauge("disk", s.disk_percent);
    $("st-up").textContent   = s.net_up_kbps.toFixed(1) + " KB/s";
    $("st-down").textContent = s.net_down_kbps.toFixed(1) + " KB/s";
    $("st-ram").textContent  = `${s.mem_used_gb.toFixed(1)} / ${s.mem_total_gb.toFixed(1)} GB`;
    $("st-uptime").textContent = fmtUptime(s.uptime_sec);
    $("st-power").textContent = s.battery_percent != null
      ? `${s.battery_percent}%${s.on_ac ? " ⚡AC" : " BATT"}` : "AC LINE";
    if (!statsOnline) { statsOnline = true; procLog("telemetry link established", true); }
  } catch {
    if (statsOnline || statsOnline === false) statsOnline = null;
    // simulated idle motion so the HUD never looks dead
    setGauge("cpu", 4 + Math.random() * 6);
    setGauge("mem", 38 + Math.random() * 3);
    setGauge("disk", 61);
  }
}

/* ────────────────────────────────────────────
   Process log (right column)
   ──────────────────────────────────────────── */
function procLog(text, highlight = false) {
  const log = $("proc-log");
  const div = document.createElement("div");
  const ts = new Date().toLocaleTimeString("en-GB");
  div.innerHTML = `<span class="t">${ts}</span><span class="${highlight ? "hl" : ""}"></span>`;
  div.lastChild.textContent = text;
  log.appendChild(div);
  while (log.childElementCount > 80) log.firstChild.remove();
  log.scrollTop = log.scrollHeight;
}

/* ────────────────────────────────────────────
   Mode / status
   ──────────────────────────────────────────── */
function setMode(mode) {
  $("core-mode").textContent = mode;
  $("sys-status").textContent = mode;
  $("hud").classList.toggle("processing", mode === "PROCESSING");
  $("wf-label").textContent = mode === "PROCESSING" ? "SIGNAL ACTIVE" : "AUDIO IDLE";
}

/* ────────────────────────────────────────────
   Waveform
   ──────────────────────────────────────────── */
function buildWaveform() {
  const bars = document.querySelector(".wf-bars");
  for (let i = 0; i < 48; i++) bars.appendChild(document.createElement("span"));
  setInterval(() => {
    const active = $("hud").classList.contains("processing") || window._speaking;
    for (const b of bars.children) {
      b.style.height = active
        ? 12 + Math.random() * 75 + "%"
        : 4 + Math.random() * 8 + "%";
    }
  }, 110);
}

/* ────────────────────────────────────────────
   Chat — websocket to orchestrator
   ──────────────────────────────────────────── */
let ws = null, msgCount = 0, reconnectDelay = 2000;

function connectChat() {
  try { ws = new WebSocket(`${WS}/ws/chat`); } catch { return scheduleReconnect(); }

  ws.onopen = () => {
    reconnectDelay = 2000;
    $("link-dot").className = "dot dot-on";
    $("link-status").textContent = "LINK: SECURE";
    procLog("uplink established — /ws/chat", true);
  };
  ws.onclose = () => {
    $("link-dot").className = "dot dot-off";
    $("link-status").textContent = "LINK: OFFLINE";
    scheduleReconnect();
  };
  ws.onerror = () => ws.close();

  ws.onmessage = (ev) => {
    let msg;
    try { msg = JSON.parse(ev.data); } catch { return; }
    switch (msg.type) {
      case "jarvis":
        setMode("ONLINE");
        addMessage("jarvis", msg.content);
        break;
      case "think":
        procLog(msg.content.trim());
        break;
      case "status":
        setMode(msg.content.includes("PROCESS") ? "PROCESSING" : "ONLINE");
        break;
      case "image":
        addImage(msg.content);
        break;
      case "transcript":
        // live voice conversation (Gemini Live) — mirror into COMMS
        addMessage(msg.role === "user" ? "user" : "jarvis", msg.content, true);
        break;
      case "speaking":
        setSpeaking(!!msg.content);
        break;
      case "open_page":
        openPage(String(msg.content || ""));
        break;
      case "confirm":
        showConfirm(msg.id, msg.content);
        break;
      case "choice":
        showChoice(msg);
        break;
      case "choice_close":
        hideChoice();
        break;
      case "video_progress":
        updateVideoProgress(msg);
        break;
      case "video_ready":
        addVideoCard(msg);
        break;
      case "music_progress":
        updateVideoProgress(msg, "music");
        break;
      case "music_ready":
        addMusicCard(msg);
        break;
    }
  };
}

/* ── Video engine chooser popup ── */
let _choiceTimer = null;
function showChoice(msg) {
  const ov = $("choice-overlay");
  $("choice-text").textContent = msg.content || "Select an option:";
  const box = $("choice-options");
  box.innerHTML = "";
  for (const opt of msg.options || []) {
    const b = document.createElement("button");
    b.className = "choice-opt";
    const label = document.createElement("div");
    label.className = "co-label";
    label.textContent = (opt.label || opt.value || "").toUpperCase();
    const desc = document.createElement("div");
    desc.className = "co-desc";
    desc.textContent = opt.desc || "";
    b.append(label, desc);
    b.onclick = () => respondChoice(msg.id, opt.value);
    box.appendChild(b);
  }
  ov.classList.remove("hidden");
  procLog("engine selection requested", true);

  // countdown bar mirrors the backend timeout (defaults to 60s)
  const bar = $("choice-bar");
  const total = (msg.timeout || 60) * 1000;
  bar.style.transition = "none"; bar.style.width = "100%";
  const start = performance.now();
  clearInterval(_choiceTimer);
  requestAnimationFrame(() => { bar.style.transition = "width 0.1s linear"; });
  _choiceTimer = setInterval(() => {
    const left = Math.max(0, 1 - (performance.now() - start) / total);
    bar.style.width = (left * 100) + "%";
    if (left <= 0) hideChoice();
  }, 100);
}
function respondChoice(id, value) {
  hideChoice();
  procLog(`engine selected » ${value}`, true);
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: "choice_response", id, value }));
  }
}
function hideChoice() {
  clearInterval(_choiceTimer);
  $("choice-overlay").classList.add("hidden");
}

/* ── Video generation progress bar (top of GUI) ── */
let _vpHideTimer = null;
function updateVideoProgress(msg, kind) {
  const wrap = $("video-progress");
  const pct = Math.max(0, Math.min(100, msg.percent || 0));
  wrap.classList.remove("hidden");
  clearTimeout(_vpHideTimer);
  $("vp-fill").style.width = pct + "%";
  $("vp-pct").textContent = Math.round(pct) + "%";
  if (msg.label) $("vp-label").textContent = msg.label;
  if (msg.engine) $("vp-engine").textContent = msg.engine.toUpperCase();
  if (pct >= 100) {
    procLog(kind === "music" ? "track render complete" : "video render complete", true);
    _vpHideTimer = setTimeout(() => wrap.classList.add("hidden"), 3500);
  }
}

/* ── Inline clickable video preview card in chat ── */
function addVideoCard(msg) {
  msgCount++;
  $("comms-count").textContent = `${msgCount} MSG`;
  const log = $("chat-log");
  const div = document.createElement("div");
  div.className = "msg jarvis";

  const meta = document.createElement("div");
  meta.className = "meta";
  const ts = new Date().toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  meta.textContent = `J.A.R.V.I.S. · ${ts} · 🎬 VIDEO`;

  const card = document.createElement("div");
  card.className = "video-card";
  const vid = document.createElement("video");
  vid.src = `${API}${msg.url}`;
  vid.preload = "metadata";
  vid.playsInline = true;
  const play = document.createElement("div");
  play.className = "vc-play";
  play.textContent = "▶";
  const title = document.createElement("div");
  title.className = "vc-title";
  title.textContent = (msg.title || msg.filename || "GENERATED VIDEO").toUpperCase();
  card.append(vid, play, title);

  card.onclick = () => {
    if (vid.paused) {
      vid.controls = true;
      card.classList.add("playing");
      vid.play().catch(() => {});
    }
  };
  vid.onpause = () => { if (vid.currentTime === 0 || vid.ended) card.classList.remove("playing"); };
  vid.onended = () => card.classList.remove("playing");

  div.append(meta, card);
  log.appendChild(div);
  log.scrollTop = log.scrollHeight;
  procLog(`video ready » ${msg.filename || msg.url}`, true);
}

/* ── Inline playable track card in chat (local music generation) ── */
function addMusicCard(msg) {
  msgCount++;
  $("comms-count").textContent = `${msgCount} MSG`;
  const log = $("chat-log");
  const div = document.createElement("div");
  div.className = "msg jarvis";

  const meta = document.createElement("div");
  meta.className = "meta";
  const ts = new Date().toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  meta.textContent = `J.A.R.V.I.S. · ${ts} · 🎵 TRACK`;

  const card = document.createElement("div");
  card.className = "audio-card";

  const head = document.createElement("div");
  head.className = "ac-head";
  const title = document.createElement("b");
  title.textContent = (msg.title || msg.filename || "GENERATED TRACK").toUpperCase();
  const tag = document.createElement("span");
  tag.className = "ac-tag";
  tag.textContent = (msg.engine === "acestep" ? "ACE-STEP" : "SAO SMALL")
    + (msg.elapsed ? ` · ${Math.round(msg.elapsed)}s` : "");
  head.append(title, tag);

  /* animated bars pulse only while the track is actually playing */
  const viz = document.createElement("div");
  viz.className = "ac-viz";
  for (let i = 0; i < 28; i++) {
    const b = document.createElement("i");
    b.style.animationDelay = (i * 0.055).toFixed(2) + "s";
    viz.appendChild(b);
  }

  const audio = document.createElement("audio");
  audio.src = `${API}${msg.url}`;
  audio.controls = true;
  audio.preload = "metadata";
  audio.className = "ac-audio";
  audio.onplay = () => card.classList.add("playing");
  audio.onpause = () => card.classList.remove("playing");
  audio.onended = () => card.classList.remove("playing");

  card.append(head, viz, audio);

  if (msg.lyrics) {
    const toggle = document.createElement("button");
    toggle.className = "ac-lyr-btn";
    toggle.textContent = "▾ LYRICS";
    const lyr = document.createElement("pre");
    lyr.className = "ac-lyrics hidden";
    lyr.textContent = msg.lyrics;
    toggle.onclick = () => {
      const open = lyr.classList.toggle("hidden");
      toggle.textContent = open ? "▾ LYRICS" : "▴ LYRICS";
    };
    card.append(toggle, lyr);
  }

  div.append(meta, card);
  log.appendChild(div);
  log.scrollTop = log.scrollHeight;
  procLog(`track ready » ${msg.filename || msg.url}`, true);
}

/* ── permission confirm dialog for computer-use ── */
let _confirmTimer = null;
function showConfirm(id, text) {
  const ov = $("confirm-overlay");
  $("confirm-text").textContent = text;
  ov.classList.remove("hidden");
  setMode("PROCESSING");

  const bar = $("confirm-bar");
  bar.style.transition = "none"; bar.style.width = "100%";
  const total = 45000; const start = performance.now();
  clearInterval(_confirmTimer);
  requestAnimationFrame(() => { bar.style.transition = "width 0.1s linear"; });
  _confirmTimer = setInterval(() => {
    const left = Math.max(0, 1 - (performance.now() - start) / total);
    bar.style.width = (left * 100) + "%";
    if (left <= 0) respondConfirm(id, false);
  }, 100);

  const send = (approved) => respondConfirm(id, approved);
  $("confirm-allow").onclick = () => send(true);
  $("confirm-deny").onclick = () => send(false);
}
function respondConfirm(id, approved) {
  clearInterval(_confirmTimer);
  $("confirm-overlay").classList.add("hidden");
  procLog(approved ? "action AUTHORIZED" : "action DENIED", true);
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: "confirm_response", id, approved }));
  }
}

function setSpeaking(on) {
  window._speaking = on;
  $("hud").classList.toggle("speaking", on);
  if (on) {
    $("wf-label").textContent = "JARVIS SPEAKING";
    $("core-mode").textContent = "SPEAKING";
  } else if (!$("hud").classList.contains("processing")) {
    $("wf-label").textContent = "AUDIO IDLE";
    $("core-mode").textContent = "ONLINE";
  }
}

/* open a sub-HUD window (pywebview shell) or tab (browser/cast mode) */
function openPage(spec) {
  const [page, query] = spec.split("?");
  procLog(`opening module » ${page}`, true);
  if (page === "maps") mapHandoff();
  if (window.pywebview?.api?.open_page) {
    window.pywebview.api.open_page(page, query || "");
  } else {
    const files = { code: "code.html", camera: "camera.html", xray: "xray.html", portal: "portal.html", idscan: "idscan.html", connectors: "connectors.html",
                    reminders: "reminders.html", automations: "automations.html",
                    viewer3d: "viewer3d.html", maps: "maps.html",
                    music: "music.html", dashboard: "/" };
    const f = files[page];
    if (f) window.open(f === "/" ? `${API}/` : f + (query ? "?" + query : ""), "_blank");
  }
}

/* The arc-reactor "hands off" to the maps window: it shrinks and flies
   toward the lower-right, where the map window's own orb picks it up and
   parks in that window's bottom-right corner. Two windows, one gesture. */
let _handoffTimer = null;
function mapHandoff() {
  const stage = $("core-stage");
  if (!stage) return;
  clearTimeout(_handoffTimer);
  stage.classList.add("handoff");
  $("core-mode").textContent = "MAP LINK";
  _handoffTimer = setTimeout(() => {
    stage.classList.remove("handoff");
    $("core-mode").textContent = window._speaking ? "SPEAKING" : "ONLINE";
  }, 2200);
}

function scheduleReconnect() {
  setTimeout(connectChat, reconnectDelay);
  reconnectDelay = Math.min(reconnectDelay * 1.6, 20000);
}

function sendCommand() {
  const input = $("cmd-input");
  const text = input.value.trim();
  if (!text) return;
  input.value = "";
  addMessage("user", text);
  setMode("PROCESSING");
  procLog(`tx » ${text.slice(0, 48)}`);
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: "user", content: text }));
  } else {
    addMessage("jarvis", "Uplink offline, sir. The backend on port 5000 is not responding — launch JARVIS core and I will reconnect automatically.");
    setMode("ONLINE");
  }
}

function addMessage(role, text, isVoice = false) {
  msgCount++;
  $("comms-count").textContent = `${msgCount} MSG`;
  const log = $("chat-log");
  const div = document.createElement("div");
  div.className = `msg ${role}`;
  const ts = new Date().toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  const meta = document.createElement("div");
  meta.className = "meta";
  const tag = isVoice ? " · ◉ VOICE" : "";
  meta.textContent = (role === "user" ? `YOU · ${ts}` : `J.A.R.V.I.S. · ${ts}`) + tag;
  const body = document.createElement("div");
  body.className = "body";
  div.append(meta, body);
  log.appendChild(div);

  if (role === "jarvis") typewrite(body, text);
  else body.textContent = text;
  log.scrollTop = log.scrollHeight;
}

function addImage(b64) {
  const log = $("chat-log");
  const div = document.createElement("div");
  div.className = "msg jarvis";
  const img = document.createElement("img");
  img.src = `data:image/png;base64,${b64}`;
  div.appendChild(img);
  log.appendChild(div);
  log.scrollTop = log.scrollHeight;
}

async function typewrite(node, text) {
  window._speaking = true;
  const caret = document.createElement("span");
  caret.className = "caret";
  node.after(caret);
  const step = Math.max(1, Math.floor(text.length / 220)); // long replies type faster
  for (let i = 0; i < text.length; i += step) {
    node.textContent = text.slice(0, i + step);
    node.closest("#chat-log").scrollTop = 1e9;
    await sleep(12);
  }
  node.textContent = text;
  caret.remove();
  window._speaking = false;
}

/* ────────────────────────────────────────────
   Model selector + mic toggle
   ──────────────────────────────────────────── */
async function initModels() {
  try {
    const r = await fetch(`${API}/api/models`, { signal: AbortSignal.timeout(3000) });
    const data = await r.json();
    const sel = $("model-select");
    sel.innerHTML = "";
    for (const m of data.chat || []) {
      const opt = document.createElement("option");
      opt.value = m;
      opt.textContent = m.length > 30 ? m.slice(0, 28) + "…" : m;
      if (m === data.active) opt.selected = true;
      sel.appendChild(opt);
    }
    sel.onchange = async () => {
      try {
        await fetch(`${API}/api/models/select`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ model: sel.value }),
        });
        procLog(`brain model » ${sel.value}`, true);
      } catch { procLog("model switch failed"); }
    };
  } catch {
    setTimeout(initModels, 5000); // backend not up yet — retry
  }
}

let micMuted = false;
async function initMic() {
  try {
    const r = await fetch(`${API}/api/voice/status`, { signal: AbortSignal.timeout(3000) });
    const s = await r.json();
    const btn = $("mic-btn");
    if (!s.enabled) {
      btn.textContent = "🎙 OFF";
      btn.classList.add("muted");
      btn.title = "Voice not connected (start without --no-voice)";
      return;
    }
    micMuted = !!s.muted;
    renderMic();
    btn.onclick = async () => {
      micMuted = !micMuted;
      renderMic();
      try {
        await fetch(`${API}/api/voice/mute`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ muted: micMuted }),
        });
        procLog(micMuted ? "microphone muted" : "microphone live", true);
      } catch {}
    };
  } catch {
    setTimeout(initMic, 5000);
  }
}
function renderMic() {
  const btn = $("mic-btn");
  btn.classList.toggle("muted", micMuted);
  btn.classList.toggle("live", !micMuted);
  btn.textContent = micMuted ? "🎙 MUTED" : "🎙 LIVE";
}

/* ────────────────────────────────────────────
   Init
   ──────────────────────────────────────────── */
window.addEventListener("DOMContentLoaded", () => {
  buildRings();
  buildBlueprint($("blueprint-left"), 1);
  buildBlueprint($("blueprint-right"), 2);
  buildGauges();
  buildWaveform();
  tickClock();
  setInterval(tickClock, 1000);
  pollStats();
  setInterval(pollStats, 2000);
  connectChat();
  bootSequence();
  initModels();
  initMic();

  $("cmd-send").addEventListener("click", sendCommand);
  $("cmd-input").addEventListener("keydown", (e) => {
    if (e.key === "Enter") sendCommand();
  });

  // window controls (pywebview shell) — Esc only closes the MORE menu
  $("win-min").addEventListener("click", () => window.pywebview?.api?.minimize());
  $("win-close").addEventListener("click", () => window.pywebview?.api?.quit());
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") $("more-menu").classList.add("hidden-menu");
  });

  // MORE menu
  const menu = $("more-menu");
  $("more-btn").addEventListener("click", (e) => {
    e.stopPropagation();
    menu.classList.toggle("hidden-menu");
  });
  document.addEventListener("click", () => menu.classList.add("hidden-menu"));
  menu.querySelectorAll(".mm-item").forEach((item) => {
    item.addEventListener("click", () => {
      menu.classList.add("hidden-menu");
      openPage(item.dataset.page);
    });
  });
  // keep focus on the command line, like a proper console
  document.addEventListener("click", (e) => {
    const t = e.target;
    if (!window.getSelection().toString() &&
        !["INPUT", "SELECT", "OPTION", "BUTTON"].includes(t.tagName) &&
        !t.closest("#more-menu")) {
      $("cmd-input").focus();
    }
  });
  $("cmd-input").focus();
});
