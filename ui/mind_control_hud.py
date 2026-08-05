"""
Mind Control HUD — Face & Wink Control Interface
Uses MediaPipe Face Mesh for head tracking and Eye Aspect Ratio (EAR) for winks.
Updated with Eyelid Visual Tracking.
"""

import customtkinter as ctk
import cv2
import PIL.Image
import numpy as np
import pyautogui
import threading
import queue
import time
import ctypes
import os
import sys
import urllib.request
from utils.logger import get_logger
from utils.gaze_processor import FaceControlProcessor
from utils.calibration_manager import calibration_manager

log = get_logger(__name__)


def _get_model_dir():
    if getattr(sys, 'frozen', False):
        return sys._MEIPASS
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Performance optimization
pyautogui.FAILSAFE = False
pyautogui.PAUSE = 0

class MindControlHUD(ctk.CTkToplevel):
    def __init__(self, master, orchestrator):
        super().__init__(master)
        self.orchestrator = orchestrator
        self.title("J.A.R.V.I.S. NEURAL LINK (EYE+FACE)")
        self.geometry("1100x750")
        self.configure(fg_color="#040914")
        
        self.screen_w, self.screen_h = pyautogui.size()
        
        # State
        self.is_camera_active = False
        self.last_face_pos = (0.5, 0.5)
        self.last_x, self.last_y = self.screen_w // 2, self.screen_h // 2
        
        # Wink State Machine
        self.l_wink_start = 0
        self.r_wink_start = 0
        self.is_l_holding = False
        self.is_r_holding = False
        self.ear_threshold = 0.20 # Optimized for definitive closure
        
        # Threads
        self.frame_queue = queue.Queue(maxsize=1)
        self.thread_running = False
        self.face_proc = FaceControlProcessor()
        
        self._setup_ui()
        self.after(200, self._initialize_ai_model)
        
    def _initialize_ai_model(self):
        def _load():
            try:
                model_dir = _get_model_dir()
                task_path = os.path.join(model_dir, "face_landmarker.task")
                if not os.path.isfile(task_path):
                    self._dispatch_log("Downloading Neural Face Landmarker...")
                    url = 'https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task'
                    urllib.request.urlretrieve(url, task_path)
                    self._dispatch_log("Neural kernels localized.")

                if self.face_proc.initialize(task_path):
                    self._dispatch_log("Neural link established. Systems ready.")
                else:
                    self._dispatch_log("CRITICAL: Failed to initialize Neural Mapping.")
            except Exception as e:
                self._dispatch_log(f"NEURAL ERROR: {e}")
        
        threading.Thread(target=_load, daemon=True).start()

    def _setup_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        
        # Header
        self.header = ctk.CTkFrame(self, fg_color="transparent")
        self.header.grid(row=0, column=0, sticky="ew", padx=20, pady=20)
        
        self.title_lbl = ctk.CTkLabel(self.header, text="NEURAL FEEDBACK INTERFACE", font=ctk.CTkFont(size=18, weight="bold"), text_color="#A855F7")
        self.title_lbl.pack(side="left")
        
        self.status_lbl = ctk.CTkLabel(self.header, text="● STANDBY", text_color="#EF4444", font=ctk.CTkFont(size=12, weight="bold"))
        self.status_lbl.pack(side="left", padx=20)
        
        self.ctrl_btn = ctk.CTkButton(self.header, text="INITIALIZE SYSTEMS", fg_color="#1E293B", border_width=1, border_color="#A855F7", command=self.toggle_systems)
        self.ctrl_btn.pack(side="right", padx=10)
        
        self.center_btn = ctk.CTkButton(self.header, text="SET NEUTRAL CENTER", fg_color="#1E293B", border_width=1, border_color="#00D1FF", command=self.recalibrate_center)
        self.center_btn.pack(side="right", padx=10)
        
        # Main Camera View
        self.view_frame = ctk.CTkFrame(self, fg_color="#0D1A30")
        self.view_frame.grid(row=1, column=0, padx=20, pady=10, sticky="nsew")
        
        self.cam_label = ctk.CTkLabel(self.view_frame, text="NEURAL LINK OFFLINE", font=ctk.CTkFont(size=16), text_color="#94A3B8")
        self.cam_label.place(relx=0.5, rely=0.5, anchor="center")
        
        # Indicators
        self.ind_frame = ctk.CTkFrame(self.view_frame, fg_color="transparent")
        self.ind_frame.place(relx=1.0, rely=0.0, anchor="ne", x=-20, y=20)
        
        self.l_eye_lbl = ctk.CTkLabel(self.ind_frame, text="L-EYE: OPEN", text_color="#10B981", font=ctk.CTkFont(size=11, weight="bold"))
        self.l_eye_lbl.pack(anchor="e")
        self.r_eye_lbl = ctk.CTkLabel(self.ind_frame, text="R-EYE: OPEN", text_color="#10B981", font=ctk.CTkFont(size=11, weight="bold"))
        self.r_eye_lbl.pack(anchor="e")
        
        # Action Logs
        self.log_frame = ctk.CTkFrame(self, fg_color="#0B1426", height=100)
        self.log_frame.grid(row=2, column=0, sticky="ew", padx=20, pady=20)
        self.log_text = ctk.CTkLabel(self.log_frame, text="Awaiting face detection...", font=ctk.CTkFont(family="Consolas", size=11), text_color="#A855F7")
        self.log_text.pack(side="left", padx=20)

    def log(self, text):
        self.log_text.configure(text=f"> {text}")

    def _dispatch_log(self, text):
        try:
            if self.winfo_exists():
                self.after(0, lambda: self.log(text))
        except: pass

    def recalibrate_center(self):
        if not self.is_camera_active:
            self.log("ERROR: Initialize Systems first.")
            return
        calibration_manager.set_center(self.last_face_pos[0], self.last_face_pos[1])
        self.log("NEUTRAL CENTER RESET. Tracking aligned.")

    def toggle_systems(self):
        if self.is_camera_active:
            self.stop_systems()
        else:
            self.start_systems()

    def start_systems(self):
        self.cap = cv2.VideoCapture(0)
        if not self.cap.isOpened():
            self.log("ERROR: Camera hardware not detected.")
            return
            
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        
        self.is_camera_active = True
        self.thread_running = True
        self.ctrl_btn.configure(text="TERMINAL LINK", border_color="#EF4444")
        self.status_lbl.configure(text="● ONLINE", text_color="#10B981")
        
        self.camera_thread = threading.Thread(target=self._capture_loop, daemon=True)
        self.camera_thread.start()
        self.update_loop()

    def stop_systems(self):
        self.thread_running = False
        self.is_camera_active = False
        if hasattr(self, 'cap') and self.cap:
            self.cap.release()
        self.ctrl_btn.configure(text="INITIALIZE SYSTEMS", border_color="#A855F7")
        self.status_lbl.configure(text="● STANDBY", text_color="#EF4444")
        self.cam_label.configure(image=None, text="NEURAL LINK OFFLINE")

    def _capture_loop(self):
        while self.thread_running:
            ret, frame = self.cap.read()
            if not ret: continue
            
            frame = cv2.flip(frame, 1)
            small_frame = cv2.resize(frame, (320, 240))
            data = self.face_proc.get_face_data(small_frame)
            
            if self.frame_queue.full():
                try: self.frame_queue.get_nowait()
                except: pass
            self.frame_queue.put((frame, data))

    def update_loop(self):
        if not self.is_camera_active: return
        
        try:
            frame, data = self.frame_queue.get_nowait()
            
            if data:
                self.last_face_pos = data["nose"]
                sx, sy = calibration_manager.map_to_screen(data["nose"][0], data["nose"][1], self.screen_w, self.screen_h)
                
                # Smooth Tracking
                alpha = 0.25
                smooth_x = int(self.last_x * (1-alpha) + sx * alpha)
                smooth_y = int(self.last_y * (1-alpha) + sy * alpha)
                self.last_x, self.last_y = smooth_x, smooth_y
                
                try:
                    ctypes.windll.user32.SetCursorPos(smooth_x, smooth_y)
                except: pass
                
                # Handle Wink Gestures
                self._process_gestures(data["left_ear"], data["right_ear"])

                # Feed UI feedback
                self._draw_hud_feedback(frame, data)

            # Convert to UI image
            img = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            img = PIL.Image.fromarray(img)
            ctk_img = ctk.CTkImage(img, size=(640, 480))
            self.cam_label.configure(image=ctk_img, text="")
            self.cam_label._image = ctk_img
            
        except queue.Empty:
            pass
            
        self.after(16, self.update_loop)

    def _process_gestures(self, left_ear, right_ear):
        now = time.time()
        
        # --- LEFT EYE (Left Click / Drag) ---
        if left_ear < self.ear_threshold:
            if self.l_wink_start == 0:
                self.l_wink_start = now
                self.l_eye_lbl.configure(text="L-EYE: CLOSED", text_color="#EF4444")
            
            if (now - self.l_wink_start) > 1.0 and not self.is_l_holding:
                pyautogui.mouseDown()
                self.is_l_holding = True
                self.log("PROTOCOL: DRAG MODE ENGAGED")
        else:
            if self.l_wink_start != 0:
                elapsed = now - self.l_wink_start
                if self.is_l_holding:
                    pyautogui.mouseUp()
                    self.is_l_holding = False
                    self.log("PROTOCOL: DRAG MODE RELEASED")
                elif elapsed > 1.0:
                    pyautogui.click()
                    self.log("PROTOCOL: LEFT CLICK TRIGGERED")
                
                self.l_wink_start = 0
                self.l_eye_lbl.configure(text="L-EYE: OPEN", text_color="#10B981")

        # --- RIGHT EYE (Right Click) ---
        if right_ear < self.ear_threshold:
            if self.r_wink_start == 0:
                self.r_wink_start = now
                self.r_eye_lbl.configure(text="R-EYE: CLOSED", text_color="#EF4444")
        else:
            if self.r_wink_start != 0:
                elapsed = now - self.r_wink_start
                if elapsed > 1.0:
                    pyautogui.rightClick()
                    self.log("PROTOCOL: RIGHT CLICK TRIGGERED")
                
                self.r_wink_start = 0
                self.r_eye_lbl.configure(text="R-EYE: OPEN", text_color="#10B981")

    def _draw_hud_feedback(self, frame, data):
        h, w, _ = frame.shape
        # Center Target (Nose)
        nx, ny = int(data["nose"][0]*w), int(data["nose"][1]*h)
        cv2.circle(frame, (nx, ny), 5, (0, 209, 255), -1)
        
        # Eyelid Visual Feedback
        for eye_key in ["l_lid", "r_lid"]:
            tx, ty, bx, by = data[eye_key]
            # Convert normalized to pixel
            pt, pb = (int(tx*w), int(ty*h)), (int(bx*w), int(by*h))
            
            # Change color if closed
            ear = data["left_ear"] if eye_key == "l_lid" else data["right_ear"]
            color = (0, 0, 255) if ear < self.ear_threshold else (0, 255, 0)
            
            # Draw individual dots on top and bottom lids
            cv2.circle(frame, pt, 3, color, -1)
            cv2.circle(frame, pb, 3, color, -1)
            # Connectivity line
            cv2.line(frame, pt, pb, color, 1)

    def destroy(self):
        self.stop_systems()
        self.face_proc.close()
        super().destroy()
