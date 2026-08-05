"""
JARVIS Universal Wake Listener
Always listens on the default microphone for "Jarvis" (voice) and clap patterns.

- Voice "Jarvis" / double clap  -> launches the new web HUD (jarvis_hud.py).
- Triple clap                   -> launches hand cursor control + air typing
                                    in the background (no chat GUI at all).
"""

from __future__ import annotations

import os
import sys
import time
import subprocess
import threading
import traceback
import msvcrt
from datetime import datetime

import numpy as np
import psutil
import sounddevice as sd

VERSION = "3.2"

# Raised from 0.28 so ordinary loud sounds (door, cough, music beat) don't
# register as claps and accidentally launch things — only sharp, deliberate
# claps get through. Lower this back if real claps stop being detected.
CLAP_THRESHOLD = 0.38
MAX_TIME_BETWEEN_CLAPS = 1.2
MIN_GAP_BETWEEN_CLAPS = 0.12

# Wake-word sensitivity: lowered from 0.75 so random speech doesn't false-
# trigger "Jarvis". Raise toward 0.75 if it starts missing the real wake word.
WAKE_WORD_SENSITIVITY = 0.55

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
RUNTIME_DIR = PROJECT_DIR
HUD_SCRIPT = os.path.join(PROJECT_DIR, "jarvis_hud.py")
HAND_CURSOR_SCRIPT = os.path.join(PROJECT_DIR, "hand_cursor_control.py")
PYTHONW_EXE = os.path.join(PROJECT_DIR, ".venv", "Scripts", "pythonw.exe")
PYTHON_EXE = os.path.join(PROJECT_DIR, ".venv", "Scripts", "python.exe")
LOG_DIR = os.path.join(PROJECT_DIR, "logs")
LOG_FILE = os.path.join(LOG_DIR, "wake_listener.log")
LOCK_FILE = os.path.join(LOG_DIR, "wake_listener.lock")

_singleton_lock_fp = None

_lock = threading.Lock()
_voice_triggered = False
_clap_count = 0
_last_clap_time = 0.0


def log(msg: str) -> None:
    line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def load_env() -> None:
    try:
        from dotenv import load_dotenv
        for path in (
            os.path.join(PROJECT_DIR, ".env"),
            os.path.join(RUNTIME_DIR, ".env"),
        ):
            if os.path.isfile(path):
                load_dotenv(path)
                return
    except ImportError:
        pass


def acquire_singleton() -> bool:
    """
    Ensure only one wake listener runs (file lock — does not kill other processes).
    Returns False if another instance is already listening.
    """
    global _singleton_lock_fp
    os.makedirs(LOG_DIR, exist_ok=True)
    _singleton_lock_fp = open(LOCK_FILE, "a+b")
    try:
        _singleton_lock_fp.seek(0)
        msvcrt.locking(_singleton_lock_fp.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        log("Wake listener already running — not starting a second copy.")
        log(f"If this is wrong, delete: {LOCK_FILE}")
        return False
    return True


def pick_input_device() -> int | None:
    """Prefer the system default microphone; fall back to first input device."""
    try:
        default_in, _ = sd.default.device
        if default_in is not None and int(default_in) >= 0:
            info = sd.query_devices(default_in)
            if info.get("max_input_channels", 0) > 0:
                return int(default_in)
    except Exception as e:
        log(f"Default mic lookup failed: {e}")

    for i, dev in enumerate(sd.query_devices()):
        if dev.get("max_input_channels", 0) > 0:
            return i
    return None


def _process_cmdline_has(needle: str) -> bool:
    needle = needle.lower()
    for proc in psutil.process_iter(["cmdline"]):
        try:
            cmdline = proc.info.get("cmdline") or []
            if any(needle in str(p).lower() for p in cmdline):
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return False


def is_jarvis_running() -> bool:
    return _process_cmdline_has("jarvis_hud.py")


def is_hand_cursor_control_running() -> bool:
    return _process_cmdline_has("hand_cursor_control.py")


def _python_launcher() -> str | None:
    if os.path.isfile(PYTHONW_EXE):
        return PYTHONW_EXE
    if os.path.isfile(PYTHON_EXE):
        return PYTHON_EXE
    return None


def launch_jarvis() -> None:
    """Launch the new web HUD (jarvis_hud.py) — the old JARVIS.exe is retired."""
    py = _python_launcher()
    if py is None:
        log(f"ERROR: Python interpreter not found in {os.path.join(PROJECT_DIR, '.venv', 'Scripts')}")
        return
    if not os.path.isfile(HUD_SCRIPT):
        log(f"ERROR: {HUD_SCRIPT} not found.")
        return
    log(f"Launching JARVIS HUD: {py} {HUD_SCRIPT}")
    subprocess.Popen(
        [py, HUD_SCRIPT],
        cwd=RUNTIME_DIR,
        shell=False,
        creationflags=subprocess.DETACHED_PROCESS,
        close_fds=True,
    )


def launch_hand_cursor_control() -> None:
    """Launch hand cursor control + air typing in the background — no chat GUI."""
    py = _python_launcher()
    if py is None:
        log(f"ERROR: Python interpreter not found in {os.path.join(PROJECT_DIR, '.venv', 'Scripts')}")
        return
    if not os.path.isfile(HAND_CURSOR_SCRIPT):
        log(f"ERROR: {HAND_CURSOR_SCRIPT} not found.")
        return
    log(f"Launching hand cursor control (background): {py} {HAND_CURSOR_SCRIPT}")
    subprocess.Popen(
        [py, HAND_CURSOR_SCRIPT],
        cwd=RUNTIME_DIR,
        shell=False,
        creationflags=subprocess.DETACHED_PROCESS,
        close_fds=True,
    )


def create_porcupine():
    import pvporcupine

    load_env()
    access_key = (
        os.getenv("PICOVOICE_ACCESS_KEY")
        or os.getenv("PORCUPINE_ACCESS_KEY")
        or ""
    ).strip()

    kwargs = {"keywords": ["jarvis"], "sensitivities": [WAKE_WORD_SENSITIVITY]}
    if access_key:
        kwargs["access_key"] = access_key

    try:
        return pvporcupine.create(**kwargs)
    except TypeError:
        # Older pvporcupine (e.g. 1.x on Python 3.13) — no access_key parameter
        return pvporcupine.create(keywords=["jarvis"], sensitivities=[WAKE_WORD_SENSITIVITY])


def run_clap_loop(sample_rate: int, blocksize: int) -> None:
    global _voice_triggered, _clap_count, _last_clap_time

    device = pick_input_device()
    if device is None:
        log("ERROR: No microphone input device found.")
        log("Enable a mic in Windows Settings → Privacy → Microphone.")
        return

    dev_info = sd.query_devices(device)
    log(f"Microphone: [{device}] {dev_info['name']}")
    log(f"Sample rate: {sample_rate} Hz | clap threshold: {CLAP_THRESHOLD}")

    porcupine = None
    try:
        porcupine = create_porcupine()
        log("Wake word engine ready — say 'Jarvis'.")
    except Exception as e:
        log(f"Wake word unavailable ({e}). Clap detection still active.")

    def audio_callback(indata, frames, time_info, status):
        global _voice_triggered, _clap_count, _last_clap_time
        if status:
            log(f"Audio status: {status}")

        pcm = indata[:, 0]

        if porcupine is not None:
            try:
                if porcupine.process(pcm) >= 0:
                    with _lock:
                        _voice_triggered = True
            except Exception as e:
                log(f"Porcupine process error: {e}")

        peak = float(np.max(np.abs(pcm))) / 32768.0
        if peak > CLAP_THRESHOLD:
            now = time.time()
            with _lock:
                if _clap_count == 0 or (now - _last_clap_time) > MAX_TIME_BETWEEN_CLAPS:
                    _clap_count = 1
                    _last_clap_time = now
                    log("Clap (1)")
                elif (now - _last_clap_time) > MIN_GAP_BETWEEN_CLAPS:
                    _clap_count += 1
                    _last_clap_time = now
                    log(f"Clap ({_clap_count})")

    try:
        with sd.InputStream(
            device=device,
            samplerate=sample_rate,
            channels=1,
            dtype="int16",
            blocksize=blocksize,
            callback=audio_callback,
        ):
            log("Listening… Say 'Jarvis' or double-clap to open the HUD, triple-clap for hand cursor control.")
            while True:
                time.sleep(0.08)

                with _lock:
                    voice = _voice_triggered
                    if voice:
                        _voice_triggered = False
                    c_count = _clap_count
                    last_t = _last_clap_time

                if voice:
                    if not is_jarvis_running():
                        log("Trigger: voice 'Jarvis'")
                        launch_jarvis()
                    else:
                        log("Voice heard but JARVIS HUD already running.")

                if c_count > 0 and (time.time() - last_t) > MAX_TIME_BETWEEN_CLAPS:
                    with _lock:
                        _clap_count = 0

                    if c_count == 2:
                        if not is_jarvis_running():
                            log("Trigger: double clap")
                            launch_jarvis()
                        else:
                            log("Double clap — JARVIS HUD already running.")
                    elif c_count >= 3:
                        if not is_hand_cursor_control_running():
                            log("Trigger: triple clap (hand cursor control)")
                            launch_hand_cursor_control()
                        else:
                            log("Triple clap — hand cursor control already running.")
    finally:
        if porcupine is not None:
            porcupine.delete()


def main() -> None:
    load_env()

    if not acquire_singleton():
        return

    if not os.path.isfile(HUD_SCRIPT):
        log(f"ERROR: {HUD_SCRIPT} not found.")
        return

    if _python_launcher() is None:
        log(f"ERROR: Python interpreter not found in {os.path.join(PROJECT_DIR, '.venv', 'Scripts')}")
        log("Set up .venv first (see README), then restart the wake listener.")
        return

    log(f"=== Universal Listener {VERSION} ===")
    log(f"Launch target (voice / double clap): {HUD_SCRIPT}")
    log(f"Launch target (triple clap): {HAND_CURSOR_SCRIPT}")
    log(f"Log file: {LOG_FILE}")

    # Porcupine 1.x uses 16 kHz; 4.x exposes sample_rate on the instance
    sample_rate = 16000
    blocksize = 512
    try:
        import pvporcupine
        p = create_porcupine()
        sample_rate = p.sample_rate
        blocksize = p.frame_length
        p.delete()
    except Exception:
        pass

    try:
        run_clap_loop(sample_rate, blocksize)
    except KeyboardInterrupt:
        log("Stopped by user.")
    except Exception:
        log("FATAL: " + traceback.format_exc())
        raise


if __name__ == "__main__":
    main()
