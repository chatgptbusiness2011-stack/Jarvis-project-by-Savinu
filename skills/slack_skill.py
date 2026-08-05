"""
JARVIS Agent — Slack Skill
Integration for Slack communication and information retrieval.
"""

import os
import json
import asyncio
import webbrowser
import http.server
import socketserver
import urllib.parse
from typing import List, Optional, Dict, Any
from dotenv import load_dotenv

from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from skills.base_skill import BaseSkill, SkillResult
from utils.logger import get_logger
from core.auth import auth_manager
import config

log = get_logger(__name__)

BOT_SCOPES = ["chat:write", "channels:read", "groups:read", "im:read", "mpim:read", "users:read"]
USER_SCOPES = ["search:read", "files:read", "channels:read", "groups:read", "im:read", "mpim:read", "chat:write"]

class SlackSkill(BaseSkill):
    def __init__(self):
        self._client = None
        self._token = None
        self.token_path = auth_manager.get_user_data_path("slack_token.json")

    @property
    def name(self) -> str: return "slack"

    @property
    def description(self) -> str: return "Interact with Slack: send messages, search, and manage channels."

    def get_tool_definition(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": ["authenticate", "send_message", "search_messages", "list_channels", "get_history", "find_user"]},
                        "channel": {"type": "string"},
                        "text": {"type": "string"},
                        "query": {"type": "string"},
                        "limit": {"type": "integer", "default": 10}
                    },
                    "required": ["action"]
                }
            }
        }

    async def _authenticate(self) -> bool:
        load_dotenv()
        client_id = os.getenv("SLACK_CLIENT_ID") or config.SLACK_CLIENT_ID
        client_secret = os.getenv("SLACK_CLIENT_SECRET") or config.SLACK_CLIENT_SECRET

        if os.path.exists(self.token_path):
            try:
                with open(self.token_path, 'r') as f:
                    data = json.load(f)
                    self._token = data.get("access_token")
                    if self._token:
                        self._client = WebClient(token=self._token)
                        await asyncio.to_thread(self._client.auth_test)
                        return True
            except: pass

        if not client_id or not client_secret: return False

        state = os.urandom(16).hex()
        redirect_uri = "http://127.0.0.1:8080/slack/callback"
        auth_url = f"https://slack.com/oauth/v2/authorize?client_id={client_id}&scope={','.join(BOT_SCOPES)}&user_scope={','.join(USER_SCOPES)}&redirect_uri={redirect_uri}&state={state}"
        
        webbrowser.open(auth_url)
        code = await self._listen_for_code()
        if not code: return False

        try:
            res = await asyncio.to_thread(WebClient().oauth_v2_access, client_id=client_id, client_secret=client_secret, code=code, redirect_uri=redirect_uri)
            if res["ok"]:
                token = res.get("authed_user", {}).get("access_token") or res.get("access_token")
                self._token = token
                self._client = WebClient(token=self._token)
                with open(self.token_path, 'w') as f: json.dump({"access_token": token}, f)
                return True
        except: pass
        return False

    async def _listen_for_code(self) -> Optional[str]:
        code = None
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                nonlocal code
                query = urllib.parse.urlparse(self.path).query
                code = urllib.parse.parse_qs(query).get("code", [None])[0]
                self.send_response(200); self.end_headers(); self.wfile.write(b"Success.")
            def log_message(self, *args): pass
        server = socketserver.TCPServer(("127.0.0.1", 8080), Handler)
        for _ in range(600):
            server.handle_request(); await asyncio.sleep(0.1)
            if code: break
        server.server_close()
        return code

    async def execute(self, progress_callback=None, **kwargs) -> SkillResult:
        action = kwargs.get("action")
        if not await self._authenticate(): return SkillResult(success=False, data="", error="Auth failed.")

        try:
            cl = self._client
            if action == "authenticate": return SkillResult(success=True, data="Slack connected.")
            
            elif action == "send_message":
                await asyncio.to_thread(cl.chat_postMessage, channel=kwargs.get("channel"), text=kwargs.get("text"))
                return SkillResult(success=True, data="Message sent.")

            elif action == "search_messages":
                res = await asyncio.to_thread(cl.search_messages, query=kwargs.get("query"), count=kwargs.get("limit", 5))
                matches = res.get("messages", {}).get("matches", [])
                output = [f"[{m['channel']['name']}] {m['username']}: {m['text']}" for m in matches]
                return SkillResult(success=True, data="\n".join(output))

            elif action == "list_channels":
                res = await asyncio.to_thread(cl.conversations_list, types="public_channel,private_channel")
                output = [f"{c['name']} (ID: {c['id']})" for c in res.get("channels", [])]
                return SkillResult(success=True, data="\n".join(output))

            return SkillResult(success=True, data="Action complete.")
        except Exception as e:
            return SkillResult(success=False, data="", error=str(e))
