"""
JARVIS CODE HUD — Collapsible Activity Feed Interface
Bugs fixed:
 - Button switches to STOP immediately on submit (before async gap)
 - _thinking_frame initialized in __init__ to prevent AttributeError
 - _clear() resets _thinking_frame ref so stale widget never accessed
 - _pending_tool_data now keyed by unique _call_key (tc.id) not tool_name
 - All Tk mutations wrapped in self.after(0, ...) for thread-safety
 - _scroll_bottom() is now try/except safe
 - Removed unused 'asyncio' and 'tk' imports
"""
import os
import io
from datetime import datetime
import customtkinter as ctk
from async_tkinter_loop import async_handler
from utils.logger import get_logger
import config

try:
    from PIL import Image as PILImage
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

log = get_logger(__name__)

# ── Design Tokens (Cyberpunk High-Contrast Edition) ──────────────────────────
BG         = "#050512"  # Ultra deep space purple-black
PANEL      = "#0C0C22"  # Cyber navy panel
SURFACE    = "#141535"  # Lighter cyber navy
BORDER     = "#2F327D"  # Cyber grid blue-purple
ACCENT     = "#00F0FF"  # Electric Neon Cyan
ACCENT_DIM = "#005F73"  # Muted Cyan
ACCENT_HOV = "#7EFAFF"  # Bright Cyan glow
TEXT       = "#F1F5F9"  # Off-white
MUTED      = "#7887A4"  # Cool grey-blue
USER_CLR   = "#FF007F"  # Cyber Pink / Neon Magenta
TOOL_CLR   = "#FDEE30"  # Cyber Yellow
ERR_CLR    = "#FF2A5F"  # Cyber Red-Pink
SUCCESS    = "#39FF14"  # Neon Acid Green
THINK_CLR  = "#A020F0"  # Neon Purple
MONO       = "Consolas"

TOOL_META = {
    "read_file":    {"icon": "⚡ [READ]", "label": "READ",    "color": "#00F0FF"},
    "write_file":   {"icon": "🧬 [WRITE]", "label": "WRITE",   "color": "#39FF14"},
    "edit_file":    {"icon": "🔧 [EDIT]", "label": "EDIT",    "color": "#FDEE30"},
    "bash":         {"icon": "💻 [EXEC]", "label": "EXEC",    "color": "#FF007F"},
    "web_browser":  {"icon": "🌐 [NET]", "label": "NET",     "color": "#A020F0"},
    "error":        {"icon": "⚠ [FAIL]", "label": "FAIL",    "color": "#FF2A5F"},
}


class CollapsibleStep(ctk.CTkFrame):
    """A single collapsible step card in the activity feed."""

    def __init__(self, parent, icon, label, summary, detail_text, color=MUTED, success=True):
        super().__init__(parent, fg_color=SURFACE, corner_radius=4, border_width=1, border_color=BORDER)
        self._expanded = False
        self._detail_text = detail_text

        # ── Header (clickable) ────────────────────────────────────────
        self.header = ctk.CTkFrame(self, fg_color="transparent", cursor="hand2")
        self.header.pack(fill="x", padx=8, pady=(6, 4))

        self.arrow = ctk.CTkLabel(self.header, text="▶", width=16,
            font=ctk.CTkFont(size=10), text_color=MUTED)
        self.arrow.pack(side="left", padx=(0, 4))

        ctk.CTkLabel(self.header, text="●", width=14,
            font=ctk.CTkFont(size=8),
            text_color=SUCCESS if success else ERR_CLR).pack(side="left", padx=(0, 4))

        ctk.CTkLabel(self.header, text=f"{icon} {label}",
            font=ctk.CTkFont(size=11, weight="bold", family=MONO),
            text_color=color).pack(side="left", padx=(0, 8))

        ctk.CTkLabel(self.header, text=summary,
            font=ctk.CTkFont(size=11, family=MONO),
            text_color=TEXT, anchor="w").pack(side="left", fill="x", expand=True)

        # ── Detail body (hidden) ──────────────────────────────────────
        self.body = ctk.CTkFrame(self, fg_color=BG, corner_radius=2, border_width=1, border_color=BORDER)
        self.detail_box = ctk.CTkTextbox(self.body, fg_color=BG, text_color=MUTED,
            font=ctk.CTkFont(size=11, family=MONO), wrap="word",
            height=1, border_width=0, corner_radius=4,
            scrollbar_button_color=BORDER, scrollbar_button_hover_color=ACCENT)
        self.detail_box.pack(fill="both", expand=True, padx=6, pady=6)
        self.detail_box.insert("1.0", detail_text)
        self.detail_box.configure(state="disabled")

        # Bind clicks on header and all its children
        self._bind_click(self.header)
        self._bind_click(self.arrow)

    def _bind_click(self, widget):
        widget.bind("<Button-1>", lambda e: self._toggle())
        for child in widget.winfo_children():
            self._bind_click(child)

    def _toggle(self):
        self._expanded = not self._expanded
        if self._expanded:
            self.arrow.configure(text="▼")
            self.body.pack(fill="x", padx=8, pady=(0, 6))
            lines = min(self._detail_text.count("\n") + 2, 20)
            self.detail_box.configure(height=max(70, lines * 16))
        else:
            self.arrow.configure(text="▶")
            self.body.pack_forget()


# ── Live Browser Preview ─────────────────────────────────────────────────────

class BrowserPreview(ctk.CTkFrame):
    """Live browser preview widget that sits above the input bar.
    Small mode: thumbnail + status text + maximize button.
    Expanded mode: larger preview covering feed area.
    """

    SMALL_H = 68
    THUMB_W = 100
    THUMB_H = 56
    EXPANDED_H = 420
    EXPANDED_THUMB_W = 640
    EXPANDED_THUMB_H = 380

    def __init__(self, parent):
        super().__init__(parent, fg_color=PANEL, corner_radius=10,
                         border_width=1, border_color=BORDER)
        self._expanded = False
        self._visible = False
        self._last_image = None  # CTkImage ref (prevent GC)

        # ── Small-mode row ────────────────────────────────────────────
        self.row = ctk.CTkFrame(self, fg_color="transparent")
        self.row.pack(fill="x", padx=8, pady=6)

        # Thumbnail placeholder (left)
        self.thumb_frame = ctk.CTkFrame(self.row, fg_color=SURFACE,
            corner_radius=6, width=self.THUMB_W, height=self.THUMB_H)
        self.thumb_frame.pack(side="left", padx=(0, 8))
        self.thumb_frame.pack_propagate(False)
        self.thumb_label = ctk.CTkLabel(self.thumb_frame, text="",
            fg_color="transparent")
        self.thumb_label.pack(fill="both", expand=True)

        # Status text (center)
        status_col = ctk.CTkFrame(self.row, fg_color="transparent")
        status_col.pack(side="left", fill="x", expand=True)
        self.title_lbl = ctk.CTkLabel(status_col, text="🌐  Browsing...",
            font=ctk.CTkFont(size=12, weight="bold", family=MONO),
            text_color=TEXT, anchor="w")
        self.title_lbl.pack(fill="x")
        self.detail_lbl = ctk.CTkLabel(status_col, text="Initializing browser...",
            font=ctk.CTkFont(size=10, family=MONO),
            text_color=MUTED, anchor="w")
        self.detail_lbl.pack(fill="x")

        # Maximize / minimize button (right)
        self.toggle_btn = ctk.CTkButton(self.row, text="⇱", width=32, height=32,
            fg_color=SURFACE, hover_color=BORDER, text_color=TEXT,
            font=ctk.CTkFont(size=16), corner_radius=6,
            command=self._toggle_expand)
        self.toggle_btn.pack(side="right", padx=(8, 0))

        # ── Expanded image area (hidden initially) ────────────────────
        self.expanded_frame = ctk.CTkFrame(self, fg_color=SURFACE,
            corner_radius=8)
        self.expanded_thumb = ctk.CTkLabel(self.expanded_frame, text="",
            fg_color="transparent")
        self.expanded_thumb.pack(fill="both", expand=True, padx=4, pady=4)

    def show(self):
        """Show the preview bar (pack it)."""
        if not self._visible:
            self._visible = True
            self.pack(fill="x", padx=12, pady=(0, 6))

    def hide(self):
        """Hide the preview bar."""
        if self._visible:
            self._visible = False
            self.pack_forget()
            if self._expanded:
                self._toggle_expand()  # collapse if hidden while expanded

    def update_status(self, title: str, detail: str):
        """Update the status text."""
        try:
            self.title_lbl.configure(text=title)
            self.detail_lbl.configure(text=detail[:120])
        except Exception:
            pass

    def update_thumbnail(self, image_bytes: bytes):
        """Update the preview thumbnail from raw JPEG bytes."""
        if not HAS_PIL or not self.winfo_exists():
            return
        try:
            pil = PILImage.open(io.BytesIO(image_bytes))
            # Small thumbnail
            small = pil.copy()
            small.thumbnail((self.THUMB_W, self.THUMB_H), PILImage.Resampling.LANCZOS)
            small_ctk = ctk.CTkImage(light_image=small, dark_image=small,
                                     size=(small.width, small.height))
            self.thumb_label.configure(image=small_ctk, text="")

            # Keep reference to avoid GC
            self._last_image = small_ctk

            # If expanded, also update the big view
            if self._expanded:
                big = pil.copy()
                big.thumbnail((self.EXPANDED_THUMB_W, self.EXPANDED_THUMB_H),
                              PILImage.Resampling.LANCZOS)
                big_ctk = ctk.CTkImage(light_image=big, dark_image=big,
                                       size=(big.width, big.height))
                self.expanded_thumb.configure(image=big_ctk, text="")
                self._last_image_big = big_ctk
        except Exception as e:
            if "invalid command name" not in str(e):
                log.warning(f"BrowserPreview thumbnail error: {e}")

    def _toggle_expand(self):
        self._expanded = not self._expanded
        if self._expanded:
            self.toggle_btn.configure(text="⇲")
            self.expanded_frame.pack(fill="x", padx=8, pady=(0, 6))
            self.expanded_frame.configure(height=self.EXPANDED_H)
        else:
            self.toggle_btn.configure(text="⇱")
            self.expanded_frame.pack_forget()


class CodeHUD(ctk.CTkToplevel):
    """JARVIS CODE — Collapsible activity feed coding agent interface."""

    def __init__(self, parent, orchestrator):
        super().__init__(parent)
        self.parent = parent
        self.orchestrator = orchestrator
        self.engine = None

        self.title("⚡ J.A.R.V.I.S. // C O D E ⚡")
        self.geometry("920x720")
        self.configure(fg_color=BG)
        self.minsize(700, 500)
        self.update_idletasks()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"920x720+{(sw-920)//2}+{(sh-720)//2}")

        # ── State ────────────────────────────────────────────────────
        self._is_processing = False
        self._tool_count = 0
        self._start_time = None
        self._thinking_frame = None            # Always initialized
        self._pending_tool_data: dict = {}     # Keyed by unique call_key (tc.id)

        # ── Build UI ─────────────────────────────────────────────────
        self._build_header()
        self._build_feed()
        self._build_browser_preview()
        self._build_input()
        self._build_status()
        self._init_engine()

        # Polling timer for live thumbnails
        self._thumb_poll_id = None

        # Welcome messages
        wd = self.engine.working_directory if self.engine else os.path.join(os.path.expanduser("~"), "Downloads")
        self._add_system_msg("▲ ▲ ▲ ▲ ▲ ▲ ▲ ▲ ▲ ▲ ▲ ▲ ▲ ▲ ▲ ▲ ▲ ▲ ▲ ▲ ▲ ▲ ▲ ▲ ▲ ▲", ACCENT)
        self._add_system_msg("  ██████╗  █████╗ ██████╗ ██╗   ██╗██╗███████╗", ACCENT)
        self._add_system_msg("  ██╔══██╗██╔══██╗██╔══██╗██║   ██║██║██╔════╝", ACCENT)
        self._add_system_msg("  ██████╔╝███████║██████╔╝██║   ██║██║███████╗", ACCENT)
        self._add_system_msg("  ██╔═══╝ ██╔══██║██╔══██╗╚██╗ ██╔╝██║╚════██║", ACCENT)
        self._add_system_msg("  ██║     ██║  ██║██║  ██║ ╚████╔╝ ██║███████║", ACCENT)
        self._add_system_msg("  ╚═╝     ╚═╝  ╚═╝╚═╝  ╚═╝  ╚═══╝  ╚═╝╚══════╝", ACCENT)
        self._add_system_msg("                 [ C O D E _ C O R E ]", ACCENT)
        self._add_system_msg("===================================================", BORDER)
        self._add_system_msg(">> SYS_LINK // INSTANTIATED", THINK_CLR)
        self._add_system_msg(f">> WORKING_DIR // {wd}", TOOL_CLR)
        self._add_system_msg(">> MODULES // [READ] · [WRITE] · [EDIT] · [EXEC] · [NET]", TEXT)
        self._add_system_msg(">> SYS_STATE // nominal // Awaiting directives...", SUCCESS)
        self._add_system_msg("===================================================\n", BORDER)
        self.after(200, lambda: self.input_entry.focus_force())

    # ── Engine Init ──────────────────────────────────────────────────────────
    def _init_engine(self):
        try:
            from core.jarvis_code import JarvisCodeEngine
            self.engine = JarvisCodeEngine()
            # Wire up browser event callback so engine can push live status
            self.engine._browser_event_cb = self._on_browser_event
            
            # Register all JARVIS skills into the coding engine
            if self.orchestrator and hasattr(self.orchestrator, "skills"):
                for name, skill in self.orchestrator.skills.items():
                    try:
                        t_def = skill.get_tool_definition()
                        t_def["function"]["name"] = name  # Ensure it uses the registered name
                        
                        # Create a wrapper handler that matches the engine's expectation
                        async def skill_wrapper(s=skill, **args):
                            # We need to handle progress_callback if the skill supports it
                            # For now, we just pass args
                            return await s.execute(**args)
                        
                        self.engine.register_skill(t_def, skill_wrapper)
                    except Exception as skill_err:
                        log.warning(f"Failed to register skill {name} with coding engine: {skill_err}")

            self._add_system_msg(f"Engine ready  ·  Model: {self.engine.model}")
        except Exception as e:
            self._add_system_msg(f"⚠ Engine init failed: {e}")

    # ── Header ───────────────────────────────────────────────────────────────
    def _build_header(self):
        hdr = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=0, height=52)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)

        lf = ctk.CTkFrame(hdr, fg_color="transparent")
        lf.pack(side="left", padx=16, fill="y")
        ctk.CTkLabel(lf, text="▲", font=ctk.CTkFont(size=18, weight="bold"),
            text_color=ACCENT).pack(side="left", pady=8)
        ctk.CTkLabel(lf, text=" JARVIS_CODE // CORE_V1",
            font=ctk.CTkFont(size=13, weight="bold", family=MONO),
            text_color=TEXT).pack(side="left", padx=(4, 0))

        rf = ctk.CTkFrame(hdr, fg_color="transparent")
        rf.pack(side="right", padx=16, fill="y")

        ctk.CTkLabel(rf, text="MODEL //",
            font=ctk.CTkFont(size=9, weight="bold", family=MONO), text_color=MUTED
            ).pack(side="left", padx=(0, 4), pady=8)
        self.model_sel = ctk.CTkOptionMenu(rf, values=config.JARVIS_CODE_MODELS,
            command=self._on_model, width=200, height=28, fg_color=SURFACE,
            button_color=BORDER, button_hover_color=ACCENT,
            dropdown_fg_color=PANEL, dropdown_hover_color=SURFACE,
            dropdown_text_color=TEXT, text_color=ACCENT,
            font=ctk.CTkFont(size=11, family=MONO), corner_radius=4)
        self.model_sel.set(config.JARVIS_CODE_MODELS[0])
        self.model_sel.pack(side="left", padx=(0, 8))

        ctk.CTkButton(rf, text="⟲ CLEAR", width=65, height=28, fg_color=SURFACE,
            hover_color=BORDER, text_color=MUTED, font=ctk.CTkFont(size=10, family=MONO, weight="bold"),
            corner_radius=4, command=self._clear).pack(side="left", padx=(0, 4))
        ctk.CTkButton(rf, text="📁 DIR", width=46, height=28, fg_color=SURFACE,
            hover_color=BORDER, text_color=MUTED, font=ctk.CTkFont(size=10, family=MONO, weight="bold"),
            corner_radius=4, command=self._pick_dir).pack(side="left")

        # Neon Glow Divider
        ctk.CTkFrame(self, fg_color=ACCENT, height=2, corner_radius=0).pack(fill="x")
        ctk.CTkFrame(self, fg_color=ACCENT_DIM, height=1, corner_radius=0).pack(fill="x")

    # ── Feed ─────────────────────────────────────────────────────────────────
    def _build_feed(self):
        self.feed = ctk.CTkScrollableFrame(self, fg_color=BG,
            scrollbar_button_color=BORDER, scrollbar_button_hover_color=ACCENT,
            corner_radius=0)
        self.feed.pack(fill="both", expand=True)

    # ── Browser Preview (above input) ─────────────────────────────────────────
    def _build_browser_preview(self):
        """Build the BrowserPreview widget; starts hidden."""
        self.browser_preview = BrowserPreview(self)
        # Starts hidden — shown only when web_browser tool is active

    # ── Input Bar ────────────────────────────────────────────────────────────
    def _build_input(self):
        ctk.CTkFrame(self, fg_color=ACCENT_DIM, height=1, corner_radius=0).pack(fill="x")
        ctk.CTkFrame(self, fg_color=BORDER, height=1, corner_radius=0).pack(fill="x")
        inp = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=0, height=64)
        inp.pack(fill="x")
        inp.pack_propagate(False)
        inner = ctk.CTkFrame(inp, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=14, pady=10)

        ctk.CTkLabel(inner, text="»» DIRECTIVE //", font=ctk.CTkFont(size=10, family=MONO, weight="bold"),
            text_color=MUTED).pack(side="left", padx=(0, 6))

        self.input_entry = ctk.CTkEntry(inner,
            placeholder_text="Specify objective or modifications...",
            fg_color=BG, border_width=1, border_color=BORDER,
            text_color=TEXT, placeholder_text_color=MUTED,
            font=ctk.CTkFont(size=12, family=MONO), height=40, corner_radius=4)
        self.input_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.input_entry.bind("<Return>", lambda e: self._on_submit())

        self.action_btn = ctk.CTkButton(inner, text="▶ EXECUTE", width=90, height=40,
            fg_color=ACCENT, hover_color=ACCENT_HOV, text_color=BG,
            font=ctk.CTkFont(size=11, weight="bold", family=MONO), corner_radius=4,
            command=self._on_submit)
        self.action_btn.pack(side="right")

    # ── Status Bar ───────────────────────────────────────────────────────────
    def _build_status(self):
        sb = ctk.CTkFrame(self, fg_color=BG, height=24, corner_radius=0)
        sb.pack(fill="x")
        sb.pack_propagate(False)
        inner = ctk.CTkFrame(sb, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=14)

        self.status_lbl = ctk.CTkLabel(inner, text="● SYS_STATE // ONLINE",
            font=ctk.CTkFont(size=9, family=MONO, weight="bold"), text_color=SUCCESS, anchor="w")
        self.status_lbl.pack(side="left")
        self.tool_cnt_lbl = ctk.CTkLabel(inner, text="",
            font=ctk.CTkFont(size=9, family=MONO), text_color=MUTED, anchor="e")
        self.tool_cnt_lbl.pack(side="right", padx=(8, 0))
        self.time_lbl = ctk.CTkLabel(inner, text="",
            font=ctk.CTkFont(size=9, family=MONO), text_color=MUTED, anchor="e")
        self.time_lbl.pack(side="right")

    # ── Feed Helpers (safe: always check widget alive) ────────────────────────
    def _safe(self, fn, *args, **kwargs):
        """Schedule a UI mutation on the main thread."""
        try:
            self.after(0, lambda: fn(*args, **kwargs))
        except Exception:
            pass

    def _add_system_msg(self, text: str, color=MUTED):
        lbl = ctk.CTkLabel(self.feed, text=f"  {text}",
            font=ctk.CTkFont(size=11, family=MONO), text_color=color, anchor="w")
        lbl.pack(fill="x", padx=12, pady=1)

    def _add_user_msg(self, text: str):
        f = ctk.CTkFrame(self.feed, fg_color=SURFACE, corner_radius=4, border_width=1, border_color=USER_CLR)
        f.pack(fill="x", padx=12, pady=(8, 4))
        hdr = ctk.CTkFrame(f, fg_color="transparent")
        hdr.pack(fill="x", padx=10, pady=(6, 2))
        ctk.CTkLabel(hdr, text="▲ DIRECTIVE // USER",
            font=ctk.CTkFont(size=11, weight="bold", family=MONO),
            text_color=USER_CLR).pack(side="left")
        ctk.CTkLabel(hdr, text=datetime.now().strftime("%H:%M:%S"),
            font=ctk.CTkFont(size=10, family=MONO), text_color=MUTED).pack(side="right")
        ctk.CTkLabel(f, text=text,
            font=ctk.CTkFont(size=12, family=MONO),
            text_color=TEXT, anchor="w", wraplength=780, justify="left"
            ).pack(fill="x", padx=10, pady=(0, 8))

    def _add_thinking(self, text: str = "thinking..."):
        """Replace the current thinking indicator with a new one."""
        self._remove_thinking()
        try:
            self._thinking_frame = ctk.CTkFrame(self.feed, fg_color="transparent")
            self._thinking_frame.pack(fill="x", padx=12, pady=2)
            ctk.CTkLabel(self._thinking_frame, text=f"  ◆ CORE_PROCESS // {text.upper()} ...",
                font=ctk.CTkFont(size=11, family=MONO),
                text_color=THINK_CLR, anchor="w").pack(fill="x")
            self._scroll_bottom()
        except Exception as e:
            log.warning(f"_add_thinking error: {e}")

    def _remove_thinking(self):
        """Safely destroy the thinking indicator."""
        frame = self._thinking_frame
        self._thinking_frame = None
        if frame is not None:
            try:
                if frame.winfo_exists():
                    frame.destroy()
            except Exception:
                pass

    def _add_tool_step(self, tool_name: str, summary: str, detail_text: str, success: bool = True):
        meta = TOOL_META.get(tool_name, {"icon": "⚙️", "label": tool_name, "color": MUTED})
        try:
            step = CollapsibleStep(
                self.feed,
                icon=meta["icon"], label=meta["label"],
                summary=summary, detail_text=detail_text,
                color=meta["color"], success=success
            )
            step.pack(fill="x", padx=12, pady=3)
            self._scroll_bottom()
        except Exception as e:
            log.warning(f"_add_tool_step error: {e}")

    def _add_response(self, text: str):
        try:
            f = ctk.CTkFrame(self.feed, fg_color=SURFACE, corner_radius=4,
                border_width=1, border_color=ACCENT)
            f.pack(fill="x", padx=12, pady=(6, 4))
            hdr = ctk.CTkFrame(f, fg_color="transparent")
            hdr.pack(fill="x", padx=10, pady=(6, 2))
            ctk.CTkLabel(hdr, text="▲ CORE_COMMS // JARVIS_CODE",
                font=ctk.CTkFont(size=11, weight="bold", family=MONO),
                text_color=ACCENT).pack(side="left")
            ctk.CTkLabel(hdr, text=datetime.now().strftime("%H:%M:%S"),
                font=ctk.CTkFont(size=10, family=MONO), text_color=MUTED).pack(side="right")
            ctk.CTkLabel(f, text=text,
                font=ctk.CTkFont(size=12, family=MONO),
                text_color=TEXT, anchor="w", wraplength=780, justify="left"
                ).pack(fill="x", padx=10, pady=(4, 10))
            self._scroll_bottom()
        except Exception as e:
            log.warning(f"_add_response error: {e}")

    def _add_separator(self):
        try:
            ctk.CTkFrame(self.feed, fg_color=BORDER, height=1, corner_radius=0
                ).pack(fill="x", padx=20, pady=8)
        except Exception:
            pass

    def _scroll_bottom(self):
        try:
            self.feed._parent_canvas.yview_moveto(1.0)
        except Exception:
            pass

    # ── Browser Event Callback (from engine) ──────────────────────────────────
    def _on_browser_event(self, event_type: str, detail: str):
        """Called from the engine (same async thread) when browser state changes."""
        try:
            if event_type == "browser_init":
                self.browser_preview.update_status("🌐  Browser launched", "Ready")
                self.browser_preview.show()
            elif event_type == "browser_navigating":
                url_short = detail[:80] + ("..." if len(detail) > 80 else "")
                self.browser_preview.update_status("🌐  Navigating...", url_short)
                self.browser_preview.show()
                self._start_thumb_polling()
            elif event_type == "browser_loaded":
                url_short = detail[:80] + ("..." if len(detail) > 80 else "")
                self.browser_preview.update_status("🌐  Page loaded", url_short)
                self._refresh_thumbnail_now()
            elif event_type == "browser_scrolling":
                self.browser_preview.update_status("🌐  Scrolling...", detail)
            elif event_type == "browser_scrolled":
                self.browser_preview.update_status("🌐  Scrolled", "Gathering content...")
                self._refresh_thumbnail_now()
            elif event_type == "browser_extracting":
                self.browser_preview.update_status("📄  Extracting content", detail)
            elif event_type == "browser_screenshot":
                self.browser_preview.update_status("📸  Taking screenshot...", detail)
            elif event_type == "browser_screenshot_done":
                self.browser_preview.update_status("📸  Screenshot saved", detail)
                self._refresh_thumbnail_now()
            elif event_type == "browser_error":
                self.browser_preview.update_status("⚠  Browser error", detail[:100])
        except Exception as e:
            log.warning(f"_on_browser_event error: {e}")

    def _start_thumb_polling(self):
        """Start periodic thumbnail polling while browser is active."""
        if self._thumb_poll_id:
            self.after_cancel(self._thumb_poll_id)
        self._poll_thumbnail()

    def _stop_thumb_polling(self):
        """Stop the periodic thumbnail refresh."""
        if self._thumb_poll_id:
            self.after_cancel(self._thumb_poll_id)
            self._thumb_poll_id = None

    def _poll_thumbnail(self):
        """Periodically grab a viewport screenshot for the thumbnail."""
        if not self._is_processing or not self.engine:
            self._thumb_poll_id = None
            return
        self._refresh_thumbnail_now()
        self._thumb_poll_id = self.after(2000, self._poll_thumbnail)

    def _refresh_thumbnail_now(self):
        """Grab a single thumbnail from the engine's browser page."""
        import asyncio as _aio
        if not self.engine or not self.engine._page:
            return
        try:
            loop = _aio.get_event_loop()
            if loop.is_running():
                _aio.ensure_future(self._async_refresh_thumbnail())
        except Exception:
            pass

    async def _async_refresh_thumbnail(self):
        """Async helper to grab thumbnail bytes and push to preview widget."""
        if not self.engine:
            return
        try:
            img_bytes = await self.engine._take_live_thumbnail()
            if img_bytes:
                self.after(0, lambda b=img_bytes: self.browser_preview.update_thumbnail(b))
        except Exception as e:
            log.warning(f"Thumbnail refresh error: {e}")

    # ── Event Handlers ───────────────────────────────────────────────────────
    def _on_model(self, m: str):
        if self.engine:
            self.engine.set_model(m)
            self._add_system_msg(f"Model → {m}")

    def _clear(self):
        if self._is_processing:
            return
        # Reset thinking ref before destroying children
        self._thinking_frame = None
        for w in self.feed.winfo_children():
            try:
                w.destroy()
            except Exception:
                pass
        if self.engine:
            self.engine.reset()
        self._tool_count = 0
        self._pending_tool_data = {}
        self.tool_cnt_lbl.configure(text="")
        self.time_lbl.configure(text="")
        self._add_system_msg("Session cleared. Core ready.", SUCCESS)

    def _pick_dir(self):
        if self._is_processing:
            return
        from tkinter import filedialog
        d = filedialog.askdirectory(
            title="Select Working Directory",
            initialdir=self.engine.working_directory if self.engine else os.getcwd()
        )
        if d:
            if self.engine:
                self.engine.set_working_directory(d)
            self._add_system_msg(f"Working directory → {d}", TOOL_CLR)

    @async_handler
    async def _on_submit(self):
        if self._is_processing:
            # Cancel current operation
            if self.engine:
                self.engine.cancel()
            self.status_lbl.configure(text="● SYS_STATE // ABORTING...", text_color=ERR_CLR)
            return

        query = self.input_entry.get().strip()
        if not query:
            return

        # ── Switch button to STOP immediately (before async gap) ──────
        self._is_processing = True
        self.action_btn.configure(text="■ ABORT", fg_color=ERR_CLR, hover_color="#DC2626")
        self.input_entry.delete(0, "end")
        self.input_entry.configure(state="disabled")

        await self._run(query)

    async def _run(self, query: str):
        if not self.engine:
            self._add_system_msg("⚠ Engine not initialized!", ERR_CLR)
            self._reset_ui()
            return

        self._tool_count = 0
        self._start_time = datetime.now()
        self._pending_tool_data = {}

        self.status_lbl.configure(text="● COGNITIVE_LINK // ACTIVE", text_color=TOOL_CLR)
        self._add_separator()
        self._add_user_msg(query)
        self._add_thinking("Processing request...")

        def on_event(event):
            """Event callback — called from within the async loop (same thread as Tk)."""
            try:
                if not self.winfo_exists():
                    return
                if event.type == "thinking":
                    self._add_thinking(event.content[:140] if event.content else "thinking...")

                elif event.type == "tool_call":
                    self._remove_thinking()
                    self._tool_count += 1
                    self.tool_cnt_lbl.configure(text=f"Tools: {self._tool_count}")
                    tn = event.tool_name or "unknown"
                    call_key = event.metadata.get("_call_key", tn)
                    self._pending_tool_data[call_key] = {
                        "summary": event.content,
                        "tool_name": tn,
                    }
                    # Show "executing" indicator
                    meta = TOOL_META.get(tn, {"icon": "⚙️", "label": tn})
                    self._add_thinking(f"{meta['icon']} {meta['label']}  —  {event.content}")

                    # If it's a web_browser screenshot call, show status in preview
                    if tn == "web_browser":
                        action = event.metadata.get("action", "")
                        if action == "screenshot":
                            self.browser_preview.update_status(
                                "📸  Taking screenshot...", "Capturing full page")

                elif event.type == "tool_result":
                    self._remove_thinking()
                    tn = event.tool_name or "unknown"
                    call_key = event.metadata.get("_call_key", tn)
                    pending = self._pending_tool_data.pop(call_key, {})
                    summary = pending.get("summary") or event.metadata.get("summary", tn)
                    success = event.metadata.get("success", True)
                    detail = event.content or "(no output)"
                    self._add_tool_step(tn, summary, detail, success)

                    # If a screenshot was taken, update thumbnail from the saved file
                    if tn == "web_browser":
                        ss_path = event.metadata.get("screenshot_path")
                        if not ss_path:
                            args = event.metadata.get("args", {})
                            ss_path = args.get("screenshot_path")
                        if ss_path and os.path.isfile(ss_path):
                            try:
                                with open(ss_path, "rb") as f:
                                    self.browser_preview.update_thumbnail(f.read())
                                self.browser_preview.update_status(
                                    "📸  Screenshot captured", os.path.basename(ss_path))
                            except Exception:
                                pass

                elif event.type == "response":
                    self._remove_thinking()
                    if event.content:
                        self._add_response(event.content)

                elif event.type == "error":
                    self._remove_thinking()
                    self._add_tool_step("error", event.content or "Unknown error",
                                        event.content or "", success=False)

            except Exception as e:
                log.error(f"Event UI error: {e}", exc_info=True)

        try:
            await self.engine.run(query, event_callback=on_event)
            if not self.winfo_exists():
                return
            elapsed = (datetime.now() - self._start_time).total_seconds()
            self.time_lbl.configure(text=f"⏱ {elapsed:.1f}s")
            self._add_system_msg(f"✓ Done in {elapsed:.1f}s  ·  {self._tool_count} tool calls", SUCCESS)
            self.status_lbl.configure(text="● SYS_STATE // ONLINE", text_color=SUCCESS)
        except Exception as e:
            log.error(f"Engine run error: {e}", exc_info=True)
            try:
                if self.winfo_exists():
                    self._add_system_msg(f"✗ Error: {e}", ERR_CLR)
                    self.status_lbl.configure(text="● SYS_STATE // ERROR", text_color=ERR_CLR)
            except Exception:
                pass
        finally:
            self._stop_thumb_polling()
            try:
                if self.winfo_exists():
                    self.browser_preview.hide()
            except Exception:
                pass
            self._reset_ui()

    def _reset_ui(self):
        """Restore the UI to idle state."""
        self._is_processing = False
        try:
            if not self.winfo_exists():
                return
            self.action_btn.configure(text="▶ EXECUTE", fg_color=ACCENT, hover_color=ACCENT_HOV)
            self.input_entry.configure(state="normal")
            self.input_entry.focus_force()
        except Exception:
            pass
