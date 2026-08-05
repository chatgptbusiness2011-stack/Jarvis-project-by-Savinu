"""
JARVIS Agent â€” Orchestrator
Main event loop that ties voice, brain, and skills together.
This is the heart of JARVIS.
"""

import asyncio
import json
import os
import config
from core.brain import JarvisBrain
from core.voice import JarvisVoice
from core.proactive import ProactiveRoutineEngine
from skills.base_skill import BaseSkill, SkillResult
from skills.web_search import WebSearchSkill
from skills.default_web_search import DefaultWebSearchSkill
from skills.app_control import AppControlSkill
from skills.reminder import ReminderSkill
from skills.schedule_task import ScheduleTaskSkill
from skills.system_control import SystemControlSkill
from skills.computer_use import ComputerUseSkill
from skills.media_control import MediaControlSkill
from skills.clipboard import ClipboardSkill
from skills.visual_creator import VisualCreatorSkill
from skills.remotion_skill import RemotionSkill
from skills.video_router import VideoRouterSkill
from skills.video_edit_skill import VideoEditSkill, VoiceoverEditSkill
from skills.image_generation import ImageGenerationSkill
from skills.music_generation import MusicGenerationSkill
from skills.file_system import FileSystemSkill
from skills.document_skill import DocumentSkill
from skills.google_workspace import GoogleWorkspaceSkill
from skills.slack_skill import SlackSkill
from skills.notion_skill import NotionSkill
from skills.spotify_skill import SpotifySkill
from skills.github_skill import GitHubSkill
from integrations.whatsapp import WhatsAppIntegration
from integrations.discord_bot import DiscordIntegration
from integrations.telegram_bot import TelegramIntegration
from core.cron_manager import CronManager
from skills.document_reader import DocumentReaderSkill
from skills.screen_processor import ScreenProcessorSkill
from skills.maps_skill import MapsSkill
from skills.webcam import WebcamSkill
from utils.logger import get_logger

log = get_logger(__name__)


class JarvisOrchestrator:
    """
    Central orchestrator that connects voice, brain, and skills.
    Manages the full conversation loop:
    User speaks/types â†’ Brain thinks â†’ Skills execute â†’ JARVIS responds.
    """

    def __init__(self):
        # 1. Access Authentication & User State
        from core.auth import auth_manager
        from utils.paths import get_data_dir
        user_name = auth_manager.current_user or "Guest"

        # 2. Initialize core modules
        self.brain = JarvisBrain()
        self.voice = JarvisVoice(orchestrator=self)

        # 3. Initialize Smart Memory for the specific user (persistent beside .exe)
        self.brain.memory.initialize_for_user(user_name, get_data_dir())
        log.info(f"Memory System initialized for user: [bold cyan]{user_name}[/bold cyan]")

        # 4. Initialize skills
        self.skills: dict[str, BaseSkill] = {}
        self._register_skills()
        
        # 5. Pass tool definitions to brain
        self._sync_brain_tools()
        self.proactive = ProactiveRoutineEngine(self)

        # State
        self.is_running = False
        self._pending_voice_text = ""
        self.pending_routine: dict | None = None
        self.pending_routine_message = ""

        # Connector manager owns enable flags, tokens and live connector state.
        # It must exist before the bridges â€” they report their status into it.
        from core.connectors import ConnectorManager
        self.connectors = ConnectorManager(self)

        # Initialize Integrations
        self.whatsapp = WhatsAppIntegration(self)
        self.discord = DiscordIntegration(self)
        self.telegram = TelegramIntegration(self)

        # Initialize Cron Manager
        self.cron_manager = CronManager(self)

        # File Upload Management
        self.uploaded_files = []
        self.uploads_dir = os.path.join(get_data_dir(), "uploads")
        os.makedirs(self.uploads_dir, exist_ok=True)

        log.info("[bold green]JARVIS Orchestrator initialized[/bold green]")

    def handle_file_upload(self, file_path: str) -> dict:
        """Process an uploaded file: move to uploads dir and register it."""
        import shutil
        try:
            filename = os.path.basename(file_path)
            dest_path = os.path.join(self.uploads_dir, filename)
            
            # Handle collision
            if os.path.exists(dest_path):
                base, ext = os.path.splitext(filename)
                dest_path = os.path.join(self.uploads_dir, f"{base}_{int(asyncio.get_event_loop().time())}{ext}")
            
            shutil.copy2(file_path, dest_path)
            file_info = {
                "name": os.path.basename(dest_path),
                "path": dest_path,
                "type": os.path.splitext(dest_path)[1].lower()
            }
            self.uploaded_files.append(file_info)
            log.info(f"File uploaded and registered: {file_info['name']}")
            return file_info
        except Exception as e:
            log.error(f"Failed to handle file upload: {e}")
            return {}

    def _register_skills(self):
        """Register all available skills."""
        skill_instances = [
            DefaultWebSearchSkill(),
            WebSearchSkill(),
            AppControlSkill(),
            ReminderSkill(),
            ScheduleTaskSkill(),
            SystemControlSkill(),
            ComputerUseSkill(),
            MediaControlSkill(),
            ClipboardSkill(),
            VisualCreatorSkill(),
            VideoRouterSkill(),      # create_video â€” Remotion/HyperFrames chooser
            VideoEditSkill(),        # edit_video â€” targeted edits + re-render
            VoiceoverEditSkill(),    # edit_voiceover â€” rephrase/trim/cut/speed
            ImageGenerationSkill(),
            MusicGenerationSkill(),  # generate_music â€” local ACE-Step / Stable Audio
            FileSystemSkill(),
            DocumentSkill(),
            GoogleWorkspaceSkill(),
            SlackSkill(),
            NotionSkill(),
            SpotifySkill(),
            GitHubSkill(),
            DocumentReaderSkill(),
            ScreenProcessorSkill(),
            MapsSkill(),
            WebcamSkill(),
        ]

        for skill in skill_instances:
            skill.orchestrator = self
            self.skills[skill.name] = skill
            log.info("  Registered skill: [cyan]%s[/cyan]", skill.name)

        # Aliases for models that use different names for the same core skills
        if "document_skills" in self.skills:
            self.skills["pdf_extractor"] = self.skills["document_skills"]
        
        if "manage_files" in self.skills:
            self.skills["Read"] = self.skills["manage_files"]
            self.skills["Glob"] = self.skills["manage_files"]
            self.skills["file_operations"] = self.skills["manage_files"]

    def _sync_brain_tools(self):
        """Send all skill tool definitions to the brain."""
        tool_defs = []
        for name, skill in self.skills.items():
            # Standard skill tool
            if name != "list_reminders":
                t_def = skill.get_tool_definition()
                t_def["function"]["name"] = name # Override with the registered name (supports aliases)
                tool_defs.append(t_def)
        
        # Add special case for list_reminders
        reminder_skill = self.skills.get("set_reminder")
        if reminder_skill and hasattr(reminder_skill, "get_list_tool_definition"):
            t_def = reminder_skill.get_list_tool_definition()
            tool_defs.append(t_def)
        
        self.brain.set_tool_definitions(tool_defs)

    async def run(self, use_voice: bool = False, use_gui: bool = True, use_screenshare: bool = False, use_hud: bool = False):
        """
        Main loop â€” start JARVIS.

        Args:
            use_voice: If True, use Gemini Live API for voice.
            use_gui: If True, launch the modern Graphical User Interface.
            use_screenshare: If True, start in screen share mode.
        """
        self.is_running = True

        # Start Web API Backend
        from core.web_server import start_web_server_async
        await start_web_server_async(self)

        # Start external integrations the user left enabled. Runs in the
        # background so a slow WhatsApp/Discord handshake never delays the HUD.
        asyncio.create_task(self.connectors.autostart())

        # Start background cron jobs manager
        await self.cron_manager.start()

        # Handle voice connection if requested
        if use_voice:
            connected = await self.voice.connect()
            if not connected:
                log.info("[yellow]Voice unavailable â€” continuing without live voice[/yellow]")

        if use_hud:
            await self._hud_loop(use_voice)
        elif use_gui:
            await self._gui_loop(use_voice, use_screenshare)
        else:
            if use_voice:
                await self._voice_loop()
            else:
                await self._text_loop()

    async def _hud_loop(self, use_voice: bool):
        """Headless service loop for the web HUD (jarvis_hud.py).

        The pywebview window renders ui/web_hud and talks to us over
        /ws/chat, so no tkinter loop is needed â€” we just keep services
        alive until the window closes and sets is_running = False.
        """
        log.info("[bold cyan]HUD mode active â€” services running headless[/bold cyan]")
        from core.web_server import broadcast_chat

        if use_voice:
            async def on_transcript(role: str, text: str):
                if text.strip():
                    await broadcast_chat({"type": "transcript", "role": role, "content": text})

            asyncio.create_task(self.voice.listen_continuous(on_transcript))

        # Poll voice speaking state so the HUD orb can glow while JARVIS talks
        speaking_prev = False
        while self.is_running:
            await asyncio.sleep(0.25)
            speaking = bool(getattr(self.voice, "is_speaking", False))
            if speaking != speaking_prev:
                speaking_prev = speaking
                await broadcast_chat({"type": "speaking", "content": speaking})
        await self._shutdown()

    async def _gui_loop(self, use_voice: bool, use_screenshare: bool = False):
        """Graphical interaction loop using CustomTkinter."""
        from ui.jarvis_gui import JarvisGUI
        from async_tkinter_loop import main_loop
        
        gui = JarvisGUI(self, use_voice=use_voice)
        self.gui = gui
        if use_screenshare:
            # Use a slight delay to ensure the window is mapped before resizing
            gui.after(1000, lambda: gui.toggle_screen_share(initial=True))
        
        # If voice is enabled, start the voice listener in the background
        if use_voice:
            asyncio.create_task(self._voice_loop_background(gui))
            
        # Start proactive check
        asyncio.create_task(self._proactive_startup_check(gui))
            
        log.info("[bold green]GUI mode active[/bold green]")
        await main_loop(gui)
        
        # Shutdown after GUI closes
        await self._shutdown()

    async def _voice_loop_background(self, gui):
        """Background voice listener for GUI mode."""
        async def on_transcript(role: str, text: str):
            if not text.strip(): return
            if hasattr(gui, "webcam_assistant_win") and gui.webcam_assistant_win and gui.webcam_assistant_win.winfo_exists():
                win = gui.webcam_assistant_win
                if role == "user":
                    win._schedule_ui(lambda: win.on_user_input(text))
                else:
                    win._schedule_ui(lambda: win.on_jarvis_response(text))
            else:
                if role == "user":
                    gui.on_user_input(text)
                else:
                    gui.on_jarvis_response(text)

        await self.voice.listen_continuous(on_transcript)

    async def _text_loop(self):
        """Text-based interaction loop."""
        from ui.console_ui import JarvisConsoleUI
        from ui.terminal_code_hud import TerminalCodeHUD
        from core.jarvis_code import JarvisCodeEngine
        
        ui = JarvisConsoleUI()
        ui.show_welcome()
        asyncio.create_task(self._proactive_startup_check(ui))

        # Initialize coding engine for terminal use
        code_engine = JarvisCodeEngine()
        for name, skill in self.skills.items():
            try:
                t_def = skill.get_tool_definition()
                t_def["function"]["name"] = name
                
                async def skill_wrapper(s=skill, **args):
                    return await s.execute(**args)
                
                code_engine.register_skill(t_def, skill_wrapper)
            except Exception as skill_err:
                log.warning(f"Failed to register skill {name} with coding engine: {skill_err}")

        while self.is_running:
            try:
                # Get user input through the terminal UI when available.
                if hasattr(ui, "get_input"):
                    user_input = await ui.get_input()
                else:
                    user_input = await self.voice.get_text_input()

                if not user_input or not user_input.strip():
                    continue

                command_text = user_input.strip()
                command_lower = command_text.lower()

                if command_lower in ("/help", "help"):
                    ui.show_help()
                    continue

                # SPECIAL COMMAND: JARVIS CODE
                if command_lower in ("jarvis code", "code", "/code") or command_lower.startswith("/code "):
                    ui.show_status("Initializing JARVIS CODE terminal...")
                    initial_task = command_text[6:].strip() if command_lower.startswith("/code ") else None
                    hud = TerminalCodeHUD(code_engine)
                    await hud.run(initial_task=initial_task)
                    ui.show_status("Exited Jarvis Code.")
                    continue

                # SPECIAL COMMAND: JARVIS WEB
                if command_lower in ("jarvis web", "web", "/web"):
                    ui.show_status("Launching JARVIS Web Dashboard...")
                    import subprocess
                    import webbrowser
                    import os
                    dashboard_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web_dashboard")
                    subprocess.Popen("npm run dev", cwd=dashboard_dir, shell=True)
                    await asyncio.sleep(2)
                    webbrowser.open("http://localhost:5173")
                    ui.show_status("Web Dashboard running.")
                    continue


                # Check for exit commands
                if command_lower in ("exit", "quit", "bye", "goodbye", "shutdown", "/exit", "/quit"):
                    ui.show_jarvis_response(
                        "Goodbye, Sir. It was a pleasure assisting you. JARVIS signing off."
                    )
                    # Speak farewell
                    await self.voice.speak(
                        "Goodbye, Sir. It was a pleasure assisting you. JARVIS signing off."
                    )
                    self.is_running = False
                    break

                # Check for clear/reset
                if command_lower in ("clear", "reset", "new conversation", "/clear", "/reset", "/new"):
                    self.brain.reset_conversation()
                    ui.show_status("Conversation cleared. Fresh start, Sir.")
                    continue

                # Process through the brain
                ui.show_thinking()
                response = await self._process_message(user_input, ui)

                # Display and speak the response
                if response:
                    ui.show_jarvis_response(response)
                    # TTS â€” speak the response
                    await self.voice.speak(response)

                # Trim history if needed
                self.brain.trim_history()

            except KeyboardInterrupt:
                ui.show_status("\nJARVIS shutting down...")
                self.is_running = False
                break
            except EOFError:
                self.is_running = False
                break
            except Exception as e:
                from rich.markup import escape
                log.error("[red]Loop error:[/] %s", escape(str(e)))
                continue

        await self._shutdown()

    async def _voice_loop(self):
        """Voice-based interaction loop (using Gemini Live API)."""
        from ui.console_ui import JarvisConsoleUI
        ui = JarvisConsoleUI()
        ui.show_welcome()
        ui.show_status("Listening... (speak to JARVIS)")
        asyncio.create_task(self._proactive_startup_check(ui))

        async def on_transcript(text: str):
            """Called when Gemini transcribes user speech (for UI display)."""
            if not text.strip():
                return
            ui.show_user_message(text)

        # Start continuous listening.
        # Gemini handles the thinking and speaking internally now.
        await self.voice.listen_continuous(on_transcript)

    async def _process_message(self, user_message: str, ui=None, is_screen_share: bool = False) -> str:
        """Process a user message through Brain â†’ Skills â†’ Response."""
        log.info("[bold cyan]Processing Request:[/bold cyan] %s", user_message)
        screenshots = []
        try:
            routine_response = await self._handle_pending_routine_reply(user_message, ui)
            if routine_response:
                return routine_response

            async def thinking_callback(chunk):
                if ui and hasattr(ui, "add_thinking_step"):
                    ui.add_thinking_step(chunk, is_delta=True)

            result = await self.brain.think(
                user_message, 
                thinking_callback=thinking_callback, 
                is_screen_share=is_screen_share,
                uploaded_files=self.uploaded_files
            )

            # Handle tool calls (possibly chained)
            max_iterations = 8 # Prevent infinite tool call loops
            iteration = 0
            seen_calls: dict[str, int] = {}  # signature -> times requested (loop guard)
            duplicate_rounds = 0

            while result["type"] == "tool_call" and iteration < max_iterations:
                iteration += 1

                if ui and hasattr(ui, "add_thinking_step"):
                    skills = ", ".join([tc["name"] for tc in result["tool_calls"]])
                    ui.add_thinking_step(f"Accessing modules: {skills}")

                round_had_new_call = False
                tool_results = []
                for tool_call in result["tool_calls"]:
                    tool_name = tool_call["name"]
                    tool_args = tool_call["arguments"]
                    tool_id = tool_call["id"]

                    # â”€â”€ LOOP GUARD: block identical repeated tool calls â”€â”€
                    try:
                        signature = f"{tool_name}:{json.dumps(tool_args, sort_keys=True, default=str)}"
                    except Exception:
                        signature = f"{tool_name}:{str(tool_args)}"
                    seen_calls[signature] = seen_calls.get(signature, 0) + 1
                    if seen_calls[signature] > 1:
                        log.warning("Duplicate tool call blocked: %s (attempt %d)", tool_name, seen_calls[signature])
                        if ui and hasattr(ui, "add_thinking_step"):
                            ui.add_thinking_step(f"Blocked repeated call to '{tool_name}' â€” reusing earlier result.")
                        tool_results.append({
                            "id": tool_id,
                            "name": tool_name,
                            "content": (
                                f"DUPLICATE CALL BLOCKED: you already executed '{tool_name}' with these exact "
                                f"arguments in this request â€” the result is above in this conversation. "
                                f"Do NOT call it again. Use the information you already have to complete "
                                f"the user's actual task or give your final answer."
                            ),
                            "metadata": {}
                        })
                        continue
                    round_had_new_call = True

                    if ui:
                        ui.show_skill_execution(tool_name, tool_args)
                    await self._announce_skill_start(tool_name, tool_args)

                    # Execute the skill
                    async def skill_progress_callback(status):
                        if ui:
                            if hasattr(ui, "add_thinking_step"):
                                ui.add_thinking_step(status)
                            if hasattr(ui, "set_status"):
                                ui.set_status(status)
                        await self._speak_if_voice(self._short_status_for_voice(status))

                    # If this is a vision session, instruct the main brain to be silent
                    if tool_name == "screen_process":
                        self.brain.conversation_history.append({
                            "role": "system",
                            "content": "A dedicated Vision session has started. Stay silent and do not generate audio responses until the session completes. Only provide a brief text summary if asked after the session."
                        })
                    
                    # Pre-trigger Maps HUD for smooth transition
                    if tool_name == "maps" and ui and hasattr(ui, "_open_maps_hud"):
                        ui._open_maps_hud()

                    skill_result = await self._execute_skill(tool_name, tool_args, progress_callback=skill_progress_callback)
                    await self._announce_skill_result(tool_name, tool_args, skill_result)

                    if ui and hasattr(ui, "add_thinking_step"):
                        ui.add_thinking_step(f"Module '{tool_name}' returned status: {'Success' if skill_result.success else 'Error'}")

                    if skill_result.metadata.get("has_screenshot"):
                        screenshots.append({
                            "path": skill_result.metadata.get("screenshot_path", ""),
                            "image_base64": skill_result.metadata.get("image_base64", "")
                        })

                    # Special handling for Maps visualization
                    if tool_name == "maps":
                        if ui and hasattr(ui, "_open_maps_hud"):
                            if skill_result.success:
                                ui._open_maps_hud(skill_result.metadata)
                            else:
                                # Pass error info to HUD
                                ui._open_maps_hud({"error": True, "data": skill_result.data})

                    tool_results.append({
                        "id": tool_id,
                        "name": tool_name,
                        "content": skill_result.to_string(),
                        "metadata": skill_result.metadata
                    })

                # Feed all results back to Brain at once
                if ui and hasattr(ui, "add_thinking_step"):
                    ui.add_thinking_step("Synthesizing final response...")
                result = await self.brain.process_tool_results(tool_results)

                if ui and hasattr(ui, "add_thinking_step"):
                    ui.add_thinking_step("Finalizing transmission...")

                # Two rounds in a row of nothing but duplicates = model is stuck
                if round_had_new_call:
                    duplicate_rounds = 0
                else:
                    duplicate_rounds += 1
                    if duplicate_rounds >= 2:
                        log.warning("Model stuck repeating identical tool calls â€” forcing final answer.")
                        break

            if result["type"] == "tool_call":
                # Loop halted (max iterations or stuck repeating) â€” salvage the
                # work done so far instead of throwing it away.
                log.warning("Tool loop halted after %d iterations â€” forcing final synthesis.", iteration)
                if ui and hasattr(ui, "add_thinking_step"):
                    ui.add_thinking_step("Wrapping up with the results gathered so far...")
                result = await self.brain.force_final_answer()

            response_text = result.get("content")
            if not response_text:
                response_text = "I apologize, Sir. The model returned an empty response. This might be due to a temporary API issue or content filtering. Shall we try rephrasing?"


            # Pass screenshots to UI if available
            if ui and screenshots:
                if hasattr(ui, "display_screenshots"):
                    ui.display_screenshots(screenshots)

            return response_text

        except Exception as e:
            log.error("[red]Processing error:[/red] %s", str(e))
            if ui and hasattr(ui, "add_thinking_step"):
                ui.add_thinking_step(f"CRITICAL ERROR: {str(e)[:50]}...")
            return f"I encountered an error, Sir: {str(e)}"
        finally:
            # Keep context bounded on EVERY entry path (HUD/WebSocket included â€”
            # unbounded history is what caused persistent 400 'Bad Request' loops).
            try:
                self.brain.trim_history(max_messages=30)
            except Exception:
                pass


    async def _execute_skill(self, skill_name: str, arguments: dict, progress_callback=None) -> SkillResult:
        """Execute a skill by name with the given arguments."""
        # Internal brain tools (handled by Brain, logic already executed in brain.think)
        if skill_name in ("remember_fact", "remember_routine", "set_user_name"):
            return SkillResult(success=True, data="Action complete. I've updated my internal records, Sir.")

        # Semantic search over the long-term memory graph (cognee layer)
        if skill_name == "search_memory":
            query = str(arguments.get("query", "")).strip()
            deep = bool(arguments.get("deep", False))
            if not query:
                return SkillResult(success=False, data="", error="search_memory requires a 'query'.")
            hits = await asyncio.to_thread(
                self.brain.memory.search_semantic, query, deep
            )
            if hits:
                return SkillResult(success=True, data="Memory search results:\n- " + "\n- ".join(hits))
            return SkillResult(success=True, data="No stored memories matched that query.")

        # Special handling for list_reminders
        if skill_name == "list_reminders":
            reminder_skill = self.skills.get("set_reminder")
            if reminder_skill and isinstance(reminder_skill, ReminderSkill):
                return await reminder_skill.list_reminders()
            return SkillResult(success=False, data="", error="Reminder skill not available.")

        skill = self.skills.get(skill_name)

        if skill is None:
            log.warning("Unknown skill requested: %s", skill_name)
            return SkillResult(
                success=False,
                data="",
                error=f"Skill '{skill_name}' is not available.",
            )

        try:
            log.info("[bold magenta]>> Executing skill:[/bold magenta] %s", skill_name)
            # Sanitise arguments â€” coerce numeric strings to numbers
            arguments = self._sanitise_arguments(skill, arguments)
            
            # Check if skill has a custom timeout (e.g. for slow external services or camera initialization)
            timeout = getattr(skill, "timeout", 30.0)
            return await asyncio.wait_for(
                skill.execute(progress_callback=progress_callback, **arguments),
                timeout=timeout
            )
        except asyncio.TimeoutError:
            log.error("[red]Skill execution timed out:[/red] %s", skill_name)
            timeout = getattr(skill, "timeout", 30.0)
            return SkillResult(
                success=False,
                data="",
                error=f"The module '{skill_name}' timed out after {timeout} seconds. The service might be slow or unreachable, Sir."
            )
        except Exception as e:
            log.error("[red]Skill execution error (%s):[/red] %s", skill_name, str(e))
            return SkillResult(
                success=False,
                data="",
                error=f"Skill '{skill_name}' failed: {str(e)}",
            )

    _last_voice_status_time = 0.0  # Class-level rate limiter for voice status

    async def _speak_if_voice(self, text: str):
        """Speak a short voice status without blocking the GUI or skill execution.
        Rate-limited to avoid flooding the Gemini session with context-inflating turns.
        """
        import time as _time
        if not text:
            return
        if not getattr(self.voice, "ws", None) or not getattr(self.voice, "is_listening", False):
            return
        # Rate-limit: max one status message every 8 seconds
        now = _time.monotonic()
        if now - JarvisOrchestrator._last_voice_status_time < 8:
            return
        JarvisOrchestrator._last_voice_status_time = now
        text = " ".join(str(text).split())
        if len(text) > 260:
            text = text[:257].rstrip() + "..."
        asyncio.create_task(self.voice.speak(text))

    async def get_reminder_brief(self) -> str:
        """Return a short read-only reminder summary for proactive startup."""
        result = await self._execute_skill("list_reminders", {})
        if not result.success:
            return "I could not check reminders right now."
        count = result.metadata.get("count", 0)
        if count:
            return f"You have {count} active reminder{'s' if count != 1 else ''}."
        return "No active reminders."

    async def _announce_skill_start(self, skill_name: str, arguments: dict):
        if skill_name == "open_app":
            app_name = arguments.get("app_name", "that application")
            await self._speak_if_voice(f"Opening {app_name} now.")
        elif skill_name == "default_web_search":
            query = arguments.get("query", "")
            await self._speak_if_voice(f"Searching quickly for {query}.")
        elif skill_name == "search_web":
            await self._speak_if_voice("Opening the browser so I can show you directly.")
        elif skill_name == "system_control":
            await self._speak_if_voice("Checking the system now.")
        elif skill_name == "set_reminder":
            await self._speak_if_voice("Setting that reminder now.")

    async def _announce_skill_result(self, skill_name: str, arguments: dict, result: SkillResult):
        if not result.success:
            await self._speak_if_voice(f"That step hit a problem: {result.error}")
            return

        if skill_name == "default_web_search":
            headline = self._extract_first_search_headline(result.data)
            if headline:
                await self._speak_if_voice(f"Sir, I found a relevant trend signal: {headline}. I am using that to guide the next step.")
            else:
                await self._speak_if_voice("Search complete. I have enough context to continue.")
        elif skill_name == "open_app":
            await self._speak_if_voice(f"{arguments.get('app_name', 'The application')} is open.")

    def _extract_first_search_headline(self, data: str) -> str:
        for line in str(data).splitlines():
            clean = line.strip()
            if clean[:2].isdigit() and ". " in clean:
                return clean.split(". ", 1)[1][:160]
            if clean.startswith("1. "):
                return clean[3:163]
        return ""

    def _short_status_for_voice(self, status: str) -> str:
        if not status:
            return ""
        lowered = status.lower()
        if "performing" in lowered or "search" in lowered or "scraping" in lowered:
            return status
        return ""

    def _sanitise_arguments(self, skill, arguments: dict) -> dict:
        """Coerce string-typed numeric arguments to int/float based on skill schema."""
        try:
            tool_def = skill.get_tool_definition()
            props = tool_def.get("function", {}).get("parameters", {}).get("properties", {})
            sanitised = dict(arguments)
            for key, val in arguments.items():
                schema_type = props.get(key, {}).get("type", "")
                if schema_type in ("integer", "number") and isinstance(val, str):
                    try:
                        sanitised[key] = int(val) if schema_type == "integer" else float(val)
                        log.debug("Sanitised arg '%s': strâ†’%s", key, schema_type)
                    except (ValueError, TypeError):
                        pass  # Leave as-is, let the skill handle it
                elif schema_type == "boolean" and isinstance(val, str):
                    sanitised[key] = val.lower() in ("true", "1", "yes")
            return sanitised
        except Exception:
            return arguments  # Safe fallback â€” never break on sanitisation

    async def _proactive_startup_check(self, ui=None):
        """
        Analyze current context and procedural memory to suggest routines.
        """
        log.info("[bold yellow]Running proactive context analysis...[/bold yellow]")
        try:
            proposal = self.proactive.build_startup_proposal()
            if not proposal:
                return

            self.pending_routine = proposal.routine
            self.pending_routine_message = proposal.message
            if ui and hasattr(ui, "show_jarvis_response"):
                ui.show_jarvis_response(proposal.message)
            elif ui and hasattr(ui, "on_jarvis_response"):
                ui.on_jarvis_response(proposal.message)
            else:
                log.info("Startup routine proposal: %s", proposal.message)
        except Exception as e:
            log.error(f"Proactive check failed: {e}")

    async def _handle_pending_routine_reply(self, user_message: str, ui=None) -> str | None:
        """Intercept direct replies to a startup routine proposal."""
        if not self.pending_routine:
            return None

        if self.proactive.is_decline(user_message):
            routine_name = self.pending_routine.get("name", "routine")
            self.pending_routine = None
            self.pending_routine_message = ""
            return f"Skipped {routine_name}. I will stay ready for your next directive."

        if not self.proactive.is_affirmative(user_message, self.pending_routine):
            return None

        routine = self.pending_routine
        self.pending_routine = None
        self.pending_routine_message = ""
        if ui and hasattr(ui, "add_thinking_step"):
            ui.add_thinking_step(f"Confirmed routine: {routine.get('name', 'routine')}")
        return await self.proactive.run_routine(routine, ui)

    async def _shutdown(self):
        """Graceful shutdown â€” cleanup all modules."""
        log.info("Shutting down JARVIS...")

        # Cleanup all skills
        for name, skill in self.skills.items():
            if skill is not None:
                try:
                    await skill.cleanup()
                except Exception:
                    pass

        # Stop integrations
        if hasattr(self, 'whatsapp'): await self.whatsapp.stop()
        if hasattr(self, 'discord'): await self.discord.stop()
        if hasattr(self, 'telegram'): await self.telegram.stop()

        if hasattr(self, 'cron_manager'): self.cron_manager.stop()
        
        # Stop Web Server
        if hasattr(self, '_web_server'):
            self._web_server.should_exit = True

        # Disconnect voice
        await self.voice.disconnect()

        log.info("[bold green]JARVIS shut down complete.[/bold green]")

