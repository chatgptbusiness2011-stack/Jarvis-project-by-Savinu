"""
JARVIS Agent — Telegram bridge (python-telegram-bot)

Answers any message sent to the bot. The token is validated with getMe before
polling starts, so a typo shows up as "Telegram rejected the token" in the
Connectors panel instead of a silent no-op.
"""

import asyncio

from telegram import Update
from telegram.error import Conflict, InvalidToken, NetworkError, TelegramError
from telegram.ext import ApplicationBuilder, ContextTypes, MessageHandler, filters

from utils.logger import get_logger

log = get_logger(__name__)

_MAX_LEN = 4096  # Telegram's per-message character limit


class TelegramIntegration:
    """Telegram integration for JARVIS using python-telegram-bot."""

    def __init__(self, orchestrator):
        self.orchestrator = orchestrator
        self.application = None
        self.is_running = False
        self.username = ""

    # ── state reporting ──────────────────────────────────────────────────
    def _report(self, **kwargs):
        mgr = getattr(self.orchestrator, "connectors", None)
        if mgr:
            mgr.report("telegram", **kwargs)

    @property
    def token(self) -> str:
        mgr = getattr(self.orchestrator, "connectors", None)
        if mgr:
            return mgr.token("telegram")
        import config
        return (config.TELEGRAM_TOKEN or "").strip()

    # ── message handling ─────────────────────────────────────────────────
    async def _handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not update.message or not update.message.text:
            return

        user_text = update.message.text
        who = update.effective_user.first_name if update.effective_user else "unknown"
        log.info("Telegram ← %s: %s", who, user_text[:60])
        self._report(detail=f"Handling message from {who}…")

        try:
            await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="typing")
        except Exception:
            pass

        try:
            reply = await self.orchestrator._process_message(user_text)
        except Exception as e:
            log.error("Telegram brain error: %s", e, exc_info=True)
            reply = f"I hit an error processing that, Sir: {e}"

        if not reply or not str(reply).strip():
            reply = "I processed that, Sir, but there was nothing to report."
        reply = str(reply)

        try:
            for i in range(0, len(reply), _MAX_LEN):
                await update.message.reply_text(reply[i:i + _MAX_LEN])
            self._report(state="connected", detail=f"Replied to {who}", error="")
        except Exception as e:
            log.error("Telegram send failed: %s", e, exc_info=True)
            self._report(error=f"Send failed: {e}")

    async def _on_error(self, update: object, context: ContextTypes.DEFAULT_TYPE):
        """Polling-loop errors — surface them instead of swallowing."""
        err = context.error
        if isinstance(err, Conflict):
            self._report(
                state="error", detail="Another session is polling",
                error="Another program is already polling this bot token "
                      "(a second JARVIS, or BotFather's webhook). Stop it, then reconnect.",
            )
        elif isinstance(err, NetworkError):
            self._report(state="connecting", detail="Network hiccup — retrying…")
        else:
            log.error("Telegram error: %s", err)
            self._report(error=str(err))

    # ── lifecycle ────────────────────────────────────────────────────────
    async def start(self):
        if self.is_running:
            return

        token = self.token
        if not token:
            msg = "No bot token set. Open @BotFather in Telegram → /newbot → paste the token here."
            log.warning("Telegram: %s", msg)
            self._report(state="error", detail="Token required", error=msg)
            return

        log.info("Starting Telegram bot…")
        self._report(state="connecting", detail="Validating token…", error="")

        try:
            self.application = ApplicationBuilder().token(token).build()
        except InvalidToken:
            self._report(state="error", detail="Invalid token",
                         error="That doesn't look like a Telegram bot token. It should look "
                               "like 123456789:AAExxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx.")
            self.application = None
            return
        except Exception as e:
            self._report(state="error", detail="Could not build bot", error=str(e))
            self.application = None
            return

        self.application.add_handler(
            MessageHandler(filters.TEXT & (~filters.COMMAND), self._handle_message)
        )
        self.application.add_error_handler(self._on_error)

        try:
            await self.application.initialize()

            # Prove the token works before we start polling.
            me = await asyncio.wait_for(self.application.bot.get_me(), timeout=20)
            self.username = me.username or ""

            await self.application.start()
            await self.application.updater.start_polling(drop_pending_updates=True)

            self.is_running = True
            handle = f"@{self.username}" if self.username else "the bot"
            log.info("[bold green]Telegram integration active as %s[/bold green]", handle)
            self._report(state="connected", detail=f"Live as {handle} — message it in Telegram.",
                         error="", account=self.username)
        except InvalidToken:
            self._report(state="error", detail="Token rejected",
                         error="Telegram rejected this token. Get a fresh one from @BotFather "
                               "(/mybots → your bot → API Token).")
            await self._teardown()
        except asyncio.TimeoutError:
            self._report(state="error", detail="Timed out",
                         error="Telegram did not respond within 20s. Check your internet "
                               "connection and press RECONNECT.")
            await self._teardown()
        except Conflict:
            self._report(state="error", detail="Another session is polling",
                         error="Another program is already polling this bot token. "
                               "Stop it, then reconnect.")
            await self._teardown()
        except TelegramError as e:
            self._report(state="error", detail="Telegram error", error=str(e))
            await self._teardown()
        except Exception as e:
            log.error("Failed to start Telegram bot: %s", e, exc_info=True)
            self._report(state="error", detail="Could not start", error=str(e))
            await self._teardown()

    async def _teardown(self):
        self.is_running = False
        app, self.application = self.application, None
        if app is None:
            return
        for step in (
            lambda: app.updater.stop() if app.updater and app.updater.running else None,
            app.stop,
            app.shutdown,
        ):
            try:
                result = step()
                if asyncio.iscoroutine(result):
                    await result
            except Exception:
                pass

    async def stop(self):
        if self.application is None:
            return
        log.info("Stopping Telegram bot…")
        await self._teardown()
        self._report(state="disconnected", detail="Disconnected", error="")
