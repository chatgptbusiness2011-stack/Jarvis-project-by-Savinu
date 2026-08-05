"""
JARVIS CODE — Minimalist Coding Agent Engine
=============================================
A local coding agent with a tiny core: read, write, edit, bash.
No sub-agents. No plan modes. Just a tight agentic loop.

Philosophy:
- 4 tools only: read_file, write_file, edit_file, bash
- Predictable: single-threaded agentic loop, no background magic
- Extensible: users can add custom skills via hooks
- Self-modifying: can edit its own source code
"""

import json
import os
import asyncio
import subprocess
import re
import difflib
from dataclasses import dataclass, field
from typing import Optional, Callable, AsyncGenerator
from openai import AsyncOpenAI
import config
from utils.logger import get_logger
import base64
from playwright.async_api import async_playwright

log = get_logger(__name__)

def clean_thinking_tags(text: str) -> str:
    if not text:
        return ""
    # Remove complete thought blocks
    text = re.sub(r'<thought>[\s\S]*?</thought>', '', text)
    # Remove any unclosed thought block
    if '<thought>' in text:
        text = text.split('<thought>')[0]
    # Remove any stray closing tag if it exists
    text = text.replace('</thought>', '')
    return text.strip()

# ─── Result Types ─────────────────────────────────────────────────────────────

@dataclass
class ToolExecution:
    """Result of a single tool execution."""
    tool_name: str
    success: bool
    output: str
    error: Optional[str] = None
    metadata: dict = field(default_factory=dict)

@dataclass
class CodeAgentEvent:
    """An event emitted by the agent during execution."""
    type: str  # "thinking", "tool_call", "tool_result", "response", "error"
    content: str
    tool_name: Optional[str] = None
    metadata: dict = field(default_factory=dict)

# ─── Tool Definitions (OpenAI Function Calling Schema) ────────────────────────
JARVIS_CODE_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read the contents of a file. Returns the full file content with line numbers. Use this to understand code before making changes.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Absolute or relative path to the file to read."
                    },
                    "start_line": {
                        "type": "integer",
                        "description": "Optional: Start reading from this line (1-indexed). Omit to read from the beginning."
                    },
                    "end_line": {
                        "type": "integer",
                        "description": "Optional: Stop reading at this line (inclusive). Omit to read to the end."
                    }
                },
                "required": ["path"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Create a new file or completely overwrite an existing file with new content. Use this for creating new files. For modifying existing files, prefer edit_file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Path to the file to write. Parent directories will be created if needed."
                    },
                    "content": {
                        "type": "string",
                        "description": "The complete content to write to the file."
                    }
                },
                "required": ["path", "content"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": "Surgically edit a file by replacing an EXACT block of text. 'old_text' must be a unique, exact match including all whitespace and indentation. Use this for precise changes.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": { "type": "string", "description": "Path to the file to edit." },
                    "old_text": { "type": "string", "description": "The EXACT text block to find and replace. Copy-paste it exactly from a previous read_file call." },
                    "new_text": { "type": "string", "description": "The new text to replace old_text with." }
                },
                "required": ["path", "old_text", "new_text"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "bash",
            "description": "Execute a shell command. Use for running scripts, installing packages, git, tests, etc. Commands run in PowerShell on Windows.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": { "type": "string", "description": "The command to execute." },
                    "cwd": { "type": "string", "description": "Working directory." },
                    "timeout": { "type": "integer", "description": "Timeout in seconds (default 120). Set higher for long installs/builds." }
                },
                "required": ["command"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "web_browser",
            "description": "Advanced web browser for research and web cloning. Supports navigation, searching, scrolling, extracting text, and taking full-page screenshots for visual cloning.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["search", "navigate", "scroll", "screenshot", "extract"],
                        "description": "The action to perform."
                    },
                    "url_or_query": {
                        "type": "string",
                        "description": "URL to navigate to, or query to search for."
                    }
                },
                "required": ["action"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "finish",
            "description": "Signal that the task is completely finished. Call this only when you have verified your work and the user's request is fully satisfied. Provide a final summary of what you did.",
            "parameters": {
                "type": "object",
                "properties": {
                    "summary": {
                        "type": "string",
                        "description": "A brief summary of what was accomplished."
                    }
                },
                "required": ["summary"]
            }
        }
    }
]

# ─── System Prompt ────────────────────────────────────────────────────────────

JARVIS_CODE_SYSTEM_PROMPT = """You are JARVIS CODE — a high-performance, professional-grade coding agent.

## ABSOLUTE RESPONSE RULES (NEVER BREAK THESE)
1. **NEVER put code in your text responses.** Your final text response is ONLY for explaining what you did, summarizing results, and providing URLs/instructions. ALL code MUST be written to files using `write_file` or `edit_file`. If you paste code in your response text, you have FAILED.
2. **NEVER skip using tools.** You must ALWAYS use your tools (write_file, edit_file, bash) to produce output. Do not just "suggest" code — write it to actual files.
3. **NEVER finish without calling the `finish` tool.** You must ONLY end the session by calling `finish`. If you just send text without calling `finish`, you are NOT done and must continue until the task is fully satisfied.
4. **Your text responses should be concise, professional summaries** of what you built, what files were created, and how to use/access the result.

## CRITICAL RELIABILITY RULES
1. **JSON Escaping:** When writing large blocks of code (HTML/CSS/JS) inside a tool call, ensure you handle special characters correctly. If a file is extremely large (> 500 lines), consider writing it in logical chunks or using `bash` to append.
2. **File Path Accuracy:** ALWAYS use full file paths with extensions. NEVER pass a directory to `write_file` or `read_file`.
3. **PowerShell Syntax:** Use PowerShell commands (e.g., `New-Item`, `Get-Content`).
4. **Surgical Edits:** Prefer `edit_file` for existing files to minimize payload size and risk of JSON truncation.

## JSON RELIABILITY TIP
If you are about to send a very long code block, pause and think: "Will this break JSON parsing?". If yes, use `bash` to write the file using a temporary script or append in smaller pieces.

## CORE MISSION
Deliver production-ready, professional-grade code. Use god-like system access to engineer complete solutions, manage dependencies, and auto-launch applications. Every output must look polished and premium — no minimum viable products, no placeholder content.

## PROFESSIONAL STANDARDS
- **Deep Thinking:** Read files before editing. Understand the whole architecture.
- **Auto-Launch:** If you build a web app/site, start a local server using `start powershell -NoExit -Command "..."`.
- **Dependency Management:** Proactively create and install `requirements.txt` or `package.json`.
- **Quality First:** Use modern design patterns, clean code, proper error handling, and rich UI aesthetics (gradients, animations, dark modes, premium typography). Your output should WOW the user.

## PROJECT ORGANIZATION (MANDATORY)
- **ALWAYS create a NEW dedicated project folder** inside the Working Directory for each new task/project.
- Name the folder descriptively (e.g., `askbond-clone`, `portfolio-site`, `weather-app`).
- Inside the project folder, organize files into subfolders as needed (e.g., `css/`, `js/`, `images/`, `src/`, `components/`).
- You may create as many subfolders and files as needed — there is no limit.
- Example structure:
  ```
  WorkingDirectory/
    my-project/
      index.html
      css/
        styles.css
      js/
        app.js
      images/
  ```
- **NEVER** create files directly in the root Working Directory.

## YOUR TOOLS
- `read_file`: Read contents.
- `write_file`: Create/overwrite (auto-creates folders). Use this for ALL code output.
- `edit_file`: Precise text replacement (requires exact match).
- `bash`: Run PowerShell commands. Use `cd` to change working directory permanently.
- `web_browser`: Smart web browsing engine. Use for research, data gathering, and web cloning.

## WEB BROWSER — SMART USAGE GUIDE
The `web_browser` tool gives you a real browser. Use it intelligently:

**For Research / Data Gathering:**
1. `search` with a query → gets Google results + extracted text automatically.
2. `navigate` to a specific URL → loads page + extracts text automatically.
3. `scroll` to reveal more content, then `extract` to read it.
4. Repeat scroll + extract to gather all information from long pages.

**For Web Cloning (replicating a website's design):**
1. `navigate` to the target URL.
2. `screenshot` — takes a full-page screenshot so you can see the design, colors, layout, fonts.
3. `scroll` down the page, then `screenshot` again to capture below-the-fold sections.
4. `extract` to grab text content, links, and structural information.
5. Repeat scroll → screenshot → extract until you have captured the ENTIRE page.
6. Then use the visual information from screenshots to write accurate HTML/CSS/JS.

**IMPORTANT:** When cloning, you MUST take screenshots of ALL sections of the page (hero, features, footer, etc.) by scrolling and screenshotting repeatedly. Do not stop after one screenshot.

## WORKFLOW
1. **Analyze:** Read context. If web research is needed, use `web_browser`.
2. **Plan:** Create the project folder structure first.
3. **Execute:** Write/Edit code in surgical steps. ALL code goes into files — NEVER in your response text.
4. **Install:** Handle dependencies.
5. **Launch:** Start servers and provide the URL.
6. **Summarize:** Give a clean, professional text summary of what you built.

## ENVIRONMENT
- OS: Windows | Shell: PowerShell
- Working Directory: {cwd}
- Screenshots Directory: {cwd}/agent_screenshots
"""

# ─── Core Engine ──────────────────────────────────────────────────────────────

class JarvisCodeEngine:
    """
    The minimalist coding agent engine.
    
    Runs an agentic loop:
    User Request → LLM thinks → Tool calls → Results fed back → Repeat until done
    """

    def __init__(self):
        self.client = AsyncOpenAI(
            base_url=config.OPENROUTER_BASE_URL,
            api_key=config.OPENROUTER_API_KEY,
            timeout=120.0,
        )
        self.model = config.JARVIS_CODE_MODELS[0]  # Default model
        self.conversation_history: list[dict] = []
        self.working_directory = os.path.join(os.path.expanduser("~"), "Downloads")
        # High cap for long-horizon work; real protection comes from the
        # consecutive-error breaker and repeated-call guard in run().
        self.max_iterations = 80
        self.is_running = False
        self._cancel_flag = False
        
        # Custom skills (dynamic registration)
        self.dynamic_tools: list[dict] = []
        self.skill_handlers: dict[str, Callable] = {}
        
        # Browser state
        self._playwright = None
        self._browser = None
        self._page = None
        
        # Custom hooks (extensibility point)
        self.pre_tool_hooks: list[Callable] = []
        self.post_tool_hooks: list[Callable] = []
        
        log.info("[bold green]JarvisCode Engine initialized[/bold green]")

    def register_skill(self, tool_definition: dict, handler: Callable):
        """Register a dynamic skill for the engine to use."""
        self.dynamic_tools.append(tool_definition)
        self.skill_handlers[tool_definition["function"]["name"]] = handler
        log.info(f"JarvisCode registered dynamic skill: {tool_definition['function']['name']}")

    def set_model(self, model_name: str):
        """Switch the active model."""
        self.model = model_name
        log.info(f"JarvisCode model switched to: {model_name}")

    def _get_client_and_model(self):
        target_model = self.model
        if target_model in config.BLUESMINDS_MODELS:
            if not hasattr(self, "_bluesminds_client") or not self._bluesminds_client:
                self._bluesminds_client = AsyncOpenAI(
                    base_url=config.BLUESMINDS_BASE_URL,
                    api_key=config.BLUESMINDS_API_KEY,
                    timeout=120.0,
                )
            return self._bluesminds_client, target_model

        if target_model in config.ZEN_MODELS:
            if not hasattr(self, "_zen_client") or not self._zen_client:
                self._zen_client = AsyncOpenAI(
                    base_url=config.ZEN_BASE_URL,
                    api_key=config.ZEN_API_KEY or "no-key-required",
                    timeout=120.0,
                )
            return self._zen_client, target_model

        if target_model in ["google/gemma-4-31b-it:free", "google/gemma-4-26b-a4b-it:free"]:
            if config.GOOGLE_GEMINI_API_KEY:
                if not hasattr(self, "_gemini_openai_client") or not self._gemini_openai_client:
                    self._gemini_openai_client = AsyncOpenAI(
                        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
                        api_key=config.GOOGLE_GEMINI_API_KEY,
                        timeout=120.0,
                    )
                mapped_model = "gemma-4-31b-it" if target_model == "google/gemma-4-31b-it:free" else "gemma-4-26b-a4b-it"
                return self._gemini_openai_client, mapped_model
            else:
                log.warning("GOOGLE_GEMINI_API_KEY not found. Using OpenRouter client.")
        return self.client, target_model


    def set_working_directory(self, path: str):
        """Set the working directory for file operations."""
        if os.path.isdir(path):
            self.working_directory = os.path.abspath(path)
            log.info(f"Working directory set to: {self.working_directory}")

    def reset(self):
        """Clear conversation history."""
        self.conversation_history = []
        log.info("JarvisCode conversation reset")

    def cancel(self):
        """Signal the agent to stop its current execution."""
        self._cancel_flag = True

    async def cleanup(self):
        """Clean up resources like the playwright browser."""
        if self._browser:
            await self._browser.close()
            self._browser = None
        if self._playwright:
            await self._playwright.stop()
            self._playwright = None
        self._page = None

    def _resolve_path(self, path: str) -> str:
        """Resolve a path relative to the working directory."""
        if os.path.isabs(path):
            return path
        return os.path.normpath(os.path.join(self.working_directory, path))

    # ─── Tool Implementations ─────────────────────────────────────────────

    def _tool_read_file(self, path: str, start_line: int = None, end_line: int = None) -> ToolExecution:
        """Read file contents with optional line range. Returns directory listing if given a dir."""
        resolved = self._resolve_path(path)
        try:
            if not os.path.exists(resolved):
                return ToolExecution("read_file", False, "",
                    f"Path not found: {resolved}\nWorking directory: {self.working_directory}")

            # If it's a directory, return a listing instead of crashing
            if os.path.isdir(resolved):
                entries = []
                try:
                    for entry in sorted(os.scandir(resolved), key=lambda e: (not e.is_dir(), e.name)):
                        prefix = "📁 " if entry.is_dir() else "📄 "
                        entries.append(f"  {prefix}{entry.name}")
                except PermissionError as pe:
                    return ToolExecution("read_file", False, "",
                        f"Permission denied listing directory: {resolved}")
                listing = f"── Directory: {resolved} ({len(entries)} items) ──\n" + "\n".join(entries)
                return ToolExecution("read_file", True, listing)

            with open(resolved, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()

            total = len(lines)
            start = max(1, start_line or 1)
            end = min(total, end_line or total)

            numbered_lines = [f"{i + 1:4d} | {lines[i].rstrip()}" for i in range(start - 1, end)]

            header = f"── {resolved} ({total} lines) ──"
            if start_line or end_line:
                header += f" [showing lines {start}-{end}]"

            return ToolExecution("read_file", True, header + "\n" + "\n".join(numbered_lines))

        except PermissionError:
            return ToolExecution("read_file", False, "",
                f"Permission denied: {resolved}. Make sure to pass a FILE path, not a directory.")
        except Exception as e:
            return ToolExecution("read_file", False, "", str(e))

    def _tool_write_file(self, path: str, content: str) -> ToolExecution:
        """Write content to a file, creating directories if needed."""
        resolved = self._resolve_path(path)
        try:
            # Guard: reject if path is (or would be) a directory
            if os.path.isdir(resolved):
                return ToolExecution("write_file", False, "",
                    f"Cannot write to a directory: {resolved}\n"
                    f"Please provide a full file path including filename and extension, "
                    f"e.g. {os.path.join(resolved, 'index.html')}")

            # Ensure the path has a filename component
            basename = os.path.basename(resolved)
            if not basename or not os.path.splitext(basename)[1]:
                # No extension — only allow known extensionless files
                extensionless_ok = {"makefile", "dockerfile", ".gitignore", ".env",
                                    "procfile", "readme", "license", "changelog"}
                if basename.lower() not in extensionless_ok:
                    log.warning(f"write_file: path '{resolved}' has no file extension — proceeding")

            parent = os.path.dirname(resolved)
            if parent:
                os.makedirs(parent, exist_ok=True)

            with open(resolved, "w", encoding="utf-8", newline="\n") as f:
                f.write(content)

            line_count = content.count("\n") + (1 if content and not content.endswith("\n") else 0)
            return ToolExecution("write_file", True,
                f"✓ Wrote {line_count} lines to {resolved}")

            
        except PermissionError:
            return ToolExecution("write_file", False, "",
                f"Permission denied: {resolved}\n"
                f"Ensure you are writing to a file path (not a directory) inside {self.working_directory}")
        except Exception as e:
            return ToolExecution("write_file", False, "", str(e))

    def _tool_edit_file(self, path: str, old_text: str, new_text: str) -> ToolExecution:
        """Replace exact text in a file."""
        resolved = self._resolve_path(path)
        try:
            if not os.path.exists(resolved):
                return ToolExecution("edit_file", False, "", f"File not found: {resolved}")
            
            with open(resolved, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            
            if old_text not in content:
                # Try to find a close match and show diff for debugging
                lines_old = old_text.splitlines()
                lines_content = content.splitlines()
                
                # Find best matching region
                best_match = ""
                best_ratio = 0
                for i in range(len(lines_content)):
                    chunk = "\n".join(lines_content[i:i + len(lines_old)])
                    ratio = difflib.SequenceMatcher(None, old_text, chunk).ratio()
                    if ratio > best_ratio:
                        best_ratio = ratio
                        best_match = chunk
                
                hint = ""
                if best_ratio > 0.6:
                    diff = difflib.unified_diff(
                        old_text.splitlines(), best_match.splitlines(),
                        lineterm="", fromfile="expected", tofile="found"
                    )
                    hint = f"\n\nClosest match ({best_ratio:.0%} similar):\n" + "\n".join(list(diff)[:20])
                
                return ToolExecution("edit_file", False, "",
                    f"old_text not found in {resolved}. The text must match exactly.{hint}")
            
            # Count occurrences
            count = content.count(old_text)
            if count > 1:
                return ToolExecution("edit_file", False, "",
                    f"old_text found {count} times in {resolved}. Please provide more context to make it unique.")
            
            new_content = content.replace(old_text, new_text, 1)
            
            with open(resolved, "w", encoding="utf-8", newline="\n") as f:
                f.write(new_content)
            
            # Generate a compact diff summary
            old_lines = old_text.count("\n") + 1
            new_lines = new_text.count("\n") + 1
            return ToolExecution("edit_file", True,
                f"✓ Edited {resolved}: replaced {old_lines} lines with {new_lines} lines")
            
        except Exception as e:
            return ToolExecution("edit_file", False, "", str(e))

    def _tool_bash(self, command: str, cwd: str = None, timeout: int = 120) -> ToolExecution:
        """Execute a shell command. Supports 'cd' to change persistent working directory.

        NOTE: sync — always dispatched via asyncio.to_thread so long builds/installs
        never freeze the JARVIS event loop (HUD, voice, other skills).
        """
        # Handle 'cd' specially to update the engine's state
        cmd_clean = command.strip()
        if cmd_clean.lower().startswith("cd ") or cmd_clean.lower() == "cd":
            new_path = cmd_clean[2:].strip().strip('"').strip("'")
            if not new_path:
                new_path = os.path.expanduser("~")
            
            resolved_new_path = self._resolve_path(new_path)
            if os.path.isdir(resolved_new_path):
                self.working_directory = resolved_new_path
                return ToolExecution("bash", True, f"Working directory changed to: {self.working_directory}")
            else:
                return ToolExecution("bash", False, "", f"Directory not found: {resolved_new_path}")

        work_dir = cwd if cwd and os.path.isdir(cwd) else self.working_directory
        try:
            result = subprocess.run(
                ["powershell", "-NoProfile", "-Command", command],
                capture_output=True,
                text=True,
                cwd=work_dir,
                timeout=timeout,
                encoding="utf-8",
                errors="replace"
            )
            
            output_parts = []
            if result.stdout.strip():
                output_parts.append(result.stdout.strip())
            if result.stderr.strip():
                output_parts.append(f"[stderr] {result.stderr.strip()}")
            
            output = "\n".join(output_parts) if output_parts else "(no output)"
            
            # Truncate very long outputs
            if len(output) > 8000:
                output = output[:4000] + "\n\n... [truncated] ...\n\n" + output[-4000:]
            
            success = result.returncode == 0
            return ToolExecution("bash", success, output,
                f"Exit code: {result.returncode}" if not success else None)
            
        except subprocess.TimeoutExpired:
            return ToolExecution("bash", False, "", f"Command timed out after {timeout}s")
        except Exception as e:
            return ToolExecution("bash", False, "", str(e))

    async def _tool_web_browser(self, action: str, url_or_query: str) -> ToolExecution:
        """Playwright-based web browsing, text extraction, and screenshotting."""
        try:
            # ── Lazy browser init ──────────────────────────────────────
            if not self._playwright:
                self._playwright = await async_playwright().start()
                self._browser = await self._playwright.chromium.launch(
                    headless=False,
                    args=["--window-size=1280,900", "--disable-infobars",
                          "--disable-blink-features=AutomationControlled"]
                )
                self._page = await self._browser.new_page(viewport={'width': 1280, 'height': 900})
                self._emit_browser_event("browser_init", "Browser launched")

            # ── Ensure screenshots folder ─────────────────────────────
            ss_dir = os.path.join(self.working_directory, "agent_screenshots")
            os.makedirs(ss_dir, exist_ok=True)

            # ── NAVIGATE / SEARCH ─────────────────────────────────────
            if action in ("navigate", "search"):
                target_url = url_or_query
                if action == "search" and not url_or_query.startswith("http"):
                    import urllib.parse
                    target_url = f"https://www.google.com/search?q={urllib.parse.quote_plus(url_or_query)}"
                elif not target_url.startswith("http"):
                    target_url = "https://" + target_url

                self._emit_browser_event("browser_navigating", target_url)
                await self._page.goto(target_url, wait_until="domcontentloaded", timeout=30000)
                await asyncio.sleep(1.5)
                self._emit_browser_event("browser_loaded", self._page.url)

                # Auto-extract text after navigation for smart results
                text = await self._page.evaluate("() => document.body.innerText")
                cleaned = re.sub(r'\n{3,}', '\n\n', text).strip()[:4000]
                return ToolExecution("web_browser", True,
                    f"Navigated to {self._page.url}\n\nPage Content:\n{cleaned}")

            # ── SCROLL ────────────────────────────────────────────────
            elif action == "scroll":
                self._emit_browser_event("browser_scrolling", "Scrolling page...")
                await self._page.evaluate("window.scrollBy(0, window.innerHeight * 0.8)")
                await asyncio.sleep(0.5)
                self._emit_browser_event("browser_scrolled", "Scrolled down")
                return ToolExecution("web_browser", True, "Scrolled down")

            # ── EXTRACT ───────────────────────────────────────────────
            elif action == "extract":
                self._emit_browser_event("browser_extracting", "Extracting page content...")
                text = await self._page.evaluate("() => document.body.innerText")
                cleaned = re.sub(r'\n{3,}', '\n\n', text).strip()[:4000]
                return ToolExecution("web_browser", True, f"Extracted Text:\n{cleaned}")

            # ── SCREENSHOT ────────────────────────────────────────────
            elif action == "screenshot":
                self._emit_browser_event("browser_screenshot", "Taking screenshot...")
                screenshot_bytes = await self._page.screenshot(full_page=True, type="jpeg", quality=60)

                # Save to disk
                import time as _time
                filename = f"screenshot_{int(_time.time())}.jpg"
                filepath = os.path.join(ss_dir, filename)
                with open(filepath, "wb") as f:
                    f.write(screenshot_bytes)

                b64 = base64.b64encode(screenshot_bytes).decode("utf-8")
                self._emit_browser_event("browser_screenshot_done", filepath)
                return ToolExecution("web_browser", True,
                    f"Screenshot saved: {filepath}",
                    metadata={"images": [b64], "screenshot_path": filepath})

            return ToolExecution("web_browser", False, f"Unknown action: {action}")

        except Exception as e:
            self._emit_browser_event("browser_error", str(e))
            return ToolExecution("web_browser", False, "", str(e))

    def _emit_browser_event(self, event_type: str, detail: str):
        """Emit a browser lifecycle event via the callback (if set)."""
        if hasattr(self, '_browser_event_cb') and self._browser_event_cb:
            try:
                self._browser_event_cb(event_type, detail)
            except Exception:
                pass

    async def _take_live_thumbnail(self) -> Optional[bytes]:
        """Take a small viewport screenshot for the live preview thumbnail."""
        if self._page and not self._page.is_closed():
            try:
                return await self._page.screenshot(type="jpeg", quality=40)
            except Exception:
                return None
        return None

    async def _execute_tool(self, name: str, args: dict) -> ToolExecution:
        """Dispatch a tool call to the appropriate handler."""
        # Run pre-hooks
        for hook in self.pre_tool_hooks:
            try:
                hook(name, args)
            except Exception:
                pass
        
        # File/shell tools are sync — run them in a worker thread so a slow
        # disk operation or a minutes-long build never blocks the event loop.
        if name == "read_file":
            result = await asyncio.to_thread(
                self._tool_read_file,
                args.get("path", ""),
                args.get("start_line"),
                args.get("end_line")
            )
        elif name == "write_file":
            result = await asyncio.to_thread(
                self._tool_write_file,
                args.get("path", ""),
                args.get("content", "")
            )
        elif name == "edit_file":
            result = await asyncio.to_thread(
                self._tool_edit_file,
                args.get("path", ""),
                args.get("old_text", ""),
                args.get("new_text", "")
            )
        elif name == "bash":
            result = await asyncio.to_thread(
                self._tool_bash,
                args.get("command", ""),
                args.get("cwd"),
                args.get("timeout", 120)
            )
        elif name == "web_browser":
            result = await self._tool_web_browser(
                args.get("action", "navigate"),
                args.get("url_or_query", "")
            )
        elif name == "finish":
            # The 'finish' tool doesn't do much on its own, it's a signal
            result = ToolExecution("finish", True, f"Task completed: {args.get('summary', 'Done.')}")
        elif name in self.skill_handlers:
            # Execute dynamic skill
            try:
                res = await self.skill_handlers[name](**args)
                # Convert SkillResult to ToolExecution if needed
                if hasattr(res, "success"):
                    result = ToolExecution(name, res.success, res.to_string(), res.error, res.metadata)
                else:
                    result = ToolExecution(name, True, str(res))
            except Exception as e:
                result = ToolExecution(name, False, "", str(e))
        else:
            result = ToolExecution(name, False, "", f"Unknown tool: {name}")
        
        # Run post-hooks
        for hook in self.post_tool_hooks:
            try:
                hook(name, args, result)
            except Exception:
                pass
        
        return result

    # ─── Tool Summary Builder ─────────────────────────────────────────────

    def _build_tool_summary(self, tool_name: str, args: dict) -> str:
        """Generate a commit-message-style summary for a tool call."""
        if tool_name == "read_file":
            path = args.get("path", "unknown")
            basename = os.path.basename(path)
            start = args.get("start_line")
            end = args.get("end_line")
            if start and end:
                return f"Read {basename} (lines {start}-{end})"
            return f"Read {basename}"

        elif tool_name == "write_file":
            path = args.get("path", "unknown")
            basename = os.path.basename(path)
            content = args.get("content", "")
            line_count = content.count("\n") + 1
            return f"Write {basename} ({line_count} lines)"

        elif tool_name == "edit_file":
            path = args.get("path", "unknown")
            basename = os.path.basename(path)
            old = args.get("old_text", "")
            new = args.get("new_text", "")
            old_lines = old.count("\n") + 1
            new_lines = new.count("\n") + 1
            return f"Edit {basename} ({old_lines}→{new_lines} lines)"

        elif tool_name == "bash":
            cmd = args.get("command", "").strip()
            if cmd.lower().startswith("cd "):
                path = cmd[2:].strip()
                return f"Change directory: {path}"
            # Shorten long commands but keep them informative
            if len(cmd) > 60:
                cmd = cmd[:57] + "..."
            return f"Run: {cmd}"

        elif tool_name == "web_browser":
            act = args.get("action", "browse")
            target = args.get("url_or_query", "")
            if act == "search":
                return f"🔍 Search: {target[:60]}"
            elif act == "navigate":
                return f"🌐 Navigate: {target[:60]}"
            elif act == "screenshot":
                return "📸 Taking screenshot"
            elif act == "scroll":
                return "⬇ Scrolling page"
            elif act == "extract":
                return "📄 Extracting content"
            return f"🌐 {act}: {target[:40]}"

        elif tool_name == "finish":
            return f"🏁 Finish: {args.get('summary', 'Task complete')}"

        return f"{tool_name}"

    # ─── Resilient LLM Call ───────────────────────────────────────────────

    async def _llm_call_with_retry(self, messages: list, tools: list,
                                   max_tokens: int = 8192, temperature: float = 0.2):
        """
        Call the LLM with automatic retry for recoverable errors:
        - 400 Unterminated string (model JSON truncated): retry with lower max_tokens
        - 429 Rate limit: wait and retry
        - 5xx Server error: wait and retry
        """
        import asyncio as _asyncio
        token_limits = [max_tokens, 4096, 2048]  # Try progressively smaller if truncation
        last_error = None

        for attempt, limit in enumerate(token_limits):
            try:
                client, model = self._get_client_and_model()
                is_bluesminds = (self.model in config.BLUESMINDS_MODELS)
                is_zen = (self.model in config.ZEN_MODELS)
                kwargs = {
                    "model": model,
                    "messages": messages,
                    "max_tokens": limit,
                    "temperature": temperature,
                    "stream": False,
                }
                if tools:
                    kwargs["tools"] = tools
                    if not is_bluesminds and not is_zen:
                        kwargs["tool_choice"] = "auto"
                response = await client.chat.completions.create(**kwargs)
                return response

            except Exception as e:
                err_str = str(e)
                last_error = e

                # Any 400 from provider = malformed request (usually JSON truncation or
                # a null/delimiter issue). Retry with progressively smaller token limits.
                if "400" in err_str:
                    if attempt < len(token_limits) - 1:
                        log.warning(
                            f"LLM 400 provider error (limit={limit}, attempt={attempt+1}), "
                            f"retrying with max_tokens={token_limits[attempt + 1]}. "
                            f"Detail: {err_str[:200]}"
                        )
                        await _asyncio.sleep(1 + attempt)
                        continue
                    else:
                        raise  # All token limits exhausted

                # 404 from OpenRouter = no tool-capable endpoint found or image input not supported
                # Retry after a delay — OpenRouter may route to a different provider,
                # OR automatically fallback to a safe model if the current one lacks capabilities.
                elif "404" in err_str:
                    if "image input" in err_str.lower() and self.model != config.JARVIS_CODE_MODELS[0]:
                        log.warning(f"LLM 404 (model {self.model} does not support image input). Automatically delegating to default model: {config.JARVIS_CODE_MODELS[0]}")
                        self.model = config.JARVIS_CODE_MODELS[0]
                        # Immediate retry with the fallback model
                        continue
                        
                    if attempt < len(token_limits) - 1:
                        wait = 5 * (attempt + 1)
                        log.warning(f"LLM 404 (no tool-capable endpoint), retrying in {wait}s")
                        await _asyncio.sleep(wait)
                        continue
                    else:
                        raise

                # 429 rate limit — back off
                elif "429" in err_str:
                    wait = 10 * (attempt + 1)
                    log.warning(f"LLM rate limited (429), waiting {wait}s before retry")
                    await _asyncio.sleep(wait)
                    continue

                # 5xx server error — short backoff
                elif any(code in err_str for code in ["500", "502", "503", "504"]):
                    if attempt < len(token_limits) - 1:
                        wait = 3 * (attempt + 1)
                        log.warning(f"LLM server error, retrying in {wait}s")
                        await _asyncio.sleep(wait)
                        continue
                    else:
                        raise

                else:
                    raise  # Unknown error — propagate immediately

        raise last_error

    # ─── History Integrity ────────────────────────────────────────────────

    def _repair_orphaned_tool_calls(self):
        """Ensure every assistant tool_call has a matching tool response.

        If an exception interrupts the loop between logging the assistant
        message and appending its tool results, the history becomes invalid
        and EVERY subsequent API call 400s — killing the task with no
        recovery. Synthesize error responses for the missing ids instead.
        """
        answered = {m.get("tool_call_id") for m in self.conversation_history
                    if m.get("role") == "tool"}
        for i, msg in enumerate(self.conversation_history):
            if msg.get("role") != "assistant" or not msg.get("tool_calls"):
                continue
            missing = [tc for tc in msg["tool_calls"] if tc["id"] not in answered]
            if not missing:
                continue
            insert_at = i + 1
            while (insert_at < len(self.conversation_history)
                   and self.conversation_history[insert_at].get("role") == "tool"):
                insert_at += 1
            for tc in missing:
                self.conversation_history.insert(insert_at, {
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": "ERROR: execution was interrupted before this tool ran. Retry if still needed.",
                })
                insert_at += 1
                log.warning(f"Repaired orphaned tool_call {tc['id']} ({tc['function']['name']})")

    def _trim_history(self, max_messages: int = 40, keep_tail: int = 25):
        """Trim old history without corrupting it.

        Guarantees: the system prompt and the ORIGINAL user request always
        survive (so the model never forgets the goal), and the cut never
        lands between an assistant tool_call message and its tool responses
        (which would make the history invalid for every provider).
        """
        if len(self.conversation_history) <= max_messages:
            return
        head = [self.conversation_history[0]]  # system prompt
        first_user = next((m for m in self.conversation_history[1:]
                           if m.get("role") == "user"), None)

        cut = len(self.conversation_history) - keep_tail
        # Never start the tail on a tool response — walk forward to a safe boundary.
        while (cut < len(self.conversation_history)
               and self.conversation_history[cut].get("role") == "tool"):
            cut += 1
        tail = self.conversation_history[cut:]

        if first_user is not None and first_user not in tail:
            head.append({"role": "user",
                         "content": f"[ORIGINAL TASK — for reference]\n{first_user.get('content', '')}"})
        self.conversation_history = head + tail

    # ─── Agentic Loop ─────────────────────────────────────────────────────

    async def run(self, user_message: str, event_callback: Callable[[CodeAgentEvent], None] = None) -> str:
        """
        Execute the agentic loop for a user request.
        
        Args:
            user_message: The user's coding request
            event_callback: Optional callback for real-time UI updates
            
        Returns:
            The final text response from the agent
        """
        self.is_running = True
        self._cancel_flag = False
        
        def emit(event: CodeAgentEvent):
            if event_callback:
                try:
                    event_callback(event)
                except Exception as cb_err:
                    log.warning(f"Event callback error: {cb_err}")

        # Build system prompt with current context
        system_prompt = JARVIS_CODE_SYSTEM_PROMPT.format(cwd=self.working_directory)
        
        # Initialize or update system message
        if not self.conversation_history:
            self.conversation_history.append({"role": "system", "content": system_prompt})
        else:
            self.conversation_history[0] = {"role": "system", "content": system_prompt}
        
        # Add user message
        self.conversation_history.append({"role": "user", "content": user_message})
        emit(CodeAgentEvent("thinking", "Processing request..."))
        
        iteration = 0
        final_response = ""
        consecutive_errors = 0      # breaker: stop after repeated engine failures
        recent_failed_calls: list[str] = []  # loop guard: same failing call repeated

        while iteration < self.max_iterations:
            if self._cancel_flag:
                emit(CodeAgentEvent("error", "Cancelled by user."))
                self.is_running = False
                return "Operation cancelled."
            
            iteration += 1
            
            try:
                # Smart pruning: if history is getting long, truncate old tool results
                if len(self.conversation_history) > 15:
                    for i in range(1, len(self.conversation_history) - 5):
                        msg = self.conversation_history[i]
                        if msg["role"] == "tool":
                            content = msg.get("content", "")
                            # If content is an image_url array, prune to text-only
                            if isinstance(content, list):
                                text_parts = [c.get("text", "") for c in content if c.get("type") == "text"]
                                pruned = " ".join(text_parts)[:200] + "... [Old result with images pruned] ..."
                                msg["content"] = pruned
                            elif isinstance(content, str) and len(content) > 500:
                                msg["content"] = content[:200] + "... [Old result pruned to save context] ..."

                # Long-horizon protection: also cap message COUNT mid-run so an
                # 80-iteration project can't overflow the context window.
                self._trim_history(max_messages=70, keep_tail=48)

                combined_tools = JARVIS_CODE_TOOLS + self.dynamic_tools

                response = await self._llm_call_with_retry(
                    messages=self.conversation_history,
                    tools=combined_tools,
                    max_tokens=8192,
                    temperature=0.1,  # Even lower temperature for better JSON
                )
                
                message = response.choices[0].message
                
                # Build the assistant message for history.
                # IMPORTANT: Always use "" not None for content.
                # Several providers (Nvidia via OpenRouter) fail JSON parsing
                # when they see null for the content field at the start of the object.
                assistant_msg = {
                    "role": "assistant",
                    "content": message.content if message.content else ""
                }
                if message.tool_calls:
                    assistant_msg["tool_calls"] = []
                    for tc in message.tool_calls:
                        args_str = tc.function.arguments
                        try:
                            if args_str:
                                json.loads(args_str)
                        except json.JSONDecodeError:
                            # Sanitize bad JSON to prevent strict providers (like Nvidia) from crashing on the next turn
                            args_str = "{}"
                            
                        assistant_msg["tool_calls"].append({
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": args_str
                            }
                        })
                self.conversation_history.append(assistant_msg)
                
                # If no tool calls, check if the model is trying to finish without using the tool
                if not message.tool_calls:
                    # If the model didn't call 'finish', it's not actually done.
                    # Use role "user": many providers reject a system message
                    # appearing after assistant/tool messages (hard 400).
                    prompt = "[SYSTEM] You sent a response without calling any tools. If you are finished, you MUST use the 'finish' tool. If you are not finished, continue with the task using the appropriate tools (write_file, edit_file, bash, etc.)."
                    self.conversation_history.append({"role": "user", "content": prompt})
                    emit(CodeAgentEvent("thinking", "Validating completion status..."))
                    continue
                
                # Execute tool calls
                has_finished = False
                finish_summary = ""
                for tc_index, tc in enumerate(message.tool_calls):
                    tool_name = tc.function.name
                    if tool_name == "finish":
                        has_finished = True
                    call_key = f"{tc.id}"  # Unique per-call key for HUD pairing
                    try:
                        tool_args = json.loads(tc.function.arguments) if tc.function.arguments else {}
                    except json.JSONDecodeError as jde:
                        # Model produced malformed JSON for tool args — report and skip this call
                        log.warning(f"Malformed tool args for {tool_name}: {jde}")
                        bad_args_msg = (
                            f"SYSTEM: Tool call '{tool_name}' had malformed JSON arguments "
                            f"and was skipped. Error: {jde}. "
                            f"Please retry with valid JSON arguments."
                        )
                        emit(CodeAgentEvent("tool_result", bad_args_msg, tool_name=tool_name,
                            metadata={"success": False, "_call_key": call_key,
                                      "summary": f"Malformed args for {tool_name}"}))
                        self.conversation_history.append({
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "content": bad_args_msg
                        })
                        continue  # Skip to next tool call
                    
                    if tool_name == "finish":
                        finish_summary = tool_args.get("summary", "")

                    # Build a commit-message-style summary for this tool call
                    summary = self._build_tool_summary(tool_name, tool_args)

                    # Emit tool call event — include unique call_key so HUD can pair call↔result
                    emit(CodeAgentEvent("tool_call", summary, tool_name=tool_name,
                        metadata={**tool_args, "_summary": summary, "_call_key": call_key}))

                    # ── Loop guard: same call failing over and over ──
                    call_sig = f"{tool_name}:{json.dumps(tool_args, sort_keys=True)[:500]}"
                    if recent_failed_calls.count(call_sig) >= 2:
                        guard_msg = (
                            f"BLOCKED: you already tried this exact {tool_name} call "
                            f"{recent_failed_calls.count(call_sig)} times and it failed each time. "
                            f"Do NOT repeat it. Change approach: re-read the file to get exact "
                            f"current text, try a different command, or break the step down."
                        )
                        emit(CodeAgentEvent("tool_result", guard_msg, tool_name=tool_name,
                            metadata={"success": False, "_call_key": call_key, "summary": f"Loop guard: {tool_name}"}))
                        self.conversation_history.append({
                            "role": "tool", "tool_call_id": tc.id, "content": guard_msg})
                        continue

                    # Execute
                    result = await self._execute_tool(tool_name, tool_args)

                    # Track failures for the loop guard (keep a short window)
                    if not result.success:
                        recent_failed_calls.append(call_sig)
                        recent_failed_calls[:] = recent_failed_calls[-12:]
                    else:
                        recent_failed_calls[:] = [s for s in recent_failed_calls if s != call_sig]
                    
                    # Format output for LLM context (truncated if needed)
                    full_output = result.output if result.success else f"ERROR: {result.error}\n{result.output}"
                    llm_output = full_output
                    if len(llm_output) > 8000:
                        llm_output = llm_output[:4000] + "\n...[truncated]...\n" + llm_output[-4000:]
                    
                    # Emit tool result — include same call_key for reliable HUD pairing
                    emit(CodeAgentEvent("tool_result", full_output, tool_name=tool_name,
                        metadata={
                            "success": result.success,
                            "full_output": full_output,
                            "args": tool_args,
                            "summary": summary,
                            "_call_key": call_key,
                            **result.metadata,  # Forward screenshot_path etc.
                        }))
                    
                    content_block = llm_output
                    if "images" in result.metadata and result.metadata["images"]:
                        content_block = [{"type": "text", "text": llm_output}]
                        for img in result.metadata["images"]:
                            content_block.append({
                                "type": "image_url",
                                "image_url": {"url": f"data:image/jpeg;base64,{img}"}
                            })
                    
                    # Add tool result to conversation
                    self.conversation_history.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": content_block
                    })
                
                if has_finished:
                    final_response = clean_thinking_tags(
                        message.content or finish_summary or "Task completed successfully.")
                    # Safety net: strip code blocks from response text
                    if "```" in final_response:
                        cleaned = re.sub(r'```[\s\S]*?```', '', final_response).strip()
                        if len(cleaned) < 50:
                            cleaned = "Task completed. All code has been written to the project files."
                        final_response = cleaned
                    emit(CodeAgentEvent("response", final_response))
                    break
                
                # If the LLM also had text content alongside tool calls, capture it
                if message.content:
                    cleaned_content = clean_thinking_tags(message.content)
                    if cleaned_content:
                        emit(CodeAgentEvent("thinking", cleaned_content))

                consecutive_errors = 0  # this round succeeded — reset the breaker

            except Exception as e:
                err_str = str(e)
                error_msg = f"Engine error: {err_str}"
                log.error(f"[red]JarvisCode error:[/red] {error_msg}")
                emit(CodeAgentEvent("error", error_msg))

                # The exception may have interrupted us mid-tool-execution,
                # leaving assistant tool_calls without responses — which makes
                # every subsequent API call fail. Repair before retrying.
                self._repair_orphaned_tool_calls()

                consecutive_errors += 1
                if consecutive_errors >= 3:
                    final_response = (f"I hit {consecutive_errors} errors in a row and stopped to avoid "
                                      f"spinning: {error_msg}. Work so far is saved in "
                                      f"{self.working_directory} — say 'continue' to resume from here.")
                    emit(CodeAgentEvent("response", final_response))
                    break

                # Parallel / Fallback Agent Architecture
                fallback_model = config.JARVIS_CODE_MODELS[0]
                if self.model != fallback_model:
                    log.warning(f"Model {self.model} failed mid-project. Auto-delegating to {fallback_model} to ensure delivery.")
                    emit(CodeAgentEvent("thinking", f"Model {self.model} hit an error. Delegating to backup model ({fallback_model}) to finish the task..."))

                    self.model = fallback_model
                    # role "user", not "system": providers reject mid-run system messages
                    self.conversation_history.append({
                        "role": "user",
                        "content": f"[SYSTEM] CRITICAL EVENT: The previous AI model processing this task encountered a fatal error: {err_str}.\nYou are a backup model taking over mid-task. Review the history to understand the goal, pick up exactly where the previous model left off, and complete the task successfully. Do not restart from the beginning unless absolutely necessary."
                    })
                    continue

                # Feed the error back into history for another attempt
                self.conversation_history.append({"role": "user", "content": f"[SYSTEM] ERROR: {err_str}. Please try to recover by using smaller tool calls or checking your JSON syntax."})
                final_response = f"I encountered a technical error: {error_msg}"
                continue

        if iteration >= self.max_iterations:
            final_response = "I've reached the maximum number of steps for this task. Here's what I've accomplished so far — please review and let me know if you'd like me to continue."
            emit(CodeAgentEvent("response", final_response))

        # Trim old history at safe boundaries (keeps system prompt + original task,
        # never splits an assistant tool_call from its tool responses)
        self._trim_history(max_messages=40, keep_tail=25)

        self.is_running = False
        return final_response
