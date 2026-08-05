"""
JARVIS Agent — Path Resolution Utility
Handles correct path resolution for both development mode and PyInstaller frozen bundles.
"""

import os
import sys


def get_base_dir() -> str:
    """
    Returns the base directory where JARVIS project files live.

    In development: the project root directory (where main.py is).
    In frozen (PyInstaller): sys._MEIPASS (bundled read-only assets).
    """
    if getattr(sys, "frozen", False):
        return sys._MEIPASS
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def get_project_root() -> str:
    """Project root (parent of dist/JARVIS when running the in-tree .exe build)."""
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(sys.executable)
        # .../AGENT FROM SCRATCH/dist/JARVIS/JARVIS.exe -> project root
        return os.path.abspath(os.path.join(exe_dir, "..", ".."))
    return get_base_dir()


def get_data_dir() -> str:
    """
    Writable directory for users, session, memory, uploads.

    Uses a single shared folder when the .exe lives under dist/JARVIS in the project
    (so dev and .exe share data/users/). Otherwise uses data/ beside the .exe.
    """
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(sys.executable)
        project_data = os.path.join(get_project_root(), "data")
        if os.path.isdir(project_data):
            data_dir = project_data
        else:
            data_dir = os.path.join(exe_dir, "data")
    else:
        data_dir = os.path.join(get_base_dir(), "data")

    os.makedirs(data_dir, exist_ok=True)
    return data_dir


def get_resource_path(relative_path: str) -> str:
    """Resolve a path to a bundled resource file (read-only)."""
    return os.path.join(get_base_dir(), relative_path)


def get_env_path() -> str:
    """Path to .env (beside .exe in frozen mode, else project root)."""
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(sys.executable)
        env_beside_exe = os.path.join(exe_dir, ".env")
        if os.path.exists(env_beside_exe):
            return env_beside_exe
    return os.path.join(get_base_dir(), ".env")


def is_frozen() -> bool:
    return getattr(sys, "frozen", False)
