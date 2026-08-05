"""
JARVIS Agent — Webcam Skill
Allows JARVIS to see through the user's webcam middle-conversation.
"""

import os
import datetime
import asyncio
import cv2
from skills.base_skill import BaseSkill, SkillResult
from utils.logger import get_logger
import config

log = get_logger(__name__)

class WebcamSkill(BaseSkill):
    """Skill to capture a frame from the webcam and analyze it."""

    @property
    def name(self) -> str:
        return "use_webcam"

    @property
    def description(self) -> str:
        return "Capture a clear image from the user's webcam and analyze/describe what is seen. Use this whenever the user asks you to look at something, see through their camera, or help with a physical object or room environment."

    def __init__(self):
        self.orchestrator = None
        self.timeout = 60.0
        self._parameters = {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "What to look for or describe in the webcam frame, e.g., 'describe what is in front of the camera', 'what object am I holding?', or 'read the text on this paper'."
                }
            },
            "required": ["query"]
        }

    def get_tool_definition(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self._parameters
            }
        }

    def _detect_and_crop_objects(self, frame):
        import numpy as np
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        edges = cv2.Canny(blurred, 40, 120)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
        closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel)
        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        objects = []
        contours = sorted(contours, key=cv2.contourArea, reverse=True)
        obj_id = 1
        for contour in contours:
            area = cv2.contourArea(contour)
            if 3500 < area < (frame.shape[0] * frame.shape[1] * 0.85):
                x, y, w, h = cv2.boundingRect(contour)
                aspect_ratio = float(w) / h
                if 0.2 < aspect_ratio < 5.0:
                    pad = 15
                    x1 = max(0, x - pad)
                    y1 = max(0, y - pad)
                    x2 = min(frame.shape[1], x + w + pad)
                    y2 = min(frame.shape[0], y + h + pad)
                    cropped = frame[y1:y2, x1:x2]
                    objects.append({
                        "id": obj_id,
                        "cropped": cropped
                    })
                    obj_id += 1
                    if obj_id > 6:
                        break
        return objects

    async def execute(self, query: str = "Describe what you see through the webcam.", progress_callback=None, **kwargs) -> SkillResult:
        if progress_callback:
            await progress_callback("Accessing optical array...")

        # Create captures directory
        base_dir = os.path.join(os.path.expanduser("~"), "Pictures", "JARVIS_Captures")
        os.makedirs(base_dir, exist_ok=True)
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        image_path = os.path.join(base_dir, f"JARVIS_Webcam_{timestamp}.jpg")

        frame = None
        hud_active = False
        detected_objects = []

        gui = getattr(self.orchestrator, "gui", None) if self.orchestrator else None
        
        # 1. Try to capture from existing WebcamAssistantHUD if open, or open it
        if gui:
            # If not open, launch the webcam assistant window
            if not hasattr(gui, "webcam_assistant_win") or gui.webcam_assistant_win is None or not gui.webcam_assistant_win.winfo_exists():
                if progress_callback:
                    await progress_callback("Initializing Webcam Assistant Interface...")
                
                # Open on main thread
                gui.after(0, lambda: gui.open_webcam_assistant())
            
            # Wait up to 3 seconds for the frame to be populated
            for _ in range(30):
                if hasattr(gui, "webcam_assistant_win") and gui.webcam_assistant_win and gui.webcam_assistant_win.winfo_exists():
                    frame = getattr(gui.webcam_assistant_win, "latest_raw_frame", None)
                    if frame is not None:
                        detected_objects = getattr(gui.webcam_assistant_win, "latest_detected_objects", [])
                        hud_active = True
                        break
                await asyncio.sleep(0.1)

        # Fallback to direct capture if GUI is not available or lacks frames
        if frame is None:
            if progress_callback:
                await progress_callback("Activating camera hardware & stabilizing exposure...")

            def _direct_capture():
                cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
                if not cap.isOpened():
                    cap = cv2.VideoCapture(0)
                    
                if not cap.isOpened():
                    raise RuntimeError("Webcam is already in use by another application or disconnected.")
                
                # Request 720p resolution for clear detail
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
                
                # Warm up sensor / settle auto-exposure & focus (discard first 10 frames)
                latest_frame = None
                import time
                for _ in range(10):
                    ret, f = cap.read()
                    if ret and f is not None:
                        latest_frame = f
                    time.sleep(0.03) # Settle interval
                
                cap.release()
                if latest_frame is None:
                    raise RuntimeError("Failed to capture a valid frame from the camera sensor.")
                return latest_frame

            try:
                loop = asyncio.get_event_loop()
                frame = await loop.run_in_executor(None, _direct_capture)
            except Exception as e:
                log.error(f"Direct camera capture failed: {e}")
                return SkillResult(success=False, error=str(e), data="Failed to access camera hardware.")

        # If we have frame but no objects detected yet (e.g. fallback direct capture)
        if frame is not None and not detected_objects:
            detected_objects = self._detect_and_crop_objects(frame)

        # Save main frame to disk
        try:
            def _save_frame(img, path):
                cv2.imwrite(path, img)
            
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, _save_frame, frame, image_path)
        except Exception as e:
            log.error(f"Failed to write image file: {e}")
            return SkillResult(success=False, error=f"Failed to save captured frame: {e}", data="Write failure.")

        # Save cropped objects and collect their paths
        image_paths = [image_path]
        try:
            for obj in detected_objects:
                obj_img = obj.get("cropped")
                if obj_img is not None and obj_img.size > 0:
                    obj_path = os.path.join(base_dir, f"JARVIS_Webcam_Obj_{timestamp}_{obj['id']}.jpg")
                    await loop.run_in_executor(None, _save_frame, obj_img, obj_path)
                    image_paths.append(obj_path)
        except Exception as e:
            log.error(f"Failed to save cropped objects: {e}")

        # Analyze frames using vision service
        if progress_callback:
            await progress_callback("Processing visual feeds through brain...")

        try:
            from utils.vision import vision_service
            
            # Formulate detailed prompt for object detection and answering query
            full_prompt = (
                f"The user asks: '{query}'.\n"
                f"You are looking at the webcam feed. Below, I have provided the main frame followed by cropped images of detected separate objects.\n"
                f"Identify each object separately and treat them as distinct entities. Instantly look at them and answer the question."
            )
            
            analysis = await vision_service.analyze_multiple_images(image_paths, full_prompt)
            image_base64 = await vision_service.get_image_base64(image_path)

            metadata = {
                "has_screenshot": True, # Triggers inline UI rendering in Jarvis Chat
                "screenshot_path": image_path,
                "image_base64": image_base64
            }

            return SkillResult(
                success=True,
                data=f"[Webcam Feed Analysis]: {analysis}",
                metadata=metadata,
                notification="Webcam Scan Completed"
            )
        except Exception as e:
            log.error(f"Vision service analysis failed: {e}")
            return SkillResult(
                success=False,
                error=f"Webcam image captured successfully but analysis failed: {e}",
                data=f"Image saved at {image_path} but analysis failed."
            )
