import asyncio
import uuid
import socket
import os
import re
import base64
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel
import uvicorn
import json

app = FastAPI()

# Unique per-process id. The HUD launcher uses it to prove the server it
# reached on :5000 is the backend *it* just started — not a stale JARVIS left
# listening from an earlier run. Talking to a stale one silently breaks the
# face gate, because that process has no logged-in user.
_INSTANCE_ID = uuid.uuid4().hex

# Set when uvicorn cannot bind the port (it calls sys.exit(1) from a task, so
# the failure is otherwise invisible to the launcher thread).
SERVER_BIND_FAILED = False

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global reference to the orchestrator
_orchestrator = None

def set_orchestrator(orchestrator):
    global _orchestrator
    _orchestrator = orchestrator
    # Business Builder studio: give agents full skill access + resume 24/7 ops
    try:
        from core.business_builder import business_manager
        business_manager.attach_orchestrator(orchestrator)
    except Exception as e:
        print(f"[JARVIS WEB] Business Builder attach failed: {e}")

# ─────────────────────────────────────────────
# JARVIS Cast System – Session Manager
# ─────────────────────────────────────────────
class CastSessionManager:
    """Manages cast sessions between the JARVIS dashboard and remote display devices."""
    def __init__(self):
        self.sessions = {}  # session_id -> { host_ws, display_ws_list, messages, status }

    def create_session(self):
        session_id = str(uuid.uuid4())[:8]
        self.sessions[session_id] = {
            "host": None,
            "displays": [],
            "messages": [],
            "status": "waiting",
        }
        return session_id

    def get_session(self, session_id):
        return self.sessions.get(session_id)

    def remove_session(self, session_id):
        self.sessions.pop(session_id, None)

    async def broadcast_to_displays(self, session_id, data):
        session = self.sessions.get(session_id)
        if not session:
            return
        dead = []
        for ws in session["displays"]:
            try:
                await ws.send_text(json.dumps(data))
            except Exception:
                dead.append(ws)
        for ws in dead:
            session["displays"].remove(ws)

    async def send_to_host(self, session_id, data):
        session = self.sessions.get(session_id)
        if session and session["host"]:
            try:
                await session["host"].send_text(json.dumps(data))
            except Exception:
                session["host"] = None

cast_manager = CastSessionManager()

def _get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"

class LoginRequest(BaseModel):
    username: str
    password: str

@app.post("/api/auth/login")
async def login(request: LoginRequest):
    # Mock authentication, in reality check env or db
    if request.username and request.password:
        return {"success": True, "message": "Authentication successful. Data migrated to web session."}
    return {"success": False, "message": "Invalid credentials"}

@app.get("/api/videos")
async def list_videos():
    """List rendered videos for the dashboard's Video Vault page."""
    from utils.paths import get_base_dir
    videos_dir = os.path.abspath(os.path.join(get_base_dir(), "Videos"))
    items = []
    if os.path.isdir(videos_dir):
        for name in os.listdir(videos_dir):
            if os.path.splitext(name)[1].lower() not in (".mp4", ".webm", ".mov", ".mkv"):
                continue
            path = os.path.join(videos_dir, name)
            try:
                st = os.stat(path)
                items.append({"filename": name, "size": st.st_size, "modified": st.st_mtime})
            except OSError:
                continue
    items.sort(key=lambda v: v["modified"], reverse=True)
    return {"videos": items}


@app.get("/api/videos/{filename}")
async def serve_video(filename: str, request: Request):
    """Serve generated videos from the project's Videos library so the HUD
    can play them inline. Supports HTTP range requests for seeking."""
    from utils.paths import get_base_dir
    videos_dir = os.path.abspath(os.path.join(get_base_dir(), "Videos"))
    # Prevent path traversal — only bare filenames inside Videos are allowed
    safe_name = os.path.basename(filename)
    file_path = os.path.join(videos_dir, safe_name)
    if not os.path.exists(file_path) or not os.path.isfile(file_path):
        return JSONResponse({"error": "Video not found"}, status_code=404)

    file_size = os.path.getsize(file_path)
    range_header = request.headers.get("range")
    content_type = "video/mp4"

    if range_header:
        try:
            range_val = range_header.replace("bytes=", "").split("-")
            start = int(range_val[0]) if range_val[0] else 0
            end = int(range_val[1]) if len(range_val) > 1 and range_val[1] else file_size - 1
            end = min(end, file_size - 1)
            with open(file_path, "rb") as f:
                f.seek(start)
                chunk = f.read(end - start + 1)
            return Response(
                content=chunk,
                status_code=206,
                media_type=content_type,
                headers={
                    "Content-Range": f"bytes {start}-{end}/{file_size}",
                    "Accept-Ranges": "bytes",
                    "Content-Length": str(len(chunk)),
                },
            )
        except Exception:
            pass

    with open(file_path, "rb") as f:
        data = f.read()
    return Response(content=data, media_type=content_type,
                    headers={"Accept-Ranges": "bytes", "Content-Length": str(file_size)})


# ─────────────────────────────────────────────
# Connectors — bridges between JARVIS and the outside world.
# The manager (core/connectors.py) owns the state; this is just transport.
# ─────────────────────────────────────────────

def _connector_manager():
    return getattr(_orchestrator, "connectors", None) if _orchestrator else None


@app.get("/api/connectors")
async def list_connectors():
    mgr = _connector_manager()
    if not mgr:
        return {"success": False, "error": "JARVIS core is not running.", "connectors": []}
    return {"success": True, "connectors": mgr.snapshot()}


class ConnectorAction(BaseModel):
    token: str | None = None


@app.post("/api/connectors/{cid}/connect")
async def connector_connect(cid: str, body: ConnectorAction | None = None):
    mgr = _connector_manager()
    if not mgr:
        return {"success": False, "message": "JARVIS core is not running."}
    if body and body.token is not None and body.token.strip():
        mgr.set_token(cid, body.token)
    result = await mgr.connect(cid)
    result["connectors"] = mgr.snapshot()
    return result


@app.post("/api/connectors/{cid}/disconnect")
async def connector_disconnect(cid: str):
    mgr = _connector_manager()
    if not mgr:
        return {"success": False, "message": "JARVIS core is not running."}
    result = await mgr.disconnect(cid)
    result["connectors"] = mgr.snapshot()
    return result


@app.post("/api/connectors/{cid}/reset")
async def connector_reset(cid: str):
    mgr = _connector_manager()
    if not mgr:
        return {"success": False, "message": "JARVIS core is not running."}
    result = await mgr.reset(cid)
    result["connectors"] = mgr.snapshot()
    return result


@app.post("/api/connectors/{cid}/token")
async def connector_set_token(cid: str, body: ConnectorAction):
    """Save a bot token without connecting yet."""
    mgr = _connector_manager()
    if not mgr:
        return {"success": False, "message": "JARVIS core is not running."}
    mgr.set_token(cid, body.token or "")
    return {"success": True, "message": "Token saved.", "connectors": mgr.snapshot()}


@app.get("/api/connectors/whatsapp/qr")
async def whatsapp_qr():
    """Current WhatsApp pairing QR as a data URI (empty when not pairing)."""
    mgr = _connector_manager()
    if not mgr:
        return {"success": False, "qr": ""}
    entry = next((c for c in mgr.snapshot() if c["id"] == "whatsapp"), None)
    if not entry:
        return {"success": False, "qr": ""}
    return {
        "success": True,
        "qr": entry["qr"],
        "state": entry["state"],
        "detail": entry["detail"],
        "error": entry["error"],
        "expires": entry["qr_expires"],
    }


# HUD clients watching connector state live
_connector_clients: set = set()


async def broadcast_connectors(data: dict):
    """Push a connector state update to every open Connectors panel."""
    dead = []
    payload = json.dumps(data)
    for ws in list(_connector_clients):
        try:
            await ws.send_text(payload)
        except Exception:
            dead.append(ws)
    for ws in dead:
        _connector_clients.discard(ws)


@app.websocket("/ws/connectors")
async def websocket_connectors(websocket: WebSocket):
    await websocket.accept()
    _connector_clients.add(websocket)
    try:
        mgr = _connector_manager()
        await websocket.send_text(json.dumps({
            "type": "connectors",
            "connectors": mgr.snapshot() if mgr else [],
        }))
        while True:
            # The panel only listens; a receive keeps the socket honest.
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        _connector_clients.discard(websocket)


@app.get("/api/connections")
async def get_connections():
    """Legacy shape kept for the React dashboard's older Connectors page."""
    mgr = _connector_manager()
    if not mgr:
        return {"success": False, "connections": []}
    return {
        "success": True,
        "connections": [
            {"name": c["name"], "status": "Connected" if c["state"] == "connected" else "Disconnected"}
            for c in mgr.snapshot()
        ],
    }

# ─────────────────────────────────────────────
# Connected chat/HUD clients — lets the backend push events
# (voice transcripts, speaking state, open-window requests)
# ─────────────────────────────────────────────
_chat_clients: set = set()

async def broadcast_chat(data: dict):
    """Push a JSON event to every connected /ws/chat client (HUD windows)."""
    dead = []
    payload = json.dumps(data)
    for ws in list(_chat_clients):
        try:
            await ws.send_text(payload)
        except Exception:
            dead.append(ws)
    for ws in dead:
        _chat_clients.discard(ws)


# ── Permission gate: JARVIS asks the HUD before sensitive actions ──
_pending_confirms: dict = {}

async def request_confirmation(text: str, timeout: float = 45.0) -> bool:
    """Ask the user (via HUD) to approve a sensitive action. Blocks until
    a confirm_response arrives on /ws/chat or the timeout elapses."""
    import uuid as _uuid
    cid = str(_uuid.uuid4())[:8]
    loop = asyncio.get_event_loop()
    fut = loop.create_future()
    _pending_confirms[cid] = fut
    await broadcast_chat({"type": "confirm", "id": cid, "content": text})
    try:
        return await asyncio.wait_for(fut, timeout=timeout)
    except asyncio.TimeoutError:
        return False
    finally:
        _pending_confirms.pop(cid, None)

def resolve_confirmation(cid: str, approved: bool):
    fut = _pending_confirms.get(cid)
    if fut and not fut.done():
        fut.set_result(approved)


# ── Choice gate: JARVIS asks the HUD to pick between options (e.g. which
#    video engine to use). Falls back to `default` when no HUD is connected
#    or the user doesn't answer in time. ──
_pending_choices: dict = {}

def has_hud_clients() -> bool:
    """True if at least one HUD window is connected to /ws/chat."""
    return len(_chat_clients) > 0

async def request_choice(text: str, options: list, default: str,
                         timeout: float = 60.0) -> str:
    """Show a popup in the HUD with buttons for each option.
    `options` is a list of {"value": ..., "label": ..., "desc": ...} dicts.
    Returns the chosen value, or `default` on timeout / no HUD connected."""
    if not _chat_clients:
        return default
    import uuid as _uuid
    cid = str(_uuid.uuid4())[:8]
    loop = asyncio.get_event_loop()
    fut = loop.create_future()
    _pending_choices[cid] = fut
    await broadcast_chat({"type": "choice", "id": cid, "content": text,
                          "options": options, "timeout": timeout})
    try:
        return await asyncio.wait_for(fut, timeout=timeout)
    except asyncio.TimeoutError:
        await broadcast_chat({"type": "choice_close", "id": cid})
        return default
    finally:
        _pending_choices.pop(cid, None)

def resolve_choice(cid: str, value: str):
    fut = _pending_choices.get(cid)
    if fut and not fut.done():
        fut.set_result(value)


# ── Video pipeline events: progress bar + finished-video previews ──

async def broadcast_video_progress(percent: float, label: str = "", engine: str = ""):
    """Drive the HUD's top progress bar during video generation."""
    await broadcast_chat({
        "type": "video_progress",
        "percent": round(max(0.0, min(100.0, float(percent))), 1),
        "label": label,
        "engine": engine,
    })

async def broadcast_video_ready(filename: str, video_path: str = "", title: str = ""):
    """Push a clickable inline video preview card into the HUD chat."""
    await broadcast_chat({
        "type": "video_ready",
        "url": f"/api/videos/{filename}",
        "filename": filename,
        "path": video_path,
        "title": title or filename,
    })


# ── Music pipeline events: reuses the same top progress bar as video ──

async def broadcast_music_progress(percent: float, label: str = "", engine: str = ""):
    """Drive the HUD's top progress bar during local music generation."""
    await broadcast_chat({
        "type": "music_progress",
        "percent": round(max(0.0, min(100.0, float(percent))), 1),
        "label": label,
        "engine": engine,
    })

async def broadcast_music_ready(filename: str, audio_path: str = "", title: str = "",
                                engine: str = "", lyrics: str = "", elapsed: float = 0):
    """Push an inline playable track card into the HUD chat."""
    await broadcast_chat({
        "type": "music_ready",
        "url": f"/api/music/file/{filename}",
        "filename": filename,
        "path": audio_path,
        "title": title or filename,
        "engine": engine,
        "lyrics": lyrics,
        "elapsed": round(float(elapsed or 0), 1),
    })


# ── Maps HUD channel ──────────────────────────────────────────────
# The map window (maps.html) is a separate pywebview window, so it can
# open *after* the payload was broadcast. We therefore keep the last
# payload here: the window fetches it on load, then follows live
# updates over /ws/chat.
_last_map_payload: dict = {"status": "pending"}


async def broadcast_map(payload: dict | None = None):
    """Open / update the maps HUD. `None` = pre-trigger (window opens with
    the orb transition while the lookup is still running)."""
    global _last_map_payload
    _last_map_payload = payload if payload else {"status": "pending"}
    await broadcast_chat({"type": "open_page", "content": "maps"})
    await broadcast_chat({"type": "map_data", "payload": _last_map_payload})


@app.get("/api/maps/last")
async def api_maps_last():
    """maps.html reads this on load so it never misses the payload."""
    return _last_map_payload


@app.get("/api/maps/search")
async def api_maps_search(q: str, limit: int = 6):
    """Search box inside maps.html — routed through the skill so the
    Nominatim rate limit and User-Agent policy are honoured in one place."""
    from skills.maps_skill import MapsSkill
    result = await MapsSkill().execute(action="search", query=q, limit=limit)
    if not result.success:
        return JSONResponse({"error": result.data}, status_code=404)
    return result.metadata


@app.get("/api/maps/nearby")
async def api_maps_nearby(q: str, near: str, radius: int = 2000, limit: int = 12):
    from skills.maps_skill import MapsSkill
    result = await MapsSkill().execute(action="nearby", query=q, near=near,
                                       radius=radius, limit=limit)
    if not result.success:
        return JSONResponse({"error": result.data}, status_code=404)
    return result.metadata


@app.get("/api/maps/route")
async def api_maps_route(origin: str, destination: str, mode: str = "driving"):
    from skills.maps_skill import MapsSkill
    result = await MapsSkill().execute(action="directions", origin=origin,
                                       destination=destination, mode=mode)
    if not result.success:
        return JSONResponse({"error": result.data}, status_code=404)
    return result.metadata


class WebUIAdapter:
    """A mock UI adapter so orchestrator can send updates to websocket."""
    def __init__(self, websocket: WebSocket):
        self.websocket = websocket

    def _open_maps_hud(self, location_data=None):
        """Called by the orchestrator when the `maps` skill runs. Mirrors the
        tkinter GUI's method name so orchestrator needs no branching."""
        asyncio.create_task(broadcast_map(location_data))

    def show_thinking(self):
        asyncio.create_task(self.websocket.send_text(json.dumps({"type": "status", "content": "PROCESSING..."})))
        asyncio.create_task(self.websocket.send_text(json.dumps({"type": "think", "content": "» Thinking...\n"})))

    def add_thinking_step(self, step_text: str, is_delta: bool = False, overwrite_last: bool = False):
        asyncio.create_task(self.websocket.send_text(json.dumps({"type": "think", "content": f" » {step_text}\n"})))

    def show_skill_execution(self, tool_name, tool_args):
        pass

    def display_screenshots(self, screenshots: list):
        for s in screenshots:
            if "image_base64" in s:
                asyncio.create_task(self.websocket.send_text(json.dumps({
                    "type": "image", 
                    "content": s["image_base64"]
                })))

    def set_status(self, text: str, color: str = ""):
        asyncio.create_task(self.websocket.send_text(json.dumps({"type": "status", "content": text})))

@app.websocket("/ws/chat")
async def websocket_chat(websocket: WebSocket):
    await websocket.accept()
    if not _orchestrator:
        await websocket.send_text(json.dumps({"type": "jarvis", "content": "Orchestrator not attached. Running in standalone mode."}))
    else:
        await websocket.send_text(json.dumps({"type": "jarvis", "content": "Web connection established. Awaiting your command, Sir."}))

    ui_adapter = WebUIAdapter(websocket)
    _chat_clients.add(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            msg = json.loads(data)
            if msg.get("type") == "confirm_response":
                resolve_confirmation(msg.get("id", ""), bool(msg.get("approved")))
                continue
            if msg.get("type") == "choice_response":
                resolve_choice(msg.get("id", ""), str(msg.get("value", "")))
                continue
            if msg.get("type") == "user":
                if _orchestrator:
                    is_screen_share = msg.get("is_screen_share", False)
                    response = await _orchestrator._process_message(msg["content"], ui=ui_adapter, is_screen_share=is_screen_share)
                    if response:
                        await websocket.send_text(json.dumps({"type": "jarvis", "content": response}))
                        await _orchestrator.voice.speak(response)
    except WebSocketDisconnect:
        pass
    finally:
        _chat_clients.discard(websocket)


import ctypes
from ctypes import wintypes

def get_window_under_cursor():
    point = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
    hwnd = ctypes.windll.user32.WindowFromPoint(point)
    if hwnd:
        return ctypes.windll.user32.GetAncestor(hwnd, 3) # GA_ROOT = 3
    return None

def get_window_rect(hwnd):
    rect = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom

def move_window(hwnd, x, y):
    ctypes.windll.user32.SetWindowPos(hwnd, 0, x, y, 0, 0, 0x0001 | 0x0004)

def show_window(hwnd, cmd):
    ctypes.windll.user32.ShowWindow(hwnd, cmd)

@app.websocket("/ws/cursor")
async def websocket_cursor(websocket: WebSocket):
    await websocket.accept()
    
    is_clicking = False
    is_right_clicking = False
    grabbed_window_hwnd = None
    grab_offset_x = 0
    grab_offset_y = 0

    try:
        while True:
            data = await websocket.receive_text()
            msg = json.loads(data)

            # ── Air-typing key injection (from camera.html) ──
            if msg.get("type") == "key":
                vk = int(msg.get("vk", 0))
                shift = bool(msg.get("shift"))
                if 0 < vk < 255:
                    if shift:
                        ctypes.windll.user32.keybd_event(0x10, 0, 0, 0)
                    ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
                    ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
                    if shift:
                        ctypes.windll.user32.keybd_event(0x10, 0, 2, 0)
                continue

            final_x = int(msg.get("x", 0))
            final_y = int(msg.get("y", 0))
            gesture = msg.get("gesture")
            scroll_amt = int(msg.get("scroll_amt", 0))

            # Move cursor
            try:
                if msg.get("x") is not None and msg.get("y") is not None:
                    ctypes.windll.user32.SetCursorPos(final_x, final_y)
            except Exception:
                pass

            if gesture == "INDEX_PINCH":
                if not is_clicking:
                    ctypes.windll.user32.mouse_event(0x0002, 0, 0, 0, 0)
                    is_clicking = True
            else:
                if is_clicking:
                    ctypes.windll.user32.mouse_event(0x0004, 0, 0, 0, 0)
                    is_clicking = False

            if gesture == "PINKY_PINCH":
                if not is_right_clicking:
                    ctypes.windll.user32.mouse_event(0x0008, 0, 0, 0, 0)
                    is_right_clicking = True
            else:
                if is_right_clicking:
                    ctypes.windll.user32.mouse_event(0x0010, 0, 0, 0, 0)
                    is_right_clicking = False

            if gesture == "SCROLL":
                if scroll_amt != 0:
                    ctypes.windll.user32.mouse_event(0x0800, 0, 0, scroll_amt, 0)

            # Window grab
            if gesture == "GRAB":
                if grabbed_window_hwnd is None:
                    hwnd = get_window_under_cursor()
                    if hwnd:
                        buffer = ctypes.create_unicode_buffer(512)
                        ctypes.windll.user32.GetWindowTextW(hwnd, buffer, 512)
                        title = buffer.value
                        if title and "HUD" not in title and "HUB" not in title and "JARVIS" not in title:
                            grabbed_window_hwnd = hwnd
                            left, top, right, bottom = get_window_rect(hwnd)
                            grab_offset_x = final_x - left
                            grab_offset_y = final_y - top
                            show_window(hwnd, 0) # SW_HIDE
            elif gesture == "DROP":
                if grabbed_window_hwnd is not None:
                    new_x = final_x - grab_offset_x
                    new_y = final_y - grab_offset_y
                    move_window(grabbed_window_hwnd, new_x, new_y)
                    show_window(grabbed_window_hwnd, 5) # SW_SHOW
                    grabbed_window_hwnd = None

            if grabbed_window_hwnd:
                new_x = final_x - grab_offset_x
                new_y = final_y - grab_offset_y
                move_window(grabbed_window_hwnd, new_x, new_y)

    except WebSocketDisconnect:
        # Fallback to release
        if is_clicking: ctypes.windll.user32.mouse_event(0x0004, 0, 0, 0, 0)
        if is_right_clicking: ctypes.windll.user32.mouse_event(0x0010, 0, 0, 0, 0)
        if grabbed_window_hwnd: show_window(grabbed_window_hwnd, 5)

# ── Air-keyboard relay: camera HUD (producer) → floating keyboard (consumer) ──
_air_clients: set = set()

@app.websocket("/ws/air")
async def websocket_air(websocket: WebSocket):
    await websocket.accept()
    _air_clients.add(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            # rebroadcast finger/pinch/toggle frames to every other air client
            dead = []
            for ws in list(_air_clients):
                if ws is websocket:
                    continue
                try:
                    await ws.send_text(data)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                _air_clients.discard(ws)
    except WebSocketDisconnect:
        pass
    finally:
        _air_clients.discard(websocket)


@app.websocket("/ws/code")
async def websocket_code(websocket: WebSocket):
    await websocket.accept()
    from core.jarvis_code import JarvisCodeEngine, CodeAgentEvent

    code_engine = JarvisCodeEngine()

    # ── The critical fix: give the coding engine ALL of JARVIS's skills so it
    #    can search the web, generate images, control the PC, etc. — previously
    #    it launched with zero skills registered. ──
    if _orchestrator and getattr(_orchestrator, "skills", None):
        for sk_name, skill in _orchestrator.skills.items():
            try:
                t_def = skill.get_tool_definition()
                t_def["function"]["name"] = sk_name

                async def _wrap(_s=skill, **kw):
                    res = await _s.execute(**kw)
                    return getattr(res, "data", None) or getattr(res, "error", "") or str(res)

                code_engine.register_skill(t_def, _wrap)
            except Exception:
                pass

    loop = asyncio.get_event_loop()

    def push(payload: dict):
        try:
            asyncio.run_coroutine_threadsafe(websocket.send_text(json.dumps(payload)), loop)
        except Exception:
            pass

    # Structured agent events → typed UI messages
    def on_event(event: CodeAgentEvent):
        data = {"type": "agent", "kind": event.type, "content": event.content}
        if event.tool_name:
            data["tool"] = event.tool_name
        imgs = (event.metadata or {}).get("images")
        if imgs:
            data["image"] = imgs[0]
        push(data)

    # Browser lifecycle events → live browser panel
    def on_browser(ev_type: str, detail: str):
        push({"type": "browser", "event": ev_type, "detail": detail})

    code_engine._browser_event_cb = on_browser

    # Background loop that streams the live browser view while a page is open
    async def stream_browser():
        while True:
            await asyncio.sleep(0.9)
            try:
                if code_engine._page and not code_engine._page.is_closed():
                    frame = await code_engine._take_live_thumbnail()
                    if frame:
                        push({"type": "browser_frame",
                              "image": base64.b64encode(frame).decode("utf-8"),
                              "url": code_engine._page.url})
            except Exception:
                pass

    streamer = asyncio.create_task(stream_browser())

    try:
        while True:
            data = await websocket.receive_text()
            msg = json.loads(data)
            action = msg.get("action")
            if action == "run_command":
                push({"type": "busy", "busy": True})
                result = await code_engine.run(msg["content"], event_callback=on_event)
                push({"type": "final", "content": result})
                push({"type": "busy", "busy": False})
            elif action == "set_model":
                model = msg.get("content", "")
                code_engine.set_model(model)
                push({"type": "agent", "kind": "system", "content": f"Model switched to {model}"})
            elif action == "stop":
                code_engine._cancel_flag = True
                push({"type": "agent", "kind": "system", "content": "Stop requested."})
            elif action == "set_cwd":
                path = msg.get("content", "")
                if os.path.isdir(path):
                    code_engine.working_directory = path
                    push({"type": "agent", "kind": "system", "content": f"Working directory: {path}"})
    except Exception:
        pass
    finally:
        streamer.cancel()
        try:
            await code_engine.cleanup()
        except Exception:
            pass


# ─────────────────────────────────────────────
# Cast REST endpoints
# ─────────────────────────────────────────────
@app.get("/api/cast/scan")
async def cast_scan(timeout: float = 5.0):
    """Scan the local network for real cast-capable devices (TVs / phones / tablets).

    Uses mDNS (Chromecast/AirPlay/Roku/Fire TV) + SSDP/UPnP (DLNA smart TVs).
    Returns only genuine devices found on the network — never mocked entries.
    """
    try:
        from core.cast_discovery import discover_devices
        devices = await discover_devices(timeout=max(1.0, min(timeout, 10.0)))
        return {"success": True, "devices": devices, "count": len(devices)}
    except Exception as e:
        return {"success": False, "devices": [], "error": str(e)}

@app.post("/api/cast/create")
async def cast_create():
    session_id = cast_manager.create_session()
    local_ip = _get_local_ip()
    # The device opens the FULL Jarvis dashboard (served over the LAN), not just a
    # chat mirror. The ?cast= flag tells the dashboard to skip the landing/login.
    display_url = f"http://{local_ip}:5000/?cast={session_id}"
    # Legacy lightweight mirror page, still available if needed.
    mirror_url = f"http://{local_ip}:5000/cast/display/{session_id}"
    return {
        "success": True,
        "session_id": session_id,
        "display_url": display_url,
        "mirror_url": mirror_url,
        "local_ip": local_ip,
    }

@app.get("/api/cast/sessions")
async def cast_sessions():
    sessions = []
    for sid, s in cast_manager.sessions.items():
        sessions.append({
            "session_id": sid,
            "status": s["status"],
            "display_count": len(s["displays"]),
            "message_count": len(s["messages"]),
        })
    return {"success": True, "sessions": sessions}

@app.delete("/api/cast/session/{session_id}")
async def cast_delete(session_id: str):
    session = cast_manager.get_session(session_id)
    if session:
        for ws in session["displays"]:
            try:
                await ws.send_text(json.dumps({"type": "session_ended"}))
                await ws.close()
            except Exception:
                pass
        cast_manager.remove_session(session_id)
    return {"success": True}

# ─────────────────────────────────────────────
# Cast WebSocket – Host (Dashboard) side
# ─────────────────────────────────────────────
@app.websocket("/ws/cast/host/{session_id}")
async def ws_cast_host(websocket: WebSocket, session_id: str):
    await websocket.accept()
    session = cast_manager.get_session(session_id)
    if not session:
        await websocket.send_text(json.dumps({"type": "error", "content": "Session not found"}))
        await websocket.close()
        return
    session["host"] = websocket
    session["status"] = "active"
    await websocket.send_text(json.dumps({"type": "session_ready", "session_id": session_id}))
    try:
        while True:
            data = await websocket.receive_text()
            msg = json.loads(data)
            # Host sends messages/state to all display clients
            session["messages"].append(msg)
            await cast_manager.broadcast_to_displays(session_id, msg)
    except WebSocketDisconnect:
        session["host"] = None
        session["status"] = "host_disconnected"
        await cast_manager.broadcast_to_displays(session_id, {"type": "host_disconnected"})

# ─────────────────────────────────────────────
# Cast WebSocket – Display (TV/device) side
# ─────────────────────────────────────────────
@app.websocket("/ws/cast/display/{session_id}")
async def ws_cast_display(websocket: WebSocket, session_id: str):
    await websocket.accept()
    session = cast_manager.get_session(session_id)
    if not session:
        await websocket.send_text(json.dumps({"type": "error", "content": "Session not found"}))
        await websocket.close()
        return
    session["displays"].append(websocket)
    await cast_manager.send_to_host(session_id, {"type": "display_connected", "count": len(session["displays"])})
    # Send existing message history to newly connected display
    for msg in session["messages"]:
        try:
            await websocket.send_text(json.dumps(msg))
        except Exception:
            break
    await websocket.send_text(json.dumps({"type": "sync_complete", "session_id": session_id}))
    try:
        while True:
            data = await websocket.receive_text()
            msg = json.loads(data)
            # Display can send input back to host
            if msg.get("type") == "remote_input":
                await cast_manager.send_to_host(session_id, msg)
    except WebSocketDisconnect:
        if session_id in cast_manager.sessions:
            session["displays"].remove(websocket) if websocket in session["displays"] else None
            await cast_manager.send_to_host(session_id, {"type": "display_disconnected", "count": len(session["displays"])})

# ─────────────────────────────────────────────
# Cast TV Display Page (served as HTML)
# ─────────────────────────────────────────────
@app.get("/cast/display/{session_id}", response_class=HTMLResponse)
async def cast_display_page(session_id: str):
    tv_html_path = os.path.join(os.path.dirname(__file__), "..", "web_dashboard", "public", "cast_display.html")
    if os.path.exists(tv_html_path):
        with open(tv_html_path, "r", encoding="utf-8") as f:
            html = f.read()
        html = html.replace("{{SESSION_ID}}", session_id)
        html = html.replace("{{WS_HOST}}", _get_local_ip())
        return HTMLResponse(content=html)
    return HTMLResponse(content=f"<h1>Cast display file not found</h1><p>Expected at: {tv_html_path}</p>", status_code=404)


# ─────────────────────────────────────────────
# E2B Sandbox Endpoints
# ─────────────────────────────────────────────

class SandboxInitRequest(BaseModel):
    apiKey: str = None
    sandboxId: str = None

class ListFilesRequest(BaseModel):
    apiKey: str = None
    path: str = "/home/user"

class ReadFileRequest(BaseModel):
    apiKey: str = None
    path: str

class WriteFileRequest(BaseModel):
    apiKey: str = None
    path: str
    content: str

@app.get("/api/sandbox/status")
async def get_sandbox_status():
    from core.e2b_sandbox import sandbox_manager
    import os
    has_key = bool(os.getenv("E2B_API_KEY"))
    return {
        "active": sandbox_manager.active_sandbox is not None,
        "sandbox_id": sandbox_manager.sandbox_id,
        "has_env_key": has_key
    }

@app.post("/api/sandbox/init")
async def init_sandbox(req: SandboxInitRequest):
    from core.e2b_sandbox import sandbox_manager
    try:
        if req.sandboxId:
            sandbox_manager.sandbox_id = req.sandboxId
        sandbox = await sandbox_manager.get_sandbox(api_key=req.apiKey)
        return {
            "success": True,
            "sandbox_id": sandbox.sandbox_id
        }
    except Exception as e:
        return {"success": False, "error": str(e)}

@app.post("/api/sandbox/files/list")
async def list_sandbox_files(req: ListFilesRequest):
    from core.e2b_sandbox import sandbox_manager
    try:
        files = await sandbox_manager.list_files_recursive(api_key=req.apiKey, path=req.path)
        return {"success": True, "files": files}
    except Exception as e:
        return {"success": False, "error": str(e)}

@app.post("/api/sandbox/files/read")
async def read_sandbox_file(req: ReadFileRequest):
    from core.e2b_sandbox import sandbox_manager
    try:
        content = await sandbox_manager.read_file(req.path, api_key=req.apiKey)
        return {"success": True, "content": content}
    except Exception as e:
        return {"success": False, "error": str(e)}

@app.post("/api/sandbox/files/write")
async def write_sandbox_file(req: WriteFileRequest):
    from core.e2b_sandbox import sandbox_manager
    try:
        await sandbox_manager.write_file(req.path, req.content, api_key=req.apiKey)
        return {"success": True}
    except Exception as e:
        return {"success": False, "error": str(e)}

@app.get("/api/sandbox/preview/{port}")
async def get_sandbox_preview(port: int, apiKey: str = None):
    from core.e2b_sandbox import sandbox_manager
    try:
        url = await sandbox_manager.get_preview_url(port, api_key=apiKey)
        return {"success": True, "url": url}
    except Exception as e:
        return {"success": False, "error": str(e)}

@app.websocket("/ws/sandbox/chat")
async def websocket_sandbox_chat(websocket: WebSocket):
    await websocket.accept()
    from core.sandbox_agent import E2BAgentEngine
    agent = E2BAgentEngine()
    history = []
    try:
        while True:
            data = await websocket.receive_text()
            msg = json.loads(data)
            action = msg.get("action")
            apiKey = msg.get("apiKey")
            if action == "message":
                user_content = msg.get("content")
                agent_reply = await agent.chat(user_content, history)
                history.append({"role": "user", "content": user_content})
                history.append({"role": "assistant", "content": agent_reply})
                await websocket.send_text(json.dumps({
                    "type": "message",
                    "content": agent_reply
                }))
            elif action == "confirm":
                await agent.build(websocket, history, api_key=apiKey)
    except WebSocketDisconnect:
        pass
    except Exception as e:
        try:
            await websocket.send_text(json.dumps({"type": "error", "content": str(e)}))
        except Exception:
            pass

@app.websocket("/ws/sandbox/terminal")
async def websocket_sandbox_terminal(websocket: WebSocket):
    await websocket.accept()
    from core.e2b_sandbox import sandbox_manager
    loop = asyncio.get_running_loop()
    try:
        while True:
            data = await websocket.receive_text()
            msg = json.loads(data)
            cmd = msg.get("command")
            apiKey = msg.get("apiKey")
            if not cmd:
                continue
            sandbox = await sandbox_manager.get_sandbox(api_key=apiKey)
            
            def on_stdout(chunk):
                async def send():
                    try:
                        await websocket.send_text(json.dumps({
                            "type": "output",
                            "content": chunk
                        }))
                    except Exception:
                        pass
                loop.call_soon_threadsafe(lambda: asyncio.create_task(send()))

            def on_stderr(chunk):
                async def send():
                    try:
                        await websocket.send_text(json.dumps({
                            "type": "output",
                            "content": f"[stderr] {chunk}"
                        }))
                    except Exception:
                        pass
                loop.call_soon_threadsafe(lambda: asyncio.create_task(send()))

            await websocket.send_text(json.dumps({
                "type": "output",
                "content": f"\n$ {cmd}\n"
            }))
            
            try:
                bg = False
                cmd_lower = cmd.lower()
                if any(x in cmd_lower for x in ["npm run dev", "npm start", "serve", "http.server"]) or cmd_lower.startswith("node ") or cmd_lower.startswith("python "):
                    bg = True
                
                if bg:
                    await websocket.send_text(json.dumps({
                        "type": "output",
                        "content": "Starting server in background...\n"
                    }))
                    sandbox.commands.run(
                        cmd,
                        background=True,
                        on_stdout=on_stdout,
                        on_stderr=on_stderr
                    )
                else:
                    result = await sandbox.commands.run(
                        cmd,
                        background=False,
                        on_stdout=on_stdout,
                        on_stderr=on_stderr
                    )
                    await websocket.send_text(json.dumps({
                        "type": "exit",
                        "exit_code": result.exit_code
                    }))
            except Exception as ex:
                await websocket.send_text(json.dumps({
                    "type": "output",
                    "content": f"\nExecution error: {ex}\n"
                }))
    except WebSocketDisconnect:
        pass


# ─────────────────────────────────────────────
# Model selection (HUD chat + JARVIS Code)
# ─────────────────────────────────────────────
import config as _cfg

@app.get("/api/models")
async def get_models():
    active = None
    if _orchestrator and hasattr(_orchestrator, "brain"):
        active = getattr(_orchestrator.brain, "model", None)
    return {
        "chat": _cfg.AVAILABLE_MODELS,
        "code": _cfg.JARVIS_CODE_MODELS,
        "active": active,
    }

class ModelSelectRequest(BaseModel):
    model: str

@app.post("/api/models/select")
async def select_model(req: ModelSelectRequest):
    if _orchestrator and hasattr(_orchestrator, "brain"):
        _orchestrator.brain.set_model(req.model)
        return {"success": True, "active": req.model}
    return {"success": False, "error": "Orchestrator not attached"}


# ─────────────────────────────────────────────
# Voice status / mute for the HUD
# ─────────────────────────────────────────────
@app.get("/api/voice/status")
async def voice_status():
    v = getattr(_orchestrator, "voice", None) if _orchestrator else None
    return {
        "enabled": bool(v and getattr(v, "voice_enabled", False)),
        "listening": bool(v and getattr(v, "is_listening", False)),
        "speaking": bool(v and getattr(v, "is_speaking", False)),
        "muted": bool(v and getattr(v, "is_muted", False)),
    }

class MuteRequest(BaseModel):
    muted: bool

@app.post("/api/voice/mute")
async def voice_mute(req: MuteRequest):
    v = getattr(_orchestrator, "voice", None) if _orchestrator else None
    if v is None:
        return {"success": False, "error": "Voice module unavailable"}
    v.is_muted = req.muted
    return {"success": True, "muted": v.is_muted}


# ─────────────────────────────────────────────
# Reminders for the HUD
# ─────────────────────────────────────────────
def _reminder_skill():
    if _orchestrator:
        return _orchestrator.skills.get("set_reminder")
    return None

@app.get("/api/reminders")
async def list_reminders():
    skill = _reminder_skill()
    if not skill:
        return {"success": False, "reminders": []}
    return {"success": True, "reminders": getattr(skill, "_reminders", [])}

class ReminderCreateRequest(BaseModel):
    message: str
    time: str

@app.post("/api/reminders")
async def create_reminder(req: ReminderCreateRequest):
    skill = _reminder_skill()
    if not skill:
        return {"success": False, "error": "Reminder skill unavailable"}
    try:
        result = await skill.execute(message=req.message, time=req.time)
        return {"success": result.success, "message": getattr(result, "data", "") or getattr(result, "error", "")}
    except Exception as e:
        return {"success": False, "error": str(e)}

@app.delete("/api/reminders/{index}")
async def delete_reminder(index: int):
    skill = _reminder_skill()
    if not skill:
        return {"success": False, "error": "Reminder skill unavailable"}
    try:
        reminders = getattr(skill, "_reminders", [])
        if 0 <= index < len(reminders):
            reminders.pop(index)
            skill._save_reminders()
            return {"success": True}
        return {"success": False, "error": "Index out of range"}
    except Exception as e:
        return {"success": False, "error": str(e)}


# ─────────────────────────────────────────────
# Automated tasks (cron) for the HUD
# ─────────────────────────────────────────────
def _cron():
    return getattr(_orchestrator, "cron_manager", None) if _orchestrator else None


class AutomationRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    prompt: str | None = None
    frequency: str | None = None
    at: str | None = None
    weekday: int | None = None
    day_of_month: int | None = None
    interval_minutes: int | None = None
    folder: str | None = None
    model: str | None = None
    connector: str | None = None
    notify_target: str | None = None
    paused: bool | None = None


class AutomationAutoRequest(BaseModel):
    request: str


@app.get("/api/automations")
async def list_automations():
    cron = _cron()
    if not cron:
        return {"success": False, "tasks": [], "error": "Scheduler unavailable"}
    return {"success": True, "tasks": cron.list_public()}


@app.get("/api/automations/options")
async def automation_options():
    """Folders, models and connectors the create dialog offers."""
    from core.cron_manager import CONNECTORS, FREQUENCIES, CronManager
    active = getattr(_orchestrator.brain, "model", None) if _orchestrator else None
    return {
        "success": True,
        "folders": CronManager.available_folders(),
        "models": _cfg.AVAILABLE_MODELS,
        "default_model": active,
        "connectors": list(CONNECTORS),
        "frequencies": list(FREQUENCIES),
    }


@app.post("/api/automations")
async def create_automation(req: AutomationRequest):
    cron = _cron()
    if not cron:
        return {"success": False, "error": "Scheduler unavailable"}
    try:
        job = cron.create_job(source="manual", **req.model_dump(exclude_none=True))
        return {"success": True, "task": cron.public_view(job)}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.post("/api/automations/auto")
async def create_automation_auto(req: AutomationAutoRequest):
    """AUTOMATIC mode — JARVIS classifies the request and builds the task."""
    cron = _cron()
    if not cron:
        return {"success": False, "error": "Scheduler unavailable"}
    try:
        result = await cron.create_from_prompt(req.request)
        if result.get("success"):
            result["task"] = result.pop("job")
        return result
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.patch("/api/automations/{job_id}")
async def update_automation(job_id: str, req: AutomationRequest):
    cron = _cron()
    if not cron:
        return {"success": False, "error": "Scheduler unavailable"}
    try:
        job = cron.update_job(job_id, **req.model_dump(exclude_none=True))
        if not job:
            return {"success": False, "error": "Task not found"}
        return {"success": True, "task": cron.public_view(job)}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.post("/api/automations/{job_id}/toggle")
async def toggle_automation(job_id: str):
    cron = _cron()
    if not cron:
        return {"success": False, "error": "Scheduler unavailable"}
    job = cron.toggle_pause(job_id)
    if not job:
        return {"success": False, "error": "Task not found"}
    return {"success": True, "task": cron.public_view(job)}


@app.post("/api/automations/{job_id}/run")
async def run_automation(job_id: str):
    """Fire a task now. Returns immediately — progress arrives on /ws/chat."""
    cron = _cron()
    if not cron:
        return {"success": False, "error": "Scheduler unavailable"}
    if not cron.get_job(job_id):
        return {"success": False, "error": "Task not found"}
    asyncio.create_task(cron.run_job(job_id, manual=True))
    return {"success": True, "started": True}


@app.delete("/api/automations/{job_id}")
async def delete_automation(job_id: str):
    cron = _cron()
    if not cron:
        return {"success": False, "error": "Scheduler unavailable"}
    return {"success": cron.delete_job(job_id)}


# ─────────────────────────────────────────────
# System telemetry for the JARVIS HUD
# ─────────────────────────────────────────────
import time
import psutil

_net_prev = {"t": time.time(), "sent": 0, "recv": 0}

@app.get("/api/system/stats")
async def system_stats():
    global _net_prev
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage(os.path.abspath(os.sep))

    net = psutil.net_io_counters()
    now = time.time()
    dt = max(now - _net_prev["t"], 0.001)
    up_kbps = (net.bytes_sent - _net_prev["sent"]) / dt / 1024 if _net_prev["sent"] else 0.0
    down_kbps = (net.bytes_recv - _net_prev["recv"]) / dt / 1024 if _net_prev["recv"] else 0.0
    _net_prev = {"t": now, "sent": net.bytes_sent, "recv": net.bytes_recv}

    battery = None
    on_ac = True
    try:
        b = psutil.sensors_battery()
        if b:
            battery = round(b.percent)
            on_ac = b.power_plugged
    except Exception:
        pass

    return {
        "cpu": psutil.cpu_percent(interval=None),
        "mem_percent": mem.percent,
        "mem_used_gb": mem.used / 1024**3,
        "mem_total_gb": mem.total / 1024**3,
        "disk_percent": disk.percent,
        "net_up_kbps": max(up_kbps, 0.0),
        "net_down_kbps": max(down_kbps, 0.0),
        "uptime_sec": int(time.time() - psutil.boot_time()),
        "battery_percent": battery,
        "on_ac": on_ac,
    }


# ─────────────────────────────────────────────
# Serve the built React dashboard over the LAN
# (this is what makes the full Jarvis GUI castable to a TV/phone/tablet)
# Registered LAST so all API/WebSocket routes above take priority.
# ─────────────────────────────────────────────
from fastapi.staticfiles import StaticFiles

# JARVIS Web HUD (desktop cinematic UI) — served before the dashboard
# catch-all so /hud/ keeps working.
_HUD_STATIC = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "ui", "web_hud", "static")
)
if os.path.isdir(_HUD_STATIC):
    app.mount("/hud", StaticFiles(directory=_HUD_STATIC, html=True), name="hud")

# Serve the local MediaPipe hand model to camera.html (avoids re-downloading
# 7.8MB from Google every launch; file already lives at project root).
from fastapi.responses import FileResponse

@app.api_route("/models/hand_landmarker.task", methods=["GET", "HEAD"])
async def hand_model():
    path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "hand_landmarker.task"))
    if os.path.exists(path):
        return FileResponse(path, media_type="application/octet-stream")
    return JSONResponse({"error": "model not found"}, status_code=404)


@app.api_route("/models/face_landmarker.task", methods=["GET", "HEAD"])
async def face_model():
    path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "face_landmarker.task"))
    if os.path.exists(path):
        return FileResponse(path, media_type="application/octet-stream")
    return JSONResponse({"error": "model not found"}, status_code=404)


@app.get("/api/suggestions")
async def get_suggestions():
    """Live predictions from the behavior-pattern engine (greeting hints,
    proactive HUD nudges)."""
    try:
        preds = _orchestrator.brain.memory.get_predictions() if _orchestrator else []
        return {"suggestions": preds}
    except Exception:
        return {"suggestions": []}


# ─────────────────────────────────────────────
# Greeting TTS — cinematic login voice line.
# Uses Gemini TTS with the project voice (config.GEMINI_VOICE) and
# returns a WAV; the HUD falls back to browser speechSynthesis when
# this endpoint fails (no key / offline).
# ─────────────────────────────────────────────
_tts_cache: dict = {}


def _pcm_to_wav(pcm: bytes, rate: int = 24000) -> bytes:
    import struct
    hdr = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF", 36 + len(pcm), b"WAVE", b"fmt ", 16,
        1, 1, rate, rate * 2, 2, 16, b"data", len(pcm),
    )
    return hdr + pcm


@app.get("/api/greet/tts")
async def greet_tts(text: str = ""):
    text = (text or "").strip()[:300]
    if not text:
        return JSONResponse({"error": "no text"}, status_code=400)
    if text in _tts_cache:
        return Response(content=_tts_cache[text], media_type="audio/wav")
    try:
        import base64
        import config as cfg
        import requests as _rq
        key = cfg.GOOGLE_GEMINI_API_KEY
        if not key:
            return JSONResponse({"error": "no google api key"}, status_code=503)
        url = ("https://generativelanguage.googleapis.com/v1beta/models/"
               f"gemini-2.5-flash-preview-tts:generateContent?key={key}")
        body = {
            "contents": [{"parts": [{"text": text}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {
                    "voiceName": getattr(cfg, "GEMINI_VOICE", "Charon")}}},
            },
        }
        loop = asyncio.get_event_loop()
        resp = await loop.run_in_executor(
            None, lambda: _rq.post(url, json=body, timeout=12))
        resp.raise_for_status()
        part = resp.json()["candidates"][0]["content"]["parts"][0]
        pcm = base64.b64decode(part["inlineData"]["data"])
        wav = _pcm_to_wav(pcm)
        _tts_cache[text] = wav
        if len(_tts_cache) > 24:
            _tts_cache.pop(next(iter(_tts_cache)))
        return Response(content=wav, media_type="audio/wav")
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=503)


# ─────────────────────────────────────────────
# Face verification (identity scan biometric gate)
# The signature is a vector of normalized inter-landmark distances
# computed client-side by idscan.html; it lives per-user next to
# their profile so CHANGE FACE simply overwrites it.
# ─────────────────────────────────────────────
_FACE_SIG_FILE = "face_signature.json"
_FACE_MATCH_THRESHOLD = 0.045   # relative mean-abs-error; lower = stricter


class FaceSignature(BaseModel):
    signature: list[float]


def _face_sig_path():
    from core.auth import auth_manager
    if not auth_manager.current_user:
        return None
    return os.path.join(auth_manager.user_dir(auth_manager.current_user), _FACE_SIG_FILE)


@app.get("/api/instance")
async def instance_info():
    """Identity of the process actually serving this port — used by the HUD
    launcher to detect a stale backend before it hands the login off to it."""
    from core.auth import auth_manager
    return {
        "instance": _INSTANCE_ID,
        "pid": os.getpid(),
        "user": auth_manager.current_user,
    }


@app.get("/api/face/status")
async def face_status():
    from core.auth import auth_manager
    path = _face_sig_path()
    return {
        "user": auth_manager.current_user,
        "enrolled": bool(path and os.path.isfile(path)),
    }


@app.post("/api/face/enroll")
async def face_enroll(req: FaceSignature):
    from datetime import datetime, timezone
    from core.auth import auth_manager
    path = _face_sig_path()
    if not path:
        return JSONResponse({"success": False, "error": "no active user"}, status_code=401)
    if len(req.signature) < 100:
        return JSONResponse({"success": False, "error": "signature too short"}, status_code=400)
    data = {
        "version": 1,
        "user": auth_manager.current_user,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "threshold": _FACE_MATCH_THRESHOLD,
        "signature": req.signature,
    }
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)
    return {"success": True, "user": auth_manager.current_user, "dims": len(req.signature)}


@app.post("/api/face/verify")
async def face_verify(req: FaceSignature):
    path = _face_sig_path()
    if not path or not os.path.isfile(path):
        return {"match": False, "enrolled": False, "score": None}
    with open(path, "r", encoding="utf-8") as f:
        stored = json.load(f)
    ref = stored.get("signature") or []
    cand = req.signature
    if len(ref) != len(cand) or not ref:
        return {"match": False, "enrolled": True, "score": None,
                "error": "signature length mismatch"}
    mean_ref = sum(abs(v) for v in ref) / len(ref)
    if mean_ref <= 0:
        return {"match": False, "enrolled": True, "score": None}
    score = sum(abs(a - b) for a, b in zip(cand, ref)) / len(ref) / mean_ref
    threshold = stored.get("threshold", _FACE_MATCH_THRESHOLD)
    return {"match": score <= threshold, "enrolled": True,
            "score": round(score, 5), "threshold": threshold}

# ─────────────────────────────────────────────
# Light Writing — air-drawn fingertip sketch → vision recognition →
# image-generation skill. camera.html posts the sketch as a PNG (white
# strokes on black); we identify the doodle and render it with FLUX.
# ─────────────────────────────────────────────
class LightWritingRequest(BaseModel):
    image: str        # base64 PNG of the sketch
    hint: str = ""    # optional spoken/typed hint about the subject


@app.post("/api/lightwriting/render")
async def lightwriting_render(req: LightWritingRequest):
    import time as _time
    from utils.vision import vision_service
    from skills.image_generation import generate_image_nim

    root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    out_dir = os.path.join(root, "generated_images")
    sketch_dir = os.path.join(out_dir, "sketches")
    os.makedirs(sketch_dir, exist_ok=True)

    ts = int(_time.time())
    sketch_path = os.path.join(sketch_dir, f"sketch_{ts}.png")
    try:
        with open(sketch_path, "wb") as f:
            f.write(base64.b64decode(req.image))
    except Exception as e:
        return {"success": False, "error": f"bad sketch data: {e}"}

    # 1) Recognize the doodle with the vision model
    rec_prompt = (
        "This image is a rough sketch drawn in the air with a fingertip — "
        "white strokes on a black background. "
        + (f"The user hinted it may be: {req.hint}. " if req.hint else "")
        + "1. Identify the most likely subject of the doodle in 2-6 words. "
        "2. Write a vivid, detailed text-to-image prompt that renders that subject as a "
        "beautiful, high-quality cinematic artwork (include style, lighting, mood, colors). "
        'Respond with ONLY minified JSON: {"subject": "...", "prompt": "..."}'
    )
    subject, gen_prompt = "", ""
    try:
        raw = await vision_service.analyze_image(sketch_path, rec_prompt)
        txt = (raw or "").strip()
        s, e = txt.find("{"), txt.rfind("}")
        if s == -1 or e <= s:
            raise ValueError(f"no JSON in vision reply: {txt[:120]}")
        data = json.loads(txt[s:e + 1])
        subject = (data.get("subject") or "").strip()
        gen_prompt = (data.get("prompt") or "").strip()
    except Exception as e:
        return {"success": False, "error": f"sketch recognition failed: {e}"}
    if not subject:
        subject = "abstract sketch"
    if not gen_prompt:
        gen_prompt = (f"A beautiful, highly detailed cinematic artwork of {subject}, "
                      "dramatic lighting, rich colors, 4k, ultra-detailed")

    # 2) Hand off to the image-generation skill
    filename = f"lightwriting_{ts}.png"
    img_path = await generate_image_nim(gen_prompt, filename, out_dir)
    if not img_path or not os.path.exists(img_path):
        return {"success": False, "subject": subject,
                "error": "image generation failed — check NVIDIA NIM key"}

    with open(img_path, "rb") as f:
        img_b64 = base64.b64encode(f.read()).decode("utf-8")

    # Cinematic voice confirmation — best effort, never blocks the response
    try:
        v = getattr(_orchestrator, "voice", None) if _orchestrator else None
        if v:
            asyncio.create_task(
                v.speak(f"Sketch identified as {subject}. Render complete, Sir."))
    except Exception:
        pass

    return {"success": True, "subject": subject, "prompt": gen_prompt,
            "image": img_b64, "path": img_path, "sketch_path": sketch_path}


# ─────────────────────────────────────────────
# BUSINESS BUILDER — autonomous 24/7 business studio
# ─────────────────────────────────────────────
from core.business_builder import business_manager, BUSINESS_MODELS


class BizCreateRequest(BaseModel):
    prompt: str


class BizPlanEditRequest(BaseModel):
    name: str = None
    summary: str = None
    steps: list = None
    team: list = None


class BizTaskRequest(BaseModel):
    title: str
    description: str = ""
    assignee: str = ""
    priority: int = 3


class BizInboxRequest(BaseModel):
    to: str = "lead"
    subject: str = "Message from the founder"
    body: str


class BizStripeRequest(BaseModel):
    secret_key: str


class BizAgentModelRequest(BaseModel):
    agent_id: str
    model: str


@app.get("/api/business/models")
async def biz_models():
    return {"models": BUSINESS_MODELS}


@app.get("/api/business/list")
async def biz_list():
    return {"businesses": business_manager.overview()}


@app.post("/api/business/create")
async def biz_create(req: BizCreateRequest):
    prompt = (req.prompt or "").strip()
    if len(prompt) < 8:
        return JSONResponse({"success": False, "error": "Describe the business in a bit more detail."},
                            status_code=400)
    eng = await business_manager.create(prompt)
    return {"success": True, "id": eng.id}


@app.get("/api/business/{biz_id}")
async def biz_get(biz_id: str):
    eng = business_manager.get(biz_id)
    if not eng:
        return JSONResponse({"error": "not found"}, status_code=404)
    return eng.public_state()


@app.delete("/api/business/{biz_id}")
async def biz_delete(biz_id: str):
    ok = await business_manager.delete(biz_id)
    return {"success": ok}


@app.post("/api/business/{biz_id}/plan")
async def biz_plan_edit(biz_id: str, req: BizPlanEditRequest):
    eng = business_manager.get(biz_id)
    if not eng:
        return JSONResponse({"error": "not found"}, status_code=404)
    eng.apply_plan_edits(req.name, req.summary, req.steps, req.team)
    await eng.save()
    eng.push_state()
    return {"success": True}


@app.post("/api/business/{biz_id}/approve_plan")
async def biz_approve_plan(biz_id: str):
    eng = business_manager.get(biz_id)
    if not eng:
        return JSONResponse({"error": "not found"}, status_code=404)
    await eng.approve_plan()
    return {"success": True}


@app.post("/api/business/{biz_id}/hire")
async def biz_hire(biz_id: str):
    eng = business_manager.get(biz_id)
    if not eng:
        return JSONResponse({"error": "not found"}, status_code=404)
    await eng.hire_team()
    return {"success": True}


@app.post("/api/business/{biz_id}/retry_plan")
async def biz_retry_plan(biz_id: str):
    eng = business_manager.get(biz_id)
    if not eng:
        return JSONResponse({"error": "not found"}, status_code=404)
    eng.state["phase"] = "drafting"
    asyncio.create_task(eng.draft_plan())
    return {"success": True}


@app.post("/api/business/{biz_id}/pause")
async def biz_pause(biz_id: str):
    eng = business_manager.get(biz_id)
    if not eng:
        return JSONResponse({"error": "not found"}, status_code=404)
    await eng.pause()
    return {"success": True}


@app.post("/api/business/{biz_id}/resume")
async def biz_resume(biz_id: str):
    eng = business_manager.get(biz_id)
    if not eng:
        return JSONResponse({"error": "not found"}, status_code=404)
    await eng.resume()
    return {"success": True}


@app.post("/api/business/{biz_id}/task")
async def biz_task_create(biz_id: str, req: BizTaskRequest):
    eng = business_manager.get(biz_id)
    if not eng:
        return JSONResponse({"error": "not found"}, status_code=404)
    agent = eng.agent(req.assignee) if req.assignee else None
    assignee = agent["name"] if agent else (
        eng.state["team"][0]["name"] if eng.state.get("team") else "")
    t = eng.add_task(req.title, req.description, assignee, req.priority,
                     source="founder")
    await eng.save()
    eng.push_state()
    return {"success": True, "task_id": t["id"]}


@app.post("/api/business/{biz_id}/agent_model")
async def biz_agent_model(biz_id: str, req: BizAgentModelRequest):
    eng = business_manager.get(biz_id)
    if not eng:
        return JSONResponse({"error": "not found"}, status_code=404)
    if req.model not in BUSINESS_MODELS + ["auto"]:
        return JSONResponse({"error": "model not allowed"}, status_code=400)
    if req.agent_id == "lead":
        eng.state["lead_model"] = req.model if req.model != "auto" else "openrouter/free"
    else:
        for a in eng.state.get("team", []):
            if a["id"] == req.agent_id:
                a["model"] = req.model
    await eng.save()
    eng.push_state()
    return {"success": True}


@app.post("/api/business/{biz_id}/inbox")
async def biz_inbox_post(biz_id: str, req: BizInboxRequest):
    eng = business_manager.get(biz_id)
    if not eng:
        return JSONResponse({"error": "not found"}, status_code=404)
    eng.post_message("founder", req.to, req.subject, req.body)
    await eng.save()
    return {"success": True}


@app.get("/api/business/{biz_id}/files")
async def biz_files(biz_id: str):
    eng = business_manager.get(biz_id)
    if not eng:
        return JSONResponse({"error": "not found"}, status_code=404)
    return {"workspace": eng.workspace(), "files": await asyncio.to_thread(eng.list_files)}


@app.get("/api/business/{biz_id}/file")
async def biz_file_read(biz_id: str, path: str):
    eng = business_manager.get(biz_id)
    if not eng:
        return JSONResponse({"error": "not found"}, status_code=404)
    ws = eng.workspace()
    full = os.path.abspath(os.path.join(ws, path))
    if not full.startswith(os.path.abspath(ws)) or not os.path.isfile(full):
        return JSONResponse({"error": "not found"}, status_code=404)
    if os.path.getsize(full) > 512 * 1024:
        return {"path": path, "binary": True, "note": "File too large to preview."}
    ext = os.path.splitext(full)[1].lower()
    if ext in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".svg"):
        with open(full, "rb") as f:
            b64 = base64.b64encode(f.read()).decode()
        mime = "image/svg+xml" if ext == ".svg" else f"image/{ext.lstrip('.')}"
        return {"path": path, "image": f"data:{mime};base64,{b64}"}
    try:
        with open(full, "r", encoding="utf-8", errors="replace") as f:
            content = f.read(200_000)
        return {"path": path, "content": content}
    except Exception as e:
        return {"path": path, "binary": True, "note": str(e)}


@app.post("/api/business/{biz_id}/finance/connect")
async def biz_finance_connect(biz_id: str, req: BizStripeRequest):
    eng = business_manager.get(biz_id)
    if not eng:
        return JSONResponse({"error": "not found"}, status_code=404)
    return await eng.stripe_connect(req.secret_key)


@app.post("/api/business/{biz_id}/finance/disconnect")
async def biz_finance_disconnect(biz_id: str):
    eng = business_manager.get(biz_id)
    if not eng:
        return JSONResponse({"error": "not found"}, status_code=404)
    await eng.stripe_disconnect()
    return {"success": True}


@app.get("/api/business/{biz_id}/finance")
async def biz_finance(biz_id: str):
    eng = business_manager.get(biz_id)
    if not eng:
        return JSONResponse({"error": "not found"}, status_code=404)
    return await eng.stripe_overview()


@app.websocket("/ws/business/{biz_id}")
async def ws_business(websocket: WebSocket, biz_id: str):
    """One socket per studio window: live events out, founder↔lead chat in."""
    await websocket.accept()
    eng = business_manager.get(biz_id)
    if not eng:
        await websocket.send_text(json.dumps({"kind": "error", "error": "Business not found"}))
        await websocket.close()
        return

    def send(data: str):
        # broadcast() is always invoked from the backend event loop
        asyncio.create_task(websocket.send_text(data))

    business_manager.subscribe(biz_id, send)
    await websocket.send_text(json.dumps(
        {"kind": "state", "state": eng.public_state()}, default=str))
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if msg.get("type") == "chat":
                text = str(msg.get("content", "")).strip()
                if not text:
                    continue

                def thinking_cb(label, detail=""):
                    asyncio.create_task(websocket.send_text(json.dumps(
                        {"kind": "lead_thinking", "label": label, "detail": detail})))

                async def _run_chat(t=text):
                    try:
                        await websocket.send_text(json.dumps({"kind": "lead_busy", "busy": True}))
                        reply = await eng.lead_chat(t, thinking_cb)
                        await websocket.send_text(json.dumps(
                            {"kind": "lead_reply", "content": reply}))
                    except Exception as e:
                        await websocket.send_text(json.dumps(
                            {"kind": "lead_reply",
                             "content": f"Engine hiccup: {str(e)[:160]} — team is still working."}))
                    finally:
                        try:
                            await websocket.send_text(json.dumps({"kind": "lead_busy", "busy": False}))
                        except Exception:
                            pass
                asyncio.create_task(_run_chat())
            elif msg.get("type") == "refresh":
                await websocket.send_text(json.dumps(
                    {"kind": "state", "state": eng.public_state()}, default=str))
    except WebSocketDisconnect:
        pass
    finally:
        business_manager.unsubscribe(biz_id, send)


# ═══════════════════════════════════════════════════════════════════════════
# MUSIC LAB — local music generation (music.html)
# ═══════════════════════════════════════════════════════════════════════════

class MusicGenerateRequest(BaseModel):
    engine: str = "sao"
    prompt: str = ""
    title: str = ""
    lyrics: str = ""
    duration: float = 11
    steps: int | None = None
    cfg: float | None = None
    seed: int | None = None
    shift: float | None = None
    bpm: int | None = None
    negative_prompt: str = ""
    sampler: str = ""
    checkpoint: str = ""
    no_offload: bool = False
    no_quant: bool = False


class MusicChatRequest(BaseModel):
    message: str
    history: list = []
    lyrics: str = ""
    prompt: str = ""
    model: str = ""


_music_ws_clients: list[WebSocket] = []


async def _music_push(payload: dict):
    """Fan a music event out to every open Music Lab window."""
    dead = []
    for ws in list(_music_ws_clients):
        try:
            await ws.send_text(json.dumps(payload, default=str))
        except Exception:
            dead.append(ws)
    for ws in dead:
        if ws in _music_ws_clients:
            _music_ws_clients.remove(ws)


def _music_job_listener(payload: dict):
    return _music_push({"kind": "job", "job": payload})


@app.get("/api/music/engines")
async def music_engines():
    from core.music_engine import engine_status
    return {"engines": engine_status()}


@app.get("/api/music/models")
async def music_models():
    """Chat models available to the Music Lab's lyric assistant."""
    from core.business_builder import BUSINESS_MODELS
    return {"models": BUSINESS_MODELS}


@app.post("/api/music/generate")
async def music_generate(req: MusicGenerateRequest):
    from core.music_engine import ENGINES, estimate_seconds, music_engine

    if req.engine not in ENGINES:
        return JSONResponse({"error": f"unknown engine '{req.engine}'"}, status_code=400)
    if len((req.prompt or "").strip()) < 3:
        return JSONResponse({"error": "Describe the music you want first."}, status_code=400)

    meta = ENGINES[req.engine]
    duration = max(meta["min_secs"], min(float(req.duration or meta["default_secs"]),
                                         meta["max_secs"]))
    slug = re.sub(r"[^a-zA-Z0-9_-]", "-", (req.title or "track")).strip("-").lower() or "track"

    job = music_engine.start(req.engine, {
        "prompt": req.prompt.strip(),
        "title": req.title or "Untitled",
        "slug": slug,
        "duration": duration,
        "lyrics": (req.lyrics or "").strip(),
        "steps": req.steps or meta["default_steps"],
        "cfg": req.cfg if req.cfg is not None else meta["default_cfg"],
        "seed": req.seed,
        "shift": req.shift,
        "bpm": req.bpm,
        "negative_prompt": req.negative_prompt,
        "sampler": req.sampler,
        "checkpoint": req.checkpoint,
        "no_offload": req.no_offload,
        "no_quant": req.no_quant,
    })
    return {"success": job.state != "error", "job": job.public(),
            "eta": estimate_seconds(req.engine, duration)}


@app.get("/api/music/job/{job_id}")
async def music_job(job_id: str):
    from core.music_engine import music_engine
    job = music_engine.jobs.get(job_id)
    if not job:
        return JSONResponse({"error": "not found"}, status_code=404)
    return job.public()


@app.post("/api/music/cancel/{job_id}")
async def music_cancel(job_id: str):
    from core.music_engine import music_engine
    return {"success": await music_engine.cancel(job_id)}


@app.get("/api/music/library")
async def music_library():
    from core.music_engine import music_engine
    return {"tracks": music_engine.library()}


@app.get("/api/music/file/{filename}")
async def serve_music(filename: str, request: Request):
    """Serve a generated track with range support so the player can scrub."""
    from core.music_engine import output_dir
    safe_name = os.path.basename(filename)
    file_path = os.path.join(output_dir(), safe_name)
    if not os.path.isfile(file_path):
        return JSONResponse({"error": "Track not found"}, status_code=404)

    ext = os.path.splitext(safe_name)[1].lower()
    content_type = {".wav": "audio/wav", ".flac": "audio/flac",
                    ".mp3": "audio/mpeg", ".ogg": "audio/ogg"}.get(ext, "audio/wav")
    file_size = os.path.getsize(file_path)
    range_header = request.headers.get("range")

    if range_header:
        try:
            parts = range_header.replace("bytes=", "").split("-")
            start = int(parts[0]) if parts[0] else 0
            end = int(parts[1]) if len(parts) > 1 and parts[1] else file_size - 1
            end = min(end, file_size - 1)
            with open(file_path, "rb") as f:
                f.seek(start)
                chunk = f.read(end - start + 1)
            return Response(content=chunk, status_code=206, media_type=content_type,
                            headers={"Content-Range": f"bytes {start}-{end}/{file_size}",
                                     "Accept-Ranges": "bytes",
                                     "Content-Length": str(len(chunk))})
        except Exception:
            pass

    with open(file_path, "rb") as f:
        data = f.read()
    return Response(content=data, media_type=content_type,
                    headers={"Accept-Ranges": "bytes", "Content-Length": str(file_size)})


@app.post("/api/music/install/{engine}")
async def music_install(engine: str):
    """Kick off the one-time engine download. Logs stream over /ws/music."""
    from core.music_engine import ENGINES, engine_installed, install_engine

    if engine not in ENGINES:
        return JSONResponse({"error": "unknown engine"}, status_code=400)
    # `engine_installed` now also requires weights, so a half-install (venv
    # present, 10GB of checkpoints missing) is resumable from this endpoint.
    if engine_installed(engine):
        return {"success": True, "already": True}

    async def run():
        async def on_log(line: str):
            await _music_push({"kind": "install", "engine": engine, "line": line})
        ok = await install_engine(engine, on_log)
        await _music_push({"kind": "install_done", "engine": engine, "ok": ok})

    asyncio.create_task(run())
    return {"success": True, "started": True}


MUSIC_CHAT_SYSTEM = (
    "You are JARVIS's music producer inside the Music Lab. You help the user shape "
    "a track and write lyrics for it. Be brief, warm and concrete — two or three "
    "sentences unless you are delivering lyrics.\n\n"
    "When the user wants lyrics (or you offer some), write ORIGINAL lyrics — never "
    "reproduce existing copyrighted songs — and wrap them in <lyrics></lyrics> tags. "
    "Inside those tags use structure labels on their own lines: [Verse], [Chorus], "
    "[Bridge], [Outro]. Put nothing else inside the tags.\n"
    "If you are suggesting a style/genre prompt for the model instead, wrap it in "
    "<prompt></prompt> tags — a single descriptive line with genre, instruments, "
    "mood, vocal type and BPM."
)


@app.post("/api/music/chat")
async def music_chat(req: MusicChatRequest):
    """The Music Lab's side-panel assistant: guidance + lyric writing."""
    from core.business_builder import BUSINESS_MODELS, chat_with_fallback

    ctx = ""
    if req.prompt:
        ctx += f"\n\n[Current style prompt in the form]: {req.prompt}"
    if req.lyrics:
        ctx += f"\n\n[Lyrics currently in the box]:\n{req.lyrics[:2000]}"

    messages = [{"role": "system", "content": MUSIC_CHAT_SYSTEM + ctx}]
    for m in (req.history or [])[-8:]:
        role = "assistant" if m.get("role") == "assistant" else "user"
        messages.append({"role": role, "content": str(m.get("content", ""))[:2000]})
    messages.append({"role": "user", "content": req.message})

    model = req.model if req.model in BUSINESS_MODELS else "openrouter/free"
    try:
        msg, used = await chat_with_fallback(model, messages,
                                             temperature=0.8, max_tokens=1400)
        text = (msg.content or "").strip()
    except Exception as e:
        return JSONResponse({"error": f"All models are busy right now ({str(e)[:120]})."},
                            status_code=503)

    lyrics = ""
    prompt_sug = ""
    m = re.search(r"<lyrics>(.*?)</lyrics>", text, re.S | re.I)
    if m:
        lyrics = m.group(1).strip()
        text = re.sub(r"<lyrics>.*?</lyrics>", "", text, flags=re.S | re.I).strip()
    m = re.search(r"<prompt>(.*?)</prompt>", text, re.S | re.I)
    if m:
        prompt_sug = m.group(1).strip()
        text = re.sub(r"<prompt>.*?</prompt>", "", text, flags=re.S | re.I).strip()

    if lyrics and not text:
        # The HUD renders an "add to lyrics" button under any reply carrying
        # lyrics — they are no longer auto-filled, so don't claim they were.
        text = "Here are the lyrics — add them to the box whenever you're ready."
    return {"reply": text, "lyrics": lyrics, "prompt": prompt_sug, "model": used}


@app.websocket("/ws/music")
async def websocket_music(websocket: WebSocket):
    """Live job progress + install logs for the Music Lab window."""
    from core.music_engine import engine_status, music_engine

    await websocket.accept()
    _music_ws_clients.append(websocket)
    # One shared listener for every window — re-subscribing per connection would
    # duplicate each progress event.
    if _music_job_listener not in music_engine._listeners:
        music_engine.subscribe(_music_job_listener)
    try:
        await websocket.send_text(json.dumps(
            {"kind": "hello", "engines": engine_status(),
             "tracks": music_engine.library()}, default=str))
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if msg.get("type") == "refresh":
                await websocket.send_text(json.dumps(
                    {"kind": "hello", "engines": engine_status(),
                     "tracks": music_engine.library()}, default=str))
    except WebSocketDisconnect:
        pass
    finally:
        if websocket in _music_ws_clients:
            _music_ws_clients.remove(websocket)
        if not _music_ws_clients:
            music_engine.unsubscribe(_music_job_listener)


_DASHBOARD_DIST = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "web_dashboard", "dist")
)
if os.path.isdir(_DASHBOARD_DIST):
    # html=True serves index.html for "/" and returns it as the SPA entry point.
    app.mount("/", StaticFiles(directory=_DASHBOARD_DIST, html=True), name="dashboard")
else:
    print(f"[JARVIS WEB] Dashboard build not found at {_DASHBOARD_DIST} — run 'npm run build' in web_dashboard/")


# Bind to loopback by default: the HUD only ever connects to 127.0.0.1, and a
# loopback bind never triggers the Windows Firewall "allow access?" prompt that
# stalled/broke the very first launch. Set JARVIS_WEB_HOST=0.0.0.0 (e.g. in
# .env) only if you need casting from another device on your network.
_WEB_HOST = os.getenv("JARVIS_WEB_HOST", "127.0.0.1")


def run_web_server():
    """Runs uvicorn in the current thread."""
    uvicorn.run(app, host=_WEB_HOST, port=5000, log_level="error")

async def start_web_server_async(orchestrator):
    """Starts the FastAPI server in an asyncio task."""
    set_orchestrator(orchestrator)
    uvicorn_config = uvicorn.Config(app, host=_WEB_HOST, port=5000, log_level="error")
    server = uvicorn.Server(uvicorn_config)
    
    # Store server on orchestrator for graceful shutdown
    orchestrator._web_server = server
    
    # We wrap the serve() in a task that catches CancelledError to avoid console noise
    async def serve_with_suppression():
        global SERVER_BIND_FAILED
        try:
            await server.serve()
        except asyncio.CancelledError:
            pass # Suppress standard uvicorn cancellation noise
        except SystemExit:
            # uvicorn sys.exit(1)s when the port is taken. Flag it so the
            # launcher fails fast with a real message instead of hanging and
            # then quietly using whatever else is listening on 5000.
            SERVER_BIND_FAILED = True
            print(f"[JARVIS WEB] Could not bind {_WEB_HOST}:5000 — "
                  "the port is already in use by another process.")
            
    asyncio.create_task(serve_with_suppression())

    # Open the web dashboard in the user's default browser once the server is
    # up. Opt out with JARVIS_OPEN_DASHBOARD=0; only fires when a built
    # dashboard actually exists so we never open a 404.
    if os.getenv("JARVIS_OPEN_DASHBOARD", "1") != "0" and os.path.isdir(_DASHBOARD_DIST):
        async def _open_dashboard():
            import webbrowser
            for _ in range(40):  # wait up to ~10s for uvicorn to bind
                await asyncio.sleep(0.25)
                if server.started:
                    break
            try:
                webbrowser.open("http://127.0.0.1:5000/")
                print("[JARVIS WEB] Dashboard opened in browser → http://127.0.0.1:5000/")
            except Exception as e:
                print(f"[JARVIS WEB] Could not open browser: {e}")
        asyncio.create_task(_open_dashboard())

    local_ip = _get_local_ip()
    print(f"[JARVIS WEB] Backend API running on port 5000")
    print(f"[JARVIS CAST] Cast available at http://{local_ip}:5000/cast/display/{{session_id}}")
