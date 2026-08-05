"""
Cinematic boot intro for J.A.R.V.I.S.

A fullscreen overlay that plays once before the main HUB is revealed.
Pure-tkinter Canvas animation (no extra deps) tuned to match the app's
tactical HUD palette: deep navy + hyper-cyan, Iron-Man arc-reactor vibe.

Usage:
    intro = CinematicIntro(parent_window, on_complete=callback)
    intro.start()   # call once the window is mapped

The overlay covers the whole parent window, runs its timeline, then fades
out and calls `on_complete`. A click or any key skips straight to the end.
"""

import math
import random
import time
import tkinter as tk

# --- Palette (mirrors ui/jarvis_gui.py) ---
BG_COLOR = "#020617"        # Deepest navy
ACCENT_COLOR = "#22D3EE"    # Hyper cyan
GLOW_COLOR = "#0891B2"      # Dim cyan
DEEP_GLOW = "#0E7490"       # Deeper cyan
TEXT_COLOR = "#F8FAFC"
MUTED_TEXT = "#475569"
CAUTION_COLOR = "#F59E0B"
SUCCESS_COLOR = "#10B981"


def _hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _rgb_to_hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(c))) for c in rgb)


def _blend(c1, c2, t):
    """Linear blend between two hex colours. t=0 -> c1, t=1 -> c2."""
    t = max(0.0, min(1.0, t))
    a, b = _hex_to_rgb(c1), _hex_to_rgb(c2)
    return _rgb_to_hex(tuple(a[i] + (b[i] - a[i]) * t for i in range(3)))


def _fade(color, alpha):
    """Fake alpha by blending a colour toward the background. alpha in [0,1]."""
    return _blend(BG_COLOR, color, alpha)


def _ease_out(t):
    return 1 - (1 - t) ** 3


def _ease_in_out(t):
    return 0.5 * (1 - math.cos(math.pi * max(0.0, min(1.0, t))))


# Boot diagnostic lines: (start_time_s, label, status_color)
BOOT_LINES = [
    (0.4, "INITIALIZING NEURAL CORE",        ACCENT_COLOR),
    (0.9, "MOUNTING COGNITIVE MATRIX",       ACCENT_COLOR),
    (1.4, "CALIBRATING SENSOR ARRAY",        ACCENT_COLOR),
    (1.9, "SYNCING VOICE SYNTHESIS",         ACCENT_COLOR),
    (2.4, "ESTABLISHING SECURE UPLINK",      ACCENT_COLOR),
    (2.9, "LOADING ASSISTANT PROTOCOLS",     ACCENT_COLOR),
]

TITLE = "JARVIS"
SUBTITLE = "JUST  A  RATHER  VERY  INTELLIGENT  SYSTEM"

# Total runtime of the sequence (seconds) before auto fade-out.
DURATION = 6.0
FADE_OUT_AT = 5.2


class CinematicIntro(tk.Canvas):
    def __init__(self, parent, on_complete=None):
        super().__init__(parent, bg=BG_COLOR, highlightthickness=0, bd=0)
        self.parent = parent
        self.on_complete = on_complete
        self._start = None
        self._running = False
        self._done = False
        self._particles = []
        self._stars = []
        self._frame_ms = 16  # ~60 fps target

        self.place(relx=0, rely=0, relwidth=1, relheight=1)
        # Created last + placed => already topmost. Raise among siblings via the
        # global Tk command (Canvas.lift/tkraise are overridden to mean tag_raise).
        try:
            self.tk.call("raise", self._w)
        except tk.TclError:
            pass

        # Skip on interaction.
        self.bind("<Button-1>", lambda e: self._finish())
        self.focus_set()
        self.bind("<Key>", lambda e: self._finish())

    # ------------------------------------------------------------------ #
    def start(self):
        # Defer until the canvas actually has a size.
        self.update_idletasks()
        w = self.winfo_width()
        if w <= 1:
            self.after(30, self.start)
            return
        self._init_field()
        self._start = time.perf_counter()
        self._running = True
        self._tick()

    def _init_field(self):
        w, h = self.winfo_width(), self.winfo_height()
        cx, cy = w / 2, h / 2
        # Converging energy particles that fall into the core.
        self._particles = []
        for _ in range(120):
            ang = random.uniform(0, 2 * math.pi)
            rad = random.uniform(0.45, 1.1) * max(w, h) / 2
            self._particles.append({
                "ang": ang,
                "r0": rad,
                "speed": random.uniform(0.55, 1.0),
                "delay": random.uniform(0.0, 1.2),
                "size": random.uniform(1.0, 2.6),
                "twist": random.uniform(-0.5, 0.5),
            })
        # Faint starfield / data motes.
        self._stars = []
        for _ in range(90):
            self._stars.append({
                "x": random.uniform(0, w),
                "y": random.uniform(0, h),
                "p": random.uniform(0, 2 * math.pi),
                "s": random.uniform(0.6, 1.8),
                "f": random.uniform(0.6, 1.6),
            })

    # ------------------------------------------------------------------ #
    def _tick(self):
        if not self._running:
            return
        t = time.perf_counter() - self._start

        if t >= FADE_OUT_AT and not self._done:
            self._begin_fade_out()
            return

        try:
            self._draw(t)
        except tk.TclError:
            return  # window torn down

        self.after(self._frame_ms, self._tick)

    # ------------------------------------------------------------------ #
    def _draw(self, t):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        cx, cy = w / 2, h * 0.42
        core_r = min(w, h) * 0.16

        self._draw_starfield(t, w, h)
        self._draw_grid(t, w, h, cx, cy)
        self._draw_particles(t, cx, cy)
        self._draw_rings(t, cx, cy, core_r)
        self._draw_core(t, cx, cy, core_r)
        self._draw_sweep(t, w, h, cx, cy, core_r)
        self._draw_boot_text(t, w, h)
        self._draw_title(t, w, h, cy + core_r)
        self._draw_corners(t, w, h)

    # ------------------------------------------------------------------ #
    def _draw_starfield(self, t, w, h):
        intro = _ease_out(min(1.0, t / 1.2))
        for s in self._stars:
            tw = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * s["f"] * 2.2 + s["p"]))
            a = tw * intro * 0.5
            if a <= 0.02:
                continue
            col = _fade(ACCENT_COLOR, a)
            r = s["s"]
            self.create_oval(s["x"] - r, s["y"] - r, s["x"] + r, s["y"] + r,
                             fill=col, outline="")

    def _draw_grid(self, t, w, h, cx, cy):
        # Perspective floor grid fading in, gives depth.
        appear = _ease_out(min(1.0, max(0.0, (t - 0.2) / 1.3)))
        if appear <= 0.02:
            return
        base = _fade(DEEP_GLOW, 0.18 * appear)
        horizon = h * 0.78
        # Horizontal receding lines.
        for i in range(1, 9):
            f = i / 9.0
            y = horizon + (h - horizon) * (f ** 1.8)
            a = (1 - f) * 0.22 * appear
            self.create_line(0, y, w, y, fill=_fade(DEEP_GLOW, a), width=1)
        # Vertical converging lines toward a vanishing point.
        vp_x = cx
        for i in range(-7, 8):
            x_bottom = cx + i * (w / 12)
            a = (1 - abs(i) / 8.0) * 0.18 * appear
            self.create_line(vp_x, horizon, x_bottom, h,
                             fill=_fade(DEEP_GLOW, a), width=1)

    def _draw_particles(self, t, cx, cy):
        for p in self._particles:
            lt = t - p["delay"]
            if lt <= 0:
                continue
            # Progress from outer radius to the core.
            prog = _ease_in_out(min(1.0, lt * p["speed"] * 0.5))
            r = p["r0"] * (1 - prog)
            ang = p["ang"] + p["twist"] * prog * 4
            x = cx + math.cos(ang) * r
            y = cy + math.sin(ang) * r
            # Brighten as it nears the core, then wink out.
            a = (0.15 + 0.85 * prog) * (1 - prog ** 6)
            if a <= 0.02:
                continue
            col = _blend(GLOW_COLOR, TEXT_COLOR, prog)
            sz = p["size"] * (0.6 + prog)
            self.create_oval(x - sz, y - sz, x + sz, y + sz,
                             fill=_fade(col, a), outline="")

    def _draw_rings(self, t, cx, cy, core_r):
        # Concentric tactical rings spin up around the core.
        spin = _ease_out(min(1.0, max(0.0, (t - 0.8) / 1.6)))
        if spin <= 0.02:
            return

        rings = [
            (1.55, 22, 0.45,  ACCENT_COLOR, 60),
            (1.95, -16, 0.30, GLOW_COLOR,   40),
            (2.45, 30, 0.22,  DEEP_GLOW,    24),
            (3.05, -12, 0.16, GLOW_COLOR,   12),
        ]
        for radius_mul, speed, base_a, color, segments in rings:
            r = core_r * radius_mul * (0.4 + 0.6 * spin)
            a = base_a * spin
            rot = t * speed
            # Dashed arc segments to read as a HUD reticle.
            seg_span = 360 / segments
            gap = seg_span * 0.45
            for k in range(segments):
                start = rot + k * seg_span
                # Pulse brightness around the ring.
                pulse = 0.5 + 0.5 * math.sin(math.radians(start * 3) + t * 3)
                col = _fade(color, a * (0.4 + 0.6 * pulse))
                self.create_arc(cx - r, cy - r, cx + r, cy + r,
                                start=start, extent=seg_span - gap,
                                style=tk.ARC, outline=col, width=2)

        # Three bold rotating "lock" arcs (targeting reticle).
        if spin > 0.5:
            la = (spin - 0.5) / 0.5
            rr = core_r * 1.25
            for k in range(3):
                start = -t * 45 + k * 120
                self.create_arc(cx - rr, cy - rr, cx + rr, cy + rr,
                                start=start, extent=46,
                                style=tk.ARC,
                                outline=_fade(ACCENT_COLOR, 0.7 * la),
                                width=3)

    def _draw_core(self, t, cx, cy, core_r):
        # Arc-reactor core: ignites, breathes, flares at lock.
        ignite = _ease_out(min(1.0, t / 0.9))
        if ignite <= 0.01:
            return
        breathe = 0.5 + 0.5 * math.sin(t * 2.4)
        # Layered glow halo (no real alpha, so stack fading rings).
        layers = 14
        for i in range(layers, 0, -1):
            f = i / layers
            rr = core_r * (0.5 + 1.4 * f) * ignite
            a = (1 - f) * 0.10 * ignite * (0.85 + 0.15 * breathe)
            self.create_oval(cx - rr, cy - rr, cx + rr, cy + rr,
                             fill=_fade(ACCENT_COLOR, a), outline="")
        # Solid inner core.
        rr = core_r * 0.42 * ignite
        self.create_oval(cx - rr, cy - rr, cx + rr, cy + rr,
                         fill=_blend(ACCENT_COLOR, TEXT_COLOR, 0.35 * breathe),
                         outline=_fade(TEXT_COLOR, 0.6), width=1)
        # Inner triangular reactor housing (Iron-Man nod).
        if ignite > 0.6:
            ta = (ignite - 0.6) / 0.4
            tri_r = core_r * 0.62
            rot = t * 0.6
            pts = []
            for k in range(3):
                ang = rot + k * 2 * math.pi / 3 - math.pi / 2
                pts += [cx + math.cos(ang) * tri_r, cy + math.sin(ang) * tri_r]
            self.create_polygon(pts, outline=_fade(ACCENT_COLOR, 0.55 * ta),
                                fill="", width=2)
        # Bright pinpoint center.
        pr = core_r * 0.12 * ignite
        self.create_oval(cx - pr, cy - pr, cx + pr, cy + pr,
                         fill=TEXT_COLOR, outline="")

    def _draw_sweep(self, t, w, h, cx, cy, core_r):
        # Radar-style sweep line emanating from the core.
        if t < 1.2 or t > FADE_OUT_AT:
            return
        ang = -t * 90
        length = max(w, h)
        x2 = cx + math.cos(math.radians(ang)) * length
        y2 = cy + math.sin(math.radians(ang)) * length
        # Trailing faint fan.
        for i in range(6):
            a = 0.18 * (1 - i / 6)
            aa = ang + i * 5
            xx = cx + math.cos(math.radians(aa)) * length
            yy = cy + math.sin(math.radians(aa)) * length
            self.create_line(cx, cy, xx, yy, fill=_fade(ACCENT_COLOR, a), width=1)
        self.create_line(cx, cy, x2, y2, fill=_fade(ACCENT_COLOR, 0.35), width=1)

    def _draw_boot_text(self, t, w, h):
        x = w * 0.06
        y0 = h * 0.30
        lh = 26
        mono = ("Consolas", 12)
        for i, (st, label, col) in enumerate(BOOT_LINES):
            if t < st:
                continue
            lt = t - st
            full = f"{label}"
            n = int(lt / 0.018)
            shown = full[:n]
            typing = n < len(full)
            caret = "_" if (typing and int(t * 2) % 2 == 0) else ""
            y = y0 + i * lh
            self.create_text(x, y, anchor="w",
                             text=f"> {shown}{caret}",
                             fill=_fade(ACCENT_COLOR, 0.9), font=mono)
            if not typing:
                self.create_text(x + w * 0.30, y, anchor="w", text="[ OK ]",
                                 fill=SUCCESS_COLOR,
                                 font=("Consolas", 12, "bold"))

    def _draw_title(self, t, w, h, base_y):
        appear = (t - 3.0)
        if appear <= 0:
            return
        cx = w / 2
        ty = base_y + h * 0.10
        # Per-letter reveal with a slight upward slide + glow bloom.
        letters = list(TITLE)
        spacing = min(w * 0.085, 88)
        total_w = spacing * (len(letters) - 1)
        big = ("Consolas", int(min(w * 0.055, 64)), "bold")
        for i, ch in enumerate(letters):
            lt = appear - i * 0.10
            if lt <= 0:
                continue
            p = _ease_out(min(1.0, lt / 0.5))
            lx = cx - total_w / 2 + i * spacing
            ly = ty + (1 - p) * 18
            col = _blend(GLOW_COLOR, TEXT_COLOR, p)
            # Glow bloom behind each glyph.
            bloom = (0.5 + 0.5 * math.sin(t * 3 + i)) * p
            for d in (3, 2, 1):
                self.create_text(lx, ly, text=ch,
                                 fill=_fade(ACCENT_COLOR, 0.10 * bloom),
                                 font=("Consolas", big[1] + d * 2, "bold"))
            self.create_text(lx, ly, text=ch, fill=col, font=big)

        # Subtitle fades in after the wordmark settles.
        sub_p = _ease_out(min(1.0, max(0.0, (appear - 1.0) / 0.8)))
        if sub_p > 0.02:
            self.create_text(cx, ty + h * 0.085, text=SUBTITLE,
                             fill=_fade(ACCENT_COLOR, 0.65 * sub_p),
                             font=("Consolas", int(min(w * 0.011, 13))))
        # "ONLINE" stamp + underline sweep at the end.
        if appear > 1.7:
            op = _ease_out(min(1.0, (appear - 1.7) / 0.6))
            line_w = total_w * op
            ly2 = ty + h * 0.05
            self.create_line(cx - line_w / 2, ly2, cx + line_w / 2, ly2,
                             fill=_fade(ACCENT_COLOR, 0.8 * op), width=2)
            self.create_text(cx, ty + h * 0.12, text="● SYSTEM ONLINE",
                             fill=_fade(SUCCESS_COLOR, op),
                             font=("Consolas", 12, "bold"))

    def _draw_corners(self, t, w, h):
        # HUD frame brackets in the four corners.
        a = _ease_out(min(1.0, max(0.0, (t - 0.5) / 1.0)))
        if a <= 0.02:
            return
        col = _fade(ACCENT_COLOR, 0.5 * a)
        m = 26          # margin
        L = 46 * a      # bracket arm length
        corners = [
            (m, m, 1, 1), (w - m, m, -1, 1),
            (m, h - m, 1, -1), (w - m, h - m, -1, -1),
        ]
        for x, y, sx, sy in corners:
            self.create_line(x, y, x + L * sx, y, fill=col, width=2)
            self.create_line(x, y, x, y + L * sy, fill=col, width=2)
        # Thin frame border.
        self.create_rectangle(m, m, w - m, h - m, outline=_fade(DEEP_GLOW, 0.18 * a))

    # ------------------------------------------------------------------ #
    def _begin_fade_out(self):
        """White/cyan flash, then dissolve the overlay to reveal the HUB."""
        self._done = True
        self._running = False
        flash_start = time.perf_counter()
        dur = DURATION - FADE_OUT_AT

        def step():
            ft = time.perf_counter() - flash_start
            p = min(1.0, ft / dur)
            try:
                w, h = self.winfo_width(), self.winfo_height()
                self.delete("all")
                # Quick bright flash then fade the whole panel toward bg.
                flash = math.sin(min(1.0, p / 0.25) * math.pi) if p < 0.25 else 0
                if flash > 0.01:
                    self.create_rectangle(0, 0, w, h,
                                          fill=_fade(ACCENT_COLOR, flash * 0.5),
                                          outline="")
                # Collapse a bright line as the "iris" close.
                cy = h * 0.42
                half = (h * 0.5) * (1 - _ease_out(p))
                self.create_rectangle(0, cy - half, w, cy + half,
                                      fill=BG_COLOR, outline="")
                if p < 0.6:
                    self.create_line(0, cy, w, cy,
                                     fill=_fade(TEXT_COLOR, 1 - p / 0.6), width=2)
            except tk.TclError:
                return
            if p >= 1.0:
                self._finish()
            else:
                self.after(self._frame_ms, step)

        step()

    def _finish(self):
        if not self.winfo_exists():
            return
        self._running = False
        cb = self.on_complete
        self.on_complete = None
        try:
            self.destroy()
        except tk.TclError:
            pass
        if cb:
            try:
                cb()
            except Exception:
                pass


def play_intro(parent, on_complete=None):
    """Convenience: create, place, and start the intro on `parent`."""
    intro = CinematicIntro(parent, on_complete=on_complete)
    parent.after(60, intro.start)
    return intro
