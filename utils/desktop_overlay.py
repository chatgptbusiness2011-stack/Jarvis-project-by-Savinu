"""
JARVIS Desktop Overlay — visible agent presence while JARVIS controls the PC.

A fullscreen, always-on-top, *click-through* window that draws:
  - a pulsing blue glow frame around the screen edges while control is active
  - an expanding blue ripple at every point JARVIS clicks

Runs tkinter in its own daemon thread with a command queue, so it is safe to
call from asyncio code. Every public call is fire-and-forget and never raises.
"""

import queue
import threading

from utils.logger import get_logger

log = get_logger(__name__)

TRANSPARENT = "#010203"  # magic color keyed out of the window


class DesktopOverlay:
    def __init__(self):
        self._q: "queue.Queue[tuple]" = queue.Queue()
        self._thread: threading.Thread | None = None
        self._started = threading.Event()
        self._failed = False

    # ------------------------------------------------------------- public API

    def show(self):
        """Turn on the blue glow frame."""
        self._send(("show",))

    def hide(self):
        """Turn off the glow frame."""
        self._send(("hide",))

    def ripple(self, x: int, y: int):
        """Play a click ripple at absolute screen coordinates."""
        self._send(("ripple", int(x), int(y)))

    # -------------------------------------------------------------- internals

    def _send(self, cmd: tuple):
        if self._failed:
            return
        try:
            self._ensure_thread()
            self._q.put_nowait(cmd)
        except Exception:
            pass

    def _ensure_thread(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, daemon=True, name="jarvis-overlay")
        self._thread.start()
        self._started.wait(timeout=3)

    def _run(self):
        try:
            import tkinter as tk
            import ctypes

            root = tk.Tk()
            root.overrideredirect(True)
            root.attributes("-topmost", True)
            root.attributes("-transparentcolor", TRANSPARENT)
            root.attributes("-alpha", 0.0)  # start invisible
            sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
            root.geometry(f"{sw}x{sh}+0+0")
            root.configure(bg=TRANSPARENT)

            canvas = tk.Canvas(root, width=sw, height=sh, bg=TRANSPARENT,
                               highlightthickness=0, bd=0)
            canvas.pack(fill="both", expand=True)

            # Glow frame: nested rectangles fading inward.
            frame_ids = []
            shades = ["#0a64ff", "#1e7dff", "#3f97ff", "#66b2ff", "#8ec9ff"]
            for i, color in enumerate(shades):
                w = 10 - i * 2
                if w < 1:
                    w = 1
                inset = sum(max(10 - j * 2, 1) for j in range(i))
                frame_ids.append(canvas.create_rectangle(
                    inset, inset, sw - inset, sh - inset,
                    outline=color, width=w))

            # Make the window click-through (WS_EX_TRANSPARENT | WS_EX_LAYERED).
            root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id()
            GWL_EXSTYLE = -20
            WS_EX_LAYERED, WS_EX_TRANSPARENT_, WS_EX_TOOLWINDOW = 0x80000, 0x20, 0x80
            style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            ctypes.windll.user32.SetWindowLongW(
                hwnd, GWL_EXSTYLE,
                style | WS_EX_LAYERED | WS_EX_TRANSPARENT_ | WS_EX_TOOLWINDOW)

            state = {"visible": False, "pulse_dir": -1, "alpha": 0.7}

            def pulse():
                if state["visible"]:
                    a = state["alpha"] + state["pulse_dir"] * 0.02
                    if a <= 0.45 or a >= 0.75:
                        state["pulse_dir"] *= -1
                        a = max(0.45, min(0.75, a))
                    state["alpha"] = a
                    try:
                        root.attributes("-alpha", a)
                    except Exception:
                        pass
                root.after(50, pulse)

            def play_ripple(x, y, step=0):
                r = 8 + step * 6
                oid = canvas.create_oval(x - r, y - r, x + r, y + r,
                                         outline="#2b9fff", width=max(4 - step // 2, 1))
                canvas.after(45, lambda: canvas.delete(oid))
                if step < 6:
                    canvas.after(40, lambda: play_ripple(x, y, step + 1))

            def poll():
                try:
                    while True:
                        cmd = self._q.get_nowait()
                        if cmd[0] == "show":
                            state["visible"] = True
                            root.deiconify()
                            root.attributes("-alpha", state["alpha"])
                        elif cmd[0] == "hide":
                            state["visible"] = False
                            root.attributes("-alpha", 0.0)
                        elif cmd[0] == "ripple":
                            play_ripple(cmd[1], cmd[2])
                except queue.Empty:
                    pass
                root.after(30, poll)

            self._started.set()
            poll()
            pulse()
            root.mainloop()
        except Exception as e:
            log.warning(f"Desktop overlay unavailable: {e}")
            self._failed = True
            self._started.set()


# module-level singleton
desktop_overlay = DesktopOverlay()
