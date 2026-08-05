"""
JARVIS Agent — Notion Skill
Integration for Notion database management and document creation.
"""

import os
import json
import asyncio
import webbrowser
import http.server
import socketserver
import urllib.parse
import httpx
import base64
from typing import List, Optional, Dict, Any
from dotenv import load_dotenv
from notion_client import Client
from notion_client.errors import APIResponseError

from skills.base_skill import BaseSkill, SkillResult
from utils.logger import get_logger
from core.auth import auth_manager
import config

log = get_logger(__name__)

class NotionSkill(BaseSkill):
    def __init__(self):
        self._client = None
        self._token = None
        self.token_path = auth_manager.get_user_data_path("notion_token.json")

    @property
    def name(self) -> str: return "notion"

    @property
    def description(self) -> str: return "Manage Notion: create pages, query databases, and search."

    def get_tool_definition(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": ["authenticate", "create_page", "query_database", "append_block", "search"]},
                        "database_id": {"type": "string"},
                        "page_id": {"type": "string"},
                        "title": {"type": "string"},
                        "content": {"type": "string"},
                        "query": {"type": "string"}
                    },
                    "required": ["action"]
                }
            }
        }

    async def _authenticate(self) -> bool:
        load_dotenv()
        client_id = os.getenv("NOTION_CLIENT_ID") or config.NOTION_CLIENT_ID
        client_secret = os.getenv("NOTION_CLIENT_SECRET") or config.NOTION_CLIENT_SECRET

        if os.path.exists(self.token_path):
            try:
                with open(self.token_path, 'r') as f:
                    data = json.load(f)
                    self._token = data.get("access_token")
                    if self._token:
                        self._client = Client(auth=self._token)
                        # Verify on background thread
                        await asyncio.to_thread(self._client.search, page_size=1)
                        return True
            except: pass

        if not client_id or not client_secret: return False

        state = os.urandom(16).hex()
        redirect_uri = "http://127.0.0.1:8080/notion/callback"
        auth_url = f"https://api.notion.com/v1/oauth/authorize?client_id={client_id}&redirect_uri={redirect_uri}&response_type=code&owner=user&state={state}"
        
        webbrowser.open(auth_url)
        code = await self._listen_for_code()
        if not code: return False

        try:
            auth_str = f"{client_id}:{client_secret}"
            encoded_auth = base64.b64encode(auth_str.encode()).decode()
            async with httpx.AsyncClient() as client:
                res = await client.post("https://api.notion.com/v1/oauth/token",
                    headers={"Authorization": f"Basic {encoded_auth}", "Content-Type": "application/json", "Notion-Version": "2022-06-28"},
                    json={"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri}
                )
                if res.status_code == 200:
                    data = res.json()
                    self._token = data.get("access_token")
                    self._client = Client(auth=self._token)
                    with open(self.token_path, 'w') as f: json.dump(data, f)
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
            if action == "authenticate": return SkillResult(success=True, data="Notion connected.")
            
            elif action == "search":
                res = await asyncio.to_thread(cl.search, query=kwargs.get("query", ""), page_size=5)
                output = []
                for r in res.get("results", []):
                    output.append(f"[{r['object'].upper()}] (ID: {r['id']})")
                return SkillResult(success=True, data="\n".join(output))

            elif action == "create_page":
                res = await asyncio.to_thread(cl.pages.create, parent={"database_id": kwargs.get("database_id")}, 
                    properties={"Name": {"title": [{"text": {"content": kwargs.get("title", "New Page")}}]}})
                return SkillResult(success=True, data=f"Created: {res['url']}")

            return SkillResult(success=True, data="Action complete.")
        except Exception as e:
            return SkillResult(success=False, data="", error=str(e))
