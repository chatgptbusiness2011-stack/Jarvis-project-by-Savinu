"""
JARVIS Hand Cursor Control — background-only mode.

Runs hand-tracking mouse control (pinch to click, double-pinch to
double-click, pinky pinch to right click, two-finger scroll) plus the
floating air-typing keyboard, WITHOUT opening the JARVIS chat GUI.

Triggered by:
  - The "Hand Cursor Control Enabler" shortcut (install_hand_cursor_control_shortcut.bat)
  - Triple clap, via wake_launcher.py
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
import mediapipe as mp
import numpy as np
import PIL.Image
import pyautogui
from mediapipe.tasks import python
from mediapipe.tasks.python import vision

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

from ui.air_typing import AirTypingEngine
from core.gesture_mouse import (
    detect_gesture, ClickState, AIR_TOGGLE_HOLD_FRAMES, AIR_TOGGLE_GESTURES,
)

pyautogui.FAILSAFE = False
pyautogui.PAUSE = 0

LOG_DIR = os.path.join(PROJECT_DIR, "logs")
LOG_FILE = os.path.join(LOG_DIR, "hand_cursor_control.log")
LOCK_FILE = os.path.join(LOG_DIR, "hand_cursor_control.lock")
_lock_fp = None


def log(msg: str) -> None:
    """Log to file as well as stdout — this usually runs under pythonw.exe,
    where prints are invisible, so the file is the only diagnostic trail."""
    line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def acquire_singleton() -> bool:
    """Ensure only one instance runs (file lock)."""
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
    return os.path.join(base, "hand_landmarker.task")


class HandCursorControlService:
    """Hand tracking -> mouse control + air typing, with no visible chat GUI."""

    def __init__(self, root: ctk.CTk):
        self.root = root
        self.screen_w, self.screen_h = pyautogui.size()

        self.cap = None
        self.detector = None
        self.thread_running = False
        self.frame_queue: "queue.Queue" = queue.Queue(maxsize=1)

        self.click_state = ClickState()
        self.prev_cx = None
        self.prev_cy = None
        self.click_start_x = None
        self.click_start_y = None
        self.last_scroll_y = None

        self.air_typing = AirTypingEngine()
        self._air_typing_toggle_cooldown = 0
        self._three_finger_hold = 0
        self._air_overlay = None
        self._air_overlay_w = 900
        self._air_overlay_h = 300
        self._air_header_h = 30
        self._disable_btn = None

    def start(self) -> bool:
        log("Loading hand tracking model...")
        task_path = model_path()
        if not os.path.isfile(task_path):
            log("Downloading hand tracking model (first run only)...")
            url = "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
            urllib.request.urlretrieve(url, task_path)

        base_options = python.BaseOptions(model_asset_path=task_path)
        options = vision.HandLandmarkerOptions(
            base_options=base_options,
            num_hands=1,
            min_hand_detection_confidence=0.7,
            min_hand_presence_confidence=0.7,
            min_tracking_confidence=0.7,
        )
        self.detector = vision.HandLandmarker.create_from_options(options)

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
        log("Hand cursor control + air typing active in the background.")
        log("Pinch = left click, double-pinch within 2s = double click, pinky pinch = right click.")
        log("HOLD index+middle+ring fingers up (~1s) to toggle air typing.")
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
        """Fully stop the service and exit the process."""
        log("Hand cursor control disabled by user.")
        self.stop()
        try:
            self.root.destroy()
        except Exception:
            pass

    # ── on-screen disable button (bottom-right corner) ──────────────────
    def _show_disable_button(self):
        """Small always-on-top button in the bottom-right corner of the screen
        that shuts hand cursor control off with one (pinch-)click."""
        bw = ctk.CTkToplevel(self.root)
        bw.overrideredirect(True)
        bw.attributes("-topmost", True)
        bw.attributes("-alpha", 0.88)
        w, h = 190, 40
        bw.geometry(f"{w}x{h}+{self.screen_w - w - 16}+{self.screen_h - h - 70}")
        ctk.CTkButton(
            bw, text="✕ DISABLE HAND CONTROL",
            fg_color="#7F1D1D", hover_color="#B91C1C",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self.shutdown,
        ).pack(fill="both", expand=True, padx=3, pady=3)
        self._disable_btn = bw

    # ── air typing overlay (centered on screen) ─────────────────────────
    def _show_air_overlay(self):
        if self._air_overlay is not None:
            return
        try:
            ov = ctk.CTkToplevel(self.root)
            ov.title("Air Typing")
            ov.overrideredirect(True)
            ov.attributes("-topmost", True)
            ov.attributes("-alpha", 0.92)
            ov.configure(fg_color="#0A0F1E")

            w, h = self._air_overlay_w, self._air_overlay_h
            x = (self.screen_w - w) // 2
            y = (self.screen_h - (h + self._air_header_h)) // 2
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

            # The root window is withdrawn, so force this toplevel on screen.
            ov.deiconify()
            ov.lift()
            ov.update_idletasks()

            self._air_overlay = ov
            ov.after(100, self._set_overlay_no_activate)
            log("Air typing keyboard shown.")
        except Exception:
            log("ERROR showing air keyboard:\n" + traceback.format_exc())

    def _close_air_typing(self):
        """Close the air keyboard (close button / gesture / ESC all end here)."""
        if self.air_typing.active:
            self.air_typing.toggle()
        self._air_typing_toggle_cooldown = 45
        self._three_finger_hold = 0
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
                    hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
                )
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
            ctk_img = ctk.CTkImage(
                light_image=img, dark_image=img, size=(self._air_overlay_w, self._air_overlay_h)
            )
            ov._kb_label.configure(image=ctk_img, text="")
            ov._kb_label._image = ctk_img
        except Exception:
            pass

    # ── capture / processing loops ───────────────────────────────────────
    def _capture_loop(self):
        try:
            self._capture_loop_inner()
        except Exception:
            log("Camera capture loop crashed:\n" + traceback.format_exc())

    def _capture_loop_inner(self):
        while self.thread_running:
            if not self.cap or not self.cap.isOpened():
                break
            ret, frame = self.cap.read()
            if not ret:
                continue
            frame_mirrored = cv2.flip(frame, 1)
            rgb_frame = cv2.cvtColor(frame_mirrored, cv2.COLOR_BGR2RGB)
            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)
            detection_result = self.detector.detect(mp_image)
            if self.frame_queue.full():
                try:
                    self.frame_queue.get_nowait()
                except queue.Empty:
                    pass
            self.frame_queue.put((rgb_frame, detection_result))

    def _process_loop(self):
        if not self.thread_running:
            return
        try:
            _rgb_frame, detection_result = self.frame_queue.get_nowait()
            if len(detection_result.hand_landmarks) > 0:
                hand_landmarks = detection_result.hand_landmarks[0]
                gesture = detect_gesture(
                    hand_landmarks, self.click_state.is_clicking, self.click_state.is_right_clicking
                )
                index_tip = hand_landmarks[8]

                avg_x = sum(lm.x for lm in hand_landmarks) / len(hand_landmarks)
                avg_y = sum(lm.y for lm in hand_landmarks) / len(hand_landmarks)
                cx = int(np.interp(avg_x, [0.1, 0.9], [0, self.screen_w]))
                cy = int(np.interp(avg_y, [0.1, 0.9], [0, self.screen_h]))

                if self.prev_cx is None:
                    self.prev_cx, self.prev_cy = cx, cy
                else:
                    alpha = 0.4
                    self.prev_cx = self.prev_cx * (1 - alpha) + cx * alpha
                    self.prev_cy = self.prev_cy * (1 - alpha) + cy * alpha
                final_x, final_y = int(self.prev_cx), int(self.prev_cy)

                # Air typing toggle: HOLD three-fingers-up or the rock sign
                # (~0.5s). Works both to open AND to close the keyboard — this
                # branch runs every frame regardless of whether air typing is
                # currently active.
                if self._air_typing_toggle_cooldown > 0:
                    self._air_typing_toggle_cooldown -= 1
                if gesture in AIR_TOGGLE_GESTURES:
                    if self._air_typing_toggle_cooldown <= 0:
                        self._three_finger_hold += 1
                        if self._three_finger_hold >= AIR_TOGGLE_HOLD_FRAMES:
                            self._three_finger_hold = 0
                            self._air_typing_toggle_cooldown = 45
                            self.click_state.release_all()
                            self.air_typing.toggle()
                            log(f"Air typing toggled {'ON' if self.air_typing.active else 'OFF'} via {gesture}.")
                            if self.air_typing.active:
                                self._show_air_overlay()
                            else:
                                self._hide_air_overlay()
                else:
                    self._three_finger_hold = 0

                if self.air_typing.active:
                    is_pinching = gesture == "INDEX_PINCH"
                    overlay_img, _pressed = self.air_typing.process(
                        index_tip.x, index_tip.y, is_pinching,
                        ow=self._air_overlay_w, oh=self._air_overlay_h,
                    )
                    if not self.air_typing.active:
                        # Closed via the keyboard's ESC key
                        self._close_air_typing()
                    elif overlay_img is not None:
                        self._update_air_overlay(overlay_img)
                else:
                    # Stabilize cursor during click to prevent accidental micro-drags
                    if self.click_state.is_clicking and self.click_start_x is not None:
                        dx = final_x - self.click_start_x
                        dy = final_y - self.click_start_y
                        if (dx * dx) + (dy * dy) < 900:
                            final_x, final_y = self.click_start_x, self.click_start_y

                    try:
                        ctypes.windll.user32.SetCursorPos(final_x, final_y)
                    except Exception:
                        pass

                    if gesture == "INDEX_PINCH":
                        if not self.click_state.is_clicking:
                            self.click_state.left_down()
                            self.click_start_x, self.click_start_y = final_x, final_y
                    else:
                        if self.click_state.is_clicking:
                            self.click_state.left_up()
                            self.click_start_x = self.click_start_y = None

                    if gesture == "PINKY_PINCH":
                        if not self.click_state.is_right_clicking:
                            self.click_state.right_down()
                    else:
                        if self.click_state.is_right_clicking:
                            self.click_state.right_up()

                    if gesture == "SCROLL":
                        curr_y = index_tip.y
                        if self.last_scroll_y is not None:
                            diff = self.last_scroll_y - curr_y
                            if abs(diff) > 0.01:
                                scroll_amt = int(diff * 1500)
                                ctypes.windll.user32.mouse_event(0x0800, 0, 0, scroll_amt, 0)
                                self.last_scroll_y = curr_y
                        else:
                            self.last_scroll_y = curr_y
                    else:
                        self.last_scroll_y = None
            else:
                # Hand lost — release any held clicks without arming double-click.
                self.click_state.release_all()
                self.click_start_x = self.click_start_y = None
                self.last_scroll_y = None
                self._three_finger_hold = 0
        except queue.Empty:
            pass
        except Exception:
            # Never let one bad frame kill the whole control loop — log it and
            # keep going (under pythonw a raised exception here would silently
            # freeze cursor control forever).
            log("Frame processing error:\n" + traceback.format_exc())

        self.root.after(15, self._process_loop)


def main() -> None:
    if not acquire_singleton():
        return

    root = ctk.CTk()
    root.withdraw()  # never show any JARVIS window — background only

    service = HandCursorControlService(root)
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
