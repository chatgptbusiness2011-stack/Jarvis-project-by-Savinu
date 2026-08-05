import tkinter as tk
import customtkinter as ctk
from async_tkinter_loop import async_handler

BG_COLOR = "#0F172A"
ACCENT_COLOR = "#00D1FF"
SECONDARY_BG = "#1E293B"
PANEL_BG = "#334155"
TEXT_COLOR = "#F8FAFC"
MUTED_TEXT = "#CBD5E1"

class CronJobsHUD(ctk.CTkToplevel):
    """
    Popup window for managing automated Cron Jobs.
    """
    def __init__(self, parent, orchestrator):
        super().__init__(parent)
        self.parent = parent
        self.orchestrator = orchestrator
        self.cron_manager = orchestrator.cron_manager

        self.title("CRON JOBS MANAGER")
        self.geometry("600x700")
        self.configure(fg_color=BG_COLOR)
        self.attributes("-topmost", True)
        self.resizable(False, False)

        # Header
        self.header = ctk.CTkLabel(
            self, text="⏱️ AUTOMATED TASKS", 
            font=ctk.CTkFont(size=20, weight="bold"), 
            text_color=ACCENT_COLOR
        )
        self.header.pack(pady=(20, 10))

        # Add New Job Section
        self.add_frame = ctk.CTkFrame(self, fg_color=PANEL_BG, corner_radius=10)
        self.add_frame.pack(fill="x", padx=20, pady=10)

        ctk.CTkLabel(self.add_frame, text="Create New Task", font=ctk.CTkFont(size=14, weight="bold"), text_color=TEXT_COLOR).pack(pady=(10, 5))

        # Connector selection
        conn_frame = ctk.CTkFrame(self.add_frame, fg_color="transparent")
        conn_frame.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(conn_frame, text="Connector:", font=ctk.CTkFont(size=12), width=100, anchor="w").pack(side="left")
        self.connector_var = ctk.StringVar(value="Gmail")
        self.connector_dropdown = ctk.CTkOptionMenu(
            conn_frame, values=["Gmail", "WhatsApp", "Discord", "Telegram"],
            variable=self.connector_var, width=200, fg_color=SECONDARY_BG, button_color=SECONDARY_BG
        )
        self.connector_dropdown.pack(side="left", padx=10)

        # Time phrase selection
        time_frame = ctk.CTkFrame(self.add_frame, fg_color="transparent")
        time_frame.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(time_frame, text="Time Phrase:", font=ctk.CTkFont(size=12), width=100, anchor="w").pack(side="left")
        self.time_var = ctk.StringVar(value="Every one hour")
        self.time_dropdown = ctk.CTkOptionMenu(
            time_frame, values=["Every one hour", "Every day", "Every week", "Every month", "Custom (5 mins)"],
            variable=self.time_var, width=200, fg_color=SECONDARY_BG, button_color=SECONDARY_BG
        )
        self.time_dropdown.pack(side="left", padx=10)

        # Job Description
        job_frame = ctk.CTkFrame(self.add_frame, fg_color="transparent")
        job_frame.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(job_frame, text="Task:", font=ctk.CTkFont(size=12), width=100, anchor="nw").pack(side="left", pady=5)
        self.job_desc_input = ctk.CTkTextbox(job_frame, height=60, fg_color=SECONDARY_BG)
        self.job_desc_input.pack(side="left", fill="x", expand=True, padx=10, pady=5)

        # Add Button
        self.add_btn = ctk.CTkButton(
            self.add_frame, text="➕ ADD JOB", fg_color="#10B981", hover_color="#059669",
            font=ctk.CTkFont(weight="bold"), command=self._add_job
        )
        self.add_btn.pack(pady=15)

        # Existing Jobs Section
        ctk.CTkLabel(self, text="Active Tasks", font=ctk.CTkFont(size=16, weight="bold"), text_color=ACCENT_COLOR).pack(pady=(15, 5))
        
        self.jobs_container = ctk.CTkScrollableFrame(
            self, fg_color="transparent", 
            scrollbar_button_color=ACCENT_COLOR,
            scrollbar_button_hover_color="#00A3C9"
        )
        self.jobs_container.pack(fill="both", expand=True, padx=20, pady=(0, 20))

        self.refresh_jobs()

    def _add_job(self):
        connector = self.connector_var.get()
        time_phrase = self.time_var.get()
        job_desc = self.job_desc_input.get("1.0", "end").strip()
        
        if not job_desc:
            return

        self.cron_manager.add_job(connector, time_phrase, job_desc)
        self.job_desc_input.delete("1.0", "end")
        self.refresh_jobs()
        if self.parent:
            self.parent.on_jarvis_response(f"New automated task added. It will be delivered via {connector}.")

    def refresh_jobs(self):
        # Clear existing
        for widget in self.jobs_container.winfo_children():
            widget.destroy()

        jobs = self.cron_manager.jobs
        if not jobs:
            ctk.CTkLabel(self.jobs_container, text="No active cron jobs.", text_color=MUTED_TEXT).pack(pady=20)
            return

        for job in jobs:
            self._create_job_row(job)

    def _create_job_row(self, job):
        row = ctk.CTkFrame(self.jobs_container, fg_color=PANEL_BG, corner_radius=8)
        row.pack(fill="x", pady=5)
        
        info_frame = ctk.CTkFrame(row, fg_color="transparent")
        info_frame.pack(side="left", fill="x", expand=True, padx=10, pady=10)

        status_icon = "⏸️ " if job.get("paused") else "▶️ "
        cadence = self.cron_manager.cadence_text(job)
        title = f"{status_icon} {job.get('connector', 'HUD')} - {cadence}"
        ctk.CTkLabel(info_frame, text=title, font=ctk.CTkFont(size=12, weight="bold"), text_color=ACCENT_COLOR, anchor="w").pack(fill="x")

        body = job.get("prompt") or job.get("description") or job.get("name", "")
        ctk.CTkLabel(info_frame, text=body, font=ctk.CTkFont(size=11), text_color=TEXT_COLOR, anchor="w", justify="left").pack(fill="x", pady=2)

        # Next run time
        try:
            import datetime
            dt = datetime.datetime.fromisoformat(job["next_run"])
            next_run_str = dt.strftime("%Y-%m-%d %H:%M")
        except Exception:
            next_run_str = "On demand" if job.get("frequency") == "manual" else "Unknown"
        ctk.CTkLabel(info_frame, text=f"Next Run: {next_run_str}", font=ctk.CTkFont(size=10), text_color=MUTED_TEXT, anchor="w").pack(fill="x")

        # Action Buttons
        btn_frame = ctk.CTkFrame(row, fg_color="transparent")
        btn_frame.pack(side="right", padx=10, pady=10)

        # Test Run Button
        ctk.CTkButton(
            btn_frame, text="TEST", width=50, height=24, fg_color="#3B82F6", hover_color="#2563EB",
            font=ctk.CTkFont(size=10, weight="bold"),
            command=lambda j=job['id']: self._test_job(j)
        ).pack(side="left", padx=2)

        # Pause/Resume Button
        pause_text = "RESUME" if job.get("paused") else "PAUSE"
        pause_color = "#10B981" if job.get("paused") else "#F59E0B"
        pause_hover = "#059669" if job.get("paused") else "#D97706"
        ctk.CTkButton(
            btn_frame, text=pause_text, width=50, height=24, fg_color=pause_color, hover_color=pause_hover,
            font=ctk.CTkFont(size=10, weight="bold"),
            command=lambda j=job['id']: self._toggle_job(j)
        ).pack(side="left", padx=2)

        # Delete Button
        ctk.CTkButton(
            btn_frame, text="DELETE", width=50, height=24, fg_color="#EF4444", hover_color="#DC2626",
            font=ctk.CTkFont(size=10, weight="bold"),
            command=lambda j=job['id']: self._delete_job(j)
        ).pack(side="left", padx=2)

    @async_handler
    async def _test_job(self, job_id):
        if self.parent:
            self.parent.on_jarvis_response("Initiating test run for cron job...")
        await self.cron_manager.test_run(job_id)
        if self.parent:
            self.parent.on_jarvis_response("Test run completed.")

    def _toggle_job(self, job_id):
        self.cron_manager.toggle_pause(job_id)
        self.refresh_jobs()

    def _delete_job(self, job_id):
        self.cron_manager.delete_job(job_id)
        self.refresh_jobs()
