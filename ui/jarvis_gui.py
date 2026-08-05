import asyncio
import os
import sys
import tkinter as tk
from datetime import datetime, timedelta
import customtkinter as ctk
import psutil
from PIL import Image, ImageDraw
from async_tkinter_loop import async_handler
from utils.logger import get_logger
from ui.voice_hud import VoiceHUD
from ui.maps_hud import MapsHUD
import config
import math

log = get_logger(__name__)

# System Colors (Lighter Modern Palette)
# Advanced Tactical HUD Colors
BG_COLOR = "#020617"           # Deepest Navy
ACCENT_COLOR = "#22D3EE"        # Hyper Cyan
SECONDARY_BG = "#0F172A"       # Darker Slate
PANEL_BG = "#0F172A"           # Panel Background
TEXT_COLOR = "#F8FAFC"
MUTED_TEXT = "#64748B"
BORDER_COLOR = "#1E293B"
CAUTION_COLOR = "#F59E0B"
SUCCESS_COLOR = "#10B981"
GLOW_COLOR = "#0891B2"

class JarvisGUI(ctk.CTk):
    """
    Main GUI window for JARVIS.
    Matches the upgraded 3-column UI design.
    """
    def __init__(self, orchestrator, use_voice=False):
        super().__init__()
        self.orchestrator = orchestrator
        self.use_voice_on_startup = use_voice

        self.title("J.A.R.V.I.S. HUB")
        # Go a bit larger to fit 3 columns nicely
        self.geometry("1400x800")
        self.configure(fg_color=BG_COLOR)
        
        self.state('zoomed')

        self.start_time = datetime.now()

        # Voice state
        self.is_voice_mode = False
        self.is_listening = False

        # File uploads state
        self.current_attachments = []

        # Window dragging state
        self._drag_data = {"x": 0, "y": 0}

        # Chat now lives in a SEPARATE window. We keep a canonical message log so
        # every backend callback (on_jarvis_response, thinking steps, screenshots)
        # works whether or not the chat window happens to be open.
        self.chat_log = []          # [{kind, sender, text, image}]
        self.chat_window = None
        self._thinking_active = False
        self.thinking_steps = []
        self.last_transmission = ""

        # Build the S.H.I.E.L.D-OS style animated dashboard (canvas + widgets).
        # It creates the telemetry/clock/selector widgets back on `self` under
        # their legacy attribute names so the metrics loop keeps working as-is.
        from ui.hud_dashboard import Dashboard
        self.dashboard = Dashboard(self)

        # Start metrics update loop
        self.on_jarvis_response("Good day, Sir. All systems are nominal. How may I assist you?")
        self._update_metrics_loop()

        self.voice_hud = None
        self.orchestrator.voice._on_wake_callback = self._on_jarvis_wake

        # Cinematic boot intro -- plays once on top of the freshly-built HUB,
        # then dissolves to reveal it. Voice auto-activates only after it ends.
        self._intro = None
        self.after(40, self._play_boot_intro)

    def _play_boot_intro(self):
        """Overlay the cinematic boot sequence, then start post-boot actions."""
        try:
            from ui.intro import CinematicIntro
        except Exception:
            self._after_boot_intro()
            return

        def _done():
            self._intro = None
            self._after_boot_intro()

        try:
            self._intro = CinematicIntro(self, on_complete=_done)
            self._intro.start()
        except Exception:
            self._after_boot_intro()

    def _after_boot_intro(self):
        """Things that should only happen once the intro has cleared."""
        # Auto-activate voice if requested
        if self.use_voice_on_startup:
            self.after(800, lambda: self._toggle_voice_mode())

    def _center_window(self):
        self.update_idletasks()
        width = self.winfo_width()
        height = self.winfo_height()
        x = (self.winfo_screenwidth() // 2) - (width // 2)
        y = (self.winfo_screenheight() // 2) - (height // 2)
        self.geometry(f'{width}x{height}+{x}+{y}')

    # ------------------------------------------------------------------ #
    #  CHAT  (now hosted in a separate ChatWindow; backed by self.chat_log)
    # ------------------------------------------------------------------ #
    def _open_chat_window(self):
        """Open (or focus) the dedicated COMMS chat window."""
        if self.chat_window is not None:
            try:
                if self.chat_window.winfo_exists():
                    self.chat_window.deiconify()
                    self.chat_window.focus()
                    self.chat_window.lift()
                    return
            except Exception:
                pass
        self.chat_window = ChatWindow(self)
        self._render_chat()

    def _render_chat(self):
        """Repaint the chat window from the canonical log (if it is open)."""
        win = self.chat_window
        if win is None:
            return
        try:
            if win.winfo_exists():
                win.render(self.chat_log, self._thinking_active, self.thinking_steps)
        except Exception:
            pass

    def _add_message(self, sender: str, message: str, color: str = "white"):
        self.chat_log.append({"kind": "msg", "sender": sender, "text": message,
                              "ts": datetime.now().strftime("%H:%M")})
        if sender == "JARVIS":
            self.last_transmission = message
        self._render_chat()

    def _display_screenshot_inline(self, image_base64: str, filepath: str = ""):
        if not image_base64:
            return
        self.chat_log.append({"kind": "image", "image": image_base64})
        self._render_chat()

    def _show_screenshot_popup(self, image_base64: str, filepath: str = ""):
        pass  # Optional popup logic can stay omitted or re-added

    def _send_to_cast_sync(self, data):
        if hasattr(self, "cast_ws") and self.cast_ws:
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    loop.create_task(self._send_to_cast(data))
            except Exception:
                pass

    async def _send_to_cast(self, data):
        if hasattr(self, "cast_ws") and self.cast_ws:
            try:
                import json
                await self.cast_ws.send(json.dumps(data))
            except Exception:
                pass

    def on_user_input(self, text: str):
        self._add_message("YOU", text, "white")
        self._send_to_cast_sync({"type": "chat_message", "role": "user", "content": text})

    def on_jarvis_response(self, text: str):
        self._remove_thinking()
        self._add_message("JARVIS", text, "white")
        self.set_status("SYSTEM READY", "#4ade80")
        self._send_to_cast_sync({"type": "chat_message", "role": "jarvis", "content": text})

    def display_screenshots(self, screenshots: list):
        if not screenshots:
            return
        self.chat_log.append({"kind": "note", "text": "[Screenshot Attached]"})
        for screenshot in screenshots:
            if screenshot.get("image_base64"):
                self._display_screenshot_inline(screenshot["image_base64"], screenshot.get("path", ""))
                self._send_to_cast_sync({"type": "image", "content": screenshot["image_base64"]})
        self._render_chat()

    def show_thinking(self):
        self.set_status("PROCESSING...", ACCENT_COLOR)
        self._thinking_active = True
        self.thinking_steps = []
        self._render_chat()
        self._send_to_cast_sync({"type": "status", "content": "Processing..."})

    def _remove_thinking(self):
        self._thinking_active = False
        self.thinking_steps = []
        self._render_chat()

    def add_thinking_step(self, step_text: str, is_delta: bool = False, overwrite_last: bool = False):
        self._send_to_cast_sync({"type": "think", "content": step_text})
        if not self._thinking_active:
            self._thinking_active = True
            self.thinking_steps = []
        if is_delta and self.thinking_steps:
            self.thinking_steps[-1] += step_text
        else:
            self.thinking_steps.append(step_text)
        self._render_chat()

    def set_status(self, text: str, color: str = ACCENT_COLOR):
        try:
            self.status_label.configure(text=text.upper(), text_color=color)
        except Exception:
            pass
        win = self.chat_window
        if win is not None:
            try:
                if win.winfo_exists():
                    win.set_status(text, color)
            except Exception:
                pass

    @async_handler
    async def _on_send_click(self):
        query = self.entry.get()
        if not query.strip(): return
        self.entry.delete(0, "end")
        await self._process_user_query(query)

    async def _process_user_query(self, query: str):
        self.on_user_input(query)
        
        # Process any staged attachments first
        if self.current_attachments:
            self.show_thinking()
            self.add_thinking_step("Uploading files to Secure Core...")
            for f_path in self.current_attachments:
                self.orchestrator.handle_file_upload(f_path)
            
            # Clear stage
            self.current_attachments = []
            self._refresh_attachments_view()
            self._remove_thinking()

        self.show_thinking()
        
        is_sharing = getattr(self, "screen_share_active", False)
        response = await self.orchestrator._process_message(query, self, is_screen_share=is_sharing)
        if response:
            self.on_jarvis_response(response)
            await self.orchestrator.voice.speak(response)

    def _on_upload_click(self):
        """Open file dialog and stage files for upload."""
        from tkinter import filedialog
        files = filedialog.askopenfilenames(
            title="Select Files for JARVIS",
            filetypes=[
                ("All Supported", "*.pdf *.png *.jpg *.jpeg *.xlsx *.csv *.docx *.txt"),
                ("Documents", "*.pdf *.docx *.txt"),
                ("Data", "*.xlsx *.csv"),
                ("Images", "*.png *.jpg *.jpeg"),
                ("All Files", "*.*")
            ]
        )
        if files:
            for f in files:
                if f not in self.current_attachments:
                    self.current_attachments.append(f)
            self._refresh_attachments_view()

    def _refresh_attachments_view(self):
        """Update the staged-files preview inside the chat window (if open)."""
        # The attachment preview lives in the separate ChatWindow now. If it is
        # not open, staging still works silently (files send on next directive).
        frame = getattr(self, "attachment_frame", None)
        if frame is None:
            return
        try:
            if not frame.winfo_exists():
                return
        except Exception:
            return
        for child in self.attachment_frame.winfo_children():
            child.destroy()
        
        if not self.current_attachments:
            # Show "Drop here" box if empty but session has started (optional aesthetic)
            self.attachment_frame.configure(height=40)
            placeholder = ctk.CTkFrame(self.attachment_frame, fg_color=BG_COLOR, border_width=1, border_color=BORDER_COLOR, corner_radius=10, height=35)
            placeholder.pack(fill="x", padx=10, pady=5)
            ctk.CTkLabel(placeholder, text="📎 Add your files here / drop them", font=ctk.CTkFont(size=10, family="Consolas"), text_color=BORDER_COLOR).pack(expand=True)
            return

        self.attachment_frame.configure(height=60)
        for f_path in self.current_attachments:
            name = os.path.basename(f_path)
            ext = os.path.splitext(name)[1].lower()
            
            f_box = ctk.CTkFrame(self.attachment_frame, fg_color=SECONDARY_BG, corner_radius=10)
            f_box.pack(side="left", padx=5, pady=5)
            
            # Icon based on type
            icon = "📄"
            if ext in [".png", ".jpg", ".jpeg"]: icon = "🖼️"
            elif ext in [".pdf"]: icon = "📕"
            elif ext in [".xlsx", ".csv"]: icon = "📊"
            
            lbl = ctk.CTkLabel(f_box, text=f"{icon} {name[:15]}...", font=ctk.CTkFont(size=10, family="Consolas"), text_color=TEXT_COLOR)
            lbl.pack(side="left", padx=(10, 5), pady=5)
            
            # Remove button
            rem_btn = ctk.CTkButton(
                f_box, text="✕", width=20, height=20, fg_color="transparent", 
                text_color="#EF4444", hover_color="#7F1D1D", font=("Consolas", 10, "bold"),
                command=lambda p=f_path: self._remove_attachment(p)
            )
            rem_btn.pack(side="right", padx=5)

    def _remove_attachment(self, path):
        if path in self.current_attachments:
            self.current_attachments.remove(path)
        self._refresh_attachments_view()

    @async_handler
    async def _toggle_voice_mode(self):
        if not self.is_voice_mode:
            self.vortex_status.configure(text="CORE_STATUS: CONNECTING...", text_color=CAUTION_COLOR)
            success = await self.orchestrator.voice.connect()
            if success:
                self.is_voice_mode = True
                self.orchestrator.voice.is_awake = True
                self.vortex_status.configure(text="CORE_STATUS: VOICE_ACTIVE", text_color=SUCCESS_COLOR)
                
                # Only start listener if not already running (orchestrator may have started it)
                if not self.orchestrator.voice._recv_running:
                    asyncio.create_task(self.orchestrator.voice.listen_continuous(self._on_voice_transcript))
                
                await asyncio.sleep(0.5)
                await self._speak_voice_startup_context()
            else:
                self.vortex_status.configure(text="CORE_STATUS: CONN_FAILED", text_color=CAUTION_COLOR)
        else:
            self.is_voice_mode = False
            self.orchestrator.voice.is_listening = False
            self.orchestrator.voice.is_awake = False
            self.vortex_status.configure(text="CORE_STATUS: STABLE", text_color=SUCCESS_COLOR)
            await self.orchestrator.voice.disconnect()

    async def _speak_voice_startup_context(self):
        reminder_brief = await self.orchestrator.get_reminder_brief()
        message = getattr(self.orchestrator, "pending_routine_message", "")
        if message:
            await self.orchestrator.voice.speak(f"Voice is online. {reminder_brief} {message}")
            return

        proposal = self.orchestrator.proactive.build_startup_proposal()
        if proposal:
            self.orchestrator.pending_routine = proposal.routine
            self.orchestrator.pending_routine_message = proposal.message
            self.on_jarvis_response(proposal.message)
            await self.orchestrator.voice.speak(f"Voice is online. {reminder_brief} {proposal.message}")
            return

        await self.orchestrator.voice.speak(f"Hello Sir, I am JARVIS. Systems are fully functional and I am ready to assist you. How can I help today?")

    @async_handler
    async def _on_jarvis_wake(self):
        if not self.orchestrator.voice.is_awake:
            self.orchestrator.voice.is_awake = True
            self.vortex_status.configure(text="CORE_STATUS: LISTENING", text_color=CAUTION_COLOR)
            self.show_thinking()
            await self.orchestrator.voice.speak("Yes, Sir?")

    def _on_model_change(self, model_name: str):
        """Handle model change from selector."""
        self.orchestrator.brain.set_model(model_name)
        self.on_jarvis_response(f"Switching core intelligence to: {model_name}. Context and history preserved, Sir.")

    def _on_zen_model_change(self, model_name: str):
        """Handle model change from the ZEN selector."""
        self.orchestrator.brain.set_model(model_name)
        self.on_jarvis_response(f"Switching core intelligence to ZEN model: {model_name}. Context and history preserved, Sir.")

    def _open_camera_hud(self):
        self.open_webcam_assistant()

    def open_webcam_assistant(self):
        from ui.webcam_assistant_hud import WebcamAssistantHUD
        if not hasattr(self, 'webcam_assistant_win') or self.webcam_assistant_win is None or not self.webcam_assistant_win.winfo_exists():
            self.webcam_assistant_win = WebcamAssistantHUD(self, self.orchestrator)
        else:
            self.webcam_assistant_win.focus()
        return self.webcam_assistant_win

    def _open_mind_control(self):
        from ui.mind_control_hud import MindControlHUD
        if not hasattr(self, 'mind_hud_win') or self.mind_hud_win is None or not self.mind_hud_win.winfo_exists():
            self.mind_hud_win = MindControlHUD(self, self.orchestrator)
            self.mind_hud_win.grab_set()
        else:
            self.mind_hud_win.focus()

    def _open_eye_control(self):
        from ui.eye_control_hud import EyeControlHUD
        if not hasattr(self, 'eye_hud_win') or self.eye_hud_win is None or not self.eye_hud_win.winfo_exists():
            self.eye_hud_win = EyeControlHUD(self, self.orchestrator)
        else:
            self.eye_hud_win.focus()

    def _open_connections_hub(self):
        if not hasattr(self, 'conn_hub_win') or self.conn_hub_win is None or not self.conn_hub_win.winfo_exists():
            self.conn_hub_win = ConnectionsHub(self, self.orchestrator)
            self.conn_hub_win.grab_set()
        else:
            self.conn_hub_win.focus()

    def _open_cron_jobs(self):
        from ui.cron_jobs_hud import CronJobsHUD
        if not hasattr(self, 'cron_jobs_win') or self.cron_jobs_win is None or not self.cron_jobs_win.winfo_exists():
            self.cron_jobs_win = CronJobsHUD(self, self.orchestrator)
            self.cron_jobs_win.grab_set()
        else:
            self.cron_jobs_win.focus()

    def _open_reminders(self):
        from ui.reminders_hud import RemindersHUD
        if not hasattr(self, 'reminders_win') or self.reminders_win is None or not self.reminders_win.winfo_exists():
            self.reminders_win = RemindersHUD(self, self.orchestrator)
            self.reminders_win.grab_set()
        else:
            self.reminders_win.focus()

    def _open_code_hud(self):
        """Open the JARVIS CODE coding agent interface."""
        from ui.code_hud import CodeHUD
        if not hasattr(self, 'code_hud_win') or self.code_hud_win is None or not self.code_hud_win.winfo_exists():
            self.code_hud_win = CodeHUD(self, self.orchestrator)
        else:
            self.code_hud_win.focus()

    def _open_web_dashboard(self):
        """Launch the JARVIS Web Dashboard."""
        import subprocess
        import webbrowser
        import os
        self.on_jarvis_response("Launching JARVIS Web Dashboard...")
        dashboard_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web_dashboard")
        # Start dev server if not running (simple fire and forget for now)
        subprocess.Popen("npm run dev", cwd=dashboard_dir, shell=True)
        # Open browser after a short delay
        self.after(2000, lambda: webbrowser.open("http://localhost:5173"))

    def _open_bluetooth_cast(self):
        """Open the Bluetooth Cast HUD dialog."""
        if not hasattr(self, 'bt_cast_win') or self.bt_cast_win is None or not self.bt_cast_win.winfo_exists():
            self.bt_cast_win = BluetoothCastHUD(self, self.orchestrator)
            self.bt_cast_win.grab_set()
        else:
            self.bt_cast_win.focus()


    def _open_maps_hud(self, location_data=None):
        """Open the JARVIS MAPS HUD with optional location data."""
        from ui.maps_hud import MapsHUD
        if not hasattr(self, 'maps_hud_win') or self.maps_hud_win is None or not self.maps_hud_win.winfo_exists():
            self.maps_hud_win = MapsHUD(self, self.orchestrator, location_data)
        else:
            if location_data:
                self.maps_hud_win.set_location(location_data)
            self.maps_hud_win.focus()


    async def _on_voice_transcript(self, text: str):
        if not self.is_voice_mode or not text.strip():
            return
        self.vortex_status.configure(text="CORE_STATUS: PROCESSING", text_color=CAUTION_COLOR)
        try:
            await self._process_user_query(text)
        finally:
            if self.is_voice_mode:
                self.orchestrator.voice.is_awake = True
                self.vortex_status.configure(text="CORE_STATUS: VOICE_ACTIVE", text_color=SUCCESS_COLOR)

    @async_handler
    async def _action_mute(self):
        res = await self.orchestrator._execute_skill("system_control", {"action": "mute_toggle"})
        self.on_jarvis_response(res.data)

    @async_handler
    async def _action_screenshot(self):
        res = await self.orchestrator._execute_skill("system_control", {"action": "screenshot"})
        if res.metadata.get("has_screenshot"):
            self.display_screenshots([res.metadata])

    @async_handler
    async def _action_refresh(self):
        self.orchestrator.brain.reset_conversation()
        self.chat_display.configure(state="normal")
        self.chat_display.delete("1.0", "end")
        self.chat_display.configure(state="disabled")
        self.on_jarvis_response("Memory cleared, Sir.")

    @async_handler
    async def _action_connect_google(self):
        self.google_btn.configure(text="CONNECTING...", state="disabled")
        self.conn_status.configure(text="STATUS: AUTHENTICATING...", text_color=ACCENT_COLOR)
        
        # We run this in a thread to not block the UI because run_local_server() is blocking
        def do_auth():
            # Use a new loop in this thread to execute the skill
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(self.orchestrator._execute_skill("google_workspace", {"action": "authenticate"}))
            finally:
                loop.close()
        
        try:
            res = await asyncio.to_thread(do_auth)
            
            if res.success:
                self.google_btn.configure(text="✅ GOOGLE CONNECTED", fg_color="#0F9D58", state="disabled")
                self.conn_status.configure(text="STATUS: CONNECTED", text_color="#10B981")
                self.on_jarvis_response("Google Workspace connection successful, Sir. I now have access to your Gmail and Calendar.")
            else:
                self.google_btn.configure(text="🔗 CONNECT GOOGLE WORKSPACE", fg_color="#DB4437", state="normal")
                self.conn_status.configure(text="STATUS: CONNECTION FAILED", text_color="#EF4444")
                self.on_jarvis_response(f"Connection failed: {res.error}")
        except Exception as e:
            log.error(f"Auth thread error: {e}")
            self.google_btn.configure(text="🔗 CONNECT GOOGLE WORKSPACE", fg_color="#DB4437", state="normal")
            self.conn_status.configure(text="STATUS: ERROR", text_color="#EF4444")
            self.on_jarvis_response(f"An internal error occurred during authentication: {e}")

    @async_handler
    async def _action_connect_slack(self):
        self.slack_btn.configure(text="CONNECTING...", state="disabled")
        self.slack_status.configure(text="STATUS: AUTHENTICATING...", text_color=ACCENT_COLOR)
        
        def do_auth():
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(self.orchestrator._execute_skill("slack", {"action": "authenticate"}))
            finally:
                loop.close()
        
        try:
            res = await asyncio.to_thread(do_auth)
            
            if res.success:
                self.slack_btn.configure(text="✅ SLACK CONNECTED", fg_color="#2EB67D", state="disabled")
                self.slack_status.configure(text="STATUS: CONNECTED", text_color="#10B981")
                self.on_jarvis_response("Slack connection successful, Sir. I now have full access to your workspace communication.")
            else:
                self.slack_btn.configure(text="💬 CONNECT SLACK", fg_color="#4A154B", state="normal")
                self.slack_status.configure(text="STATUS: CONNECTION FAILED", text_color="#EF4444")
                self.on_jarvis_response(f"Slack Connection failed: {res.error}")
        except Exception as e:
            log.error(f"Slack Auth thread error: {e}")
            self.slack_btn.configure(text="💬 CONNECT SLACK", fg_color="#4A154B", state="normal")
            self.slack_status.configure(text="STATUS: ERROR", text_color="#EF4444")
            self.on_jarvis_response(f"An internal error occurred during Slack authentication: {e}")

    @async_handler
    async def _action_connect_notion(self):
        self.notion_btn.configure(text="CONNECTING...", state="disabled")
        self.notion_status.configure(text="STATUS: AUTHENTICATING...", text_color=ACCENT_COLOR)
        
        def do_auth():
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(self.orchestrator._execute_skill("notion", {"action": "authenticate"}))
            finally:
                loop.close()
        
        try:
            res = await asyncio.to_thread(do_auth)
            
            if res.success:
                self.notion_btn.configure(text="✅ NOTION CONNECTED", fg_color="#000000", state="disabled")
                self.notion_status.configure(text="STATUS: CONNECTED", text_color="#10B981")
                self.on_jarvis_response("Notion integration successful, Sir. I now have access to your workspace documents.")
            else:
                self.notion_btn.configure(text="📔 CONNECT NOTION", fg_color="#000000", state="normal")
                self.notion_status.configure(text="STATUS: CONNECTION FAILED", text_color="#EF4444")
                self.on_jarvis_response(f"Notion Connection failed: {res.error}")
        except Exception as e:
            log.error(f"Notion Auth thread error: {e}")
            self.notion_btn.configure(text="📔 CONNECT NOTION", fg_color="#000000", state="normal")
            self.notion_status.configure(text="STATUS: ERROR", text_color="#EF4444")
            self.on_jarvis_response(f"An internal error occurred during Notion authentication: {e}")

    @async_handler
    async def _action_connect_spotify(self):
        self.spotify_btn.configure(text="CONNECTING...", state="disabled")
        self.spotify_status.configure(text="STATUS: AUTHENTICATING...", text_color=ACCENT_COLOR)
        
        def do_auth():
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(self.orchestrator._execute_skill("spotify", {"action": "authenticate"}))
            finally:
                loop.close()
        
        try:
            res = await asyncio.to_thread(do_auth)
            
            if res.success:
                self.spotify_btn.configure(text="✅ SPOTIFY CONNECTED", fg_color="#1DB954", state="disabled")
                self.spotify_status.configure(text="STATUS: CONNECTED", text_color="#10B981")
                self.on_jarvis_response("Spotify integration successful, Sir. I now have control over your music library.")
            else:
                self.spotify_btn.configure(text="🎵 CONNECT SPOTIFY", fg_color="#1DB954", state="normal")
                self.spotify_status.configure(text="STATUS: CONNECTION FAILED", text_color="#EF4444")
                self.on_jarvis_response(f"Spotify Connection failed: {res.error}")
        except Exception as e:
            log.error(f"Spotify Auth thread error: {e}")
            self.spotify_btn.configure(text="🎵 CONNECT SPOTIFY", fg_color="#1DB954", state="normal")
            self.spotify_status.configure(text="STATUS: ERROR", text_color="#EF4444")
            self.on_jarvis_response(f"An internal error occurred during Spotify authentication: {e}")

    @async_handler
    async def _action_connect_github(self):
        self.github_btn.configure(text="CONNECTING...", state="disabled")
        self.github_status.configure(text="STATUS: AUTHENTICATING...", text_color=ACCENT_COLOR)
        
        def do_auth():
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(self.orchestrator._execute_skill("github", {"action": "authenticate"}))
            finally:
                loop.close()
        
        try:
            res = await asyncio.to_thread(do_auth)
            
            if res.success:
                self.github_btn.configure(text="✅ GITHUB CONNECTED", fg_color="#24292E", state="disabled")
                self.github_status.configure(text="STATUS: CONNECTED", text_color="#10B981")
                self.on_jarvis_response("GitHub integration successful, Sir. I now have access to your repositories.")
            else:
                self.github_btn.configure(text="🐙 CONNECT GITHUB", fg_color="#24292E", state="normal")
                self.github_status.configure(text="STATUS: CONNECTION FAILED", text_color="#EF4444")
                self.on_jarvis_response(f"GitHub Connection failed: {res.error}")
        except Exception as e:
            log.error(f"GitHub Auth thread error: {e}")
            self.github_btn.configure(text="🐙 CONNECT GITHUB", fg_color="#24292E", state="normal")
            self.github_status.configure(text="STATUS: ERROR", text_color="#EF4444")
            self.on_jarvis_response(f"An internal error occurred during GitHub authentication: {e}")

    @async_handler
    async def _action_connect_whatsapp(self):
        if self.orchestrator.whatsapp.is_running:
            # Trigger reset
            self.on_jarvis_response("Initiating WhatsApp session reset. I will delete the current session and generate a new QR code in the terminal...")
            await self.orchestrator.whatsapp.reset_session()
        else:
            self.on_jarvis_response("Starting WhatsApp integration... Please check the terminal if a QR code is required for login.")
            await self.orchestrator.whatsapp.start()

    @async_handler
    async def _action_connect_discord(self):
        if self.orchestrator.discord.is_running:
            self.on_jarvis_response("Discord integration is already active, Sir.")
        else:
            self.on_jarvis_response("Attempting to start Discord integration...")
            await self.orchestrator.discord.start()

    @async_handler
    async def _action_connect_telegram(self):
        if self.orchestrator.telegram.is_running:
            self.on_jarvis_response("Telegram integration is already active, Sir.")
        else:
            self.on_jarvis_response("Attempting to start Telegram integration...")
            await self.orchestrator.telegram.start()

    def toggle_screen_share(self, initial=False):
        """Toggle between the full HUD and a compact, always-on-top side panel."""
        try:
            if getattr(self, "_toggling", False):
                return  # Prevent re-entry
            self._toggling = True
            self.screen_share_active = not getattr(self, "screen_share_active", False)

            if self.screen_share_active:
                self._enter_compact_mode(initial)
            else:
                self._exit_compact_mode()
        except Exception as e:
            log.error(f"Toggle Screen Share logic failed: {e}")
            try:
                self.overrideredirect(False)
                self.state('zoomed')
            except Exception:
                pass
        finally:
            self._toggling = False

    def _build_compact_frame(self):
        """A minimal always-on-top strip shown while screen-sharing."""
        self._compact = ctk.CTkFrame(self, fg_color=BG_COLOR, border_width=1,
                                     border_color=ACCENT_COLOR, corner_radius=0)

        header = ctk.CTkFrame(self._compact, fg_color=PANEL_BG, height=40, corner_radius=0)
        header.pack(fill="x")
        ctk.CTkLabel(header, text="  ◢ SCREEN INTELLIGENCE",
                     font=ctk.CTkFont(size=13, weight="bold", family="Consolas"),
                     text_color=ACCENT_COLOR).pack(side="left", padx=6)
        ctk.CTkButton(header, text="⇱ HUB", width=64, height=28, fg_color="transparent",
                      text_color=ACCENT_COLOR, hover_color=SECONDARY_BG,
                      font=("Consolas", 11, "bold"),
                      command=self.toggle_screen_share).pack(side="right", padx=4)

        self._compact_status = ctk.CTkLabel(
            self._compact, text="CORE_STATUS: ANALYZING", text_color=CAUTION_COLOR,
            font=ctk.CTkFont(size=11, family="Consolas"))
        self._compact_status.pack(pady=(10, 4))

        self._compact_log = ctk.CTkTextbox(
            self._compact, fg_color=BG_COLOR, border_width=0,
            font=ctk.CTkFont(size=12, family="Consolas"), text_color=ACCENT_COLOR,
            wrap="word")
        self._compact_log.pack(fill="both", expand=True, padx=8, pady=6)
        self._compact_log.insert("end", self.last_transmission or "Visual cortex online.\n")
        self._compact_log.configure(state="disabled")

        bar = ctk.CTkFrame(self._compact, fg_color=SECONDARY_BG, corner_radius=0)
        bar.pack(fill="x")
        ctk.CTkButton(bar, text="VOICE", width=90, height=36, fg_color=SECONDARY_BG,
                      text_color=ACCENT_COLOR, border_width=1, border_color=ACCENT_COLOR,
                      font=("Consolas", 11, "bold"),
                      command=self._toggle_voice_mode).pack(side="left", padx=8, pady=8)
        ctk.CTkButton(bar, text="OPEN CHAT", width=120, height=36, fg_color=ACCENT_COLOR,
                      text_color="black", font=("Consolas", 11, "bold"),
                      command=self._open_chat_window).pack(side="right", padx=8, pady=8)

    def _enter_compact_mode(self, initial=False):
        # Hide the big dashboard (and pause its animation; the loop guards on map).
        try:
            self.dashboard.canvas.place_forget()
        except Exception:
            pass
        if not hasattr(self, "_compact") or self._compact is None or not self._compact.winfo_exists():
            self._build_compact_frame()
        self._compact.place(relx=0, rely=0, relwidth=1, relheight=1)

        def _do_resize():
            try:
                self.state('normal')
                self.overrideredirect(True)
                self.update_idletasks()
                w, h = 400, 640
                sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
                if sw < 100 or sh < 100:
                    sw, sh = 1920, 1080
                self.geometry(f"{w}x{h}+{sw - w - 40}+{sh - h - 90}")
                self.attributes("-topmost", True)
                self.lift()
                self.bind("<FocusOut>", lambda e: self.attributes("-topmost", True)
                          if getattr(self, "screen_share_active", False) else None)
            except Exception as e:
                log.error(f"Compact resize failed: {e}")

        self.after(150, _do_resize)
        if not initial:
            self.on_jarvis_response("Screen share active. Initializing visual cortex...")
            try:
                asyncio.create_task(self._auto_analyze_screen())
            except Exception:
                pass

    def _exit_compact_mode(self):
        try:
            if hasattr(self, "_compact") and self._compact is not None:
                self._compact.place_forget()
        except Exception:
            pass
        try:
            self.overrideredirect(False)
            self.attributes("-topmost", False)
            self.unbind("<FocusOut>")
        except Exception:
            pass
        self.state('normal')
        self.update_idletasks()
        self.state('zoomed')
        try:
            self.dashboard.canvas.place(relx=0, rely=0, relwidth=1, relheight=1)
            self.after(80, lambda: self.dashboard._layout(force=True))
        except Exception:
            pass
        self.title("J.A.R.V.I.S. HUB")
        self.on_jarvis_response("Vocal systems restored. Hub mode active.")

    # ---- Power / system controls (top-right chips) ----
    def _confirm(self, message: str) -> bool:
        from tkinter import messagebox
        try:
            return messagebox.askyesno("J.A.R.V.I.S — Confirm", message, parent=self)
        except Exception:
            return False

    def _power_action(self, kind: str):
        """LOCK / SLEEP / RESTART / SHUTDOWN. Destructive actions confirm first."""
        import os as _os
        if kind == "lock":
            try:
                import ctypes
                ctypes.windll.user32.LockWorkStation()
            except Exception as e:
                log.error(f"Lock failed: {e}")
            return
        prompts = {
            "sleep": "Put this PC to sleep?",
            "restart": "Restart this PC now? Unsaved work will be lost.",
            "shutdown": "Shut down this PC now? Unsaved work will be lost.",
        }
        if not self._confirm(prompts.get(kind, "Proceed?")):
            return
        self.on_jarvis_response(f"Acknowledged, Sir. Executing system {kind}.")
        if kind == "sleep":
            _os.system("rundll32.exe powrprof.dll,SetSuspendState 0,1,0")
        elif kind == "restart":
            _os.system("shutdown /r /t 0")
        elif kind == "shutdown":
            _os.system("shutdown /s /t 0")

    def _open_recycle_bin(self):
        try:
            os.startfile("shell:RecycleBinFolder")
        except Exception as e:
            log.error(f"Open recycle bin failed: {e}")

    def _confirm_quit(self):
        if self._confirm("Shut down the J.A.R.V.I.S interface?"):
            try:
                self.dashboard.stop()
            except Exception:
                pass
            self.destroy()

    @async_handler
    async def _submit_text(self, text: str):
        """Entry point used by the separate ChatWindow's input box."""
        if not text.strip():
            return
        await self._process_user_query(text)

    async def _auto_analyze_screen(self):
        """Perform an initial background screen analysis."""
        try:
            from utils.vision import vision_service
            vision_data = await vision_service.capture_and_analyze("Initial_Screenshare", "Briefly tell me what is on the user's screen so I'm ready to help.")
            if vision_data.get("analysis"):
                self.on_jarvis_response(f"I see {vision_data['analysis']}. Locked and loaded, Sir.")
                if "image_base64" in vision_data and vision_data["image_base64"]:
                    self.display_screenshots([vision_data])
        except Exception as e:
            log.error(f"Auto-analysis failed: {e}")

    def _update_metrics_loop(self):
        try:
            # Check screenshare signal
            signal_file = os.path.join("scratch", ".screenshare_toggle")
            if os.path.exists(signal_file):
                os.remove(signal_file)
                self.toggle_screen_share()

            cpu = psutil.cpu_percent()
            ram = psutil.virtual_memory().percent
            disk = psutil.disk_usage('/')
            
            self.cpu_val.configure(text=f"{cpu}%")
            self.cpu_pb.set(cpu / 100)
            
            self.ram_val.configure(text=f"{ram}%")
            self.ram_pb.set(ram / 100)
            
            self.disk_val.configure(text=f"DISK FREE: {disk.free // (2**30)}/{disk.total // (2**30)} GB")
            
            now = datetime.now()
            self.top_time_label.configure(text=now.strftime("%I:%M:%S %p | %B %d, %Y"))
            
            uptime: timedelta = now - self.start_time
            uptime_str = str(uptime).split('.')[0]
            if len(uptime_str) == 7: uptime_str = "0" + uptime_str
            self.uptime_lbl.configure(text=uptime_str)
            
        except Exception: pass
        self.after(2000, self._update_metrics_loop)

    def show_welcome(self): pass
    def show_user_message(self, text): self.on_user_input(text)
    def show_jarvis_response(self, text): self.on_jarvis_response(text)
    def show_status(self, text): self._add_message("SYS", text, "#94A3B8")
    def show_skill_execution(self, name, args): 
        self.add_thinking_step(f"Executing {name}")

if __name__ == "__main__":
    app = JarvisGUI(None)
    app.mainloop()


class ConnectionsHub(ctk.CTkToplevel):
    """
    Popup window for managing external app connections.
    """
    def __init__(self, parent, orchestrator):
        super().__init__(parent)
        self.parent = parent
        self.orchestrator = orchestrator

        self.title("CONNECTIONS HUB")
        self.geometry("500x700")
        self.configure(fg_color=BG_COLOR)
        self.attributes("-topmost", True)
        self.resizable(False, False)

        # Header
        self.header = ctk.CTkLabel(
            self, text="🔌 EXTERNAL CONNECTORS", 
            font=ctk.CTkFont(size=20, weight="bold"), 
            text_color=ACCENT_COLOR
        )
        self.header.pack(pady=20)

        self.container = ctk.CTkScrollableFrame(
            self, fg_color="transparent", 
            scrollbar_button_color=ACCENT_COLOR,
            scrollbar_button_hover_color="#00A3C9"
        )
        self.container.pack(fill="both", expand=True, padx=30, pady=(0, 20))

        # 1. Google Workspace
        self._add_conn_row(
            "Google Workspace", "#DB4437", "🔗 CONNECT GOOGLE", 
            self.parent._action_connect_google, "google_btn", "conn_status"
        )

        # 2. Slack
        self._add_conn_row(
            "Slack", "#4A154B", "💬 CONNECT SLACK", 
            self.parent._action_connect_slack, "slack_btn", "slack_status"
        )

        # 3. Notion
        self._add_conn_row(
            "Notion", "#000000", "📔 CONNECT NOTION", 
            self.parent._action_connect_notion, "notion_btn", "notion_status"
        )

        # 4. Spotify
        self._add_conn_row(
            "Spotify", "#1DB954", "🎵 CONNECT SPOTIFY", 
            self.parent._action_connect_spotify, "spotify_btn", "spotify_status"
        )

        # 5. GitHub
        self._add_conn_row(
            "GitHub", "#24292E", "🐙 CONNECT GITHUB", 
            self.parent._action_connect_github, "github_btn", "github_status"
        )
        
        # 6. WhatsApp
        self._add_conn_row(
            "WhatsApp", "#25D366", "💬 CONNECT WHATSAPP", 
            self.parent._action_connect_whatsapp, "whatsapp_btn", "whatsapp_status"
        )

        # 7. Discord
        self._add_conn_row(
            "Discord", "#5865F2", "🎧 CONNECT DISCORD", 
            self.parent._action_connect_discord, "discord_btn", "discord_status"
        )

        # 8. Telegram
        self._add_conn_row(
            "Telegram", "#26A2E1", "✈️ CONNECT TELEGRAM", 
            self.parent._action_connect_telegram, "telegram_btn", "telegram_status"
        )

        # 4. Check statuses
        self._check_existing_connections()

        # Footer
        self.footer = ctk.CTkLabel(
            self, text="Credentials are encrypted and stored locally.", 
            font=ctk.CTkFont(size=10), text_color=MUTED_TEXT
        )
        self.footer.pack(pady=20)

    def _check_existing_connections(self):
        """Check if token files exist and update UI."""
        from core.auth import auth_manager
        
        # Google
        google_token = auth_manager.get_user_data_path("google_workspace_token.json")
        if os.path.exists(google_token):
            self.parent.google_btn.configure(text="✅ GOOGLE CONNECTED", fg_color="#0F9D58", state="disabled")
            self.parent.conn_status.configure(text="STATUS: CONNECTED", text_color="#10B981")

        # Slack
        slack_token = auth_manager.get_user_data_path("slack_token.json")
        if os.path.exists(slack_token):
            self.parent.slack_btn.configure(text="✅ SLACK CONNECTED", fg_color="#2EB67D", state="disabled")
            self.parent.slack_status.configure(text="STATUS: CONNECTED", text_color="#10B981")

        # Notion
        notion_token = auth_manager.get_user_data_path("notion_token.json")
        if os.path.exists(notion_token):
            self.parent.notion_btn.configure(text="✅ NOTION CONNECTED", fg_color="#000000", state="disabled")
            self.parent.notion_status.configure(text="STATUS: CONNECTED", text_color="#10B981")

        # Spotify
        spotify_token = auth_manager.get_user_data_path("spotify_token.json")
        if os.path.exists(spotify_token):
            self.parent.spotify_btn.configure(text="✅ SPOTIFY CONNECTED", fg_color="#1DB954", state="disabled")
            self.parent.spotify_status.configure(text="STATUS: CONNECTED", text_color="#10B981")

        # GitHub
        github_token = auth_manager.get_user_data_path("github_token.json")
        if os.path.exists(github_token):
            self.parent.github_btn.configure(text="✅ GITHUB CONNECTED", fg_color="#24292E", state="disabled")
            self.parent.github_status.configure(text="STATUS: CONNECTED", text_color="#10B981")

        # WhatsApp
        if self.orchestrator.whatsapp.is_running:
            self.parent.whatsapp_btn.configure(text="✅ ONLINE (CLICK TO RESET)", fg_color="#059669", state="normal")
            self.parent.whatsapp_status.configure(text="STATUS: ONLINE", text_color="#10B981")
        
        # Discord
        if self.orchestrator.discord.is_running:
            self.parent.discord_btn.configure(text="✅ DISCORD ACTIVE", fg_color="#4F46E5", state="disabled")
            self.parent.discord_status.configure(text="STATUS: ONLINE", text_color="#10B981")

        # Telegram
        if self.orchestrator.telegram.is_running:
            self.parent.telegram_btn.configure(text="✅ TELEGRAM ACTIVE", fg_color="#0284C7", state="disabled")
            self.parent.telegram_status.configure(text="STATUS: ONLINE", text_color="#10B981")

    def _add_conn_row(self, title, color, btn_text, command, btn_attr, status_attr):
        frame = ctk.CTkFrame(self.container, fg_color=PANEL_BG, corner_radius=15)
        frame.pack(fill="x", pady=10)
        
        lbl = ctk.CTkLabel(frame, text=title, font=ctk.CTkFont(size=14, weight="bold"))
        lbl.pack(pady=(15, 5))
        
        btn = ctk.CTkButton(
            frame, text=btn_text, fg_color=color, hover_color=color, 
            width=300, height=45, corner_radius=10, command=command
        )
        btn.pack(pady=10)
        setattr(self.parent, btn_attr, btn) # Link back to parent for status updates
        
        status = ctk.CTkLabel(frame, text="STATUS: READY", font=ctk.CTkFont(size=10, weight="bold"), text_color=MUTED_TEXT)
        status.pack(pady=(0, 15))
        setattr(self.parent, status_attr, status)


class BluetoothCastHUD(ctk.CTkToplevel):
    """
    Wireless Display Cast HUD.

    Bluetooth cannot stream a screen/GUI to a TV, so this scans the local Wi-Fi
    network for *real* cast-capable devices (Chromecast / Android TV / Apple TV /
    Roku / Fire TV / DLNA smart TVs) via the backend's mDNS + SSDP discovery.
    Selecting a device (or scanning the QR with any phone/tablet/TV browser)
    opens the FULL Jarvis dashboard on that device over the LAN.
    """
    BACKEND = "http://localhost:5000"

    def __init__(self, parent, orchestrator):
        super().__init__(parent)
        self.parent = parent
        self.orchestrator = orchestrator
        self.discovered_devices = []
        self.selected_device = None

        self.title("WIRELESS DISPLAY CAST")
        self.geometry("560x680")
        self.configure(fg_color=BG_COLOR)
        self.attributes("-topmost", True)
        self.resizable(False, False)

        self.header = ctk.CTkLabel(
            self, text="📡 WIRELESS DISPLAY CAST",
            font=ctk.CTkFont(size=20, weight="bold", family="Consolas"),
            text_color=ACCENT_COLOR
        )
        self.header.pack(pady=(20, 4))

        self.subheader = ctk.CTkLabel(
            self, text="Scanning Wi-Fi network for real cast devices (TVs · phones · tablets)",
            font=ctk.CTkFont(size=11, family="Consolas"), text_color=MUTED_TEXT
        )
        self.subheader.pack(pady=(0, 14))

        self.content_frame = ctk.CTkFrame(self, fg_color=PANEL_BG, corner_radius=15, border_width=1, border_color=BORDER_COLOR)
        self.content_frame.pack(fill="both", expand=True, padx=30, pady=(0, 20))

        self._show_scanning_view()

    # ──────────────────────────────────────────────
    # Scanning
    # ──────────────────────────────────────────────
    def _show_scanning_view(self):
        for child in self.content_frame.winfo_children():
            child.destroy()

        self.scan_lbl = ctk.CTkLabel(
            self.content_frame, text="SCANNING NETWORK FOR REAL DEVICES...",
            font=ctk.CTkFont(size=13, weight="bold", family="Consolas"), text_color=CAUTION_COLOR
        )
        self.scan_lbl.pack(pady=(40, 20))

        self.progress = ctk.CTkProgressBar(self.content_frame, progress_color=ACCENT_COLOR, height=6, fg_color=BORDER_COLOR)
        self.progress.pack(fill="x", padx=40, pady=10)
        self.progress.set(0)
        self.progress.start()

        self.scan_status = ctk.CTkLabel(
            self.content_frame, text="QUERYING mDNS + SSDP (Chromecast · AirPlay · Roku · DLNA)...",
            font=ctk.CTkFont(size=11, family="Consolas"), text_color=MUTED_TEXT
        )
        self.scan_status.pack(pady=10)

        self.after(100, lambda: asyncio.create_task(self._perform_real_scan()))

    async def _perform_real_scan(self):
        if not self.winfo_exists():
            return
        try:
            await self._do_scan()
        except Exception as e:
            if self.winfo_exists():
                self._show_error(f"Unexpected scan failure:\n{e}")

    async def _do_scan(self):
        import httpx
        devices = []
        scan_error = None
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                res = await client.get(f"{self.BACKEND}/api/cast/scan", params={"timeout": 5.0})
            data = res.json()
            if data.get("success"):
                devices = data.get("devices", [])
            else:
                scan_error = data.get("error", "Scan failed.")
        except Exception as e:
            scan_error = (
                f"Could not reach the Jarvis backend on port 5000.\n{e}\n\n"
                "Ensure Jarvis is running on this machine."
            )

        if not self.winfo_exists():
            return

        if scan_error and not devices:
            self._show_error(scan_error)
            return

        self.discovered_devices = devices
        self._show_device_list()

    # ──────────────────────────────────────────────
    # Device list
    # ──────────────────────────────────────────────
    def _show_device_list(self):
        for child in self.content_frame.winfo_children():
            child.destroy()

        n = len(self.discovered_devices)
        lbl = ctk.CTkLabel(
            self.content_frame,
            text=f"REAL DEVICES FOUND: {n}" if n else "NO CAST DEVICES AUTO-DETECTED",
            font=ctk.CTkFont(size=12, weight="bold", family="Consolas"), text_color=ACCENT_COLOR
        )
        lbl.pack(anchor="w", padx=20, pady=(18, 8))

        self.devices_scroll = ctk.CTkScrollableFrame(
            self.content_frame, fg_color="transparent",
            scrollbar_button_color=ACCENT_COLOR,
            scrollbar_button_hover_color=GLOW_COLOR,
            height=260
        )
        self.devices_scroll.pack(fill="both", expand=True, padx=15, pady=(0, 10))

        self.selected_device_id = tk.StringVar(value="")

        # Real, discovered network devices
        for d in self.discovered_devices:
            self._render_device_row(d)

        # Universal option: ANY phone/tablet/TV with a browser can open the link
        # (covered by the QR/URL). This is a real, always-usable path — not a fake
        # device — so it is shown explicitly.
        self._render_device_row({
            "name": "Any phone / tablet / TV browser",
            "type": "Open link · scan QR",
            "ip": "",
            "model": "",
            "id": "generic:browser",
            "source": "generic",
        }, accent=True)

        # Action buttons
        btn_f = ctk.CTkFrame(self.content_frame, fg_color="transparent")
        btn_f.pack(fill="x", pady=15, padx=20)

        ctk.CTkButton(
            btn_f, text="RE-SCAN", fg_color="transparent", border_width=1, border_color=CAUTION_COLOR,
            text_color=CAUTION_COLOR, hover_color=SECONDARY_BG, width=120, height=40,
            font=ctk.CTkFont(size=12, weight="bold", family="Consolas"), command=self._show_scanning_view
        ).pack(side="left")

        ctk.CTkButton(
            btn_f, text="CAST TO DEVICE", fg_color=ACCENT_COLOR, text_color="black",
            hover_color=GLOW_COLOR, width=280, height=40,
            font=ctk.CTkFont(size=12, weight="bold", family="Consolas"), command=self._connect_to_device
        ).pack(side="right")

    def _render_device_row(self, d, accent=False):
        f = ctk.CTkFrame(
            self.devices_scroll, fg_color=SECONDARY_BG, corner_radius=10,
            border_width=1, border_color=(ACCENT_COLOR if accent else BORDER_COLOR)
        )
        f.pack(fill="x", pady=5, padx=5)

        label = d["name"]
        if d.get("model"):
            label = f"{d['name']}  ·  {d['model']}"

        rb = ctk.CTkRadioButton(
            f, text=label, variable=self.selected_device_id, value=d["id"],
            font=ctk.CTkFont(size=13, weight="bold", family="Consolas"), text_color=TEXT_COLOR,
            fg_color=ACCENT_COLOR, hover_color=GLOW_COLOR
        )
        rb.pack(side="left", padx=15, pady=10)

        detail = d.get("type", "")
        if d.get("ip"):
            detail = f"{detail} · {d['ip']}"
        ctk.CTkLabel(
            f, text=detail, font=ctk.CTkFont(size=10, family="Consolas"), text_color=MUTED_TEXT
        ).pack(side="right", padx=15)

    # ──────────────────────────────────────────────
    # Connect / cast
    # ──────────────────────────────────────────────
    def _connect_to_device(self):
        device_id = self.selected_device_id.get()
        if not device_id:
            return
        device = next((d for d in self.discovered_devices if d["id"] == device_id), None)
        if device is None:
            device = {"name": "Any browser", "type": "Open link · scan QR", "ip": "", "id": device_id, "source": "generic"}
        self.selected_device = device

        for child in self.content_frame.winfo_children():
            child.destroy()

        ctk.CTkLabel(
            self.content_frame, text=f"PREPARING CAST TO:\n{device['name'].upper()}",
            font=ctk.CTkFont(size=13, weight="bold", family="Consolas"), text_color=CAUTION_COLOR, justify="center"
        ).pack(pady=(40, 20))

        self.conn_progress = ctk.CTkProgressBar(self.content_frame, progress_color=ACCENT_COLOR, height=6, fg_color=BORDER_COLOR)
        self.conn_progress.pack(fill="x", padx=40, pady=10)
        self.conn_progress.set(0)
        self.conn_progress.start()

        self.conn_status = ctk.CTkLabel(
            self.content_frame, text="CREATING CAST SESSION...",
            font=ctk.CTkFont(size=11, family="Consolas"), text_color=MUTED_TEXT
        )
        self.conn_status.pack(pady=10)

        self.after(100, lambda: asyncio.create_task(self._perform_real_connect(device)))

    async def _perform_real_connect(self, device):
        if not self.winfo_exists():
            return
        import httpx
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.post(f"{self.BACKEND}/api/cast/create")
            data = res.json()
            if not data.get("success"):
                self._show_error("Failed to create cast session on the backend.")
                return

            session_id = data["session_id"]
            display_url = data["display_url"]

            # Best-effort: ask a discovered DIAL/Cast device to open the URL itself.
            launched = False
            if device.get("source") in ("ssdp", "mdns") and device.get("ip"):
                if self.winfo_exists():
                    self.conn_status.configure(text=f"REQUESTING {device['name'].upper()} TO OPEN DISPLAY...")
                launched = await self._try_dial_launch(device["ip"], display_url)

            if not self.winfo_exists():
                return
            self._show_success_screen(device, session_id, display_url, launched)
        except Exception as e:
            self._show_error(f"Backend offline or unreachable.\n{e}")

    async def _try_dial_launch(self, ip, url):
        """Best-effort DIAL: ask a Chromecast/Roku-style device to launch a browser.

        Many devices won't honor this without a registered receiver app; failure
        is expected and silently falls back to the QR/URL path.
        """
        import httpx
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                # DIAL DefaultMediaReceiver / dashboard launch is device-specific;
                # we try the common DIAL app endpoint and ignore non-2xx.
                r = await client.post(
                    f"http://{ip}:8008/apps/DialDisplay",
                    content=f"v={url}",
                    headers={"Content-Type": "text/plain"},
                )
                return 200 <= r.status_code < 300
        except Exception:
            return False

    def _show_success_screen(self, device, session_id, display_url, launched=False):
        for child in self.content_frame.winfo_children():
            child.destroy()

        ctk.CTkLabel(
            self.content_frame, text="✅ CAST READY",
            font=ctk.CTkFont(size=15, weight="bold", family="Consolas"), text_color=SUCCESS_COLOR
        ).pack(pady=(18, 6))

        self.parent.set_status(f"CASTING · {device['name']}", SUCCESS_COLOR)

        if launched:
            tip = "Display launch requested on the device. If it didn't open, scan the QR below."
        elif device.get("source") == "generic":
            tip = "On your TV / phone / tablet, open a browser and go to the link below (or scan the QR)."
        else:
            tip = f"On {device['name']}, open its web browser and enter the link below — or scan the QR with a phone."
        ctk.CTkLabel(
            self.content_frame, text=tip, font=ctk.CTkFont(size=11, family="Consolas"),
            text_color=MUTED_TEXT, wraplength=440, justify="center"
        ).pack(padx=20, pady=(0, 10))

        # Offline QR code (segno) — no internet needed
        qr_frame = ctk.CTkFrame(self.content_frame, fg_color="white", corner_radius=10)
        qr_frame.pack(pady=8)
        try:
            import io, segno
            from PIL import Image
            buf = io.BytesIO()
            segno.make(display_url, error="m").save(buf, kind="png", scale=6, border=2)
            buf.seek(0)
            img = Image.open(buf)
            qr_img = ctk.CTkImage(img, size=(190, 190))
            qr_label = ctk.CTkLabel(qr_frame, image=qr_img, text="")
            qr_label._image = qr_img
            qr_label.pack(padx=10, pady=10)
        except Exception as e:
            ctk.CTkLabel(qr_frame, text=f"[ QR FAILED: {e} ]", text_color="black").pack(padx=30, pady=30)

        # URL box
        url_box = ctk.CTkFrame(self.content_frame, fg_color=SECONDARY_BG, corner_radius=10, border_width=1, border_color=BORDER_COLOR)
        url_box.pack(fill="x", padx=30, pady=10)
        ctk.CTkLabel(
            url_box, text=display_url, font=ctk.CTkFont(size=12, family="Consolas"),
            text_color=ACCENT_COLOR, wraplength=420, justify="left"
        ).pack(anchor="w", padx=15, pady=10)

        # Buttons
        btn_f = ctk.CTkFrame(self.content_frame, fg_color="transparent")
        btn_f.pack(fill="x", pady=14, padx=20)

        def _copy():
            try:
                self.clipboard_clear()
                self.clipboard_append(display_url)
            except Exception:
                pass

        ctk.CTkButton(
            btn_f, text="COPY LINK", fg_color="transparent", border_width=1, border_color=ACCENT_COLOR,
            text_color=ACCENT_COLOR, hover_color=SECONDARY_BG, width=120, height=40,
            font=ctk.CTkFont(size=12, weight="bold", family="Consolas"), command=_copy
        ).pack(side="left", padx=(0, 8))

        import webbrowser
        ctk.CTkButton(
            btn_f, text="PREVIEW HERE", fg_color="transparent", border_width=1, border_color=BORDER_COLOR,
            text_color=TEXT_COLOR, hover_color=SECONDARY_BG, width=130, height=40,
            font=ctk.CTkFont(size=12, weight="bold", family="Consolas"),
            command=lambda: webbrowser.open(display_url)
        ).pack(side="left", padx=8)

        ctk.CTkButton(
            btn_f, text="STOP CAST", fg_color="#EF4444", hover_color="#B91C1C",
            width=130, height=40, font=ctk.CTkFont(size=12, weight="bold", family="Consolas"),
            command=lambda: self._terminate_link(session_id)
        ).pack(side="right")

    def _terminate_link(self, session_id=None):
        if session_id:
            async def _del():
                try:
                    import httpx
                    async with httpx.AsyncClient(timeout=5.0) as client:
                        await client.delete(f"{self.BACKEND}/api/cast/session/{session_id}")
                except Exception:
                    pass
            try:
                asyncio.create_task(_del())
            except Exception:
                pass
        self.parent.set_status("SYSTEM READY", SUCCESS_COLOR)
        self.destroy()

    def _show_error(self, message):
        for child in self.content_frame.winfo_children():
            child.destroy()

        ctk.CTkLabel(
            self.content_frame, text="⚠ CAST ERROR",
            font=ctk.CTkFont(size=14, weight="bold", family="Consolas"), text_color="#EF4444"
        ).pack(pady=(40, 20))

        ctk.CTkLabel(
            self.content_frame, text=message, font=ctk.CTkFont(size=11, family="Consolas"), text_color=TEXT_COLOR,
            justify="center", wraplength=420
        ).pack(pady=20)

        ctk.CTkButton(
            self.content_frame, text="RETRY SCAN", fg_color=ACCENT_COLOR, text_color="black", hover_color=GLOW_COLOR,
            width=200, height=40, font=ctk.CTkFont(size=12, weight="bold", family="Consolas"),
            command=self._show_scanning_view
        ).pack(pady=20)


class ChatWindow(ctk.CTkToplevel):
    """
    Dedicated COMMS chat window.

    The main HUD has no room for a chat column, so the conversation lives here.
    It renders from the parent GUI's canonical `chat_log`, so it can be opened
    or closed at any time without losing or breaking the conversation flow.
    """

    def __init__(self, gui):
        super().__init__(gui)
        self.gui = gui
        self._img_refs = []

        self.title("J.A.R.V.I.S — COMMS LINK")
        self.geometry("560x720")
        self.configure(fg_color=BG_COLOR)
        self.minsize(420, 480)

        # Header with the tactical accent rail.
        header = ctk.CTkFrame(self, fg_color=PANEL_BG, height=44, corner_radius=0)
        header.pack(fill="x")
        ctk.CTkFrame(header, fg_color=ACCENT_COLOR, height=2).place(relx=0, rely=0, relwidth=1)
        ctk.CTkLabel(header, text="  ◢ COMMS LINK",
                     font=ctk.CTkFont(size=14, weight="bold", family="Consolas"),
                     text_color=ACCENT_COLOR).pack(side="left", padx=6, pady=6)
        self.status_lbl = ctk.CTkLabel(header, text="SECURE_CHANNEL",
                                       font=ctk.CTkFont(size=10, family="Consolas"),
                                       text_color=SUCCESS_COLOR)
        self.status_lbl.pack(side="right", padx=12)

        body = ctk.CTkFrame(self, fg_color=PANEL_BG, corner_radius=0,
                            border_width=1, border_color=BORDER_COLOR)
        body.pack(fill="both", expand=True, padx=4, pady=4)

        self.chat_display = ctk.CTkTextbox(
            body, fg_color=BG_COLOR, border_width=0, corner_radius=0,
            font=ctk.CTkFont(size=12, family="Consolas"), text_color="white", wrap="word")
        self.chat_display.pack(fill="both", expand=True, padx=5, pady=5)
        self.chat_display.tag_config("jarvis", foreground=ACCENT_COLOR)
        self.chat_display.tag_config("you", foreground="#F1F5F9")
        self.chat_display.tag_config("sys", foreground="#94A3B8")
        self.chat_display.tag_config("think", foreground="#64748B")
        self.chat_display.configure(state="disabled")

        # Staged-files preview (the parent points its attachment_frame here).
        self.attachment_frame = ctk.CTkFrame(body, fg_color="transparent", height=0)
        self.attachment_frame.pack(fill="x", padx=5)
        self.gui.attachment_frame = self.attachment_frame

        # Input bar.
        input_f = ctk.CTkFrame(body, fg_color=SECONDARY_BG, height=64, corner_radius=0)
        input_f.pack(fill="x")
        ctk.CTkButton(input_f, text="+", width=40, height=40, fg_color="transparent",
                      text_color=ACCENT_COLOR, font=("Consolas", 20, "bold"),
                      hover_color=BORDER_COLOR, command=gui._on_upload_click).pack(side="left", padx=(8, 0))
        self.entry = ctk.CTkEntry(
            input_f, placeholder_text="ENTER DIRECTIVE... (OR DROP FILES)",
            fg_color="transparent", border_width=0,
            font=ctk.CTkFont(size=12, family="Consolas"), height=46, text_color=ACCENT_COLOR)
        self.entry.pack(side="left", fill="x", expand=True, padx=6)
        self.entry.bind("<Return>", lambda e: self._send())
        ctk.CTkButton(input_f, text="EXEC", width=64, height=40, fg_color=ACCENT_COLOR,
                      text_color="black", font=("Consolas", 12, "bold"),
                      command=self._send).pack(side="right", padx=8)

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        try:
            self.gui._refresh_attachments_view()
        except Exception:
            pass
        self.after(120, self.entry.focus_set)

    def _send(self):
        text = self.entry.get()
        if not text.strip():
            return
        self.entry.delete(0, "end")
        self.gui._submit_text(text)

    def set_status(self, text, color=ACCENT_COLOR):
        try:
            self.status_lbl.configure(text=text.upper(), text_color=color)
        except Exception:
            pass

    def render(self, log, thinking_active=False, steps=None):
        """Rebuild the transcript from the parent's canonical message log."""
        if not self.winfo_exists():
            return
        self.chat_display.configure(state="normal")
        self.chat_display.delete("1.0", "end")
        self._img_refs = []
        for entry in log:
            kind = entry.get("kind")
            if kind == "msg":
                sender = entry["sender"]
                tag = "jarvis" if sender == "JARVIS" else ("sys" if sender == "SYS" else "you")
                self.chat_display.insert("end", f"[{entry.get('ts','')}] {sender}\n", tag)
                self.chat_display.insert("end", f"{entry['text']}\n\n", "you")
            elif kind == "note":
                self.chat_display.insert("end", f"{entry['text']}\n", "jarvis")
            elif kind == "image":
                self._insert_image(entry.get("image"))
        if thinking_active:
            self.chat_display.insert("end", "» Thinking...\n", "think")
            for s in (steps or []):
                self.chat_display.insert("end", f"  » {s}\n", "think")
        self.chat_display.see("end")
        self.chat_display.configure(state="disabled")

    def _insert_image(self, image_base64):
        if not image_base64:
            return
        try:
            from PIL import Image
            import io
            import base64 as b64
            img = Image.open(io.BytesIO(b64.b64decode(image_base64)))
            display_img = ctk.CTkImage(img, size=(min(320, img.width), min(220, img.height)))
            lbl = ctk.CTkLabel(self.chat_display, image=display_img, text="", fg_color="transparent")
            lbl._image = display_img
            self._img_refs.append(display_img)
            self.chat_display.window_create("end", window=lbl)
            self.chat_display.insert("end", "\n\n")
        except Exception:
            pass

    def _on_close(self):
        try:
            if self.gui.attachment_frame is self.attachment_frame:
                self.gui.attachment_frame = None
        except Exception:
            pass
        self.gui.chat_window = None
        self.destroy()
