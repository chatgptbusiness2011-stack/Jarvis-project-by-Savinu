"""
JARVIS Computer-Use Agent.

Lets JARVIS operate the actual desktop the way a person would — but fast.

Architecture (same philosophy as the upgraded browser skill):
  - The Windows UI Automation tree of the foreground window is enumerated into
    an indexed element list ("[12] Button 'Save' @(840,512)") so the model can
    say click_element 12 instead of guessing pixels from a screenshot.
  - The model returns a BATCH of up to 5 actions per planning call, so one
    vision round trip drives several UI steps (e.g. win → type → enter).
  - Screenshots are downscaled JPEGs (~10x smaller than full-res PNG) to cut
    upload latency; the UIA text tree carries the precise targets.
  - A desktop-wide blue glow marks that JARVIS has control, and every click
    lands with a visible ripple on the real system cursor.

Sensitive actions (deleting, sending, purchasing, running shell commands,
closing unsaved work, anything touching passwords/payment) still go through
the permission gate: JARVIS asks the user in the HUD and waits for approval.
"""

import io
import json
import asyncio

import pyautogui
from google import genai
from google.genai import types

import config
from utils.logger import get_logger
from utils.desktop_overlay import desktop_overlay

try:
    import uiautomation as uia
    UIA_AVAILABLE = True
except ImportError:
    UIA_AVAILABLE = False

log = get_logger(__name__)

pyautogui.FAILSAFE = True   # slam mouse to a corner to abort
pyautogui.PAUSE = 0.0       # we pace actions ourselves

VISION_MODELS = ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-2.0-flash-exp"]

# Words that mark a step as sensitive → require explicit user approval.
SENSITIVE_HINTS = (
    "delete", "remove", "uninstall", "format", "purchase", "buy", "pay", "order",
    "send", "post", "publish", "transfer", "confirm order", "place order",
    "password", "sign in", "log in", "checkout", "wipe", "erase", "shutdown",
    "restart", "factory reset", "empty trash", "empty recycle",
)

# Control types worth exposing to the model.
UIA_INTERACTIVE = {
    "ButtonControl", "MenuItemControl", "ListItemControl", "TabItemControl",
    "EditControl", "CheckBoxControl", "RadioButtonControl", "ComboBoxControl",
    "HyperlinkControl", "TreeItemControl", "SplitButtonControl", "MenuControl",
    "DocumentControl", "SliderControl",
}

SYSTEM_PROMPT = """You are JARVIS operating a Windows computer directly, like a human with mouse and keyboard.
You get: (1) the user's goal, (2) an INDEXED LIST of interactive UI elements of the foreground window
from Windows UI Automation, and (3) a screenshot of the CURRENT screen (resolution {w}x{h}) for context.

PREFER acting on elements by index ("click_element" with "index") — it is exact.
Use pixel coordinates only for targets missing from the element list.

Return ONLY a JSON object (no prose, no markdown):
{{
  "reasoning": "one short sentence on what you see and the plan",
  "actions": [
    {{
      "action": "click_element | click | double_click | right_click | move | type | key | hotkey | scroll | drag | wait | done | fail",
      "index": <int, element index for click_element>,
      "x": <int, for click/move/drag start>, "y": <int>,
      "x2": <int, drag end>, "y2": <int>,
      "text": "<text to type, for action=type>",
      "keys": "<'enter','esc','win' OR combo like 'ctrl+s','alt+tab'>",
      "amount": <int scroll clicks + up / - down, or wait seconds>,
      "sensitive": <true if destructive/irreversible/financial/auth-related>,
      "speak": "<optional short status for the user>"
    }}
  ]
}}

Rules:
- Return up to 5 actions per turn. Batch steps that are safe to run blind in sequence
  (e.g. hotkey "win" → type "notepad" → key "enter"). After anything whose outcome you
  must SEE before continuing, end the batch — you will get a fresh screenshot + elements.
- To open apps: hotkey "win", type the app name, key "enter" — one batch.
- Prefer keyboard shortcuts over hunting for tiny buttons when reliable.
- Mark "sensitive": true when the action deletes, sends, publishes, purchases,
  authenticates, or is hard to undo.
- Use "wait" (amount = seconds) while the screen is loading.
- Use "done" when the goal is achieved (summary in "speak"); "fail" if stuck (why in "speak").
"""


class ComputerAgent:
    def __init__(self):
        self._client = None
        self._model = None
        self.screen_w, self.screen_h = pyautogui.size()
        self._busy = False
        self._elements: list[dict] = []

    def _ensure_client(self):
        if self._client is None:
            if not config.GOOGLE_GEMINI_API_KEY:
                raise RuntimeError("GOOGLE_GEMINI_API_KEY is required for computer control.")
            self._client = genai.Client(api_key=config.GOOGLE_GEMINI_API_KEY)

    # ------------------------------------------------------------ perception

    def _screenshot_jpeg(self, max_w: int = 1400, quality: int = 70) -> bytes:
        """Downscaled JPEG screenshot — ~10x smaller upload than full-res PNG."""
        img = pyautogui.screenshot()
        if img.width > max_w:
            img = img.resize((max_w, int(img.height * max_w / img.width)))
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=quality)
        return buf.getvalue()

    def _ui_tree_sync(self, max_elements: int = 60) -> str:
        """Enumerate interactive elements of the foreground window via UIA.

        Fills self._elements (index → screen-rect center) and returns the
        compact text list handed to the model. Runs in a worker thread.
        """
        self._elements = []
        if not UIA_AVAILABLE:
            return ""
        lines = []
        try:
            with uia.UIAutomationInitializerInThread():
                fg = uia.GetForegroundControl()
                if not fg:
                    return ""
                top = fg.GetTopLevelControl() or fg
                title = (top.Name or "").strip()[:80]

                def walk(ctrl, depth):
                    if len(self._elements) >= max_elements or depth > 12:
                        return
                    for child in ctrl.GetChildren():
                        if len(self._elements) >= max_elements:
                            return
                        try:
                            ct = child.ControlTypeName
                            r = child.BoundingRectangle
                            visible = (r and r.width() > 1 and r.height() > 1
                                       and not child.IsOffscreen)
                            if visible and ct in UIA_INTERACTIVE:
                                name = (child.Name or "").strip().replace("\n", " ")[:60]
                                if name or ct == "EditControl":
                                    idx = len(self._elements)
                                    cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
                                    self._elements.append({"x": cx, "y": cy})
                                    label = ct.replace("Control", "")
                                    lines.append(f"[{idx}] {label} '{name}' @({cx},{cy})")
                            walk(child, depth + 1)
                        except Exception:
                            continue

                walk(top, 0)
                if lines:
                    return f"Foreground window: {title}\n" + "\n".join(lines)
        except Exception as e:
            log.warning(f"UIA tree enumeration failed: {e}")
        return ""

    async def _plan(self, goal: str, history: list) -> dict:
        """One vision round trip → a batch of next actions."""
        self._ensure_client()
        loop = asyncio.get_event_loop()
        jpeg, tree = await asyncio.gather(
            loop.run_in_executor(None, self._screenshot_jpeg),
            loop.run_in_executor(None, self._ui_tree_sync),
        )
        prompt = SYSTEM_PROMPT.format(w=self.screen_w, h=self.screen_h)
        recent = "\n".join(history[-8:]) if history else "(none yet)"
        elements_txt = tree if tree else "(no UIA elements available — rely on the screenshot)"
        contents = [
            types.Part.from_bytes(data=jpeg, mime_type="image/jpeg"),
            (f"USER GOAL: {goal}\n\nINTERACTIVE ELEMENTS:\n{elements_txt}\n\n"
             f"Actions already taken:\n{recent}\n\nReturn the next action batch as JSON."),
        ]
        last_err = None
        for model in ([self._model] if self._model else VISION_MODELS):
            try:
                resp = await self._client.aio.models.generate_content(
                    model=model,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction=prompt,
                        temperature=0.1,
                        response_mime_type="application/json",
                    ),
                )
                self._model = model
                plan = json.loads((resp.text or "").strip())
                # tolerate old single-action shape
                if "actions" not in plan and plan.get("action"):
                    plan["actions"] = [plan]
                return plan
            except Exception as e:
                last_err = e
                continue
        raise RuntimeError(f"Vision planning failed: {last_err}")

    # ---------------------------------------------------------------- acting

    async def _act(self, step: dict) -> float:
        """Execute one action with real input events + visible feedback.

        Returns the minimum settle time (seconds) the caller should wait
        before firing the next batched action, so OS surfaces that need a
        beat to respond (Start Menu search, app launch) aren't outraced by
        the next keystroke.
        """
        a = step.get("action")
        loop = asyncio.get_event_loop()
        settle = 0.12

        def run(fn, *args, **kw):
            return loop.run_in_executor(None, lambda: fn(*args, **kw))

        async def click_at(x, y, kind="click"):
            await run(pyautogui.moveTo, x, y, 0.22, pyautogui.easeOutQuad)
            desktop_overlay.ripple(x, y)
            if kind == "click":
                await run(pyautogui.click)
            elif kind == "double_click":
                await run(pyautogui.doubleClick)
            elif kind == "right_click":
                await run(pyautogui.rightClick)

        if a == "click_element":
            idx = int(step.get("index", -1))
            if 0 <= idx < len(self._elements):
                el = self._elements[idx]
                await click_at(el["x"], el["y"])
            else:
                raise RuntimeError(f"element index {idx} out of range")
        elif a in ("click", "double_click", "right_click"):
            await click_at(int(step.get("x", 0)), int(step.get("y", 0)), a)
        elif a == "move":
            await run(pyautogui.moveTo, int(step.get("x", 0)), int(step.get("y", 0)),
                      0.22, pyautogui.easeOutQuad)
        elif a == "type":
            await run(pyautogui.typewrite, step.get("text", ""), 0.008)
            settle = 0.35  # let search/autocomplete surfaces catch up before the next key
        elif a == "key":
            await run(pyautogui.press, step.get("keys", ""))
            if str(step.get("keys", "")).lower() in ("enter", "return"):
                settle = 0.5  # give the launched surface a beat to actually appear
        elif a == "hotkey":
            keys = [k.strip().lower() for k in str(step.get("keys", "")).split("+") if k.strip()]
            if keys:
                await run(pyautogui.hotkey, *keys)
            if "win" in keys:
                settle = 0.6  # Start Menu / search needs time to open and gain focus
        elif a == "scroll":
            await run(pyautogui.scroll, int(step.get("amount", -3)) * 120)
        elif a == "drag":
            x, y = int(step.get("x", 0)), int(step.get("y", 0))
            x2, y2 = int(step.get("x2", x)), int(step.get("y2", y))
            await run(pyautogui.moveTo, x, y, 0.22, pyautogui.easeOutQuad)
            await run(pyautogui.dragTo, x2, y2, 0.4, pyautogui.easeOutQuad)
        elif a == "wait":
            await asyncio.sleep(min(int(step.get("amount", 1)), 8))

        return settle

    def _is_sensitive(self, step: dict) -> bool:
        if step.get("sensitive"):
            return True
        blob = f"{step.get('reasoning','')} {step.get('text','')} {step.get('speak','')}".lower()
        return any(h in blob for h in SENSITIVE_HINTS)

    # ------------------------------------------------------------------- run

    async def run(self, goal: str, max_steps: int = 25, on_event=None) -> str:
        """Drive the desktop toward `goal`. Returns a final summary string."""
        if self._busy:
            return "I'm already controlling the screen on another task, sir."
        self._busy = True

        async def emit(kind, text):
            if on_event:
                try:
                    await on_event(kind, text)
                except Exception:
                    pass

        try:
            from core.web_server import request_confirmation, broadcast_chat
        except Exception:
            request_confirmation = None
            broadcast_chat = None

        history: list[str] = []
        await emit("status", f"Taking control of the screen to: {goal}")
        desktop_overlay.show()

        try:
            actions_done = 0
            while actions_done < max_steps:
                try:
                    plan = await self._plan(goal, history)
                except Exception as e:
                    await emit("error", f"Vision failed: {e}")
                    return f"I couldn't analyse the screen, sir: {e}"

                reasoning = plan.get("reasoning", "")
                batch = plan.get("actions") or []
                if not batch:
                    history.append("planner returned no actions")
                    continue

                acted_this_batch = False
                for step in batch:
                    if actions_done >= max_steps:
                        break
                    action = step.get("action", "")
                    await emit("step", f"[{actions_done+1}] {action.upper()} — "
                                       f"{step.get('speak') or reasoning}")

                    if action in ("done", "fail"):
                        if acted_this_batch:
                            # This "done" followed blind actions in the same batch — the model
                            # never actually SAW the outcome. Don't trust it; replan with a
                            # fresh screenshot so completion is verified, not assumed.
                            history.append(f"action: {action} claimed after unverified steps — "
                                           f"re-checking screen before trusting it")
                            break
                        msg = step.get("speak") or ("Task complete, sir." if action == "done"
                                                     else "I wasn't able to complete that, sir.")
                        await emit(action, msg)
                        return msg

                    # ── permission gate ──
                    if self._is_sensitive(step):
                        desc = step.get("speak") or reasoning or f"{action} action"
                        if request_confirmation:
                            await emit("await_confirm", f"Awaiting approval: {desc}")
                            approved = await request_confirmation(
                                f"JARVIS wants to perform a sensitive action:\n\n{desc}\n\nAllow it?"
                            )
                            if not approved:
                                await emit("denied", "Action denied by user.")
                                history.append(f"action: {action} — DENIED by user, find another way")
                                break  # replan
                        else:
                            await emit("error", "Sensitive action needs approval but HUD is unavailable.")
                            return "That step is sensitive and I couldn't reach you for approval, sir."

                    if step.get("speak"):
                        await emit("say", step["speak"])

                    try:
                        settle = await self._act(step)
                    except Exception as e:
                        await emit("error", f"Action failed: {e}")
                        history.append(f"action: {action} FAILED ({e})")
                        break  # replan with fresh screen state

                    history.append(f"action: {action} {step.get('text','') or step.get('keys','')}"
                                   f" — {step.get('speak') or reasoning}")
                    actions_done += 1
                    acted_this_batch = True
                    await asyncio.sleep(settle)  # action-specific pacing between batched inputs

                await asyncio.sleep(0.35)  # let the UI settle before the next look

            await emit("error", "Reached step limit.")
            return "I reached my action limit before finishing, sir — the task may be partly done."
        finally:
            desktop_overlay.hide()
            self._busy = False


# module-level singleton
computer_agent = ComputerAgent()
