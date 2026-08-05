# 🤖 JARVIS — Autonomous AI Agent System

An advanced, multi-modal autonomous AI assistant powered by LLMs (OpenAI/OpenRouter/Gemini), featuring interactive Desktop HUDs, Web Dashboards, Eye & Hand Gesture Tracking, Voice Wake-Word Listener, Chrome Extension, and automated task execution.

---

## 🌟 Key Features

- **Multi-Modal AI Core**: Intelligent agent orchestrator supporting OpenRouter, Gemini, and NVIDIA NIM LLMs.
- **Futuristic HUD UI**: PyQt6 desktop heads-up display (`jarvis_gui.py`, `jarvis_hud.py`, `terminal_code_hud.py`).
- **Web Dashboard**: Modern React + Vite web dashboard for managing automations, code, business builder, and live web preview.
- **Hands-Free Gestures**: Eye gaze navigation (`eye_cursor_control.py`) & Hand gesture mouse (`hand_cursor_control.py`) powered by MediaPipe.
- **Voice Wake Listener**: Background wake-word listener (`wake_launcher.py`) for voice-activated assistant control.
- **Chrome Extension**: Sidepanel & background assistant integrated into the browser (`jarvis-chrome-extension`).
- **Integrations & Skills**: Discord, Telegram, WhatsApp bots, Google Workspace, Notion, Spotify, Slack, and video creation (Remotion & HyperFrames).

---

## 📁 Repository Structure

```text
github deployment/
├── main.py                        # Main CLI & terminal agent entry point
├── jarvis_hud.py                  # Futuristic desktop HUD interface launcher
├── wake_launcher.py               # Voice wake-word detection engine
├── eye_cursor_control.py          # Eye tracking gesture mouse controller
├── hand_cursor_control.py         # Hand gesture mouse controller
├── face_landmarker.task           # MediaPipe face tracking model
├── hand_landmarker.task           # MediaPipe hand tracking model
├── config.py                      # Core configuration settings
├── core/                          # Brain, orchestrator, auth, web server, cron managers
├── ui/                            # HUD GUIs, camera overlays, terminal HUDs, web HUDs
├── skills/                        # Extensible agent skills (apps, web search, media, etc.)
├── integrations/                  # Bot integrations (Discord, Telegram, WhatsApp)
├── utils/                         # Memory, gaze processing, vision, logger, helpers
├── web_dashboard/                 # React + Vite frontend dashboard
├── jarvis-chrome-extension/       # Chrome extension sidepanel & background scripts
├── remotion-project/              # Remotion dynamic video rendering project
├── hyperframes-project/           # HyperFrames motion design project
├── scripts/                       # Audio & music worker helpers
├── requirements.txt               # Python package dependencies
├── .env.example                   # Environment variable template
└── README.md                      # Documentation & launch guide
```

---

## 🚀 Step-by-Step Launch Guide

### 1. Prerequisites

Ensure you have the following installed on your machine:
- **Python**: Version `3.10` or higher (`3.11` recommended)
- **Node.js**: Version `18.0` or higher (with `npm`)
- **Git**: For cloning the repository

---

### 2. Installation

1. **Clone the repository:**
   ```bash
   git clone https://github.com/your-username/jarvis-agent.git
   cd jarvis-agent
   ```

2. **Set up Python Virtual Environment:**
   ```bash
   python -m venv .venv
   ```

   - **On Windows (PowerShell):**
     ```powershell
     .\.venv\Scripts\Activate.ps1
     ```
   - **On Windows (CMD):**
     ```cmd
     .\.venv\Scripts\activate.bat
     ```
   - **On macOS/Linux:**
     ```bash
     source .venv/bin/activate
     ```

3. **Install Dependencies:**
   ```bash
   pip install --upgrade pip
   pip install -r requirements.txt
   ```

---

### 3. Environment Setup

1. Copy `.env.example` to create your local `.env` file:
   ```bash
   cp .env.example .env
   ```
2. Open `.env` in any text editor and fill in your API keys:
   ```env
   OPENROUTER_API_KEY=sk-or-v1-your-key-here
   GOOGLE_GEMINI_API_KEY=AIzaSy-your-key-here
   TAVILY_API_KEY=tvly-your-key-here
   ```

---

### 4. Running JARVIS Components

#### Option A: Desktop HUD Interface (Recommended)
Launch the primary PyQt6 GUI HUD:
```bash
python jarvis_hud.py
```

#### Option B: Terminal / CLI Mode
Run the terminal-based interactive agent:
```bash
python main.py
```

#### Option C: Web Dashboard
To launch the web dashboard server:
```bash
# Terminal 1: Run the python backend server
python -m core.web_server

# Terminal 2: Run the frontend dashboard
cd web_dashboard
npm install
npm run dev
```

#### Option D: Eye & Hand Gesture Tracking
- **Eye Cursor Control:**
  ```bash
  python eye_cursor_control.py
  ```
- **Hand Gesture Mouse:**
  ```bash
  python hand_cursor_control.py
  ```

#### Option E: Voice Wake Listener
To keep JARVIS listening for the wake word in the background:
```bash
python wake_launcher.py
```

---

### 5. Installing Chrome Extension

1. Open Google Chrome and navigate to `chrome://extensions/`.
2. Enable **Developer mode** (toggle in the top-right corner).
3. Click **Load unpacked**.
4. Select the `jarvis-chrome-extension` directory from this project.

---

## 🛠️ Building Standalone Executable (Windows)

To bundle JARVIS into a standalone Windows executable (`.exe`):
```cmd
build_app.bat
```
The generated executable will be placed in `dist/JARVIS.exe`.

---

## 📝 License

Distributed under the MIT License. See `LICENSE` for more information.
