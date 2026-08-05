from __future__ import annotations

import asyncio
import os
from datetime import datetime
from typing import List, Optional

from rich import box
from rich.align import Align
from rich.console import Console, Group
from rich.layout import Layout
from rich.live import Live
from rich.markdown import Markdown
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

import config
from core.jarvis_code import CodeAgentEvent, JarvisCodeEngine

GOLD = "#F59E0B"
ACCENT = "#22C55E"
CYAN = "#38BDF8"
BLUE = "#2563EB"
BG = "#0B1020"
TEXT = "#E5E7EB"
MUTED = "#64748B"
ERR = "#EF4444"

LOGO_ASCII = r"""
       __  ___    ____ _    _________   ________  ____  ______
      /  |/  /   / __ \ |  / /  _/ ___/  / ____/ / / __ \/ ____/
     / /|_/ /   / /_/ / | / // / \__ \  / /   / / / / / / __/
    / /  / /   / _, _/| |/ // / ___/ / / /___/ /_/ /_/ / /___
   /_/  /_/   /_/ |_| |___/___//____/  \____/\____/_____/_____/
""".strip("\n")

SLASH_COMMANDS = {
    "/help": "Show Jarvis Code commands.",
    "/status": "Show model, cwd, context, and tool count.",
    "/cwd <path>": "Change the coding workspace.",
    "/model [name]": "Show or switch the active model.",
    "/models": "List configured Jarvis Code models.",
    "/tools": "List built-in and Jarvis skill tools.",
    "/clear": "Clear Jarvis Code conversation history.",
    "/reset": "Alias for /clear.",
    "/compact": "Trim older conversation/tool context safely.",
    "/expand": "Toggle expanded tool-result pane for the next run.",
    "/exit": "Return to normal Jarvis or close direct code mode.",
}


class TerminalCodeHUD:
    """Terminal version of Jarvis Code with a modern Rich HUD and slash commands."""

    def __init__(self, engine: JarvisCodeEngine):
        self.engine = engine
        self.console = Console(force_terminal=True, force_jupyter=False)
        self.events: List[CodeAgentEvent] = []
        self.is_expanded = False
        self.is_running = False
        self._current_thinking = "Idle"
        self._last_response = ""
        self._tool_count = 0

    def _logo_panel(self) -> Panel:
        logo_text = Text(LOGO_ASCII, style=f"bold {GOLD}")
        subtitle = Text("agentic coding terminal", style=f"bold {TEXT}")
        meta = Text(f"model: {self.engine.model}    cwd: {self.engine.working_directory}", style=MUTED)
        return Panel(
            Group(Align.center(logo_text), Align.center(subtitle), Align.center(meta)),
            border_style=GOLD,
            box=box.ROUNDED,
            padding=(1, 2),
        )

    def _commands_panel(self) -> Panel:
        table = Table(box=box.SIMPLE, show_header=False, pad_edge=False)
        table.add_column("Command", style=f"bold {GOLD}", width=18)
        table.add_column("Action", style=TEXT)
        for command, description in SLASH_COMMANDS.items():
            table.add_row(command, description)
        return Panel(table, title="[bold]SLASH COMMANDS[/bold]", border_style=MUTED, box=box.ROUNDED)

    def _status_panel(self) -> Panel:
        table = Table(box=box.SIMPLE, show_header=False, expand=True)
        table.add_column(style=f"bold {GOLD}", width=16)
        table.add_column(style=TEXT)
        table.add_row("Model", self.engine.model)
        table.add_row("Workspace", self.engine.working_directory)
        table.add_row("Messages", str(len(self.engine.conversation_history)))
        table.add_row("Tools", str(len(self.engine.dynamic_tools) + 6))
        table.add_row("Expanded", "on" if self.is_expanded else "off")
        table.add_row("Time", datetime.now().strftime("%H:%M:%S"))
        return Panel(table, title="[bold]SESSION[/bold]", border_style=BLUE, box=box.ROUNDED)

    async def run(self, initial_task: Optional[str] = None):
        """Run an interactive Jarvis Code session."""
        self.console.clear()
        self.console.print(self._logo_panel())
        self.console.print(self._commands_panel())
        self.console.print(f"[dim]Type a coding task, or start with [bold {GOLD}]/[/] for commands. Ctrl+O expands tool output while a task runs.[/dim]\n")

        task = initial_task
        while True:
            if task:
                user_input = task
                task = None
            else:
                user_input = await self._prompt()

            if not user_input or not user_input.strip():
                continue

            stripped = user_input.strip()
            if stripped.startswith("/"):
                should_exit = await self._handle_command(stripped)
                if should_exit:
                    break
                continue

            await self._run_task(stripped)

    async def _prompt(self) -> str:
        try:
            from prompt_toolkit import PromptSession
            from prompt_toolkit.formatted_text import HTML
            from prompt_toolkit.styles import Style

            if not hasattr(self, "_session"):
                style = Style.from_dict({"prompt": "ansiyellow bold", "hint": "ansibrightblack"})
                self._session = PromptSession(style=style)
            prompt = HTML("<prompt>Jarvis Code</prompt> <b><style fg='#38BDF8'>></style></b> ")
            toolbar = HTML("<hint>/help  /cwd  /model  /clear  /exit</hint>")
            return await self._session.prompt_async(prompt, bottom_toolbar=toolbar)
        except Exception:
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(None, lambda: input("Jarvis Code > "))

    async def _handle_command(self, command_line: str) -> bool:
        command, _, arg = command_line.partition(" ")
        command = command.lower()
        arg = arg.strip()

        if command in ("/exit", "/quit"):
            self.console.print(f"[dim]Leaving Jarvis Code.[/dim]")
            return True
        if command == "/help":
            self.console.print(self._commands_panel())
            return False
        if command == "/status":
            self.console.print(self._status_panel())
            return False
        if command in ("/clear", "/reset"):
            self.engine.reset()
            self.events.clear()
            self._last_response = ""
            self.console.print(f"[bold {ACCENT}]Context cleared.[/bold {ACCENT}]")
            return False
        if command == "/compact":
            self.engine._trim_history(max_messages=30, keep_tail=18)
            self.console.print(f"[bold {ACCENT}]Context compacted safely.[/bold {ACCENT}]")
            return False
        if command == "/expand":
            self.is_expanded = not self.is_expanded
            state = "enabled" if self.is_expanded else "disabled"
            self.console.print(f"[dim]Expanded tool pane {state}.[/dim]")
            return False
        if command == "/cwd":
            if not arg:
                self.console.print(f"[dim]{self.engine.working_directory}[/dim]")
                return False
            expanded = os.path.abspath(os.path.expanduser(arg.strip('"')))
            if not os.path.isdir(expanded):
                self.console.print(f"[bold {ERR}]Directory not found:[/bold {ERR}] {expanded}")
                return False
            self.engine.set_working_directory(expanded)
            self.console.print(f"[bold {ACCENT}]Workspace set:[/bold {ACCENT}] {expanded}")
            return False
        if command == "/models":
            table = Table(box=box.SIMPLE, show_header=False)
            table.add_column("Model", style=TEXT)
            for model in config.JARVIS_CODE_MODELS:
                prefix = "* " if model == self.engine.model else "  "
                table.add_row(prefix + model)
            self.console.print(Panel(table, title="[bold]MODELS[/bold]", border_style=GOLD, box=box.ROUNDED))
            return False
        if command == "/model":
            if not arg:
                self.console.print(f"[dim]Active model: [bold]{self.engine.model}[/bold][/dim]")
                return False
            if arg not in config.JARVIS_CODE_MODELS:
                self.console.print(f"[bold {ERR}]Unknown model.[/bold {ERR}] Run /models to see configured models.")
                return False
            self.engine.set_model(arg)
            self.console.print(f"[bold {ACCENT}]Model switched:[/bold {ACCENT}] {arg}")
            return False
        if command == "/tools":
            table = Table(box=box.SIMPLE, show_header=False)
            table.add_column("Tool", style=f"bold {GOLD}", width=22)
            table.add_column("Source", style=TEXT)
            for name in ["read_file", "write_file", "edit_file", "bash", "web_browser", "finish"]:
                table.add_row(name, "Jarvis Code")
            for tool in self.engine.dynamic_tools:
                table.add_row(tool.get("function", {}).get("name", "unknown"), "Jarvis skill")
            self.console.print(Panel(table, title="[bold]TOOLS[/bold]", border_style=GOLD, box=box.ROUNDED))
            return False

        self.console.print(f"[bold {ERR}]Unknown command:[/bold {ERR}] {command}. Run /help.")
        return False

    async def _run_task(self, task: str):
        self.events = []
        self._last_response = ""
        self.is_running = True
        self._current_thinking = "Starting task"

        def engine_callback(event: CodeAgentEvent):
            self.events.append(event)
            if event.type == "thinking":
                self._current_thinking = event.content
            elif event.type == "tool_call":
                self._tool_count += 1
            elif event.type == "response":
                self._last_response = event.content

        with Live(self._layout(), refresh_per_second=12, screen=True, transient=False) as live:
            engine_task = asyncio.create_task(self.engine.run(task, event_callback=engine_callback))
            try:
                from prompt_toolkit.input import create_input
                from prompt_toolkit.keys import Keys
                inp = create_input()
            except Exception:
                inp = None

            try:
                while not engine_task.done():
                    live.update(self._layout())
                    if inp:
                        with inp.raw_mode():
                            for key_press in inp.read_keys():
                                if key_press.key == Keys.ControlO:
                                    self.is_expanded = not self.is_expanded
                                elif key_press.key == Keys.ControlC:
                                    self.engine.cancel()
                                    raise KeyboardInterrupt
                    await asyncio.sleep(0.05)

                final = await engine_task
                if final and not self._last_response:
                    self._last_response = final
                live.update(self._layout(done=True))
                await asyncio.sleep(0.8)
            except KeyboardInterrupt:
                self.engine.cancel()
                engine_task.cancel()
                self.console.print(f"[bold {ERR}]Task stopped.[/bold {ERR}]")
            finally:
                self.is_running = False

        if self._last_response:
            self.console.print(Panel(Markdown(self._last_response), title=f"[bold {GOLD}]JARVIS CODE[/bold {GOLD}]", border_style=GOLD, box=box.ROUNDED))

    def _render_step(self, event: CodeAgentEvent) -> Table:
        success = event.metadata.get("success", True)
        icon = "..." if event.type == "thinking" else "OK" if success else "ERR"
        color = GOLD if event.type == "thinking" else ACCENT if success else ERR

        table = Table.grid(expand=True)
        table.add_column(width=5)
        table.add_column(width=16)
        table.add_column()

        label = event.tool_name or event.type
        summary = event.content
        if event.type == "tool_call":
            summary = event.metadata.get("_summary", event.content)
        elif event.type == "tool_result":
            summary = event.metadata.get("summary", event.content[:90])

        table.add_row(Text(icon, style=f"bold {color}"), Text(label.upper(), style=f"bold {color}"), Text(str(summary), style=TEXT, overflow="fold"))
        return table

    def _expanded_content(self):
        for event in reversed(self.events):
            if event.type == "tool_result":
                content = event.metadata.get("full_output", event.content) or ""
                tool_name = event.tool_name or "result"
                lang = "powershell" if tool_name == "bash" else "python"
                if ".html" in str(event.metadata.get("summary", "")):
                    lang = "html"
                elif ".css" in str(event.metadata.get("summary", "")):
                    lang = "css"
                return Panel(Syntax(str(content)[:4000], lang, theme="monokai", line_numbers=True), title=f"[bold {GOLD}]EXPANDED: {tool_name.upper()}[/]", border_style=GOLD, box=box.ROUNDED)
        return Panel(Text("No tool results yet.", style=MUTED), border_style=MUTED, box=box.ROUNDED)

    def _activity_panel(self) -> Panel:
        table = Table(box=None, show_header=False, expand=True)
        table.add_column()
        for event in self.events[-(6 if self.is_expanded else 14):]:
            table.add_row(self._render_step(event))
        if not self.events:
            table.add_row(Text("Waiting for first step...", style=MUTED))
        return Panel(table, title="[bold]ACTIVITY[/bold]", border_style=MUTED, box=box.ROUNDED)

    def _layout(self, done: bool = False) -> Layout:
        layout = Layout()
        layout.split_column(Layout(self._logo_panel(), size=12), Layout(name="main"), Layout(name="footer", size=3))

        activity = self._activity_panel()
        if self.is_expanded:
            layout["main"].split_row(Layout(activity, ratio=1), Layout(self._expanded_content(), ratio=2))
        else:
            layout["main"].update(activity)

        status = f"DONE" if done else "RUNNING"
        color = ACCENT if done else BLUE
        footer = f" [bold {color}]{status}[/]  |  [bold {GOLD}]Ctrl+O[/] expand  [bold {GOLD}]Ctrl+C[/] stop  |  {self._current_thinking[:100]}"
        layout["footer"].update(Panel(Text.from_markup(footer, justify="center"), border_style=color, box=box.ROUNDED, style=BG))
        return layout
