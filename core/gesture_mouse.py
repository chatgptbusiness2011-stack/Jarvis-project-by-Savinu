"""
Shared hand-gesture -> mouse-control helpers.

Used by both the full Camera HUD (ui/camera_hud.py) and the background-only
hand cursor control service (hand_cursor_control.py) so gesture detection and
click behavior never drift apart between the two.
"""
from __future__ import annotations

import ctypes
import time

import numpy as np

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_WHEEL = 0x0800

# Two pinch-clicks landing within this many seconds of each other count as a
# double click (double-click "file open" gesture).
DOUBLE_CLICK_WINDOW = 2.0

# Air typing only toggles after a toggle gesture is HELD for this many
# consecutive frames (~0.5s of camera frames), so a passing hand pose can't
# flip the keyboard on/off accidentally.
AIR_TOGGLE_HOLD_FRAMES = 12

# Gestures that toggle the air-typing keyboard when held.
AIR_TOGGLE_GESTURES = ("THREE_FINGERS_UP", "ROCK_SIGN")


def detect_gesture(hand_landmarks, is_clicking=False, is_right_clicking=False):
    """Classify a mediapipe hand-landmark list into a gesture string."""
    thumb_tip = hand_landmarks[4]
    thumb_ip = hand_landmarks[3]

    index_tip = hand_landmarks[8]
    index_mcp = hand_landmarks[5]

    middle_tip = hand_landmarks[12]
    middle_mcp = hand_landmarks[9]

    ring_tip = hand_landmarks[16]
    ring_mcp = hand_landmarks[13]

    pinky_tip = hand_landmarks[20]
    pinky_mcp = hand_landmarks[17]

    fingers_up = [
        thumb_tip.y < thumb_ip.y,
        index_tip.y < index_mcp.y,
        middle_tip.y < middle_mcp.y,
        ring_tip.y < ring_mcp.y,
        pinky_tip.y < pinky_mcp.y,
    ]

    d_index = np.sqrt((thumb_tip.x - index_tip.x) ** 2 + (thumb_tip.y - index_tip.y) ** 2)

    # Hysteresis: widen the pinch threshold while already clicking so a click
    # doesn't chatter open/closed at the boundary.
    threshold = 0.07 if (is_clicking or is_right_clicking) else 0.04

    if not any(fingers_up[1:]):
        return "GRAB"

    if d_index < threshold:
        return "INDEX_PINCH"

    d_pinky = np.sqrt((thumb_tip.x - pinky_tip.x) ** 2 + (thumb_tip.y - pinky_tip.y) ** 2)
    if d_pinky < threshold:
        return "PINKY_PINCH"

    if fingers_up[1] and fingers_up[2] and fingers_up[3] and not fingers_up[0] and not fingers_up[4]:
        return "THREE_FINGERS_UP"

    # Rock sign (index + pinky up, middle + ring down) — easier to hold than
    # three-fingers-up; also toggles air typing.
    if fingers_up[1] and fingers_up[4] and not fingers_up[2] and not fingers_up[3]:
        return "ROCK_SIGN"

    if fingers_up[1] and fingers_up[2] and not fingers_up[3] and not fingers_up[4]:
        return "SCROLL"

    if fingers_up[1] and not any(fingers_up[2:]) and not fingers_up[0]:
        return "POINT"

    if all(fingers_up[1:]):
        if fingers_up[0]:
            return "DROP"
        return "WAVE"

    return None


class ClickState:
    """Tracks left/right pinch-click state and fires a real OS double-click
    when two left-click releases land within DOUBLE_CLICK_WINDOW seconds of
    each other — regardless of Windows' own (much shorter) double-click
    timing, so a relaxed double-pinch always opens files/folders."""

    def __init__(self):
        self.is_clicking = False
        self.is_right_clicking = False
        self._last_left_release = 0.0

    def left_down(self):
        ctypes.windll.user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        self.is_clicking = True

    def left_up(self):
        u32 = ctypes.windll.user32
        u32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        self.is_clicking = False
        now = time.time()
        if self._last_left_release and (now - self._last_left_release) <= DOUBLE_CLICK_WINDOW:
            # Second pinch-release within the window: fire an extra rapid
            # down/up pair right after this one so the two click cycles land
            # close enough together that Windows always registers a
            # double-click, even if the user's two pinches were a second
            # or two apart.
            u32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            u32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
            self._last_left_release = 0.0
        else:
            self._last_left_release = now

    def right_down(self):
        ctypes.windll.user32.mouse_event(MOUSEEVENTF_RIGHTDOWN, 0, 0, 0, 0)
        self.is_right_clicking = True

    def right_up(self):
        ctypes.windll.user32.mouse_event(MOUSEEVENTF_RIGHTUP, 0, 0, 0, 0)
        self.is_right_clicking = False

    def release_all(self):
        """Release any held buttons WITHOUT arming the double-click window.
        Use when the hand is lost or a mode switch (e.g. air typing) starts,
        so an interrupted pinch can never turn a later pinch into an
        accidental double-click."""
        u32 = ctypes.windll.user32
        if self.is_clicking:
            u32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
            self.is_clicking = False
        if self.is_right_clicking:
            u32.mouse_event(MOUSEEVENTF_RIGHTUP, 0, 0, 0, 0)
            self.is_right_clicking = False
        self._last_left_release = 0.0
