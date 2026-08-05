"""
Proactive intelligence layer for JARVIS.

This module turns stored routines into startup proposals and confirmed
multi-step actions. It keeps account-level actions gated while allowing
safe prep work to happen quickly after user confirmation.
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass
from typing import Any

from skills.base_skill import SkillResult
from utils.logger import get_logger

log = get_logger(__name__)


@dataclass
class RoutineProposal:
    routine: dict[str, Any]
    message: str


class ProactiveRoutineEngine:
    """Detects, proposes, and executes user routines."""

    AFFIRMATIVE = {
        "yes",
        "y",
        "ready",
        "start",
        "go",
        "do it",
        "proceed",
        "run it",
        "launch",
        "begin",
        "sure",
        "ok",
        "okay",
    }
    DECLINE = {"no", "n", "not now", "skip", "later", "cancel", "stop"}

    def __init__(self, orchestrator):
        self.orchestrator = orchestrator

    def build_startup_proposal(self) -> RoutineProposal | None:
        """Return the best matching startup routine proposal, if any."""
        routines = self._get_routines()
        candidates = [r for r in routines if self._matches_startup(r)]
        if not candidates:
            return None

        routine = candidates[0]
        message = self._format_proposal(routine)
        return RoutineProposal(routine=routine, message=message)

    def is_affirmative(self, user_message: str, routine: dict[str, Any] | None) -> bool:
        if not routine:
            return False
        text = user_message.strip().lower()
        if text in self.AFFIRMATIVE:
            return True
        if any(token in text for token in self.AFFIRMATIVE) and self._mentions_routine(text, routine):
            return True
        return False

    def is_decline(self, user_message: str) -> bool:
        return user_message.strip().lower() in self.DECLINE

    async def run_routine(self, routine: dict[str, Any], ui=None) -> str:
        """Execute confirmed safe routine steps and return a concise summary."""
        name = routine.get("name", "routine")
        steps = routine.get("steps", [])
        completed: list[str] = []
        failed: list[str] = []

        await self._progress(ui, f"Starting routine: {name}")

        for step in steps:
            # Resolve the step kind — support both 'kind' and 'action' keys
            kind = step.get("kind") or step.get("action")
            label = step.get("label") or step.get("name") or step.get("app_name") or kind or "step"

            if step.get("requires_confirmation"):
                continue

            await self.orchestrator._speak_if_voice(self._spoken_step_start(step))
            result = await self._execute_step(kind, step, ui)
            if result.success:
                completed.append(label)
                await self.orchestrator._speak_if_voice(self._spoken_step_result(step, result))
            else:
                failed.append(label)

        self._log_routine_run(name, completed, failed)

        if completed:
            return f"Done. Launched: {', '.join(completed)}."
        return f"Routine {name} had no actionable steps."

    def _spoken_step_start(self, step: dict[str, Any]) -> str:
        kind = step.get("kind")
        label = step.get("label") or step.get("name") or "that step"
        if kind == "open_app":
            return f"Starting {label}."
        if kind == "open_url":
            return f"Opening {label} in the browser."
        if kind == "search_web":
            return f"Checking the latest signals for {label}."
        if kind == "coach_tip":
            return ""
        return f"Working on {label}."

    def _spoken_step_result(self, step: dict[str, Any], result: SkillResult) -> str:
        kind = step.get("kind")
        if kind == "search_web":
            headline = self.orchestrator._extract_first_search_headline(result.data)
            if headline:
                return f"Sir, this looks relevant right now: {headline}."
            return "I have the trend context ready."
        if kind == "coach_tip":
            return result.data
        return ""

    async def _execute_step(self, kind: str | None, step: dict[str, Any], ui=None) -> SkillResult:
        # Resolve kind from both 'kind' and 'action' fields
        kind = kind or step.get("action") or step.get("kind")

        if kind == "open_app":
            return await self._execute_skill(
                "open_app",
                {
                    "app_name": step.get("app_name", ""),
                    "action": "launch",
                },
                ui,
            )

        if kind == "open_url":
            return await self._execute_skill(
                "open_app", {"app_name": step.get("url", ""), "action": "launch"},
                ui,
            )

        if kind == "search_web":
            return await self._execute_skill(
                "default_web_search",
                {
                    "action": "search",
                    "query": step.get("query", ""),
                    "num_results": int(step.get("num_results", 5)),
                    "search_depth": step.get("search_depth", "basic"),
                },
                ui,
            )

        if kind == "coach_tip":
            return SkillResult(success=True, data=step.get("message", ""))

        if kind == "play":
            # Handle play actions (e.g. Spotify playlist) via open_app skill
            app = step.get("app_name", "spotify")
            return await self._execute_skill(
                "open_app",
                {"app_name": app, "action": "shortcut", "value": "play pause"},
                ui,
            )

        # Fallback: Try to execute as a general skill if the kind matches a registered skill
        if kind and kind in self.orchestrator.skills:
            skill_args = {k: v for k, v in step.items() if k not in ("kind", "action", "label", "name", "requires_confirmation")}
            return await self._execute_skill(kind, skill_args, ui)

        # Last resort: if step has an app_name, try launching it
        if step.get("app_name"):
            return await self._execute_skill(
                "open_app",
                {"app_name": step["app_name"], "action": "launch"},
                ui,
            )

        return SkillResult(success=False, data="", error=f"Unrecognized step: {kind}")

    async def _execute_skill(self, skill_name: str, args: dict[str, Any], ui=None) -> SkillResult:
        if ui and hasattr(ui, "show_skill_execution"):
            ui.show_skill_execution(skill_name, args)

        async def progress(status: str):
            await self._progress(ui, status)

        return await self.orchestrator._execute_skill(
            skill_name,
            args,
            progress_callback=progress,
        )

    async def _progress(self, ui, status: str):
        if ui and hasattr(ui, "add_thinking_step"):
            ui.add_thinking_step(status)
        if ui and hasattr(ui, "set_status"):
            ui.set_status(status)

    def _get_routines(self) -> list[dict[str, Any]]:
        manager = getattr(self.orchestrator.brain.memory, "manager", None)
        if not manager:
            return []
        return manager.procedural_data.get("routines", [])

    def _matches_startup(self, routine: dict[str, Any]) -> bool:
        trigger = str(routine.get("trigger", "")).lower()
        triggers = {str(t).lower() for t in routine.get("triggers", [])}
        now = _dt.datetime.now()

        if trigger in {"startup", "session_start", "morning_startup"}:
            return True
        if "startup" in triggers or "session_start" in triggers:
            return True
        if "morning_startup" in triggers and 5 <= now.hour < 12:
            return True
        return False

    def _format_proposal(self, routine: dict[str, Any]) -> str:
        name = routine.get("name", "your routine")
        description = routine.get("description", "I found a saved workflow for this session.")
        outcome = routine.get("user_goal", "get you ready faster")
        safe_steps = [
            s.get("label") or s.get("name") or s.get("kind", "step")
            for s in routine.get("steps", [])
            if not s.get("requires_confirmation")
        ]
        gated_steps = [
            s.get("label") or s.get("name") or s.get("kind", "step")
            for s in routine.get("steps", [])
            if s.get("requires_confirmation")
        ]

        lines = [
            f"Ready for {name}?",
            f"{description} The goal is to {outcome}.",
        ]
        if safe_steps:
            lines.append("I can prepare now: " + "; ".join(safe_steps[:5]) + ".")
        if gated_steps:
            lines.append("I will pause before: " + "; ".join(gated_steps[:3]) + ".")
        lines.append("Reply 'ready' to start, or 'skip' to continue normally.")
        return "\n".join(lines)

    def _mentions_routine(self, text: str, routine: dict[str, Any]) -> bool:
        name = str(routine.get("name", "")).lower()
        if name and any(part for part in name.split() if len(part) > 3 and part in text):
            return True
        return "routine" in text or "setup" in text

    def _compact_result(self, label: str, data: str) -> str:
        clean = " ".join(str(data).split())
        if len(clean) > 240:
            clean = clean[:237].rstrip() + "..."
        return f"{label}: {clean}"

    def _log_routine_run(self, name: str, completed: list[str], skipped: list[str]):
        manager = getattr(self.orchestrator.brain.memory, "manager", None)
        if not manager:
            return
        outcome = "success" if completed and not skipped else "partial"
        manager.log_episode(
            "routine",
            f"{name}; completed={completed or ['none']}; paused_or_failed={skipped or ['none']}",
            outcome=outcome,
        )
