"""
Eye Control HUD — control the mouse with your eyes.

The gaze-driven counterpart of the hand-tracking Camera HUD (ui/camera_hud.py).
Your eyeballs move the cursor; intentional facial gestures do everything the
hand gestures do:

    GAZE (eyeballs)        -> move cursor (calibrated, adaptive-smoothed)
    LEFT WINK              -> left click        (double wink -> double click)
    LEFT EYE LONG-CLOSE    -> drag (hold), open eye to drop
    RIGHT WINK             -> right click
    MOUTH OPEN + look up/dn-> scroll
    BOTH EYES CLOSED (hold)-> toggle air typing keyboard
    BROWS RAISED (hold)    -> grab window under cursor / raise again to drop
    SMILE                  -> greet

All detection lives in core/eye_gestures.py so it stays in lock-step with the
background-only service (eye_cursor_control.py).
"""
from __future__ import annotations

import asyncio
import ctypes
import os
import queue
import sys
import threading
import time
import urllib.request
from ctypes import wintypes
from datetime import datetime

import customtkinter as ctk
import cv2
import numpy as np
import PIL.Image
import pyautogui

from ui.air_typing import AirTypingEngine
from core.gesture_mouse import ClickState
from core.eye_gestures import (
    EyeGestureDetector, GazeCalibrator, GazeSmoother,
    R_IRIS, L_IRIS,
)
from utils.gaze_processor import FaceControlProcessor

pyautogui.FAILSAFE = False
pyautogui.PAUSE = 0

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_WHEEL = 0x0800


def _get_model_dir():
    if getattr(sys, "frozen", False):
        return sys._MEIPASS
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ── tiny win32 window-grab helpers (self-contained, mirrors camera_hud) ──────
def get_window_under_cursor():
    point = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
    hwnd = ctypes.windll.user32.WindowFromPoint(point)
    if hwnd:
        return ctypes.windll.user32.GetAncestor(hwnd, 3)  # GA_ROOT
    return None


def get_window_rect(hwnd):
    rect = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom


def move_window(hwnd, x, y):
    ctypes.windll.user32.SetWindowPos(hwnd, 0, x, y, 0, 0, 0x0001 | 0x0004)


def show_window(hwnd, cmd):
    ctypes.windll.user32.ShowWindow(hwnd, cmd)


def _left_click():
    u32 = ctypes.windll.user32
    u32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    u32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def _double_click():
    _left_click()
    _left_click()


def _right_click():
    u32 = ctypes.windll.user32
    u32.mouse_event(MOUSEEVENTF_RIGHTDOWN, 0, 0, 0, 0)
    u32.mouse_event(MOUSEEVENTF_RIGHTUP, 0, 0, 0, 0)


class EyeControlHUD(ctk.CTkToplevel):
    def __init__(self, master, orchestrator):
        super().__init__(master)
        self.orchestrator = orchestrator
        self.title("J.A.R.V.I.S. OCULAR LINK (EYE CURSOR)")
        self.geometry("1180x760")
        self.configure(fg_color="#040914")

        self.screen_w, self.screen_h = pyautogui.size()

        # Camera / model state
        self.cap = None
        self.is_active = False
        self.model_loading = False
        self.model_ready = False
        self.face_proc = FaceControlProcessor()

        # Threads
        self.frame_queue: "queue.Queue" = queue.Queue(maxsize=1)
        self._ui_queue: "queue.Queue" = queue.Queue()
        self.thread_running = False

        # Gaze cursor pipeline
        self.detector = EyeGestureDetector()
        self.calibrator = GazeCalibrator(
            config_path=os.path.join(_get_model_dir(), "eye_calibration.json")
        )
        self.smoother = GazeSmoother()
        self.cursor_active = True

        # Calibration capture
        self._calibrating = False
        self._calib_samples: list = []
        self._calib_end = 0.0

        # Air typing
        self.air_typing = AirTypingEngine()
        self._air_overlay = None
        self._air_overlay_w = 1000
        self._air_overlay_h = 340
        self._air_header_h = 30

        # Window grab
        self.click_state = ClickState()
        self.grabbed_window_hwnd = None
        self.grab_offset_x = 0
        self.grab_offset_y = 0
        self.has_greeted = False

        self._setup_ui()
        self.after(200, self._initialize_ai_model)
        self._poll_ui_callbacks()

    # ── thread-safe UI marshalling ──────────────────────────────────────
    def _poll_ui_callbacks(self):
        try:
            while True:
                self._ui_queue.get_nowait()()
        except queue.Empty:
            pass
        except Exception:
            pass
        try:
            if self.winfo_exists():
                self.after(50, self._poll_ui_callbacks)
        except Exception:
            pass

    def _schedule_ui(self, cb):
        self._ui_queue.put(cb)

    def _dispatch_log(self, text):
        self._schedule_ui(lambda t=text: self.log(t))

    # ── UI ──────────────────────────────────────────────────────────────
    def _setup_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)

        ctrl = ctk.CTkFrame(self, fg_color="transparent")
        ctrl.grid(row=0, column=0, sticky="nw", padx=20, pady=20)

        self.status_lbl = ctk.CTkLabel(
            ctrl, text="STATUS\nSTANDBY",
            font=ctk.CTkFont(size=14, weight="bold"), text_color="#EF4444")
        self.status_lbl.pack(side="left", padx=10)

        self.init_btn = ctk.CTkButton(
            ctrl, text="INITIALIZE", border_color="#00D1FF", border_width=1,
            fg_color="transparent", hover_color="#1E293B", command=self.toggle)
        self.init_btn.pack(side="left", padx=10)

        self.calib_btn = ctk.CTkButton(
            ctrl, text="CALIBRATE GAZE", border_color="#A855F7", border_width=1,
            fg_color="transparent", hover_color="#1E293B", command=self.start_calibration)
        self.calib_btn.pack(side="left", padx=10)

        self.cam_frame = ctk.CTkFrame(self, fg_color="#0D1A30", width=680, height=510)
        self.cam_frame.grid(row=1, column=0, padx=20, pady=5, sticky="nsew")
        self.cam_frame.pack_propagate(False)
        self.cam_label = ctk.CTkLabel(
            self.cam_frame, text="OCULAR LINK OFFLINE\nPRESS INITIALIZE TO BEGIN",
            font=ctk.CTkFont(size=16), text_color="#00D1FF")
        self.cam_label.place(relx=0.5, rely=0.5, anchor="center")

        proto = ctk.CTkFrame(self, fg_color="transparent")
        proto.grid(row=2, column=0, sticky="sw", padx=20, pady=16)
        ctk.CTkLabel(proto, text="OCULAR PROTOCOLS", font=ctk.CTkFont(size=12, weight="bold"),
                     text_color="#00BAFF").pack(anchor="w")
        proto_txt = (
            "👁 GAZE: MOVE CURSOR          😉 LEFT WINK: LEFT CLICK\n"
            "😉😉 DOUBLE WINK: DBL CLICK     😑 LEFT EYE HOLD: DRAG\n"
            "😉 RIGHT WINK: RIGHT CLICK     👄 MOUTH OPEN + LOOK: SCROLL\n"
            "😌 BOTH EYES SHUT: AIR TYPE    🤨 BROWS UP: GRAB / DROP WINDOW\n"
            "😀 SMILE: GREET MASTER"
        )
        ctk.CTkLabel(proto, text=proto_txt, justify="left",
                     font=ctk.CTkFont(size=11), text_color="#94A3B8").pack(anchor="w")

        # Right: status indicators + log
        right = ctk.CTkFrame(self, fg_color="#0D1A30")
        right.grid(row=0, column=1, rowspan=3, sticky="nsew", padx=20, pady=20)
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(2, weight=1)

        ind = ctk.CTkFrame(right, fg_color="transparent")
        ind.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 0))
        self.l_eye_lbl = ctk.CTkLabel(ind, text="L-EYE: OPEN", text_color="#10B981",
                                      font=ctk.CTkFont(size=12, weight="bold"))
        self.l_eye_lbl.pack(side="left", padx=8)
        self.r_eye_lbl = ctk.CTkLabel(ind, text="R-EYE: OPEN", text_color="#10B981",
                                      font=ctk.CTkFont(size=12, weight="bold"))
        self.r_eye_lbl.pack(side="left", padx=8)
        self.mode_lbl = ctk.CTkLabel(ind, text="MODE: GAZE", text_color="#00D1FF",
                                     font=ctk.CTkFont(size=12, weight="bold"))
        self.mode_lbl.pack(side="left", padx=8)

        ctk.CTkLabel(right, text="SYSTEM LOG", text_color="#00D1FF",
                     font=ctk.CTkFont(size=12, weight="bold")).grid(
            row=1, column=0, sticky="w", padx=10, pady=(10, 0))
        self.log_txt = ctk.CTkTextbox(right, fg_color="#040914", text_color="#33FF33",
                                      font=ctk.CTkFont(family="Consolas", size=12))
        self.log_txt.grid(row=2, column=0, sticky="nsew", padx=10, pady=10)

        self.log("J.A.R.V.I.S. OCULAR KERNEL v1.0")
        self.log("Eye cursor module initialized.")

    def log(self, text):
        ts = datetime.now().strftime("%H:%M:%S")
        try:
            self.log_txt.insert("end", f"[{ts}] {text}\n")
            self.log_txt.see("end")
        except Exception:
            pass

    # ── model load ──────────────────────────────────────────────────────
    def _initialize_ai_model(self):
        if self.model_loading or self.model_ready:
            return
        self.model_loading = True
        self.init_btn.configure(text="LOADING MODEL...", state="disabled")

        def _load():
            try:
                model_dir = _get_model_dir()
                task_path = os.path.join(model_dir, "face_landmarker.task")
                if not os.path.isfile(task_path):
                    self._dispatch_log("Downloading Neural Face Landmarker...")
                    url = ("https://storage.googleapis.com/mediapipe-models/"
                           "face_landmarker/face_landmarker/float16/1/face_landmarker.task")
                    urllib.request.urlretrieve(url, task_path)
                    self._dispatch_log("Neural kernels localized.")

                if self.face_proc.initialize(task_path, blendshapes=True):
                    self.model_ready = True
                    self._dispatch_log("Ocular link established. Systems ready.")
                    self._schedule_ui(lambda: self.init_btn.configure(text="INITIALIZE", state="normal"))
                else:
                    self._dispatch_log("CRITICAL: Failed to initialize Ocular Mapping.")
                    self._schedule_ui(lambda: self.init_btn.configure(text="RETRY MODEL LOAD", state="normal"))
            except Exception as e:
                self._dispatch_log(f"OCULAR ERROR: {e}")
                self._schedule_ui(lambda: self.init_btn.configure(text="RETRY MODEL LOAD", state="normal"))
            finally:
                self.model_loading = False

        threading.Thread(target=_load, daemon=True).start()

    # ── start / stop ────────────────────────────────────────────────────
    def toggle(self):
        if self.model_loading:
            self.log("Model still loading. Please wait...")
            return
        if not self.model_ready:
            self.log("Model not loaded. Retrying...")
            self._initialize_ai_model()
            return
        if self.is_active:
            self.stop()
        else:
            self.start()

    def start(self):
        self.cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        if not self.cap.isOpened():
            self.cap = cv2.VideoCapture(0)
        if not self.cap.isOpened():
            self.log("CRITICAL ERROR: camera hardware unavailable.")
            return

        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        self.is_active = True
        self.thread_running = True
        self.smoother.reset()
        self.detector.reset()
        self.status_lbl.configure(text="STATUS\nONLINE", text_color="#10B981")
        self.init_btn.configure(text="TERMINATE")
        self.log("Camera array online. Optical sensors receiving data.")
        if not self.calibrator.is_calibrated:
            self.log("TIP: press CALIBRATE GAZE for precise cursor mapping.")

        threading.Thread(target=self._capture_loop, daemon=True).start()
        self.update_ui()

    def stop(self):
        self.thread_running = False
        self.is_active = False
        self.click_state.release_all()
        self.detector.reset()
        if self.cap:
            self.cap.release()
            self.cap = None
        self.status_lbl.configure(text="STATUS\nSTANDBY", text_color="#EF4444")
        self.init_btn.configure(text="INITIALIZE")
        try:
            self.cam_label.configure(image=None, text="OCULAR LINK OFFLINE")
        except Exception:
            pass
        self.air_typing.active = False
        self._hide_air_overlay()
        if self.grabbed_window_hwnd:
            show_window(self.grabbed_window_hwnd, 5)
            self.grabbed_window_hwnd = None
        self.log("Camera array disconnected.")

    # ── calibration ─────────────────────────────────────────────────────
    def start_calibration(self):
        if not self.is_active:
            self.log("ERROR: Initialize systems first.")
            return
        self._calibrating = True
        self._calib_samples = []
        self._calib_end = time.time() + 6.0
        self.calib_btn.configure(text="CALIBRATING...", state="disabled")
        self.log("CALIBRATION: slowly trace ALL FOUR screen corners with your")
        self.log("eyes for ~6 seconds — keep your head still.")

    def _finish_calibration(self):
        self._calibrating = False
        self.calib_btn.configure(text="CALIBRATE GAZE", state="normal")
        if len(self._calib_samples) > 20:
            self.calibrator.set_range(self._calib_samples)
            self.smoother.reset()
            self.log("CALIBRATION COMPLETE. Gaze mapping aligned.")
        else:
            self.log("CALIBRATION FAILED: face not tracked long enough. Retry.")
        self._calib_samples = []

    # ── capture loop ────────────────────────────────────────────────────
    def _capture_loop(self):
        try:
            while self.thread_running:
                if not self.cap or not self.cap.isOpened():
                    break
                ret, frame = self.cap.read()
                if not ret:
                    continue
                frame = cv2.flip(frame, 1)  # mirror so gaze matches screen
                small = cv2.resize(frame, (480, 360))
                data = self.face_proc.get_eye_control_data(small)
                if self.frame_queue.full():
                    try:
                        self.frame_queue.get_nowait()
                    except queue.Empty:
                        pass
                self.frame_queue.put((frame, data))
        except Exception as e:
            self._dispatch_log(f"Capture loop error: {e}")

    # ── main UI / control loop ──────────────────────────────────────────
    def update_ui(self):
        try:
            if not self.winfo_exists() or not self.is_active:
                return
        except Exception:
            return

        try:
            frame, data = self.frame_queue.get_nowait()

            if data is not None:
                landmarks = data["landmarks"]
                blendshapes = data["blendshapes"]
                st = self.detector.update(landmarks, blendshapes)

                # Calibration capture: collect raw gaze while user traces edges.
                if self._calibrating:
                    if st.gaze is not None:
                        self._calib_samples.append(st.gaze)
                    if time.time() >= self._calib_end:
                        self._finish_calibration()

                self._update_indicators(st)
                self._apply_gaze_and_gestures(st, frame)
                self._draw_overlay(frame, landmarks, st)
            else:
                # Face lost — release any held state safely.
                self.click_state.release_all()
                self.detector.reset()
                self.l_eye_lbl.configure(text="L-EYE: --", text_color="#64748B")
                self.r_eye_lbl.configure(text="R-EYE: --", text_color="#64748B")

            img = PIL.Image.fromarray(frame)
            ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=(680, 510))
            self.cam_label.configure(image=ctk_img, text="")
            self.cam_label._image = ctk_img
        except queue.Empty:
            pass
        except Exception as e:
            self._dispatch_log(f"Frame error: {e}")

        self.after(15, self.update_ui)

    def _update_indicators(self, st):
        self.l_eye_lbl.configure(
            text=f"L-EYE: {'CLOSED' if st.l_closed else 'OPEN'}",
            text_color="#EF4444" if st.l_closed else "#10B981")
        self.r_eye_lbl.configure(
            text=f"R-EYE: {'CLOSED' if st.r_closed else 'OPEN'}",
            text_color="#EF4444" if st.r_closed else "#10B981")
        mode = "AIR TYPE" if self.air_typing.active else st.label
        self.mode_lbl.configure(text=f"MODE: {mode}")

    def _apply_gaze_and_gestures(self, st, frame):
        # ── AIR TYPING mode: gaze drives the keyboard, wink presses keys ──
        if self.air_typing.active:
            # A left-wink (LEFT_CLICK event) or a double wink presses the key.
            press = ("LEFT_CLICK" in st.events) or ("DOUBLE_CLICK" in st.events)
            if "TOGGLE_AIR" in st.events:
                self._toggle_air_typing()
                return
            if st.gaze is not None:
                nx, ny = self.calibrator.map_to_screen(
                    st.gaze[0], st.gaze[1], self.screen_w, self.screen_h)
                gx = 0.05 + (nx / self.screen_w) * 0.9
                gy = 0.35 + (ny / self.screen_h) * 0.6
                overlay_img, pressed = self.air_typing.process(
                    gx, gy, press, ow=self._air_overlay_w, oh=self._air_overlay_h)
                if pressed:
                    self.log(f">> Air Typed: {pressed}")
                if not self.air_typing.active:
                    self._close_air_typing()
                elif overlay_img is not None:
                    self._update_air_overlay(overlay_img)
            return

        # ── GAZE CURSOR ──
        if self.cursor_active and st.gaze is not None and not self._calibrating:
            sx, sy = self.calibrator.map_to_screen(
                st.gaze[0], st.gaze[1], self.screen_w, self.screen_h)
            fx, fy = self.smoother.update(sx, sy)
            try:
                ctypes.windll.user32.SetCursorPos(int(fx), int(fy))
            except Exception:
                pass

        # ── SCROLL ──
        if st.scroll_dy:
            ctypes.windll.user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, int(st.scroll_dy), 0)

        # ── discrete gesture events ──
        for ev in st.events:
            self._handle_event(ev)

    def _handle_event(self, ev):
        if ev == "LEFT_CLICK":
            self.click_state.release_all()
            _left_click()
            self.log(">> LEFT CLICK")
        elif ev == "DOUBLE_CLICK":
            self.click_state.release_all()
            _double_click()
            self.log(">> DOUBLE CLICK")
        elif ev == "RIGHT_CLICK":
            _right_click()
            self.log(">> RIGHT CLICK")
        elif ev == "DRAG_START":
            self.click_state.left_down()
            self.log(">> DRAG ENGAGED")
        elif ev == "DRAG_END":
            if self.click_state.is_clicking:
                self.click_state.left_up()
            self.log(">> DRAG RELEASED")
        elif ev == "TOGGLE_AIR":
            self._toggle_air_typing()
        elif ev == "TOGGLE_GRAB":
            self._toggle_window_grab()
        elif ev == "GREET":
            self._greet()

    # ── window grab / drop ──────────────────────────────────────────────
    def _toggle_window_grab(self):
        if self.grabbed_window_hwnd is None:
            hwnd = get_window_under_cursor()
            if hwnd:
                buf = ctypes.create_unicode_buffer(512)
                ctypes.windll.user32.GetWindowTextW(hwnd, buf, 512)
                title = buf.value
                if title and "HUD" not in title and "HUB" not in title:
                    self.grabbed_window_hwnd = hwnd
                    left, top, _r, _b = get_window_rect(hwnd)
                    pt = wintypes.POINT()
                    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
                    self.grab_offset_x = pt.x - left
                    self.grab_offset_y = pt.y - top
                    self.log(f">> WINDOW GRABBED [{title}] — gaze to move, brows to drop")
        else:
            pt = wintypes.POINT()
            ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
            move_window(self.grabbed_window_hwnd,
                        pt.x - self.grab_offset_x, pt.y - self.grab_offset_y)
            self.log(">> WINDOW DROPPED")
            self.grabbed_window_hwnd = None

    def _move_grabbed_window(self):
        if self.grabbed_window_hwnd:
            pt = wintypes.POINT()
            ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
            move_window(self.grabbed_window_hwnd,
                        pt.x - self.grab_offset_x, pt.y - self.grab_offset_y)

    def _greet(self):
        if self.has_greeted:
            return
        self.has_greeted = True
        self.log(">> Greeting protocol triggered.")
        try:
            loop = asyncio.get_event_loop()
            loop.create_task(self.orchestrator.voice.speak(
                "Hello Sir, ocular systems are online, and I am ready."))
        except Exception:
            pass

    # ── air typing overlay ──────────────────────────────────────────────
    def _toggle_air_typing(self):
        self.click_state.release_all()
        msg = self.air_typing.toggle()
        self.log(f">> Protocol: {msg}")
        if self.air_typing.active:
            self._show_air_overlay()
        else:
            self._hide_air_overlay()

    def _show_air_overlay(self):
        if self._air_overlay is not None:
            return
        ov = ctk.CTkToplevel(self)
        ov.title("Air Typing")
        ov.overrideredirect(True)
        ov.attributes("-topmost", True)
        ov.attributes("-alpha", 0.93)
        ov.configure(fg_color="#0A0F1E")
        w, h = self._air_overlay_w, self._air_overlay_h
        x = (self.screen_w - w) // 2
        y = (self.screen_h - (h + self._air_header_h)) // 2
        ov.geometry(f"{w}x{h + self._air_header_h}+{x}+{y}")

        header = ctk.CTkFrame(ov, fg_color="#0A0F1E", height=self._air_header_h)
        header.pack(fill="x")
        ctk.CTkLabel(header, text="AIR TYPING — GAZE TO AIM, LEFT-WINK TO PRESS",
                     text_color="#00D1FF", font=ctk.CTkFont(size=11, weight="bold")).pack(side="left", padx=10)
        ctk.CTkButton(header, text="✕ CLOSE", width=76, height=22,
                      fg_color="#7F1D1D", hover_color="#B91C1C",
                      font=ctk.CTkFont(size=11, weight="bold"),
                      command=self._close_air_typing).pack(side="right", padx=6, pady=3)
        ov._kb_label = ctk.CTkLabel(ov, text="", fg_color="transparent")
        ov._kb_label.pack(fill="both", expand=True)
        self._air_overlay = ov
        ov.after(100, self._set_overlay_no_activate)

    def _set_overlay_no_activate(self):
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
                    hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
        except Exception:
            pass

    def _hide_air_overlay(self):
        if self._air_overlay is not None:
            try:
                self._air_overlay.destroy()
            except Exception:
                pass
            self._air_overlay = None

    def _close_air_typing(self):
        if self.air_typing.active:
            self.air_typing.toggle()
        self._hide_air_overlay()
        self.log(">> Protocol: AIR TYPING MODE DEACTIVATED")

    def _update_air_overlay(self, rgb_array):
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

    # ── camera overlay drawing ──────────────────────────────────────────
    def _draw_overlay(self, frame, landmarks, st):
        h, w = frame.shape[:2]
        # Iris markers
        for idx, col in ((R_IRIS, (0, 209, 255)), (L_IRIS, (0, 209, 255))):
            p = landmarks[idx]
            cv2.circle(frame, (int(p.x * w), int(p.y * h)), 4, col, -1)

        # Gaze target reticle projected onto the camera frame
        if st.gaze is not None:
            gx = int(min(1.0, max(0.0, st.gaze[0])) * w)
            gy = int(min(1.0, max(0.0, st.gaze[1])) * h)
            cv2.circle(frame, (gx, gy), 10, (0, 255, 180), 1)
            cv2.line(frame, (gx - 14, gy), (gx + 14, gy), (0, 255, 180), 1)
            cv2.line(frame, (gx, gy - 14), (gx, gy + 14), (0, 255, 180), 1)

        # Move a grabbed window along with the gaze cursor
        self._move_grabbed_window()

        # Banner
        banner = st.label
        if self.air_typing.active:
            banner = "AIR TYPING"
        elif self._calibrating:
            banner = "CALIBRATING — TRACE THE CORNERS"
        cv2.putText(frame, banner, (12, 28), cv2.FONT_HERSHEY_SIMPLEX,
                    0.7, (0, 255, 200), 2, cv2.LINE_AA)

    # ── orchestrator hook stubs (parity with camera_hud) ────────────────
    def show_welcome(self): pass
    def show_user_message(self, text): pass
    def show_jarvis_response(self, text): self._dispatch_log(f"JARVIS: {text}")
    def show_status(self, text): pass
    def show_skill_execution(self, name, args): self._dispatch_log(f"SKILL: {name}")
    def add_thinking_step(self, text, is_delta=False): pass
    def _remove_thinking(self): pass
    def display_screenshots(self, screenshots): pass

    def destroy(self):
        try:
            self.stop()
        except Exception:
            pass
        try:
            self.face_proc.close()
        except Exception:
            pass
        try:
            super().destroy()
        except Exception:
            pass
