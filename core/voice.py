"""
JARVIS Agent — Voice Module
Handles real-time voice I/O using Google Gemini Live API.
Provides speech-to-text and text-to-speech in a single WebSocket session.
Falls back to text input if voice is unavailable.
"""

import asyncio
import base64
import json
import re
import time
import numpy as np
from utils.logger import get_logger
import config

log = get_logger(__name__)

# Try importing audio libraries — not fatal if missing
try:
    import sounddevice as sd
    AUDIO_AVAILABLE = True
except (ImportError, OSError) as e:
    AUDIO_AVAILABLE = False
    log.warning(f"[yellow]sounddevice not available ({e}) — voice input disabled, using text mode[/yellow]")

try:
    import websockets
    WEBSOCKET_AVAILABLE = True
except ImportError:
    WEBSOCKET_AVAILABLE = False
    log.warning("[yellow]websockets not available — voice features disabled[/yellow]")

# --- Performance Constants ---
MAX_AUDIO_QUEUE_SIZE = 50        # Max pending mic chunks before dropping old ones
MAX_PLAYBACK_QUEUE_SIZE = 100    # Max pending playback chunks
SESSION_REFRESH_INTERVAL = 300   # Reconnect every 5 minutes to reset Gemini context
QUEUE_DRAIN_INTERVAL = 10        # Seconds between queue health checks


class JarvisVoice:
    """
    Real-time voice interface for JARVIS using Gemini Live API.
    In this mode, Gemini Live is the primary intelligence for voice conversations.
    It handles speech-to-text, reasoning, tool selection, and text-to-speech natively.
    """

    def __init__(self, orchestrator=None):
        self.orchestrator = orchestrator
        self.api_key = config.GOOGLE_GEMINI_API_KEY.strip()
        self.model = config.GEMINI_MODEL
        self.voice = "Charon" # As requested by user documentation
        self.sample_rate = config.AUDIO_SAMPLE_RATE
        self.channels = config.AUDIO_CHANNELS
        self.chunk_size = config.AUDIO_CHUNK_SIZE

        self.ws = None
        self.is_listening = False
        self.is_speaking = False
        self._audio_queue = asyncio.Queue(maxsize=MAX_AUDIO_QUEUE_SIZE)
        self._playback_queue = asyncio.Queue(maxsize=MAX_PLAYBACK_QUEUE_SIZE)
        self._on_wake_callback = None
        self.is_muted = False
        self._speak_lock = asyncio.Lock()
        self._recv_running = False  # Guard against double recv
        self._session_start_time = 0.0  # Track when the session was established
        self._is_reconnecting = False   # Guard against overlapping reconnects
        
        self.gemini_sample_rate = config.GEMINI_AUDIO_RATE
        self.voice_enabled = AUDIO_AVAILABLE and WEBSOCKET_AVAILABLE and bool(self.api_key)

        if self.voice_enabled:
            log.info(f"[bold green]Voice module ready[/bold green] - Gemini Flash Live ({self.model}) with voice '{self.voice}'")
        else:
            log.error("[bold red]Voice module DISABLED[/bold red] - Check environment and libraries.")

    async def connect(self):
        """Establish WebSocket connection to Gemini Live API with full JARVIS context."""
        if self.ws:
            return True

        if not self.voice_enabled:
            return False

        try:
            url = (
                f"wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage"
                f".{config.GEMINI_LIVE_API_VERSION}.GenerativeService.BidiGenerateContent"
                f"?key={self.api_key}"
            )

            log.info(f"Initiating handshake with Gemini Live {self.model}...")
            self.ws = await asyncio.wait_for(websockets.connect(url, max_size=None), timeout=15)

            # Build system instruction from brain's logic
            system_instruction = self._get_system_instruction()

            # Prepare tools
            tools = self._get_gemini_tools()

            setup_msg = {
                "setup": {
                    "model": f"models/{self.model}",
                    "system_instruction": {
                        "parts": [{"text": system_instruction}]
                    },
                    "tools": tools,
                    "generation_config": {
                        "response_modalities": ["audio"],
                        "speech_config": {
                            "voice_config": {
                                "prebuilt_voice_config": {
                                    "voice_name": self.voice,
                                }
                            }
                        },
                    }
                }
            }
            await self.ws.send(json.dumps(setup_msg))

            response = await asyncio.wait_for(self.ws.recv(), timeout=10)
            setup_response = json.loads(response)
            
            if "setupComplete" in setup_response or "setup_complete" in setup_response:
                self._session_start_time = time.monotonic()
                log.info(f"[bold green]Connected: JARVIS is LIVE via {self.model}.[/bold green]")
                return True
            else:
                log.error(f"Setup failed: {setup_response}")
                if self.ws:
                    await self.ws.close()
                    self.ws = None
                return False

        except Exception as e:
            log.error(f"Voice connection error: {e}")
            if self.ws:
                try:
                    await self.ws.close()
                except:
                    pass
                self.ws = None
            return False

    def _get_system_instruction(self) -> str:
        """Get the full JARVIS system instruction including memory and context."""
        if not self.orchestrator:
            return "You are JARVIS, a helpful AI assistant."
        
        # Trigger an update to the system prompt in the brain to get the latest memory
        self.orchestrator.brain._update_system_prompt()
        prompt = self.orchestrator.brain.conversation_history[0]["content"]
        
        # Add voice-specific instructions
        voice_prompt = (
            "\n\n--- VOICE INTERACTION MODE ---\n"
            "You are speaking directly to the user via real-time audio. Rules:\n"
            "1. Be concise and natural — speak like a real assistant, not a chatbot. Short sentences, no bullet points.\n"
            "2. ALWAYS check the SMART MEMORY section above for stored facts, preferences, and routines. Follow them EXACTLY as described.\n"
            "3. If memory says the user has a routine (e.g. coding_startup), follow the exact steps listed. Do not improvise or skip steps.\n"
            "4. When using a tool, briefly say what you're doing (e.g. 'Opening VS Code now').\n"
            "5. If the user interrupts, stop immediately.\n"
            "6. Save new facts about the user using remember_fact whenever you learn something new.\n"
            "7. For opening or controlling desktop apps, ALWAYS use the open_app tool, never the spotify/notion/slack API tools.\n"
            "8. Keep responses SHORT — under 3 sentences for simple questions. Be fast.\n"
        )
        return prompt + voice_prompt

    def _get_gemini_tools(self) -> list:
        """Convert OpenAI-format tool definitions to Gemini Live format."""
        if not self.orchestrator or not self.orchestrator.brain.tool_definitions:
            return []
            
        gemini_tools = []
        declarations = []
        
        for tool in self.orchestrator.brain.tool_definitions:
            if tool.get("type") == "function":
                func = tool["function"]
                # Gemini expects 'parameters' to be a Google-style schema
                # OpenAI format is very similar, but we should be careful
                declarations.append({
                    "name": func["name"],
                    "description": func["description"],
                    "parameters": func["parameters"]
                })
        
        if declarations:
            gemini_tools.append({"function_declarations": declarations})
            
        return gemini_tools

    def _drain_queue(self, queue: asyncio.Queue):
        """Drain all items from a queue instantly."""
        drained = 0
        while not queue.empty():
            try:
                queue.get_nowait()
                drained += 1
            except asyncio.QueueEmpty:
                break
        return drained

    async def _refresh_session(self, on_transcript=None):
        """
        Reconnect to Gemini Live to reset the accumulated context.
        This is the KEY fix for progressive slowdown — Gemini sessions
        accumulate all audio/text context and get slower over time.
        A fresh session resets the context window to just the system prompt.
        """
        if self._is_reconnecting:
            return
        self._is_reconnecting = True

        log.info("[bold yellow]Refreshing Gemini Live session to maintain speed...[/bold yellow]")
        
        try:
            # 1. Close old WebSocket
            old_ws = self.ws
            self.ws = None  # Prevent sends during reconnect
            if old_ws:
                try:
                    await old_ws.close()
                except:
                    pass

            # 2. Drain queues to prevent stale data
            self._drain_queue(self._audio_queue)
            self._drain_queue(self._playback_queue)

            # 3. Reconnect with fresh context
            connected = await self.connect()
            if not connected:
                log.error("[red]Session refresh failed — retrying in 5s...[/red]")
                await asyncio.sleep(5)
                connected = await self.connect()
            
            if connected:
                log.info("[bold green]Session refreshed — JARVIS voice is fast again.[/bold green]")
            else:
                log.error("[red]Session refresh failed after retry.[/red]")
        except Exception as e:
            log.error(f"Session refresh error: {e}")
        finally:
            self._is_reconnecting = False

    async def listen_continuous(self, on_transcript: callable = None):
        """Main conversation loop using asyncio.TaskGroup."""
        if not self.voice_enabled or not self.ws:
            return

        # Prevent double-listener: only one receive loop at a time
        if self._recv_running:
            log.warning("Voice listener already running — skipping duplicate start.")
            return

        self.is_listening = True
        self._recv_running = True
        
        try:
            async with asyncio.TaskGroup() as tg:
                tg.create_task(self._capture_audio_loop())
                tg.create_task(self._receive_responses_loop(on_transcript))
                tg.create_task(self._playback_loop())
                tg.create_task(self._session_health_monitor(on_transcript))
        except Exception as e:
            if self.is_listening: # Only log if not intentional stop
                log.error(f"Voice loop error: {e}")
        finally:
            self.is_listening = False
            self._recv_running = False

    async def _session_health_monitor(self, on_transcript=None):
        """
        Periodic health monitor that:
        1. Refreshes the session before Gemini's context gets too heavy
        2. Drains stale audio chunks from queues
        3. Monitors connection health
        """
        while self.is_listening:
            await asyncio.sleep(QUEUE_DRAIN_INTERVAL)
            
            if not self.is_listening:
                break

            # --- Queue Health: Drop stale audio if queues are overloaded ---
            if self._audio_queue.qsize() > MAX_AUDIO_QUEUE_SIZE * 0.8:
                drained = self._drain_queue(self._audio_queue)
                if drained:
                    log.debug(f"Drained {drained} stale audio chunks from capture queue")
            
            # --- Session Freshness: Reconnect before slowdown happens ---
            elapsed = time.monotonic() - self._session_start_time
            if elapsed >= SESSION_REFRESH_INTERVAL and not self._is_reconnecting and not self.is_speaking:
                log.info(f"[yellow]Session age: {elapsed:.0f}s — scheduling refresh[/yellow]")
                await self._refresh_session(on_transcript)

    async def _capture_audio_loop(self):
        """Capture microphone and send to Gemini."""
        loop = asyncio.get_event_loop()
        
        def audio_callback(indata, frames, time_info, status):
            if self.is_muted:
                return
            
            # Send all audio for better server-side VAD performance
            audio_bytes = (indata * 32767).astype(np.int16).tobytes()
            
            # Drop oldest chunk if queue is full (prevents unbounded growth)
            if self._audio_queue.full():
                try:
                    self._audio_queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            
            loop.call_soon_threadsafe(self._audio_queue.put_nowait, audio_bytes)

        try:
            stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=self.channels,
                dtype="float32",
                blocksize=self.chunk_size,
                callback=audio_callback,
            )

            log.info(f"[bold cyan]Microphone active (VAD Threshold: 0.005)[/bold cyan]")
            chunks_sent = 0
            with stream:
                while self.is_listening:
                    audio_data = await self._audio_queue.get()
                    
                    # Skip sending if we're in the middle of a reconnect
                    if self._is_reconnecting or not self.ws:
                        continue
                    
                    audio_b64 = base64.b64encode(audio_data).decode("utf-8")
                    
                    # Use mediaChunks for compatibility
                    msg = {
                        "realtime_input": {
                            "media_chunks": [{
                                "data": audio_b64,
                                "mime_type": f"audio/pcm;rate={self.sample_rate}"
                            }]
                        }
                    }
                    try:
                        await self.ws.send(json.dumps(msg))
                    except Exception:
                        # WebSocket might be closed during reconnect, skip silently
                        continue
                    chunks_sent += 1
                    if chunks_sent % 500 == 0:
                        log.debug(f"Sent {chunks_sent} audio chunks...")
        except Exception as e:
            log.error(f"Capture error: {e}")

    async def _receive_responses_loop(self, on_transcript):
        """Handle incoming messages from Gemini (audio, tool calls, interruptions)."""
        while self.is_listening:
            try:
                if not self.ws or self._is_reconnecting:
                    await asyncio.sleep(0.5)
                    continue

                try:
                    message = await asyncio.wait_for(self.ws.recv(), timeout=5.0)
                except asyncio.TimeoutError:
                    # No message received — that's normal, just loop
                    continue
                except (websockets.exceptions.ConnectionClosed, 
                        websockets.exceptions.ConnectionClosedError,
                        websockets.exceptions.ConnectionClosedOK):
                    log.warning("[yellow]WebSocket closed — waiting for reconnect...[/yellow]")
                    await asyncio.sleep(1)
                    continue

                data = json.loads(message)
                log.debug(f"Received message from Gemini: {list(data.keys())}")
                
                # Handle Interruption
                if "interrupted" in data:
                    log.info("[yellow]User interrupted JARVIS[/yellow]")
                    self._clear_playback()
                    continue

                # Handle Server Content (Audio/Transcripts)
                content = data.get("serverContent") or data.get("server_content")
                if content:
                    # Audio Data
                    turn = content.get("modelTurn") or content.get("model_turn")
                    if turn:
                        parts = turn.get("parts", [])
                        for part in parts:
                            inline_data = part.get("inlineData") or part.get("inline_data")
                            if inline_data:
                                audio_data = base64.b64decode(inline_data["data"])
                                # Drop oldest if playback queue is full
                                if self._playback_queue.full():
                                    try:
                                        self._playback_queue.get_nowait()
                                    except asyncio.QueueEmpty:
                                        pass
                                self._playback_queue.put_nowait(audio_data)
                    
                    # Transcripts
                    transcript = self._extract_transcript(content)
                    if transcript:
                        role = "user" if ("inputTranscription" in content or "input_transcription" in content) else "jarvis"
                        log.info(f"[dim]Transcript ({role}): {transcript}[/dim]")
                        if on_transcript:
                            asyncio.create_task(on_transcript(role, transcript))

                # Handle Tool Calls
                tool_call = data.get("toolCall") or data.get("tool_call") or data.get("serverContent", {}).get("toolCall") or data.get("server_content", {}).get("tool_call")
                if tool_call:
                    await self._handle_gemini_tool_call(tool_call)

            except Exception as e:
                if self.is_listening and not self._is_reconnecting:
                    log.error(f"Receive error: {e}")
                await asyncio.sleep(0.5)

    def _extract_transcript(self, content: dict) -> str:
        """Extract input or output transcription."""
        if "inputTranscription" in content:
            return content["inputTranscription"].get("text", "")
        if "input_transcription" in content:
            return content["input_transcription"].get("text", "")
        if "outputTranscription" in content:
            return content["outputTranscription"].get("text", "")
        if "output_transcription" in content:
            return content["output_transcription"].get("text", "")
        
        turn = content.get("modelTurn") or content.get("model_turn")
        if turn:
            parts = turn.get("parts", [])
            for part in parts:
                if "text" in part:
                    return part["text"]
        return ""

    async def _playback_loop(self):
        """Play audio chunks from Gemini with batching for smoother sound."""
        try:
            stream = sd.OutputStream(
                samplerate=self.gemini_sample_rate,
                channels=1,
                dtype="float32",
                blocksize=4096,  # Larger blocks = smoother playback
            )
            
            with stream:
                while self.is_listening:
                    # Wait for first chunk
                    try:
                        data = await asyncio.wait_for(self._playback_queue.get(), timeout=2.0)
                    except asyncio.TimeoutError:
                        continue
                    
                    self.is_speaking = True
                    
                    # Batch multiple chunks together for smoother playback
                    chunks = [data]
                    await asyncio.sleep(0.05)  # Small buffer to collect nearby chunks
                    while not self._playback_queue.empty():
                        try:
                            chunks.append(self._playback_queue.get_nowait())
                        except asyncio.QueueEmpty:
                            break
                    
                    combined = b"".join(chunks)
                    samples = np.frombuffer(combined, dtype=np.int16).astype(np.float32) / 32767.0
                    stream.write(samples)
                    
                    if self._playback_queue.empty():
                        self.is_speaking = False
        except Exception as e:
            log.error(f"Playback error: {e}")

    def _clear_playback(self):
        """Empty the playback queue and stop speaking."""
        self._drain_queue(self._playback_queue)
        self.is_speaking = False

    async def _handle_gemini_tool_call(self, tool_call: dict):
        """Execute tools requested by Gemini and send results back.
        
        CRITICAL: We must await the tools before responding to Gemini.
        Previously this used asyncio.create_task() (fire-and-forget), which meant
        Gemini would say 'I opened the file' before the tool even executed.
        Now we use asyncio.gather() to run all tools concurrently but wait for
        all results before sending the response back to Gemini.
        """
        if not self.orchestrator:
            return

        calls = tool_call.get("functionCalls") or tool_call.get("function_calls") or []
        if not calls:
            return

        # Run all tool calls concurrently but await ALL results
        tasks = [self._execute_single_tool(call) for call in calls]
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _execute_single_tool(self, call: dict):
        """Execute a single tool and send the response back to Gemini."""
        name = call.get("name", "unknown")
        # Gemini Live API uses "args", OpenAI uses "arguments" — support both
        args = call.get("args") or call.get("arguments") or {}
        call_id = call.get("id", "")
        
        log.info(f"  - [magenta]{name}[/magenta] with {args}")
        
        try:
            # Execute via orchestrator
            result = await self.orchestrator._execute_skill(name, args)
            
            # Truncate large results to prevent Gemini context bloat
            result_str = result.to_string()
            if len(result_str) > 1000:
                result_str = result_str[:1000] + "... (truncated for speed)"
            
            response = {
                "toolResponse": {
                    "functionResponses": [{
                        "id": call_id,
                        "name": name,
                        "response": {"result": result_str}
                    }]
                }
            }
            if self.ws and not self._is_reconnecting:
                await self.ws.send(json.dumps(response))
        except Exception as e:
            log.error(f"Tool execution failed for {name}: {e}")
            error_response = {
                "toolResponse": {
                    "functionResponses": [{
                        "id": call_id,
                        "name": name,
                        "response": {"error": str(e)}
                    }]
                }
            }
            if self.ws and not self._is_reconnecting:
                try:
                    await self.ws.send(json.dumps(error_response))
                except:
                    pass

    async def speak(self, text: str):
        """
        Send text to Gemini to be spoken naturally.
        This is for external messages (e.g. from UI or proactive).
        """
        if not self.ws or self._is_reconnecting or getattr(self.ws, "closed", True):
            return
        if not text or not text.strip():
            return

        # Truncate very long text to keep Gemini session lean
        text = text[:300].rstrip() if len(text) > 300 else text

        msg = {
            "client_content": {
                "turns": [{"role": "user", "parts": [{"text": f"Say this to me naturally in one breath: {text}"}]}],
                "turn_complete": True
            }
        }
        try:
            await self.ws.send(json.dumps(msg))
        except Exception as e:
            log.error(f"Speak error: {e}")

    async def get_text_input(self) -> str:
        """Standard text input fallback."""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, lambda: input("You ▸ "))

    async def disconnect(self):
        """Close connection."""
        self.is_listening = False
        if self.ws:
            try:
                await self.ws.close()
            except:
                pass
            self.ws = None
            log.info("Voice connection closed.")
