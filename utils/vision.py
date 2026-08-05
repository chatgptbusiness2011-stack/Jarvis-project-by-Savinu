"""
JARVIS Agent — Vision Utility
Provides screenshot capture and visual analysis using the new Google GenAI SDK.
"""

import os
import datetime
import asyncio
import base64
import pyautogui
from PIL import Image
from google import genai
from utils.logger import get_logger
import config

log = get_logger(__name__)

class VisionService:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(VisionService, cls).__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized: return
        self.api_key = config.OPENROUTER_API_KEY
        
        if self.api_key:
            from openai import AsyncOpenAI
            self.client = AsyncOpenAI(
                base_url=config.OPENROUTER_BASE_URL,
                api_key=self.api_key
            )
            self.model_name = config.OPENROUTER_MODEL
        else:
            self.client = None

        self._initialized = True

    async def capture_screen(self, label: str = "Action") -> str:
        """Capture screen, compress heavily, and save."""
        try:
            base_dir = os.path.join(os.path.expanduser("~"), "Pictures", "JARVIS_Captures")
            os.makedirs(base_dir, exist_ok=True)
            path = os.path.join(base_dir, f"JARVIS_{label}_{datetime.datetime.now().strftime('%H%M%S')}.jpg")
            
            def _take_screenshot():
                img = pyautogui.screenshot()
                # Downscale resolution to max 1024x576 to drastically accelerate Vision API latency
                img.thumbnail((1024, 576))
                # Save as optimized JPEG rather than lossless PNG
                img.save(path, format="JPEG", quality=60)
                
            await asyncio.get_event_loop().run_in_executor(None, _take_screenshot)
            return path
        except Exception as e:
            log.error(f"Capture failed: {e}")
            raise

    async def get_image_base64(self, image_path: str) -> str:
        """Return base64-encoded image data for display in GUI."""
        try:
            with open(image_path, "rb") as f:
                return base64.b64encode(f.read()).decode("utf-8")
        except Exception as e:
            log.error(f"Failed to encode image: {e}")
            return ""

    async def analyze_image(self, image_path: str, prompt: str = "Describe the state of this application/screen.") -> str:
        """Analyze image using OpenRouter."""
        if not self.client: return "Vision unavailable."
        
        try:
            with open(image_path, "rb") as image_file:
                base64_image = base64.b64encode(image_file.read()).decode('utf-8')

            response = await self.client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/jpeg;base64,{base64_image}"
                                },
                            },
                        ],
                    }
                ],
                max_tokens=512,
            )
            return response.choices[0].message.content
        except Exception as e:
            log.error(f"Vision analysis failed: {e}")
            return f"Error: {e}"

    async def analyze_multiple_images(self, image_paths: list[str], prompt: str = "Describe what is seen in these images.") -> str:
        """Analyze multiple images using OpenRouter."""
        if not self.client: return "Vision unavailable."
        
        try:
            content = [{"type": "text", "text": prompt}]
            for path in image_paths:
                with open(path, "rb") as image_file:
                    base64_image = base64.b64encode(image_file.read()).decode('utf-8')
                content.append({
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/jpeg;base64,{base64_image}"
                    }
                })

            response = await self.client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {
                        "role": "user",
                        "content": content,
                    }
                ],
                max_tokens=1024,
            )
            return response.choices[0].message.content
        except Exception as e:
            log.error(f"Multi-image vision analysis failed: {e}")
            return f"Error: {e}"

    async def capture_and_analyze(self, label: str = "Action", prompt: str = None) -> dict:
        try:
            path = await self.capture_screen(label)
            analysis = await self.analyze_image(path, prompt) if prompt else await self.analyze_image(path)
            image_base64 = await self.get_image_base64(path)
            return {"path": path, "analysis": analysis, "image_base64": image_base64}
        except Exception as e:
            return {"error": str(e), "analysis": "Failed."}

vision_service = VisionService()
