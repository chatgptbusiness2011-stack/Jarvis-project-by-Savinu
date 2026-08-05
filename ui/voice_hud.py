"""
JARVIS Agent — Voice HUD
A floating, glowing orb that reacts to user and AI speech.
"""

import tkinter as tk
import math
import time

class VoiceHUD(tk.Toplevel):
    def __init__(self, parent, orchestrator):
        super().__init__(parent)
        self.orchestrator = orchestrator
        self.voice = orchestrator.voice

        # Window Config
        self.title("JARVIS Voice Interface")
        self.overrideredirect(True) # Frameless
        self.attributes("-topmost", True)
        self.attributes("-transparentcolor", "#010101") # Make black background transparent
        
        self.width = 300
        self.height = 300
        
        # Center in screen
        screen_width = self.winfo_screenwidth()
        screen_height = self.winfo_screenheight()
        x = (screen_width // 2) - (self.width // 2)
        y = (screen_height // 2) - (self.height // 2)
        self.geometry(f"{self.width}x{self.height}+{x}+{y}")

        self.canvas = tk.Canvas(
            self, width=self.width, height=self.height, 
            bg="#010101", highlightthickness=0
        )
        self.canvas.pack()

        # Animation state
        self.angle = 0
        self.pulse = 0
        self.state = "IDLE" # IDLE, LISTENING, SPEAKING
        
        # Draw elements
        self.elements = []
        self._init_orb()
        
        self.is_running = True
        self._animate()
        
        # Dragging support
        self.canvas.bind("<Button-1>", self._start_move)
        self.canvas.bind("<B1-Motion>", self._do_move)

    def _init_orb(self):
        self.canvas.delete("all")
        cx, cy = self.width // 2, self.height // 2
        
        # Outer glow (soft)
        self.glow_id = self.canvas.create_oval(
            cx-60, cy-60, cx+60, cy+60, 
            fill="", outline="#3B82F6", width=2
        )
        
        # Inner core
        self.core_id = self.canvas.create_oval(
            cx-40, cy-40, cx+40, cy+40, 
            fill="#1E40AF", outline="#60A5FA", width=3
        )
        
        # Orbital rings
        self.rings = []
        for i in range(3):
            r = 70 + (i * 15)
            ring = self.canvas.create_oval(
                cx-r, cy-r, cx+r, cy+r, 
                outline="#1E293B", width=1
            )
            self.rings.append(ring)

    def _animate(self):
        if not self.is_running: return
        
        cx, cy = self.width // 2, self.height // 2
        self.angle += 0.05
        self.pulse = (math.sin(time.time() * 3) + 1) / 2 # 0 to 1
        
        # Update state from voice module
        if self.voice.is_speaking:
            self.state = "SPEAKING"
        elif self.voice.is_awake:
            self.state = "LISTENING"
        else:
            self.state = "IDLE"

        # Update visual based on state
        if self.state == "SPEAKING":
            # Energetic pulse and bright colors
            p_val = 60 + (self.pulse * 20)
            self.canvas.coords(self.glow_id, cx-p_val, cy-p_val, cx+p_val, cy+p_val)
            self.canvas.itemconfig(self.glow_id, outline="#A855F7", width=4) # Purple
            self.canvas.itemconfig(self.core_id, fill="#6B21A8", outline="#D8B4FE")
            rot_speed = 0.1
        elif self.state == "LISTENING":
            # Rapid spin and blue glow
            p_val = 60 + (self.pulse * 10)
            self.canvas.coords(self.glow_id, cx-p_val, cy-p_val, cx+p_val, cy+p_val)
            self.canvas.itemconfig(self.glow_id, outline="#00D1FF", width=3) # Cyan
            self.canvas.itemconfig(self.core_id, fill="#1E40AF", outline="#60A5FA")
            rot_speed = 0.2
        else:
            # Subtle blue pulse
            p_val = 60 + (self.pulse * 5)
            self.canvas.coords(self.glow_id, cx-p_val, cy-p_val, cx+p_val, cy+p_val)
            self.canvas.itemconfig(self.glow_id, outline="#3B82F6", width=2)
            self.canvas.itemconfig(self.core_id, fill="#172554", outline="#2563EB")
            rot_speed = 0.02

        # Rotate rings slightly
        for i, ring in enumerate(self.rings):
            r = 70 + (i * 15)
            offset = math.sin(self.angle + i) * 5
            self.canvas.coords(ring, cx-r-offset, cy-r-offset, cx+r+offset, cy+r+offset)

        self.after(20, self._animate)

    def _start_move(self, event):
        self.x = event.x
        self.y = event.y

    def _do_move(self, event):
        deltax = event.x - self.x
        deltay = event.y - self.y
        x = self.winfo_x() + deltax
        y = self.winfo_y() + deltay
        self.geometry(f"+{x}+{y}")

    def close(self):
        self.is_running = False
        self.destroy()
