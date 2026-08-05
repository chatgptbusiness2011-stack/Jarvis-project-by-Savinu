"""
One-time microphone test for JARVIS wake commands.
Run this BEFORE the wake listener — Windows will ask for mic permission.
Look for "Python" in Settings, NOT "JARVIS.exe".
"""

import sys
import time

import numpy as np
import sounddevice as sd

DURATION_SEC = 5


def main() -> int:
    print("=" * 50)
    print("  JARVIS Microphone Test")
    print("=" * 50)
    print()
    print("IMPORTANT: The wake listener uses PYTHON, not JARVIS.exe.")
    print("After this test, allow microphone for 'Python' in Windows Settings.")
    print()

    try:
        default_in, _ = sd.default.device
        device = int(default_in) if default_in is not None and int(default_in) >= 0 else None
    except Exception:
        device = None

    if device is None:
        for i, dev in enumerate(sd.query_devices()):
            if dev.get("max_input_channels", 0) > 0:
                device = i
                break

    if device is None:
        print("[ERROR] No microphone found.")
        return 1

    info = sd.query_devices(device)
    print(f"Using mic [{device}]: {info['name']}")
    print()
    print(f"Listening for {DURATION_SEC} seconds — clap twice or say 'Jarvis'...")
    print()

    peaks = []
    sample_rate = 16000
    block = 512

    def callback(indata, frames, time_info, status):
        if status:
            print(f"  audio status: {status}")
        peak = float(np.max(np.abs(indata))) / 32768.0
        peaks.append(peak)
        bar = "#" * min(40, int(peak * 80))
        print(f"\r  level: {peak:5.3f}  {bar:<40}", end="", flush=True)

    try:
        with sd.InputStream(
            device=device,
            samplerate=sample_rate,
            channels=1,
            dtype="int16",
            blocksize=block,
            callback=callback,
        ):
            time.sleep(DURATION_SEC)
    except Exception as e:
        print()
        print(f"[ERROR] Microphone blocked or unavailable: {e}")
        print()
        print("Fix:")
        print("  1. Run: open_microphone_settings.bat")
        print("  2. Turn ON 'Microphone access'")
        print("  3. Turn ON 'Let desktop apps access your microphone'")
        print("  4. Enable Python if it appears in the list")
        return 1

    print()
    print()
    if not peaks:
        print("[ERROR] No audio received.")
        return 1

    max_peak = max(peaks)
    avg_peak = sum(peaks) / len(peaks)
    print(f"Max level: {max_peak:.3f}  (claps usually > 0.25)")
    print(f"Avg level: {avg_peak:.3f}")

    if max_peak < 0.02:
        print()
        print("[WARN] Very quiet — check mic mute, wrong input device, or permissions.")
        return 1

    print()
    print("[OK] Microphone is working. Now run: start_wake_listener.bat")
    return 0


if __name__ == "__main__":
    sys.exit(main())
