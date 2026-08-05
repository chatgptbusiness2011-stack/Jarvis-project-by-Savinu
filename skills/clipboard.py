"""
JARVIS Agent — Clipboard Skill
Allows JARVIS to read from and write to the system clipboard.
"""

import asyncio
from skills.base_skill import BaseSkill, SkillResult
from utils.logger import get_logger

try:
    import pyperclip
    PYPERCLIP_AVAILABLE = True
except ImportError:
    PYPERCLIP_AVAILABLE = False

log = get_logger(__name__)

class ClipboardSkill(BaseSkill):
    """Skill to interact with the system clipboard."""

    @property
    def name(self) -> str:
        return "clipboard"

    @property
    def description(self) -> str:
        return "Read from or write to the system clipboard. Actions: copy, read."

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
                            "enum": ["copy", "read"],
                            "description": "Select 'copy' to write text to clipboard, or 'read' to get current clipboard text.",
                        },
                        "text": {
                            "type": "string",
                            "description": "The text to copy (required only for 'copy' action)."
                        }
                    },
                    "required": ["action"],
                },
            },
        }

    async def execute(self, action: str, text: str = "", progress_callback=None) -> SkillResult:
        """Execute clipboard actions."""
        if not PYPERCLIP_AVAILABLE:
            return SkillResult(success=False, data="", error="pyperclip not installed.")

        try:
            loop = asyncio.get_event_loop()
            
            if action == "copy":
                if not text:
                    return SkillResult(success=False, data="", error="No text provided to copy.")
                await loop.run_in_executor(None, lambda: pyperclip.copy(text))
                return SkillResult(
                    success=True, 
                    data=f"Text copied to clipboard: {text[:50]}{'...' if len(text) > 50 else ''}",
                    notification="Copied to Clipboard"
                )
            
            elif action == "read":
                content = await loop.run_in_executor(None, pyperclip.paste)
                return SkillResult(
                    success=True, 
                    data=f"Clipboard content: {content}",
                    notification="Read Clipboard"
                )
            
            else:
                return SkillResult(success=False, data="", error=f"Unknown action: {action}")
                
        except Exception as e:
            return SkillResult(success=False, data="", error=str(e))
