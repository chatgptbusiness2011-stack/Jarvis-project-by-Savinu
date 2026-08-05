"""
JARVIS — Automated Tasks engine (cron).

Runs saved tasks on a schedule. A task is a natural-language prompt plus a
cadence; JARVIS executes it with the full skill set and delivers the result
to the HUD (or a connector), writing any files into the task's working
folder if one was chosen.

Two creation paths, both landing in the same store:
  • MANUAL    — the HUD dialog fills every field itself.
  • AUTOMATIC — the user describes what they want; `create_from_prompt()`
                sends a dedicated classification prompt to the brain, which
                returns the whole task definition as JSON.
"""

import asyncio
import json
import os
import re
import uuid
from datetime import datetime, timedelta

from utils.logger import get_logger
from utils.paths import get_data_dir, get_project_root

log = get_logger(__name__)

FREQUENCIES = ("manual", "hourly", "daily", "weekdays", "weekly", "monthly", "interval")
CONNECTORS = ("HUD", "Gmail", "WhatsApp", "Discord", "Telegram")
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")

# A run missed while JARVIS was closed is executed on startup only if it was
# due within this window — older ones roll forward to the next occurrence so a
# machine that was off for a week doesn't fire a burst of stale tasks.
CATCH_UP_GRACE = timedelta(hours=12)

# Folders under the project root that are never offered as a working folder.
_FOLDER_BLACKLIST = {
    "core", "skills", "ui", "utils", "integrations", "data", "logs", "dist",
    "build", "scratch", "node_modules", "remotion", "remotion-project",
    "hyperframes-project", "web_dashboard", "jarvis-chrome-extension",
    "test_scripts_archive", "users", "Lib", "Scripts", "_reminders",
    "imporvments", "docs",
}


class CronManager:
    """Stores, schedules and executes JARVIS automated tasks."""

    def __init__(self, orchestrator):
        self.orchestrator = orchestrator
        self.file_path = os.path.join(get_data_dir(), "cron_jobs.json")
        self._legacy_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "data", "cron_jobs.json")
        self.jobs = self.load_jobs()
        self.is_running = False
        self._running_ids: set[str] = set()
        # The brain (history + active model) is shared with the user's chat, so
        # only one background task may drive it at a time.
        self._exec_lock = asyncio.Lock()
        self._booted = False

    # ─────────────────────────────────────────────
    # Persistence
    # ─────────────────────────────────────────────
    def load_jobs(self):
        path = self.file_path
        if not os.path.exists(path) and os.path.exists(self._legacy_path):
            path = self._legacy_path
        try:
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                if isinstance(raw, list):
                    return [self._normalise(j) for j in raw if isinstance(j, dict)]
        except Exception as e:
            log.error(f"Failed to load automated tasks: {e}")
        return []

    def save_jobs(self):
        try:
            os.makedirs(os.path.dirname(self.file_path), exist_ok=True)
            with open(self.file_path, "w", encoding="utf-8") as f:
                json.dump(self.jobs, f, indent=4)
        except Exception as e:
            log.error(f"Failed to save automated tasks: {e}")

    def _normalise(self, raw: dict) -> dict:
        """Fill in defaults and migrate the old {connector, time_phrase,
        job_description} shape to the full task schema."""
        job = dict(raw)
        job.setdefault("id", str(uuid.uuid4()))

        # ── legacy migration ──
        if "prompt" not in job and "job_description" in job:
            job["prompt"] = job.get("job_description") or ""
            phrase = str(job.pop("time_phrase", "")).lower()
            job["frequency"] = (
                "hourly" if "hour" in phrase else
                "weekly" if "week" in phrase else
                "monthly" if "month" in phrase else
                "daily" if "day" in phrase else "hourly")
            job.setdefault("name", (job["prompt"] or "task")[:40].strip() or "task")
        job.pop("job_description", None)

        job.setdefault("name", "untitled-task")
        job.setdefault("description", "")
        job.setdefault("prompt", "")
        freq = str(job.get("frequency", "daily")).lower()
        job["frequency"] = freq if freq in FREQUENCIES else "daily"
        job["at"] = self._clean_hhmm(job.get("at"))
        job.setdefault("weekday", 0)
        job.setdefault("day_of_month", 1)
        job.setdefault("interval_minutes", 60)
        job.setdefault("folder", "")
        job.setdefault("model", "")
        conn = str(job.get("connector") or "HUD")
        job["connector"] = next((c for c in CONNECTORS if c.lower() == conn.lower()), "HUD")
        job.setdefault("notify_target", "")
        job.setdefault("source", "manual")
        job["paused"] = bool(job.get("paused", False))
        job.setdefault("created_at", datetime.now().isoformat())
        job.setdefault("last_run", None)
        job.setdefault("last_status", "never")
        job.setdefault("last_result", "")
        job.setdefault("run_count", 0)
        history = job.get("history")
        job["history"] = history[-10:] if isinstance(history, list) else []

        if job["frequency"] == "manual":
            job["next_run"] = None
        elif not job.get("next_run"):
            job["next_run"] = self._compute_next_run(job).isoformat()
        return job

    # ─────────────────────────────────────────────
    # Schedule maths
    # ─────────────────────────────────────────────
    @staticmethod
    def _clean_hhmm(value) -> str:
        m = re.match(r"^\s*(\d{1,2})\s*[:.]\s*(\d{2})", str(value or ""))
        if not m:
            return "09:00"
        h, mi = int(m.group(1)) % 24, int(m.group(2)) % 60
        return f"{h:02d}:{mi:02d}"

    @staticmethod
    def _month_day(year: int, month: int, day: int, hh: int, mm: int) -> datetime:
        """Day-of-month clamped to the length of that month (31st → 28/30th)."""
        nxt_month = datetime(year + (month == 12), 1 if month == 12 else month + 1, 1)
        last_day = (nxt_month - timedelta(days=1)).day
        return datetime(year, month, max(1, min(day, last_day)), hh, mm)

    def _compute_next_run(self, job: dict, after: datetime | None = None):
        """Next firing time strictly after `after` (default: now).
        Returns None for manual tasks, which only run on demand."""
        now = after or datetime.now()
        freq = job.get("frequency", "daily")

        if freq == "manual":
            return None

        if freq == "interval":
            mins = max(1, int(job.get("interval_minutes") or 60))
            return now + timedelta(minutes=mins)

        hh, mm = (int(x) for x in self._clean_hhmm(job.get("at")).split(":"))

        if freq == "hourly":
            nxt = now.replace(minute=mm, second=0, microsecond=0)
            return nxt if nxt > now else nxt + timedelta(hours=1)

        base = now.replace(hour=hh, minute=mm, second=0, microsecond=0)

        if freq == "daily":
            return base if base > now else base + timedelta(days=1)

        if freq == "weekdays":
            cand = base if base > now else base + timedelta(days=1)
            while cand.weekday() >= 5:       # 5 = Sat, 6 = Sun
                cand += timedelta(days=1)
            return cand

        if freq == "weekly":
            target = int(job.get("weekday") or 0) % 7
            cand = base + timedelta(days=(target - base.weekday()) % 7)
            return cand if cand > now else cand + timedelta(days=7)

        if freq == "monthly":
            dom = int(job.get("day_of_month") or 1)
            cand = self._month_day(now.year, now.month, dom, hh, mm)
            if cand <= now:
                y, m = (now.year + 1, 1) if now.month == 12 else (now.year, now.month + 1)
                cand = self._month_day(y, m, dom, hh, mm)
            return cand

        return now + timedelta(days=1)

    def _reschedule(self, job: dict):
        nxt = self._compute_next_run(job)
        job["next_run"] = nxt.isoformat() if nxt else None

    @staticmethod
    def cadence_text(job: dict) -> str:
        f = job.get("frequency", "daily")
        at = job.get("at", "09:00")
        if f == "manual":
            return "Manual — runs only when you say so"
        if f == "hourly":
            return f"Hourly at :{at.split(':')[1]}"
        if f == "daily":
            return f"Every day at {at}"
        if f == "weekdays":
            return f"Weekdays (Mon–Fri) at {at}"
        if f == "weekly":
            return f"Every {WEEKDAYS[int(job.get('weekday') or 0) % 7].capitalize()} at {at}"
        if f == "monthly":
            return f"Day {job.get('day_of_month', 1)} of each month at {at}"
        if f == "interval":
            return f"Every {job.get('interval_minutes', 60)} minutes"
        return f

    # ─────────────────────────────────────────────
    # CRUD
    # ─────────────────────────────────────────────
    def create_job(self, **fields) -> dict:
        """Create a task from explicit fields (the manual HUD dialog)."""
        job = self._normalise({
            "id": str(uuid.uuid4()),
            "created_at": datetime.now().isoformat(),
            **{k: v for k, v in fields.items() if v is not None},
        })
        if not job["prompt"].strip():
            raise ValueError("A task needs a prompt describing what JARVIS should do.")
        self.jobs.append(job)
        self.save_jobs()
        log.info(f"Automated task created: {job['name']} ({self.cadence_text(job)})")
        return job

    def update_job(self, job_id: str, **fields) -> dict | None:
        job = self.get_job(job_id)
        if not job:
            return None
        schedule_keys = {"frequency", "at", "weekday", "day_of_month", "interval_minutes"}
        touched_schedule = any(k in fields and fields[k] is not None for k in schedule_keys)
        for k, v in fields.items():
            if v is not None:
                job[k] = v
        if touched_schedule:
            job.pop("next_run", None)
        merged = self._normalise(job)
        idx = next(i for i, j in enumerate(self.jobs) if j["id"] == job_id)
        self.jobs[idx] = merged
        self.save_jobs()
        return merged

    def get_job(self, job_id: str) -> dict | None:
        return next((j for j in self.jobs if j["id"] == job_id), None)

    def delete_job(self, job_id: str) -> bool:
        before = len(self.jobs)
        self.jobs = [j for j in self.jobs if j["id"] != job_id]
        self.save_jobs()
        return len(self.jobs) < before

    def toggle_pause(self, job_id: str) -> dict | None:
        job = self.get_job(job_id)
        if not job:
            return None
        job["paused"] = not job.get("paused", False)
        if not job["paused"]:
            # Resuming: don't fire instantly for a slot that passed while paused.
            self._reschedule(job)
        self.save_jobs()
        return job

    # Backwards-compatible entry point used by the old tkinter Cron HUD.
    def add_job(self, connector, time_phrase, job_description):
        phrase = str(time_phrase).lower()
        freq = ("hourly" if "hour" in phrase else
                "weekly" if "week" in phrase else
                "monthly" if "month" in phrase else
                "daily" if "day" in phrase else "interval")
        return self.create_job(
            name=(job_description or "task")[:40].strip() or "task",
            description=job_description,
            prompt=job_description,
            frequency=freq,
            interval_minutes=5 if freq == "interval" else 60,
            connector=connector,
        )

    def public_view(self, job: dict) -> dict:
        """Job + derived display fields for the HUD."""
        data = dict(job)
        data["cadence"] = self.cadence_text(job)
        data["running"] = job["id"] in self._running_ids
        data["folder_path"] = self.folder_path(job.get("folder", "")) or ""
        return data

    def list_public(self) -> list[dict]:
        return [self.public_view(j) for j in self.jobs]

    # ─────────────────────────────────────────────
    # Working folders
    # ─────────────────────────────────────────────
    @staticmethod
    def available_folders() -> list[str]:
        """Top-level project folders a task's output can be filed into."""
        root = get_project_root()
        try:
            names = sorted(
                n for n in os.listdir(root)
                if os.path.isdir(os.path.join(root, n))
                and not n.startswith((".", "_"))
                and n not in _FOLDER_BLACKLIST
            )
        except Exception:
            names = []
        return names

    @staticmethod
    def folder_path(folder: str) -> str | None:
        """Absolute path for a chosen folder, sandboxed to the project root."""
        if not folder:
            return None
        root = os.path.abspath(get_project_root())
        path = os.path.abspath(os.path.join(root, folder))
        if os.path.commonpath([root, path]) != root:
            log.warning(f"Task folder '{folder}' escapes the project root — ignoring.")
            return None
        return path

    # ─────────────────────────────────────────────
    # Automatic creation (JARVIS builds the task itself)
    # ─────────────────────────────────────────────
    _CLASSIFY_PROMPT = """You are JARVIS's task scheduler. Turn the user's request into ONE scheduled automation.

USER REQUEST:
\"\"\"{request}\"\"\"

CONTEXT:
- Current date and time: {now} ({weekday})
- Folders the output can be filed into: {folders}
- Delivery connectors available: HUD (show it in the JARVIS interface, the default), Gmail, WhatsApp, Discord, Telegram

Reply with ONE JSON object and NOTHING else — no prose, no markdown fence:
{{
  "name": "short-kebab-case-id",
  "description": "one line, what this automation is for",
  "prompt": "the full instruction JARVIS executes on every run. Self-contained: it runs with no chat history, so restate everything needed.",
  "frequency": "manual|hourly|daily|weekdays|weekly|monthly|interval",
  "at": "HH:MM in 24h — the time of day it runs (ignored for hourly/interval/manual)",
  "weekday": 0,
  "day_of_month": 1,
  "interval_minutes": 60,
  "folder": "one of the folders above, or \\"\\" if the task produces no files",
  "connector": "HUD|Gmail|WhatsApp|Discord|Telegram",
  "notify_target": "email address or chat id if the connector needs one, else \\"\\"",
  "reasoning": "one sentence on why you picked this cadence"
}}

RULES:
- weekday: 0=Monday … 6=Sunday. Only meaningful for "weekly".
- If the user names no time, pick a sensible one (morning briefings 08:00, end-of-day summaries 18:00).
- "every morning/day" -> daily. "every workday/weekday" -> weekdays. "every N minutes/hours" -> interval.
- Use "manual" ONLY if the user explicitly wants to trigger it by hand.
- Choose a folder only when the task actually writes files (reports, images, videos, spreadsheets).
- Default connector is HUD unless the user asks to be emailed or messaged."""

    async def create_from_prompt(self, request: str) -> dict:
        """AUTOMATIC mode: classify a free-text request into a full task."""
        request = (request or "").strip()
        if not request:
            return {"success": False, "error": "Describe what you want automated."}

        now = datetime.now()
        prompt = self._CLASSIFY_PROMPT.format(
            request=request,
            now=now.strftime("%Y-%m-%d %H:%M"),
            weekday=now.strftime("%A"),
            folders=", ".join(self.available_folders()) or "(none)",
        )

        spec, reasoning = {}, ""
        try:
            raw = await self.orchestrator.brain.architect_reason(prompt)
            spec = self._extract_json(raw)
            reasoning = str(spec.pop("reasoning", "")) if spec else ""
        except Exception as e:
            log.error(f"Task classification failed: {e}")

        if not spec:
            log.warning("Classifier returned no usable JSON — falling back to heuristics.")
            spec = self._heuristic_spec(request)
            reasoning = "Scheduled from the phrasing of your request."

        spec = self._sanitise_spec(spec, request)
        try:
            job = self.create_job(source="jarvis", **spec)
        except ValueError as e:
            return {"success": False, "error": str(e)}
        return {"success": True, "job": self.public_view(job), "reasoning": reasoning}

    @staticmethod
    def _extract_json(text: str) -> dict:
        """Pull the first JSON object out of a model reply (fences tolerated)."""
        if not text:
            return {}
        cleaned = re.sub(r"^\s*```(?:json)?|```\s*$", "", text.strip(),
                         flags=re.MULTILINE).strip()
        try:
            data = json.loads(cleaned)
            return data if isinstance(data, dict) else {}
        except Exception:
            pass
        depth, start = 0, -1
        for i, ch in enumerate(cleaned):
            if ch == "{":
                if depth == 0:
                    start = i
                depth += 1
            elif ch == "}" and depth:
                depth -= 1
                if depth == 0 and start >= 0:
                    try:
                        data = json.loads(cleaned[start:i + 1])
                        if isinstance(data, dict):
                            return data
                    except Exception:
                        start = -1
        return {}

    def _heuristic_spec(self, request: str) -> dict:
        """Regex fallback so AUTOMATIC still works when the model is unusable."""
        text = request.lower()
        spec = {"prompt": request, "description": request[:120], "frequency": "daily"}

        m = re.search(r"every\s+(\d+)\s*(minute|min|hour)", text)
        if m:
            n = int(m.group(1))
            spec["frequency"] = "interval"
            spec["interval_minutes"] = n * 60 if m.group(2) == "hour" else n
        elif "weekday" in text or "workday" in text or "monday to friday" in text:
            spec["frequency"] = "weekdays"
        elif "every hour" in text or "hourly" in text:
            spec["frequency"] = "hourly"
        elif "every month" in text or "monthly" in text:
            spec["frequency"] = "monthly"
        elif "every week" in text or "weekly" in text or any(d in text for d in WEEKDAYS):
            spec["frequency"] = "weekly"
            spec["weekday"] = next((i for i, d in enumerate(WEEKDAYS) if d in text), 0)

        t = re.search(r"(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)", text)
        if t:
            hour = int(t.group(1)) % 12 + (12 if t.group(3) == "pm" else 0)
            spec["at"] = f"{hour:02d}:{int(t.group(2) or 0):02d}"
        else:
            t = re.search(r"at\s+(\d{1,2}):(\d{2})", text)
            if t:
                spec["at"] = f"{int(t.group(1)) % 24:02d}:{int(t.group(2)) % 60:02d}"
            elif "morning" in text:
                spec["at"] = "08:00"
            elif "evening" in text or "end of day" in text:
                spec["at"] = "18:00"
            elif "night" in text:
                spec["at"] = "21:00"

        words = re.findall(r"[a-z0-9]+", text)[:4]
        spec["name"] = "-".join(words) or "automated-task"
        for conn in ("gmail", "whatsapp", "discord", "telegram"):
            if conn in text or (conn == "gmail" and "email" in text):
                spec["connector"] = conn.capitalize() if conn != "gmail" else "Gmail"
                break
        return spec

    def _sanitise_spec(self, spec: dict, request: str) -> dict:
        """Clamp whatever the classifier produced into valid field values."""
        folders = {f.lower(): f for f in self.available_folders()}
        folder = str(spec.get("folder") or "").strip().strip("/\\")
        out = {
            "name": (str(spec.get("name") or "").strip() or "automated-task")[:60],
            "description": str(spec.get("description") or request)[:240],
            "prompt": str(spec.get("prompt") or request).strip() or request,
            "frequency": str(spec.get("frequency") or "daily").lower(),
            "at": self._clean_hhmm(spec.get("at")),
            "folder": folders.get(folder.lower(), ""),
            "connector": str(spec.get("connector") or "HUD"),
            "notify_target": str(spec.get("notify_target") or "").strip(),
        }
        if out["frequency"] not in FREQUENCIES:
            out["frequency"] = "daily"
        try:
            out["weekday"] = max(0, min(6, int(spec.get("weekday", 0))))
        except Exception:
            out["weekday"] = 0
        try:
            out["day_of_month"] = max(1, min(31, int(spec.get("day_of_month", 1))))
        except Exception:
            out["day_of_month"] = 1
        try:
            out["interval_minutes"] = max(5, min(10080, int(spec.get("interval_minutes", 60))))
        except Exception:
            out["interval_minutes"] = 60
        return out

    # ─────────────────────────────────────────────
    # Execution
    # ─────────────────────────────────────────────
    def _build_query(self, job: dict) -> str:
        parts = [
            "AUTOMATED TASK RUN — you are executing a scheduled task with no user "
            "watching. Do not ask questions and do not wait for approval; complete "
            "the work and report the outcome.",
            f"Task name: {job['name']}",
        ]
        if job.get("description"):
            parts.append(f"Purpose: {job['description']}")
        parts.append(f"Cadence: {self.cadence_text(job)}")
        parts.append(f"Run started: {datetime.now().strftime('%Y-%m-%d %H:%M')}")

        folder = self.folder_path(job.get("folder", ""))
        if folder:
            try:
                os.makedirs(folder, exist_ok=True)
            except Exception as e:
                log.warning(f"Could not create task folder {folder}: {e}")
            parts.append(
                f"Working folder: {folder}\n"
                "Every file this task produces must be saved inside that folder.")
        parts.append(f"\nINSTRUCTION:\n{job['prompt']}")
        return "\n".join(parts)

    async def run_job(self, job_id: str, manual: bool = False) -> dict:
        """Execute one task now. Returns {success, output}."""
        job = self.get_job(job_id)
        if not job:
            return {"success": False, "output": "Task not found."}
        if job_id in self._running_ids:
            return {"success": False, "output": "That task is already running."}
        return await self._execute_job(job, manual=manual)

    # Kept for the old tkinter HUD.
    async def test_run(self, job_id):
        return await self.run_job(job_id, manual=True)

    async def _execute_job(self, job: dict, manual: bool = False) -> dict:
        job_id = job["id"]
        self._running_ids.add(job_id)
        job["last_status"] = "running"
        await self._broadcast({"type": "automation_update", "job_id": job_id, "status": "running",
                               "name": job["name"]})

        started = datetime.now()
        success, output = False, ""
        try:
            async with self._exec_lock:
                brain = self.orchestrator.brain
                # The brain's history and active model belong to the user's
                # chat — borrow them, then hand them back untouched.
                saved_history = list(getattr(brain, "conversation_history", []))
                saved_model = getattr(brain, "model", None)
                try:
                    if job.get("model") and job["model"] != saved_model:
                        brain.set_model(job["model"])
                    output = await self.orchestrator._process_message(
                        self._build_query(job), is_screen_share=False)
                    output = (output or "").strip() or "Task ran but produced no output."
                    success = True
                finally:
                    try:
                        brain.conversation_history = saved_history
                        if saved_model and getattr(brain, "model", None) != saved_model:
                            brain.set_model(saved_model)
                    except Exception as e:
                        log.warning(f"Could not restore brain state after task run: {e}")

            await self._deliver(job, output)
        except Exception as e:
            success, output = False, f"Task failed: {e}"
            log.error(f"Automated task '{job.get('name')}' failed: {e}")
        finally:
            self._running_ids.discard(job_id)

        # The task may have been edited mid-run (which swaps the dict) — write
        # the outcome onto whatever is in the store now.
        job = self.get_job(job_id) or job
        job["last_run"] = started.isoformat()
        job["last_status"] = "ok" if success else "error"
        job["last_result"] = output[:4000]
        job["run_count"] = int(job.get("run_count", 0)) + 1
        job.setdefault("history", []).append({
            "at": started.isoformat(),
            "status": job["last_status"],
            "trigger": "manual" if manual else "schedule",
            "output": output[:1500],
        })
        job["history"] = job["history"][-10:]
        self.save_jobs()

        await self._broadcast({
            "type": "automation_update", "job_id": job_id, "name": job["name"],
            "status": job["last_status"], "output": output[:1500],
        })
        return {"success": success, "output": output}

    async def _deliver(self, job: dict, output: str):
        """Route the result to the task's connector. HUD is the default and
        always works — connectors are best-effort on top."""
        connector = str(job.get("connector") or "HUD").lower()
        header = f"⏱ AUTOMATED TASK · {job['name']}"

        if connector == "hud":
            await self._broadcast({"type": "jarvis", "content": f"{header}\n\n{output}"})
            return

        try:
            if connector == "gmail":
                target = job.get("notify_target") or "my own email address"
                await self.orchestrator._process_message(
                    f"Send an email via Gmail to {target}. "
                    f"Subject: {header}. Body:\n{output}", is_screen_share=False)
            elif connector == "whatsapp" and getattr(self.orchestrator, "whatsapp", None):
                await self.orchestrator.whatsapp.send_message(
                    job.get("notify_target") or "me", f"🤖 {header}\n\n{output}")
            elif connector == "discord" and getattr(self.orchestrator, "discord", None):
                await self.orchestrator.discord.send_message(f"🤖 **{header}**\n\n{output}")
            elif connector == "telegram" and getattr(self.orchestrator, "telegram", None):
                await self.orchestrator.telegram.send_message(f"🤖 *{header}*\n\n{output}")
            else:
                log.warning(f"Connector '{connector}' unavailable — delivering to the HUD instead.")
                await self._broadcast({"type": "jarvis", "content": f"{header}\n\n{output}"})
        except Exception as e:
            log.error(f"Delivery via {connector} failed: {e}")
            await self._broadcast({
                "type": "jarvis",
                "content": f"{header}\n\n(Delivery via {job.get('connector')} failed: {e})\n\n{output}",
            })

    @staticmethod
    async def _broadcast(payload: dict):
        try:
            from core.web_server import broadcast_chat
            await broadcast_chat(payload)
        except Exception:
            pass

    # ─────────────────────────────────────────────
    # Scheduler loop
    # ─────────────────────────────────────────────
    async def start(self):
        if self.is_running:
            return
        self.is_running = True
        asyncio.create_task(self._loop())
        log.info(f"Automated task scheduler online — {len(self.jobs)} task(s) loaded.")

    def stop(self):
        self.is_running = False

    def _catch_up_pass(self):
        """First tick after launch: decide what to do with runs that were due
        while JARVIS was closed."""
        now = datetime.now()
        changed = False
        for job in self.jobs:
            if job.get("frequency") == "manual" or not job.get("next_run"):
                continue
            try:
                due = datetime.fromisoformat(job["next_run"])
            except Exception:
                self._reschedule(job)
                changed = True
                continue
            if due < now - CATCH_UP_GRACE:
                log.info(f"Task '{job['name']}' missed its slot by more than "
                         f"{CATCH_UP_GRACE} — rolling forward.")
                self._reschedule(job)
                changed = True
        if changed:
            self.save_jobs()

    async def _loop(self):
        while self.is_running:
            try:
                if not self._booted:
                    self._booted = True
                    self._catch_up_pass()

                now = datetime.now()
                for job in list(self.jobs):
                    try:
                        if job.get("paused") or job.get("frequency") == "manual":
                            continue
                        if job["id"] in self._running_ids or not job.get("next_run"):
                            continue
                        due = datetime.fromisoformat(job["next_run"])
                        if now < due:
                            continue
                        log.info(f"Automated task triggered: {job['name']}")
                        # Reschedule before running so a long task can't
                        # re-trigger itself on the next tick.
                        self._reschedule(job)
                        self.save_jobs()
                        asyncio.create_task(self._execute_job(job))
                    except Exception as e:
                        log.error(f"Task '{job.get('name', job.get('id'))}' "
                                  f"could not be scheduled: {e}")
                        self._reschedule(job)
                        self.save_jobs()
            except Exception as e:
                log.error(f"Task scheduler loop error: {e}")

            await asyncio.sleep(30)
