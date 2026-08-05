"""
Face Control Processor Utility
Handles Face Center tracking and Eye Aspect Ratio (EAR) blink detection.
Updated with specific lid tracing for visual feedback.
"""

import cv2
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision
import numpy as np
from utils.logger import get_logger

log = get_logger(__name__)

class FaceControlProcessor:
    def __init__(self):
        self.detector = None
        # Face landmarks for tracking
        self.NOSE_TIP = 1
        
        # EAR Landmark indices
        # Left Eye (from user perspective)
        self.LEFT_EYE_HORIZ = (362, 263)
        self.LEFT_EYE_VERT_1 = (386, 374) # Top-Bottom
        self.LEFT_EYE_VERT_2 = (385, 380) # Inner-ish Top-Bottom
        
        # Right Eye
        self.RIGHT_EYE_HORIZ = (33, 133)
        self.RIGHT_EYE_VERT_1 = (159, 145) # Top-Bottom
        self.RIGHT_EYE_VERT_2 = (158, 153) # Inner-ish Top-Bottom

    def initialize(self, model_path="face_landmarker.task", blendshapes=False):
        try:
            base_options = python.BaseOptions(model_asset_path=model_path)
            options = vision.FaceLandmarkerOptions(
                base_options=base_options,
                num_faces=1,
                # ARKit blendshapes power the eye-control gesture vocabulary
                # (brow raise, jaw open, smile). Harmless for the older head/wink
                # HUD, which simply ignores them.
                output_face_blendshapes=blendshapes,
                min_face_detection_confidence=0.5,
                min_face_presence_confidence=0.5,
                min_tracking_confidence=0.5,
            )
            self.detector = vision.FaceLandmarker.create_from_options(options)
            return True
        except Exception as e:
            log.error(f"Failed to initialize FaceLandmarker: {e}")
            return False

    def get_eye_control_data(self, frame):
        """Full-fidelity output for gaze cursor control.

        Returns a dict with the raw landmark list (478 pts incl. iris) and a
        {blendshape_name: score} dict, or None if no face is found. The
        EyeGestureDetector consumes these directly.
        """
        if self.detector is None:
            return None

        frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=frame_rgb)
        detection_result = self.detector.detect(mp_image)

        if not detection_result.face_landmarks:
            return None

        landmarks = detection_result.face_landmarks[0]
        blendshapes = {}
        if getattr(detection_result, "face_blendshapes", None):
            for cat in detection_result.face_blendshapes[0]:
                blendshapes[cat.category_name] = cat.score

        return {"landmarks": landmarks, "blendshapes": blendshapes}

    def get_face_data(self, frame):
        if self.detector is None:
            return None

        frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=frame_rgb)
        
        detection_result = self.detector.detect(mp_image)
        
        if not detection_result.face_landmarks:
            return None

        landmarks = detection_result.face_landmarks[0]
        
        # Get Nose Tip for cursor tracking
        nose = landmarks[self.NOSE_TIP]
        
        # Calculate EAR for both eyes
        left_ear = self._calculate_ear(landmarks, self.LEFT_EYE_HORIZ, self.LEFT_EYE_VERT_1, self.LEFT_EYE_VERT_2)
        right_ear = self._calculate_ear(landmarks, self.RIGHT_EYE_HORIZ, self.RIGHT_EYE_VERT_1, self.RIGHT_EYE_VERT_2)
        
        # Return specific lid points for visualization
        l_lid_top = landmarks[self.LEFT_EYE_VERT_1[0]]
        l_lid_bot = landmarks[self.LEFT_EYE_VERT_1[1]]
        r_lid_top = landmarks[self.RIGHT_EYE_VERT_1[0]]
        r_lid_bot = landmarks[self.RIGHT_EYE_VERT_1[1]]
        
        return {
            "nose": (nose.x, nose.y),
            "left_ear": left_ear,
            "right_ear": right_ear,
            "l_lid": (l_lid_top.x, l_lid_top.y, l_lid_bot.x, l_lid_bot.y),
            "r_lid": (r_lid_top.x, r_lid_top.y, r_lid_bot.x, r_lid_bot.y),
            "landmarks": landmarks
        }

    def _calculate_ear(self, landmarks, horiz_idx, vert1_idx, vert2_idx):
        """Calculates Eye Aspect Ratio (EAR)."""
        # Horizontal distance
        p1 = landmarks[horiz_idx[0]]
        p4 = landmarks[horiz_idx[1]]
        width = np.sqrt((p1.x - p4.x)**2 + (p1.y - p4.y)**2)
        
        # Vertical distances
        p2 = landmarks[vert1_idx[0]]
        p6 = landmarks[vert1_idx[1]]
        v1 = np.sqrt((p2.x - p6.x)**2 + (p2.y - p6.y)**2)
        
        p3 = landmarks[vert2_idx[0]]
        p5 = landmarks[vert2_idx[1]]
        v2 = np.sqrt((p3.x - p5.x)**2 + (p3.y - p5.y)**2)
        
        ear = (v1 + v2) / (2.0 * width) if width != 0 else 0
        return ear

    def close(self):
        if self.detector:
            self.detector.close()
