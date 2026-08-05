"""
HyperFrames Helper Layer
Manages the hyperframes-project directory: composition files, rendering,
progress parsing, and saving finished videos to the user's library.

HyperFrames (by HeyGen, Apache 2.0) renders plain HTML/CSS/JS compositions
into deterministic MP4s via headless Chrome + FFmpeg.
"""

import os
import re
import json
import glob
import shutil
import asyncio
from datetime import datetime

from utils.logger import get_logger
from utils.paths import get_base_dir

log = get_logger(__name__)

# Pinned CLI version (matches hyperframes-project/package.json scripts)
HYPERFRAMES_VERSION = "0.7.62"

# Resolution presets supported by `hyperframes render --resolution`
RESOLUTION_PRESETS = {
    "landscape":    (1920, 1080),
    "portrait":     (1080, 1920),
    "square":       (1080, 1080),
    "landscape-4k": (3840, 2160),
    "portrait-4k":  (2160, 3840),
    "square-4k":    (2160, 2160),
}


class HyperframesHelper:
    def __init__(self, project_path="hyperframes-project"):
        self.project_path = os.path.abspath(os.path.join(get_base_dir(), project_path)) \
            if not os.path.isabs(project_path) else project_path
        self.compositions_path = os.path.join(self.project_path, "compositions")
        self.assets_path = os.path.join(self.project_path, "assets")
        self.renders_path = os.path.join(self.project_path, "renders")
        # Library folders where finished videos are auto-saved for the user
        self.library_path = os.path.join(get_base_dir(), "Videos")
        self.user_library_path = os.path.join(
            os.path.expanduser("~"), "Videos", "JARVIS"
        )

    def ensure_project(self):
        """Make sure the hyperframes project scaffold exists (idempotent)."""
        os.makedirs(self.compositions_path, exist_ok=True)
        os.makedirs(self.assets_path, exist_ok=True)
        os.makedirs(self.renders_path, exist_ok=True)
        pkg = os.path.join(self.project_path, "package.json")
        if not os.path.exists(pkg):
            with open(pkg, "w", encoding="utf-8") as f:
                json.dump({
                    "name": "hyperframes-project",
                    "private": True,
                    "type": "module",
                    "scripts": {
                        "dev": f"npx --yes hyperframes@{HYPERFRAMES_VERSION} preview",
                        "check": f"npx --yes hyperframes@{HYPERFRAMES_VERSION} check",
                        "render": f"npx --yes hyperframes@{HYPERFRAMES_VERSION} render",
                    },
                }, f, indent=2)
        cfg = os.path.join(self.project_path, "hyperframes.json")
        if not os.path.exists(cfg):
            with open(cfg, "w", encoding="utf-8") as f:
                json.dump({
                    "registry": "https://raw.githubusercontent.com/heygen-com/hyperframes/main/registry",
                    "paths": {
                        "blocks": "compositions",
                        "components": "compositions/components",
                        "assets": "assets",
                    },
                    "media": {"autoProxy": True},
                }, f, indent=2)

    # ── Composition file management ──────────────────────────────────────

    def composition_path(self, name: str) -> str:
        return os.path.join(self.compositions_path, f"{name}.html")

    def composition_exists(self, name: str) -> bool:
        return os.path.exists(self.composition_path(name))

    def list_compositions(self) -> list:
        return sorted(
            os.path.basename(p)[:-5]
            for p in glob.glob(os.path.join(self.compositions_path, "*.html"))
        )

    def write_composition(self, name: str, html: str) -> str:
        self.ensure_project()
        path = self.composition_path(name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        return path

    def read_composition(self, name: str) -> str:
        with open(self.composition_path(name), "r", encoding="utf-8") as f:
            return f.read()

    # ── Per-video metadata (used by edit_video / voiceover edits) ────────

    def meta_path(self, name: str) -> str:
        return os.path.join(self.compositions_path, f"{name}.meta.json")

    def save_meta(self, name: str, meta: dict):
        meta["updated_at"] = datetime.now().isoformat()
        with open(self.meta_path(name), "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2)

    def load_meta(self, name: str) -> dict:
        try:
            with open(self.meta_path(name), "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    # ── Asset management ─────────────────────────────────────────────────

    def add_asset(self, src_path: str, filename: str = None) -> str:
        """Copy a local file (audio/image/video) into the project assets dir.
        Returns the relative path to reference from compositions."""
        self.ensure_project()
        filename = filename or os.path.basename(src_path)
        dest = os.path.join(self.assets_path, filename)
        if os.path.abspath(src_path) != os.path.abspath(dest):
            shutil.copy2(src_path, dest)
        return f"../assets/{filename}"

    # ── Rendering ────────────────────────────────────────────────────────

    @staticmethod
    def nearest_resolution(width: int, height: int):
        """Map an arbitrary requested size to the closest supported preset."""
        if not width or not height:
            return "landscape", RESOLUTION_PRESETS["landscape"]
        ratio = width / height
        if ratio > 1.4:
            key = "landscape-4k" if width > 2400 else "landscape"
        elif ratio < 0.72:
            key = "portrait-4k" if height > 2400 else "portrait"
        else:
            key = "square-4k" if width > 1600 else "square"
        return key, RESOLUTION_PRESETS[key]

    async def render(self, name: str, output_name: str = None,
                     resolution: str = None, quality: str = "standard",
                     progress_callback=None, timeout: float = 1500.0) -> str:
        """Render compositions/<name>.html to MP4. Returns the absolute output
        path on success, or None. progress_callback receives (percent, label)."""
        self.ensure_project()
        output_name = output_name or f"{name}.mp4"
        rel_out = f"renders/{output_name}"

        cmd = (
            f'npx --yes hyperframes@{HYPERFRAMES_VERSION} render '
            f'-c compositions/{name}.html -o "{rel_out}" --quality {quality}'
        )
        if resolution:
            cmd += f" --resolution {resolution}"

        log.info(f"[HyperFrames] {cmd}")
        env = os.environ.copy()
        # C: is chronically tight on this machine — keep heavy frame caches on
        # D: when it exists so renders don't fail the disk-space preflight.
        if "HYPERFRAMES_EXTRACT_CACHE_DIR" not in env and os.path.isdir("D:\\"):
            cache_dir = "D:\\hyperframes-cache"
            try:
                os.makedirs(cache_dir, exist_ok=True)
                env["HYPERFRAMES_EXTRACT_CACHE_DIR"] = cache_dir
            except Exception:
                pass
        proc = await asyncio.create_subprocess_shell(
            cmd,
            cwd=self.project_path,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=env,
        )

        last_pct = 0.0
        tail = []

        async def _pump():
            nonlocal last_pct
            while True:
                line = await proc.stdout.readline()
                if not line:
                    break
                text = line.decode("utf-8", errors="replace").strip()
                if not text:
                    continue
                tail.append(text)
                if len(tail) > 40:
                    tail.pop(0)
                log.info(f"[HyperFrames] {text}")
                # Parse "37%" or "frame 45/300" style progress from CLI output
                pct = None
                m = re.search(r"(\d{1,3})\s?%", text)
                if m:
                    pct = float(m.group(1))
                else:
                    m = re.search(r"(?:frame|frames)\D{0,4}(\d+)\s*/\s*(\d+)", text, re.I)
                    if m and int(m.group(2)) > 0:
                        pct = 100.0 * int(m.group(1)) / int(m.group(2))
                if pct is not None and pct > last_pct and progress_callback:
                    last_pct = min(pct, 99.0)
                    try:
                        await progress_callback(last_pct, text[:80])
                    except Exception:
                        pass

        try:
            await asyncio.wait_for(_pump(), timeout=timeout)
            await proc.wait()
        except asyncio.TimeoutError:
            log.error(f"[HyperFrames] Render timed out after {timeout}s")
            try:
                proc.kill()
            except Exception:
                pass
            return None

        out_path = os.path.join(self.project_path, "renders", output_name)
        if proc.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 1000:
            log.info(f"[HyperFrames] Render complete: {out_path}")
            return out_path
        log.error(f"[HyperFrames] Render failed (code {proc.returncode}). Tail:\n" + "\n".join(tail[-12:]))
        return None

    # ── Library (auto-save finished videos on the user's device) ─────────

    def save_to_library(self, video_path: str, name: str) -> dict:
        """Copy a rendered video into the project Videos folder (served to the
        GUI) and the user's ~/Videos/JARVIS folder. Returns paths + serve URL."""
        result = {"library_path": None, "user_path": None, "filename": None}
        if not video_path or not os.path.exists(video_path):
            return result
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{name}_{stamp}.mp4"
        try:
            os.makedirs(self.library_path, exist_ok=True)
            lib = os.path.join(self.library_path, filename)
            shutil.copy2(video_path, lib)
            result["library_path"] = lib
            result["filename"] = filename
        except Exception as e:
            log.warning(f"Could not save video to project library: {e}")
        try:
            os.makedirs(self.user_library_path, exist_ok=True)
            usr = os.path.join(self.user_library_path, filename)
            shutil.copy2(video_path, usr)
            result["user_path"] = usr
        except Exception as e:
            log.warning(f"Could not save video to user Videos folder: {e}")
        return result


hyperframes_helper = HyperframesHelper()
