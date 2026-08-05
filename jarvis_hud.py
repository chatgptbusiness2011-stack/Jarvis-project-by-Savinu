"""
J.A.R.V.I.S. — Web HUD launcher.

Runs the full JARVIS backend (orchestrator + FastAPI on :5000) in a
background thread and renders the cinematic web HUD (ui/web_hud) in a
frameless pywebview desktop window on the main thread.

Usage:
    python jarvis_hud.py                # fullscreen HUD
    python jarvis_hud.py --windowed     # 1600x900 window
    python jarvis_hud.py --no-voice     # skip voice connection
    python jarvis_hud.py --nointro      # skip the launch cinematic

The classic tkinter GUI (python main.py) is untouched and still works.
"""

import asyncio
import os
import socket
import sys
import threading
import time

_BACKEND_PORT = 5000
_jarvis = None
_loop = None
_use_voice = True
_backend_thread_ref = None
_backend_lock = threading.Lock()

_PICKER_TITLE = "J.A.R.V.I.S — ACCESS"
_INTRO_TITLE = "J.A.R.V.I.S — IGNITION"

_STATIC_DIR = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "ui", "web_hud", "static")


def _create_picker(api):
    """Account picker window (login.html) — the login story starts here."""
    import webview
    webview.create_window(
        title=_PICKER_TITLE,
        url=os.path.join(_STATIC_DIR, "login.html"),
        width=720, height=800, background_color="#010507",
        js_api=api,
    )


def _port_is_free(port: int) -> bool:
    """True if nothing is listening on 127.0.0.1:port right now."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _probe_instance(port: int, timeout: float = 1.5):
    """Ask whatever is on `port` who it is. Returns /api/instance's JSON, or
    None if nothing answers or it isn't a JARVIS backend."""
    import json as _json
    import urllib.request
    try:
        url = f"http://127.0.0.1:{port}/api/instance"
        with urllib.request.urlopen(url, timeout=timeout) as r:
            data = _json.loads(r.read().decode("utf-8"))
        return data if isinstance(data, dict) and "instance" in data else None
    except Exception:
        return None


def _our_instance_id():
    """Our own backend's id. None until the backend thread has imported
    core.web_server (same module object, same process → same id)."""
    try:
        import core.web_server as ws
        return ws._INSTANCE_ID
    except Exception:
        return None


def _bind_failed() -> bool:
    try:
        import core.web_server as ws
        return bool(ws.SERVER_BIND_FAILED)
    except Exception:
        return False


def _reclaim_port(port: int) -> bool:
    """Terminate a leftover JARVIS backend still holding `port`.

    Deliberately conservative: only kills a process whose command line is
    recognisably this app (core.web_server / jarvis entry points), so an
    unrelated dev server on 5000 is never touched.
    """
    try:
        import psutil
    except ImportError:
        return False

    def _is_jarvis(proc) -> bool:
        try:
            cmd = " ".join(proc.cmdline()).lower()
        except Exception:
            return False
        return ("core.web_server" in cmd or "jarvis_hud" in cmd
                or ("main.py" in cmd and "jarvis" in cmd))

    victims = []
    try:
        for c in psutil.net_connections(kind="tcp"):
            if (c.pid and c.laddr and c.laddr.port == port
                    and c.status == psutil.CONN_LISTEN and c.pid != os.getpid()):
                victims.append(c.pid)
    except Exception:
        return False

    killed = False
    for pid in set(victims):
        try:
            p = psutil.Process(pid)
            if not _is_jarvis(p):
                print(f"[HUD] Port {port} is held by PID {pid} "
                      f"({p.name()}) — not a JARVIS process, leaving it alone.")
                continue
            print(f"[HUD] Stale JARVIS backend on port {port} (PID {pid}) — terminating.")
            p.terminate()
            try:
                p.wait(timeout=5)
            except psutil.TimeoutExpired:
                p.kill()
            killed = True
        except Exception as e:
            print(f"[HUD] Could not stop PID {pid}: {e}")

    if not killed:
        return False
    # Wait for the OS to actually release the listener.
    deadline = time.time() + 8
    while time.time() < deadline:
        if _port_is_free(port):
            return True
        time.sleep(0.25)
    return False


def _wait_for_our_backend(port: int, timeout: float = 40.0):
    """Block until *our* backend answers on `port`.

    Returns (ok, error). Reaching a server that isn't ours is a failure, not a
    success — that is what used to make the face gate deny a valid account.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _bind_failed():
            return False, f"PORT {port} ALREADY IN USE — CORE COULD NOT START"
        info = _probe_instance(port, timeout=1.0)
        if info:
            ours = _our_instance_id()
            if ours and info.get("instance") == ours:
                return True, ""
            if ours:
                return False, (f"ANOTHER JARVIS OWNS PORT {port} "
                               f"(PID {info.get('pid')}) — CLOSE IT AND RETRY")
        time.sleep(0.4)
    return False, "CORE DID NOT COME UP IN TIME — CHECK LOGS"


async def _backend_main(use_voice: bool):
    from core.orchestrator import JarvisOrchestrator

    global _jarvis
    _jarvis = JarvisOrchestrator()
    await _jarvis.run(use_voice=use_voice, use_gui=False, use_hud=True)


def _backend_thread(use_voice: bool):
    global _loop
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    _loop = asyncio.new_event_loop()
    asyncio.set_event_loop(_loop)
    try:
        _loop.run_until_complete(_backend_main(use_voice))
    except Exception as e:
        print(f"[HUD] Backend stopped: {e}")


def _start_backend_and_wait():
    """Start the JARVIS core once (idempotent) and block until *our* backend
    is up on :5000. Returns (ok, error). Called from the login window's js_api
    threads, i.e. after auth."""
    global _backend_thread_ref
    with _backend_lock:
        if _backend_thread_ref is None:
            # Port 5000 must be ours. Anything already listening is a stale
            # JARVIS from an earlier run (or a foreign server): our uvicorn
            # would fail to bind, the HUD would still connect — to that other
            # process, whose auth_manager has no logged-in user. The face gate
            # then finds no enrolled signature and denies a valid account.
            if not _port_is_free(_BACKEND_PORT):
                other = _probe_instance(_BACKEND_PORT)
                if other is not None:
                    print(f"[HUD] Port {_BACKEND_PORT} already serving JARVIS "
                          f"(PID {other.get('pid')}, user={other.get('user')}) "
                          "— reclaiming it.")
                if not _reclaim_port(_BACKEND_PORT):
                    return False, (f"PORT {_BACKEND_PORT} IS IN USE BY ANOTHER "
                                   "PROCESS — CLOSE IT AND RETRY")
                print(f"[HUD] Port {_BACKEND_PORT} reclaimed.")
            _backend_thread_ref = threading.Thread(
                target=_backend_thread, args=(_use_voice,), daemon=True)
            _backend_thread_ref.start()
            print("[HUD] Igniting JARVIS core on port 5000...")
    return _wait_for_our_backend(_BACKEND_PORT)


_KEYBOARD_TITLE = "JARVIS Air Keyboard"


def _make_click_through(title: str):
    """Set WS_EX_NOACTIVATE|WS_EX_TOOLWINDOW on a top-level window by title so
    it stays visible on top but never takes keyboard focus."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW(None, title)
        if not hwnd:
            return
        GWL_EXSTYLE = -20
        WS_EX_NOACTIVATE = 0x08000000
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_TOPMOST = 0x00000008
        ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE,
                              ex | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST)
        HWND_TOPMOST = -1
        SWP_NOMOVE = 0x0002; SWP_NOSIZE = 0x0001; SWP_NOACTIVATE = 0x0010
        user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
    except Exception as e:
        print(f"[HUD] keyboard click-through setup failed: {e}")


_SUB_PAGES = {
    "code":       ("J.A.R.V.I.S — CODE",       "code.html",       1250, 800),
    "business":   ("J.A.R.V.I.S — BUSINESS BUILDER", "business.html", 1560, 920),
    "music":      ("J.A.R.V.I.S — MUSIC LAB",  "music.html",      1480, 900),
    "camera":     ("J.A.R.V.I.S — CAMERA HUD", "camera.html",     1100, 760),
    "xray":       ("J.A.R.V.I.S — X-RAY HUD",  "xray.html",       1100, 760),
    "portal":     ("J.A.R.V.I.S — PORTAL",     "portal.html",     1100, 760),
    "idscan":     ("J.A.R.V.I.S — IDENTITY SCAN", "idscan.html",  1100, 760),
    "connectors": ("J.A.R.V.I.S — CONNECTORS", "connectors.html",  900, 680),
    "reminders":  ("J.A.R.V.I.S — REMINDERS",  "reminders.html",   900, 720),
    "automations": ("J.A.R.V.I.S — AUTOMATED TASKS", "automations.html", 1180, 820),
    "viewer3d":   ("J.A.R.V.I.S — 3D FORGE",   "viewer3d.html",   1250, 820),
    "maps":       ("J.A.R.V.I.S — MAPS",       "maps.html",       1320, 860),
    "dashboard":  ("J.A.R.V.I.S — DASHBOARD",  None,              1400, 860),
}


_FACE_GATE_TITLES = ("J.A.R.V.I.S — FACE VERIFICATION", "J.A.R.V.I.S — FACE ENROLLMENT")


def _face_signature_path():
    from core.auth import auth_manager
    if not auth_manager.current_user:
        return None
    import os
    return os.path.join(auth_manager.user_dir(auth_manager.current_user),
                        "face_signature.json")


def _has_face_signature() -> bool:
    import os
    path = _face_signature_path()
    return bool(path and os.path.isfile(path))


def _create_main_hud(api, windowed: bool):
    import webview
    window_args = dict(
        title="J.A.R.V.I.S.",
        url=f"http://127.0.0.1:{_BACKEND_PORT}/hud/",
        background_color="#030a0f",
        js_api=api,
    )
    if windowed:
        webview.create_window(width=1600, height=900, **window_args)
    else:
        webview.create_window(fullscreen=True, **window_args)


class HudApi:
    """Exposed to HUD pages as window.pywebview.api"""

    def __init__(self, windowed: bool = False):
        self._windowed = windowed

    # ── account picker (login.html) ─────────────────────────────
    def list_accounts(self):
        from core.auth import auth_manager
        return auth_manager.account_overview()

    def pick_account(self, username):
        """Face-first login for accounts with a saved session."""
        from core.auth import auth_manager
        if not auth_manager.login_saved(username):
            return {"ok": False, "error": "SAVED SESSION INVALID — USE PASSWORD"}
        return self._after_login()

    def login_password(self, username, password):
        from core.auth import auth_manager
        if not auth_manager.login(username, password):
            return {"ok": False, "error": "INVALID CREDENTIALS"}
        return self._after_login()

    def create_account(self, username, password):
        """Fresh account: new user folder + empty memory; face enrollment next."""
        from core.auth import auth_manager
        if not auth_manager.signup(username, password):
            return {"ok": False, "error": "USERNAME ALREADY EXISTS OR INVALID"}
        return self._after_login()

    def _after_login(self):
        """Backend up → face gate (verify if enrolled, enroll if not) → the
        gate's face_flow_done() opens the real HUD."""
        ok, err = _start_backend_and_wait()
        if not ok:
            print(f"[HUD] Core ignition failed: {err}")
            return {"ok": False, "error": err or "CORE FAILED TO IGNITE — CHECK LOGS"}
        import webview
        gate = "verify" if _has_face_signature() else "enroll"
        title = _FACE_GATE_TITLES[0] if gate == "verify" else _FACE_GATE_TITLES[1]
        webview.create_window(
            title=title,
            url=f"http://127.0.0.1:{_BACKEND_PORT}/hud/idscan.html?mode={gate}",
            width=1100, height=760, background_color="#030a0f",
            js_api=self, on_top=True,
        )
        for w in list(webview.windows):
            if w.title == _PICKER_TITLE:
                w.destroy()
        return {"ok": True, "next": gate}

    def intro_done(self):
        """Called by intro.html when the launch cinematic ends (or is
        skipped) — swap it for the account picker."""
        import webview
        _create_picker(self)
        for w in list(webview.windows):
            if w.title == _INTRO_TITLE:
                w.destroy()
        return True

    def face_flow_done(self, ok, reason=""):
        """Called by idscan.html when the enrollment / verification gate
        finishes. Pass → open the real HUD; fail → shut everything down."""
        import webview
        gates = [w for w in webview.windows if w.title in _FACE_GATE_TITLES]
        if ok:
            _create_main_hud(self, self._windowed)
            for w in gates:
                w.destroy()
            return True
        if reason == "fallback":
            # User chose password login — drop the saved session so the
            # next launch asks for credentials instead of auto-logging in.
            from core.auth import auth_manager
            auth_manager.logout(clear_saved_session=True)
            print("[HUD] Face check skipped — password login required on next launch.")
        else:
            print("[HUD] Face verification failed — access denied.")
        for w in list(webview.windows):
            w.destroy()
        return False

    def quit(self):
        import webview
        for w in webview.windows:
            w.destroy()

    def minimize(self):
        import webview
        if webview.windows:
            webview.windows[0].minimize()

    def close_self(self, uid=None):
        """Close the sub-window that called this (best effort: last opened)."""
        import webview
        if len(webview.windows) > 1:
            webview.windows[-1].destroy()

    def open_keyboard(self):
        """Open the floating air-keyboard overlay in the middle of the primary
        screen (easier to reach with a raised hand than the screen edge). It's
        frameless, always-on-top, and made non-activating so it never steals
        focus from the app the user is actually typing into."""
        import webview
        for w in webview.windows:
            if w.title == _KEYBOARD_TITLE:
                return True
        try:
            screens = webview.screens
            sw = screens[0].width if screens else 1920
            sh = screens[0].height if screens else 1080
        except Exception:
            sw, sh = 1920, 1080
        kb_w, kb_h = min(1150, sw - 80), 330
        webview.create_window(
            _KEYBOARD_TITLE,
            url=f"http://127.0.0.1:{_BACKEND_PORT}/hud/keyboard.html",
            width=kb_w, height=kb_h,
            x=(sw - kb_w) // 2, y=(sh - kb_h) // 2,
            frameless=True, on_top=True, focus=False,
            background_color="#030a0f", js_api=self,
        )
        # apply WS_EX_NOACTIVATE so keystrokes go to the user's real window
        threading.Timer(0.7, _make_click_through, args=(_KEYBOARD_TITLE,)).start()
        return True

    def close_keyboard(self):
        import webview
        for w in webview.windows:
            if w.title == _KEYBOARD_TITLE:
                w.destroy()
                return True
        return False

    def open_page(self, page, query=""):
        """Open a named HUD sub-window (code / camera / connectors / ...)."""
        import webview
        entry = _SUB_PAGES.get(page)
        if not entry:
            return False
        title, file, w, h = entry
        # The maps window is opened twice per lookup (once to start the orb
        # transition, once with the result) — reuse it, the payload arrives
        # over /ws/chat.
        if page == "maps":
            for win in webview.windows:
                if win.title == title:
                    return True
        if file:
            url = f"http://127.0.0.1:{_BACKEND_PORT}/hud/{file}"
            if query:
                url += "?" + str(query).lstrip("?")
        else:  # dashboard = the React app root
            url = f"http://127.0.0.1:{_BACKEND_PORT}/"
        webview.create_window(
            title=title, url=url, width=w, height=h,
            background_color="#030a0f", js_api=self,
        )
        return True


def main():
    use_voice = "--no-voice" not in sys.argv
    windowed = "--windowed" in sys.argv

    # 1. Environment bootstrap (frozen-path etc.), no auth yet — the account
    #    picker window owns the whole login story now.
    from main import check_env  # reuses frozen-path bootstrap on import
    check_env()

    global _use_voice
    _use_voice = use_voice

    # 2. Launch cinematic → account picker, all on the main thread.
    #    Everything downstream — login/signup → backend ignition →
    #    face verify/enroll gate → main HUD — is driven by HudApi
    #    callbacks from those windows. --nointro jumps straight to
    #    the picker. The post-login greeting/boot animation inside
    #    the HUD (index.html) is a separate, untouched sequence.
    import webview

    api = HudApi(windowed=windowed)
    if "--nointro" in sys.argv:
        _create_picker(api)
    else:
        intro_args = dict(
            title=_INTRO_TITLE,
            url=os.path.join(_STATIC_DIR, "intro.html"),
            background_color="#010507", js_api=api,
        )
        if windowed:
            webview.create_window(width=1600, height=900, **intro_args)
        else:
            webview.create_window(fullscreen=True, **intro_args)
    webview.start()  # blocks until every window closes

    # 3. Graceful backend shutdown (if it was ever started)
    print("[HUD] Windows closed — shutting down JARVIS core...")
    if _jarvis is not None:
        _jarvis.is_running = False  # _hud_loop notices and runs _shutdown()
    if _backend_thread_ref is not None:
        _backend_thread_ref.join(timeout=8)


if __name__ == "__main__":
    main()
