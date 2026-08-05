"""
JARVIS Agent — App Control Skill (Full Desktop Automation)
Opens Windows applications AND performs actions inside them:
  - Keyboard shortcuts, typing, hotkeys
  - Mouse clicks at coordinates or on UI elements
  - Scrolling, window focus/management
  - Menu navigation via keyboard
Uses: pyautogui (fast I/O), pywinauto (UI element discovery), pygetwindow (window mgmt)
"""

import asyncio
import subprocess
import os
import time
import json
from skills.base_skill import BaseSkill, SkillResult
from utils.logger import get_logger
import config

log = get_logger(__name__)

# ── Optional imports ──
try:
    import pyautogui
    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0.03  # Speed: minimal pause between actions
    PYAUTOGUI = True
except ImportError:
    PYAUTOGUI = False

try:
    import pygetwindow as gw
    PYGETWINDOW = True
except ImportError:
    PYGETWINDOW = False

try:
    import pyperclip
    PYPERCLIP = True
except ImportError:
    PYPERCLIP = False


# ── Common keyboard shortcut map (human-readable → pyautogui keys) ──
SHORTCUT_MAP = {
    # File operations
    "new file": ["ctrl", "n"],
    "new": ["ctrl", "n"],
    "open": ["ctrl", "o"],
    "save": ["ctrl", "s"],
    "save as": ["ctrl", "shift", "s"],
    "close": ["ctrl", "w"],
    "close tab": ["ctrl", "w"],
    "close window": ["alt", "F4"],
    "quit": ["alt", "F4"],
    "undo": ["ctrl", "z"],
    "redo": ["ctrl", "y"],
    "cut": ["ctrl", "x"],
    "copy": ["ctrl", "c"],
    "paste": ["ctrl", "v"],
    "select all": ["ctrl", "a"],
    "find": ["ctrl", "f"],
    "replace": ["ctrl", "h"],
    "print": ["ctrl", "p"],
    # Navigation
    "next tab": ["ctrl", "tab"],
    "previous tab": ["ctrl", "shift", "tab"],
    "new tab": ["ctrl", "t"],
    "address bar": ["ctrl", "l"],
    "go back": ["alt", "left"],
    "go forward": ["alt", "right"],
    "refresh": ["F5"],
    "home": ["home"],
    "end": ["end"],
    "page up": ["pageup"],
    "page down": ["pagedown"],
    "top": ["ctrl", "home"],
    "bottom": ["ctrl", "end"],
    # Window management
    "minimize": ["win", "down"],
    "maximize": ["win", "up"],
    "fullscreen": ["F11"],
    "switch app": ["alt", "tab"],
    "task view": ["win", "tab"],
    "snap left": ["win", "left"],
    "snap right": ["win", "right"],
    # VS Code specific
    "command palette": ["ctrl", "shift", "p"],
    "terminal": ["ctrl", "`"],
    "new terminal": ["ctrl", "shift", "`"],
    "toggle sidebar": ["ctrl", "b"],
    "explorer": ["ctrl", "shift", "e"],
    "search files": ["ctrl", "p"],
    "go to line": ["ctrl", "g"],
    "toggle comment": ["ctrl", "/"],
    "format document": ["ctrl", "shift", "f"],
    "run": ["F5"],
    "debug": ["F5"],
    "stop debug": ["shift", "F5"],
    "split editor": ["ctrl", "\\"],
    # Spotify specific
    "play": ["space"],
    "pause": ["space"],
    "play pause": ["space"],
    "next track": ["ctrl", "right"],
    "previous track": ["ctrl", "left"],
    "volume up": ["ctrl", "up"],
    "volume down": ["ctrl", "down"],
    "shuffle": ["ctrl", "s"],
    "repeat": ["ctrl", "r"],
    "search": ["ctrl", "l"],
    # Browser specific
    "zoom in": ["ctrl", "+"],
    "zoom out": ["ctrl", "-"],
    "zoom reset": ["ctrl", "0"],
    "developer tools": ["F12"],
    "bookmarks": ["ctrl", "d"],
    "history": ["ctrl", "h"],
    "downloads": ["ctrl", "j"],
    # General
    "enter": ["enter"],
    "escape": ["escape"],
    "tab": ["tab"],
    "delete": ["delete"],
    "backspace": ["backspace"],
    "screenshot": ["win", "shift", "s"],
    "start menu": ["win"],
    "lock": ["win", "l"],
    "run dialog": ["win", "r"],
}


class AppControlSkill(BaseSkill):
    def __init__(self):
        self._running_apps: dict[str, subprocess.Popen] = {}

    @property
    def name(self) -> str:
        return "open_app"

    @property
    def description(self) -> str:
        return (
            "Open Windows applications AND control them. Can launch apps, send keyboard shortcuts, "
            "type text, click UI elements, scroll, focus windows, and navigate menus. "
            "Use this for ANY desktop automation: opening files, clicking buttons, using shortcuts, "
            "navigating app menus, and performing multi-step workflows inside applications."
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
                        "app_name": {
                            "type": "string",
                            "description": "Name of the app to open/control (e.g. 'vs code', 'spotify', 'chrome', 'notepad'). Leave empty if controlling the currently focused window."
                        },
                        "action": {
                            "type": "string",
                            "enum": [
                                "launch", "focus", "open_file", "shortcut", "type_text",
                                "hotkey", "click", "scroll", "menu",
                                "chain", "list_windows", "read_title"
                            ],
                            "description": (
                                "Action to perform:\n"
                                "- launch: Open the application\n"
                                "- focus: Bring app window to front\n"
                                "- open_file: Open a specific file with its default Windows application (value = file path)\n"
                                "- shortcut: Execute a named shortcut (e.g. 'new file', 'save', 'command palette')\n"
                                "- type_text: Type text into the focused field\n"
                                "- hotkey: Press a custom key combo (e.g. 'ctrl+n', 'alt+F4', 'F5')\n"
                                "- click: Click at screen coordinates or locate text on screen\n"
                                "- scroll: Scroll up or down\n"
                                "- menu: Navigate app menu via keyboard (e.g. 'File > New File')\n"
                                "- chain: Execute multiple actions in sequence (JSON array)\n"
                                "- list_windows: List all open windows\n"
                                "- read_title: Get the current window title"
                            )
                        },
                        "value": {
                            "type": "string",
                            "description": (
                                "Value for the action:\n"
                                "- shortcut: shortcut name like 'new file', 'save', 'command palette', 'play pause'\n"
                                "- type_text: the text string to type\n"
                                "- hotkey: key combo like 'ctrl+n', 'ctrl+shift+p', 'alt+F4', 'enter'\n"
                                "- click: 'x,y' coordinates OR text to find on screen\n"
                                "- scroll: 'up' or 'down' (optionally 'up 5' for 5 clicks)\n"
                                "- menu: menu path like 'File > New File' or 'Edit > Find and Replace'\n"
                                "- chain: JSON array of {action, value} objects"
                            )
                        },
                        "delay": {
                            "type": "number",
                            "description": "Seconds to wait before performing the action (default 0.3). Use higher values (1-3) for slow apps."
                        }
                    },
                    "required": ["action"],
                },
            },
        }

    async def execute(self, progress_callback=None, **kwargs) -> SkillResult:
        app_name = (kwargs.get("app_name") or "").lower().strip()
        action = (kwargs.get("action") or "launch").lower().strip()
        value = (kwargs.get("value") or "").strip()
        delay = float(kwargs.get("delay", 0.3))

        try:
            # ── LAUNCH ──
            if action == "launch":
                if not app_name:
                    return SkillResult(success=False, data="", error="No app_name provided for launch.")
                
                # Try focusing first to avoid double-launching
                focus_res = await self._focus_window(app_name)
                if focus_res.success:
                    return SkillResult(success=True, data=f"{app_name} is already open. Focused existing window.")
                
                result = await self._launch(app_name)
                return result

            # ── OPEN FILE ──
            if action == "open_file":
                return await self._open_file(value)

            # ── FOCUS ──
            if action == "focus":
                return await self._focus_window(app_name)

            # ── LIST WINDOWS ──
            if action == "list_windows":
                return await self._list_windows()

            # ── READ TITLE ──
            if action == "read_title":
                return await self._read_title()

            # If app_name given, focus it first
            if app_name:
                focus_result = await self._focus_window(app_name)
                if not focus_result.success:
                    # Try launching it
                    launch_res = await self._launch(app_name)
                    if not launch_res.success:
                        return launch_res
                    await asyncio.sleep(max(delay, 1.5))
                else:
                    await asyncio.sleep(delay)

            # ── SHORTCUT ──
            if action == "shortcut":
                return await self._shortcut(value)

            # ── HOTKEY ──
            if action == "hotkey":
                return await self._hotkey(value)

            # ── TYPE TEXT ──
            if action == "type_text":
                return await self._type_text(value)

            # ── CLICK ──
            if action == "click":
                return await self._click(value)

            # ── SCROLL ──
            if action == "scroll":
                return await self._scroll(value)

            # ── MENU ──
            if action == "menu":
                return await self._menu_navigate(value)

            # ── CHAIN ──
            if action == "chain":
                return await self._chain(value, app_name, delay)

            return SkillResult(success=False, data="", error=f"Unknown action: {action}")

        except Exception as e:
            log.error(f"AppControl error: {e}")
            return SkillResult(success=False, data="", error=str(e))

    # ═══════════════════════════════════════════════════════════════════
    # LAUNCH
    # ═══════════════════════════════════════════════════════════════════

    async def _open_file(self, file_path: str) -> SkillResult:
        """Open a specific file with its default Windows application using os.startfile."""
        if not file_path:
            return SkillResult(success=False, data="", error="No file path provided for open_file.")

        # Resolve path
        file_path = file_path.replace("%USERPROFILE%", os.path.expanduser("~"))
        if file_path.startswith("~"):
            file_path = os.path.expanduser(file_path)
        file_path = os.path.abspath(file_path)

        if not os.path.exists(file_path):
            return SkillResult(success=False, data="", error=f"File not found: {file_path}")

        try:
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, lambda: os.startfile(file_path))
            await asyncio.sleep(1.5)  # Give the OS time to launch the handler
            return SkillResult(success=True, data=f"Opened file with default application: {file_path}")
        except OSError as e:
            return SkillResult(success=False, data="", error=f"OS could not open '{file_path}': {e}")
        except Exception as e:
            return SkillResult(success=False, data="", error=f"Failed to open file: {e}")

    async def _launch(self, app_name: str) -> SkillResult:
        executable = config.APP_REGISTRY.get(app_name)
        if not executable:
            for key, val in config.APP_REGISTRY.items():
                if app_name in key:
                    executable = val
                    app_name = key
                    break
        if not executable:
            executable = app_name

        try:
            if executable.startswith("ms-") or executable.startswith("http"):
                await asyncio.create_subprocess_exec("cmd", "/c", "start", executable)
            else:
                # Use os.startfile for reliability — handles paths with spaces and
                # returns a proper error if the executable doesn't exist
                loop = asyncio.get_event_loop()
                await loop.run_in_executor(None, lambda: os.startfile(executable))

            # Verify the app actually appeared by polling for its window
            if PYGETWINDOW:
                await asyncio.sleep(2.0)  # Give the app time to start
                verify_res = await self._focus_window(app_name)
                if verify_res.success:
                    return SkillResult(success=True, data=f"Launched and verified: {app_name} is now open.")
                else:
                    # App process started but window not found yet — still report success
                    # since the OS accepted the launch command
                    return SkillResult(success=True, data=f"Launched {app_name}. The app may still be loading.")
            else:
                return SkillResult(success=True, data=f"Launched {app_name}")
        except FileNotFoundError:
            return SkillResult(success=False, data="", error=f"Application '{app_name}' not found. It may not be installed or the path is incorrect.")
        except OSError as e:
            return SkillResult(success=False, data="", error=f"OS error launching '{app_name}': {e}")
        except Exception as e:
            return SkillResult(success=False, data="", error=f"Failed to launch {app_name}: {e}")

    # ═══════════════════════════════════════════════════════════════════
    # FOCUS WINDOW
    # ═══════════════════════════════════════════════════════════════════

    async def _focus_window(self, app_name: str) -> SkillResult:
        if not PYGETWINDOW:
            return SkillResult(success=False, data="", error="pygetwindow not installed")

        def _focus():
            # Build search terms from app name
            search_terms = [app_name]
            # Add common window title patterns
            title_map = {
                "vs code": ["Visual Studio Code"],
                "vscode": ["Visual Studio Code"],
                "visual studio code": ["Visual Studio Code"],
                "chrome": ["Google Chrome"],
                "google chrome": ["Google Chrome"],
                "firefox": ["Mozilla Firefox"],
                "edge": ["Microsoft Edge"],
                "spotify": ["Spotify"],
                "notepad": ["Notepad"],
                "word": ["Word", "Document"],
                "excel": ["Excel"],
                "powerpoint": ["PowerPoint"],
                "terminal": ["Terminal", "PowerShell", "Command Prompt"],
                "explorer": ["File Explorer"],
                "file explorer": ["File Explorer"],
            }
            extra = title_map.get(app_name, [])
            search_terms.extend(extra)

            all_windows = gw.getAllWindows()
            for term in search_terms:
                for w in all_windows:
                    if w.title and term.lower() in w.title.lower():
                        try:
                            if w.isMinimized:
                                w.restore()
                            w.activate()
                            return w.title
                        except Exception:
                            # Fallback: use pyautogui Alt+Tab approach
                            pass
            return None

        title = await asyncio.get_event_loop().run_in_executor(None, _focus)
        if title:
            return SkillResult(success=True, data=f"Focused window: {title}")
        return SkillResult(success=False, data="", error=f"No window found for '{app_name}'")

    # ═══════════════════════════════════════════════════════════════════
    # SHORTCUT (named)
    # ═══════════════════════════════════════════════════════════════════

    async def _shortcut(self, name: str) -> SkillResult:
        if not PYAUTOGUI:
            return SkillResult(success=False, data="", error="pyautogui not installed")

        keys = SHORTCUT_MAP.get(name.lower().strip())
        if not keys:
            # Try as raw hotkey
            return await self._hotkey(name)

        def _press():
            pyautogui.hotkey(*keys)

        await asyncio.get_event_loop().run_in_executor(None, _press)
        return SkillResult(success=True, data=f"Executed shortcut: {name} ({'+'.join(keys)})")

    # ═══════════════════════════════════════════════════════════════════
    # HOTKEY (raw key combo)
    # ═══════════════════════════════════════════════════════════════════

    async def _hotkey(self, combo: str) -> SkillResult:
        if not PYAUTOGUI:
            return SkillResult(success=False, data="", error="pyautogui not installed")

        # Parse "ctrl+shift+p" or "F5" or "enter"
        keys = [k.strip().lower() for k in combo.replace(" ", "").split("+")]
        # Map common aliases
        key_aliases = {
            "control": "ctrl", "command": "ctrl", "option": "alt",
            "return": "enter", "esc": "escape", "del": "delete",
            "space": " ", "spacebar": " ",
        }
        keys = [key_aliases.get(k, k) for k in keys]

        def _press():
            pyautogui.hotkey(*keys)

        await asyncio.get_event_loop().run_in_executor(None, _press)
        return SkillResult(success=True, data=f"Pressed: {'+'.join(keys)}")

    # ═══════════════════════════════════════════════════════════════════
    # TYPE TEXT
    # ═══════════════════════════════════════════════════════════════════

    async def _type_text(self, text: str) -> SkillResult:
        if not PYAUTOGUI:
            return SkillResult(success=False, data="", error="pyautogui not installed")

        def _type():
            # Use pyperclip + Ctrl+V for speed and Unicode support
            if PYPERCLIP:
                pyperclip.copy(text)
                pyautogui.hotkey("ctrl", "v")
                time.sleep(0.05)
            else:
                pyautogui.write(text, interval=0.02)

        await asyncio.get_event_loop().run_in_executor(None, _type)
        return SkillResult(success=True, data=f"Typed: {text[:80]}{'...' if len(text) > 80 else ''}")

    # ═══════════════════════════════════════════════════════════════════
    # CLICK
    # ═══════════════════════════════════════════════════════════════════

    async def _click(self, value: str) -> SkillResult:
        if not PYAUTOGUI:
            return SkillResult(success=False, data="", error="pyautogui not installed")

        def _do_click():
            # Try as coordinates "x,y"
            if "," in value:
                parts = value.split(",")
                try:
                    x, y = int(parts[0].strip()), int(parts[1].strip())
                    pyautogui.click(x, y)
                    return f"Clicked at ({x}, {y})"
                except ValueError:
                    pass

            # Try locating text/image on screen
            try:
                location = pyautogui.locateOnScreen(value, confidence=0.8)
                if location:
                    center = pyautogui.center(location)
                    pyautogui.click(center)
                    return f"Found and clicked: {value}"
            except Exception:
                pass

            return None

        result = await asyncio.get_event_loop().run_in_executor(None, _do_click)
        if result:
            return SkillResult(success=True, data=result)
        return SkillResult(success=False, data="", error=f"Could not locate click target: {value}")

    # ═══════════════════════════════════════════════════════════════════
    # SCROLL
    # ═══════════════════════════════════════════════════════════════════

    async def _scroll(self, value: str) -> SkillResult:
        if not PYAUTOGUI:
            return SkillResult(success=False, data="", error="pyautogui not installed")

        parts = value.lower().split()
        direction = parts[0] if parts else "down"
        amount = 3  # default scroll clicks
        if len(parts) > 1:
            try:
                amount = int(parts[1])
            except ValueError:
                pass

        clicks = amount if direction == "up" else -amount

        def _scroll():
            pyautogui.scroll(clicks)

        await asyncio.get_event_loop().run_in_executor(None, _scroll)
        return SkillResult(success=True, data=f"Scrolled {direction} {abs(clicks)} clicks")

    # ═══════════════════════════════════════════════════════════════════
    # MENU NAVIGATION (keyboard-driven, works in most apps)
    # ═══════════════════════════════════════════════════════════════════

    async def _menu_navigate(self, path: str) -> SkillResult:
        if not PYAUTOGUI:
            return SkillResult(success=False, data="", error="pyautogui not installed")

        # "File > New File" → press Alt, then navigate
        items = [item.strip() for item in path.split(">")]
        if not items:
            return SkillResult(success=False, data="", error="No menu path provided")

        def _nav():
            # Press Alt to activate menu bar
            pyautogui.press("alt")
            time.sleep(0.15)

            for i, item in enumerate(items):
                # Type the first letter to jump to menu item, or type full name
                pyautogui.write(item[0], interval=0.05)
                time.sleep(0.2)
                if i < len(items) - 1:
                    pyautogui.press("enter")
                    time.sleep(0.15)

            pyautogui.press("enter")

        await asyncio.get_event_loop().run_in_executor(None, _nav)
        return SkillResult(success=True, data=f"Navigated menu: {path}")

    # ═══════════════════════════════════════════════════════════════════
    # CHAIN (multiple sequential actions)
    # ═══════════════════════════════════════════════════════════════════

    async def _chain(self, value: str, app_name: str, base_delay: float) -> SkillResult:
        """Execute a chain of actions in sequence.
        value should be a JSON array: [{"action":"shortcut","value":"new file"}, {"action":"type_text","value":"hello"}]
        """
        try:
            steps = json.loads(value)
        except json.JSONDecodeError:
            return SkillResult(success=False, data="", error="Chain value must be valid JSON array")

        results = []
        for i, step in enumerate(steps):
            step_action = step.get("action", "")
            step_value = step.get("value", "")
            step_delay = float(step.get("delay", base_delay))

            if step_delay > 0 and i > 0:
                await asyncio.sleep(step_delay)

            # Dispatch to the right handler
            if step_action == "shortcut":
                r = await self._shortcut(step_value)
            elif step_action == "hotkey":
                r = await self._hotkey(step_value)
            elif step_action == "type_text":
                r = await self._type_text(step_value)
            elif step_action == "click":
                r = await self._click(step_value)
            elif step_action == "scroll":
                r = await self._scroll(step_value)
            elif step_action == "menu":
                r = await self._menu_navigate(step_value)
            elif step_action == "launch":
                r = await self._launch(step_value)
            elif step_action == "focus":
                r = await self._focus_window(step_value)
            elif step_action == "open_file":
                r = await self._open_file(step_value)
            elif step_action == "wait":
                await asyncio.sleep(float(step_value) if step_value else 1.0)
                r = SkillResult(success=True, data=f"Waited {step_value}s")
            else:
                r = SkillResult(success=False, data="", error=f"Unknown chain action: {step_action}")

            status = "OK" if r.success else f"FAIL: {r.error}"
            results.append(f"  Step {i+1} ({step_action}): {status}")

            if not r.success:
                results.append(f"  Chain stopped at step {i+1}")
                break

        return SkillResult(
            success=all("OK" in r for r in results),
            data="Chain execution:\n" + "\n".join(results)
        )

    # ═══════════════════════════════════════════════════════════════════
    # LIST WINDOWS
    # ═══════════════════════════════════════════════════════════════════

    async def _list_windows(self) -> SkillResult:
        if not PYGETWINDOW:
            return SkillResult(success=False, data="", error="pygetwindow not installed")

        def _list():
            windows = gw.getAllWindows()
            visible = [w.title for w in windows if w.title and w.visible]
            return visible

        titles = await asyncio.get_event_loop().run_in_executor(None, _list)
        if titles:
            listing = "\n".join(f"  {i+1}. {t}" for i, t in enumerate(titles))
            return SkillResult(success=True, data=f"Open windows:\n{listing}")
        return SkillResult(success=True, data="No visible windows found.")

    # ═══════════════════════════════════════════════════════════════════
    # READ TITLE
    # ═══════════════════════════════════════════════════════════════════

    async def _read_title(self) -> SkillResult:
        if not PYGETWINDOW:
            return SkillResult(success=False, data="", error="pygetwindow not installed")

        def _get():
            w = gw.getActiveWindow()
            return w.title if w else None

        title = await asyncio.get_event_loop().run_in_executor(None, _get)
        if title:
            return SkillResult(success=True, data=f"Active window: {title}")
        return SkillResult(success=False, data="", error="Could not read active window title")

    async def cleanup(self):
        for name, proc in self._running_apps.items():
            try:
                proc.terminate()
            except Exception:
                pass
        self._running_apps.clear()
