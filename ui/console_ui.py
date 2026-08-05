"""
JARVIS Agent - Console UI
Modern terminal interface for normal JARVIS text mode.
"""

from __future__ import annotations

import asyncio
import os
import sys
import threading
import time
from contextlib import suppress
from datetime import datetime
from typing import Optional

# Force UTF-8 on Windows when a real console is present.
if sys.platform == "win32":
    with suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")

from rich import box
from rich.align import Align
from rich.console import Console, Group
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

console = Console(force_terminal=True, force_jupyter=False)

CYAN = "#38BDF8"
BLUE = "#2563EB"
GREEN = "#22C55E"
GOLD = "#F59E0B"
MUTED = "#64748B"
RED = "#EF4444"
TEXT = "#E5E7EB"

JARVIS_LOGO = r"""
       __  ___    ____ _    _________
      /  |/  /   / __ \ |  / /  _/ ___/
     / /|_/ /   / /_/ / | / // / \__ \
    / /  / /   / _, _/| |/ // / ___/ /
   /_/  /_/   /_/ |_| |___/___//____/
""".strip("\n")

COMMANDS = [
    ("/code", "Open Jarvis Code terminal agent"),
    ("/web", "Launch the web dashboard"),
    ("/clear", "Reset the normal chat context"),
    ("/help", "Show terminal commands"),
    ("exit", "Shut down Jarvis"),
]


class JarvisConsoleUI:
    """Terminal-based UI for normal JARVIS using Rich + prompt_toolkit."""

    def __init__(self):
        self.console = console
        self._thinking_stop: Optional[threading.Event] = None
        self._thinking_thread: Optional[threading.Thread] = None
        self._last_status = "Idle"

    def _stop_thinking(self):
        if self._thinking_stop:
            self._thinking_stop.set()
        if self._thinking_thread and self._thinking_thread.is_alive():
            self._thinking_thread.join(timeout=0.4)
        self._thinking_stop = None
        self._thinking_thread = None

    def _logo_panel(self) -> Panel:
        subtitle = Text("Just A Rather Very Intelligent System", style=f"bold {TEXT}")
        logo = Text(JARVIS_LOGO, style=f"bold {CYAN}")
        body = Group(Align.center(logo), Align.center(subtitle))
        return Panel(body, border_style=CYAN, box=box.ROUNDED, padding=(1, 2))

    def _command_table(self) -> Table:
        table = Table(box=box.SIMPLE_HEAVY, show_header=False, pad_edge=False)
        table.add_column("Command", style=f"bold {CYAN}", width=14)
        table.add_column("Action", style=TEXT)
        for command, description in COMMANDS:
            table.add_row(command, description)
        return table

    def show_welcome(self):
        """Display the JARVIS welcome banner."""
        self.console.clear()
        self.console.print(self._logo_panel())

        info_table = Table(box=box.SIMPLE, show_header=False, padding=(0, 2), expand=True)
        info_table.add_column(style=f"bold {CYAN}", width=14)
        info_table.add_column(style=TEXT)
        info_table.add_row("Mode", "Terminal Assistant")
        info_table.add_row("Brain", "OpenRouter routing with configured fallback models")
        info_table.add_row("Voice", "Gemini Live API when available")
        info_table.add_row("Skills", "Web | Apps | Files | Reminders | Media | Screen | Docs | Code")
        info_table.add_row("Status", f"[bold {GREEN}]ONLINE[/bold {GREEN}]  [dim]{datetime.now().strftime('%H:%M')}[/dim]")

        shell = Group(
            Panel(info_table, title="[bold]SYSTEM[/bold]", border_style=BLUE, box=box.ROUNDED),
            Panel(self._command_table(), title="[bold]COMMANDS[/bold]", border_style=MUTED, box=box.ROUNDED),
        )
        self.console.print(shell)
        self.console.print(f"[dim]Type normally to talk to Jarvis. Start with [bold {CYAN}]/[/] for commands.[/dim]\n")

    def show_help(self):
        self._stop_thinking()
        self.console.print(Panel(self._command_table(), title="[bold]Jarvis Terminal Commands[/bold]", border_style=CYAN, box=box.ROUNDED))

    def show_user_message(self, message: str):
        self._stop_thinking()
        self.console.print(Panel(message, title=f"[bold {GREEN}]YOU[/bold {GREEN}]", border_style=GREEN, box=box.ROUNDED, padding=(0, 1)))

    def show_jarvis_response(self, response: str):
        self._stop_thinking()
        try:
            content = Markdown(response)
        except Exception:
            content = response
        self.console.print(Panel(content, title=f"[bold {CYAN}]JARVIS[/bold {CYAN}]", border_style=CYAN, box=box.ROUNDED, padding=(0, 1)))

    def show_thinking(self):
        """Show an animated thinking line until the next UI event stops it."""
        self._stop_thinking()
        stop_event = threading.Event()
        self._thinking_stop = stop_event

        def animate():
            frames = ["analysing", "routing", "thinking", "composing"]
            i = 0
            while not stop_event.is_set():
                frame = frames[i % len(frames)]
                dots = "." * ((i % 3) + 1)
                self.console.print(f"\r[bold {CYAN}]JARVIS[/] [dim]{frame}{dots:<3}[/dim]", end="")
                time.sleep(0.18)
                i += 1
            self.console.print("\r" + " " * 72 + "\r", end="")

        self._thinking_thread = threading.Thread(target=animate, daemon=True)
        self._thinking_thread.start()

    def show_skill_execution(self, skill_name: str, args: dict):
        self._stop_thinking()
        labels = {
            "default_web_search": "WEB",
            "search_web": "WEB",
            "open_app": "APP",
            "set_reminder": "REMINDER",
            "list_reminders": "REMINDERS",
            "system_control": "SYS",
            "media_control": "MEDIA",
            "clipboard": "CLIP",
            "manage_files": "FILES",
            "document_skills": "DOCS",
            "screen_process": "VISION",
        }
        label = labels.get(skill_name, "TOOL")
        arg_str = ", ".join(f"{k}={repr(v)}" for k, v in args.items() if v)
        self.console.print(f"  [bold {GOLD}]{label}[/] [dim]calling[/dim] [bold]{skill_name}[/bold] [dim]{arg_str}[/dim]")

    def add_thinking_step(self, message: str, is_delta: bool = False):
        self._last_status = message.strip() or self._last_status
        if not is_delta:
            self.console.print(f"  [dim]{self._last_status}[/dim]")

    def set_status(self, message: str):
        self.show_status(message)

    def show_status(self, message: str):
        self._stop_thinking()
        self._last_status = message
        self.console.print(f"  [dim]{message}[/dim]")

    def show_error(self, message: str):
        self._stop_thinking()
        self.console.print(f"  [bold {RED}]ERROR:[/bold {RED}] {message}")

    def get_input_prompt(self) -> str:
        return f"[bold {GREEN}]You >[/bold {GREEN}] "

    async def get_input(self) -> str:
        """Read input with history and a modern prompt; fall back to input()."""
        try:
            from prompt_toolkit import PromptSession
            from prompt_toolkit.formatted_text import HTML
            from prompt_toolkit.styles import Style

            if not hasattr(self, "_session"):
                style = Style.from_dict({"prompt": "ansigreen bold", "hint": "ansibrightblack"})
                self._session = PromptSession(style=style)
            prompt = HTML("<prompt>You</prompt> <b><style fg='#38BDF8'>></style></b> ")
            toolbar = HTML("<hint>/help commands  |  /code Jarvis Code  |  Ctrl+C stop</hint>")
            return await self._session.prompt_async(prompt, bottom_toolbar=toolbar)
        except Exception:
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(None, lambda: input("You > "))

