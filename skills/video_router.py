"""
Video Router Skill — the single `create_video` entry point.

When JARVIS decides a video is needed, this skill pops up a chooser in the
HUD (Remotion vs HyperFrames), then dispatches to the chosen engine while
driving the HUD's top progress bar from 0 → 100%.

If the user already named an engine ("use hyperframes"), the brain passes
`engine` and the popup is skipped. If no HUD is connected or the user
doesn't answer within 60s, HyperFrames is used by default.
"""

import re
import asyncio

from skills.base_skill import BaseSkill, SkillResult
from skills.remotion_skill import RemotionSkill
from skills.hyperframes_skill import HyperframesSkill, emit_progress
from utils.logger import get_logger

log = get_logger(__name__)

ENGINE_OPTIONS = [
    {"value": "hyperframes",
     "label": "HyperFrames",
     "desc": "HTML/GSAP motion graphics · any size · voiceover · editable"},
    {"value": "remotion",
     "label": "Remotion",
     "desc": "React-based renderer · 5-agent pipeline · research-first flow"},
]


class VideoRouterSkill(BaseSkill):
    name = "create_video"
    description = (
        "Create a professional custom video/animation. Performs research (web "
        "search), gathers assets, optionally generates a realistic Gemini TTS "
        "voiceover, renders the video, previews it in the HUD and saves it to "
        "the user's device. The user is asked in the GUI whether to use the "
        "Remotion or HyperFrames engine (unless 'engine' is specified)."
    )
    timeout = 3600.0

    def __init__(self):
        self.remotion = RemotionSkill()
        self.hyperframes = HyperframesSkill()

    def get_tool_definition(self):
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "video_prompt": {
                            "type": "string",
                            "description": "Detailed description of the video content/topic/style."
                        },
                        "composition_name": {
                            "type": "string",
                            "description": "Unique kebab-case name for the video (e.g. 'spacex-launch-promo')."
                        },
                        "duration_in_seconds": {
                            "type": "number",
                            "description": "Desired length in seconds (default 15)."
                        },
                        "width": {
                            "type": "number",
                            "description": "Video width in px (default 1920). Any size works with HyperFrames."
                        },
                        "height": {
                            "type": "number",
                            "description": "Video height in px (default 1080; use 1080x1920 for vertical)."
                        },
                        "voiceover_text": {
                            "type": "string",
                            "description": "Exact narration to speak (Gemini TTS). Omit for none."
                        },
                        "auto_voiceover": {
                            "type": "string", "enum": ["true", "false"],
                            "description": "'true' → JARVIS writes and voices the narration itself."
                        },
                        "engine": {
                            "type": "string", "enum": ["remotion", "hyperframes"],
                            "description": "ONLY set this if the user explicitly named an engine. Otherwise omit — the user is asked via a GUI popup."
                        },
                        "resume": {
                            "type": "string", "enum": ["true", "false"],
                            "description": "Remotion only: 'true' to continue a paused research→render flow (user said GO/Render)."
                        }
                    },
                    "required": ["video_prompt", "composition_name"]
                }
            }
        }

    async def execute(self, video_prompt: str, composition_name: str,
                      duration_in_seconds=None, width=None, height=None,
                      voiceover_text: str = None, auto_voiceover: str = "false",
                      engine: str = None, resume: str = "false",
                      progress_callback=None, **kwargs) -> SkillResult:

        composition_name = re.sub(r"[^a-zA-Z0-9_-]", "-", str(composition_name)).strip("-") or "jarvis-video"

        # A resumed flow is always Remotion (its two-stage research→render design)
        if str(resume).lower() == "true":
            engine = "remotion"

        # ── Ask the user which engine to use (GUI popup) ─────────────────
        if engine not in ("remotion", "hyperframes"):
            try:
                from core.web_server import request_choice
                engine = await request_choice(
                    text=f'Which engine should generate "{video_prompt[:80]}"?',
                    options=ENGINE_OPTIONS,
                    default="hyperframes",
                    timeout=60.0,
                )
            except Exception as e:
                log.warning(f"Engine choice popup unavailable ({e}) — defaulting to HyperFrames.")
                engine = "hyperframes"
        log.info(f"[VideoRouter] Engine selected: {engine}")
        await emit_progress(1, f"Engine: {engine.title()} — starting...", engine)

        # ── Dispatch ─────────────────────────────────────────────────────
        if engine == "remotion":
            return await self._run_remotion(
                video_prompt, composition_name, duration_in_seconds,
                voiceover_text, resume, progress_callback)

        result = await self.hyperframes.execute(
            video_prompt=video_prompt,
            video_name=composition_name,
            duration_in_seconds=duration_in_seconds,
            width=width, height=height,
            voiceover_text=voiceover_text,
            auto_voiceover=auto_voiceover,
            progress_callback=progress_callback,
        )
        return result

    # ── Remotion with progress-bar adaptation ────────────────────────────

    async def _run_remotion(self, video_prompt, composition_name,
                            duration_in_seconds, voiceover_text, resume,
                            progress_callback):
        """Run the existing Remotion pipeline while translating its text
        statuses into HUD progress-bar percentages."""
        state = {"pct": 2.0}
        stage_hints = [
            (r"research|Planning|Searching|Extracting", 5, 22),
            (r"stock|logo|music|voiceover|images", 22, 30),
            (r"pipeline|Agents?|skeleton|Merging|Design|Integrating|Validating", 30, 55),
            (r"render|Rendering|Frame|encode", 55, 95),
        ]

        async def wrapped(status_text):
            text = str(status_text)
            pct = None
            m = re.search(r"Rendered\s+(\d+)\s*/\s*(\d+)", text)
            if m and int(m.group(2)) > 0:
                pct = 55 + (int(m.group(1)) / int(m.group(2))) * 40
            else:
                m = re.search(r"(\d{1,3})\s?%", text)
                if m:
                    pct = 55 + float(m.group(1)) * 0.40
                else:
                    for pattern, lo, hi in stage_hints:
                        if re.search(pattern, text, re.I):
                            pct = min(max(state["pct"] + 2.0, lo), hi)
                            break
            if pct is not None and pct > state["pct"]:
                state["pct"] = min(pct, 99.0)
            await emit_progress(state["pct"], text[:80], "remotion")
            if progress_callback:
                try:
                    r = progress_callback(text)
                    if asyncio.iscoroutine(r):
                        await r
                except Exception:
                    pass

        result = await self.remotion.execute(
            video_prompt=video_prompt,
            composition_name=composition_name,
            resume=resume,
            duration_in_seconds=duration_in_seconds,
            voiceover_text=voiceover_text,
            progress_callback=wrapped,
        )

        # Completed render → save to library + preview in HUD like HyperFrames
        if result.success and result.metadata.get("video_path"):
            from utils.hyperframes_helper import hyperframes_helper
            from skills.hyperframes_skill import emit_video_ready
            saved = hyperframes_helper.save_to_library(
                result.metadata["video_path"], composition_name)
            await emit_progress(100, "✅ Video complete!", "remotion")
            if saved.get("filename"):
                await emit_video_ready(saved["filename"],
                                       saved.get("user_path") or saved.get("library_path") or result.metadata["video_path"],
                                       composition_name)
                result.metadata.update(saved)
                result.data += (f"\n**Saved to your device**: "
                                f"{saved.get('user_path') or saved.get('library_path')}")
        elif result.metadata.get("paused"):
            # Research stage finished — bar rests at 25% awaiting "GO"
            await emit_progress(25, "🕐 Research done — awaiting your GO to render", "remotion")
        return result

    async def cleanup(self):
        await self.remotion.cleanup()
        await self.hyperframes.cleanup()
