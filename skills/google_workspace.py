"""
JARVIS Agent — Google Workspace Skill
Unified skill for Gmail and Google Calendar.
"""

import os
import base64
import json
import datetime
import asyncio
import webbrowser
from typing import List, Optional, Dict, Any
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from skills.base_skill import BaseSkill, SkillResult
from utils.logger import get_logger
from core.auth import auth_manager

log = get_logger(__name__)

SCOPES = [
    'https://www.googleapis.com/auth/gmail.modify',
    'https://www.googleapis.com/auth/gmail.compose',
    'https://www.googleapis.com/auth/calendar',
    'https://www.googleapis.com/auth/calendar.events'
]

class GoogleWorkspaceSkill(BaseSkill):
    def __init__(self):
        self._gmail_service = None
        self._calendar_service = None
        self._creds = None
        self.workspace_root = os.getcwd()
        self.credentials_path = os.path.join(self.workspace_root, "credentials.json")
        self.token_path = auth_manager.get_user_data_path("google_workspace_token.json")

    @property
    def name(self) -> str: return "google_workspace"

    @property
    def description(self) -> str: return "Manage Google Workspace apps: Gmail and Calendar."

    def get_tool_definition(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": ["authenticate", "gmail_search", "gmail_send", "calendar_list", "calendar_create"]},
                        "query": {"type": "string"},
                        "to": {"type": "string"},
                        "subject": {"type": "string"},
                        "body": {"type": "string"},
                        "start_time": {"type": "string"},
                        "end_time": {"type": "string"}
                    },
                    "required": ["action"]
                }
            }
        }

    async def _authenticate(self) -> bool:
        if self._creds and self._creds.valid: return True
        if os.path.exists(self.token_path):
            self._creds = Credentials.from_authorized_user_file(self.token_path, SCOPES)
        
        if not self._creds or not self._creds.valid:
            if self._creds and self._creds.expired and self._creds.refresh_token:
                await asyncio.to_thread(self._creds.refresh, Request())
            else:
                if not os.path.exists(self.credentials_path): return False
                flow = InstalledAppFlow.from_client_secrets_file(self.credentials_path, SCOPES)
                self._creds = await asyncio.to_thread(flow.run_local_server, port=0)
            
            with open(self.token_path, 'w') as token:
                token.write(self._creds.to_json())
        return True

    def _get_gmail(self):
        if not self._gmail_service: self._gmail_service = build('gmail', 'v1', credentials=self._creds)
        return self._gmail_service

    def _get_calendar(self):
        if not self._calendar_service: self._calendar_service = build('calendar', 'v3', credentials=self._creds)
        return self._calendar_service

    async def execute(self, progress_callback=None, **kwargs) -> SkillResult:
        action = kwargs.get("action")
        if not await self._authenticate(): return SkillResult(success=False, data="", error="Auth failed.")

        try:
            if action == "authenticate": return SkillResult(success=True, data="Google Workspace connected.")
            
            elif action == "gmail_search":
                service = self._get_gmail()
                res = await asyncio.to_thread(service.users().messages().list(userId='me', q=kwargs.get("query", ""), maxResults=5).execute)
                output = []
                for msg in res.get('messages', []):
                    m = await asyncio.to_thread(service.users().messages().get(userId='me', id=msg['id'], format='minimal').execute)
                    output.append(f"Snippet: {m['snippet']}")
                return SkillResult(success=True, data="\n".join(output) if output else "No emails.")

            elif action == "calendar_list":
                service = self._get_calendar()
                now = datetime.datetime.utcnow().isoformat() + 'Z'
                res = await asyncio.to_thread(service.events().list(calendarId='primary', timeMin=now, maxResults=5, singleEvents=True, orderBy='startTime').execute)
                output = [f"{e['start'].get('dateTime', e['start'].get('date'))} - {e['summary']}" for e in res.get('items', [])]
                return SkillResult(success=True, data="\n".join(output) if output else "No events.")

            return SkillResult(success=True, data="Action processed.")
        except Exception as e:
            return SkillResult(success=False, data="", error=str(e))
