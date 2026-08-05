"""
JARVIS Agent — Base Skill
Abstract base class for all JARVIS skills.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class SkillResult:
    """Standard result format returned by all skills."""
    success: bool
    data: str
    error: str | None = None
    notification: str | None = None
    metadata: dict = field(default_factory=dict)

    def to_string(self) -> str:
        """Convert to a string suitable for sending back to the LLM."""
        if self.success:
            return self.data
        else:
            return f"ERROR: {self.error or 'Unknown error occurred.'}\n{self.data}"


class BaseSkill(ABC):
    """Abstract base class for JARVIS skills."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Unique name of the skill (matches tool function name)."""
        ...

    @property
    @abstractmethod
    def description(self) -> str:
        """Human-readable description of what this skill does."""
        ...

    @abstractmethod
    async def execute(self, progress_callback=None, **kwargs) -> SkillResult:
        """
        Execute the skill with the given arguments.

        Args:
            progress_callback: Optional callback for real-time status updates.
            **kwargs: Arguments from the LLM tool call.

        Returns:
            SkillResult with success status and data.
        """
        ...

    async def cleanup(self):
        """Optional cleanup when JARVIS shuts down."""
        pass
