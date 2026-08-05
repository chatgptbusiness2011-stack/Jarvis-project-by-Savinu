"""
JARVIS Agent — WhatsApp bridge (Neonize / whatsmeow, user-level session)

Pairing is QR based: the code is pushed straight to the Connectors HUD as a
data: URI, refreshed every time WhatsApp rotates it, so the user never has to
go hunting for a PNG on disk.

Once paired, JARVIS answers:
  • direct messages from other people
  • messages you send to *yourself* ("Message yourself" / Note to Self) —
    which is the main way to talk to JARVIS from your own phone
"""

import asyncio
import base64
import io
import os
import time

import segno
from neonize.aioze.client import NewAClient
from neonize.aioze.events import (
    ConnectedEv,
    DisconnectedEv,
    LoggedOutEv,
    MessageEv,
    PairStatusEv,
)
from neonize.utils.jid import JIDToNonAD, build_jid

from utils.logger import get_logger
import config

log = get_logger(__name__)

# WhatsApp rotates the pairing code; the first one lives ~60s, refreshes ~20s.
_QR_TTL = 60

# Ignore anything older than this on connect — whatsmeow replays offline
# history when a session resumes, and we must not answer week-old messages.
_MAX_MESSAGE_AGE = 90


class WhatsAppIntegration:
    """WhatsApp integration for JARVIS using Neonize (user session)."""

    def __init__(self, orchestrator):
        self.orchestrator = orchestrator
        db_path = config.WHATSAPP_DB_PATH
        os.makedirs(os.path.dirname(db_path), exist_ok=True)

        self.client = NewAClient(db_path)
        self.is_running = False
        self.qr_code_path = os.path.join(os.path.dirname(db_path), "whatsapp_qr.png")

        self._my_user = ""          # own phone number, no server/device suffix
        self._sent_ids: set[str] = set()   # our own outgoing message ids (echo guard)
        self._started_at = 0.0
        self._setup_events()

    # ── state reporting ──────────────────────────────────────────────────
    def _report(self, **kwargs):
        mgr = getattr(self.orchestrator, "connectors", None)
        if mgr:
            mgr.report("whatsapp", **kwargs)

    @property
    def logged_in(self) -> bool:
        try:
            return bool(self.client.is_logged_in)
        except Exception:
            return False

    # ── events ───────────────────────────────────────────────────────────
    def _setup_events(self):
        client = self.client

        # Raw QR callback — whatsmeow calls this with the *current* code each
        # time it rotates. Registering it also replaces neonize's default
        # handler, which prints block characters straight to stdout and blows
        # up on a Windows cp1252 console.
        client.event.qr(self._on_qr)

        @client.event(ConnectedEv)
        async def on_connected(cl: NewAClient, _: ConnectedEv):
            self.is_running = True
            log.info("[bold green]WhatsApp connected[/bold green]")
            self._report(state="connected", detail="Linked and listening", error="")
            asyncio.create_task(self._resolve_account())

        @client.event(PairStatusEv)
        async def on_pair(cl: NewAClient, ev: PairStatusEv):
            # Fired right after a QR scan completes.
            err = getattr(ev, "Error", "") or ""
            if err:
                log.error("WhatsApp pairing failed: %s", err)
                self._report(state="error", detail="Pairing failed", error=str(err))
                return
            try:
                self._my_user = str(ev.ID.User)
            except Exception:
                pass
            log.info("[bold green]WhatsApp paired: %s[/bold green]", self._my_user or "?")
            self._report(state="connected", detail="Paired — linked and listening",
                         error="", account=self._my_user)

        @client.event(LoggedOutEv)
        async def on_logged_out(cl: NewAClient, ev: LoggedOutEv):
            self.is_running = False
            reason = getattr(ev, "Reason", "")
            log.warning("WhatsApp logged out (reason=%s)", reason)
            self._report(
                state="error", detail="Logged out",
                error="WhatsApp unlinked this device. Press RESET to scan a new QR code.",
            )

        @client.event(DisconnectedEv)
        async def on_disconnected(cl: NewAClient, _: DisconnectedEv):
            # whatsmeow reconnects on its own; only report if we were live.
            if self.is_running:
                self._report(state="connecting", detail="Reconnecting…")

        @client.event(MessageEv)
        async def on_message(cl: NewAClient, message: MessageEv):
            # Never let a handler exception kill the receive loop.
            try:
                await self._handle_message(cl, message)
            except Exception as e:
                log.error("WhatsApp message handler error: %s", e, exc_info=True)

    async def _on_qr(self, _client: NewAClient, qr_data: bytes):
        """A fresh pairing code arrived — render it and push it to the HUD."""
        try:
            code = qr_data.decode() if isinstance(qr_data, (bytes, bytearray)) else str(qr_data)
            if not code:
                return

            qr = segno.make_qr(code)

            # In-memory PNG → data URI for the HUD.
            buf = io.BytesIO()
            qr.save(buf, kind="png", scale=8, border=2, dark="#000000", light="#ffffff")
            data_uri = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()

            # Keep the on-disk copy too, for anyone using the old flow.
            try:
                qr.save(self.qr_code_path, scale=10, border=2)
            except Exception:
                pass

            log.info("[bold yellow]WhatsApp QR code ready — scan it in the Connectors panel[/bold yellow]")
            self._report(
                state="awaiting_qr",
                detail="Scan with WhatsApp → Settings → Linked devices → Link a device",
                error="",
                qr=data_uri,
                qr_ttl=_QR_TTL,
            )
        except Exception as e:
            log.error("Failed to render WhatsApp QR: %s", e)
            self._report(state="error", detail="QR render failed", error=str(e))

    async def _resolve_account(self):
        """Learn our own number so self-chat detection works."""
        for _ in range(5):
            await asyncio.sleep(1.0)
            try:
                me = await self.client.get_me()
                if me and me.JID:
                    self._my_user = str(me.JID.User)
                    log.info("[bold green]WhatsApp account: %s[/bold green]", self._my_user)
                    self._report(account=self._my_user, state="connected",
                                 detail=f"Linked as +{self._my_user}", error="")
                    return
            except Exception:
                continue

    # ── message handling ─────────────────────────────────────────────────
    async def _handle_message(self, client: NewAClient, message: MessageEv):
        text = self._extract_text(message)
        if not text.strip():
            return

        info = message.Info
        source = info.MessageSource           # IsFromMe/Chat/Sender live HERE, not on Info
        msg_id = str(info.ID)

        # Our own outgoing reply comes straight back as an event — drop it,
        # otherwise self-chat turns into an infinite JARVIS-talks-to-itself loop.
        if msg_id in self._sent_ids:
            self._sent_ids.discard(msg_id)
            return

        # Skip replayed history from before this session came up.
        ts = int(getattr(info, "Timestamp", 0) or 0)
        now = time.time()
        if ts and ts < now - _MAX_MESSAGE_AGE:
            return
        if ts and self._started_at and ts < self._started_at - 5:
            return

        if source.IsGroup or "g.us" in str(source.Chat.Server):
            return  # DMs only for now

        chat = JIDToNonAD(source.Chat)       # strip the device suffix
        is_from_me = bool(source.IsFromMe)

        if is_from_me:
            # Only answer when you message *yourself* (Note to Self). Anything
            # else you type from your phone is a real conversation — stay out.
            my_user = self._my_user or await self._my_user_lazy()
            if not my_user or str(chat.User) != my_user:
                return
            chat = build_jid(my_user)

        log.info("WhatsApp ← %s: %s", chat.User, text[:60])
        self._report(detail=f"Handling message from +{chat.User}…")

        # Typing indicator while the brain works — best effort.
        try:
            from neonize.utils.enum import ChatPresence, ChatPresenceMedia
            await client.send_chat_presence(
                chat, ChatPresence.CHAT_PRESENCE_COMPOSING,
                ChatPresenceMedia.CHAT_PRESENCE_MEDIA_TEXT,
            )
        except Exception:
            pass

        try:
            reply = await self.orchestrator._process_message(text)
        except Exception as e:
            log.error("WhatsApp brain error: %s", e, exc_info=True)
            reply = f"I hit an error processing that, Sir: {e}"

        if not reply or not str(reply).strip():
            reply = "I processed that, Sir, but there was nothing to report."

        await self._send(client, chat, str(reply))
        self._report(state="connected", detail=f"Replied to +{chat.User}", error="")

    async def _send(self, client: NewAClient, chat, text: str):
        """Send a reply, chunked to WhatsApp's limit, remembering our own ids."""
        CHUNK = 4000
        chunks = [text[i:i + CHUNK] for i in range(0, len(text), CHUNK)] or [text]
        for chunk in chunks:
            try:
                # send_message needs a JID protobuf — passing the string form
                # raises AttributeError and the reply silently never goes out.
                resp = await client.send_message(chat, chunk)
                mid = str(getattr(resp, "ID", "") or "")
                if mid:
                    self._sent_ids.add(mid)
                    if len(self._sent_ids) > 200:
                        self._sent_ids = set(list(self._sent_ids)[-100:])
            except Exception as e:
                log.error("WhatsApp send failed: %s", e, exc_info=True)
                self._report(state="error", detail="Send failed", error=str(e))
                return

    async def _my_user_lazy(self) -> str:
        if self._my_user:
            return self._my_user
        try:
            me = await self.client.get_me()
            if me and me.JID:
                self._my_user = str(me.JID.User)
        except Exception:
            pass
        return self._my_user

    @staticmethod
    def _extract_text(message: MessageEv) -> str:
        m = message.Message
        if m.conversation:
            return m.conversation
        if m.extendedTextMessage and m.extendedTextMessage.text:
            return m.extendedTextMessage.text
        for attr in ("imageMessage", "videoMessage", "documentMessage"):
            sub = getattr(m, attr, None)
            if sub is not None and getattr(sub, "caption", ""):
                return sub.caption
        return ""

    # ── lifecycle ────────────────────────────────────────────────────────
    async def start(self):
        if self.is_running:
            return
        log.info("Starting WhatsApp integration…")
        self._started_at = time.time()
        self._report(state="connecting", detail="Connecting to WhatsApp…", error="")
        try:
            # connect() hands back the background task immediately; it does not
            # block the caller.
            await self.client.connect()
            self.is_running = True

            # Give the handshake a moment, then say what actually happened
            # instead of leaving the panel on "connecting" forever.
            asyncio.create_task(self._watch_handshake())
        except Exception as e:
            self.is_running = False
            log.error("WhatsApp start error: %s", e, exc_info=True)
            self._report(state="error", detail="Could not start", error=str(e))

    async def _watch_handshake(self):
        """If nothing happens within 25s, tell the user rather than hang."""
        for _ in range(50):
            await asyncio.sleep(0.5)
            mgr = getattr(self.orchestrator, "connectors", None)
            if not mgr:
                return
            state = mgr._state["whatsapp"]["state"]
            if state in ("connected", "awaiting_qr", "error"):
                return
        self._report(
            state="error", detail="No response from WhatsApp",
            error="WhatsApp did not respond within 25s. Check your internet "
                  "connection and press RECONNECT.",
        )

    async def stop(self):
        self.is_running = False
        try:
            await self.client.disconnect()
        except Exception:
            pass
        self._report(state="disconnected", detail="Disconnected", error="")

    async def reset_session(self):
        """Unlink and start a fresh pairing (new QR)."""
        log.info("Resetting WhatsApp session…")
        self.is_running = False
        self._my_user = ""
        self._sent_ids.clear()
        self._report(state="connecting", detail="Clearing session…", error="")

        try:
            if self.logged_in:
                await self.client.logout()
        except Exception:
            pass
        try:
            await self.client.disconnect()
        except Exception:
            pass

        # Release the client so the sqlite file lock is dropped.
        self.client = None
        await asyncio.sleep(2)

        db = config.WHATSAPP_DB_PATH
        for path in (db, db + "-wal", db + "-shm"):
            if not os.path.exists(path):
                continue
            for attempt in range(5):
                try:
                    os.remove(path)
                    break
                except Exception:
                    log.warning("Session file busy, retrying (%d/5)…", attempt + 1)
                    await asyncio.sleep(2)

        self.client = NewAClient(db)
        self._setup_events()
        await self.start()
