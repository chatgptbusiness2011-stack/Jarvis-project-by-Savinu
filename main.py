"""
J.A.R.V.I.S. -- Just A Rather Very Intelligent System
Main entry point. Run this to start JARVIS.

Usage:
    python main.py              # GUI mode (default)
    python main.py --terminal   # Terminal mode
    python main.py --code       # Jarvis Code terminal agent
    python main.py --voice      # Add voice support
"""

import asyncio
import sys
import os
import tkinter as tk

# --- Windowed Mode Redirector ---
# In console=False mode (PyInstaller), sys.stdout/stderr are None.
# Many libs (tqdm, cv2, neonize) crash when trying to write to them.
class NullWriter:
    def write(self, arg): pass
    def flush(self): pass
    def isatty(self): return False

if sys.stdout is None:
    sys.stdout = NullWriter()
if sys.stderr is None:
    sys.stderr = NullWriter()

# Fix Windows console encoding for Unicode (if we have a console)
if sys.platform == "win32":
    if hasattr(sys.stdout, 'reconfigure'):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except:
            pass
    if hasattr(sys.stderr, 'reconfigure'):
        try:
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except:
            pass
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")

# --- Frozen (PyInstaller) Bootstrap ---
# When running as a PyInstaller bundle, we must resolve paths BEFORE any imports
# that depend on config or file paths.
if getattr(sys, 'frozen', False):
    # _MEIPASS is the temp extraction directory for bundled data
    _base = sys._MEIPASS
    sys.path.insert(0, _base)
    # The .exe's own directory is where writable data (data/, .env) lives
    _exe_dir = os.path.dirname(sys.executable)

    # Ensure shared project data/ exists (same folder for .exe and dev)
    from utils.paths import get_data_dir
    os.makedirs(get_data_dir(), exist_ok=True)
    
    # Copy .env to exe dir if it doesn't exist yet (first run)
    _env_src = os.path.join(_base, ".env")
    _env_dst = os.path.join(_exe_dir, ".env")
    if os.path.exists(_env_src) and not os.path.exists(_env_dst):
        import shutil
        shutil.copy2(_env_src, _env_dst)
    
    # Set working directory to exe directory so relative paths work
    os.chdir(_exe_dir)
else:
    _base = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, _base)


def check_env():
    """Check if the .env file exists and has keys configured."""
    from utils.paths import get_env_path, get_base_dir
    
    env_path = get_env_path()
    example_path = os.path.join(get_base_dir(), ".env.example")

    if not os.path.exists(env_path):
        print("\n[WARNING] No .env file found!")
        print(f"   Please create one by copying the example:")
        print(f"   copy .env.example .env")
        print(f"   Then fill in your API keys.\n")

        # Create .env from example if it doesn't exist
        if os.path.exists(example_path):
            import shutil
            shutil.copy(example_path, env_path)
            print("   [OK] Created .env from .env.example -- please edit it with your keys.\n")




async def main():
    """Start JARVIS."""
    # Check environment
    check_env()

    # Parse arguments
    use_code = "--code" in sys.argv or "--jarvis-code" in sys.argv or "--terminal-code" in sys.argv
    use_terminal = "--terminal" in sys.argv or "-t" in sys.argv or use_code
    use_voice = "--voice" in sys.argv or "-v" in sys.argv or True # Always enable voice by default as requested
    use_screenshare = "--screenshare" in sys.argv or "-s" in sys.argv
    use_gui = not use_terminal  # Default to GUI now that we're building it

    if use_code:
        from core.jarvis_code import JarvisCodeEngine
        from ui.terminal_code_hud import TerminalCodeHUD
        engine = JarvisCodeEngine()
        await TerminalCodeHUD(engine).run()
        await engine.cleanup()
        return

    from core.orchestrator import JarvisOrchestrator
    from ui.login_gui import LoginGUI

    # 1. Login/Signup Flow (Auto-login or Blocking GUI)
    if use_gui:
        from core.auth import auth_manager
        login_success = auth_manager.try_auto_login()
        
        if not login_success:
            def on_login():
                nonlocal login_success
                login_success = True
                
            try:
                login_app = LoginGUI(on_login)
                login_app.mainloop()
                try:
                    login_app.update_idletasks()
                    login_app.destroy()
                except:
                    pass
            except (Exception, tk.TclError):
                pass
        
        if not login_success:
            print("[STOP] Authentication failed or cancelled. Exiting.")
            return

    # 2. Initialize JARVIS
    jarvis = JarvisOrchestrator()

    try:
        await jarvis.run(use_voice=use_voice, use_gui=use_gui, use_screenshare=use_screenshare)
    except KeyboardInterrupt:
        print("\n\n[STOP] JARVIS interrupted. Shutting down gracefully...")
        await jarvis._shutdown()
    except Exception as e:
        print(f"\n[ERROR] Fatal error: {e}")
        raise


if __name__ == "__main__":
    # Handle Windows event loop policy
    if sys.platform == "win32":
        # ProactorEventLoop is REQUIRED for Playwright subprocesses on Windows
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n[STOP] JARVIS terminated.")

