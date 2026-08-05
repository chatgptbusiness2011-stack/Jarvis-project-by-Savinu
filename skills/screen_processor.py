import asyncio
import base64
import json
import os
import cv2
import numpy as np
import pyautogui
import sounddevice as sd
import websockets
from skills.base_skill import BaseSkill, SkillResult
from utils.logger import get_logger
import config

log = get_logger(__name__)

class ScreenProcessorSkill(BaseSkill):
    """
    Skill that starts a separate Gemini Live session for screen analysis.
    The model speaks directly from this session.
    """

    @property
    def name(self) -> str:
        return "screen_process"

    @property
    def description(self) -> str:
        return "Perform live analysis of the screen or a specific window. This launches a dedicated vision-voice agent."

    def __init__(self):
        self.is_active = False
        self._parameters = {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "What to look for on the screen."},
                "duration_seconds": {"type": "integer", "description": "How long to keep the vision session active.", "default": 10}
            }
        }

    def get_tool_definition(self):
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self._parameters
            }
        }

    async def execute(self, query: str = "Analyze the screen.", duration_seconds: int = 10, **kwargs) -> SkillResult:
        self.is_active = True
        log.info(f"[bold magenta]Starting dedicated Vision-Voice session:[/bold magenta] {query}")
        
        # We run this in a background task so we can return quickly if needed, 
        # but the user said "launched in a background thread" in main.py.
        # Actually, here we can just run it.
        
        try:
            await self._start_vision_session(query, duration_seconds)
            return SkillResult(success=True, data="Vision session completed.")
        except Exception as e:
            log.error(f"Vision session failed: {e}")
            return SkillResult(success=False, error=str(e))
        finally:
            self.is_active = False

    async def _start_vision_session(self, user_query, duration):
        api_key = config.GOOGLE_GEMINI_API_KEY
        model = config.GEMINI_MODEL
        url = f"wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1alpha.GenerativeService.BidiGenerateContent?key={api_key}"
        
        async with websockets.connect(url, max_size=None) as ws:
            # Setup
            setup = {
                "setup": {
                    "model": f"models/{model}",
                    "systemInstruction": {
                        "parts": [{"text": f"You are the Screen Intelligence module of JARVIS. Your task is: {user_query}. "
                                           f"Analyze the incoming video frames and speak your findings directly. "
                                           f"Keep your audio output brief and professional. Use the voice Charon."}]
                    },
                    "generationConfig": {
                        "responseModalities": ["AUDIO"],
                        "speechConfig": {
                            "voiceConfig": {
                                "prebuiltVoiceConfig": {"voiceName": "Charon"}
                            }
                        }
                    }
                }
            }
            await ws.send(json.dumps(setup))
            response = await ws.recv() # Wait for setupComplete
            if "setup_complete" not in response and "setupComplete" not in response:
                log.error(f"Vision setup failed: {response}")
                return

            # Start loops
            stop_event = asyncio.Event()
            
            async def send_frames():
                while not stop_event.is_set():
                    # Capture screen
                    screenshot = pyautogui.screenshot()
                    frame = cv2.cvtColor(np.array(screenshot), cv2.COLOR_RGB2BGR)
                    # Resize for latency
                    frame = cv2.resize(frame, (640, 360))
                    _, buffer = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 50])
                    b64_frame = base64.b64encode(buffer).decode('utf-8')
                    
                    msg = {
                        "realtimeInput": {
                            "mediaChunks": [{
                                "data": b64_frame,
                                "mimeType": "image/jpeg"
                            }]
                        }
                    }
                    await ws.send(json.dumps(msg))
                    await asyncio.sleep(1.0) # 1 FPS for analysis

            async def receive_audio():
                # Simple playback loop
                stream = sd.OutputStream(samplerate=24000, channels=1, dtype='float32')
                with stream:
                    async for message in ws:
                        data = json.loads(message)
                        content = data.get("serverContent") or data.get("server_content")
                        if content:
                            turn = content.get("modelTurn") or content.get("model_turn")
                            if turn:
                                for part in turn.get("parts", []):
                                    if "inlineData" in part:
                                        audio_data = base64.b64decode(part["inlineData"]["data"])
                                        samples = np.frombuffer(audio_data, dtype=np.int16).astype(np.float32) / 32767.0
                                        await asyncio.to_thread(stream.write, samples)

            # Run for duration
            try:
                async with asyncio.TaskGroup() as tg:
                    tg.create_task(send_frames())
                    tg.create_task(receive_audio())
                    await asyncio.sleep(duration)
                    stop_event.set()
            except Exception:
                pass

