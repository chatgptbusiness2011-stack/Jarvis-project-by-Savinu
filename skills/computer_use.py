"""
Computer-Use Skill — exposes JARVIS's desktop control to the brain.

When the user asks JARVIS to *do* something on the computer (open apps, click
around, fill forms, operate any program), the brain calls this skill. It hands
the goal to the ComputerAgent, which looks at the screen and drives the mouse
and keyboard until the task is done, asking permission before sensitive steps.
"""

from skills.base_skill import BaseSkill, SkillResult
from utils.logger import get_logger

log = get_logger(__name__)


class ComputerUseSkill(BaseSkill):
    @property
    def name(self) -> str:
        return "control_computer"

    @property
    def description(self) -> str:
        return (
            "Take direct control of the user's computer to accomplish a task the way a human "
            "would — moving the mouse, clicking buttons, typing, using keyboard shortcuts, "
            "navigating any application or website on screen. Use this whenever the user asks "
            "JARVIS to actually DO something on their PC (e.g. 'open Spotify and play jazz', "
            "'fill this form', 'find X in the settings and turn it on', 'reply to this email'). "
            "JARVIS automatically asks for confirmation before destructive or sensitive actions."
        )

    def get_tool_definition(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "task": {
                            "type": "string",
                            "description": "The full goal to accomplish on the computer, in plain language, including any specifics the user gave.",
                        },
                        "max_steps": {
                            "type": "integer",
                            "description": "Optional safety cap on UI actions (default 25).",
                        },
                    },
                    "required": ["task"],
                },
            },
        }

    async def execute(self, task: str, max_steps: int = 25, progress_callback=None) -> SkillResult:
        from core.computer_agent import computer_agent

        try:
            from core.web_server import broadcast_chat
        except Exception:
            broadcast_chat = None

        async def on_event(kind: str, text: str):
            if progress_callback:
                try:
                    progress_callback(text)
                except Exception:
                    pass
            if broadcast_chat:
                # stream the agent's reasoning into the HUD process log
                ev = "think" if kind in ("step", "status", "await_confirm") else "think"
                try:
                    await broadcast_chat({"type": ev, "content": f"[CONTROL] {text}"})
                except Exception:
                    pass

        try:
            summary = await computer_agent.run(task, max_steps=max_steps, on_event=on_event)
            return SkillResult(success=True, data=summary)
        except Exception as e:
            log.error(f"control_computer failed: {e}")
            return SkillResult(success=False, data="", error=str(e))
