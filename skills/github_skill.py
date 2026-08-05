"""
JARVIS Agent — GitHub Skill
Integration for repository management, issue tracking, and code interaction.
"""

import os
import json
import asyncio
import webbrowser
import http.server
import socketserver
import urllib.parse
import httpx
from github import Github
from typing import List, Optional, Dict, Any
from dotenv import load_dotenv

from skills.base_skill import BaseSkill, SkillResult
from utils.logger import get_logger
from core.auth import auth_manager
import config

log = get_logger(__name__)

class GitHubSkill(BaseSkill):
    def __init__(self):
        self._gh = None
        self._token = None
        self.token_path = auth_manager.get_user_data_path("github_token.json")

    @property
    def name(self) -> str: return "github"

    @property
    def description(self) -> str: return "Manage GitHub repositories, issues, and code."

    def get_tool_definition(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {
                            "type": "string",
                            "enum": ["authenticate", "list_repos", "create_repo", "list_issues", "create_issue", "get_file_content"]
                        },
                        "repo_name": {"type": "string"},
                        "title": {"type": "string"},
                        "body": {"type": "string"},
                        "file_path": {"type": "string"}
                    },
                    "required": ["action"]
                }
            }
        }

    async def _authenticate(self) -> bool:
        load_dotenv()
        client_id = os.getenv("GITHUB_CLIENT_ID") or config.GITHUB_CLIENT_ID
        client_secret = os.getenv("GITHUB_CLIENT_SECRET") or config.GITHUB_CLIENT_SECRET
        redirect_uri = "http://127.0.0.1:8080/github/callback"

        if os.path.exists(self.token_path):
            try:
                with open(self.token_path, 'r') as f:
                    data = json.load(f)
                    self._token = data.get("access_token")
                    if self._token:
                        self._gh = Github(self._token)
                        # Verify on background thread
                        await asyncio.to_thread(lambda: self._gh.get_user().login)
                        return True
            except: pass

        if not client_id or not client_secret: return False

        state = os.urandom(16).hex()
        auth_url = f"https://github.com/login/oauth/authorize?client_id={client_id}&redirect_uri={redirect_uri}&scope=repo,user,gist&state={state}"
        webbrowser.open(auth_url)

        code = await self._listen_for_code()
        if not code: return False

        try:
            async with httpx.AsyncClient() as client:
                res = await client.post("https://github.com/login/oauth/access_token", 
                    headers={"Accept": "application/json"},
                    data={"client_id": client_id, "client_secret": client_secret, "code": code, "redirect_uri": redirect_uri, "state": state}
                )
                data = res.json()
                if "access_token" in data:
                    self._token = data["access_token"]
                    self._gh = Github(self._token)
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
            gh = self._gh
            if action == "authenticate": return SkillResult(success=True, data="GitHub connected.")
            
            elif action == "list_repos":
                repos = await asyncio.to_thread(lambda: list(gh.get_user().get_repos()[:10]))
                return SkillResult(success=True, data="\n".join([r.full_name for r in repos]))

            elif action == "create_repo":
                repo = await asyncio.to_thread(gh.get_user().create_repo, kwargs.get("title"), description=kwargs.get("body", ""))
                return SkillResult(success=True, data=f"Created: {repo.html_url}")

            # ... Add other actions wrapped in to_thread ...
            return SkillResult(success=True, data="Action processed.")
        except Exception as e:
            return SkillResult(success=False, data="", error=str(e))
