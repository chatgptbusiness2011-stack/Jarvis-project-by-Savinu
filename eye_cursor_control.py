"""
JARVIS Eye Cursor Control — background-only mode.

Runs gaze-driven mouse control (eyeballs move the cursor; wink to click,
double-wink to double-click, right-wink to right-click, left-eye long-close to
drag, mouth-open + look up/down to scroll, both-eyes-shut to toggle air typing,
brows-up to grab/drop windows, smile to greet) WITHOUT opening the JARVIS chat
GUI.

This is the eye-control counterpart of hand_cursor_control.py and shares its
detection with the full Eye Control HUD via core/eye_gestures.py.

Calibration is read from eye_calibration.json (produced by the Eye Control HUD's
CALIBRATE GAZE flow). Without it the cursor still works on a sensible default
range — run the HUD calibration once for precise mapping.
"""
from __future__ import annotations

import ctypes
import msvcrt
import os
import queue
import sys
import threading
import traceback
import urllib.request
from datetime import datetime

import cv2
import customtkinter as ctk
import numpy as np
import PIL.Image

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

from ui.air_typing import AirTypingEngine
from core.gesture_mouse import ClickState
from core.eye_gestures import EyeGestureDetector, GazeCalibrator, GazeSmoother
from utils.gaze_processor import FaceControlProcessor

MOUSEEVENTF_WHEEL = 0x0800

LOG_DIR = os.path.join(PROJECT_DIR, "logs")
LOG_FILE = os.path.join(LOG_DIR, "eye_cursor_control.log")
LOCK_FILE = os.path.join(LOG_DIR, "eye_cursor_control.lock")
_lock_fp = None


def log(msg: str) -> None:
    line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def acquire_singleton() -> bool:
    global _lock_fp
    os.makedirs(LOG_DIR, exist_ok=True)
    _lock_fp = open(LOCK_FILE, "a+b")
    try:
        _lock_fp.seek(0)
        msvcrt.locking(_lock_fp.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        log("Already running — not starting a second copy.")
        return False
    return True


def model_path() -> str:
    base = sys._MEIPASS if getattr(sys, "frozen", False) else PROJECT_DIR
    return os.path.join(base, "face_landmarker.task")


def _left_click():
    u = ctypes.windll.user32
    u.mouse_event(0x0002, 0, 0, 0, 0)
    u.mouse_event(0x0004, 0, 0, 0, 0)


def _right_click():
    u = ctypes.windll.user32
    u.mouse_event(0x0008, 0, 0, 0, 0)
    u.mouse_event(0x0010, 0, 0, 0, 0)


class EyeCursorControlService:
    """Gaze tracking -> mouse control + air typing, with no visible chat GUI."""

    def __init__(self, root: ctk.CTk):
        self.root = root
        self.screen_w = ctypes.windll.user32.GetSystemMetrics(0)
        self.screen_h = ctypes.windll.user32.GetSystemMetrics(1)

        self.cap = None
        self.face_proc = FaceControlProcessor()
        self.thread_running = False
        self.frame_queue: "queue.Queue" = queue.Queue(maxsize=1)

        self.detector = EyeGestureDetector()
        self.calibrator = GazeCalibrator(
            config_path=os.path.join(PROJECT_DIR, "eye_calibration.json"))
        self.smoother = GazeSmoother()
        self.click_state = ClickState()

        self.air_typing = AirTypingEngine()
        self._air_overlay = None
        self._air_overlay_w = 1000
        self._air_overlay_h = 340
        self._air_header_h = 30
        self._disable_btn = None
        self.has_greeted = False

    def start(self) -> bool:
        log("Loading face tracking model...")
        task_path = model_path()
        if not os.path.isfile(task_path):
            log("Downloading face tracking model (first run only)...")
            url = ("https://storage.googleapis.com/mediapipe-models/"
                   "face_landmarker/face_landmarker/float16/1/face_landmarker.task")
            urllib.request.urlretrieve(url, task_path)

        if not self.face_proc.initialize(task_path, blendshapes=True):
            log("ERROR: failed to initialize face landmarker.")
            return False

        self.cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        if not self.cap.isOpened():
            self.cap = cv2.VideoCapture(0)
        if not self.cap.isOpened():
            log("ERROR: no camera available.")
            return False

        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        self.thread_running = True
        threading.Thread(target=self._capture_loop, daemon=True).start()
        self.root.after(15, self._process_loop)
        self._show_disable_button()
        log("Eye cursor control + air typing active in the background.")
        log("Wink = click, double-wink = double click, right-wink = right click.")
        log("Both eyes shut (~0.6s) toggles air typing. Brows-up grabs windows.")
        if not self.calibrator.is_calibrated:
            log("NOTE: no calibration found — run 'CALIBRATE GAZE' in the Eye HUD for precision.")
        return True

    def stop(self) -> None:
        self.thread_running = False
        self.click_state.release_all()
        if self.cap:
            self.cap.release()
            self.cap = None
        self._hide_air_overlay()
        if self._disable_btn is not None:
            try:
                self._disable_btn.destroy()
            except Exception:
                pass
            self._disable_btn = None

    def shutdown(self) -> None:
        log("Eye cursor control disabled by user.")
        self.stop()
        try:
            self.root.destroy()
        except Exception:
            pass

    # ── disable button ──────────────────────────────────────────────────
    def _show_disable_button(self):
        bw = ctk.CTkToplevel(self.root)
        bw.overrideredirect(True)
        bw.attributes("-topmost", True)
        bw.attributes("-alpha", 0.88)
        w, h = 190, 40
        bw.geometry(f"{w}x{h}+{self.screen_w - w - 16}+{self.screen_h - h - 70}")
        ctk.CTkButton(
            bw, text="✕ DISABLE EYE CONTROL",
            fg_color="#7F1D1D", hover_color="#B91C1C",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self.shutdown,
        ).pack(fill="both", expand=True, padx=3, pady=3)
        self._disable_btn = bw

    # ── air typing overlay ──────────────────────────────────────────────
    def _show_air_overlay(self):
        if self._air_overlay is not None:
            return
        try:
            ov = ctk.CTkToplevel(self.root)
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
            ov.deiconify()
            ov.lift()
            ov.update_idletasks()
            self._air_overlay = ov
            ov.after(100, self._set_overlay_no_activate)
            log("Air typing keyboard shown.")
        except Exception:
            log("ERROR showing air keyboard:\n" + traceback.format_exc())

    def _close_air_typing(self):
        if self.air_typing.active:
            self.air_typing.toggle()
        self._hide_air_overlay()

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

    def _toggle_air_typing(self):
        self.click_state.release_all()
        self.air_typing.toggle()
        log(f"Air typing toggled {'ON' if self.air_typing.active else 'OFF'}.")
        if self.air_typing.active:
            self._show_air_overlay()
        else:
            self._hide_air_overlay()

    # ── capture / process loops ─────────────────────────────────────────
    def _capture_loop(self):
        try:
            while self.thread_running:
                if not self.cap or not self.cap.isOpened():
                    break
                ret, frame = self.cap.read()
                if not ret:
                    continue
                frame = cv2.flip(frame, 1)
                small = cv2.resize(frame, (480, 360))
                data = self.face_proc.get_eye_control_data(small)
                if self.frame_queue.full():
                    try:
                        self.frame_queue.get_nowait()
                    except queue.Empty:
                        pass
                self.frame_queue.put(data)
        except Exception:
            log("Capture loop crashed:\n" + traceback.format_exc())

    def _process_loop(self):
        if not self.thread_running:
            return
        try:
            data = self.frame_queue.get_nowait()
            if data is not None:
                st = self.detector.update(data["landmarks"], data["blendshapes"])

                if self.air_typing.active:
                    press = ("LEFT_CLICK" in st.events) or ("DOUBLE_CLICK" in st.events)
                    if "TOGGLE_AIR" in st.events:
                        self._toggle_air_typing()
                    elif st.gaze is not None:
                        nx, ny = self.calibrator.map_to_screen(
                            st.gaze[0], st.gaze[1], self.screen_w, self.screen_h)
                        gx = 0.05 + (nx / self.screen_w) * 0.9
                        gy = 0.35 + (ny / self.screen_h) * 0.6
                        overlay_img, _pressed = self.air_typing.process(
                            gx, gy, press, ow=self._air_overlay_w, oh=self._air_overlay_h)
                        if not self.air_typing.active:
                            self._close_air_typing()
                        elif overlay_img is not None:
                            self._update_air_overlay(overlay_img)
                else:
                    if st.gaze is not None:
                        sx, sy = self.calibrator.map_to_screen(
                            st.gaze[0], st.gaze[1], self.screen_w, self.screen_h)
                        fx, fy = self.smoother.update(sx, sy)
                        try:
                            ctypes.windll.user32.SetCursorPos(int(fx), int(fy))
                        except Exception:
                            pass
                    if st.scroll_dy:
                        ctypes.windll.user32.mouse_event(
                            MOUSEEVENTF_WHEEL, 0, 0, int(st.scroll_dy), 0)
                    for ev in st.events:
                        self._handle_event(ev)
            else:
                self.click_state.release_all()
                self.detector.reset()
        except queue.Empty:
            pass
        except Exception:
            log("Frame processing error:\n" + traceback.format_exc())

        self.root.after(15, self._process_loop)

    def _handle_event(self, ev):
        if ev == "LEFT_CLICK":
            self.click_state.release_all()
            _left_click()
        elif ev == "DOUBLE_CLICK":
            self.click_state.release_all()
            _left_click()
            _left_click()
        elif ev == "RIGHT_CLICK":
            _right_click()
        elif ev == "DRAG_START":
            self.click_state.left_down()
        elif ev == "DRAG_END":
            if self.click_state.is_clicking:
                self.click_state.left_up()
        elif ev == "TOGGLE_AIR":
            self._toggle_air_typing()
        # TOGGLE_GRAB and GREET need HUD/orchestrator context; ignored in the
        # lean background service.


def main() -> None:
    if not acquire_singleton():
        return

    root = ctk.CTk()
    root.withdraw()  # background only — never show a JARVIS window

    service = EyeCursorControlService(root)
    if not service.start():
        root.destroy()
        return

    root.protocol("WM_DELETE_WINDOW", service.shutdown)
    try:
        root.mainloop()
    except KeyboardInterrupt:
        service.shutdown()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log("FATAL:\n" + traceback.format_exc())
        raise
