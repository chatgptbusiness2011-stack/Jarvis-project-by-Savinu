"""
Shared eye/face-gesture -> mouse-control helpers.

This is the eye-control counterpart of core/gesture_mouse.py. It turns a stream
of MediaPipe FaceLandmarker results (iris landmarks + 52 ARKit blendshapes) into

  * a calibrated, smoothed GAZE cursor position (control the pointer with your
    eyeballs), and
  * a robust vocabulary of intentional facial GESTURES that mirror every hand
    gesture the hand-tracking cursor supports.

Used by both the full Eye Control HUD (ui/eye_control_hud.py) and the
background-only eye cursor service (eye_cursor_control.py) so detection and
click behaviour never drift apart between the two — exactly like gesture_mouse
does for the hand pipeline.

Hand gesture  ->  Eye/face gesture (each uses a DISTINCT signal + hold/cooldown
so intentional gestures never collide with each other or with natural blinks):

    hand cursor (palm)      ->  GAZE (iris), calibrated + adaptive-smoothed
    index pinch (L click)   ->  LEFT WINK  (left eye only, brief)
    double index pinch      ->  DOUBLE LEFT WINK (two winks within a window)
    index pinch held (drag) ->  LEFT EYE LONG-CLOSE  (mouse down while held)
    pinky pinch (R click)   ->  RIGHT WINK (right eye only, brief)
    two-finger scroll       ->  MOUTH OPEN = scroll mode; gaze up/down scrolls
    3-fingers / rock (typing)->  BOTH EYES CLOSED HOLD (toggle air typing)
    fist grab / palm drop    ->  BROWS RAISED HOLD (toggle grab/drop window)
    wave (greet)            ->  SMILE

Discrete gestures are emitted as event strings from EyeGestureDetector.update();
the HUD/service maps those to real OS actions (reusing ClickState from
gesture_mouse for the actual button plumbing + relaxed double-click).
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field

import numpy as np

# ── MediaPipe FaceMesh landmark indices (478-point model, iris refined) ──────
# NOTE: "left"/"right" here mean the person's own left/right eye. Frames are
# horizontally mirrored before detection, so the person's right eye is the one
# that appears on the LEFT of the on-screen image — the same side the user sees.
R_IRIS = 468            # right-eye iris centre
L_IRIS = 473            # left-eye iris centre

R_EYE_CORNERS = (33, 133)     # (outer, inner) horizontal corners, right eye
R_EYE_LIDS = (159, 145)       # (top, bottom) lids, right eye
L_EYE_CORNERS = (362, 263)    # (inner, outer) horizontal corners, left eye
L_EYE_LIDS = (386, 374)       # (top, bottom) lids, left eye

# Secondary lid pairs, used only to make the EAR (eye-openness) estimate steady.
R_EYE_LIDS2 = (158, 153)
L_EYE_LIDS2 = (385, 380)

# ── Tunables ─────────────────────────────────────────────────────────────────
# An eye counts as CLOSED below this Eye-Aspect-Ratio. EAR works without
# blendshapes, so eye-closure detection keeps working on any face model.
EAR_CLOSED = 0.18
EAR_OPEN = 0.24          # hysteresis: must re-open past this to count as open

# A wink must be an *asymmetric* closure — one eye clearly shut while the other
# stays open by at least this EAR margin — so it can never be confused with a
# natural (both-eye) blink.
WINK_ASYMMETRY = 0.07

# Frame timing. The pipelines run ~60 fps; these are in seconds.
WINK_MIN_HOLD = 0.12     # ignore closures shorter than this (micro-blink noise)
WINK_MAX_HOLD = 0.60     # longer single-eye closure becomes a DRAG, not a click
DOUBLE_WINK_WINDOW = 0.9  # two left winks within this -> double click
BOTH_CLOSED_HOLD = 0.55  # both eyes shut this long -> toggle air typing
BROW_HOLD = 0.5          # brows raised this long -> toggle window grab/drop
SMILE_HOLD = 0.4         # smile held this long -> greet

# Global cooldown after any discrete gesture fires, so one facial motion can't
# machine-gun events.
GESTURE_COOLDOWN = 0.6

# Blendshape thresholds (ARKit 0..1 scores from FaceLandmarker).
BROW_RAISE = 0.55        # browInnerUp / browOuterUp
JAW_OPEN = 0.35          # jawOpen -> scroll mode
SMILE = 0.55             # mouthSmileLeft+Right average


def _dist(a, b) -> float:
    return float(np.hypot(a.x - b.x, a.y - b.y))


def compute_ear(landmarks, corners, lids1, lids2) -> float:
    """Eye Aspect Ratio: vertical lid gap / horizontal eye width."""
    p_out, p_in = landmarks[corners[0]], landmarks[corners[1]]
    width = _dist(p_out, p_in)
    if width <= 1e-6:
        return 0.0
    v1 = _dist(landmarks[lids1[0]], landmarks[lids1[1]])
    v2 = _dist(landmarks[lids2[0]], landmarks[lids2[1]])
    return (v1 + v2) / (2.0 * width)


def compute_gaze(landmarks) -> tuple[float, float]:
    """Return a raw (gx, gy) gaze ratio in ~[0,1] from iris position within each
    eye. gx grows as the eyes look toward screen-right, gy grows as they look
    down. These are pre-calibration ratios; GazeCalibrator maps them to actual
    screen pixels.

    Each eye's contribution is weighted by how OPEN it is (its lid gap), so a
    winking/closed eye — whose iris position is unreliable — barely influences
    the result. This keeps the cursor steady during a left-eye drag or a wink.
    """
    def _eye(iris_idx, corners, lids):
        iris = landmarks[iris_idx]
        cx0, cx1 = landmarks[corners[0]].x, landmarks[corners[1]].x
        lo, hi = min(cx0, cx1), max(cx0, cx1)
        span = hi - lo
        gx = (iris.x - lo) / span if span > 1e-6 else 0.5
        top, bot = landmarks[lids[0]].y, landmarks[lids[1]].y
        vspan = bot - top
        gy = (iris.y - top) / vspan if vspan > 1e-6 else 0.5
        return gx, gy, max(vspan, 1e-4)  # weight = vertical openness

    rx, ry, rw = _eye(R_IRIS, R_EYE_CORNERS, R_EYE_LIDS)
    lx, ly, lw = _eye(L_IRIS, L_EYE_CORNERS, L_EYE_LIDS)
    total = rw + lw
    gx = (rx * rw + lx * lw) / total
    gy = (ry * rw + ly * lw) / total
    return gx, gy


# ── Gaze calibration ─────────────────────────────────────────────────────────
@dataclass
class GazeCalibrator:
    """Maps raw gaze ratios to screen coordinates.

    Calibration captures the raw gaze ratio while the user looks at a handful of
    on-screen targets; we keep the min/max range per axis and linearly map into
    it with a small margin. Eyes travel a very small range, so the mapping is
    intentionally gentle and paired with adaptive smoothing in the detector to
    stay precise instead of jittery.
    """
    config_path: str = "eye_calibration.json"
    x_min: float = 0.35
    x_max: float = 0.65
    y_min: float = 0.38
    y_max: float = 0.62
    margin: float = 0.12          # shrink range so screen edges stay reachable
    is_calibrated: bool = False

    def __post_init__(self):
        self.load()

    def set_range(self, samples: list[tuple[float, float]]):
        """samples: raw (gx, gy) collected across the calibration targets."""
        if not samples:
            return
        xs = [s[0] for s in samples]
        ys = [s[1] for s in samples]
        self.x_min, self.x_max = min(xs), max(xs)
        self.y_min, self.y_max = min(ys), max(ys)
        # Guard against a degenerate (too-narrow) capture.
        if self.x_max - self.x_min < 0.04:
            self.x_min -= 0.04
            self.x_max += 0.04
        if self.y_max - self.y_min < 0.04:
            self.y_min -= 0.04
            self.y_max += 0.04
        self.is_calibrated = True
        self.save()

    def map_to_screen(self, gx: float, gy: float, screen_w: int, screen_h: int) -> tuple[float, float]:
        span_x = (self.x_max - self.x_min) or 1e-6
        span_y = (self.y_max - self.y_min) or 1e-6
        # Apply margin so the calibrated extremes reach a bit past the edges.
        lo_x = self.x_min + self.margin * span_x
        hi_x = self.x_max - self.margin * span_x
        lo_y = self.y_min + self.margin * span_y
        hi_y = self.y_max - self.margin * span_y
        nx = (gx - lo_x) / ((hi_x - lo_x) or 1e-6)
        ny = (gy - lo_y) / ((hi_y - lo_y) or 1e-6)
        nx = min(1.0, max(0.0, nx))
        ny = min(1.0, max(0.0, ny))
        return nx * screen_w, ny * screen_h

    def save(self):
        try:
            with open(self.config_path, "w") as f:
                json.dump({
                    "x_min": self.x_min, "x_max": self.x_max,
                    "y_min": self.y_min, "y_max": self.y_max,
                    "margin": self.margin,
                }, f, indent=2)
        except OSError:
            pass

    def load(self):
        if not os.path.exists(self.config_path):
            return
        try:
            with open(self.config_path) as f:
                d = json.load(f)
            self.x_min = d.get("x_min", self.x_min)
            self.x_max = d.get("x_max", self.x_max)
            self.y_min = d.get("y_min", self.y_min)
            self.y_max = d.get("y_max", self.y_max)
            self.margin = d.get("margin", self.margin)
            self.is_calibrated = True
        except (OSError, ValueError):
            pass


# ── Adaptive gaze smoothing ──────────────────────────────────────────────────
class GazeSmoother:
    """Velocity-adaptive EMA + dwell freeze.

    Small movements are smoothed hard (precise, jitter-free while you settle on a
    target); large movements are smoothed lightly (the cursor keeps up when you
    flick your eyes across the screen). When the gaze holds nearly still for a
    few frames the cursor is frozen outright so it never shivers while you line
    up a click."""

    def __init__(self, dwell_radius: float = 14.0, dwell_frames: int = 4):
        self.px = None
        self.py = None
        self.dwell_radius = dwell_radius
        self.dwell_frames = dwell_frames
        self._still = 0

    def reset(self):
        self.px = self.py = None
        self._still = 0

    def update(self, x: float, y: float) -> tuple[int, int]:
        if self.px is None:
            self.px, self.py = x, y
            return int(x), int(y)

        dist = np.hypot(x - self.px, y - self.py)

        # Dwell freeze: hold the cursor rock-still while the eyes barely move.
        if dist < self.dwell_radius:
            self._still += 1
            if self._still >= self.dwell_frames:
                return int(self.px), int(self.py)
        else:
            self._still = 0

        # Adaptive alpha: 0.18 (heavy smoothing) up to 0.85 (snappy) with speed.
        alpha = float(np.clip(dist / 180.0, 0.18, 0.85))
        self.px = self.px * (1 - alpha) + x * alpha
        self.py = self.py * (1 - alpha) + y * alpha
        return int(self.px), int(self.py)


# ── Eye/face gesture state machine ───────────────────────────────────────────
@dataclass
class EyeState:
    """Everything the HUD needs to render + act on for one frame."""
    gaze: tuple[float, float] | None = None      # raw (gx, gy) ratio, or None
    left_ear: float = 0.0
    right_ear: float = 0.0
    l_closed: bool = False
    r_closed: bool = False
    both_closed: bool = False
    brows_up: bool = False
    mouth_open: bool = False
    smiling: bool = False
    dragging: bool = False
    scroll_dy: int = 0                            # signed wheel delta this frame
    events: list[str] = field(default_factory=list)   # discrete triggers
    label: str = ""                               # dominant gesture for the HUD


class EyeGestureDetector:
    """Classifies FaceLandmarker output into gaze + intentional gestures.

    update() is fed the blendshape dict and landmark list each frame and returns
    an EyeState. Discrete gestures are surfaced in EyeState.events:

        "LEFT_CLICK", "DOUBLE_CLICK", "RIGHT_CLICK",
        "DRAG_START", "DRAG_END",
        "TOGGLE_AIR", "TOGGLE_GRAB", "GREET"

    Scrolling is continuous: while the mouth is open, EyeState.scroll_dy carries
    a wheel delta driven by how far up/down the eyes are looking.
    """

    def __init__(self):
        self.l_open = True
        self.r_open = True
        self._l_close_start = 0.0
        self._r_close_start = 0.0
        self._both_close_start = 0.0
        self._brow_start = 0.0
        self._smile_start = 0.0
        self._last_left_wink = 0.0
        self._cooldown_until = 0.0
        self.dragging = False
        self._air_latched = False   # so holding both eyes shut fires toggle once
        self._grab_latched = False
        self._smile_latched = False

    def _cooling(self, now: float) -> bool:
        return now < self._cooldown_until

    def _arm_cooldown(self, now: float):
        self._cooldown_until = now + GESTURE_COOLDOWN

    def update(self, landmarks, blendshapes: dict | None, now: float | None = None) -> EyeState:
        if now is None:
            now = time.time()
        st = EyeState()
        bs = blendshapes or {}

        # ── Eye openness (EAR) with hysteresis ──────────────────────────────
        l_ear = compute_ear(landmarks, L_EYE_CORNERS, L_EYE_LIDS, L_EYE_LIDS2)
        r_ear = compute_ear(landmarks, R_EYE_CORNERS, R_EYE_LIDS, R_EYE_LIDS2)
        st.left_ear, st.right_ear = l_ear, r_ear

        # Blendshapes give a second, independent closure signal; take the
        # stronger evidence (max of "EAR says closed" and "blink blendshape").
        l_blink = bs.get("eyeBlinkLeft", 0.0)
        r_blink = bs.get("eyeBlinkRight", 0.0)
        l_closed = (l_ear < EAR_CLOSED) or (l_blink > 0.5)
        r_closed = (r_ear < EAR_CLOSED) or (r_blink > 0.5)
        l_reopen = (l_ear > EAR_OPEN) and (l_blink < 0.35)
        r_reopen = (r_ear > EAR_OPEN) and (r_blink < 0.35)

        # Update latched open/closed with hysteresis.
        if self.l_open and l_closed:
            self.l_open = False
        elif (not self.l_open) and l_reopen:
            self.l_open = True
        if self.r_open and r_closed:
            self.r_open = False
        elif (not self.r_open) and r_reopen:
            self.r_open = True

        st.l_closed = not self.l_open
        st.r_closed = not self.r_open
        st.both_closed = st.l_closed and st.r_closed

        # Gaze is only meaningful while at least one eye tracks the iris well;
        # if both eyes are shut we hold the last gaze (return None -> HUD keeps
        # cursor where it was).
        if not st.both_closed:
            st.gaze = compute_gaze(landmarks)

        # Gesture inputs from blendshapes.
        brow = max(bs.get("browInnerUp", 0.0),
                   bs.get("browOuterUpLeft", 0.0),
                   bs.get("browOuterUpRight", 0.0))
        jaw = bs.get("jawOpen", 0.0)
        smile = (bs.get("mouthSmileLeft", 0.0) + bs.get("mouthSmileRight", 0.0)) / 2.0
        st.brows_up = brow > BROW_RAISE
        st.mouth_open = jaw > JAW_OPEN
        st.smiling = smile > SMILE

        # ── 1) BOTH EYES CLOSED -> toggle air typing (highest priority) ──────
        # Requires a deliberate long hold so a natural blink never triggers it.
        if st.both_closed:
            if self._both_close_start == 0.0:
                self._both_close_start = now
            elif (not self._air_latched) and (now - self._both_close_start) >= BOTH_CLOSED_HOLD:
                st.events.append("TOGGLE_AIR")
                self._air_latched = True
                self._arm_cooldown(now)
                # Cancel any in-flight single-eye timers so re-opening doesn't
                # also fire a wink/click.
                self._l_close_start = self._r_close_start = 0.0
                if self.dragging:
                    st.events.append("DRAG_END")
                    self.dragging = False
            st.label = "AIR-TYPING TOGGLE" if self._air_latched else "EYES CLOSED"
            # While both are shut, nothing else should evaluate.
            self._brow_start = self._smile_start = 0.0
            st.dragging = self.dragging
            return st
        else:
            self._both_close_start = 0.0
            self._air_latched = False

        # ── 2) LEFT EYE (left click / double click / drag) ──────────────────
        # Only counts as a wink if the RIGHT eye is clearly open (asymmetric).
        left_winking = st.l_closed and self.r_open and (r_ear - l_ear) > WINK_ASYMMETRY
        if left_winking:
            if self._l_close_start == 0.0:
                self._l_close_start = now
            held = now - self._l_close_start
            if held >= WINK_MAX_HOLD and not self.dragging and not self._cooling(now):
                # Long single-eye close -> engage drag (mouse down, held).
                st.events.append("DRAG_START")
                self.dragging = True
                self._arm_cooldown(now)
        else:
            if self._l_close_start != 0.0:
                held = now - self._l_close_start
                self._l_close_start = 0.0
                if self.dragging:
                    st.events.append("DRAG_END")
                    self.dragging = False
                # Clicks are edge-triggered on eye re-open (one per close/open
                # cycle) so they can't machine-gun — no global cooldown gate
                # here, which would otherwise swallow the 2nd wink of a
                # double-click.
                elif WINK_MIN_HOLD <= held < WINK_MAX_HOLD:
                    if (now - self._last_left_wink) <= DOUBLE_WINK_WINDOW:
                        st.events.append("DOUBLE_CLICK")
                        self._last_left_wink = 0.0
                    else:
                        st.events.append("LEFT_CLICK")
                        self._last_left_wink = now

        # ── 3) RIGHT EYE (right click) ──────────────────────────────────────
        right_winking = st.r_closed and self.l_open and (l_ear - r_ear) > WINK_ASYMMETRY
        if right_winking:
            if self._r_close_start == 0.0:
                self._r_close_start = now
        else:
            if self._r_close_start != 0.0:
                held = now - self._r_close_start
                self._r_close_start = 0.0
                if WINK_MIN_HOLD <= held < WINK_MAX_HOLD:
                    st.events.append("RIGHT_CLICK")

        # Eyes-open gestures below are suppressed while winking/dragging so they
        # never fire mid-click.
        eyes_busy = left_winking or right_winking or self.dragging

        # ── 4) MOUTH OPEN -> scroll mode (gaze up/down scrolls) ─────────────
        if st.mouth_open and not eyes_busy and st.gaze is not None:
            # Vertical gaze relative to the calibrated-ish neutral band drives a
            # proportional wheel delta. gy < 0.42 = looking up -> scroll up.
            gy = st.gaze[1]
            if gy < 0.42:
                st.scroll_dy = int((0.42 - gy) * 900)
            elif gy > 0.58:
                st.scroll_dy = -int((gy - 0.58) * 900)
            st.label = "SCROLL"

        # ── 5) BROWS RAISED -> toggle window grab/drop ──────────────────────
        if st.brows_up and not eyes_busy and not st.mouth_open:
            if self._brow_start == 0.0:
                self._brow_start = now
            elif (not self._grab_latched) and (now - self._brow_start) >= BROW_HOLD and not self._cooling(now):
                st.events.append("TOGGLE_GRAB")
                self._grab_latched = True
                self._arm_cooldown(now)
            if self._grab_latched:
                st.label = "GRAB/DROP"
        else:
            self._brow_start = 0.0
            self._grab_latched = False

        # ── 6) SMILE -> greet ───────────────────────────────────────────────
        if st.smiling and not eyes_busy and not st.mouth_open and not st.brows_up:
            if self._smile_start == 0.0:
                self._smile_start = now
            elif (not self._smile_latched) and (now - self._smile_start) >= SMILE_HOLD and not self._cooling(now):
                st.events.append("GREET")
                self._smile_latched = True
                self._arm_cooldown(now)
            if self._smile_latched:
                st.label = "GREET"
        else:
            self._smile_start = 0.0
            self._smile_latched = False

        if not st.label:
            if self.dragging:
                st.label = "DRAG"
            elif left_winking:
                st.label = "L-WINK"
            elif right_winking:
                st.label = "R-WINK"
            else:
                st.label = "GAZE"
        st.dragging = self.dragging
        return st

    def reset(self):
        """Clear all in-flight timers/latches (call when tracking is lost)."""
        self._l_close_start = self._r_close_start = 0.0
        self._both_close_start = self._brow_start = self._smile_start = 0.0
        self._air_latched = self._grab_latched = self._smile_latched = False
        if self.dragging:
            self.dragging = False
