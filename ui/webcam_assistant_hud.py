import customtkinter as ctk
import cv2
import PIL.Image
import numpy as np
import os
import sys
import threading
import queue
import asyncio
import math
from datetime import datetime
from async_tkinter_loop import async_handler

# Constants for design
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

class WebcamAssistantHUD(ctk.CTkToplevel):
    def __init__(self, master, orchestrator):
        super().__init__(master)
        self.orchestrator = orchestrator
        self.title("J.A.R.V.I.S. OPTICAL ASSISTANT CORE")
        
        # Maximize and make borderless
        self.geometry(f"{self.winfo_screenwidth()}x{self.winfo_screenheight()}+0+0")
        self.configure(fg_color=BG_COLOR)
        self.overrideredirect(True)
        self.attributes("-alpha", 0.0) # Start transparent for transition
        
        self.cap = None
        self.is_camera_active = False
        self.detect_objects_enabled = True
        
        # Concurrency / Background Processing
        self.frame_queue = queue.Queue(maxsize=1)
        self._ui_callback_queue = queue.Queue()
        self.camera_thread = None
        self.thread_running = False
        
        self.latest_raw_frame = None
        self.latest_detected_objects = []
        
        # Animation state
        self.vortex_angle = 0
        self.vortex_pulse = 0
        
        self._setup_ui()
        self._poll_ui_callbacks()
        
        # Smooth transition: fade in
        self.after(50, lambda: asyncio.create_task(self.fade_in()))
        
        # Auto-start camera
        self.after(500, self.start_camera)

    def _poll_ui_callbacks(self):
        try:
            while True:
                callback = self._ui_callback_queue.get_nowait()
                callback()
        except queue.Empty:
            pass
        except Exception:
            pass
        if self.winfo_exists():
            self.after(50, self._poll_ui_callbacks)

    def _schedule_ui(self, callback):
        self._ui_callback_queue.put(callback)

    async def fade_in(self):
        # Smoothly fade out master GUI
        if self.master and self.master.winfo_exists():
            for i in range(10, -1, -1):
                if not self.master.winfo_exists(): break
                self.master.attributes("-alpha", i / 10.0)
                await asyncio.sleep(0.01)
            self.master.withdraw()

        # Fade in this window
        self.deiconify()
        self.attributes("-alpha", 0.0)
        self.lift()
        self.attributes("-topmost", True)
        for i in range(11):
            if not self.winfo_exists(): return
            self.attributes("-alpha", i / 10.0)
            await asyncio.sleep(0.01)
        self.attributes("-topmost", False)

    async def fade_out_and_destroy(self):
        self.attributes("-topmost", True)
        # Stop camera first
        self._stop_camera_systems()
        # Fade out this window
        for i in range(10, -1, -1):
            if not self.winfo_exists(): return
            self.attributes("-alpha", i / 10.0)
            await asyncio.sleep(0.01)
            
        # Restore and fade in master window
        if self.master and self.master.winfo_exists():
            self.master.deiconify()
            self.master.attributes("-alpha", 0.0)
            self.master.lift()
            for i in range(11):
                if not self.master.winfo_exists(): return
                self.master.attributes("-alpha", i / 10.0)
                await asyncio.sleep(0.01)
            self.master.attributes("-alpha", 1.0)
            
        self.destroy()

    def _setup_ui(self):
        # 3 Rows: Top bar (0), Main split (1), Bottom bar (2)
        self.grid_rowconfigure(0, weight=0)
        self.grid_rowconfigure(1, weight=1)
        self.grid_rowconfigure(2, weight=0)
        self.grid_columnconfigure(0, weight=1)
        
        # 1. Top Bar
        self.top_bar = ctk.CTkFrame(self, fg_color=BG_COLOR, corner_radius=0, height=60)
        self.top_bar.grid(row=0, column=0, sticky="ew", padx=30, pady=10)
        
        self.logo_lbl = ctk.CTkLabel(
            self.top_bar, text="J . A . R . V . I . S   //   OPTICAL ASSISTANT CORE",
            font=ctk.CTkFont(size=18, weight="bold", family="Consolas"), text_color=ACCENT_COLOR
        )
        self.logo_lbl.pack(side="left")
        
        self.status_lbl = ctk.CTkLabel(
            self.top_bar, text="● ACTIVE FEED",
            font=ctk.CTkFont(size=12, weight="bold", family="Consolas"), text_color=SUCCESS_COLOR
        )
        self.status_lbl.pack(side="left", padx=30)
        
        self.close_btn = ctk.CTkButton(
            self.top_bar, text="✕ CLOSE ASSISTANT", fg_color="transparent", border_width=1, border_color="#EF4444",
            text_color="#EF4444", hover_color="#7F1D1D", font=ctk.CTkFont(size=12, weight="bold", family="Consolas"),
            command=self.close_assistant
        )
        self.close_btn.pack(side="right")
        
        # 2. Main Content Split
        self.main_split = ctk.CTkFrame(self, fg_color="transparent")
        self.main_split.grid(row=1, column=0, sticky="nsew", padx=30, pady=5)
        self.main_split.grid_columnconfigure(0, weight=3) # Camera (75%)
        self.main_split.grid_columnconfigure(1, weight=1) # Chat (25%)
        self.main_split.grid_rowconfigure(0, weight=1)
        
        # 2a. Camera Area
        self.cam_container = ctk.CTkFrame(self.main_split, fg_color=PANEL_BG, border_width=1, border_color=BORDER_COLOR)
        self.cam_container.grid(row=0, column=0, sticky="nsew", padx=(0, 15))
        self.cam_container.grid_rowconfigure(0, weight=1)
        self.cam_container.grid_rowconfigure(1, weight=0)
        self.cam_container.grid_columnconfigure(0, weight=1)
        
        self.cam_label = ctk.CTkLabel(
            self.cam_container, text="STABILIZING OPTICAL SENSORS...",
            font=ctk.CTkFont(size=16, family="Consolas"), text_color=ACCENT_COLOR
        )
        self.cam_label.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        
        # Objects display bar
        self.objects_lbl = ctk.CTkLabel(
            self.cam_container, text="DETECTED OBJECTS: NONE",
            font=ctk.CTkFont(size=12, weight="bold", family="Consolas"), text_color=CAUTION_COLOR
        )
        self.objects_lbl.grid(row=1, column=0, sticky="ew", padx=15, pady=10)
        
        # 2b. Chat/Directive Panel
        self.chat_container = ctk.CTkFrame(self.main_split, fg_color=PANEL_BG, border_width=1, border_color=BORDER_COLOR)
        self.chat_container.grid(row=0, column=1, sticky="nsew")
        self.chat_container.grid_rowconfigure(0, weight=1)
        self.chat_container.grid_rowconfigure(1, weight=0)
        self.chat_container.grid_columnconfigure(0, weight=1)
        
        self.chat_display = ctk.CTkTextbox(
            self.chat_container, fg_color=BG_COLOR, border_width=0, corner_radius=0,
            font=ctk.CTkFont(size=12, family="Consolas"), text_color="white", wrap="word"
        )
        self.chat_display.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        self.chat_display.configure(state="disabled")
        
        self.input_f = ctk.CTkFrame(self.chat_container, fg_color=SECONDARY_BG, height=80, corner_radius=0)
        self.input_f.grid(row=1, column=0, sticky="ew")
        
        self.entry = ctk.CTkEntry(
            self.input_f, placeholder_text="ASK JARVIS ABOUT WHAT HE SEES...",
            fg_color="transparent", border_width=0, font=ctk.CTkFont(size=12, family="Consolas"),
            height=50, text_color=ACCENT_COLOR
        )
        self.entry.pack(side="left", fill="x", expand=True, padx=10)
        self.entry.bind("<Return>", lambda e: self._on_send_click())
        
        self.btn_send = ctk.CTkButton(
            self.input_f, text="EXEC", width=60, height=40, fg_color=ACCENT_COLOR, text_color="black",
            font=ctk.CTkFont(size=12, weight="bold", family="Consolas"), command=self._on_send_click
        )
        self.btn_send.pack(side="right", padx=10)
        
        # 3. Bottom Control/Deco Bar
        self.bottom_bar = ctk.CTkFrame(self, fg_color="transparent", height=150)
        self.bottom_bar.grid(row=2, column=0, sticky="ew", padx=30, pady=15)
        
        # Telemetry/Logs inside bottom panel
        self.log_container = ctk.CTkFrame(self.bottom_bar, fg_color=PANEL_BG, width=600, height=120, border_width=1, border_color=BORDER_COLOR)
        self.log_container.pack(side="left", fill="both", expand=True, padx=(0, 20))
        self.log_container.pack_propagate(False)
        
        self.log_txt = ctk.CTkTextbox(self.log_container, fg_color="transparent", text_color="#33FF33", font=ctk.CTkFont(family="Consolas", size=11))
        self.log_txt.pack(fill="both", expand=True, padx=10, pady=5)
        
        # Bottom controls (middle)
        self.ctrls_frame = ctk.CTkFrame(self.bottom_bar, fg_color="transparent")
        self.ctrls_frame.pack(side="left", fill="y", padx=10)
        
        self.btn_detect = ctk.CTkButton(
            self.ctrls_frame, text="TOGGLE OBJECT DETECTION: ON", fg_color=SECONDARY_BG, border_width=1, border_color=ACCENT_COLOR,
            text_color=ACCENT_COLOR, width=220, height=45, font=ctk.CTkFont(size=11, weight="bold", family="Consolas"),
            command=self.toggle_detection
        )
        self.btn_detect.pack(pady=10)
        
        self.btn_analyze = ctk.CTkButton(
            self.ctrls_frame, text="FORCE VISION ANALYSIS", fg_color=CAUTION_COLOR, text_color="black",
            width=220, height=45, font=ctk.CTkFont(size=11, weight="bold", family="Consolas"),
            command=self.trigger_manual_analysis
        )
        self.btn_analyze.pack(pady=5)

        self.btn_eye_control = ctk.CTkButton(
            self.ctrls_frame, text="👁 EYE CURSOR CONTROL", fg_color=SECONDARY_BG, border_width=1, border_color="#A855F7",
            text_color="#A855F7", hover_color="#312E81", width=220, height=45,
            font=ctk.CTkFont(size=11, weight="bold", family="Consolas"),
            command=self._open_eye_control
        )
        self.btn_eye_control.pack(pady=5)
        
        # Bottom right: The Jarvis Orb
        self.vortex_canvas = ctk.CTkCanvas(self.bottom_bar, bg=BG_COLOR, highlightthickness=0, width=160, height=120)
        self.vortex_canvas.pack(side="right", padx=10)
        
        self.log("J.A.R.V.I.S. OPTICAL INTELLIGENCE CORE v5.0.1")
        self.log("Secure fullscreen assistant environment loaded.")
        self.log("Stabilizing camera hardware...")
        
        # Start Orb Animation
        self._animate_vortex()
        
        # Link transcript callback to this window
        self.orchestrator.voice._on_wake_callback = self._on_jarvis_wake
        
    def log(self, text):
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_txt.insert("end", f"[{timestamp}] {text}\n")
        self.log_txt.see("end")

    def _dispatch_log(self, text):
        self._schedule_ui(lambda t=text: self.log(t))

    def _animate_vortex(self):
        if not self.winfo_exists(): return
        self.vortex_canvas.delete("all")
        w = self.vortex_canvas.winfo_width() if self.vortex_canvas.winfo_width() > 10 else 160
        h = self.vortex_canvas.winfo_height() if self.vortex_canvas.winfo_height() > 10 else 120
        cx, cy = w // 2, h // 2
        
        self.vortex_angle += 2.0
        self.vortex_pulse += 0.1
        
        # Outer rotating rings
        self.vortex_canvas.create_oval(cx-45, cy-45, cx+45, cy+45, outline="#083344", width=1)
        self.vortex_canvas.create_oval(cx-52, cy-52, cx+52, cy+52, outline="#0E7490", width=1, dash=(2, 6))
        
        # Outer Tech Arcs
        self.vortex_canvas.create_arc(cx-40, cy-40, cx+40, cy+40, start=self.vortex_angle, extent=45, outline=ACCENT_COLOR, width=1, style="arc")
        self.vortex_canvas.create_arc(cx-40, cy-40, cx+40, cy+40, start=self.vortex_angle+180, extent=45, outline=ACCENT_COLOR, width=1, style="arc")
        
        # Glowing tech loops
        self.vortex_canvas.create_arc(cx-32, cy-32, cx+32, cy+32, start=-self.vortex_angle*2, extent=100, outline=GLOW_COLOR, width=3, style="arc")
        self.vortex_canvas.create_arc(cx-32, cy-32, cx+32, cy+32, start=-self.vortex_angle*2+180, extent=100, outline=GLOW_COLOR, width=3, style="arc")
        
        # Pulsing Core
        pulse_size = 18 + math.sin(self.vortex_pulse) * 3
        core_color = SUCCESS_COLOR
        if self.orchestrator.voice.is_speaking:
            core_color = "#A855F7"  # Purple
        elif getattr(self.orchestrator.voice, "is_listening", False):
            core_color = CAUTION_COLOR
            
        self.vortex_canvas.create_oval(cx-pulse_size-2, cy-pulse_size-2, cx+pulse_size+2, cy+pulse_size+2, outline=core_color, width=1)
        self.vortex_canvas.create_oval(cx-pulse_size, cy-pulse_size, cx+pulse_size, cy+pulse_size, fill=core_color, stipple="gray50", outline="")
        self.vortex_canvas.create_text(cx, cy, text="JARVIS", fill="black", font=ctk.CTkFont(size=7, weight="bold", family="Consolas"))
        
        # Scan line
        scan_y = (math.sin(self.vortex_pulse * 0.4) + 1) * (h / 2)
        self.vortex_canvas.create_line(cx-55, scan_y, cx+55, scan_y, fill=core_color, width=1)
        
        self.after(30, self._animate_vortex)

    def start_camera(self):
        if self.is_camera_active: return
        self.cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        if not self.cap.isOpened():
            self.cap = cv2.VideoCapture(0)
            
        if not self.cap.isOpened():
            self.log("CRITICAL ERROR: Failed to interface with camera hardware.")
            self.cam_label.configure(text="CAMERA HARDWARE OFFLINE")
            return
            
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        
        self.is_camera_active = True
        self.thread_running = True
        self.log("Camera array online. Streaming optical feed.")
        
        self.camera_thread = threading.Thread(target=self._camera_capture_loop, daemon=True)
        self.camera_thread.start()
        
        self.update_ui()

    def _stop_camera_systems(self):
        self.thread_running = False
        self.is_camera_active = False
        if self.cap:
            self.cap.release()
            self.cap = None
        self.log("Camera array offline.")

    def _open_eye_control(self):
        """Launch the gaze-driven Eye Cursor Control HUD from the camera HUD."""
        try:
            from ui.eye_control_hud import EyeControlHUD
            if (not hasattr(self, 'eye_hud_win') or self.eye_hud_win is None
                    or not self.eye_hud_win.winfo_exists()):
                self.eye_hud_win = EyeControlHUD(self.master, self.orchestrator)
            self.eye_hud_win.lift()
            self.eye_hud_win.focus_force()
            self.log("Ocular link launched — control the cursor with your eyes.")
        except Exception as e:
            self.log(f"Failed to launch Eye Control: {e}")

    def toggle_detection(self):
        self.detect_objects_enabled = not self.detect_objects_enabled
        if self.detect_objects_enabled:
            self.btn_detect.configure(text="TOGGLE OBJECT DETECTION: ON", border_color=ACCENT_COLOR, text_color=ACCENT_COLOR)
            self.log("Object segmentation algorithms activated.")
        else:
            self.btn_detect.configure(text="TOGGLE OBJECT DETECTION: OFF", border_color=MUTED_TEXT, text_color=MUTED_TEXT)
            self.log("Object segmentation algorithms suspended.")

    def detect_objects(self, frame):
        """
        OpenCV contours & edge detection to isolate separate foreground objects.
        """
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        
        # Canny edge detection + Morphological close to bridge edge gaps
        edges = cv2.Canny(blurred, 40, 120)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
        closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel)
        
        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        detected_objects = []
        annotated_frame = frame.copy()
        
        # Sort contours by size descending
        contours = sorted(contours, key=cv2.contourArea, reverse=True)
        
        obj_id = 1
        for contour in contours:
            area = cv2.contourArea(contour)
            # Filter noise and extremely large background blocks
            if 3500 < area < (frame.shape[0] * frame.shape[1] * 0.85):
                x, y, w, h = cv2.boundingRect(contour)
                
                # Aspect ratio check
                aspect_ratio = float(w) / h
                if 0.2 < aspect_ratio < 5.0:
                    # Crop object with padding
                    pad = 15
                    x1 = max(0, x - pad)
                    y1 = max(0, y - pad)
                    x2 = min(frame.shape[1], x + w + pad)
                    y2 = min(frame.shape[0], y + h + pad)
                    
                    cropped = frame[y1:y2, x1:x2]
                    
                    detected_objects.append({
                        "id": obj_id,
                        "box": (x, y, w, h),
                        "cropped": cropped
                    })
                    
                    # Cyan box BGR: (238, 211, 34)
                    cv2.rectangle(annotated_frame, (x, y), (x + w, y + h), (238, 211, 34), 2)
                    
                    # Glowing label background
                    cv2.rectangle(annotated_frame, (x, y - 20), (x + 85, y), (238, 211, 34), -1)
                    cv2.putText(annotated_frame, f"OBJECT {obj_id}", (x + 5, y - 6),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.35, (0, 0, 0), 1, cv2.LINE_AA)
                    
                    obj_id += 1
                    if obj_id > 6:
                        break
                        
        return annotated_frame, detected_objects

    def _camera_capture_loop(self):
        while self.thread_running:
            if not self.cap or not self.cap.isOpened():
                break
            ret, frame = self.cap.read()
            if not ret:
                continue
                
            self.latest_raw_frame = frame.copy()
            
            # Run Object Detection if enabled
            if self.detect_objects_enabled:
                processed_frame, detected_objs = self.detect_objects(frame)
                self.latest_detected_objects = detected_objs
            else:
                processed_frame = frame.copy()
                self.latest_detected_objects = []
                
            # Flip frame for mirror display
            frame_display = cv2.flip(processed_frame, 1)
            rgb_frame = cv2.cvtColor(frame_display, cv2.COLOR_BGR2RGB)
            
            if self.frame_queue.full():
                try:
                    self.frame_queue.get_nowait()
                except queue.Empty:
                    pass
            self.frame_queue.put(rgb_frame)

    def update_ui(self):
        try:
            if not self.winfo_exists() or not self.is_camera_active:
                return
        except:
            return
            
        try:
            rgb_frame = self.frame_queue.get_nowait()
            
            # Render to label
            img = PIL.Image.fromarray(rgb_frame)
            
            # Scale to fit camera panel nicely while maintaining aspect ratio
            panel_w = self.cam_container.winfo_width() - 20
            panel_h = self.cam_container.winfo_height() - 60
            if panel_w <= 100 or panel_h <= 100:
                panel_w, panel_h = 960, 540
                
            img_scaled = ctk.CTkImage(light_image=img, dark_image=img, size=(panel_w, panel_h))
            self.cam_label.configure(image=img_scaled, text="")
            self.cam_label._image = img_scaled
            
            # Update objects text
            if self.detect_objects_enabled and self.latest_detected_objects:
                obj_count = len(self.latest_detected_objects)
                self.objects_lbl.configure(text=f"DETECTED OBJECTS: {obj_count} SEPARATE OBJECTS REGISTERED", text_color=SUCCESS_COLOR)
            else:
                self.objects_lbl.configure(text="DETECTED OBJECTS: NONE (OR DETECTION SUSPENDED)", text_color=CAUTION_COLOR)
                
        except queue.Empty:
            pass
            
        self.after(20, self.update_ui)

    def _add_message(self, sender: str, message: str, color: str = "white"):
        self.chat_display.configure(state="normal")
        timestamp = datetime.now().strftime("%H:%M")
        txt_color = ACCENT_COLOR if sender == "JARVIS" else "#F1F5F9"
        
        self.chat_display.insert("end", f"[{timestamp}] {sender}\n", txt_color)
        self.chat_display.insert("end", f"{message}\n\n", "white")
        self.chat_display.see("end")
        self.chat_display.configure(state="disabled")

    def _display_screenshot_inline(self, image_base64: str, filepath: str = ""):
        if not image_base64: return
        try:
            from PIL import Image
            import io
            import base64 as b64
            self.chat_display.configure(state="normal")
            img_data = b64.b64decode(image_base64)
            img = Image.open(io.BytesIO(img_data))
            display_img = ctk.CTkImage(img, size=(min(240, img.width), min(160, img.height)))
            img_label = ctk.CTkLabel(self.chat_display, image=display_img, text="", fg_color="transparent")
            img_label._image = display_img
            self.chat_display.window_create("end", window=img_label)
            self.chat_display.insert("end", "\n\n")
            self.chat_display.see("end")
            self.chat_display.configure(state="disabled")
        except Exception:
            pass

    def on_user_input(self, text: str):
        self._add_message("YOU", text, "white")

    def on_jarvis_response(self, text: str):
        self._remove_thinking()
        self._add_message("JARVIS", text, "white")
        self.set_status("SYSTEM READY", SUCCESS_COLOR)

    def display_screenshots(self, screenshots: list):
        if not screenshots: return
        self.chat_display.configure(state="normal")
        self.chat_display.insert("end", "\n[Optical Analysis Frame Attached]\n", ACCENT_COLOR)
        for screenshot in screenshots:
            if screenshot.get("image_base64"):
                self._display_screenshot_inline(screenshot["image_base64"], screenshot.get("path", ""))
        self.chat_display.configure(state="disabled")

    def show_thinking(self):
        self.set_status("PROCESSING...", ACCENT_COLOR)
        self.chat_display.configure(state="normal")
        self.chat_display.insert("end", "» Optical core analysis in progress...\n", "#94A3B8")
        self.chat_display.mark_set("think_start", "end - 2 lines")
        self.chat_display.mark_set("think_end", "end")
        self.chat_display.see("end")
        self.chat_display.configure(state="disabled")

    def _remove_thinking(self):
        self.chat_display.configure(state="normal")
        try:
            if "think_start" in self.chat_display.mark_names():
                self.chat_display.delete("think_start", "think_end")
        except: pass
        self.chat_display.configure(state="disabled")

    def add_thinking_step(self, step_text: str, is_delta: bool = False, overwrite_last: bool = False):
        self.chat_display.configure(state="normal")
        try:
            if "think_start" in self.chat_display.mark_names():
                pos = self.chat_display.index("think_end - 1 lines")
                if is_delta:
                    self.chat_display.insert(pos, step_text, "#64748B")
                else:
                    self.chat_display.insert(pos, f" » {step_text}\n", "#94A3B8")
                self.chat_display.see("end")
        except: pass
        self.chat_display.configure(state="disabled")

    def set_status(self, text: str, color: str = ACCENT_COLOR):
        # We also write this to log for transparency
        self.log(f"Status changed to: {text}")

    @async_handler
    async def _on_send_click(self):
        query = self.entry.get()
        if not query.strip(): return
        self.entry.delete(0, "end")
        await self._process_user_query(query)

    async def _process_user_query(self, query: str):
        self.on_user_input(query)
        self.show_thinking()
        
        # Directly execute the webcam skill with this query!
        # Because we are in Webcam mode, any query should instantly read the webcam feed.
        response = await self.orchestrator._process_message(query, self)
        if response:
            self.on_jarvis_response(response)
            await self.orchestrator.voice.speak(response)

    @async_handler
    async def trigger_manual_analysis(self):
        self.log("Manual trigger of optical analysis initiated.")
        await self._process_user_query("Describe what is in front of the camera and identify the objects separately.")

    @async_handler
    async def _on_jarvis_wake(self):
        if not self.orchestrator.voice.is_awake:
            self.orchestrator.voice.is_awake = True
            self.show_thinking()
            await self.orchestrator.voice.speak("Yes, Sir?")

    def show_welcome(self): pass
    def show_user_message(self, text): self.on_user_input(text)
    def show_status(self, text): self.log(text)
    def show_skill_execution(self, name, args): 
        self.add_thinking_step(f"Triggered skill {name}")

    def close_assistant(self):
        self.log("Closing optical assistant interface...")
        # Reset the voice wake callback back to the main GUI
        if self.master and hasattr(self.master, "_on_jarvis_wake"):
            self.orchestrator.voice._on_wake_callback = self.master._on_jarvis_wake
            
        asyncio.create_task(self.fade_out_and_destroy())
