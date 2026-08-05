import customtkinter as ctk
import cv2
import PIL.Image
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision
import pyautogui
from datetime import datetime
import numpy as np
import os
import sys
import urllib.request
import threading
import queue
import asyncio
from ui.air_typing import AirTypingEngine
from core.gesture_mouse import (
    detect_gesture as _shared_detect_gesture, ClickState,
    AIR_TOGGLE_HOLD_FRAMES, AIR_TOGGLE_GESTURES,
)


def _get_model_dir():
    if getattr(sys, 'frozen', False):
        return sys._MEIPASS
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Performance tweaks for PyAutoGUI
import ctypes
from ctypes import wintypes
pyautogui.FAILSAFE = False
pyautogui.PAUSE = 0

def get_window_under_cursor():
    point = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
    hwnd = ctypes.windll.user32.WindowFromPoint(point)
    if hwnd:
        return ctypes.windll.user32.GetAncestor(hwnd, 3) # GA_ROOT = 3
    return None

def get_window_rect(hwnd):
    rect = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom

def move_window(hwnd, x, y):
    # SWP_NOSIZE = 0x0001, SWP_NOZORDER = 0x0004
    ctypes.windll.user32.SetWindowPos(hwnd, 0, x, y, 0, 0, 0x0001 | 0x0004)

def show_window(hwnd, cmd):
    # SW_HIDE = 0, SW_SHOW = 5
    ctypes.windll.user32.ShowWindow(hwnd, cmd)

class CameraHUD(ctk.CTkToplevel):
    def __init__(self, master, orchestrator):
        super().__init__(master)
        self.orchestrator = orchestrator
        self.title("J.A.R.V.I.S. VISION HUD")
        self.geometry("1100x700")
        self.configure(fg_color="#040914")
        
        self.cap = None
        self.is_camera_active = False
        self.screen_w, self.screen_h = pyautogui.size()
        
        # Concurrency / Background Processing
        self.frame_queue = queue.Queue(maxsize=1)
        self._ui_callback_queue = queue.Queue()  # Thread-safe queue for UI updates
        self.camera_thread = None
        self.thread_running = False
        
        # Model loading state
        self.model_loading = False
        self.model_ready = False
        
        # Debounce/state variables
        self.gesture_cooldown = 0
        self.click_state = ClickState()
        self.cursor_active = True
        self.has_greeted = False
        self.prev_cx = None
        self.prev_cy = None
        self.click_start_x = None
        self.click_start_y = None
        self.last_scroll_y = None
        self.latest_raw_frame = None
        
        # Window Grabbing state
        self.grabbed_window_hwnd = None
        self.grab_offset_x = 0
        self.grab_offset_y = 0
        
        # Air Typing engine + floating overlay
        self.air_typing = AirTypingEngine()
        self._air_typing_toggle_cooldown = 0
        self._three_finger_hold = 0
        self._air_overlay = None  # CTkToplevel overlay window
        self._air_overlay_w = 900
        self._air_overlay_h = 300
        self._air_header_h = 30
        
        self._setup_ui()
        self.after(200, self._initialize_ai_model)
        self._poll_ui_callbacks()
    
    def _poll_ui_callbacks(self):
        """Main-thread poller that drains the UI callback queue safely."""
        try:
            while True:
                callback = self._ui_callback_queue.get_nowait()
                callback()
        except queue.Empty:
            pass
        except Exception:
            pass
        try:
            if self.winfo_exists():
                self.after(50, self._poll_ui_callbacks)
        except Exception:
            pass

    def _schedule_ui(self, callback):
        """Thread-safe: enqueue a callable to be executed on the main (Tk) thread."""
        self._ui_callback_queue.put(callback)

    def _initialize_ai_model(self):
        """Load the mediapipe model in a background thread to prevent GUI freezing."""
        if self.model_loading or self.model_ready:
            return
        self.model_loading = True
        self.init_btn.configure(text="LOADING MODEL...", state="disabled")

        def _load():
            try:
                model_dir = _get_model_dir()
                task_path = os.path.join(model_dir, "hand_landmarker.task")
                if not os.path.isfile(task_path):
                    self._dispatch_log("Downloading AI Hand Tracking models...")
                    url = 'https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task'
                    urllib.request.urlretrieve(url, task_path)
                    self._dispatch_log("Model download complete.")

                base_options = python.BaseOptions(model_asset_path=task_path)
                options = vision.HandLandmarkerOptions(
                    base_options=base_options,
                    num_hands=1,
                    min_hand_detection_confidence=0.7,
                    min_hand_presence_confidence=0.7,
                    min_tracking_confidence=0.7
                )
                self.detector = vision.HandLandmarker.create_from_options(options)
                self.model_loading = False
                self.model_ready = True
                self._dispatch_log("Module mediapipe.tasks correctly established.")
                self._dispatch_log("Awaiting camera array initialization...")
                self._schedule_ui(lambda: self.init_btn.configure(text="INITIALIZE", state="normal"))
            except Exception as e:
                self.model_loading = False
                self.model_ready = False
                self._dispatch_log(f"CRITICAL ERROR loading model: {e}")
                self._schedule_ui(lambda: self.init_btn.configure(text="RETRY MODEL LOAD", state="normal"))
        
        threading.Thread(target=_load, daemon=True).start()

    def _setup_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)
        
        self.ctrl_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.ctrl_frame.grid(row=0, column=0, sticky="nw", padx=20, pady=20)
        
        self.status_lbl = ctk.CTkLabel(self.ctrl_frame, text="STATUS\nSTANDBY", font=ctk.CTkFont(size=14, weight="bold"), text_color="#EF4444")
        self.status_lbl.pack(side="left", padx=10)
        
        self.init_btn = ctk.CTkButton(self.ctrl_frame, text="INITIALIZE", border_color="#00D1FF", border_width=1, fg_color="transparent", hover_color="#1E293B", command=self.toggle_camera)
        self.init_btn.pack(side="left", padx=10)
        
        self.voice_btn = ctk.CTkButton(self.ctrl_frame, text="DISABLE VOICE", border_color="#EF4444", border_width=1, fg_color="transparent", hover_color="#1E293B", command=self.toggle_voice)
        self.voice_btn.pack(side="left", padx=10)

        self.eye_btn = ctk.CTkButton(self.ctrl_frame, text="👁 EYE CONTROL", border_color="#A855F7", border_width=1, fg_color="transparent", hover_color="#1E293B", command=self._open_eye_control)
        self.eye_btn.pack(side="left", padx=10)
        
        self.cam_frame = ctk.CTkFrame(self, fg_color="#0D1A30", width=640, height=480)
        self.cam_frame.grid(row=1, column=0, padx=20, pady=5, sticky="nsew")
        self.cam_frame.pack_propagate(False)
        self.cam_label = ctk.CTkLabel(self.cam_frame, text="SYSTEM OFFLINE\nPRESS INITIALIZE TO BEGIN SESSION", font=ctk.CTkFont(size=16), text_color="#00D1FF")
        self.cam_label.place(relx=0.5, rely=0.5, anchor="center")
        
        self.proto_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.proto_frame.grid(row=2, column=0, sticky="sw", padx=20, pady=20)
        
        ctk.CTkLabel(self.proto_frame, text="GESTURE PROTOCOLS", font=ctk.CTkFont(size=12, weight="bold"), text_color="#00BAFF").pack(anchor="w")
        proto_txt = "🔴 FIST: GRAB WINDOW         🟢 PALM: DROP WINDOW\n🟡 WAVE: GREET MASTER        🔵 POINT: ANALYZE\n🤏 INDEX PINCH: LEFT CLICK   🤏 PINKY PINCH: RIGHT CLICK\n✌️ TWO FINGER UP: SCROLL     ⌨️  HOLD 3 FINGERS / 🤘 ROCK: AIR TYPE"
        ctk.CTkLabel(self.proto_frame, text=proto_txt, justify="left", font=ctk.CTkFont(size=11), text_color="#94A3B8").pack(anchor="w")
        
        self.log_frame = ctk.CTkFrame(self, fg_color="#0D1A30")
        self.log_frame.grid(row=0, column=1, rowspan=3, sticky="nsew", padx=20, pady=20)
        self.log_frame.grid_columnconfigure(0, weight=1)
        self.log_frame.grid_rowconfigure(1, weight=1)
        
        header_frame = ctk.CTkFrame(self.log_frame, fg_color="transparent")
        header_frame.grid(row=0, column=0, sticky="ew", padx=10, pady=5)
        ctk.CTkLabel(header_frame, text="SYSTEM LOG", text_color="#00D1FF", font=ctk.CTkFont(size=12, weight="bold")).pack(side="left")
        
        self.log_txt = ctk.CTkTextbox(self.log_frame, fg_color="#040914", text_color="#33FF33", font=ctk.CTkFont(family="Consolas", size=12))
        self.log_txt.grid(row=1, column=0, sticky="nsew", padx=10, pady=10)
        
        self.log("J.A.R.V.I.S. VISION KERNEL v4.0.1")
        self.log("Module initialized successfully.")
        
    def log(self, text):
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_txt.insert("end", f"[{timestamp}] {text}\n")
        self.log_txt.see("end")

    def _dispatch_log(self, text):
        """Thread-safe logging via the UI callback queue."""
        try:
            self._schedule_ui(lambda t=text: self.log(t))
        except Exception:
            pass

    # ── Air Typing Floating Overlay ───────────────────────────────────

    def _show_air_overlay(self):
        """Create and show the floating keyboard overlay in the middle of the screen."""
        if self._air_overlay is not None:
            return
        ov = ctk.CTkToplevel(self)
        ov.title("Air Typing")
        ov.overrideredirect(True)
        ov.attributes('-topmost', True)
        ov.attributes('-alpha', 0.92)
        ov.configure(fg_color="#0A0F1E")

        w, h = self._air_overlay_w, self._air_overlay_h
        sx, sy = self.screen_w, self.screen_h
        x = (sx - w) // 2
        y = (sy - (h + self._air_header_h)) // 2
        ov.geometry(f"{w}x{h + self._air_header_h}+{x}+{y}")

        header = ctk.CTkFrame(ov, fg_color="#0A0F1E", height=self._air_header_h)
        header.pack(fill="x")
        ctk.CTkLabel(header, text="AIR TYPING", text_color="#00D1FF",
                     font=ctk.CTkFont(size=11, weight="bold")).pack(side="left", padx=10)
        ctk.CTkButton(header, text="✕ CLOSE", width=76, height=22,
                      fg_color="#7F1D1D", hover_color="#B91C1C",
                      font=ctk.CTkFont(size=11, weight="bold"),
                      command=self._close_air_typing).pack(side="right", padx=6, pady=3)

        ov._kb_label = ctk.CTkLabel(ov, text="", fg_color="transparent")
        ov._kb_label.pack(fill="both", expand=True)

        self._air_overlay = ov

        # Make it non-focusable so it never steals focus from the user's app
        ov.after(100, self._set_overlay_no_activate)

    def _set_overlay_no_activate(self):
        """Win32: set WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW so overlay can't steal focus."""
        try:
            ov = self._air_overlay
            if ov is None:
                return
            GWL_EXSTYLE = -20
            WS_EX_NOACTIVATE = 0x08000000
            WS_EX_TOOLWINDOW = 0x00000080
            hwnd = ctypes.windll.user32.GetParent(ov.winfo_id())
            if not hwnd:
                hwnd = ctypes.windll.user32.FindWindowW(None, "Air Typing")
            if hwnd:
                style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                ctypes.windll.user32.SetWindowLongW(
                    hwnd, GWL_EXSTYLE,
                    style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
                )
        except Exception:
            pass

    def _hide_air_overlay(self):
        """Destroy the floating overlay window."""
        if self._air_overlay is not None:
            try:
                self._air_overlay.destroy()
            except Exception:
                pass
            self._air_overlay = None

    def _close_air_typing(self):
        """Close the air keyboard (close button / gesture / ESC all end here)."""
        if self.air_typing.active:
            self.air_typing.toggle()
        self._air_typing_toggle_cooldown = 45
        self._three_finger_hold = 0
        self._hide_air_overlay()
        self.log(">> Protocol: AIR TYPING MODE DEACTIVATED")

    def _update_air_overlay(self, rgb_array):
        """Update the overlay window image from a numpy RGB array."""
        try:
            ov = self._air_overlay
            if ov is None or not ov.winfo_exists():
                return
            img = PIL.Image.fromarray(rgb_array)
            ctk_img = ctk.CTkImage(light_image=img, dark_image=img,
                                   size=(self._air_overlay_w, self._air_overlay_h))
            ov._kb_label.configure(image=ctk_img, text="")
            ov._kb_label._image = ctk_img
        except Exception:
            pass

    def toggle_camera(self):
        if self.model_loading:
            self.log("Model is still loading. Please wait...")
            return
        if not self.model_ready or not hasattr(self, 'detector'):
            self.log("AI tracking model not loaded. Retrying initialization...")
            self._initialize_ai_model()
            return

        if self.is_camera_active:
            self._stop_camera_systems()
        else:
            self._start_camera_systems()

    def _open_eye_control(self):
        """Launch the gaze-driven Eye Cursor Control HUD from the camera HUD."""
        try:
            from ui.eye_control_hud import EyeControlHUD
            if (not hasattr(self, 'eye_hud_win') or self.eye_hud_win is None
                    or not self.eye_hud_win.winfo_exists()):
                self.eye_hud_win = EyeControlHUD(self.master, self.orchestrator)
            self.eye_hud_win.lift()
            self.eye_hud_win.focus_force()
            self.log(">> Ocular link launched — control the cursor with your eyes.")
        except Exception as e:
            self.log(f"Failed to launch Eye Control: {e}")

    def toggle_voice(self):
        if not self.is_camera_active:
            self.log("Initialize systems before toggling voice module.")
            return

        is_muted = getattr(self.orchestrator.voice, 'is_muted', False)
        if not is_muted:
            # Mute the mic locally without terminating the backend thread links
            self.orchestrator.voice.is_muted = True
            self.voice_btn.configure(text="ENABLE VOICE", border_color="#10B981")
            self.log("Microphone Hardware Muted. Voice Agent Disabled.")
        else:
            # Unmute the mic
            self.orchestrator.voice.is_muted = False
            self.voice_btn.configure(text="DISABLE VOICE", border_color="#EF4444")
            self.log("Microphone Live. Voice Agent Enabled.")

    def _start_camera_systems(self):
        self.cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        if not self.cap.isOpened():
            self.cap = cv2.VideoCapture(0)
            
        if not self.cap.isOpened():
            self.log("CRITICAL ERROR: Failed to interface with camera hardware.")
            return
            
        # Optimize camera buffers for zero latency
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        self.is_camera_active = True
        self.thread_running = True
        self.status_lbl.configure(text="STATUS\nONLINE", text_color="#10B981")
        self.init_btn.configure(text="TERMINATE")
        self.log("Camera array online. Optical sensors receiving data.")
        
        # Start hardware loop in background thread
        self.camera_thread = threading.Thread(target=self._camera_capture_loop, daemon=True)
        self.camera_thread.start()
        
        # Start UI loop polling
        self.update_ui()
        
        # Async Voice Startup
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                asyncio.ensure_future(self._setup_voice())
            else:
                loop.create_task(self._setup_voice())
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            loop.create_task(self._setup_voice())

    def _stop_camera_systems(self):
        self.thread_running = False
        self.is_camera_active = False
        self.status_lbl.configure(text="STATUS\nSTANDBY", text_color="#EF4444")
        self.init_btn.configure(text="INITIALIZE")
        if self.cap:
            self.cap.release()
        try:
            self.cam_label.configure(image=None, text="SYSTEM OFFLINE")
        except Exception:
            pass
        self.log("Camera array disconnected.")
        self.cap = None
        
        # Clean up air typing overlay
        self.air_typing.active = False
        self._hide_air_overlay()
        
        # Sleep voice loop
        self.orchestrator.voice.is_listening = False
        self.orchestrator.voice.is_awake = False
        try:
            self.voice_btn.configure(text="DISABLE VOICE", border_color="#EF4444")
        except Exception:
            pass

    async def _setup_voice(self):
        """Integrate Gemini 3 Flash Live inside the Camera HUD natively."""
        self.log("Integrating Gemini Live Voice module...")
        if not self.orchestrator.voice.ws:
            success = await self.orchestrator.voice.connect()
            if not success:
                self.log("Failed to interface with Gemini Voice API.")
                return
        
        self.log("Voice module fully integrated and active.")
        self.orchestrator.voice.is_awake = True
        await self.orchestrator.voice.speak("Sir, camera systems and audio links are integrated and online.")
        
        # Bridge the live listening transcript
        asyncio.create_task(self.orchestrator.voice.listen_continuous(self._on_voice_transcript))

    async def _on_voice_transcript(self, text):
        """Handle incoming speech from Gemini Live."""
        self._dispatch_log(f"USER (Voice): {text}")
        if self.orchestrator.voice.is_awake:
            # We treat the HUD exactly like the UI handler
            response = await self.orchestrator._process_message(text, self)
            if response:
                self.show_jarvis_response(response)

    # --- UI Mock Interfaces to satisfy Orchestrator hooks ---
    def show_welcome(self): pass
    def show_user_message(self, text): pass
    def show_jarvis_response(self, text): 
        self._dispatch_log(f"JARVIS: {text}")
        loop = asyncio.get_event_loop()
        loop.create_task(self.orchestrator.voice.speak(text))
    def show_status(self, text): pass
    def show_skill_execution(self, name, args): 
        self._dispatch_log(f"SKILL TRIGGERED: {name}")
    def add_thinking_step(self, text, is_delta=False):
        if not is_delta:
            self._dispatch_log(f"THINKING: {text}")
    def _remove_thinking(self): pass
    def display_screenshots(self, screenshots): pass

    def _camera_capture_loop(self):
        """Runs purely in the background to handle OpenCV and MediaPipe processing without lag."""
        while self.thread_running:
            if not self.cap or not self.cap.isOpened():
                break
                
            ret, frame = self.cap.read()
            if not ret:
                continue
                
            self.latest_raw_frame = frame.copy()
                
            # Hardware Mirror
            frame_mirrored = cv2.flip(frame, 1) 
            rgb_frame = cv2.cvtColor(frame_mirrored, cv2.COLOR_BGR2RGB)
            
            # AI Inference
            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)
            detection_result = self.detector.detect(mp_image)
            
            # Push to the UI queue for rendering
            if self.frame_queue.full():
                try:
                    self.frame_queue.get_nowait()
                except queue.Empty:
                    pass
            self.frame_queue.put((rgb_frame, detection_result))

    def update_ui(self):
        """Fast UI loop that consumes processed frames."""
        try:
            if not self.winfo_exists() or not self.is_camera_active:
                return
        except:
            return
            
        try:
            rgb_frame, detection_result = self.frame_queue.get_nowait()
            
            if len(detection_result.hand_landmarks) > 0:
                for hand_landmarks in detection_result.hand_landmarks:
                    # Draw connecting lines manually
                    for lm in hand_landmarks:
                        x, y = int(lm.x * rgb_frame.shape[1]), int(lm.y * rgb_frame.shape[0])
                        cv2.circle(rgb_frame, (x, y), 3, (0, 255, 0), -1)
                    
                    gesture = _shared_detect_gesture(hand_landmarks, self.click_state.is_clicking, self.click_state.is_right_clicking)
                    
                    index_tip = hand_landmarks[8]
                    
                    # Compute hand center for cursor/grab mapping
                    avg_x = sum(lm.x for lm in hand_landmarks) / len(hand_landmarks)
                    avg_y = sum(lm.y for lm in hand_landmarks) / len(hand_landmarks)
                    
                    cx = int(np.interp(avg_x, [0.1, 0.9], [0, self.screen_w]))
                    cy = int(np.interp(avg_y, [0.1, 0.9], [0, self.screen_h]))
                    
                    # Apply Exponential Moving Average (EMA) for smoother response
                    if self.prev_cx is None:
                        self.prev_cx = cx
                        self.prev_cy = cy
                    else:
                        alpha = 0.4  # Lower values mean more smoothing
                        self.prev_cx = self.prev_cx * (1 - alpha) + cx * alpha
                        self.prev_cy = self.prev_cy * (1 - alpha) + cy * alpha
                        
                    final_x = int(self.prev_cx)
                    final_y = int(self.prev_cy)
                    
                    # --- AIR TYPING TOGGLE (HOLD three fingers up / rock sign ~0.5s) ---
                    # Runs every frame, including while air typing is active,
                    # so the same gesture reliably closes the keyboard too.
                    if self._air_typing_toggle_cooldown > 0:
                        self._air_typing_toggle_cooldown -= 1
                    if gesture in AIR_TOGGLE_GESTURES:
                        if self._air_typing_toggle_cooldown <= 0:
                            self._three_finger_hold += 1
                            if self._three_finger_hold >= AIR_TOGGLE_HOLD_FRAMES:
                                self._three_finger_hold = 0
                                self._air_typing_toggle_cooldown = 45
                                self.click_state.release_all()
                                msg = self.air_typing.toggle()
                                self.log(f">> Protocol: {msg}")
                                if self.air_typing.active:
                                    self._show_air_overlay()
                                else:
                                    self._hide_air_overlay()
                    else:
                        self._three_finger_hold = 0

                    # --- AIR TYPING MODE ---
                    if self.air_typing.active:
                        is_pinching = (gesture == "INDEX_PINCH")
                        overlay_img, pressed = self.air_typing.process(
                            index_tip.x, index_tip.y, is_pinching,
                            ow=self._air_overlay_w, oh=self._air_overlay_h
                        )
                        if pressed:
                            self.log(f">> Air Typed: {pressed}")
                        if not self.air_typing.active:
                            # Closed via the keyboard's ESC key
                            self._close_air_typing()
                        elif overlay_img is not None:
                            self._update_air_overlay(overlay_img)
                        self.air_typing.draw_camera_crosshair(rgb_frame, index_tip.x, index_tip.y)
                        continue  # Skip normal gesture processing while air typing
                    
                    if self.cursor_active:
                        # Stabilize cursor during click to prevent accidental micro-drags
                        if self.click_state.is_clicking and self.click_start_x is not None:
                            dx = final_x - self.click_start_x
                            dy = final_y - self.click_start_y
                            if (dx*dx) + (dy*dy) < 900:  # 30 pixels tolerance radius squared
                                final_x = self.click_start_x
                                final_y = self.click_start_y

                        try:
                            ctypes.windll.user32.SetCursorPos(final_x, final_y)
                        except Exception:
                            pass

                    if gesture == "INDEX_PINCH":
                        if not self.click_state.is_clicking:
                            self.log(">> Protocol: MOUSE_LEFT_CLICK_DOWN")
                            self.click_state.left_down()
                            if self.cursor_active:
                                self.click_start_x = final_x
                                self.click_start_y = final_y
                    else:
                        if self.click_state.is_clicking:
                            self.log(">> Protocol: MOUSE_LEFT_CLICK_UP")
                            self.click_state.left_up()
                            self.click_start_x = None
                            self.click_start_y = None

                    if gesture == "PINKY_PINCH":
                        if not self.click_state.is_right_clicking:
                            self.log(">> Protocol: MOUSE_RIGHT_CLICK_DOWN")
                            self.click_state.right_down()
                    else:
                        if self.click_state.is_right_clicking:
                            self.log(">> Protocol: MOUSE_RIGHT_CLICK_UP")
                            self.click_state.right_up()

                    if gesture == "SCROLL":
                        curr_y = hand_landmarks[8].y # Index tip Y
                        if self.last_scroll_y is not None:
                            diff = self.last_scroll_y - curr_y # Up is smaller Y
                            if abs(diff) > 0.01:
                                scroll_amt = int(diff * 1500)
                                # MOUSEEVENTF_WHEEL = 0x0800
                                ctypes.windll.user32.mouse_event(0x0800, 0, 0, scroll_amt, 0)
                                self.last_scroll_y = curr_y
                        else:
                            self.last_scroll_y = curr_y
                    else:
                        self.last_scroll_y = None

                    # --- WINDOW GRAB/DROP LOGIC ---
                    if gesture == "GRAB":
                        if self.grabbed_window_hwnd is None:
                            hwnd = get_window_under_cursor()
                            if hwnd:
                                buffer = ctypes.create_unicode_buffer(512)
                                ctypes.windll.user32.GetWindowTextW(hwnd, buffer, 512)
                                title = buffer.value
                                if title and "HUD" not in title and "HUB" not in title:
                                    self.grabbed_window_hwnd = hwnd
                                    left, top, right, bottom = get_window_rect(hwnd)
                                    self.grab_offset_x = final_x - left
                                    self.grab_offset_y = final_y - top
                                    show_window(hwnd, 0) # SW_HIDE
                                    self.log(f">> Protocol: WINDOW_GRABBED (HIDDEN) [{title}]")
                    elif gesture == "DROP":
                        if self.grabbed_window_hwnd is not None:
                            new_x = final_x - self.grab_offset_x
                            new_y = final_y - self.grab_offset_y
                            move_window(self.grabbed_window_hwnd, new_x, new_y)
                            show_window(self.grabbed_window_hwnd, 5) # SW_SHOW
                            self.log(">> Protocol: WINDOW_DROPPED (REVEALED)")
                            self.grabbed_window_hwnd = None

                    # If grabbed, we can optionally move it while hidden so it's ready when dropped
                    if self.grabbed_window_hwnd:
                        new_x = final_x - self.grab_offset_x
                        new_y = final_y - self.grab_offset_y
                        move_window(self.grabbed_window_hwnd, new_x, new_y)
                            
                    if gesture and gesture not in ["INDEX_PINCH", "PINKY_PINCH", "SCROLL", "GRAB", "DROP", "THREE_FINGER_PINCH", "THREE_FINGERS_UP", "ROCK_SIGN"] and self.gesture_cooldown <= 0:
                        self.process_gesture(gesture)
            else:
                # Safety fallback: If tracking loses the hand mid-click, forcefully release.
                if self.click_state.is_clicking or self.click_state.is_right_clicking:
                    self.log(">> Protocol: MOUSE_RELEASE (Hand Lost)")
                self.click_state.release_all()
                self._three_finger_hold = 0
                
                if self.grabbed_window_hwnd:
                    self.log(">> Protocol: WINDOW_DROPPED (Hand Lost)")
                    show_window(self.grabbed_window_hwnd, 5) # Ensure it reappears
                    self.grabbed_window_hwnd = None
                    
                self.click_start_x = None
                self.click_start_y = None
                self.last_scroll_y = None
            
            if self.gesture_cooldown > 0:
                self.gesture_cooldown -= 1
                
            # Render to Tkinter label
            img = PIL.Image.fromarray(rgb_frame)
            imgtk = ctk.CTkImage(light_image=img, dark_image=img, size=(640, 480))
            self.cam_label.configure(image=imgtk, text="")
            self.cam_label._image = imgtk # Keep ref
            
        except queue.Empty:
            pass
            
        # Recursive UI poll (15ms is extremely fast/fluid for GUI update)
        self.after(15, self.update_ui)

    def process_gesture(self, gesture):
        if self.gesture_cooldown > 0:
            return
            
        self.log(f">> Gesture Recognized: [{gesture}]")
        self.gesture_cooldown = 20
        
        if gesture == "WAVE":
            if not self.has_greeted:
                self.log("Action: Greeting Protocol triggered.")
                try:
                    loop = asyncio.get_event_loop()
                    loop.create_task(self.orchestrator.voice.speak("Hello Sir, monitoring systems are online, and I am ready."))
                except Exception: pass
                self.has_greeted = True
        elif gesture == "DROP":
            self.log_txt.delete("1.0", "end")
            self.log("Action: Display logs cleared.")
        elif gesture == "POINT":
            self.log("Action: Pointing detected.")

    def destroy(self):
        self._hide_air_overlay()
        self._stop_camera_systems()
        try:
            if hasattr(self, 'detector'):
                self.detector.close()
        except Exception: pass
        try:
            super().destroy()
        except Exception: pass
