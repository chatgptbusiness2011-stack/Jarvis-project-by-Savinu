"""
Calibration Manager
Handles mapping face center (nose) coordinates to screen pixels.
Uses a relative displacement model from a calibrated center.
"""

import json
import os
import numpy as np
from utils.logger import get_logger

log = get_logger(__name__)

class CalibrationManager:
    def __init__(self, config_path="face_calibration.json"):
        self.config_path = config_path
        self.center_x = 0.5
        self.center_y = 0.5
        self.is_calibrated = False
        
        # Sensitivity (gain)
        # Higher values mean more screen movement per head movement
        self.sensitivity_x = 3.5 
        self.sensitivity_y = 4.5
        
        self.load()

    def set_center(self, x, y):
        """Calibrate the neutral head position."""
        self.center_x = x
        self.center_y = y
        self.is_calibrated = True
        self.save()

    def map_to_screen(self, current_x, current_y, screen_w, screen_h):
        """
        Maps current face position to screen pixels using a relative offset
        from the centered neutral pose.
        """
        if not self.is_calibrated:
            return screen_w // 2, screen_h // 2

        # Displacement from center
        dx = current_x - self.center_x
        dy = current_y - self.center_y
        
        # Apply sensitivity and map to percent of screen
        # Note: Head movement Left (user perspective) is decrease in X (norm)
        # We want cursor to move Left, so dx * sensitivity is direct.
        pos_x = 0.5 + (dx * self.sensitivity_x)
        pos_y = 0.5 + (dy * self.sensitivity_y)
        
        # Clamp 0-1
        pos_x = max(0, min(1, pos_x))
        pos_y = max(0, min(1, pos_y))
        
        return int(pos_x * screen_w), int(pos_y * screen_h)

    def save(self):
        try:
            data = {
                "center_x": self.center_x,
                "center_y": self.center_y,
                "sensitivity_x": self.sensitivity_x,
                "sensitivity_y": self.sensitivity_y
            }
            with open(self.config_path, "w") as f:
                json.dump(data, f, indent=2)
        except Exception as e:
            log.error(f"Failed to save calibration: {e}")

    def load(self):
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r") as f:
                    data = json.load(f)
                    self.center_x = data.get("center_x", 0.5)
                    self.center_y = data.get("center_y", 0.5)
                    self.sensitivity_x = data.get("sensitivity_x", 3.5)
                    self.sensitivity_y = data.get("sensitivity_y", 4.5)
                    self.is_calibrated = True
            except:
                pass

calibration_manager = CalibrationManager()
