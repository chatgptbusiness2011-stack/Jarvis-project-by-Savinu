import customtkinter as ctk
from async_tkinter_loop import async_handler
from datetime import datetime

BG_COLOR = "#0F172A"
ACCENT_COLOR = "#22D3EE"
PANEL_BG = "#1E293B"
SECONDARY_BG = "#111827"
TEXT_COLOR = "#F8FAFC"
MUTED_TEXT = "#94A3B8"
ERROR_COLOR = "#EF4444"
SUCCESS_COLOR = "#10B981"


class RemindersHUD(ctk.CTkToplevel):
    """Account-specific reminders manager."""

    def __init__(self, parent, orchestrator):
        super().__init__(parent)
        self.parent = parent
        self.orchestrator = orchestrator
        self.reminder_skill = orchestrator.skills.get("set_reminder")
        self.selected_id = None

        self.title("JARVIS REMINDERS")
        self.geometry("760x720")
        self.configure(fg_color=BG_COLOR)
        self.attributes("-topmost", True)
        self.resizable(False, False)

        self._build_layout()
        self.refresh_reminders()

    def _build_layout(self):
        ctk.CTkLabel(
            self,
            text="REMINDERS",
            font=ctk.CTkFont(size=22, weight="bold", family="Consolas"),
            text_color=ACCENT_COLOR,
        ).pack(pady=(18, 8))

        editor = ctk.CTkFrame(self, fg_color=PANEL_BG, corner_radius=6)
        editor.pack(fill="x", padx=18, pady=8)

        ctk.CTkLabel(editor, text="Reminder", text_color=TEXT_COLOR, anchor="w").pack(fill="x", padx=14, pady=(12, 2))
        self.message_entry = ctk.CTkEntry(editor, fg_color=SECONDARY_BG, height=36)
        self.message_entry.pack(fill="x", padx=14, pady=(0, 8))

        ctk.CTkLabel(editor, text="Time", text_color=TEXT_COLOR, anchor="w").pack(fill="x", padx=14, pady=(2, 2))
        self.time_entry = ctk.CTkEntry(
            editor,
            fg_color=SECONDARY_BG,
            height=36,
            placeholder_text="in 30 minutes, tomorrow at 9 AM, 2026-05-14T15:00:00",
        )
        self.time_entry.pack(fill="x", padx=14, pady=(0, 10))

        actions = ctk.CTkFrame(editor, fg_color="transparent")
        actions.pack(fill="x", padx=14, pady=(0, 14))

        ctk.CTkButton(actions, text="ADD", width=90, fg_color=SUCCESS_COLOR, command=self._add_reminder).pack(side="left", padx=(0, 8))
        ctk.CTkButton(actions, text="SAVE EDIT", width=110, fg_color=ACCENT_COLOR, text_color="black", command=self._edit_reminder).pack(side="left", padx=8)
        ctk.CTkButton(actions, text="REMOVE", width=100, fg_color=ERROR_COLOR, command=self._remove_reminder).pack(side="left", padx=8)
        ctk.CTkButton(actions, text="CLEAR", width=90, fg_color="#334155", command=self._clear_editor).pack(side="left", padx=8)

        search_frame = ctk.CTkFrame(self, fg_color="transparent")
        search_frame.pack(fill="x", padx=18, pady=(8, 4))
        self.search_entry = ctk.CTkEntry(search_frame, fg_color=SECONDARY_BG, height=34, placeholder_text="Search reminders")
        self.search_entry.pack(side="left", fill="x", expand=True)
        self.search_entry.bind("<KeyRelease>", lambda _e: self.refresh_reminders())
        ctk.CTkButton(search_frame, text="REFRESH", width=90, fg_color="#334155", command=self.refresh_reminders).pack(side="right", padx=(10, 0))

        self.status_label = ctk.CTkLabel(self, text="", text_color=MUTED_TEXT, font=ctk.CTkFont(size=11))
        self.status_label.pack(fill="x", padx=18)

        self.list_frame = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.list_frame.pack(fill="both", expand=True, padx=18, pady=(8, 18))

    def refresh_reminders(self):
        for widget in self.list_frame.winfo_children():
            widget.destroy()

        if not self.reminder_skill:
            self.status_label.configure(text="Reminder module unavailable.", text_color=ERROR_COLOR)
            return

        reminders = self.reminder_skill.get_active_reminders(self.search_entry.get())
        self.status_label.configure(text=f"{len(reminders)} active reminder(s)", text_color=MUTED_TEXT)
        if not reminders:
            ctk.CTkLabel(self.list_frame, text="No reminders found.", text_color=MUTED_TEXT).pack(pady=24)
            return

        for reminder in reminders:
            self._create_row(reminder)

    def _create_row(self, reminder: dict):
        row = ctk.CTkFrame(self.list_frame, fg_color=PANEL_BG, corner_radius=6)
        row.pack(fill="x", pady=5)

        info = ctk.CTkFrame(row, fg_color="transparent")
        info.pack(side="left", fill="x", expand=True, padx=12, pady=10)

        ctk.CTkLabel(info, text=reminder.get("message", ""), text_color=TEXT_COLOR, anchor="w", font=ctk.CTkFont(size=13, weight="bold")).pack(fill="x")
        ctk.CTkLabel(info, text=self._format_time(reminder.get("trigger_time", "")), text_color=ACCENT_COLOR, anchor="w", font=ctk.CTkFont(size=11)).pack(fill="x", pady=(3, 0))

        ctk.CTkButton(row, text="SELECT", width=80, fg_color="#334155", command=lambda r=reminder: self._select_reminder(r)).pack(side="right", padx=12)

    def _select_reminder(self, reminder: dict):
        self.selected_id = reminder.get("id")
        self.message_entry.delete(0, "end")
        self.message_entry.insert(0, reminder.get("message", ""))
        self.time_entry.delete(0, "end")
        self.time_entry.insert(0, reminder.get("trigger_time", ""))
        self.status_label.configure(text="Reminder selected for editing.", text_color=ACCENT_COLOR)

    @async_handler
    async def _add_reminder(self):
        message, time_str = self._editor_values()
        if not message or not time_str:
            self._set_error("Enter both reminder and time.")
            return
        result = await self.reminder_skill.add_reminder(message, time_str)
        self._handle_result(result, "Reminder added.")

    @async_handler
    async def _edit_reminder(self):
        if not self.selected_id:
            self._set_error("Select a reminder to edit.")
            return
        message, time_str = self._editor_values()
        if not message or not time_str:
            self._set_error("Enter both reminder and time.")
            return
        result = await self.reminder_skill.edit_reminder(self.selected_id, message, time_str)
        self._handle_result(result, "Reminder updated.")

    @async_handler
    async def _remove_reminder(self):
        if not self.selected_id:
            self._set_error("Select a reminder to remove.")
            return
        result = await self.reminder_skill.remove_reminder(self.selected_id)
        self._handle_result(result, "Reminder removed.")

    def _handle_result(self, result, success_message: str):
        if result.success:
            self.status_label.configure(text=success_message, text_color=SUCCESS_COLOR)
            self._clear_editor()
            self.refresh_reminders()
            if self.parent:
                self.parent.on_jarvis_response(success_message)
        else:
            self._set_error(result.error or "Reminder action failed.")

    def _editor_values(self):
        return self.message_entry.get().strip(), self.time_entry.get().strip()

    def _clear_editor(self):
        self.selected_id = None
        self.message_entry.delete(0, "end")
        self.time_entry.delete(0, "end")

    def _set_error(self, message: str):
        self.status_label.configure(text=message, text_color=ERROR_COLOR)

    def _format_time(self, value: str) -> str:
        try:
            return datetime.fromisoformat(value).strftime("%I:%M %p on %B %d, %Y")
        except Exception:
            return value or "No time"
