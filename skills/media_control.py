"""
JARVIS Agent — Media Control Skill
Controls music and video playback using global media keys.
"""

import asyncio
from skills.base_skill import BaseSkill, SkillResult
from utils.logger import get_logger

try:
    import pyautogui
    PYAUTOGUI_AVAILABLE = True
except ImportError:
    PYAUTOGUI_AVAILABLE = False

log = get_logger(__name__)

class MediaControlSkill(BaseSkill):
    """Skill to control media playback."""

    @property
    def name(self) -> str:
        return "media_control"

    @property
    def description(self) -> str:
        return "Control media playback (Spotify, YouTube, etc.). Actions: play_pause, next, previous."

    def get_tool_definition(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {
                            "type": "string",
                            "enum": ["play_pause", "next", "previous"],
                            "description": "The media action to perform.",
                        }
                    },
                    "required": ["action"],
                },
            },
        }

    async def execute(self, action: str, progress_callback=None) -> SkillResult:
        """Execute the requested media action."""
        if not PYAUTOGUI_AVAILABLE:
            return SkillResult(success=False, data="", error="pyautogui not installed.")

        key_map = {
            "play_pause": "playpause",
            "next": "nexttrack",
            "previous": "prevtrack"
        }

        key = key_map.get(action)
        if not key:
            return SkillResult(success=False, data="", error=f"Unknown action: {action}")

        try:
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, lambda: pyautogui.press(key))
            
            action_display = action.replace("_", " ").title()
            return SkillResult(
                success=True, 
                data=f"Performed media action: {action_display}",
                notification=f"Media: {action_display}"
            )
        except Exception as e:
            return SkillResult(success=False, data="", error=str(e))
