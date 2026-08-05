"""
Air Typing — Floating virtual QWERTY keyboard controlled by hand gestures.
Types directly into the focused application via OS-level keystrokes.
"""
import cv2
import numpy as np
import ctypes
import time

# ── Virtual-key codes ─────────────────────────────────────────────────────
_VK = {
    'DEL': 0x08, 'SPACE': 0x20, 'ENTER': 0x0D,
    'SHIFT': 0x10, 'CAPS': 0x14, 'ESC': 0x1B,
    ',': 0xBC, '.': 0xBE,
}

_ROWS = [
    ["ESC","1","2","3","4","5","6","7","8","9","0","DEL"],
    ["Q","W","E","R","T","Y","U","I","O","P"],
    ["CAPS","A","S","D","F","G","H","J","K","L","ENTER"],
    ["SHIFT","Z","X","C","V","B","N","M",",","."],
    ["SPACE"],
]

_SPECIAL_W = {
    "ESC":1.4,"DEL":1.4,"CAPS":1.6,"ENTER":1.8,"SHIFT":1.6,"SPACE":8.0,
}


def _send_vk(vk, shift=False):
    if shift:
        ctypes.windll.user32.keybd_event(0x10, 0, 0, 0)
    ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
    ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
    if shift:
        ctypes.windll.user32.keybd_event(0x10, 0, 2, 0)


class AirTypingEngine:
    def __init__(self):
        self.active = False
        self.display_buffer = ""
        self.shift_on = False
        self.caps_on = False

        self.hovered_key = None
        self._last_press = 0.0
        self._cooldown = 0.38
        self._hover_n = 0
        self._hover_need = 2

        self._rects: list[tuple] = []
        self._built = (0, 0)

        self._flash_key = None
        self._flash_end = 0.0

    # ── public ────────────────────────────────────────────────────────
    def toggle(self):
        self.active = not self.active
        if self.active:
            self.display_buffer = ""
            self.shift_on = self.caps_on = False
            self.hovered_key = None
            return "AIR TYPING MODE ACTIVATED"
        return "AIR TYPING MODE DEACTIVATED"

    def process(self, idx_x, idx_y, pinching, ow=900, oh=300):
        """Returns (overlay_rgb_array, key_pressed_str_or_None)."""
        if not self.active:
            return None, None

        self._build(ow, oh)

        # Map camera-normalised coords to overlay pixel coords
        # x: full range, y: bottom 60% of camera -> full overlay height
        px = int(np.interp(idx_x, [0.05, 0.95], [0, ow]))
        py = int(np.interp(idx_y, [0.35, 0.95], [0, oh]))

        # Hover detection
        new_h = None
        for lbl, x1, y1, x2, y2 in self._rects:
            if x1 <= px <= x2 and y1 <= py <= y2:
                new_h = lbl
                break
        if new_h == self.hovered_key:
            self._hover_n += 1
        else:
            self._hover_n = 0
            self.hovered_key = new_h
        confirmed = self.hovered_key if self._hover_n >= self._hover_need else None

        # Press
        pressed = None
        now = time.time()
        if pinching and confirmed and (now - self._last_press) > self._cooldown:
            pressed = self._press(confirmed)
            self._last_press = now
            self._flash_key = confirmed
            self._flash_end = now + 0.15

        # Render overlay
        img = self._render(ow, oh, confirmed, px, py)
        return img, pressed

    def draw_camera_crosshair(self, frame, idx_x, idx_y):
        """Draw a small crosshair on the camera feed showing finger position."""
        h, w = frame.shape[:2]
        cx, cy = int(idx_x * w), int(idx_y * h)
        cv2.circle(frame, (cx, cy), 8, (0, 255, 255), 2)
        cv2.line(frame, (cx-12, cy), (cx+12, cy), (0, 255, 255), 1)
        cv2.line(frame, (cx, cy-12), (cx, cy+12), (0, 255, 255), 1)
        cv2.putText(frame, "AIR TYPE ACTIVE", (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 200), 2, cv2.LINE_AA)

    # ── key handling ──────────────────────────────────────────────────
    def _press(self, key):
        try:
            if key == "ESC":
                self.active = False
                return "ESC"
            if key == "CAPS":
                self.caps_on = not self.caps_on
                return None
            if key == "SHIFT":
                self.shift_on = not self.shift_on
                return None
            if key in ("DEL", "SPACE", "ENTER"):
                _send_vk(_VK[key])
                if key == "DEL":
                    self.display_buffer = self.display_buffer[:-1]
                elif key == "SPACE":
                    self.display_buffer += " "
                elif key == "ENTER":
                    self.display_buffer = ""
                return key
            if key in _VK:
                _send_vk(_VK[key])
                self.display_buffer += key
                return key
            # Regular letter / digit
            upper = self.shift_on or self.caps_on
            ch = key.upper() if upper else key.lower()
            vk = ord(key.upper())
            _send_vk(vk, shift=upper)
            self.display_buffer += ch
            if self.shift_on:
                self.shift_on = False
            return ch
        except Exception:
            return None

    # ── layout ────────────────────────────────────────────────────────
    def _build(self, w, h):
        if self._built == (w, h):
            return
        self._rects.clear()
        buf_h = 42
        kb_top = buf_h + 4
        kb_h = h - kb_top
        row_h = kb_h // len(_ROWS)
        pad = 3
        for ri, row in enumerate(_ROWS):
            y1 = kb_top + ri * row_h + pad
            y2 = kb_top + (ri + 1) * row_h - pad
            units = sum(_SPECIAL_W.get(k, 1.0) for k in row)
            uw = (w - pad * (len(row) + 1)) / units
            cx = pad
            for k in row:
                kw = uw * _SPECIAL_W.get(k, 1.0)
                self._rects.append((k, int(cx), y1, int(cx + kw), y2))
                cx += kw + pad
        self._built = (w, h)

    # ── render ────────────────────────────────────────────────────────
    def _render(self, w, h, hover, cx, cy):
        img = np.zeros((h, w, 3), dtype=np.uint8)
        img[:] = (15, 20, 35)
        now = time.time()

        for lbl, x1, y1, x2, y2 in self._rects:
            flash = self._flash_key == lbl and now < self._flash_end
            if flash:
                fill, bdr = (0, 255, 120), (0, 255, 120)
            elif lbl == hover:
                fill, bdr = (0, 210, 255), (0, 240, 255)
            else:
                fill, bdr = (30, 35, 50), (0, 140, 200)
            cv2.rectangle(img, (x1, y1), (x2, y2), fill, -1)
            cv2.rectangle(img, (x1, y1), (x2, y2), bdr, 1)

            disp = lbl
            if len(lbl) == 1 and lbl.isalpha():
                disp = lbl.upper() if (self.shift_on or self.caps_on) else lbl.lower()
            fs = 0.5 if len(disp) <= 1 else 0.38
            tsz = cv2.getTextSize(disp, cv2.FONT_HERSHEY_SIMPLEX, fs, 1)[0]
            tx = x1 + (x2 - x1 - tsz[0]) // 2
            ty = y1 + (y2 - y1 + tsz[1]) // 2
            tc = (0, 0, 0) if lbl == hover else (255, 255, 255)
            cv2.putText(img, disp, (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, fs, tc, 1, cv2.LINE_AA)

            if lbl == "CAPS" and self.caps_on:
                cv2.circle(img, (x2-8, y1+8), 4, (0,255,120), -1)
            if lbl == "SHIFT" and self.shift_on:
                cv2.circle(img, (x2-8, y1+8), 4, (0,255,120), -1)

        # Text buffer bar
        cv2.rectangle(img, (4, 4), (w-4, 40), (10, 15, 28), -1)
        cv2.rectangle(img, (4, 4), (w-4, 40), (0, 140, 200), 1)
        dt = f"> {self.display_buffer}_"
        mx = (w - 30) // 9
        if len(dt) > mx:
            dt = "..." + dt[-(mx-3):]
        cv2.putText(img, dt, (14, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0,255,200), 1, cv2.LINE_AA)

        mode = "AIR TYPE"
        if self.caps_on: mode += " [CAPS]"
        if self.shift_on: mode += " [SHIFT]"
        cv2.putText(img, mode, (w-200, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0,180,255), 1, cv2.LINE_AA)

        # Crosshair
        cv2.circle(img, (cx, cy), 8, (0, 255, 255), 2)
        cv2.line(img, (cx-12, cy), (cx+12, cy), (0, 255, 255), 1)
        cv2.line(img, (cx, cy-12), (cx, cy+12), (0, 255, 255), 1)

        return img
