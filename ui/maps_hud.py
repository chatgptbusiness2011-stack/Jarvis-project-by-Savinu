"""
J.A.R.V.I.S. MAPS HUD
=====================

Free, unmetered, dark-themed map HUD.

Design notes
------------
* Tile server : CARTO Dark Matter (open-source style, no API key, no rate
                limit beyond normal fair use). Style is already a near-perfect
                match for the requested black/deep-blue aesthetic.
* Geocoding   : OpenStreetMap Nominatim (free, no API key). A descriptive
                User-Agent is sent per the Nominatim usage policy.
* Renderer    : tkintermapview (the existing Python/tkinter widget) - no
                embedded webview, no PyInstaller/CEF bloat.
* Animations  : Orb intro transition (preserved), interpolated "fly to"
                camera (lat/lng + zoom eased over ~60 frames), and a
                custom pulsing ring on the map canvas at the destination.
"""

import math
import threading
import tkinter as tk
from datetime import datetime

import customtkinter as ctk
import tkintermapview
import urllib.parse
import urllib.request
import json

from utils.logger import get_logger

log = get_logger(__name__)

# ---------------------------------------------------------------------------
# Theme  (black + deep-dark-blue, neon-cyan accents)
# ---------------------------------------------------------------------------
BG_COLOR        = "#000000"   # pure black app background (per spec)
WATER_BLUE      = "#0A192F"   # deep dark blue (per spec)
PANEL_BG        = "#0A192F"   # panel fill = deep dark blue
PANEL_BG_2      = "#020617"   # secondary panel fill
ACCENT_COLOR    = "#22D3EE"   # neon cyan
GLOW_COLOR      = "#0891B2"   # cyan glow
SECONDARY_BLUE  = "#1E40AF"   # road / transport blue
BORDER_COLOR    = "#1E3A5F"   # subtle dark-blue border
TEXT_COLOR      = "#F8FAFC"
SUCCESS_COLOR   = "#10B981"
ERROR_COLOR     = "#EF4444"

# ---------------------------------------------------------------------------
# Tile server  (FREE - no API key, no rate-limit beyond fair use)
# ---------------------------------------------------------------------------
# CARTO Dark Matter is an open-source style released under CC-BY. It is
# served at no cost for non-commercial / personal use. The single
# subdomain (a.basemaps...) is fine; tkintermapview only supports
# {x}/{y}/{z} placeholders (no {s}).
TILE_SERVER_URL = (
    "https://a.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}.png"
)
TILE_MAX_ZOOM   = 20

# ---------------------------------------------------------------------------
# Geocoding (Nominatim)
# ---------------------------------------------------------------------------
NOMINATIM_URL   = "https://nominatim.openstreetmap.org/search"
# A real User-Agent is REQUIRED by the Nominatim usage policy.
NOMINATIM_UA    = "JARVIS-Desktop-Assistant/1.0 (contact: local-app)"


# ---------------------------------------------------------------------------
# Easing helpers
# ---------------------------------------------------------------------------
def _ease_in_out_cubic(t: float) -> float:
    """Smooth in/out cubic easing for camera fly-to."""
    if t < 0.5:
        return 4 * t * t * t
    p = 2 * t - 2
    return 0.5 * p * p * p + 1


class MapsHUD(ctk.CTkToplevel):
    """J.A.R.V.I.S. Maps HUD - free, dark, animated."""

    # ------------------------------------------------------------------ init
    def __init__(self, master, orchestrator, location_data=None):
        super().__init__(master)
        self.orchestrator = orchestrator
        self.title("J.A.R.V.I.S. MAPS HUD")

        # Fullscreen window
        self.state('zoomed')
        self.overrideredirect(False)
        self.configure(fg_color=BG_COLOR)

        # ------------------------------------------------------------------
        # Background canvas (grid + orb intro animation)
        # ------------------------------------------------------------------
        self.canvas = tk.Canvas(self, bg=BG_COLOR, highlightthickness=0, bd=0)
        self.canvas.place(relx=0, rely=0, relwidth=1, relheight=1)

        # ------------------------------------------------------------------
        # Map widget  (CARTO Dark Matter - no API key, no rate limit)
        # ------------------------------------------------------------------
        self.map_widget = tkintermapview.TkinterMapView(self, corner_radius=0)
        # Force a deep-black canvas behind the tiles so any sliver between
        # tiles matches the HUD background exactly.
        try:
            self.map_widget.canvas.configure(bg=BG_COLOR)
        except Exception:
            pass
        self.map_widget.set_tile_server(TILE_SERVER_URL, max_zoom=TILE_MAX_ZOOM)

        # ------------------------------------------------------------------
        # State
        # ------------------------------------------------------------------
        self.orb_x = self.winfo_screenwidth() // 2
        self.orb_y = self.winfo_screenheight() // 2
        self.orb_radius = 80
        self.orb_angle = 0.0
        self.orb_pulse = 0.0
        self.is_transitioning = True

        # Fly-to animation state
        self._fly_animating = False
        self._pulse_phase = 0.0
        self._pulse_marker = None  # (ring_oval_id, dot_oval_id) on map canvas
        self._pulse_lat_lng = None
        self._current_marker = None
        self._extra_markers = []   # additional result pins (nearby / multi-hit)
        self._route_path = None    # tkintermapview path for directions

        # ------------------------------------------------------------------
        # Build UI
        # ------------------------------------------------------------------
        self._setup_map_controls()
        self.ctrl_frame.place_forget()

        # ------------------------------------------------------------------
        # Start
        # ------------------------------------------------------------------
        self.after(500, self._start_transition)
        self._animate_loop()

        if location_data:
            # Defer slightly so the map is actually mapped before we set
            # the position (avoids race with the reveal transition).
            self.after(900, lambda: self.set_location(location_data))

    # ============================================================== layout
    def _draw_background(self):
        """Subtle dark-blue grid for the JARVIS vibe."""
        w = self.winfo_screenwidth()
        h = self.winfo_screenheight()
        grid_size = 50
        for i in range(0, w, grid_size):
            self.canvas.create_line(i, 0, i, h, fill="#0A192F", width=1, tags="grid")
        for i in range(0, h, grid_size):
            self.canvas.create_line(0, i, w, i, fill="#0A192F", width=1, tags="grid")

    # ============================================================ orb anim
    def _animate_loop(self):
        """Pulsing JARVIS orb (intro + persistent corner indicator)."""
        if not self.winfo_exists():
            return

        self.canvas.delete("orb")

        cx, cy = self.orb_x, self.orb_y
        r = self.orb_radius

        self.orb_angle += 2
        self.orb_pulse += 0.1
        pulse_val = math.sin(self.orb_pulse) * 5

        # Outer rings
        self.canvas.create_oval(
            cx - r - 10, cy - r - 10, cx + r + 10, cy + r + 10,
            outline=ACCENT_COLOR, width=2, tags="orb",
        )
        self.canvas.create_arc(
            cx - r - 20, cy - r - 20, cx + r + 20, cy + r + 20,
            start=self.orb_angle, extent=60,
            outline=GLOW_COLOR, width=4, style="arc", tags="orb",
        )
        self.canvas.create_arc(
            cx - r - 20, cy - r - 20, cx + r + 20, cy + r + 20,
            start=self.orb_angle + 180, extent=60,
            outline=GLOW_COLOR, width=4, style="arc", tags="orb",
        )

        # Core
        core_r = r - 10 + pulse_val
        self.canvas.create_oval(
            cx - core_r, cy - core_r, cx + core_r, cy + core_r,
            fill=BG_COLOR, outline=ACCENT_COLOR, width=2, tags="orb",
        )
        self.canvas.create_text(
            cx, cy, text="JARVIS",
            fill=ACCENT_COLOR, font=("Consolas", 14, "bold"), tags="orb",
        )

        self.after(20, self._animate_loop)

    # ===================================================== intro transition
    def _start_transition(self):
        """Move the orb to the corner, shrink it, then reveal the map."""
        self._draw_background()
        target_x = self.winfo_screenwidth() - 150
        target_y = self.winfo_screenheight() - 150
        self._move_orb(target_x, target_y, steps=50)

    def _move_orb(self, tx, ty, steps):
        if steps <= 0:
            self._reveal_map()
            return

        dx = (tx - self.orb_x) / steps
        dy = (ty - self.orb_y) / steps
        self.orb_x += dx
        self.orb_y += dy

        if self.orb_radius > 50:
            self.orb_radius -= 0.6

        self.after(15, lambda: self._move_orb(tx, ty, steps - 1))

    def _reveal_map(self):
        """Fade in the map; shrink the canvas to the corner."""
        self.map_widget.place(relx=0, rely=0, relwidth=1, relheight=1)

        canvas_w, canvas_h = 250, 250
        self.canvas.place(relx=1, rely=1, anchor="se", width=canvas_w, height=canvas_h)
        self.canvas.tkraise()

        self.orb_x = canvas_w // 2
        self.orb_y = canvas_h // 2
        self.canvas.delete("grid")
        self.ctrl_frame.place(relx=0.02, rely=0.02, relwidth=0.28, relheight=0.18)
        self.ctrl_frame.tkraise()

        # Start the persistent map-pulse animation now that the map exists
        self.after(50, self._pulse_loop)

    # ======================================================= control panel
    def _setup_map_controls(self):
        """Top-left control panel: title, status, search, exit."""
        self.ctrl_frame = ctk.CTkFrame(
            self, fg_color=PANEL_BG, corner_radius=10,
            border_width=1, border_color=BORDER_COLOR,
        )
        self.ctrl_frame.place(relx=0.02, rely=0.02, relwidth=0.28, relheight=0.18)

        # Header
        header = ctk.CTkFrame(self.ctrl_frame, fg_color="transparent")
        header.pack(fill="x", padx=10, pady=(8, 4))

        self.title_lbl = ctk.CTkLabel(
            header, text="[ MAPS NAVIGATION ]",
            font=("Consolas", 12, "bold"), text_color=ACCENT_COLOR,
        )
        self.title_lbl.pack(side="left")

        self.exit_btn = ctk.CTkButton(
            header, text="X", width=28, height=24,
            fg_color=ERROR_COLOR, hover_color="#7F1D1D",
            font=("Consolas", 11, "bold"), command=self.destroy,
        )
        self.exit_btn.pack(side="right")

        # Search row
        search_row = ctk.CTkFrame(self.ctrl_frame, fg_color="transparent")
        search_row.pack(fill="x", padx=10, pady=(0, 4))

        self.search_entry = ctk.CTkEntry(
            search_row,
            placeholder_text="Search a place, city, address...",
            height=32,
            fg_color=PANEL_BG_2,
            border_color=BORDER_COLOR,
            border_width=1,
            text_color=TEXT_COLOR,
            placeholder_text_color="#64748B",
            font=("Consolas", 11),
        )
        self.search_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.search_entry.bind("<Return>", lambda _e: self._on_search())

        self.search_btn = ctk.CTkButton(
            search_row, text="GO", width=56, height=32,
            fg_color=ACCENT_COLOR, hover_color=GLOW_COLOR,
            text_color=BG_COLOR, font=("Consolas", 11, "bold"),
            command=self._on_search,
        )
        self.search_btn.pack(side="right")

        # Status line
        self.loc_lbl = ctk.CTkLabel(
            self.ctrl_frame, text="STATUS: Awaiting data...",
            font=("Consolas", 10), text_color=TEXT_COLOR, anchor="w",
        )
        self.loc_lbl.pack(fill="x", padx=10, pady=(0, 8))

    # ============================================================== search
    def _on_search(self):
        query = self.search_entry.get().strip()
        if not query:
            return
        self.loc_lbl.configure(
            text=f"STATUS: Searching '{query}'...",
            text_color=GLOW_COLOR,
        )
        self.search_btn.configure(state="disabled", text="...")
        # Nominatim is a blocking HTTP call - run it off the UI thread.
        threading.Thread(
            target=self._geocode_worker, args=(query,), daemon=True,
        ).start()

    def _geocode_worker(self, query: str):
        """Background thread - calls Nominatim, posts result back to UI."""
        try:
            params = urllib.parse.urlencode({
                "q": query,
                "format": "json",
                "limit": 1,
                "addressdetails": 0,
            })
            req = urllib.request.Request(
                f"{NOMINATIM_URL}?{params}",
                headers={"User-Agent": NOMINATIM_UA},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            log.error(f"Nominatim geocode failed for {query!r}: {e}")
            self.after(0, lambda: self._on_geocode_error(query, str(e)))
            return

        if not payload:
            self.after(0, lambda: self._on_geocode_error(query, "no results"))
            return

        hit = payload[0]
        try:
            lat = float(hit["lat"])
            lng = float(hit["lon"])
        except (KeyError, ValueError, TypeError) as e:
            self.after(0, lambda: self._on_geocode_error(query, f"bad payload: {e}"))
            return

        name = hit.get("display_name", query)
        # Keep the name short for the status line
        short_name = name.split(",")[0]
        self.after(0, lambda: self._on_geocode_ok(short_name, lat, lng))

    def _on_geocode_ok(self, name: str, lat: float, lng: float):
        self.search_btn.configure(state="normal", text="GO")
        self.set_location({"name": name, "lat": lat, "lng": lng, "zoom": 14})

    def _on_geocode_error(self, query: str, err: str):
        self.search_btn.configure(state="normal", text="GO")
        self.loc_lbl.configure(
            text=f"ERROR: '{query}' - {err}",
            text_color=ERROR_COLOR,
        )

    # ================================================= set_location (public)
    def set_location(self, data):
        """
        Public entry point used by the orchestrator.
        `data` may contain: name, lat, lng, zoom, an optional `places` list of
        extra results to pin, an optional `route`, or {"error": ..., "data": ...}.
        """
        if not data:
            return

        if "lat" not in data or "lng" not in data:
            if "error" in data or "data" in data:
                self.set_error(data.get("data", "Unknown API Error"))
            return

        lat = float(data["lat"])
        lng = float(data["lng"])
        name = data.get("name", "Unknown Location")
        zoom = float(data.get("zoom", 14))

        count = len(data.get("places") or [])
        suffix = f"  ({count} RESULTS)" if count > 1 else ""
        self.loc_lbl.configure(
            text=f"LOCATION: {name.upper()}{suffix}",
            text_color=SUCCESS_COLOR,
        )
        self._draw_results(data.get("places") or [], data.get("route"))
        self._fly_to(lat, lng, zoom)

    def _draw_results(self, places, route=None):
        """Pin every result and, for a directions payload, trace the route."""
        for m in self._extra_markers:
            try:
                m.delete()
            except Exception:
                pass
        self._extra_markers = []

        if self._route_path is not None:
            try:
                self._route_path.delete()
            except Exception:
                pass
            self._route_path = None

        # The first place is handled by the pulsing primary marker, so pin
        # the rest as secondary results.
        for place in places[1:]:
            try:
                self._extra_markers.append(self.map_widget.set_marker(
                    float(place["lat"]), float(place["lng"]),
                    text=place.get("name", ""),
                    marker_color_circle=PANEL_BG,
                    marker_color_outside=SECONDARY_BLUE,
                    text_color=TEXT_COLOR,
                ))
            except Exception as e:
                log.warning(f"Could not pin {place.get('name')!r}: {e}")

        if route and route.get("coordinates"):
            # OSRM gives [lng, lat]; tkintermapview wants (lat, lng).
            pts = [(c[1], c[0]) for c in route["coordinates"]]
            # Long routes have thousands of points — thin them for the canvas.
            if len(pts) > 600:
                stride = len(pts) // 600 + 1
                pts = pts[::stride] + [pts[-1]]
            try:
                self._route_path = self.map_widget.set_path(
                    pts, color=ACCENT_COLOR, width=3)
            except Exception as e:
                log.warning(f"Could not draw route: {e}")

    def set_error(self, message):
        self.loc_lbl.configure(
            text=f"ERROR: {message.upper()}",
            text_color=ERROR_COLOR,
        )
        if hasattr(self, "ctrl_frame"):
            self.ctrl_frame.place(relx=0.02, rely=0.02, relwidth=0.28, relheight=0.18)

    # ================================================== fly-to animation
    def _fly_to(self, target_lat: float, target_lng: float, target_zoom: float,
                duration_ms: int = 1400, steps: int = 60):
        """
        Smoothly interpolate the camera from its current (lat, lng, zoom)
        to the target.  Cancels any in-flight animation.
        """
        if not self.winfo_exists():
            return

        # Cancel any previous fly
        self._fly_animating = False

        # Read current state
        cur_lat, cur_lng = self.map_widget.get_position()
        cur_zoom = self.map_widget.zoom

        # If essentially already there, snap and place marker
        if (abs(cur_lat - target_lat) < 1e-5
                and abs(cur_lng - target_lng) < 1e-5
                and abs(cur_zoom - target_zoom) < 0.05):
            self._place_marker(target_lat, target_lng, name=None)
            return

        self._fly_animating = True
        self._fly_target = (target_lat, target_lng, target_zoom)
        self._fly_start = (cur_lat, cur_lng, cur_zoom)
        self._fly_step = 0
        self._fly_steps = steps
        self._fly_duration_ms = duration_ms
        self._fly_tick()

    def _fly_tick(self):
        if not self._fly_animating or not self.winfo_exists():
            return

        t = self._fly_step / self._fly_steps
        if t >= 1.0:
            tlat, tlng, tzoom = self._fly_target
            self.map_widget.set_position(tlat, tlng)
            self.map_widget.set_zoom(tzoom)
            self._fly_animating = False
            self._place_marker(tlat, tlng, name=None)
            return

        e = _ease_in_out_cubic(t)
        s_lat, s_lng, s_zoom = self._fly_start
        tlat, tlng, tzoom = self._fly_target

        lat = s_lat + (tlat - s_lat) * e
        lng = s_lng + (tlng - s_lng) * e
        z   = s_zoom + (tzoom - s_zoom) * e

        self.map_widget.set_position(lat, lng)
        self.map_widget.set_zoom(z)

        self._fly_step += 1
        delay = max(8, int(self._fly_duration_ms / self._fly_steps))
        self.after(delay, self._fly_tick)

    # ============================================ marker + pulse animation
    def _place_marker(self, lat: float, lng: float, name: str = None):
        """Place a neon-blue marker and start the pulse ring animation."""
        # Remove previous default marker
        if self._current_marker is not None:
            try:
                self._current_marker.delete()
            except Exception:
                pass
            self._current_marker = None

        # tkintermapview's built-in marker - styled in our palette
        self._current_marker = self.map_widget.set_marker(
            lat, lng,
            text=name or "",
            marker_color_circle=SECONDARY_BLUE,
            marker_color_outside=ACCENT_COLOR,
            text_color=ACCENT_COLOR,
        )

        # Remember where the pulse should follow
        self._pulse_lat_lng = (lat, lng)
        self._pulse_phase = 0.0

    def _pulse_loop(self):
        """Draw an expanding/fading ring + dot at the current marker."""
        if not self.winfo_exists():
            return

        if self._pulse_lat_lng is None:
            self.after(50, self._pulse_loop)
            return

        lat, lng = self._pulse_lat_lng
        # Project lat/lng -> pixel on the map canvas
        try:
            mx, my = self.map_widget.convert_canvas_coords_to_decimal_coords(
                *self.map_widget.canvas.winfo_width() / 2,
                *self.map_widget.canvas.winfo_height() / 2,
            )  # actually a *getter* - we need the inverse
        except Exception:
            mx = my = 0

        # The map widget exposes a public helper for decimal -> canvas px.
        try:
            x, y = self.map_widget.get_canvas_position(lat, lng)
        except Exception:
            self.after(50, self._pulse_loop)
            return

        map_canvas = self.map_widget.canvas

        # Wipe previous pulse drawings (tagged so we never disturb tiles)
        map_canvas.delete("jarvis_pulse")

        # Ring parameters - ease out as it expands
        self._pulse_phase = (self._pulse_phase + 0.05) % (2 * math.pi)
        base_r = 8
        max_extra = 26
        extra = (math.sin(self._pulse_phase) + 1) / 2 * max_extra
        alpha_color = ACCENT_COLOR  # tkinter canvas has no real alpha, but
        # a thin outline reads as a glow.

        map_canvas.create_oval(
            x - base_r - extra, y - base_r - extra,
            x + base_r + extra, y + base_r + extra,
            outline=ACCENT_COLOR, width=2,
            tags="jarvis_pulse",
        )
        map_canvas.create_oval(
            x - 4, y - 4, x + 4, y + 4,
            fill=ACCENT_COLOR, outline="",
            tags="jarvis_pulse",
        )

        self.after(40, self._pulse_loop)

    # ================================================================== end
    def destroy(self):
        try:
            self._fly_animating = False
            if self._current_marker is not None:
                try:
                    self._current_marker.delete()
                except Exception:
                    pass
        finally:
            super().destroy()
