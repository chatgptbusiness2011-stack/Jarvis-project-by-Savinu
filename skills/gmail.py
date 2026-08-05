"""
JARVIS Agent — Gmail Skill
Provides Gmail functionality using Google's Gmail API with OAuth2 authentication.
Includes reading emails, sending, replying, marking, moving, and managing attachments.
"""

import asyncio
import base64
import os
import re
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from typing import List, Optional, Dict, Any
from dataclasses import dataclass

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from skills.base_skill import BaseSkill, SkillResult
from utils.logger import get_logger
import config

log = get_logger(__name__)

# Gmail API scopes
SCOPES = [
    'https://www.googleapis.com/auth/gmail.modify',
    'https://www.googleapis.com/auth/gmail.compose',
    'https://www.googleapis.com/auth/gmail.readonly',
]


@dataclass
class EmailMessage:
    """Represents an email message."""
    message_id: str
    thread_id: str
    subject: str
    sender: str
    to: str
    date: str
    snippet: str
    body: str
    labels: List[str]
    attachments: List[Dict[str, str]]


class GmailSkill(BaseSkill):
    """
    Skill for interacting with Gmail via Google's Gmail API.
    Provides OAuth2 authentication and operations for email management.
    """

    def __init__(self):
        self._service = None
        self._user_id = 'me'
        self._credentials_file = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), 
            '..', '..', 'credentials.json'
        )
        self._token_file = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            '..', '..', 'gmail_token.json'
        )

    @property
    def name(self) -> str:
        return "gmail"

    @property
    def description(self) -> str:
        return "Manage Gmail: read emails, send, reply, mark read/unread, move/label, trash, and get attachments. Requires user permission for send/delete/modify operations."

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
                            "enum": [
                                "read", "search", "send", "reply",
                                "mark_read", "mark_unread", "move",
                                "trash", "untrash", "get_attachments",
                                "create_label", "list_labels", "add_label",
                                "remove_label"
                            ],
                            "description": "The Gmail action to perform.",
                        },
                        "query": {
                            "type": "string",
                            "description": "Search query for finding emails (e.g., 'from:john@gmail.com subject:meeting').",
                        },
                        "label_ids": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "List of Gmail label IDs to filter by.",
                        },
                        "max_results": {
                            "type": "integer",
                            "description": "Maximum number of emails to return (default: 10).",
                            "minimum": 1,
                            "maximum": 100,
                        },
                        "include_body": {
                            "type": "boolean",
                            "description": "Include full email body in results (default: true).",
                        },
                        "message_id": {
                            "type": "string",
                            "description": "ID of the specific email message.",
                        },
                        "thread_id": {
                            "type": "string",
                            "description": "ID of the email thread.",
                        },
                        "to": {
                            "type": "string",
                            "description": "Recipient email address (required for send/reply).",
                        },
                        "subject": {
                            "type": "string",
                            "description": "Email subject line.",
                        },
                        "body": {
                            "type": "string",
                            "description": "Email body text (plain text).",
                        },
                        "html_body": {
                            "type": "string",
                            "description": "Email body in HTML format (optional).",
                        },
                        "cc": {
                            "type": "string",
                            "description": "CC recipients (comma-separated).",
                        },
                        "bcc": {
                            "type": "string",
                            "description": "BCC recipients (comma-separated).",
                        },
                        "label_id": {
                            "type": "string",
                            "description": "Gmail label ID for move/label/remove operations.",
                        },
                        "label_name": {
                            "type": "string",
                            "description": "Name of a new label to create.",
                        },
                        "attachment_ids": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "List of attachment IDs to download.",
                        },
                        "confirm_permission": {
                            "type": "boolean",
                            "description": "Explicit permission for send/delete/modify operations (MUST be true).",
                        },
                    },
                    "required": ["action"],
                },
            },
        }

    async def _get_credentials(self) -> Optional[Credentials]:
        """
        Obtain or refresh OAuth2 credentials.
        Returns Credentials object or None if unavailable.
        """
        creds = None

        # Load existing token
        if os.path.exists(self._token_file):
            try:
                creds = Credentials.from_authorized_user_file(self._token_file, SCOPES)
            except Exception as e:
                log.warning("Failed to load token file: %s", e)

        # Refresh or obtain new credentials
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                try:
                    creds.refresh(Request())
                except Exception as e:
                    log.error("Failed to refresh token: %s", e)
                    creds = None

            if not creds:
                log.warning("Gmail authentication required but no interactive flow available")
                log.warning("Please run manual authentication and place token at: %s", self._token_file)
                return None

            # Save the credentials
            try:
                with open(self._token_file, 'w') as token:
                    token.write(creds.to_json())
            except Exception as e:
                log.warning("Failed to save token: %s", e)

        return creds

    async def _ensure_service(self) -> bool:
        """Ensure Gmail API service is initialized."""
        if self._service is None:
            try:
                creds = await self._get_credentials()
                if not creds:
                    return False
                self._service = build('gmail', 'v1', credentials=creds, cache_discovery=False)
            except Exception as e:
                log.error("Failed to build Gmail service: %s", e)
                return False
        return True

    def _extract_headers(self, headers: List[Dict[str, str]], name: str) -> str:
        """Extract header value by name."""
        for h in headers:
            if h.get('name', '').lower() == name.lower():
                return h.get('value', '')
        return ''

    def _extract_email_data(self, msg: Dict[str, Any], include_body: bool = True) -> EmailMessage:
        """Extract relevant data from a Gmail API message."""
        payload = msg.get('payload', {})
        headers = payload.get('headers', [])

        subject = self._extract_headers(headers, 'subject')
        sender = self._extract_headers(headers, 'from')
        to = self._extract_headers(headers, 'to')
        date = self._extract_headers(headers, 'date')

        label_ids = msg.get('labelIds', [])
        label_names = []
        # We could fetch label names separately, but for now use IDs

        body = ''
        if include_body:
            body = self._get_message_body(payload)

        attachments = self._extract_attachments(payload, msg.get('id', ''))

        return EmailMessage(
            message_id=msg.get('id', ''),
            thread_id=msg.get('threadId', ''),
            subject=subject,
            sender=sender,
            to=to,
            date=date,
            snippet=msg.get('snippet', ''),
            body=body,
            labels=label_ids,
            attachments=attachments,
        )

    def _get_message_body(self, payload: Dict[str, Any]) -> str:
        """Extract message body from payload."""
        body = ''
        if 'body' in payload and 'data' in payload['body']:
            body = base64.urlsafe_b64decode(payload['body']['data']).decode('utf-8', errors='ignore')
        elif 'parts' in payload:
            for part in payload['parts']:
                if part.get('mimeType') == 'text/plain':
                    if 'body' in part and 'data' in part['body']:
                        body = base64.urlsafe_b64decode(part['body']['data']).decode('utf-8', errors='ignore')
                        break
                elif part.get('mimeType') == 'text/html':
                    if 'body' in part and 'data' in part['body']:
                        body = base64.urlsafe_b64decode(part['body']['data']).decode('utf-8', errors='ignore')
                        # Could convert HTML to plain text, but keep as is for now
                        break

        # Clean up body
        body = re.sub(r'=\n', '', body)  # Remove soft line breaks
        return body.strip()

    def _extract_attachments(self, payload: Dict[str, Any], message_id: str) -> List[Dict[str, str]]:
        """Extract attachment information from message payload."""
        attachments = []
        for part in payload.get('parts', []):
            if part.get('filename') and part.get('body', {}).get('attachmentId'):
                attachments.append({
                    'id': part['body']['attachmentId'],
                    'filename': part['filename'],
                    'mimeType': part.get('mimeType', 'application/octet-stream'),
                    'size': part.get('body', {}).get('size', 0),
                    'messageId': message_id,
                })
        return attachments

    async def _check_permission(self, action: str, confirm_permission: bool) -> tuple[bool, str]:
        """
        Check if user has given permission for sensitive operations.
        Returns (allowed, reason).
        """
        sensitive_actions = ['send', 'trash', 'untrash', 'move', 'mark_read', 'mark_unread',
                            'add_label', 'remove_label', 'create_label', 'reply']

        if action in sensitive_actions:
            if not confirm_permission:
                return (False,
                    f"⚠️ PERMISSION REQUIRED: The '{action}' action requires explicit permission. "
                    f"Please confirm this action. "
                    f"Set confirm_permission=true to proceed. "
                    f"This operation will: {'send or modify' if action in ['send', 'reply'] else 'permanently modify' if action in ['trash', 'untrash'] else 'modify labels of'} email(s).")
        return (True, '')

    async def execute(self, progress_callback=None, **kwargs) -> SkillResult:
        action = kwargs.get('action', '').lower().strip()
        confirm_permission = kwargs.get('confirm_permission', False)

        # Check permissions for sensitive operations
        if action != 'read' and action != 'search' and action != 'list_labels' and action != 'get_attachments':
            allowed, reason = await self._check_permission(action, confirm_permission)
            if not allowed:
                return SkillResult(success=False, data='', error=reason)

        # Ensure service is ready
        if not await self._ensure_service():
            return SkillResult(
                success=False,
                data='',
                error='Gmail authentication not available. Please ensure credentials.json is present and authentication has been completed.'
            )

        try:
            log.info("Executing Gmail action: %s", action)

            if action == 'read':
                return await self._action_read(**kwargs)
            elif action == 'search':
                return await self._action_search(**kwargs)
            elif action == 'send':
                return await self._action_send(**kwargs)
            elif action == 'reply':
                return await self._action_reply(**kwargs)
            elif action == 'mark_read':
                return await self._action_mark_read(**kwargs)
            elif action == 'mark_unread':
                return await self._action_mark_unread(**kwargs)
            elif action == 'trash':
                return await self._action_trash(**kwargs)
            elif action == 'untrash':
                return await self._action_untrash(**kwargs)
            elif action == 'move':
                return await self._action_move(**kwargs)
            elif action == 'get_attachments':
                return await self._action_get_attachments(**kwargs)
            elif action == 'create_label':
                return await self._action_create_label(**kwargs)
            elif action == 'list_labels':
                return await self._action_list_labels(**kwargs)
            elif action == 'add_label':
                return await self._action_add_label(**kwargs)
            elif action == 'remove_label':
                return await self._action_remove_label(**kwargs)
            else:
                return SkillResult(
                    success=False,
                    data='',
                    error=f'Unknown action: {action}'
                )

        except HttpError as e:
            error_msg = str(e)
            log.error("Gmail API error: %s", error_msg)
            return SkillResult(success=False, data='', error=f'Gmail API error: {error_msg}')
        except Exception as e:
            log.error("Gmail skill error: %s", str(e))
            return SkillResult(success=False, data='', error=str(e))

    async def _action_read(self, **kwargs) -> SkillResult:
        """Read emails from inbox or specified labels."""
        label_ids = kwargs.get('label_ids', [])
        max_results = kwargs.get('max_results', 10)
        include_body = kwargs.get('include_body', True)

        query_parts = []
        if label_ids:
            for label_id in label_ids:
                query_parts.append(f'label:{label_id}')

        query = ' '.join(query_parts) if query_parts else 'in:inbox'

        return await self._action_search(query=query, max_results=max_results, include_body=include_body)

    async def _action_search(self, **kwargs) -> SkillResult:
        """Search emails using Gmail query syntax."""
        query = kwargs.get('query', '')
        max_results = kwargs.get('max_results', 10)
        include_body = kwargs.get('include_body', True)

        try:
            results = self._service.users().messages().list(
                userId=self._user_id,
                q=query,
                maxResults=max_results
            ).execute()

            messages = results.get('messages', [])

            if not messages:
                return SkillResult(
                    success=True,
                    data=f'No emails found for query: "{query}"',
                    metadata={'count': 0, 'query': query}
                )

            email_summaries = []
            emails = []

            for msg_info in messages:
                msg = self._service.users().messages().get(
                    userId=self._user_id,
                    id=msg_info['id'],
                    format='full'
                ).execute()

                email_data = self._extract_email_data(msg, include_body=include_body)
                emails.append(email_data)

                summary = (
                    f"Subject: {email_data.subject}\n"
                    f"From: {email_data.sender}\n"
                    f"Date: {email_data.date}\n"
                    f"Snippet: {email_data.snippet}"
                )
                if email_data.attachments:
                    summary += f"\nAttachments: {len(email_data.attachments)}"
                if email_data.labels:
                    summary += f"\nLabels: {', '.join(email_data.labels)}"
                if include_body and email_data.body:
                    body_preview = email_data.body[:200] + '...' if len(email_data.body) > 200 else email_data.body
                    summary += f"\nBody: {body_preview}"

                email_summaries.append(summary)

            result_text = f"Found {len(emails)} email(s) for query: \"{query}\"\n\n"
            for i, summary in enumerate(email_summaries, 1):
                result_text += f"--- Email {i} ---\n{summary}\n\n"

            return SkillResult(
                success=True,
                data=result_text,
                metadata={
                    'count': len(emails),
                    'query': query,
                    'emails': [{
                        'id': e.message_id,
                        'subject': e.subject,
                        'sender': e.sender,
                        'date': e.date,
                        'labels': e.labels
                    } for e in emails]
                }
            )

        except Exception as e:
            log.error("Search error: %s", str(e))
            return SkillResult(success=False, data='', error=f'Search failed: {str(e)}')

    async def _action_send(self, **kwargs) -> SkillResult:
        """Send a new email."""
        to = kwargs.get('to', '')
        subject = kwargs.get('subject', '')
        body = kwargs.get('body', '')
        html_body = kwargs.get('html_body', '')
        cc = kwargs.get('cc', '')
        bcc = kwargs.get('bcc', '')

        if not to:
            return SkillResult(success=False, data='', error='Recipient (to) is required')

        try:
            message = MIMEMultipart('alternative')
            message['to'] = to
            message['subject'] = subject

            if cc:
                message['cc'] = cc
            if bcc:
                message['bcc'] = bcc

            # Create body parts
            parts = []
            if body:
                parts.append(MIMEText(body, 'plain'))
            if html_body:
                parts.append(MIMEText(html_body, 'html'))
            if not parts:
                parts.append(MIMEText('', 'plain'))

            for part in parts:
                message.attach(part)

            raw_message = base64.urlsafe_b64encode(message.as_bytes()).decode('utf-8')

            send_result = self._service.users().messages().send(
                userId=self._user_id,
                body={'raw': raw_message}
            ).execute()

            return SkillResult(
                success=True,
                data=f'Email sent successfully! Message ID: {send_result.get("id", "N/A")}\n'
                     f'To: {to}\n'
                     f'Subject: {subject}',
                metadata={'message_id': send_result.get('id')}
            )

        except Exception as e:
            log.error("Send error: %s", str(e))
            return SkillResult(success=False, data='', error=f'Failed to send email: {str(e)}')

    async def _action_reply(self, **kwargs) -> SkillResult:
        """Reply to an email."""
        message_id = kwargs.get('message_id', '')
        thread_id = kwargs.get('thread_id', '')
        body = kwargs.get('body', '')
        html_body = kwargs.get('html_body', '')

        if not message_id and not thread_id:
            return SkillResult(success=False, data='',
                             error='Either message_id or thread_id is required')
        if not body and not html_body:
            return SkillResult(success=False, data='', error='Reply body is required')

        try:
            # Get the original message
            if message_id:
                msg = self._service.users().messages().get(
                    userId=self._user_id,
                    id=message_id,
                    format='full'
                ).execute()
                thread_id = msg.get('threadId', '')
            else:
                # Get the latest message in the thread
                thread = self._service.users().threads().get(
                    userId=self._user_id,
                    id=thread_id,
                    format='full'
                ).execute()
                messages = thread.get('messages', [])
                if not messages:
                    return SkillResult(success=False, data='',
                                     error='No messages found in thread')
                msg = messages[-1]

            headers = msg['payload'].get('headers', [])
            subject = self._extract_headers(headers, 'subject')
            sender = self._extract_headers(headers, 'from')
            original_to = self._extract_headers(headers, 'to')

            # Ensure subject starts with Re:
            if not subject.lower().startswith('re:'):
                subject = 'Re: ' + subject

            # Create reply message
            reply = MIMEMultipart('alternative')
            reply['to'] = sender
            reply['subject'] = subject
            reply['In-Reply-To'] = msg.get('id', '')
            reply['References'] = msg.get('id', '')

            # Add original message as quoted text if no HTML body
            if not html_body and body:
                # Simple quoting
                quoted_body = f'{body}\n\n--- Original Message ---\n{sender}\n{subject}\n\n{self._get_message_body(msg["payload"])}'
                reply.attach(MIMEText(quoted_body, 'plain'))
            elif html_body:
                reply.attach(MIMEText(html_body, 'html'))
            else:
                reply.attach(MIMEText(body, 'plain'))

            raw_message = base64.urlsafe_b64encode(reply.as_bytes()).decode('utf-8')

            send_result = self._service.users().messages().send(
                userId=self._user_id,
                body={'raw': raw_message}
            ).execute()

            return SkillResult(
                success=True,
                data=f'Reply sent successfully! Message ID: {send_result.get("id", "N/A")}\n'
                     f'Thread ID: {thread_id}',
                metadata={
                    'message_id': send_result.get('id'),
                    'thread_id': thread_id
                }
            )

        except Exception as e:
            log.error("Reply error: %s", str(e))
            return SkillResult(success=False, data='', error=f'Failed to reply: {str(e)}')

    async def _action_mark_read(self, **kwargs) -> SkillResult:
        """Mark email(s) as read (remove UNREAD label)."""
        message_id = kwargs.get('message_id', '')
        thread_id = kwargs.get('thread_id', '')

        try:
            if thread_id:
                # Mark entire thread as read
                self._service.users().threads().modify(
                    userId=self._user_id,
                    id=thread_id,
                    body={'removeLabelIds': ['UNREAD']}
                ).execute()
                return SkillResult(
                    success=True,
                    data=f'Thread {thread_id[:20]}... marked as read'
                )
            elif message_id:
                self._service.users().messages().modify(
                    userId=self._user_id,
                    id=message_id,
                    body={'removeLabelIds': ['UNREAD']}
                ).execute()
                return SkillResult(
                    success=True,
                    data=f'Message {message_id[:20]}... marked as read'
                )
            else:
                return SkillResult(success=False, data='',
                                 error='Either message_id or thread_id is required')

        except Exception as e:
            log.error("Mark read error: %s", str(e))
            return SkillResult(success=False, data='',
                             error=f'Failed to mark as read: {str(e)}')

    async def _action_mark_unread(self, **kwargs) -> SkillResult:
        """Mark email(s) as unread (add UNREAD label)."""
        message_id = kwargs.get('message_id', '')
        thread_id = kwargs.get('thread_id', '')

        try:
            if thread_id:
                self._service.users().threads().modify(
                    userId=self._user_id,
                    id=thread_id,
                    body={'addLabelIds': ['UNREAD']}
                ).execute()
                return SkillResult(
                    success=True,
                    data=f'Thread {thread_id[:20]}... marked as unread'
                )
            elif message_id:
                self._service.users().messages().modify(
                    userId=self._user_id,
                    id=message_id,
                    body={'addLabelIds': ['UNREAD']}
                ).execute()
                return SkillResult(
                    success=True,
                    data=f'Message {message_id[:20]}... marked as unread'
                )
            else:
                return SkillResult(success=False, data='',
                                 error='Either message_id or thread_id is required')

        except Exception as e:
            log.error("Mark unread error: %s", str(e))
            return SkillResult(success=False, data='',
                             error=f'Failed to mark as unread: {str(e)}')

    async def _action_trash(self, **kwargs) -> SkillResult:
        """Move email(s) to trash."""
        message_id = kwargs.get('message_id', '')
        thread_id = kwargs.get('thread_id', '')

        try:
            if thread_id:
                self._service.users().threads().trash(
                    userId=self._user_id,
                    id=thread_id
                ).execute()
                return SkillResult(
                    success=True,
                    data=f'Thread {thread_id[:20]}... moved to trash'
                )
            elif message_id:
                self._service.users().messages().trash(
                    userId=self._user_id,
                    id=message_id
                ).execute()
                return SkillResult(
                    success=True,
                    data=f'Message {message_id[:20]}... moved to trash'
                )
            else:
                return SkillResult(success=False, data='',
                                 error='Either message_id or thread_id is required')

        except Exception as e:
            log.error("Trash error: %s", str(e))
            return SkillResult(success=False, data='',
                             error=f'Failed to trash: {str(e)}')

    async def _action_untrash(self, **kwargs) -> SkillResult:
        """Restore email(s) from trash."""
        message_id = kwargs.get('message_id', '')
        thread_id = kwargs.get('thread_id', '')

        try:
            if thread_id:
                self._service.users().threads().untrash(
                    userId=self._user_id,
                    id=thread_id
                ).execute()
                return SkillResult(
                    success=True,
                    data=f'Thread {thread_id[:20]}... restored from trash'
                )
            elif message_id:
                self._service.users().messages().untrash(
                    userId=self._user_id,
                    id=message_id
                ).execute()
                return SkillResult(
                    success=True,
                    data=f'Message {message_id[:20]}... restored from trash'
                )
            else:
                return SkillResult(success=False, data='',
                                 error='Either message_id or thread_id is required')

        except Exception as e:
            log.error("Untrash error: %s", str(e))
            return SkillResult(success=False, data='',
                             error=f'Failed to restore from trash: {str(e)}')

    async def _action_move(self, **kwargs) -> SkillResult:
        """Move/label email(s)."""
        message_id = kwargs.get('message_id', '')
        thread_id = kwargs.get('thread_id', '')
        label_id = kwargs.get('label_id', '')

        if not label_id:
            return SkillResult(success=False, data='', error='label_id is required')

        try:
            if thread_id:
                self._service.users().threads().modify(
                    userId=self._user_id,
                    id=thread_id,
                    body={'addLabelIds': [label_id]}
                ).execute()
                return SkillResult(
                    success=True,
                    data=f'Thread {thread_id[:20]}... labeled with {label_id}'
                )
            elif message_id:
                self._service.users().messages().modify(
                    userId=self._user_id,
                    id=message_id,
                    body={'addLabelIds': [label_id]}
                ).execute()
                return SkillResult(
                    success=True,
                    data=f'Message {message_id[:20]}... labeled with {label_id}'
                )
            else:
                return SkillResult(success=False, data='',
                                 error='Either message_id or thread_id is required')

        except Exception as e:
            log.error("Move/label error: %s", str(e))
            return SkillResult(success=False, data='',
                             error=f'Failed to move/label: {str(e)}')

    async def _action_get_attachments(self, **kwargs) -> SkillResult:
        """Get attachment(s) from an email."""
        message_id = kwargs.get('message_id', '')
        attachment_ids = kwargs.get('attachment_ids', [])

        if not message_id:
            return SkillResult(success=False, data='', error='message_id is required')

        try:
            msg = self._service.users().messages().get(
                userId=self._user_id,
                id=message_id,
                format='full'
            ).execute()

            payload = msg.get('payload', {})
            all_attachments = self._extract_attachments(payload, message_id)

            if attachment_ids:
                selected = [a for a in all_attachments if a['id'] in attachment_ids]
            else:
                selected = all_attachments

            if not selected:
                return SkillResult(
                    success=True,
                    data=f'No attachments found{(" matching the specified IDs" if attachment_ids else "")}',
                    metadata={'attachments': []}
                )

            attachment_details = []
            for att in selected:
                try:
                    att_res = self._service.users().messages().attachments().get(
                        userId=self._user_id,
                        messageId=message_id,
                        id=att['id']
                    ).execute()

                    file_data = base64.urlsafe_b64decode(att_res['data'])
                    # Save to file
                    safe_filename = re.sub(r'[^\w\d\._-]', '_', att['filename'])
                    filepath = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', safe_filename)

                    with open(filepath, 'wb') as f:
                        f.write(file_data)

                    attachment_details.append({
                        'filename': att['filename'],
                        'size': len(file_data),
                        'mimeType': att['mimeType'],
                        'saved_path': filepath
                    })
                    log.info("Saved attachment: %s", filepath)

                except Exception as e:
                    log.error("Failed to download attachment %s: %s", att['id'], e)
                    attachment_details.append({
                        'filename': att['filename'],
                        'error': str(e)
                    })

            result_text = f'Found {len(selected)} attachment(s) from message {message_id[:20]}...\n'
            for att in attachment_details:
                if 'error' in att:
                    result_text += f"  - {att['filename']}: ERROR - {att['error']}\n"
                else:
                    result_text += f"  - {att['filename']} ({att['size']} bytes) -> {att['saved_path']}\n"

            return SkillResult(
                success=True,
                data=result_text,
                metadata={'attachments': attachment_details}
            )

        except Exception as e:
            log.error("Get attachments error: %s", str(e))
            return SkillResult(success=False, data='',
                             error=f'Failed to get attachments: {str(e)}')

    async def _action_create_label(self, **kwargs) -> SkillResult:
        """Create a new Gmail label."""
        label_name = kwargs.get('label_name', '').strip()

        if not label_name:
            return SkillResult(success=False, data='', error='label_name is required')

        try:
            label_body = {
                'name': label_name,
                'labelListVisibility': 'labelShow',
                'messageListVisibility': 'show'
            }

            result = self._service.users().labels().create(
                userId=self._user_id,
                body=label_body
            ).execute()

            return SkillResult(
                success=True,
                data=f'Label "{label_name}" created successfully (ID: {result.get("id", "N/A")})',
                metadata={'label_id': result.get('id'), 'label_name': label_name}
            )

        except Exception as e:
            log.error("Create label error: %s", str(e))
            return SkillResult(success=False, data='',
                             error=f'Failed to create label: {str(e)}')

    async def _action_list_labels(self, **kwargs) -> SkillResult:
        """List all Gmail labels."""
        try:
            results = self._service.users().labels().list(
                userId=self._user_id
            ).execute()

            labels = results.get('labels', [])

            if not labels:
                return SkillResult(success=True, data='No labels found')

            result_text = f'Found {len(labels)} label(s):\n\n'
            for label in labels:
                result_text += f"  {label.get('name', 'Unknown')} (ID: {label.get('id', 'N/A')}, type: {label.get('type', 'N/A')})\n"

            return SkillResult(
                success=True,
                data=result_text,
                metadata={'labels': [{'id': l['id'], 'name': l['name']} for l in labels]}
            )

        except Exception as e:
            log.error("List labels error: %s", str(e))
            return SkillResult(success=False, data='',
                             error=f'Failed to list labels: {str(e)}')

    async def _action_add_label(self, **kwargs) -> SkillResult:
        """Add label to email(s). Alias for move."""
        return await self._action_move(**kwargs)

    async def _action_remove_label(self, **kwargs) -> SkillResult:
        """Remove label from email(s)."""
        message_id = kwargs.get('message_id', '')
        thread_id = kwargs.get('thread_id', '')
        label_id = kwargs.get('label_id', '')

        if not label_id:
            return SkillResult(success=False, data='', error='label_id is required')

        try:
            if thread_id:
                self._service.users().threads().modify(
                    userId=self._user_id,
                    id=thread_id,
                    body={'removeLabelIds': [label_id]}
                ).execute()
                return SkillResult(
                    success=True,
                    data=f'Label {label_id} removed from thread {thread_id[:20]}...'
                )
            elif message_id:
                self._service.users().messages().modify(
                    userId=self._user_id,
                    id=message_id,
                    body={'removeLabelIds': [label_id]}
                ).execute()
                return SkillResult(
                    success=True,
                    data=f'Label {label_id} removed from message {message_id[:20]}...'
                )
            else:
                return SkillResult(success=False, data='',
                                 error='Either message_id or thread_id is required')

        except Exception as e:
            log.error("Remove label error: %s", str(e))
            return SkillResult(success=False, data='',
                             error=f'Failed to remove label: {str(e)}')

    async def cleanup(self):
        """Cleanup resources."""
        self._service = None