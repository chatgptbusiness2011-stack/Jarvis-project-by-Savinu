"""
JARVIS Agent — Reminder Skill
Sets reminders using Windows Task Scheduler (persistent) and
in-process timers (immediate). Shows Windows toast notifications.
"""

import asyncio
import json
import os
import subprocess
import sys
import uuid
from datetime import datetime, timedelta
from skills.base_skill import BaseSkill, SkillResult
from utils.logger import get_logger
import config

log = get_logger(__name__)

# Try date parsing
try:
    from dateutil import parser as dateparser
    from dateutil.relativedelta import relativedelta
    DATEUTIL_AVAILABLE = True
except ImportError:
    DATEUTIL_AVAILABLE = False
    log.warning("[yellow]python-dateutil not installed — limited time parsing[/yellow]")


# Path for the reminder notification helper script
NOTIFY_SCRIPT = os.path.join(config.REMINDER_SCRIPT_DIR, "_show_notification.py")
REMINDERS_DB = os.path.join(config.REMINDER_SCRIPT_DIR, "reminders.json")


class ReminderSkill(BaseSkill):
    """
    Set reminders that appear as Windows toast notifications.
    Short reminders use in-process timers.
    Long/persistent reminders use Windows Task Scheduler.
    """

    def __init__(self):
        self._active_timers: list[asyncio.Task] = []
        self._reminders: list[dict] = []
        from core.auth import auth_manager
        self.reminders_db = auth_manager.get_user_data_path("reminders.json")
        self._ensure_directories()
        self._load_reminders()
        self._create_notify_script()

    @property
    def name(self) -> str:
        return "set_reminder"

    @property
    def description(self) -> str:
        return "Set reminders that appear as Windows toast notifications"

    def get_tool_definition(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": (
                    "Set a reminder that will appear as a Windows toast notification. "
                    "Supports both relative times ('in 30 minutes', 'in 2 hours') "
                    "and absolute times ('at 3:00 PM', 'at 15:00 tomorrow'). "
                    "The reminder persists even if JARVIS is restarted."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "message": {
                            "type": "string",
                            "description": "The reminder message to display in the notification.",
                        },
                        "time": {
                            "type": "string",
                            "description": (
                                "When to trigger the reminder. Accepts natural language like "
                                "'in 30 minutes', 'in 1 hour', 'at 3:00 PM', 'at 15:00 tomorrow', "
                                "or ISO format '2026-04-12T15:00:00'."
                            ),
                        },
                    },
                    "required": ["message", "time"],
                },
            },
        }

    def get_list_tool_definition(self) -> dict:
        """Standalone definition for listing reminders."""
        return {
            "type": "function",
            "function": {
                "name": "list_reminders",
                "description": "List all active reminders that JARVIS has set.",
                "parameters": {
                    "type": "object",
                    "properties": {},
                    "required": [],
                },
            },
        }

    def _ensure_directories(self):
        """Create the reminders directory if it doesn't exist."""
        os.makedirs(config.REMINDER_SCRIPT_DIR, exist_ok=True)
        db_dir = os.path.dirname(self.reminders_db)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)

    def _create_notify_script(self):
        """Create the helper script that shows toast notifications."""
        script_content = '''"""
JARVIS Reminder — Notification Helper
This script is called by Windows Task Scheduler to show toast notifications.
Usage: python _show_notification.py "Title" "Message"
"""
import sys

def show_notification(title, message):
    """Show a Windows toast notification."""
    try:
        from win10toast import ToastNotifier
        toaster = ToastNotifier()
        toaster.show_toast(
            title,
            message,
            duration=10,
            threaded=False,
        )
    except ImportError:
        # Fallback: use PowerShell notification
        import subprocess
        ps_cmd = f"""
        [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
        [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
        $template = @"
        <toast>
            <visual>
                <binding template="ToastGeneric">
                    <text>{title}</text>
                    <text>{message}</text>
                </binding>
            </visual>
            <audio src="ms-winsoundevent:Notification.Default"/>
        </toast>
"@
        $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
        $xml.LoadXml($template)
        $toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
        [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("JARVIS").Show($toast)
        """
        subprocess.run(["powershell", "-Command", ps_cmd], capture_output=True)

if __name__ == "__main__":
    if len(sys.argv) >= 3:
        show_notification(sys.argv[1], sys.argv[2])
    elif len(sys.argv) >= 2:
        show_notification("JARVIS Reminder", sys.argv[1])
    else:
        show_notification("JARVIS Reminder", "You have a reminder!")
'''
        with open(NOTIFY_SCRIPT, "w", encoding="utf-8") as f:
            f.write(script_content)

    def _load_reminders(self):
        """Load saved reminders from disk."""
        if os.path.exists(self.reminders_db):
            try:
                with open(self.reminders_db, "r") as f:
                    self._reminders = json.load(f)
            except Exception:
                self._reminders = []
        else:
            self._reminders = []
            if os.path.exists(REMINDERS_DB) and self.reminders_db != REMINDERS_DB:
                try:
                    with open(REMINDERS_DB, "r") as f:
                        self._reminders = json.load(f)
                except Exception:
                    self._reminders = []

        changed = False
        for reminder in self._reminders:
            if "id" not in reminder:
                reminder["id"] = str(uuid.uuid4())
                changed = True
        if changed:
            self._save_reminders()

    def _save_reminders(self):
        """Save reminders to disk."""
        try:
            with open(self.reminders_db, "w") as f:
                json.dump(self._reminders, f, indent=2, default=str)
        except Exception as e:
            log.error("Failed to save reminders: %s", str(e))

    async def execute(self, progress_callback=None, **kwargs) -> SkillResult:
        """
        Set a reminder.

        Args:
            message: The reminder message
            time: When to remind (natural language or ISO format)
        """
        message = kwargs.get("message", "")
        time_str = kwargs.get("time", "")

        if not message:
            return SkillResult(success=False, data="", error="No reminder message provided.")
        if not time_str:
            return SkillResult(success=False, data="", error="No reminder time provided.")

        log.info("[bold yellow]Setting reminder:[/bold yellow] %s at %s", message, time_str)

        try:
            # Parse the time
            trigger_time = self._parse_time(time_str)
            if trigger_time is None:
                return SkillResult(
                    success=False,
                    data="",
                    error=f"Could not parse time: '{time_str}'. Try 'in 30 minutes' or 'at 3:00 PM'.",
                )

            now = datetime.now()
            if trigger_time <= now:
                return SkillResult(
                    success=False,
                    data="",
                    error=f"The specified time ({trigger_time.strftime('%I:%M %p')}) is in the past.",
                )

            delay_seconds = (trigger_time - now).total_seconds()

            # Save reminder to database
            reminder_record = {
                "id": str(uuid.uuid4()),
                "message": message,
                "trigger_time": trigger_time.isoformat(),
                "created_at": now.isoformat(),
                "status": "active",
            }
            self._reminders.append(reminder_record)
            self._save_reminders()

            # Choose strategy based on delay
            if delay_seconds <= 3600:  # Less than 1 hour: use in-process timer
                task = asyncio.create_task(
                    self._timer_reminder(delay_seconds, message, len(self._reminders) - 1)
                )
                self._active_timers.append(task)
                method = "in-process timer"
            else:
                # Use Windows Task Scheduler for persistence
                task_name = await self._schedule_task(message, trigger_time)
                if task_name:
                    reminder_record["task_name"] = task_name
                    self._save_reminders()
                method = "Windows Task Scheduler"

            time_display = trigger_time.strftime("%I:%M %p on %B %d, %Y")
            log.info("[green]Reminder set for %s[/green] (via %s)", time_display, method)

            return SkillResult(
                success=True,
                data=(
                    f"Reminder set successfully!\n"
                    f"Message: {message}\n"
                    f"Time: {time_display}\n"
                    f"In: {self._format_duration(delay_seconds)}\n"
                    f"Method: {method}"
                ),
            )

        except Exception as e:
            log.error("[bold red]Reminder error:[/bold red] %s", str(e))
            return SkillResult(
                success=False,
                data="",
                error=f"Failed to set reminder: {str(e)}",
            )

    def _parse_time(self, time_str: str) -> datetime | None:
        """Parse natural language time into a datetime object."""
        now = datetime.now()
        time_lower = time_str.lower().strip()

        # Handle relative times: "in X minutes/hours/seconds"
        if time_lower.startswith("in "):
            return self._parse_relative_time(time_lower[3:], now)

        # Handle "X minutes/hours from now"
        if "from now" in time_lower:
            return self._parse_relative_time(time_lower.replace("from now", "").strip(), now)

        # Handle "at HH:MM" or "at H:MM PM"
        if time_lower.startswith("at "):
            time_part = time_lower[3:].strip()
            return self._parse_absolute_time(time_part, now)

        # Handle "tomorrow at ..."
        if "tomorrow" in time_lower:
            time_part = time_lower.replace("tomorrow", "").replace("at", "").strip()
            target = now + timedelta(days=1)
            if time_part:
                parsed = self._parse_absolute_time(time_part, target)
                if parsed:
                    return parsed
            return target.replace(hour=9, minute=0, second=0)  # Default 9 AM

        # Try dateutil parser
        if DATEUTIL_AVAILABLE:
            try:
                parsed = dateparser.parse(time_str, fuzzy=True)
                if parsed:
                    # If no date component and the time is in the past, assume tomorrow
                    if parsed.date() == now.date() and parsed < now:
                        parsed += timedelta(days=1)
                    return parsed
            except Exception:
                pass

        # Try ISO format
        try:
            return datetime.fromisoformat(time_str)
        except ValueError:
            pass

        return None

    def _parse_relative_time(self, duration_str: str, now: datetime) -> datetime | None:
        """Parse relative duration like '30 minutes', '2 hours', '1 hour 30 minutes'."""
        import re

        total_seconds = 0
        patterns = [
            (r"(\d+)\s*(?:second|sec|s)(?:s)?", 1),
            (r"(\d+)\s*(?:minute|min|m)(?:s)?", 60),
            (r"(\d+)\s*(?:hour|hr|h)(?:s)?", 3600),
            (r"(\d+)\s*(?:day|d)(?:s)?", 86400),
        ]

        for pattern, multiplier in patterns:
            match = re.search(pattern, duration_str)
            if match:
                total_seconds += int(match.group(1)) * multiplier

        if total_seconds > 0:
            return now + timedelta(seconds=total_seconds)

        # Try just a number (assume minutes)
        try:
            minutes = float(duration_str.strip())
            return now + timedelta(minutes=minutes)
        except ValueError:
            pass

        return None

    def _parse_absolute_time(self, time_str: str, reference_date: datetime) -> datetime | None:
        """Parse absolute time like '3:00 PM', '15:00', '3pm'."""
        import re

        time_str = time_str.strip().upper()

        # Match patterns like "3:00 PM", "3PM", "15:00"
        # 12-hour format
        match = re.match(r"(\d{1,2}):?(\d{2})?\s*(AM|PM)", time_str)
        if match:
            hour = int(match.group(1))
            minute = int(match.group(2) or 0)
            ampm = match.group(3)

            if ampm == "PM" and hour != 12:
                hour += 12
            elif ampm == "AM" and hour == 12:
                hour = 0

            return reference_date.replace(hour=hour, minute=minute, second=0, microsecond=0)

        # 24-hour format
        match = re.match(r"(\d{1,2}):(\d{2})", time_str)
        if match:
            hour = int(match.group(1))
            minute = int(match.group(2))
            return reference_date.replace(hour=hour, minute=minute, second=0, microsecond=0)

        return None

    def _format_duration(self, seconds: float) -> str:
        """Format seconds into a human-readable duration."""
        if seconds < 60:
            return f"{int(seconds)} seconds"
        elif seconds < 3600:
            minutes = int(seconds // 60)
            return f"{minutes} minute{'s' if minutes != 1 else ''}"
        elif seconds < 86400:
            hours = int(seconds // 3600)
            minutes = int((seconds % 3600) // 60)
            parts = [f"{hours} hour{'s' if hours != 1 else ''}"]
            if minutes > 0:
                parts.append(f"{minutes} minute{'s' if minutes != 1 else ''}")
            return " ".join(parts)
        else:
            days = int(seconds // 86400)
            return f"{days} day{'s' if days != 1 else ''}"

    async def _timer_reminder(self, delay: float, message: str, index: int):
        """In-process timer that shows a notification after delay."""
        try:
            await asyncio.sleep(delay)

            log.info("[bold yellow]REMINDER:[/bold yellow] %s", message)

            # Show toast notification
            python_exe = sys.executable
            process = await asyncio.create_subprocess_exec(
                python_exe, NOTIFY_SCRIPT, "JARVIS Reminder", message,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await process.wait()

            # Update status
            if index < len(self._reminders):
                self._reminders[index]["status"] = "completed"
                self._save_reminders()

        except asyncio.CancelledError:
            log.info("Reminder cancelled: %s", message)
        except Exception as e:
            log.error("Reminder notification failed: %s", str(e))

    async def _schedule_task(self, message: str, trigger_time: datetime):
        """Create a Windows Scheduled Task for persistent reminders."""
        task_name = f"JARVIS_Reminder_{int(trigger_time.timestamp())}"
        python_exe = sys.executable

        # Format time for schtasks
        time_formatted = trigger_time.strftime("%H:%M")
        date_formatted = trigger_time.strftime("%m/%d/%Y")

        # Escape message for command line
        safe_message = message.replace('"', '\\"')

        cmd = (
            f'schtasks /create /tn "{task_name}" '
            f'/tr "\\"{python_exe}\\" \\"{NOTIFY_SCRIPT}\\" \\"JARVIS Reminder\\" \\"{safe_message}\\"" '
            f'/sc once /st {time_formatted} /sd {date_formatted} /f'
        )

        process = await asyncio.create_subprocess_shell(
            cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()

        if process.returncode != 0:
            error = stderr.decode() if stderr else "Unknown error"
            log.warning("schtasks failed: %s — falling back to timer", error)
            # Fallback to in-process timer
            delay = (trigger_time - datetime.now()).total_seconds()
            if delay > 0:
                task = asyncio.create_task(
                    self._timer_reminder(delay, message, len(self._reminders) - 1)
                )
                self._active_timers.append(task)
        else:
            log.info("[green]Scheduled task created: %s[/green]", task_name)
            return task_name
        return None

    async def list_reminders(self) -> SkillResult:
        """List all active reminders."""
        active = self.get_active_reminders()

        if not active:
            return SkillResult(
                success=True,
                data="No active reminders.",
                metadata={"count": 0, "reminders": []},
            )

        lines = ["Active reminders:\n"]
        for i, r in enumerate(active, 1):
            trigger = datetime.fromisoformat(r["trigger_time"])
            lines.append(f"{i}. {r['message']}")
            lines.append(f"   Time: {trigger.strftime('%I:%M %p on %B %d, %Y')}")
            lines.append("")

        return SkillResult(
            success=True,
            data="\n".join(lines),
            metadata={"count": len(active), "reminders": active},
        )

    def get_active_reminders(self, search: str = "") -> list[dict]:
        query = search.strip().lower()
        active = [r for r in self._reminders if r.get("status") == "active"]
        if query:
            active = [r for r in active if query in r.get("message", "").lower()]
        return sorted(active, key=lambda r: r.get("trigger_time", ""))

    async def add_reminder(self, message: str, time_str: str) -> SkillResult:
        return await self.execute(message=message, time=time_str)

    async def remove_reminder(self, reminder_id: str) -> SkillResult:
        reminder = self._find_reminder(reminder_id)
        if not reminder:
            return SkillResult(success=False, data="", error="Reminder not found.")
        reminder["status"] = "cancelled"
        reminder["updated_at"] = datetime.now().isoformat()
        self._save_reminders()
        await self._delete_scheduled_task(reminder.get("task_name"))
        return SkillResult(success=True, data="Reminder removed.")

    async def edit_reminder(self, reminder_id: str, message: str, time_str: str) -> SkillResult:
        reminder = self._find_reminder(reminder_id)
        if not reminder:
            return SkillResult(success=False, data="", error="Reminder not found.")

        trigger_time = self._parse_time(time_str)
        if trigger_time is None:
            return SkillResult(success=False, data="", error=f"Could not parse time: '{time_str}'.")
        if trigger_time <= datetime.now():
            return SkillResult(success=False, data="", error="Reminder time must be in the future.")

        await self._delete_scheduled_task(reminder.get("task_name"))
        reminder["message"] = message
        reminder["trigger_time"] = trigger_time.isoformat()
        reminder["updated_at"] = datetime.now().isoformat()
        reminder.pop("task_name", None)

        delay_seconds = (trigger_time - datetime.now()).total_seconds()
        if delay_seconds <= 3600:
            task = asyncio.create_task(
                self._timer_reminder(delay_seconds, message, self._reminders.index(reminder))
            )
            self._active_timers.append(task)
        else:
            task_name = await self._schedule_task(message, trigger_time)
            if task_name:
                reminder["task_name"] = task_name

        self._save_reminders()
        return SkillResult(success=True, data="Reminder updated.")

    def _find_reminder(self, reminder_id: str) -> dict | None:
        for reminder in self._reminders:
            if reminder.get("id") == reminder_id:
                return reminder
        return None

    async def _delete_scheduled_task(self, task_name: str | None):
        if not task_name:
            return
        try:
            proc = await asyncio.create_subprocess_exec(
                "schtasks", "/delete", "/tn", task_name, "/f",
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await proc.wait()
        except Exception:
            pass

    async def cleanup(self):
        """Cancel all active timers."""
        for task in self._active_timers:
            task.cancel()
        self._active_timers.clear()
        log.info("Reminder timers cancelled.")
