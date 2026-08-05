"""
JARVIS Agent — System Control Skill
Controls Windows system settings like volume, screenshots, and monitors hardware stats.
"""

import asyncio
import os
import sys
import datetime
from typing import Optional
from skills.base_skill import BaseSkill, SkillResult
from utils.logger import get_logger
import config

# External libraries
try:
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    from comtypes import CLSCTX_ALL
    from ctypes import cast, POINTER
    PYCAW_AVAILABLE = True
except ImportError:
    PYCAW_AVAILABLE = False

try:
    import psutil
    PSUTIL_AVAILABLE = True
except ImportError:
    PSUTIL_AVAILABLE = False

try:
    import pyautogui
    PYAUTOGUI_AVAILABLE = True
except ImportError:
    PYAUTOGUI_AVAILABLE = False

log = get_logger(__name__)

class SystemControlSkill(BaseSkill):
    """Skill to control Windows system settings."""

    @property
    def name(self) -> str:
        return "system_control"

    @property
    def description(self) -> str:
        return (
            "Control hardware and OS settings. Capabilities: set volume, toggle mute, "
            "take screenshots, and retrieve system status (CPU, RAM, Battery)."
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
                        "action": {
                            "type": "string",
                            "enum": ["set_volume", "mute_toggle", "screenshot", "status", "wait_and_capture", "set_wallpaper", "toggle_theme"],
                            "description": "The system action to perform. 'toggle_theme' switches between Dark and Light mode.",
                        },
                        "path": {
                            "type": "string",
                            "description": "Used with 'set_wallpaper'. Path to the image file."
                        },
                        "value": {
                            "type": "integer",
                            "description": "Used with 'set_volume' (0-100) or 'wait_and_capture' (seconds to wait)."
                        },
                        "visual_confirmation": {
                            "type": "boolean",
                            "description": "If true, analyze the screenshot and return a description of what is seen."
                        }
                    },
                    "required": ["action"],
                },
            },
        }

    async def execute(self, action: str, value: int = 3, visual_confirmation: bool = True, path: str = None, progress_callback=None) -> SkillResult:
        """Execute the requested system action."""
        if action == "set_volume":
            return self._set_volume(value)
        elif action == "mute_toggle":
            return self._mute_toggle()
        elif action == "screenshot":
            return await self._take_screenshot(visual_confirmation)
        elif action == "status":
            return self._get_status()
        elif action == "wait_and_capture":
            return await self._wait_and_capture(value, visual_confirmation)
        elif action == "set_wallpaper":
            return self._set_wallpaper(path)
        elif action == "toggle_theme":
            return self._toggle_theme()
        else:
            return SkillResult(success=False, data="", error=f"Unknown action: {action}")

    def _set_wallpaper(self, path: str) -> SkillResult:
        """Set the desktop wallpaper."""
        if not path:
            return SkillResult(success=False, data="", error="Path is required for set_wallpaper.")
        
        path = os.path.abspath(path)
        if not os.path.exists(path):
            return SkillResult(success=False, data="", error=f"Image not found: {path}")

        try:
            import ctypes
            from ctypes import wintypes
            
            # SPI_SETDESKWALLPAPER = 20
            # SPIF_UPDATEINIFILE (0x01) | SPIF_SENDWININICHANGE (0x02) = 3
            
            spi = ctypes.windll.user32.SystemParametersInfoW
            spi.argtypes = [wintypes.UINT, wintypes.UINT, wintypes.LPWSTR, wintypes.UINT]
            spi.restype = wintypes.BOOL
            
            result = spi(20, 0, path, 3)
            
            if result:
                return SkillResult(success=True, data="Desktop wallpaper updated successfully.", notification="Wallpaper Updated")
            else:
                error_code = ctypes.windll.kernel32.GetLastError()
                return SkillResult(success=False, data="", error=f"Windows API failed to set wallpaper. Error code: {error_code}")
        except Exception as e:
            log.error(f"Failed to set wallpaper: {e}")
            return SkillResult(success=False, data="", error=f"Exception while setting wallpaper: {str(e)}")

    def _set_volume(self, level: int) -> SkillResult:
        """Set system volume (0-100)."""
        if not PYCAW_AVAILABLE:
            return SkillResult(success=False, data="", error="pycaw library not installed.")
        try:
            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            volume = cast(interface, POINTER(IAudioEndpointVolume))
            scalar = max(0.0, min(1.0, level / 100.0))
            volume.SetMasterVolumeLevelScalar(scalar, None)
            return SkillResult(success=True, data=f"System volume set to {level}%.", notification=f"Volume: {level}%")
        except Exception as e:
            return SkillResult(success=False, data="", error=str(e))

    def _mute_toggle(self) -> SkillResult:
        """Toggle system mute."""
        if not PYCAW_AVAILABLE:
            return SkillResult(success=False, data="", error="pycaw library not installed.")
        try:
            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            volume = cast(interface, POINTER(IAudioEndpointVolume))
            is_muted = volume.GetMute()
            volume.SetMute(not is_muted, None)
            state = "muted" if not is_muted else "unmuted"
            return SkillResult(success=True, data=f"System audio has been {state}.", notification=f"Audio {state}")
        except Exception as e:
            return SkillResult(success=False, data="", error=str(e))

    async def _take_screenshot(self, analyze: bool = True) -> SkillResult:
        """Take a screenshot and optionally analyze it."""
        from utils.vision import vision_service
        try:
            if analyze:
                result = await vision_service.capture_and_analyze("Manual_Capture")
                analysis = result.get("analysis", "No analysis available.")
                filepath = result.get("path", "Unknown path")
                return SkillResult(
                    success=True,
                    data=f"Sir, I've captured the screen and analyzed it.\n\nVisual Analysis:\n{analysis}",
                    notification="Screen Analyzed",
                    metadata={"screenshot_path": filepath, "has_screenshot": True}
                )
            else:
                filepath = await vision_service.capture_screen("Manual_Capture")
                return SkillResult(
                    success=True, 
                    data=f"Screenshot saved to: {filepath}",
                    notification="Screenshot Captured",
                    metadata={"screenshot_path": filepath, "has_screenshot": True}
                )
        except Exception as e:
            return SkillResult(success=False, data="", error=str(e))

    async def _wait_and_capture(self, wait_seconds: int = 3, analyze: bool = True) -> SkillResult:
        from utils.vision import vision_service
        try:
            log.info(f"Waiting {wait_seconds} seconds before capture...")
            await asyncio.sleep(wait_seconds)
            return await self._take_screenshot(analyze)
        except Exception as e:
            return SkillResult(success=False, data="", error=str(e))

    def _toggle_theme(self) -> SkillResult:
        """Toggle between Windows Dark and Light theme."""
        try:
            import winreg
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", 0, winreg.KEY_ALL_ACCESS)
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            new_value = 0 if value == 1 else 1
            winreg.SetValueEx(key, "AppsUseLightTheme", 0, winreg.REG_DWORD, new_value)
            winreg.SetValueEx(key, "SystemUsesLightTheme", 0, winreg.REG_DWORD, new_value)
            winreg.CloseKey(key)
            mode = "Light" if new_value == 1 else "Dark"
            return SkillResult(success=True, data=f"System theme toggled to {mode} mode.", notification=f"Theme: {mode}")
        except Exception as e:
            return SkillResult(success=False, data="", error=f"Failed to toggle theme: {e}")

    def _get_status(self) -> SkillResult:
        """Get CPU, RAM, and Battery status."""
        if not PSUTIL_AVAILABLE:
            return SkillResult(success=False, data="", error="psutil not installed.")
        try:
            cpu = psutil.cpu_percent(interval=None)
            ram = psutil.virtual_memory().percent
            battery = psutil.sensors_battery()
            status_str = f"CPU Usage: {cpu}%\nRAM Usage: {ram}%"
            if battery:
                status_str += f"\nBattery: {battery.percent}% {'(Charging)' if battery.power_plugged else '(Unplugged)'}"
            return SkillResult(success=True, data=status_str)
        except Exception as e:
            return SkillResult(success=False, data="", error=str(e))
