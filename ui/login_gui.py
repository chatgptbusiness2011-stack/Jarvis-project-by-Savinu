"""
JARVIS Agent — Login & Signup GUI
Premium authentication interface for JARVIS.
"""

import tkinter as tk
import customtkinter as ctk
from PIL import Image, ImageDraw
import asyncio
from core.auth import auth_manager

# Design Tokens (Matching Main GUI)
BG_COLOR = "#0F172A" 
ACCENT_COLOR = "#00D1FF"
SECONDARY_BG = "#1E293B"
PANEL_BG = "#334155"
TEXT_COLOR = "#F8FAFC"

class LoginGUI(ctk.CTk):
    def __init__(self, on_success):
        super().__init__()
        self.on_success = on_success
        
        self.title("J.A.R.V.I.S. ACCESS CONTROL")
        self.geometry("450x600")
        self.configure(fg_color=BG_COLOR)
        self.resizable(False, False)
        
        # Center window
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        x = (sw // 2) - (450 // 2)
        y = (sh // 2) - (600 // 2)
        self.geometry(f"450x600+{x}+{y}")

        self._setup_ui()

    def _setup_ui(self):
        # Logo / Header
        self.logo_label = ctk.CTkLabel(
            self, text="J . A . R . V . I . S", 
            font=ctk.CTkFont(size=24, weight="bold", family="Consolas"), 
            text_color=ACCENT_COLOR
        )
        self.logo_label.pack(pady=(50, 10))
        
        self.subtitle = ctk.CTkLabel(
            self, text="BIOMETRIC SECURE LOGIN", 
            font=ctk.CTkFont(size=12, weight="bold"), 
            text_color="#94A3B8"
        )
        self.subtitle.pack(pady=(0, 40))

        # Input Container
        self.container = ctk.CTkFrame(self, fg_color="transparent")
        self.container.pack(fill="x", padx=50)

        accounts = auth_manager.get_available_accounts()
        last_user = auth_manager.settings.get("last_user") or auth_manager.settings.get("auto_login_user")

        if accounts:
            self.account_menu = ctk.CTkOptionMenu(
                self.container,
                values=accounts,
                command=self._on_account_selected,
                height=40,
                fg_color=SECONDARY_BG,
                button_color=PANEL_BG,
                button_hover_color=ACCENT_COLOR,
            )
            self.account_menu.pack(fill="x", pady=(0, 8))
            if last_user and last_user in accounts:
                self.account_menu.set(last_user)
            else:
                self.account_menu.set(accounts[0])

        # Username
        self.user_entry = ctk.CTkEntry(
            self.container, placeholder_text="Username",
            height=50, fg_color=SECONDARY_BG, border_color="#334155",
            text_color="white"
        )
        self.user_entry.pack(fill="x", pady=10)
        if last_user:
            self.user_entry.insert(0, last_user)
        elif accounts:
            self.user_entry.insert(0, self.account_menu.get())

        # Password
        self.pass_entry = ctk.CTkEntry(
            self.container, placeholder_text="Password",
            height=50, fg_color=SECONDARY_BG, border_color="#334155",
            text_color="white", show="*"
        )
        self.pass_entry.pack(fill="x", pady=10)

        # Status Label
        self.status_lbl = ctk.CTkLabel(self.container, text="", text_color="#EF4444", font=ctk.CTkFont(size=11))
        self.status_lbl.pack(pady=5)

        # Buttons
        self.login_btn = ctk.CTkButton(
            self.container, text="INITIALIZE LOGIN", 
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color=ACCENT_COLOR, text_color="black",
            height=50, corner_radius=10, hover_color="#00A3C9",
            command=self._handle_login
        )
        self.login_btn.pack(fill="x", pady=(20, 10))

        self.signup_btn = ctk.CTkButton(
            self.container, text="CREATE NEW PROTOCOL (SIGNUP)", 
            font=ctk.CTkFont(size=11, weight="bold"),
            fg_color="transparent", text_color=ACCENT_COLOR,
            hover_color=SECONDARY_BG, border_width=1, border_color=ACCENT_COLOR,
            height=40, corner_radius=10,
            command=self._handle_signup
        )
        self.signup_btn.pack(fill="x", pady=10)

    def _on_account_selected(self, username: str):
        self.user_entry.delete(0, "end")
        self.user_entry.insert(0, username)

    def _handle_login(self):
        user = self.user_entry.get().strip()
        pw = self.pass_entry.get()
        
        if not user or not pw:
            self.status_lbl.configure(text="Please enter credentials.")
            return
            
        if auth_manager.login(user, pw):
            self.status_lbl.configure(text="Access Granted.", text_color="#10B981")
            self.after(500, self._success)
        else:
            self.status_lbl.configure(text="Invalid identification. Access Denied.")

    def _handle_signup(self):
        user = self.user_entry.get().strip()
        pw = self.pass_entry.get()
        
        if len(user) < 3 or len(pw) < 6:
            self.status_lbl.configure(text="Username (3+) and Password (6+) too short.")
            return
            
        if auth_manager.signup(user, pw):
            self.status_lbl.configure(text="Access Granted.", text_color="#10B981")
            self.after(500, self._success)
        else:
            self.status_lbl.configure(text="Username already exists in mainframe.")

    def _success(self):
        self.withdraw()
        # Suppress all pending Tcl after events to prevent "invalid command name" errors
        try:
            for after_id in self.tk.eval('after info').split():
                self.after_cancel(after_id)
        except:
            pass
        self.quit()
        self.on_success()

if __name__ == "__main__":
    app = LoginGUI(lambda: print("Logged in!"))
    app.mainloop()
