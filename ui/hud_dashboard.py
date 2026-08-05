"""
S.H.I.E.L.D-OS style dashboard for J.A.R.V.I.S.

A full-window animated canvas HUD that re-creates the look of the reference
"S.H.I.E.L.D OS" desktop: a giant central arc-reactor dial, radial feature
buttons, a left quick-launch dock, a right column of weather / analog-clock /
RAM / network gauges, a bottom radar + telemetry strip, top power controls and
a big date read-out -- plus the Iron-Man "blueprint" extras (Stark Industries
wordmark, faint helmet wireframe, the circular J.A.R.V.I.S. dial widget).

Design goals / constraints honoured here:
  * No new backend behaviour. Every button calls an EXISTING gui.* method.
  * No new API calls. Gauges read psutil (already a dependency) and the clock.
  * All existing functional buttons are preserved (mapped onto the new layout).
  * Chat lives in a SEPARATE window (ui ChatWindow) opened via the CHAT button.
  * Everything decorative is animated on a single redraw loop.

The module is intentionally self-contained: `Dashboard(gui)` builds the whole
thing onto the JarvisGUI window and stores the metric/label widgets back on the
gui under their original attribute names, so the legacy `_update_metrics_loop`
keeps working untouched.
"""

import math
import time
import tkinter as tk
from datetime import datetime

import customtkinter as ctk
import psutil

# Reuse the colour helpers from the intro so blending stays consistent.
from ui.intro import _blend, _fade, _ease_out  # noqa: F401

# --- Palette (mirrors ui/jarvis_gui.py) ---
BG_COLOR = "#020617"
ACCENT_COLOR = "#22D3EE"
GLOW_COLOR = "#0891B2"
DEEP_GLOW = "#0E7490"
PANEL_BG = "#0B1220"
SECONDARY_BG = "#0F172A"
BORDER_COLOR = "#1E293B"
TEXT_COLOR = "#F8FAFC"
MUTED_TEXT = "#64748B"
CAUTION_COLOR = "#F59E0B"
SUCCESS_COLOR = "#10B981"
DANGER_COLOR = "#EF4444"

MONO = "Consolas"


# ──────────────────────────────────────────────────────────────────────────
# Small reusable styled button
# ──────────────────────────────────────────────────────────────────────────
def hud_button(parent, text, command, width=150, height=34, accent=ACCENT_COLOR,
               fg=SECONDARY_BG, size=11):
    return ctk.CTkButton(
        parent, text=text, command=command, width=width, height=height,
        fg_color=fg, hover_color=accent, text_color=accent,
        border_width=1, border_color=accent, corner_radius=4,
        font=ctk.CTkFont(family=MONO, size=size, weight="bold"),
    )


class Dashboard:
    """Builds and animates the full-window HUD on top of a JarvisGUI window."""

    def __init__(self, gui):
        self.gui = gui

        # CustomTkinter applies a DPI "widget scaling" factor to .place() coords
        # and fonts, but the plain tk.Canvas we draw on is unscaled. To keep the
        # placed widgets pixel-aligned with the canvas art we pin scaling to 1:1.
        try:
            ctk.set_widget_scaling(1.0)
            ctk.set_window_scaling(1.0)
        except Exception:
            pass

        self.widgets = []          # (widget, place_fn) pairs for re-layout
        self._last_layout = (0, 0)
        self._running = True

        # Network sampling state for the speedometers.
        try:
            self._net_prev = psutil.net_io_counters()
        except Exception:
            self._net_prev = None
        self._net_t = time.time()
        self.kbps_up = 0.0
        self.kbps_down = 0.0
        self.battery_pct = None
        self.battery_plugged = False
        self._batt_t = 0.0

        # The single animated canvas fills the whole window.
        self.canvas = tk.Canvas(gui, bg=BG_COLOR, highlightthickness=0, bd=0)
        self.canvas.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.canvas.bind("<Configure>", self._on_resize)
        self.canvas.bind("<Button-1>", self._on_canvas_click)

        self._build_widgets()

        self._t0 = time.perf_counter()
        self.gui.after(60, self._first_layout)
        self._animate()

    # ----------------------------------------------------------------- build
    def _add(self, widget, place_fn):
        """Register a widget plus a function (W,H)->dict of place kwargs."""
        self.widgets.append((widget, place_fn))

    def _build_widgets(self):
        g = self.gui
        c = self.canvas
        f = ctk.CTkFont(family=MONO, size=11, weight="bold")

        # ---- TOP: directive chips ----
        self.btn_mute = hud_button(c, "MUTE", g._action_mute, width=70, height=30)
        self._add(self.btn_mute, lambda W, H: dict(x=W * 0.30, y=18, anchor="nw"))
        self.btn_snap = hud_button(c, "SNAP", g._action_screenshot, width=70, height=30)
        self._add(self.btn_snap, lambda W, H: dict(x=W * 0.30 + 78, y=18, anchor="nw"))
        self.btn_clear = hud_button(c, "CLEAR", g._action_refresh, width=70, height=30)
        self._add(self.btn_clear, lambda W, H: dict(x=W * 0.30 + 156, y=18, anchor="nw"))

        # ---- TOP: model selectors (preserve names: model_selector / zen_selector) ----
        import config
        g.model_selector = ctk.CTkOptionMenu(
            c, values=config.AVAILABLE_MODELS, command=g._on_model_change,
            width=170, height=30, fg_color=SECONDARY_BG, button_color=PANEL_BG,
            button_hover_color=ACCENT_COLOR, dropdown_fg_color=PANEL_BG,
            dropdown_hover_color=SECONDARY_BG, dropdown_text_color=TEXT_COLOR,
            font=f, text_color=ACCENT_COLOR)
        try:
            g.model_selector.set(g.orchestrator.brain.model)
        except Exception:
            pass
        self._add(g.model_selector, lambda W, H: dict(x=W * 0.30 + 240, y=18, anchor="nw"))

        g.zen_selector = ctk.CTkOptionMenu(
            c, values=config.ZEN_MODELS or ["ZEN"], command=g._on_zen_model_change,
            width=180, height=30, fg_color=SECONDARY_BG, button_color=PANEL_BG,
            button_hover_color=ACCENT_COLOR, dropdown_fg_color=PANEL_BG,
            dropdown_hover_color=SECONDARY_BG, dropdown_text_color=TEXT_COLOR,
            font=f, text_color=ACCENT_COLOR)
        g.zen_selector.set((config.ZEN_MODELS or ["ZEN"])[0])
        self._add(g.zen_selector, lambda W, H: dict(x=W * 0.30 + 418, y=18, anchor="nw"))

        # ---- TOP-RIGHT: power controls (working, with confirmation) ----
        power = [
            ("LOCK", "lock", ACCENT_COLOR),
            ("SLEEP", "sleep", ACCENT_COLOR),
            ("RESTART", "restart", CAUTION_COLOR),
            ("SHUTDOWN", "shutdown", DANGER_COLOR),
        ]
        self._power_btns = []
        for i, (label, kind, col) in enumerate(power):
            b = hud_button(c, label, (lambda k=kind: g._power_action(k)),
                           width=86, height=30, accent=col)
            self._power_btns.append((b, i))
            self._add(b, lambda W, H, b=b, i=i: dict(
                x=W - 250 - (len(power) - i) * 92, y=18, anchor="nw"))

        # ---- LEFT: quick-launch dock ----
        launchers = [
            ("CHAT", g._open_chat_window),
            ("CONNECTORS", g._open_connections_hub),
            ("WEB DASH", g._open_web_dashboard),
            ("CAMERA", g._open_camera_hud),
            ("EYE CTRL", g._open_eye_control),
            ("CODE", g._open_code_hud),
            ("APPS", g._open_mind_control),
        ]
        self.launch_btns = []
        for i, (label, cmd) in enumerate(launchers):
            b = hud_button(c, label, cmd, width=176, height=36)
            b.configure(anchor="w")
            self.launch_btns.append(b)
            self._add(b, lambda W, H, i=i: dict(x=24, y=110 + i * 46, anchor="nw"))

        # ---- LEFT: telemetry (preserve attribute names for legacy loop) ----
        g.cpu_val = ctk.CTkLabel(c, text="0%", font=f, text_color=ACCENT_COLOR)
        g.cpu_pb = ctk.CTkProgressBar(c, progress_color=ACCENT_COLOR, height=5,
                                      fg_color=BORDER_COLOR, width=176)
        g.cpu_pb.set(0)
        g.ram_val = ctk.CTkLabel(c, text="0%", font=f, text_color=ACCENT_COLOR)
        g.ram_pb = ctk.CTkProgressBar(c, progress_color=SUCCESS_COLOR, height=5,
                                      fg_color=BORDER_COLOR, width=176)
        g.ram_pb.set(0)
        g.disk_val = ctk.CTkLabel(c, text="DISK: -- GB",
                                  font=ctk.CTkFont(family=MONO, size=10),
                                  text_color=MUTED_TEXT)
        self._add(g.cpu_val, lambda W, H: dict(x=190, y=self._tel_y(H) + 16, anchor="ne"))
        self._add(g.cpu_pb, lambda W, H: dict(x=24, y=self._tel_y(H) + 38, anchor="nw"))
        self._add(g.ram_val, lambda W, H: dict(x=190, y=self._tel_y(H) + 58, anchor="ne"))
        self._add(g.ram_pb, lambda W, H: dict(x=24, y=self._tel_y(H) + 80, anchor="nw"))
        self._add(g.disk_val, lambda W, H: dict(x=24, y=self._tel_y(H) + 96, anchor="nw"))

        # ---- CENTER: radial feature buttons flanking the dial ----
        # Left arc and right arc, 3 each = all remaining features.
        self.radial = [
            ("MAPS", g._open_maps_hud, "L", 0),
            ("REMIND", g._open_reminders, "L", 1),
            ("CRON", g._open_cron_jobs, "L", 2),
            ("CAST", g._open_bluetooth_cast, "R", 0),
            ("SCREEN", g.toggle_screen_share, "R", 1),
            ("VOICE", g._toggle_voice_mode, "R", 2),
        ]
        self.radial_btns = []
        for label, cmd, side, idx in self.radial:
            b = hud_button(c, label, cmd, width=92, height=40)
            self.radial_btns.append(b)
            self._add(b, lambda W, H, side=side, idx=idx:
                      self._radial_place(W, H, side, idx))

        # ---- CENTER: CORE_STATUS label (preserve name vortex_status) ----
        g.vortex_status = ctk.CTkLabel(
            c, text="CORE_STATUS: STABLE",
            font=ctk.CTkFont(family=MONO, size=11, weight="bold"),
            text_color=SUCCESS_COLOR, fg_color=BG_COLOR)
        self._add(g.vortex_status, lambda W, H: dict(
            x=self._cx(W), y=self._cy(H) + self._dial_r(W, H) + 92, anchor="center"))

        # ---- CENTER: quick command bar (keeps name `entry`) ----
        self.cmd_frame = ctk.CTkFrame(c, fg_color=SECONDARY_BG, corner_radius=6,
                                      border_width=1, border_color=BORDER_COLOR,
                                      height=46)
        self.cmd_frame.pack_propagate(False)
        attach = ctk.CTkButton(self.cmd_frame, text="+", width=38, height=38,
                               fg_color="transparent", text_color=ACCENT_COLOR,
                               hover_color=BORDER_COLOR, font=(MONO, 20, "bold"),
                               command=g._on_upload_click)
        attach.pack(side="left", padx=(6, 0))
        g.entry = ctk.CTkEntry(
            self.cmd_frame, placeholder_text="ENTER DIRECTIVE...",
            fg_color="transparent", border_width=0,
            font=ctk.CTkFont(family=MONO, size=12), text_color=ACCENT_COLOR, height=40)
        g.entry.pack(side="left", fill="x", expand=True, padx=6)
        g.entry.bind("<Return>", lambda e: g._on_send_click())
        ctk.CTkButton(self.cmd_frame, text="EXEC", width=64, height=38,
                      fg_color=ACCENT_COLOR, text_color="black",
                      font=(MONO, 12, "bold"), command=g._on_send_click).pack(
            side="right", padx=6)
        self._add(self.cmd_frame, lambda W, H: dict(
            x=self._cx(W), y=self._cy(H) + self._dial_r(W, H) + 120,
            width=min(460, (W - 360 - 230) ), anchor="n"))

        # ---- RIGHT: weather label (preserve name weather_lbl) ----
        g.weather_lbl = ctk.CTkLabel(
            c, text="25.2°C  ·  QUEZON CITY",
            font=ctk.CTkFont(family=MONO, size=15, weight="bold"),
            text_color=ACCENT_COLOR, justify="left")
        self._add(g.weather_lbl, lambda W, H: dict(x=W - 312, y=92, anchor="nw"))

        # ---- small status / time labels (preserve names) ----
        g.top_time_label = ctk.CTkLabel(
            c, text="", font=ctk.CTkFont(family=MONO, size=12),
            text_color=MUTED_TEXT)
        self._add(g.top_time_label, lambda W, H: dict(x=W * 0.30, y=2, anchor="nw"))

        g.uptime_lbl = ctk.CTkLabel(
            c, text="00:00:00", font=ctk.CTkFont(family=MONO, size=11, weight="bold"),
            text_color=CAUTION_COLOR)
        self._add(g.uptime_lbl, lambda W, H: dict(x=self._cx(W), y=H - 26, anchor="center"))

        g.status_label = ctk.CTkLabel(
            c, text="SYSTEM_READY", font=ctk.CTkFont(family=MONO, size=10),
            text_color=SUCCESS_COLOR)
        self._add(g.status_label, lambda W, H: dict(
            x=self._cx(W), y=self._cy(H) + self._dial_r(W, H) + 150, anchor="n"))

        # ---- BOTTOM-RIGHT: settings + recycle bin ----
        self.bin_btn = hud_button(c, "BIN", g._open_recycle_bin, width=70, height=34)
        self._add(self.bin_btn, lambda W, H: dict(x=W - 190, y=H - 56, anchor="nw"))
        self.cfg_btn = hud_button(c, "QUIT", g._confirm_quit, width=70, height=34,
                                  accent=DANGER_COLOR)
        self._add(self.cfg_btn, lambda W, H: dict(x=W - 110, y=H - 56, anchor="nw"))

        # Keep legacy share button reference alive (some code checks hasattr).
        g.btn_share_main = self.radial_btns[4]  # SCREEN

    # --------------------------------------------------------------- geometry
    def _dims(self):
        return self.canvas.winfo_width(), self.canvas.winfo_height()

    def _cx(self, W):
        return (226 + (W - 336)) / 2

    def _cy(self, H):
        return 70 + (H - 70 - 150) * 0.42

    def _dial_r(self, W, H):
        avail_w = (W - 336 - 226)
        avail_h = (H - 70 - 150)
        return max(120, min(avail_w * 0.30, avail_h * 0.40))

    def _tel_y(self, H):
        return 110 + 6 * 46 + 24   # below the launcher dock

    def _radial_place(self, W, H, side, idx):
        cx, cy = self._cx(W), self._cy(H)
        r = self._dial_r(W, H)
        col_x = cx - r - 70 if side == "L" else cx + r + 70
        y = cy - 50 + idx * 56
        return dict(x=col_x, y=y, anchor="center")

    # ----------------------------------------------------------------- layout
    def _first_layout(self):
        self._layout(force=True)

    def _on_resize(self, _evt):
        self._layout()

    def _layout(self, force=False):
        W, H = self._dims()
        if W < 200 or H < 200:
            self.gui.after(80, self._first_layout)
            return
        if not force and (W, H) == self._last_layout:
            return
        self._last_layout = (W, H)
        for widget, place_fn in self.widgets:
            try:
                widget.place(**place_fn(W, H))
            except Exception:
                pass

    # --------------------------------------------------------------- interact
    def _on_canvas_click(self, evt):
        """Click the reactor core -> toggle voice (legacy behaviour)."""
        W, H = self._dims()
        cx, cy = self._cx(W), self._cy(H)
        r = self._dial_r(W, H)
        if (evt.x - cx) ** 2 + (evt.y - cy) ** 2 <= (r * 0.45) ** 2:
            try:
                self.gui._toggle_voice_mode()
            except Exception:
                pass
            return
        # The bottom-left J.A.R.V.I.S. dial widget is also a voice toggle.
        jx, jy, jr = self._jarvis_dial_geom(W, H)
        if (evt.x - jx) ** 2 + (evt.y - jy) ** 2 <= jr ** 2:
            try:
                self.gui._toggle_voice_mode()
            except Exception:
                pass

    def _jarvis_dial_geom(self, W, H):
        r = 64
        return 120, H - 250, r

    # --------------------------------------------------------------- net/batt
    def _sample(self):
        now = time.time()
        if self._net_prev is not None and now - self._net_t >= 0.5:
            try:
                cur = psutil.net_io_counters()
                dt = now - self._net_t
                self.kbps_up = max(0.0, (cur.bytes_sent - self._net_prev.bytes_sent) / dt / 1024)
                self.kbps_down = max(0.0, (cur.bytes_recv - self._net_prev.bytes_recv) / dt / 1024)
                self._net_prev = cur
                self._net_t = now
            except Exception:
                pass
        if now - self._batt_t >= 5:
            self._batt_t = now
            try:
                b = psutil.sensors_battery()
                if b is not None:
                    self.battery_pct = int(b.percent)
                    self.battery_plugged = bool(b.power_plugged)
            except Exception:
                self.battery_pct = None

    def _cpu_now(self):
        try:
            return self.gui.cpu_pb.get() * 100
        except Exception:
            return 0

    def _ram_now(self):
        try:
            return self.gui.ram_pb.get() * 100
        except Exception:
            return 0

    # --------------------------------------------------------------- drawing
    def _animate(self):
        if not self._running:
            return
        try:
            if self.canvas.winfo_exists() and self.canvas.winfo_ismapped():
                self._draw()
        except tk.TclError:
            return
        self.canvas.after(33, self._animate)

    def stop(self):
        self._running = False

    def _draw(self):
        c = self.canvas
        c.delete("all")
        W, H = self._dims()
        if W < 50:
            return
        t = time.perf_counter() - self._t0
        self._sample()

        self._draw_background(W, H, t)
        self._draw_helmet(W, H, t)
        self._draw_panels(W, H)
        self._draw_center_dial(W, H, t)
        self._draw_clock(W, H, t)
        self._draw_left(W, H, t)
        self._draw_right(W, H, t)
        self._draw_bottom(W, H, t)
        self._draw_top(W, H, t)

    # ---- background grid + frame ----
    def _draw_background(self, W, H, t):
        c = self.canvas
        step = 46
        for x in range(0, W, step):
            c.create_line(x, 0, x, H, fill="#0A1426")
        for y in range(0, H, step):
            c.create_line(0, y, W, y, fill="#0A1426")
        # Outer frame + corner brackets.
        m = 10
        c.create_rectangle(m, m, W - m, H - m, outline=_fade(DEEP_GLOW, 0.35))
        L = 40
        for x, y, sx, sy in [(m, m, 1, 1), (W - m, m, -1, 1),
                             (m, H - m, 1, -1), (W - m, H - m, -1, -1)]:
            c.create_line(x, y, x + L * sx, y, fill=ACCENT_COLOR, width=2)
            c.create_line(x, y, x, y + L * sy, fill=ACCENT_COLOR, width=2)
        # Top + bottom divider rails.
        c.create_line(m, 70, W - m, 70, fill=_fade(DEEP_GLOW, 0.5))
        c.create_line(m, H - 150, W - m, H - 150, fill=_fade(DEEP_GLOW, 0.5))
        c.create_line(226, 70, 226, H - 150, fill=_fade(DEEP_GLOW, 0.3))
        c.create_line(W - 336, 70, W - 336, H - 150, fill=_fade(DEEP_GLOW, 0.3))

    # ---- faint Iron-Man helmet watermark behind the dial ----
    def _draw_helmet(self, W, H, t):
        c = self.canvas
        cx, cy = self._cx(W), self._cy(H)
        s = self._dial_r(W, H) * 1.7
        col = _fade(ACCENT_COLOR, 0.10)
        # Helmet silhouette (symmetric polyline, normalized coords).
        pts = [(-0.42, -0.95), (0.42, -0.95), (0.52, -0.55), (0.50, -0.10),
               (0.40, 0.30), (0.30, 0.55), (0.34, 0.78), (0.16, 0.95),
               (-0.16, 0.95), (-0.34, 0.78), (-0.30, 0.55), (-0.40, 0.30),
               (-0.50, -0.10), (-0.52, -0.55)]
        coords = []
        for px, py in pts:
            coords += [cx + px * s * 0.5, cy + py * s * 0.5]
        c.create_polygon(coords, outline=col, fill="", width=2, smooth=True)
        # Faceplate centre seam + brow line.
        c.create_line(cx, cy - s * 0.42, cx, cy + s * 0.40, fill=col)
        c.create_line(cx - s * 0.30, cy - s * 0.12, cx + s * 0.30, cy - s * 0.12, fill=col)
        # Glowing eyes.
        eye = _fade(ACCENT_COLOR, 0.32 + 0.18 * math.sin(t * 2))
        for sgn in (-1, 1):
            ex = cx + sgn * s * 0.17
            ey = cy - s * 0.05
            c.create_line(ex - s * 0.10, ey, ex + s * 0.02, ey - s * 0.03,
                          fill=eye, width=3)

    # ---- subtle panel fills behind the three columns ----
    def _draw_panels(self, W, H):
        c = self.canvas
        c.create_rectangle(12, 72, 224, H - 152, outline="", fill="#060C18")
        c.create_rectangle(W - 334, 72, W - 12, H - 152, outline="", fill="#060C18")

    # ---- the giant central arc-reactor dial ----
    def _draw_center_dial(self, W, H, t):
        c = self.canvas
        cx, cy = self._cx(W), self._cy(H)
        R = self._dial_r(W, H)
        voice = getattr(self.gui, "is_voice_mode", False)
        awake = getattr(getattr(self.gui, "orchestrator", None), "voice", None)
        awake = getattr(awake, "is_awake", False) if awake else False
        core = SUCCESS_COLOR if voice else ACCENT_COLOR
        if awake:
            core = CAUTION_COLOR

        # Outer tick ring.
        for i in range(72):
            a = math.radians(i * 5 - t * 6)
            r1 = R * 1.02
            r2 = R * (1.08 if i % 6 == 0 else 1.05)
            c.create_line(cx + math.cos(a) * r1, cy + math.sin(a) * r1,
                          cx + math.cos(a) * r2, cy + math.sin(a) * r2,
                          fill=_fade(ACCENT_COLOR, 0.5 if i % 6 == 0 else 0.25))

        # Concentric segmented rings (rotating opposite directions).
        ring_specs = [
            (0.96, 28, 18, ACCENT_COLOR, 2),
            (0.82, -20, 14, GLOW_COLOR, 6),
            (0.70, 36, 24, DEEP_GLOW, 2),
            (0.58, -28, 8, CAUTION_COLOR, 3),
        ]
        for mul, spd, seg, col, wdt in ring_specs:
            r = R * mul
            span = 360 / seg
            for k in range(seg):
                start = t * spd + k * span
                ext = span * 0.6
                c.create_arc(cx - r, cy - r, cx + r, cy + r, start=start, extent=ext,
                             style="arc", outline=_fade(col, 0.7), width=wdt)

        # Bold rotating lock arcs.
        for k in range(3):
            start = -t * 40 + k * 120
            c.create_arc(cx - R * 0.46, cy - R * 0.46, cx + R * 0.46, cy + R * 0.46,
                         start=start, extent=50, style="arc",
                         outline=_fade(core, 0.8), width=3)

        # Inner data dashes.
        c.create_oval(cx - R * 0.40, cy - R * 0.40, cx + R * 0.40, cy + R * 0.40,
                      outline=_fade(GLOW_COLOR, 0.5), dash=(2, 8))

        # Glowing core.
        breathe = 0.5 + 0.5 * math.sin(t * 2.2)
        cr = R * 0.30
        for i in range(10, 0, -1):
            rr = cr * (0.6 + i / 8)
            c.create_oval(cx - rr, cy - rr, cx + rr, cy + rr,
                          fill=_fade(core, 0.05 * (10 - i) / 10), outline="")
        c.create_oval(cx - cr, cy - cr, cx + cr, cy + cr,
                      fill=_blend(BG_COLOR, core, 0.25 + 0.10 * breathe),
                      outline=_fade(core, 0.8), width=2)

        # Centre readout: CPU% (the "41" in the reference).
        cpu = int(self._cpu_now())
        c.create_text(cx, cy - 6, text=str(cpu), fill=TEXT_COLOR,
                      font=(MONO, int(R * 0.34), "bold"))
        c.create_text(cx, cy + R * 0.18, text="CPU LOAD", fill=_fade(core, 0.9),
                      font=(MONO, max(8, int(R * 0.07)), "bold"))

    # ---- big ghosted clock + date under the dial ----
    def _draw_clock(self, W, H, t):
        c = self.canvas
        cx = self._cx(W)
        y = self._cy(H) + self._dial_r(W, H) + 44
        now = datetime.now()
        tstr = now.strftime("%I:%M %p").lstrip("0")
        dstr = now.strftime("%d-%b, %A")
        # Ghost shadow.
        c.create_text(cx + 3, y + 3, text=tstr, fill=_fade(ACCENT_COLOR, 0.12),
                      font=(MONO, 30, "bold"))
        c.create_text(cx, y, text=tstr, fill=TEXT_COLOR, font=(MONO, 30, "bold"))
        c.create_text(cx, y + 26, text=dstr.upper(), fill=_fade(ACCENT_COLOR, 0.8),
                      font=(MONO, 11, "bold"))

    # ---- left column: header, telemetry header, JARVIS dial widget ----
    def _draw_left(self, W, H, t):
        c = self.canvas
        c.create_text(24, 90, text="QUICK LAUNCH", anchor="w",
                      fill=_fade(ACCENT_COLOR, 0.8), font=(MONO, 11, "bold"))
        ty = self._tel_y(H)
        c.create_text(24, ty, text="◤ TELEMETRY", anchor="w",
                      fill=_fade(ACCENT_COLOR, 0.8), font=(MONO, 11, "bold"))
        c.create_text(24, ty + 16, text="CPU CORE LOAD", anchor="w",
                      fill=MUTED_TEXT, font=(MONO, 9))
        c.create_text(24, ty + 58, text="MEMORY", anchor="w",
                      fill=MUTED_TEXT, font=(MONO, 9))

        # The J.A.R.V.I.S. circular dial widget (image-1 element).
        jx, jy, jr = self._jarvis_dial_geom(W, H)
        for k in range(2):
            rr = jr - k * 8
            c.create_arc(jx - rr, jy - rr, jx + rr, jy + rr,
                         start=t * (30 if k == 0 else -22), extent=260,
                         style="arc", outline=_fade(ACCENT_COLOR, 0.7 - k * 0.2), width=3)
        c.create_oval(jx - 30, jy - 30, jx + 30, jy + 30,
                      outline=_fade(GLOW_COLOR, 0.6), dash=(2, 6))
        # Tick marks.
        for i in range(36):
            a = math.radians(i * 10)
            r1, r2 = jr - 14, jr - 18
            c.create_line(jx + math.cos(a) * r1, jy + math.sin(a) * r1,
                          jx + math.cos(a) * r2, jy + math.sin(a) * r2,
                          fill=_fade(ACCENT_COLOR, 0.35))
        c.create_text(jx, jy - 2, text="J.A.R.V.I.S.", fill=TEXT_COLOR,
                      font=(MONO, 10, "bold"))
        c.create_text(jx, jy + 12, text="● ONLINE", fill=SUCCESS_COLOR, font=(MONO, 8, "bold"))

    # ---- right column gauges ----
    def _draw_right(self, W, H, t):
        c = self.canvas
        x0 = W - 334
        rx = W - 173  # right column centre

        # Weather card header.
        c.create_text(x0 + 12, 80, text="◤ ENVIRONMENT", anchor="w",
                      fill=_fade(ACCENT_COLOR, 0.8), font=(MONO, 11, "bold"))
        rows = [("HUMIDITY", "—"), ("WIND", "—"), ("PRESSURE", "—"),
                ("STATUS", "NOMINAL")]
        for i, (k, v) in enumerate(rows):
            yy = 124 + i * 18
            c.create_text(x0 + 12, yy, text=k, anchor="w", fill=MUTED_TEXT, font=(MONO, 9))
            c.create_text(W - 24, yy, text=v, anchor="e",
                          fill=_fade(ACCENT_COLOR, 0.9), font=(MONO, 9, "bold"))

        # Analog clock.
        acy = 250
        self._draw_analog_clock(rx, acy, 56, t)

        # RAM radial gauge.
        gy = 380
        self._draw_radial_gauge(x0 + 70, gy, 46, self._ram_now() / 100, "RAM",
                                SUCCESS_COLOR, t)
        used = psutil.virtual_memory()
        c.create_text(x0 + 130, gy - 8, text=f"USED {used.used // 2**30}.G",
                      anchor="w", fill=_fade(ACCENT_COLOR, 0.9), font=(MONO, 9, "bold"))
        c.create_text(x0 + 130, gy + 8, text=f"FREE {used.available // 2**30}.G",
                      anchor="w", fill=MUTED_TEXT, font=(MONO, 9))

        # Two network speedometers.
        sy = 490
        self._draw_speedo(x0 + 70, sy, 44, min(1.0, self.kbps_down / 2048), "DOWN",
                          ACCENT_COLOR, self.kbps_down, t)
        self._draw_speedo(x0 + 200, sy, 44, min(1.0, self.kbps_up / 2048), "UP",
                          CAUTION_COLOR, self.kbps_up, t)

        # Stark Industries flavour wordmark + suit silhouette.
        c.create_text(rx, H - 232, text="STARK INDUSTRIES", fill=_fade(ACCENT_COLOR, 0.5),
                      font=(MONO, 11, "bold"))
        c.create_line(rx - 76, H - 222, rx + 76, H - 222, fill=_fade(ACCENT_COLOR, 0.4))
        self._draw_suit(rx, H - 200, t)

    def _draw_analog_clock(self, cx, cy, r, t):
        c = self.canvas
        c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=_fade(ACCENT_COLOR, 0.6), width=2)
        c.create_oval(cx - r - 5, cy - r - 5, cx + r + 5, cy + r + 5,
                      outline=_fade(DEEP_GLOW, 0.4), dash=(2, 6))
        for i in range(12):
            a = math.radians(i * 30)
            c.create_line(cx + math.cos(a) * (r - 6), cy + math.sin(a) * (r - 6),
                          cx + math.cos(a) * r, cy + math.sin(a) * r,
                          fill=_fade(ACCENT_COLOR, 0.6), width=2)
        now = datetime.now()
        sec = now.second + now.microsecond / 1e6
        mins = now.minute + sec / 60
        hrs = (now.hour % 12) + mins / 60
        for ang, ln, col, wd in [
            (hrs / 12 * 360 - 90, r * 0.5, TEXT_COLOR, 3),
            (mins / 60 * 360 - 90, r * 0.78, ACCENT_COLOR, 2),
            (sec / 60 * 360 - 90, r * 0.86, CAUTION_COLOR, 1)]:
            a = math.radians(ang)
            c.create_line(cx, cy, cx + math.cos(a) * ln, cy + math.sin(a) * ln,
                          fill=col, width=wd)
        c.create_oval(cx - 3, cy - 3, cx + 3, cy + 3, fill=ACCENT_COLOR, outline="")

    def _draw_radial_gauge(self, cx, cy, r, frac, label, col, t):
        c = self.canvas
        c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=_fade(BORDER_COLOR, 1), width=6)
        c.create_arc(cx - r, cy - r, cx + r, cy + r, start=90,
                     extent=-360 * max(0.001, min(1, frac)), style="arc",
                     outline=col, width=6)
        c.create_text(cx, cy - 4, text=f"{int(frac*100)}%", fill=TEXT_COLOR,
                      font=(MONO, 14, "bold"))
        c.create_text(cx, cy + 12, text=label, fill=_fade(col, 0.9), font=(MONO, 8, "bold"))

    def _draw_speedo(self, cx, cy, r, frac, label, col, value, t):
        c = self.canvas
        c.create_arc(cx - r, cy - r, cx + r, cy + r, start=210, extent=-240,
                     style="arc", outline=_fade(DEEP_GLOW, 0.5), width=2)
        # Ticks.
        for i in range(7):
            a = math.radians(210 - i * 40)
            c.create_line(cx + math.cos(a) * (r - 6), cy - math.sin(a) * (r - 6),
                          cx + math.cos(a) * r, cy - math.sin(a) * r,
                          fill=_fade(ACCENT_COLOR, 0.5))
        ang = math.radians(210 - 240 * max(0, min(1, frac)))
        c.create_line(cx, cy, cx + math.cos(ang) * (r - 8), cy - math.sin(ang) * (r - 8),
                      fill=col, width=2)
        c.create_oval(cx - 3, cy - 3, cx + 3, cy + 3, fill=col, outline="")
        c.create_text(cx, cy + r * 0.5, text=f"{value:.0f}kb", fill=TEXT_COLOR,
                      font=(MONO, 9, "bold"))
        c.create_text(cx, cy + r * 0.5 + 14, text=label, fill=_fade(col, 0.9),
                      font=(MONO, 8, "bold"))

    def _draw_suit(self, cx, cy, t):
        c = self.canvas
        col = _fade(ACCENT_COLOR, 0.30)
        s = 0.55
        # Very small front-facing suit silhouette.
        pts = [(0, -34), (10, -28), (12, -14), (22, -10), (24, 6), (16, 6),
               (12, 2), (12, 20), (8, 38), (3, 38), (2, 16), (-2, 16), (-3, 38),
               (-8, 38), (-12, 20), (-12, 2), (-16, 6), (-24, 6), (-22, -10),
               (-12, -14), (-10, -28)]
        coords = []
        for px, py in pts:
            coords += [cx + px * s, cy + py * s]
        c.create_polygon(coords, outline=col, fill="", width=1)
        c.create_oval(cx - 3, cy - 14 * s, cx + 3, cy - 8 * s,
                      outline=_fade(ACCENT_COLOR, 0.6))

    # ---- bottom strip: radar + net/battery/uptime ----
    def _draw_bottom(self, W, H, t):
        c = self.canvas
        by = H - 150
        # Radar bottom-left.
        rcx, rcy, rr = 90, H - 70, 56
        for k in range(3):
            c.create_arc(rcx - rr + k * 16, rcy - rr + k * 16,
                         rcx + rr - k * 16, rcy + rr - k * 16,
                         start=0, extent=90, style="arc",
                         outline=_fade(ACCENT_COLOR, 0.3 + k * 0.1), width=2)
        sweep = math.radians(-t * 120)
        c.create_line(rcx, rcy, rcx + math.cos(sweep) * rr, rcy + math.sin(sweep) * rr,
                      fill=ACCENT_COLOR, width=2)
        for i in range(4):
            a = sweep + math.radians(i * 6)
            c.create_line(rcx, rcy, rcx + math.cos(a) * rr, rcy + math.sin(a) * rr,
                          fill=_fade(ACCENT_COLOR, 0.25 * (1 - i / 4)))
        c.create_text(rcx, rcy - rr - 10, text="SCANNING", fill=_fade(ACCENT_COLOR, 0.8),
                      font=(MONO, 9, "bold"))

        # Network mini-graph + readouts.
        gx = 220
        c.create_text(gx, by + 24, text="NETWORK", anchor="w",
                      fill=_fade(ACCENT_COLOR, 0.8), font=(MONO, 10, "bold"))
        c.create_text(gx, by + 46, anchor="w",
                      text=f"DOWN {self.kbps_down:6.0f} kb/s    UP {self.kbps_up:6.0f} kb/s",
                      fill=ACCENT_COLOR, font=(MONO, 11, "bold"))
        # Animated bar graph.
        for i in range(40):
            bh = (math.sin(t * 3 + i * 0.5) * 0.5 + 0.5) * 22 * (0.4 + 0.6 * min(1, self.kbps_down / 512))
            bx = gx + i * 7
            c.create_line(bx, by + 88, bx, by + 88 - bh, fill=_fade(ACCENT_COLOR, 0.6))

        # Battery + AC + uptime.
        bx0 = gx + 340
        batt = self.battery_pct
        bcol = SUCCESS_COLOR if (batt is None or batt > 30) else CAUTION_COLOR
        btxt = "AC" if self.battery_plugged else "BATT"
        c.create_text(bx0, by + 24, text="POWER", anchor="w",
                      fill=_fade(ACCENT_COLOR, 0.8), font=(MONO, 10, "bold"))
        # Battery glyph.
        c.create_rectangle(bx0, by + 40, bx0 + 70, by + 58, outline=bcol, width=2)
        c.create_rectangle(bx0 + 70, by + 45, bx0 + 74, by + 53, outline=bcol, fill=bcol)
        fillw = 66 * ((batt or 100) / 100)
        c.create_rectangle(bx0 + 2, by + 42, bx0 + 2 + fillw, by + 56, outline="", fill=_fade(bcol, 0.7))
        c.create_text(bx0 + 90, by + 49, anchor="w",
                      text=f"{btxt}  {batt if batt is not None else '--'}%",
                      fill=bcol, font=(MONO, 11, "bold"))

        c.create_text(self._cx(W), H - 42, text="● SYSTEM ONLINE — UPTIME",
                      fill=_fade(SUCCESS_COLOR, 0.8), font=(MONO, 9, "bold"))

        # Bottom-right CPU ring.
        self._draw_radial_gauge(W - 250, H - 70, 40, self._cpu_now() / 100, "CPU",
                                ACCENT_COLOR, t)

    # ---- top strip: emblem, name, big date ----
    def _draw_top(self, W, H, t):
        c = self.canvas
        # Mini arc-reactor emblem top-left.
        ex, ey = 34, 34
        for k in range(3):
            rr = 22 - k * 5
            c.create_arc(ex - rr, ey - rr, ex + rr, ey + rr,
                         start=t * (40 - k * 20), extent=200, style="arc",
                         outline=_fade(ACCENT_COLOR, 0.8 - k * 0.2), width=2)
        c.create_oval(ex - 5, ey - 5, ex + 5, ey + 5, fill=ACCENT_COLOR, outline="")

        user = getattr(getattr(self.gui, "orchestrator", None), "user_name", None)
        try:
            from core.auth import auth_manager
            user = user or auth_manager.current_user
        except Exception:
            pass
        user = (user or "OPERATOR").upper()
        c.create_text(64, 22, text="J.A.R.V.I.S  OS", anchor="w", fill=TEXT_COLOR,
                      font=(MONO, 15, "bold"))
        c.create_text(64, 40, text="VER 2.0.0", anchor="w", fill=_fade(ACCENT_COLOR, 0.8),
                      font=(MONO, 9, "bold"))
        blink = SUCCESS_COLOR if int(t * 2) % 2 == 0 else _fade(SUCCESS_COLOR, 0.4)
        c.create_text(150, 40, text=f"● ONLINE · {user}", anchor="w", fill=blink,
                      font=(MONO, 9, "bold"))

        # Big date top-right.
        now = datetime.now()
        c.create_text(W - 24, 22, text=now.strftime("%d"), anchor="ne",
                      fill=ACCENT_COLOR, font=(MONO, 34, "bold"))
        c.create_text(W - 24, 52, text=now.strftime("%B  %A").upper(), anchor="ne",
                      fill=_fade(ACCENT_COLOR, 0.85), font=(MONO, 10, "bold"))
