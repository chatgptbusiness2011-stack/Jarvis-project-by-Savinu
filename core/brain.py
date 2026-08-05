"""
JARVIS Agent — Brain Module
Handles LLM interaction with OpenRouter and NIM.
Manages tool/function calling for dispatching skills.
"""

import json
import os
import asyncio
from openai import AsyncOpenAI
from google import genai
import config
from utils.logger import get_logger
from utils.memory import JarvisMemory
import re

log = get_logger(__name__)

# Gemma via the Gemini OpenAI-compat endpoint does not support tool calling
GEMMA_MODELS = ("google/gemma-4-31b-it:free", "google/gemma-4-26b-a4b-it:free")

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

class JarvisBrain:
    def __init__(self):
        self._last_system_prompt_update = 0  # Throttle system prompt rebuilds
        # Use OpenRouter for all agentic tasks
        if config.OPENROUTER_API_KEY:
            self.client = AsyncOpenAI(
                base_url=config.OPENROUTER_BASE_URL,
                api_key=config.OPENROUTER_API_KEY,
                timeout=120.0,
            )
            self.model = config.OPENROUTER_MODEL
            log.info(f"Using OpenRouter for all tasks: {self.model}")
        else:
            raise ValueError("No valid OPENROUTER_API_KEY found.")

        # Shared clients for special tasks
        self.orchestrator = self.client
        self.orchestrator_model = self.model
        self.architect = self.client
        self.architect_model = self.model

        # 3. Vision Client (Gemini)
        if config.GOOGLE_GEMINI_API_KEY:
            self.vision = genai.Client(api_key=config.GOOGLE_GEMINI_API_KEY)
            log.info("Vision module ready - Gemini 2.0 Flash Live")

        # 4. Memory & Context
        self.memory = JarvisMemory()
        
        self.tool_definitions = []
        self.conversation_history = []
        self._update_system_prompt()
        log.info("[bold green]Brain initialized[/bold green] - Orchestrator: %s", self.orchestrator_model)

    def _update_system_prompt(self, user_query: str = "", uploaded_files: list = None, force: bool = False):
        """Update the system prompt with current memory and uploaded files.
        Throttled to max once per 30s unless force=True to avoid redundant rebuilds.
        """
        import time as _time
        now = _time.monotonic()
        if not force and self.conversation_history and (now - self._last_system_prompt_update) < 30:
            return  # Skip rebuild — prompt is fresh enough
        self._last_system_prompt_update = now
        mem_summary = self.memory.get_summary(user_query)  # semantic search over the memory graph
        import datetime
        current_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        import getpass
        username = getpass.getuser()
        home = os.path.expanduser("~")
        cwd = os.getcwd()

        upload_context = ""
        if uploaded_files:
            upload_context = "\n--- AUTHORITATIVE UPLOADED SOURCES (GOD-MODE ACCESS) ---\n"
            upload_context += "You have FULL, UNRESTRICTED access to the following files. NEVER ask the user for their paths; they are provided below. Use these paths directly in your tool calls.\n"
            for f in uploaded_files:
                upload_context += f"- FILE: {f['name']}\n  PATH: {f['path']}\n  TYPE: {f['type']}\n"
            upload_context += "Directive: If the user says 'this file', 'the image', or refers to an uploaded source by name, use the corresponding PATH from this list immediately.\n"

        full_context = (
            f"{config.JARVIS_SYSTEM_PROMPT}\n\n"
            f"--- SYSTEM ENVIRONMENT ---\n"
            f"User: {username}\n"
            f"Home: {home}\n"
            f"CWD: {cwd}\n"
            f"Current Time: {current_time}\n"
            f"--- WEB SEARCH PREFERENCE ---\n"
            f"Use 'default_web_search' for all general information gathering and fact-checking as it is much faster.\n"
            f"Use 'search_web' (the interactive browser) ONLY if the user explicitly asks to 'show work', 'browse with me', 'open chrome', or if you need to perform complex interactions like clicking buttons or filling forms.\n"
            f"--- WEBCAM & VISION PREFERENCE ---\n"
            f"If the user asks you to look at something, see their environment, check a physical object in their room, or help them with something in front of their webcam, use the 'use_webcam' tool. Do NOT ask for permission before using 'use_webcam' since it is a read-only vision tool.\n"
            f"{upload_context}"
            f"\n--- MEMORY DIRECTIVE ---\n"
            f"You have a persistent memory system. Use 'remember_fact' to save important user details PROACTIVELY during conversations.\n"
            f"Save facts when the user mentions: their name, job, projects, preferences, schedule, tools they use, goals, or any personal detail.\n"
            f"Do NOT ask 'should I remember this?' — just save it silently alongside your response.\n"
            f"When saving routines with 'remember_routine', ALWAYS use kind='open_app' for steps that launch desktop apps.\n"
            f"Use 'search_memory' when the user references something from the past that is not in the context below (a person, project, preference, or event). Set deep=true only when a simple lookup was not enough.\n"
            f"\n--- SMART MEMORY & PERSONALIZATION ---\n"
            f"{mem_summary}\n"
            f"--- END CONTEXT ---\n"
        )
        
        system_msg = {"role": "system", "content": full_context}
        
        if not self.conversation_history:
            self.conversation_history.append(system_msg)
        else:
            self.conversation_history[0] = system_msg

    def set_tool_definitions(self, tools: list[dict]):
        """Register the available tools."""
        internal_tools = [
            {
                "type": "function",
                "function": {
                    "name": "remember_fact",
                    "description": "Store a permanent fact about the user in JARVIS's memory. PROACTIVELY call this whenever the user reveals personal information, preferences, habits, goals, projects, relationships, work details, or any important context. Examples: their job title, favorite tools, timezone, project names, coding languages, music preferences, daily schedule, or any detail that would help personalize future interactions. Do NOT wait for the user to ask you to remember — save it automatically.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "fact": {"type": "string", "description": "The fact to remember."}
                        },
                        "required": ["fact"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "remember_routine",
                    "description": "Store a user-taught recurring workflow or setup routine. Use only when the user explicitly describes a routine or repeated behavior.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "trigger": {"type": "string", "description": "When to suggest it, e.g. startup, morning_startup, coding_startup."},
                            "description": {"type": "string"},
                            "user_goal": {"type": "string"},
                            "steps": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "kind": {"type": "string", "description": "The type of action. ALWAYS use 'open_app' when the step involves launching or opening a desktop application. Other valid values: 'search_web', 'coach_tip'."},
                                        "app_name": {"type": "string", "description": "For open_app."},
                                        "url": {"type": "string", "description": "For open_url."},
                                        "query": {"type": "string", "description": "For search_web."},
                                        "message": {"type": "string", "description": "For coach_tip."},
                                        "requires_confirmation": {"type": "boolean", "description": "Set to true for sensitive actions."}
                                    },
                                    "required": ["kind"]
                                },
                                "description": "Safe executable steps."
                            }
                        },
                        "required": ["name", "description"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "search_memory",
                    "description": "Search JARVIS's long-term memory (knowledge graph of facts, events, and past conversations) for information about the user. Use when the user references something from the past that is not in the current context — a person, project, preference, or earlier event.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "What to look for, phrased as a natural question or topic."},
                            "deep": {"type": "boolean", "description": "true = slower graph reasoning with an LLM (use only if a normal search wasn't enough). Default false."}
                        },
                        "required": ["query"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "set_user_name",
                    "description": "Update the user's name in JARVIS's memory.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string", "description": "The new name to call the user."}
                        },
                        "required": ["name"]
                    }
                }
            }
        ]
        self.tool_definitions = tools + internal_tools

    def reset_conversation(self):
        self.conversation_history = []
        self._update_system_prompt()

    def set_model(self, model_name: str):
        """Switch the active LLM model."""
        self.model = model_name
        self.orchestrator_model = model_name
        self.architect_model = model_name
        log.info(f"Brain model switched to: {model_name}")

    def _get_client_and_model(self, model_name=None):
        target_model = model_name or self.model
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

    def _candidate_models(self) -> list[str]:
        """Active model first, then the self-healing fallback chain (deduped)."""
        chain = [self.model]
        for m in getattr(config, "MODEL_FALLBACK_CHAIN", []):
            if m not in chain:
                chain.append(m)
        return chain

    def _sanitize_history(self):
        """Repair conversation history so every request is provider-valid.

        Providers return 400s for orphan 'tool' messages or assistant
        tool_calls whose results never arrived (which happens after a
        mid-loop error or history trim). Drop those incomplete blocks.
        """
        msgs = self.conversation_history
        if not msgs:
            return
        cleaned = []
        pending_block = []
        pending_ids = set()

        def flush():
            nonlocal pending_block, pending_ids
            if pending_block and not pending_ids:
                cleaned.extend(pending_block)
            elif pending_block:
                log.warning("Dropped incomplete tool-call block (%d msgs) from history.", len(pending_block))
            pending_block = []
            pending_ids = set()

        for msg in msgs:
            role = msg.get("role")
            if role == "assistant" and msg.get("tool_calls"):
                flush()
                pending_block.append(msg)
                pending_ids = {tc.get("id") for tc in msg["tool_calls"]}
            elif role == "tool":
                if msg.get("tool_call_id") in pending_ids:
                    pending_block.append(msg)
                    pending_ids.discard(msg.get("tool_call_id"))
                # orphan tool messages are silently dropped
            else:
                flush()
                cleaned.append(msg)
        flush()
        self.conversation_history = cleaned

    async def _create_completion(self, model_name: str, messages: list, stream: bool,
                                 use_tools: bool, max_tokens: int = 2048, temperature: float = 0.5):
        """Fire one chat completion with per-provider quirks handled."""
        client, api_model = self._get_client_and_model(model_name)
        kwargs = {
            "model": api_model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if stream:
            kwargs["stream"] = True
        if use_tools and self.tool_definitions and model_name not in GEMMA_MODELS:
            kwargs["tools"] = self.tool_definitions
            # Zen/BluesMinds gateways reject explicit tool_choice
            if model_name not in config.BLUESMINDS_MODELS and model_name not in config.ZEN_MODELS:
                kwargs["tool_choice"] = "auto"
        return await client.chat.completions.create(**kwargs)

    async def _completion_with_fallback(self, messages: list, use_tools: bool = True,
                                        max_tokens: int = 2048, temperature: float = 0.5):
        """Non-streaming completion that walks the fallback chain on any failure.

        If a fallback model succeeds, it becomes the active brain model so the
        rest of the project doesn't keep hitting the broken one.
        """
        last_error = None
        for candidate in self._candidate_models():
            try:
                response = await self._create_completion(
                    candidate, messages, stream=False,
                    use_tools=use_tools, max_tokens=max_tokens, temperature=temperature
                )
                message = response.choices[0].message
                if not (message.content or "").strip() and not message.tool_calls:
                    raise RuntimeError("empty response from model")
                if candidate != self.model:
                    log.warning("[bold yellow]BRAIN FALLBACK ENGAGED:[/bold yellow] switched core model to '%s'", candidate)
                    self.set_model(candidate)
                return message
            except Exception as e:
                last_error = e
                log.warning("Model '%s' failed (%s). Trying next fallback...", candidate, str(e)[:200])
        raise last_error


    async def think(self, user_message: str, thinking_callback=None, is_screen_share: bool = False, uploaded_files: list = None) -> dict:
        """Main thinking loop — simplified single-client approach."""
        log.info("[bold cyan]Brain thinking...[/bold cyan]")
        try:
            self.memory.log_interaction(user_message)  # behavior-pattern learning
        except Exception:
            pass
        self._update_system_prompt(user_message, uploaded_files)
        
        async def _run_vision():
            if not is_screen_share: return None
            try:
                from utils.vision import vision_service
                return await vision_service.capture_and_analyze("Screenshare", f"The user asks: '{user_message}'. Detail the screen content related to this. Be concise.")
            except Exception as e:
                log.error(f"Concurrent screen share analysis failed: {e}")
                return None

        if thinking_callback:
            await thinking_callback("Analyzing screen..." if is_screen_share else "Processing query...")

        vision_data = await _run_vision()

        final_message = user_message
        if vision_data and vision_data.get("analysis"):
            final_message += f"\n\n[Live Screen Analysis]: {vision_data['analysis']}"

        self.conversation_history.append({"role": "user", "content": final_message})
        self._sanitize_history()

        full_response_content = ""
        tool_calls_data = {}

        try:
            # ── SELF-HEALING DISPATCH: walk the fallback chain until a model answers ──
            last_error = None
            success = False
            for candidate in self._candidate_models():
                full_response_content = ""
                tool_calls_data = {}
                try:
                    log.info(f"[bold yellow]DISPATCHING TASK TO MODEL:[/bold yellow] {candidate}")
                    if thinking_callback:
                        await thinking_callback(f"Thinking with {candidate}...")

                    stream = await self._create_completion(
                        candidate, self.conversation_history, stream=True, use_tools=True
                    )

                    async for chunk in stream:
                        if not chunk.choices: continue
                        delta = chunk.choices[0].delta

                        if delta.content:
                            full_response_content += delta.content
                            if thinking_callback:
                                await thinking_callback(delta.content)

                        if delta.tool_calls:
                            for tc in delta.tool_calls:
                                if tc.index not in tool_calls_data:
                                    tool_calls_data[tc.index] = {
                                        "id": tc.id,
                                        "name": tc.function.name if tc.function and tc.function.name else "",
                                        "arguments": ""
                                    }
                                if tc.function and tc.function.arguments:
                                    tool_calls_data[tc.index]["arguments"] += tc.function.arguments

                    if not full_response_content.strip() and not tool_calls_data:
                        raise RuntimeError("empty response from model")

                    if candidate != self.model:
                        log.warning("[bold yellow]BRAIN FALLBACK ENGAGED:[/bold yellow] core model switched to '%s'", candidate)
                        if thinking_callback:
                            await thinking_callback(f"Core model rerouted to {candidate}.")
                        self.set_model(candidate)
                    success = True
                    break
                except Exception as e:
                    last_error = e
                    log.warning("Model '%s' failed (%s). Engaging fallback...", candidate, str(e)[:200])
            if not success:
                raise last_error

            if tool_calls_data:
                final_tool_calls = []
                for index in sorted(tool_calls_data.keys()):
                    tc_info = tool_calls_data[index]
                    args = self._parse_args(tc_info["name"], tc_info["arguments"])

                    if tc_info["name"] == "remember_fact":
                        self.memory.add_fact(args.get("fact", ""))
                    elif tc_info["name"] == "remember_routine":
                        self.memory.add_routine(args)
                    elif tc_info["name"] == "set_user_name":
                        self.memory.set_user_name(args.get("name", ""))

                    final_tool_calls.append({
                        "id": tc_info["id"],
                        "name": tc_info["name"],
                        "arguments": args
                    })
                
                self.conversation_history.append({
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "id": tc["id"],
                            "type": "function",
                            "function": {"name": tc["name"], "arguments": json.dumps(tc["arguments"])}
                        } for tc in final_tool_calls
                    ]
                })
                return {"type": "tool_call", "tool_calls": final_tool_calls}

            self.conversation_history.append({"role": "assistant", "content": full_response_content})
            
            # Log successful conversation as an episodic memory if it seems important
            if len(user_message) > 10 and len(full_response_content) > 10:
                if self.memory.manager:
                    self.memory.manager.log_episode("conversation", f"User: {user_message[:50]}... -> JARVIS: {full_response_content[:50]}...")

            return {"type": "text", "content": clean_thinking_tags(full_response_content)}

        except Exception as e:
            log.error("[bold red]Brain error:[/bold red] %s", str(e))
            error_msg = str(e)
            if hasattr(e, 'response') and hasattr(e.response, 'text'):
                try:
                    error_data = json.loads(e.response.text)
                    if 'failed_generation' in error_data:
                        error_msg += f" | Details: {error_data['failed_generation']}"
                except: pass
            return {"type": "text", "content": f"Sir, I encountered an error: {error_msg}"}

    async def architect_reason(self, prompt: str) -> str:
        """Call the dedicated Architect for complex reasoning or code generation."""
        log.info("[bold magenta]Invoking Architect (Reasoning)...[/bold magenta]")
        try:
            message = await self._completion_with_fallback(
                [{"role": "user", "content": prompt}],
                use_tools=False, max_tokens=4096, temperature=0.7
            )
            return clean_thinking_tags(message.content)
        except Exception as e:
            log.error("Architect error: %s", str(e))
            return f"Error in reasoning: {str(e)}"

    async def process_tool_results(self, results: list[dict]) -> dict:
        """Feed tool execution results back to the LLM (Orchestrator)."""
        has_error = False
        findings = []
        
        for i, r in enumerate(results):
            content = str(r.get("content", ""))
            # Cap tool result content to prevent context window bloat
            if len(content) > 1500:
                content = content[:1500] + "... (truncated)"
            findings.append(f"Tool {r.get('name')}: {content[:500]}...") # Sample content
            
            if "critical error" in content.lower() or "failed: " in content.lower() or "api error" in content.lower():
                has_error = True

            self.conversation_history.append({
                "role": "tool",
                "tool_call_id": r.get("id"),
                "name": r.get("name"),
                "content": content
            })

        # --- ESCALATION LOGIC ---
        if has_error: # Only re-strategize on real errors (extra LLM call is slow)
            log.info("[bold yellow]Re-evaluating strategy...[/bold yellow]")
            context = "\n".join(findings)
            strategy_prompt = f"""
            The recent tool executions had the following outcomes:
            {context}
            
            Based on the user's goal in the history, analyze if we are on the right track.
            If errors occurred, suggest a smarter fix.
            Provide a concise 'REVISED STRATEGY'.
            """
            thought = await self.architect_reason(strategy_prompt)
            self.conversation_history.append({
                "role": "system", 
                "content": f"REVISED STRATEGY: {thought}"
            })

        try:
            self._sanitize_history()
            assistant_message = await self._completion_with_fallback(
                self.conversation_history, use_tools=True, max_tokens=2048, temperature=0.5
            )

            msg_to_add = {"role": "assistant"}
            content = assistant_message.content or ""
            if content:
                msg_to_add["content"] = content
            
            if assistant_message.tool_calls:
                msg_to_add["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.function.name, "arguments": tc.function.arguments}
                    } for tc in assistant_message.tool_calls
                ]
            self.conversation_history.append(msg_to_add)

            if assistant_message.tool_calls:
                tool_calls = []
                for tc in assistant_message.tool_calls:
                    args = self._parse_args(tc.function.name, tc.function.arguments)
                    
                    # Process internal tools during tool synthesis phase too
                    if tc.function.name == "remember_fact":
                        self.memory.add_fact(args.get("fact", ""))
                    elif tc.function.name == "remember_routine":
                        self.memory.add_routine(args)
                    elif tc.function.name == "set_user_name":
                        self.memory.set_user_name(args.get("name", ""))

                    tool_calls.append({
                        "id": tc.id,
                        "name": tc.function.name,
                        "arguments": args
                    })
                return {"type": "tool_call", "tool_calls": tool_calls}

            if not content.strip():
                content = "I've processed those modules, Sir. Is there anything else you'd like me to do with the results?"
                
            return {"type": "text", "content": clean_thinking_tags(content)}
        except Exception as e:
            log.error("Brain error processing results: %s", str(e))
            # Try to extract more details if available (e.g. from OpenRouter)
            error_msg = str(e)
            if hasattr(e, 'response') and hasattr(e.response, 'text'):
                try:
                    error_data = json.loads(e.response.text)
                    if 'failed_generation' in error_data:
                        error_msg += f" | Details: {error_data['failed_generation']}"
                except: pass
            return {"type": "text", "content": f"Sir, I encountered an error following up: {error_msg}"}

    async def force_final_answer(self) -> dict:
        """Salvage a stopped tool loop: disable tools and demand a plain-text
        wrap-up from everything gathered so far, instead of discarding the work."""
        log.info("[bold yellow]Forcing final synthesis (tools disabled)...[/bold yellow]")
        self._sanitize_history()
        messages = self.conversation_history + [{
            "role": "system",
            "content": (
                "TOOL ACCESS SUSPENDED. You may not call any more tools this turn. "
                "Using everything gathered above, give the user your best final answer now: "
                "what was accomplished, what (if anything) remains, and the clearest next step. "
                "Be direct and concise. Plain text only."
            )
        }]
        try:
            message = await self._completion_with_fallback(messages, use_tools=False)
            content = clean_thinking_tags(message.content or "")
            if content:
                self.conversation_history.append({"role": "assistant", "content": content})
                return {"type": "text", "content": content}
        except Exception as e:
            log.error("Final synthesis failed: %s", str(e))
        return {
            "type": "text",
            "content": "Sir, I completed several steps but hit repeated obstacles finishing the task. The partial results are in the logs — tell me which part to retry and I'll take a different approach."
        }

    async def analyze_screenshot(self, image_path: str, prompt: str = "Describe what is happening on this screen in detail.") -> str:
        from utils.vision import vision_service
        return await vision_service.analyze_image(image_path, prompt)

    def _parse_args(self, name: str, args_str: str) -> dict:
        """Helper to parse tool arguments with robust cleanup for malformed LLM outputs."""
        if not args_str:
            return {}
        
        args_str = args_str.strip()
        try:
            # Remove markdown code blocks if the model wrapped the JSON
            if args_str.startswith("```"):
                # Handle ```json ... ``` or just ``` ... ```
                lines = args_str.splitlines()
                if len(lines) >= 2:
                    if lines[0].startswith("```"):
                        args_str = "\n".join(lines[1:-1])
                    else:
                        args_str = "\n".join(lines[1:])
                else:
                    # Single line like ```{...}```
                    args_str = args_str.strip("`")
                    if args_str.startswith("json"):
                        args_str = args_str[4:]
            
            return json.loads(args_str)
        except Exception as e:
            log.warning(f"Failed to parse tool arguments for {name}: {e}. Raw: {args_str[:100]}")
            # Try a desperate fallback for very broken JSON
            try:
                import re
                # Try to find something that looks like a JSON object
                match = re.search(r'\{.*\}', args_str, re.DOTALL)
                if match:
                    return json.loads(match.group(0))
            except:
                pass
            return {}

    def trim_history(self, max_messages: int = 20):
        """
        Trim conversation history to stay within context limits.
        Old messages are summarized and saved to Episodic memory before being pruned.
        """
        if len(self.conversation_history) > max_messages:
            # Separate the system prompt
            system_msg = self.conversation_history[0]
            # Identify the messages to be pruned (excluding system prompt and the recent messages we keep)
            to_prune = self.conversation_history[1:-(max_messages - 1)]
            
            # Simple consolidation: Log as an episode if there's enough content
            if len(to_prune) > 4:
                summary_text = f"Consolidated {len(to_prune)} messages from earlier in the session."
                # In a more advanced version, we would use the LLM to summarize 'to_prune' here.
                # Since this is a synchronous call, we'll just log the event.
                if self.memory.manager:
                    self.memory.manager.log_episode("consolidation", summary_text)
            
            self.conversation_history = [system_msg] + self.conversation_history[-(max_messages - 1):]
            log.info(f"Context window trimmed. History length: {len(self.conversation_history)}")
