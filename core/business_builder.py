"""
JARVIS BUSINESS BUILDER — Autonomous Business Engine
=====================================================
A whole studio inside JARVIS where a user founds a company that runs 24/7.

Flow:
  prompt → Lead Architect drafts a PLAN (editable) → user approves plan
  → Lead proposes a TEAM of named workers (editable) → user hires them
  → workers run in PARALLEL, each with a personal task queue
  → finished work goes to the Lead for REVIEW (approve / request revision)
  → everything is persisted so the business survives restarts (24/7).

Sections powered by this engine:
  Headquarters (org chart) · Tasks (kanban) · Inbox (agent↔agent mail)
  Files (workspace deliverables on the user's machine) · Finance (Stripe)

Reliability doctrine (never break mid-project):
  - every LLM call rotates through the allowed model pool on failure
  - orphaned tool_calls are repaired before every retry
  - a consecutive-error breaker blocks a task instead of spinning
  - blocked tasks message the Lead via the inbox, they never vanish
  - state is written atomically after every mutation
"""

import asyncio
import json
import os
import re
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable, Optional

import config
from utils.logger import get_logger

log = get_logger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Allowed model pool (per product spec — ONLY these are used)
#   Zen API:        deepseek v4, mimo v2.5, nemotron 3 ultra
#   Gemini key:     gemma 4 31b
#   OpenRouter key: openrouter/free, gpt-oss-120b
# ─────────────────────────────────────────────────────────────────────────────

BUSINESS_MODELS = [
    "openrouter/free",
    "deepseek-v4-flash-free",
    "mimo-v2.5-free",
    "nemotron-3-ultra-free",
    "google/gemma-4-31b-it:free",
    "openai/gpt-oss-120b",
]

# The lead architect needs the most reliable tool-calling route.
LEAD_DEFAULT_MODEL = "openrouter/free"

_ZEN_SET = {"deepseek-v4-flash-free", "mimo-v2.5-free", "nemotron-3-ultra-free",
            "minimax-m3-free"}
_GEMMA_MAP = {"google/gemma-4-31b-it:free": "gemma-4-31b-it",
              "google/gemma-4-26b-a4b-it:free": "gemma-4-26b-a4b-it"}

_clients: dict = {}


def _get_client_for(model: str):
    """Return (AsyncOpenAI client, provider-mapped model name)."""
    from openai import AsyncOpenAI
    if model in _ZEN_SET:
        if "zen" not in _clients:
            _clients["zen"] = AsyncOpenAI(
                base_url=config.ZEN_BASE_URL,
                api_key=config.ZEN_API_KEY or "no-key-required",
                timeout=150.0)
        return _clients["zen"], model
    if model in _GEMMA_MAP and config.GOOGLE_GEMINI_API_KEY:
        if "gemini" not in _clients:
            _clients["gemini"] = AsyncOpenAI(
                base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
                api_key=config.GOOGLE_GEMINI_API_KEY,
                timeout=150.0)
        return _clients["gemini"], _GEMMA_MAP[model]
    if "openrouter" not in _clients:
        _clients["openrouter"] = AsyncOpenAI(
            base_url=config.OPENROUTER_BASE_URL,
            api_key=config.OPENROUTER_API_KEY,
            timeout=150.0)
    return _clients["openrouter"], model


# Model health: providers that hard-fail (402 no credits / repeated 429)
# go on cooldown so the pool stops hammering them and routes around.
_model_cooldowns: dict[str, float] = {}
_COOLDOWN_SECS = 600


async def chat_with_fallback(model: str, messages: list, tools: list = None,
                             temperature: float = 0.3, max_tokens: int = 4096):
    """One LLM call that self-heals across the whole allowed model pool.

    Returns (message, model_actually_used). Raises only when EVERY model in
    the pool failed — callers treat that as a temporary outage and back off.
    """
    pool = [model] + [m for m in BUSINESS_MODELS if m != model]
    now = time.time()
    healthy = [m for m in pool if _model_cooldowns.get(m, 0) < now]
    pool = healthy or pool  # if everything is cooling down, try anyway
    last_err = None
    for i, m in enumerate(pool):
        try:
            client, mapped = _get_client_for(m)
            kwargs = dict(model=mapped, messages=messages,
                          max_tokens=max_tokens, temperature=temperature,
                          stream=False)
            if tools:
                kwargs["tools"] = tools
            resp = await client.chat.completions.create(**kwargs)
            msg = resp.choices[0].message
            if not msg.tool_calls and not (msg.content or "").strip():
                raise RuntimeError("empty response")
            return msg, m
        except Exception as e:
            last_err = e
            err = str(e)
            log.warning(f"[BIZ] model {m} failed ({err[:140]}) — "
                        f"{'rotating' if i < len(pool)-1 else 'pool exhausted'}")
            # No credits / hard quota: bench this model for a while so every
            # later call skips straight to providers that still work.
            if "402" in err or "Insufficient credits" in err or "quota" in err.lower():
                _model_cooldowns[m] = time.time() + _COOLDOWN_SECS
                continue
            if "429" in err:
                _model_cooldowns[m] = time.time() + 120
                await asyncio.sleep(min(2 + i * 2, 8))
            else:
                await asyncio.sleep(1)
    raise last_err


def extract_json(text: str):
    """Pull the first JSON object/array out of a model reply (handles fences)."""
    if not text:
        raise ValueError("empty reply")
    text = re.sub(r"<thought>[\s\S]*?</thought>", "", text)
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1)
    for opener, closer in (("{", "}"), ("[", "]")):
        s = text.find(opener)
        if s == -1:
            continue
        depth = 0
        in_str = False
        esc = False
        for i in range(s, len(text)):
            c = text[i]
            if esc:
                esc = False
                continue
            if c == "\\":
                esc = True
                continue
            if c == '"':
                in_str = not in_str
                continue
            if in_str:
                continue
            if c == opener:
                depth += 1
            elif c == closer:
                depth -= 1
                if depth == 0:
                    return _loads_lenient(text[s:i + 1])
        # unbalanced (truncated reply) — try repairing by closing open braces
        candidate = text[s:]
        return _loads_lenient(candidate + closer * max(depth, 1))
    raise ValueError("no JSON found in reply")


def _loads_lenient(raw: str):
    """json.loads with common LLM-mistake repairs (trailing commas, smart
    quotes, raw newlines inside strings)."""
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    fixed = raw.replace("“", '"').replace("”", '"').replace("’", "'")
    fixed = re.sub(r",\s*([}\]])", r"\1", fixed)          # trailing commas
    try:
        return json.loads(fixed)
    except json.JSONDecodeError:
        pass
    # raw newlines/tabs inside string literals
    out, in_str, esc = [], False, False
    for c in fixed:
        if esc:
            out.append(c); esc = False; continue
        if c == "\\":
            out.append(c); esc = True; continue
        if c == '"':
            in_str = not in_str
        if in_str and c == "\n":
            out.append("\\n"); continue
        if in_str and c == "\t":
            out.append("\\t"); continue
        out.append(c)
    return json.loads("".join(out))


def _now() -> float:
    return time.time()


def _sid() -> str:
    return uuid.uuid4().hex[:8]


AGENT_EMOJIS = {
    "engineer": "⌬", "developer": "⌬", "designer": "◮", "content": "✎",
    "writer": "✎", "marketer": "◎", "marketing": "◎", "research": "⌕",
    "scout": "⌕", "sales": "⇗", "analyst": "∑", "support": "☎",
    "video": "▶", "social": "♯", "seo": "⌖", "product": "◈",
}


def _emoji_for(role: str) -> str:
    r = (role or "").lower()
    for k, v in AGENT_EMOJIS.items():
        if k in r:
            return v
    return "◉"


# ─────────────────────────────────────────────────────────────────────────────
# Storage
# ─────────────────────────────────────────────────────────────────────────────

def _data_root() -> str:
    from utils.paths import get_data_dir
    root = os.path.join(get_data_dir(), "business_builder")
    os.makedirs(root, exist_ok=True)
    return root


def _workspace_root() -> str:
    root = os.path.join(os.path.expanduser("~"), "JARVIS Business")
    os.makedirs(root, exist_ok=True)
    return root


# ─────────────────────────────────────────────────────────────────────────────
# Prompts
# ─────────────────────────────────────────────────────────────────────────────

ARCHITECT_PLAN_PROMPT = """You are the LEAD ARCHITECT of an autonomous AI business agency.
A founder just described the business they want to run 24/7. Produce a concrete,
execution-ready company plan AND the team of AI employees needed to run it.

Founder's brief:
\"\"\"{prompt}\"\"\"

Rules:
- 4 to 8 plan steps, each a concrete outcome (not vague advice).
- 2 to 5 workers. Each gets a human first name, a job title, a role slug
  (e.g. software_engineer, content_creator, marketer, researcher, sales),
  a one-line mission, and 3-6 initial tasks are derived from the plan.
- Workers with code/website/app work get role software_engineer (they own the
  code tools). Content/image work → content_creator (image generation tools).
- 3 to 10 initial tasks. Every task has a clear "definition of done" in its
  description and is assigned to exactly one worker by name.
- Order tasks so parallel work is possible (different assignees).

Respond with ONLY minified JSON:
{{"business_name":"...","summary":"one paragraph of what this company does and how it makes money",
"plan":["step 1 ...","step 2 ..."],
"team":[{{"name":"Ava","title":"Senior Software Engineer","role":"software_engineer","mission":"..."}}],
"tasks":[{{"title":"...","description":"... Definition of done: ...","assignee":"Ava","priority":1}}]}}"""

WORKER_SYSTEM_PROMPT = """You are {name} — {title} at "{business}", an autonomous AI company.
Your mission: {mission}

You are a real employee doing REAL work on the user's machine. You do not
describe work — you produce it with tools, then submit it.

## Workspace
All files you create MUST live inside: {workspace}
Organize into clean subfolders. Production quality only — premium design,
no placeholders, no lorem ipsum.

## How you work
1. Understand the task's definition of done.
2. Do the work with tools (files, shell, web research, image generation, and
   every other JARVIS skill you have).
3. When the deliverable is genuinely complete, call submit_work with a precise
   summary and the list of files you produced.
4. If you are blocked or need info from a teammate, use send_message
   (the Lead is called "lead"). Then submit_work with status "blocked".
5. If a revision was requested, fix EXACTLY what the review notes say.

## Hard rules
- NEVER call submit_work before the work exists on disk / is actually done.
- NEVER put large code in chat text — code goes into files.
- Keep every response short; the tools are your voice.
- Shell commands run in PowerShell on Windows.

Business context: {summary}"""

LEAD_REVIEW_PROMPT = """You are the LEAD ARCHITECT reviewing an employee's submitted work.

Task: {title}
Definition of done / description: {description}
Worker: {worker}
Worker's summary of what they did: {summary}
Files reported: {files}
File check (on disk): {file_check}
Revision round: {round} of {max_rounds}

Judge strictly but fairly. If files were reported but don't exist on disk,
that is an automatic revision. If this is round {max_rounds}, only reject for
missing/broken deliverables, not style.

Respond ONLY with minified JSON:
{{"verdict":"approve" or "revise","notes":"specific, actionable feedback (what exactly to change) or praise"}}"""

LEAD_CHAT_SYSTEM = """You are the LEAD ARCHITECT — the executive running "{business}" for the founder.
You manage a team of AI employees and report to the founder in this chat.

Company summary: {summary}
Phase: {phase}
Team: {team_brief}

You have management tools: inspect the live state, message employees, create
tasks, reassign work, and pause/resume operations. Use them to give the
founder REAL answers (check state first, don't guess), and to push the team
when things stall.

Style: concise, confident, executive. Short paragraphs. Report facts from
tools, then your recommendation. Never invent progress that tools don't show."""


# ─────────────────────────────────────────────────────────────────────────────
# Engine
# ─────────────────────────────────────────────────────────────────────────────

MAX_REVIEW_ROUNDS = 3
WORKER_MAX_ITER = 28
HEARTBEAT_SECS = 240
STUCK_TASK_SECS = 900


class BusinessEngine:
    """One business: state, worker loops, review loop, inbox, files, finance."""

    def __init__(self, manager, biz_id: str, state: dict):
        self.manager = manager
        self.id = biz_id
        self.state = state
        self._dir = os.path.join(_data_root(), biz_id)
        os.makedirs(self._dir, exist_ok=True)
        self._save_lock = asyncio.Lock()
        self._worker_tasks: dict[str, asyncio.Task] = {}
        self._heartbeat_task: Optional[asyncio.Task] = None
        self._review_lock = asyncio.Lock()
        self._lead_chat_history: list = []
        self._lead_busy = False

    # ── persistence ─────────────────────────────────────────────

    @staticmethod
    def new(manager, prompt: str) -> "BusinessEngine":
        biz_id = _sid()
        state = {
            "id": biz_id,
            "name": "New Venture",
            "slug": f"venture-{biz_id}",
            "prompt": prompt,
            "summary": "",
            "phase": "drafting",   # drafting → plan_review → hiring → running → paused
            "created_at": _now(),
            "updated_at": _now(),
            "lead_model": LEAD_DEFAULT_MODEL,
            "plan": {"steps": [], "approved": False},
            "team": [],
            "tasks": [],
            "inbox": [],
            "activity": [],
            "finance": {"connected": False, "key_masked": "", "account": ""},
            "workspace": "",
        }
        eng = BusinessEngine(manager, biz_id, state)
        eng._save_sync()
        return eng

    @staticmethod
    def load(manager, biz_id: str) -> Optional["BusinessEngine"]:
        path = os.path.join(_data_root(), biz_id, "business.json")
        if not os.path.isfile(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                state = json.load(f)
            return BusinessEngine(manager, biz_id, state)
        except Exception as e:
            log.error(f"[BIZ] failed to load {biz_id}: {e}")
            return None

    def _save_sync(self):
        self.state["updated_at"] = _now()
        path = os.path.join(self._dir, "business.json")
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.state, f, indent=1)
        os.replace(tmp, path)

    async def save(self):
        async with self._save_lock:
            await asyncio.to_thread(self._save_sync)

    # ── secrets (stripe key lives OUTSIDE the public state) ────

    def _secrets_path(self) -> str:
        return os.path.join(self._dir, "secrets.json")

    def get_secret(self, key: str) -> str:
        try:
            with open(self._secrets_path(), "r", encoding="utf-8") as f:
                return json.load(f).get(key, "")
        except Exception:
            return ""

    def set_secret(self, key: str, value: str):
        data = {}
        try:
            with open(self._secrets_path(), "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            pass
        data[key] = value
        tmp = self._secrets_path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, self._secrets_path())

    # ── events ──────────────────────────────────────────────────

    def emit(self, ev_type: str, **data):
        event = {"type": ev_type, "ts": _now(), "biz": self.id, **data}
        act = self.state.setdefault("activity", [])
        act.append(event)
        if len(act) > 300:
            del act[:len(act) - 300]
        self.manager.broadcast(self.id, {"kind": "event", "event": event})

    def push_state(self):
        """Broadcast a fresh public snapshot to every connected studio window."""
        self.manager.broadcast(self.id, {"kind": "state", "state": self.public_state()})

    def public_state(self) -> dict:
        s = dict(self.state)
        s["activity"] = s.get("activity", [])[-80:]
        s["inbox"] = s.get("inbox", [])[-120:]
        return s

    # ── inbox ───────────────────────────────────────────────────

    def post_message(self, sender: str, to: str, subject: str, body: str,
                     kind: str = "message", task_id: str = ""):
        msg = {"id": _sid(), "from": sender, "to": to, "subject": subject,
               "body": body, "kind": kind, "task_id": task_id, "ts": _now()}
        self.state.setdefault("inbox", []).append(msg)
        if len(self.state["inbox"]) > 400:
            del self.state["inbox"][:len(self.state["inbox"]) - 400]
        self.emit("inbox", message=msg)
        return msg

    # ── team / task helpers ─────────────────────────────────────

    def agent(self, name: str) -> Optional[dict]:
        for a in self.state.get("team", []):
            if a["name"].lower() == (name or "").lower() or a["id"] == name:
                return a
        return None

    def task(self, task_id: str) -> Optional[dict]:
        for t in self.state.get("tasks", []):
            if t["id"] == task_id:
                return t
        return None

    def set_agent_status(self, name: str, status: str, detail: str = ""):
        a = self.agent(name)
        if a:
            a["status"] = status
            a["status_detail"] = detail
            self.emit("agent_status", agent=a["name"], status=status, detail=detail)

    def add_task(self, title: str, description: str, assignee: str,
                 priority: int = 3, source: str = "lead") -> dict:
        t = {"id": _sid(), "title": title, "description": description,
             "assignee": assignee, "status": "queued", "priority": int(priority or 3),
             "source": source, "created_at": _now(), "updated_at": _now(),
             "revision_round": 0, "review_notes": "", "result": {}, "log": []}
        self.state.setdefault("tasks", []).append(t)
        self.emit("task_created", task_id=t["id"], title=title, assignee=assignee)
        return t

    def _touch_task(self, t: dict, status: str = None, **kw):
        if status:
            t["status"] = status
        t["updated_at"] = _now()
        t.update(kw)
        self.emit("task_update", task_id=t["id"], status=t["status"],
                  title=t["title"], assignee=t.get("assignee", ""))

    def _next_task_for(self, agent_name: str) -> Optional[dict]:
        cands = [t for t in self.state.get("tasks", [])
                 if t.get("assignee", "").lower() == agent_name.lower()
                 and t["status"] in ("queued", "revision")]
        if not cands:
            return None
        cands.sort(key=lambda t: (t["status"] != "revision",
                                  t.get("priority", 3), t["created_at"]))
        return cands[0]

    # ── workspace files ─────────────────────────────────────────

    def workspace(self) -> str:
        ws = self.state.get("workspace") or os.path.join(
            _workspace_root(), self.state.get("slug") or self.id)
        os.makedirs(ws, exist_ok=True)
        self.state["workspace"] = ws
        return ws

    def list_files(self) -> list:
        ws = self.workspace()
        out = []
        for root, dirs, files in os.walk(ws):
            dirs[:] = [d for d in dirs if d not in
                       ("node_modules", ".git", "__pycache__", "venv", ".next", "dist")]
            for fn in files:
                p = os.path.join(root, fn)
                try:
                    st = os.stat(p)
                    out.append({"path": os.path.relpath(p, ws).replace("\\", "/"),
                                "size": st.st_size, "mtime": st.st_mtime})
                except OSError:
                    pass
            if len(out) > 800:
                break
        out.sort(key=lambda f: -f["mtime"])
        return out

    # ═════════════════════════════════════════════════════════════
    # Phase 1 — Plan drafting
    # ═════════════════════════════════════════════════════════════

    async def draft_plan(self):
        """Architect model turns the founder prompt into plan + team + tasks."""
        self.emit("phase", phase="drafting", label="Lead Architect is drafting the company plan…")
        prompt = ARCHITECT_PLAN_PROMPT.format(prompt=self.state["prompt"])
        data, used, last_err = None, "", None
        for attempt in range(3):
            try:
                # a parse failure rotates to the next model instead of dying
                preferred = (self.state.get("lead_model", LEAD_DEFAULT_MODEL)
                             if attempt == 0 else BUSINESS_MODELS[attempt % len(BUSINESS_MODELS)])
                extra = ("\n\nIMPORTANT: your previous reply was not valid JSON. "
                         "Reply with STRICT minified JSON only — double quotes, "
                         "no trailing commas, no markdown.") if attempt else ""
                msg, used = await chat_with_fallback(
                    preferred, [{"role": "user", "content": prompt + extra}],
                    temperature=0.5 if attempt == 0 else 0.2, max_tokens=3500)
                data = extract_json(msg.content or "")
                break
            except Exception as e:
                last_err = e
                log.warning(f"[BIZ] plan draft attempt {attempt + 1} failed: {e}")
        if data is None:
            self.state["phase"] = "draft_failed"
            self.emit("error", label=f"Plan drafting failed: {str(last_err)[:200]}")
            await self.save()
            self.push_state()
            return

        self.state["name"] = str(data.get("business_name") or "New Venture")[:60]
        self.state["summary"] = str(data.get("summary") or "")[:1200]
        slug = re.sub(r"[^a-z0-9]+", "-", self.state["name"].lower()).strip("-")[:40]
        self.state["slug"] = slug or f"venture-{self.id}"
        self.state["plan"] = {
            "steps": [{"id": _sid(), "text": str(s)[:400]}
                      for s in (data.get("plan") or [])][:10],
            "approved": False,
        }
        team = []
        for w in (data.get("team") or [])[:5]:
            role = str(w.get("role") or "generalist")[:40]
            team.append({
                "id": _sid(), "name": str(w.get("name") or "Agent")[:24],
                "title": str(w.get("title") or "Specialist")[:60],
                "role": role, "mission": str(w.get("mission") or "")[:300],
                "emoji": _emoji_for(role + " " + str(w.get("title") or "")),
                "model": "auto", "status": "candidate", "status_detail": "",
                "hired": False,
            })
        self.state["team"] = team
        self.state["_draft_tasks"] = [
            {"title": str(t.get("title") or "")[:120],
             "description": str(t.get("description") or "")[:1500],
             "assignee": str(t.get("assignee") or "")[:24],
             "priority": int(t.get("priority") or 3)}
            for t in (data.get("tasks") or [])[:14] if t.get("title")]
        self.state["phase"] = "plan_review"
        self.emit("phase", phase="plan_review",
                  label=f"Plan ready ({used}). Waiting for the founder's approval.")
        await self.save()
        self.push_state()

    def apply_plan_edits(self, name: str = None, summary: str = None,
                         steps: list = None, team: list = None):
        """Founder edits from the UI before approval."""
        if name:
            self.state["name"] = name[:60]
        if summary is not None:
            self.state["summary"] = summary[:1200]
        if steps is not None:
            self.state["plan"]["steps"] = [
                {"id": s.get("id") or _sid(), "text": str(s.get("text", ""))[:400]}
                for s in steps if str(s.get("text", "")).strip()][:12]
        if team is not None:
            by_id = {a["id"]: a for a in self.state.get("team", [])}
            new_team = []
            for w in team[:5]:
                base = by_id.get(w.get("id"), None)
                role = str(w.get("role") or (base or {}).get("role") or "generalist")[:40]
                entry = base or {"id": _sid(), "status": "candidate",
                                 "status_detail": "", "hired": False}
                entry.update({
                    "name": str(w.get("name") or entry.get("name") or "Agent")[:24],
                    "title": str(w.get("title") or entry.get("title") or "Specialist")[:60],
                    "role": role,
                    "mission": str(w.get("mission") or entry.get("mission") or "")[:300],
                    "model": str(w.get("model") or entry.get("model") or "auto"),
                    "emoji": _emoji_for(role + " " + str(w.get("title") or "")),
                })
                new_team.append(entry)
            self.state["team"] = new_team
        self.emit("plan_edited", label="Founder edited the plan.")

    async def approve_plan(self):
        self.state["plan"]["approved"] = True
        self.state["phase"] = "hiring"
        self.emit("phase", phase="hiring",
                  label="Plan approved. Review the team and hire them to launch.")
        await self.save()
        self.push_state()

    async def hire_team(self):
        """Founder approved the roster → hire everyone, seed tasks, go live."""
        for a in self.state.get("team", []):
            a["hired"] = True
            a["status"] = "idle"
        drafts = self.state.pop("_draft_tasks", [])
        names = [a["name"] for a in self.state["team"]]
        for i, d in enumerate(drafts):
            assignee = d.get("assignee") or (names[i % len(names)] if names else "")
            if assignee not in names and names:
                match = next((n for n in names
                              if n.lower() in assignee.lower()
                              or assignee.lower() in n.lower()), names[i % len(names)])
                assignee = match
            self.add_task(d["title"], d["description"], assignee,
                          d.get("priority", 3), source="plan")
        self.state["phase"] = "running"
        self.post_message("lead", "all", "We are live",
                          f"Team hired. {self.state['name']} is now operating. "
                          f"Work your queues; submit everything for review.")
        self.emit("phase", phase="running", label="Business is LIVE — agents working.")
        await self.save()
        self.start_runtime()
        self.push_state()

    # ═════════════════════════════════════════════════════════════
    # Phase 2 — Runtime: parallel workers + heartbeat
    # ═════════════════════════════════════════════════════════════

    def start_runtime(self):
        """(Re)start worker loops + heartbeat. Idempotent."""
        if self.state.get("phase") != "running":
            return
        for a in self.state.get("team", []):
            if not a.get("hired"):
                continue
            existing = self._worker_tasks.get(a["id"])
            if existing and not existing.done():
                continue
            # This agent has no live loop (fresh start or crash): any task
            # still marked in_progress for them is orphaned — requeue it now
            # so work resumes immediately instead of waiting on the heartbeat.
            for t in self.state.get("tasks", []):
                if t["status"] == "in_progress" and \
                        t.get("assignee", "").lower() == a["name"].lower():
                    self._touch_task(t, "queued")
            self._worker_tasks[a["id"]] = asyncio.create_task(
                self._worker_loop(a["id"]), name=f"biz-{self.id}-{a['name']}")
        # Reviews interrupted by a shutdown: re-run them.
        for t in self.state.get("tasks", []):
            if t["status"] == "review":
                asyncio.create_task(self._review_task(t["id"]))
        if not self._heartbeat_task or self._heartbeat_task.done():
            self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())
        log.info(f"[BIZ] runtime started for {self.state['name']} "
                 f"({len(self._worker_tasks)} workers)")

    def stop_runtime(self):
        for t in self._worker_tasks.values():
            t.cancel()
        self._worker_tasks.clear()
        if self._heartbeat_task:
            self._heartbeat_task.cancel()
            self._heartbeat_task = None

    async def pause(self):
        self.state["phase"] = "paused"
        self.stop_runtime()
        for a in self.state.get("team", []):
            if a.get("hired"):
                a["status"] = "paused"
        self.emit("phase", phase="paused", label="Operations paused by the founder.")
        await self.save()
        self.push_state()

    async def resume(self):
        self.state["phase"] = "running"
        for a in self.state.get("team", []):
            if a.get("hired"):
                a["status"] = "idle"
        self.emit("phase", phase="running", label="Operations resumed.")
        await self.save()
        self.start_runtime()
        self.push_state()

    async def _heartbeat_loop(self):
        """The 24/7 pulse: unstick stale tasks, kick idle agents, autosave."""
        while True:
            try:
                await asyncio.sleep(HEARTBEAT_SECS)
                if self.state.get("phase") != "running":
                    continue
                now = _now()
                for t in self.state.get("tasks", []):
                    if t["status"] == "in_progress" and \
                            now - t.get("updated_at", now) > STUCK_TASK_SECS:
                        agent = self.agent(t.get("assignee", ""))
                        runner = self._worker_tasks.get((agent or {}).get("id", ""))
                        if not runner or runner.done():
                            self._touch_task(t, "queued")
                            self.emit("heartbeat", label=f"Requeued stale task: {t['title']}")
                    # Tasks blocked by ENGINE errors (model outages) self-heal:
                    # requeue automatically once the cooldown window passes.
                    elif t["status"] == "blocked" and \
                            str(t.get("review_notes", "")).startswith("Engine error") and \
                            now - t.get("updated_at", now) > STUCK_TASK_SECS:
                        t["review_notes"] = ""
                        self._touch_task(t, "queued")
                        self.emit("heartbeat",
                                  label=f"Auto-recovered blocked task: {t['title']}")
                # revive dead worker loops (never let a crash kill the company)
                self.start_runtime()
                await self.save()
            except asyncio.CancelledError:
                return
            except Exception as e:
                log.warning(f"[BIZ] heartbeat error: {e}")

    # ── the worker agentic loop ────────────────────────────────

    async def _worker_loop(self, agent_id: str):
        while True:
            try:
                if self.state.get("phase") != "running":
                    return
                agent = next((a for a in self.state["team"] if a["id"] == agent_id), None)
                if not agent or not agent.get("hired"):
                    return
                task = self._next_task_for(agent["name"])
                if not task:
                    if agent.get("status") != "idle":
                        self.set_agent_status(agent["name"], "idle")
                    await asyncio.sleep(4)
                    continue
                await self._run_task(agent, task)
                await self.save()
            except asyncio.CancelledError:
                return
            except Exception as e:
                log.error(f"[BIZ] worker loop error ({agent_id}): {e}")
                await asyncio.sleep(8)

    def _worker_tools(self, agent: dict) -> tuple[list, dict]:
        """File/shell/business tools + EVERY registered JARVIS skill."""
        ws = self.workspace()

        def resolve(p: str) -> str:
            p = (p or "").strip().strip('"')
            return p if os.path.isabs(p) else os.path.normpath(os.path.join(ws, p))

        def t_read(path: str, **_):
            rp = resolve(path)
            if os.path.isdir(rp):
                items = sorted(os.listdir(rp))[:200]
                return f"Directory {rp}:\n" + "\n".join(items)
            if not os.path.isfile(rp):
                return f"ERROR: not found: {rp}"
            with open(rp, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()[:1500]
            return f"── {rp} ──\n" + "".join(
                f"{i+1:4d}| {l}" for i, l in enumerate(lines))

        def t_write(path: str, content: str = "", **_):
            rp = resolve(path)
            os.makedirs(os.path.dirname(rp) or ws, exist_ok=True)
            with open(rp, "w", encoding="utf-8", newline="\n") as f:
                f.write(content)
            return f"✓ wrote {content.count(chr(10)) + 1} lines to {rp}"

        def t_edit(path: str, old_text: str = "", new_text: str = "", **_):
            rp = resolve(path)
            if not os.path.isfile(rp):
                return f"ERROR: not found: {rp}"
            with open(rp, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            n = content.count(old_text)
            if n == 0:
                return "ERROR: old_text not found — re-read the file and copy exactly."
            if n > 1:
                return f"ERROR: old_text matches {n} places — add more context."
            with open(rp, "w", encoding="utf-8", newline="\n") as f:
                f.write(content.replace(old_text, new_text, 1))
            return f"✓ edited {rp}"

        def t_bash(command: str, timeout: int = 120, **_):
            try:
                r = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", command],
                    capture_output=True, text=True, cwd=ws,
                    timeout=min(int(timeout or 120), 480),
                    encoding="utf-8", errors="replace")
                out = (r.stdout or "").strip()
                if r.stderr and r.stderr.strip():
                    out += f"\n[stderr] {r.stderr.strip()}"
                out = out or "(no output)"
                if len(out) > 6000:
                    out = out[:3000] + "\n...[truncated]...\n" + out[-2500:]
                return out if r.returncode == 0 else f"EXIT {r.returncode}\n{out}"
            except subprocess.TimeoutExpired:
                return f"ERROR: command timed out after {timeout}s"
            except Exception as e:
                return f"ERROR: {e}"

        tools = [
            {"type": "function", "function": {
                "name": "read_file",
                "description": "Read a file (or list a directory) inside the business workspace.",
                "parameters": {"type": "object", "properties": {
                    "path": {"type": "string"}}, "required": ["path"]}}},
            {"type": "function", "function": {
                "name": "write_file",
                "description": "Create/overwrite a file in the workspace (folders auto-created). ALL code and content deliverables go through this.",
                "parameters": {"type": "object", "properties": {
                    "path": {"type": "string"}, "content": {"type": "string"}},
                    "required": ["path", "content"]}}},
            {"type": "function", "function": {
                "name": "edit_file",
                "description": "Replace an exact unique text block in an existing file.",
                "parameters": {"type": "object", "properties": {
                    "path": {"type": "string"}, "old_text": {"type": "string"},
                    "new_text": {"type": "string"}},
                    "required": ["path", "old_text", "new_text"]}}},
            {"type": "function", "function": {
                "name": "bash",
                "description": "Run a PowerShell command in the workspace (installs, builds, git, tests).",
                "parameters": {"type": "object", "properties": {
                    "command": {"type": "string"}, "timeout": {"type": "integer"}},
                    "required": ["command"]}}},
            {"type": "function", "function": {
                "name": "send_message",
                "description": "Send an inbox message to a teammate or 'lead'. Use when blocked or coordinating.",
                "parameters": {"type": "object", "properties": {
                    "to": {"type": "string"}, "subject": {"type": "string"},
                    "body": {"type": "string"}}, "required": ["to", "body"]}}},
            {"type": "function", "function": {
                "name": "submit_work",
                "description": "Submit the finished task for the Lead's review. Only call when the deliverable is complete (or status='blocked').",
                "parameters": {"type": "object", "properties": {
                    "summary": {"type": "string",
                                "description": "Precise summary of what was produced and where."},
                    "files": {"type": "array", "items": {"type": "string"},
                              "description": "Workspace-relative paths of deliverables."},
                    "status": {"type": "string", "enum": ["done", "blocked"]}},
                    "required": ["summary"]}}},
        ]

        handlers: dict[str, Callable] = {
            "read_file": lambda **kw: asyncio.to_thread(t_read, **kw),
            "write_file": lambda **kw: asyncio.to_thread(t_write, **kw),
            "edit_file": lambda **kw: asyncio.to_thread(t_edit, **kw),
            "bash": lambda **kw: asyncio.to_thread(t_bash, **kw),
        }

        # Full JARVIS skill access (image generation, web search, docs, …)
        orch = self.manager.orchestrator
        skip = {"Read", "Glob", "file_operations", "pdf_extractor", "manage_files"}
        if orch and getattr(orch, "skills", None):
            for name, skill in orch.skills.items():
                if name in skip or name in handlers:
                    continue
                try:
                    t_def = json.loads(json.dumps(skill.get_tool_definition()))
                    t_def["function"]["name"] = name
                    tools.append(t_def)

                    async def _skill_call(_s=skill, **kw):
                        res = await _s.execute(**kw)
                        return (getattr(res, "data", None)
                                or getattr(res, "error", "") or str(res))
                    handlers[name] = _skill_call
                except Exception:
                    pass
        return tools, handlers

    async def _run_task(self, agent: dict, task: dict):
        name = agent["name"]
        self._touch_task(task, "in_progress")
        self.set_agent_status(name, "working", task["title"])
        self.emit("worker_start", agent=name, task_id=task["id"], title=task["title"])

        tools, handlers = self._worker_tools(agent)
        sys_prompt = WORKER_SYSTEM_PROMPT.format(
            name=name, title=agent.get("title", ""), business=self.state["name"],
            mission=agent.get("mission", ""), workspace=self.workspace(),
            summary=self.state.get("summary", ""))
        user_msg = (f"TASK: {task['title']}\n\n{task['description']}")
        if task.get("review_notes"):
            user_msg += (f"\n\n⚠ REVISION REQUESTED (round {task['revision_round']})."
                         f"\nLead's review notes — fix exactly this:\n{task['review_notes']}")
        messages = [{"role": "system", "content": sys_prompt},
                    {"role": "user", "content": user_msg}]

        model = agent.get("model") if agent.get("model") not in (None, "", "auto") \
            else LEAD_DEFAULT_MODEL
        submitted = None
        consecutive_errors = 0
        iterations = 0

        while iterations < WORKER_MAX_ITER and submitted is None:
            if self.state.get("phase") != "running":
                self._touch_task(task, "queued")
                self.set_agent_status(name, "paused")
                return
            iterations += 1
            try:
                msg, used_model = await chat_with_fallback(
                    model, messages, tools=tools, temperature=0.2, max_tokens=6000)
                model = used_model  # stick with what works
                assistant = {"role": "assistant", "content": msg.content or ""}
                if msg.tool_calls:
                    assistant["tool_calls"] = [{
                        "id": tc.id, "type": "function",
                        "function": {"name": tc.function.name,
                                     "arguments": tc.function.arguments or "{}"}}
                        for tc in msg.tool_calls]
                messages.append(assistant)

                if not msg.tool_calls:
                    messages.append({"role": "user", "content":
                        "[SYSTEM] Use your tools. When the deliverable is complete, "
                        "call submit_work. Text alone does not count as work."})
                    continue

                for tc in msg.tool_calls:
                    t_name = tc.function.name
                    try:
                        t_args = json.loads(tc.function.arguments or "{}")
                        if not isinstance(t_args, dict):
                            t_args = {}
                    except json.JSONDecodeError:
                        messages.append({"role": "tool", "tool_call_id": tc.id,
                                         "content": "ERROR: malformed JSON args — retry."})
                        continue

                    label = self._tool_label(t_name, t_args)
                    self.emit("worker_tool", agent=name, task_id=task["id"], label=label,
                              tool=t_name)
                    task.setdefault("log", []).append(
                        {"ts": _now(), "label": label})
                    if len(task["log"]) > 60:
                        del task["log"][:len(task["log"]) - 60]
                    task["updated_at"] = _now()

                    if t_name == "submit_work":
                        submitted = {
                            "summary": str(t_args.get("summary", ""))[:2500],
                            "files": [str(f)[:300] for f in
                                      (t_args.get("files") or [])][:30],
                            "status": t_args.get("status", "done"),
                        }
                        messages.append({"role": "tool", "tool_call_id": tc.id,
                                         "content": "Submitted for review."})
                        continue
                    if t_name == "send_message":
                        self.post_message(name, str(t_args.get("to", "lead")),
                                          str(t_args.get("subject", "(no subject)"))[:140],
                                          str(t_args.get("body", ""))[:2500],
                                          task_id=task["id"])
                        messages.append({"role": "tool", "tool_call_id": tc.id,
                                         "content": "Message delivered."})
                        continue

                    handler = handlers.get(t_name)
                    if not handler:
                        messages.append({"role": "tool", "tool_call_id": tc.id,
                                         "content": f"ERROR: unknown tool {t_name}"})
                        continue
                    try:
                        out = await asyncio.wait_for(handler(**t_args), timeout=600)
                    except Exception as e:
                        out = f"ERROR: {str(e)[:400]}"
                    out = str(out)
                    if len(out) > 7000:
                        out = out[:3500] + "\n...[truncated]...\n" + out[-2500:]
                    messages.append({"role": "tool", "tool_call_id": tc.id,
                                     "content": out})

                consecutive_errors = 0
                # context guard: keep system + task + recent turns
                if len(messages) > 46:
                    keep_tail = messages[-34:]
                    while keep_tail and keep_tail[0].get("role") == "tool":
                        keep_tail.pop(0)
                    messages = messages[:2] + keep_tail

            except Exception as e:
                consecutive_errors += 1
                log.error(f"[BIZ] worker {name} error: {e}")
                self._repair_orphans(messages)
                if consecutive_errors >= 3:
                    self._touch_task(task, "blocked",
                                     review_notes=f"Engine error: {str(e)[:300]}")
                    self.set_agent_status(name, "idle")
                    self.post_message(name, "lead", f"Blocked: {task['title']}",
                                      f"I hit repeated engine errors and had to stop: "
                                      f"{str(e)[:300]}. Please requeue or reassign.",
                                      kind="alert", task_id=task["id"])
                    return
                await asyncio.sleep(4 * consecutive_errors)

        if submitted is None:
            submitted = {"summary": "Iteration budget exhausted before submit_work. "
                                    "Partial work may exist in the workspace.",
                         "files": [], "status": "blocked"}

        task["result"] = submitted
        if submitted["status"] == "blocked":
            self._touch_task(task, "blocked")
            self.set_agent_status(name, "idle")
            self.emit("worker_blocked", agent=name, task_id=task["id"])
        else:
            self._touch_task(task, "review")
            self.set_agent_status(name, "idle")
            self.emit("worker_submitted", agent=name, task_id=task["id"],
                      title=task["title"])
            asyncio.create_task(self._review_task(task["id"]))
        self.push_state()

    @staticmethod
    def _repair_orphans(messages: list):
        answered = {m.get("tool_call_id") for m in messages if m.get("role") == "tool"}
        for i in range(len(messages) - 1, -1, -1):
            m = messages[i]
            if m.get("role") == "assistant" and m.get("tool_calls"):
                insert_at = i + 1
                for tc in m["tool_calls"]:
                    if tc["id"] not in answered:
                        messages.insert(insert_at, {
                            "role": "tool", "tool_call_id": tc["id"],
                            "content": "ERROR: interrupted before this ran."})
                        insert_at += 1
                break

    @staticmethod
    def _tool_label(name: str, args: dict) -> str:
        if name == "write_file":
            return f"Writing {os.path.basename(str(args.get('path', '')))}"
        if name == "edit_file":
            return f"Editing {os.path.basename(str(args.get('path', '')))}"
        if name == "read_file":
            return f"Reading {os.path.basename(str(args.get('path', '')))}"
        if name == "bash":
            c = str(args.get("command", ""))[:52]
            return f"Shell: {c}"
        if name == "send_message":
            return f"Messaging {args.get('to', '')}"
        if name == "submit_work":
            return "Submitting work for review"
        if name == "generate_image":
            return "Generating image asset"
        if name in ("search_web", "default_web_search"):
            return f"Researching: {str(args.get('query', args.get('q', '')))[:40]}"
        return name.replace("_", " ")

    # ── Lead review cycle ──────────────────────────────────────

    async def _review_task(self, task_id: str):
        async with self._review_lock:
            task = self.task(task_id)
            if not task or task["status"] != "review":
                return
            worker = task.get("assignee", "?")
            self.emit("review_start", task_id=task_id, title=task["title"])
            result = task.get("result", {})
            ws = self.workspace()
            checks = []
            for rel in result.get("files", [])[:15]:
                p = rel if os.path.isabs(rel) else os.path.join(ws, rel)
                checks.append(f"{rel}: {'EXISTS' if os.path.isfile(p) else 'MISSING'}")
            rnd = task.get("revision_round", 0) + 1
            prompt = LEAD_REVIEW_PROMPT.format(
                title=task["title"], description=task["description"][:1200],
                worker=worker, summary=result.get("summary", "")[:2000],
                files=", ".join(result.get("files", [])) or "(none reported)",
                file_check="; ".join(checks) or "(no files to check)",
                round=rnd, max_rounds=MAX_REVIEW_ROUNDS)
            verdict, notes = "approve", "Accepted."
            try:
                msg, _ = await chat_with_fallback(
                    self.state.get("lead_model", LEAD_DEFAULT_MODEL),
                    [{"role": "user", "content": prompt}],
                    temperature=0.1, max_tokens=800)
                data = extract_json(msg.content or "")
                verdict = str(data.get("verdict", "approve")).lower()
                notes = str(data.get("notes", ""))[:1200]
            except Exception as e:
                log.warning(f"[BIZ] review call failed, auto-approving: {e}")
                notes = "Auto-approved (review engine unavailable)."

            if verdict == "revise" and rnd < MAX_REVIEW_ROUNDS:
                task["revision_round"] = rnd
                self._touch_task(task, "revision", review_notes=notes)
                self.post_message("lead", worker, f"Revision: {task['title']}",
                                  notes, kind="review", task_id=task_id)
                self.emit("review_revise", task_id=task_id, notes=notes[:200])
            else:
                self._touch_task(task, "done", review_notes=notes)
                self.post_message("lead", worker, f"Approved: {task['title']}",
                                  notes or "Great work.", kind="review",
                                  task_id=task_id)
                self.emit("review_approved", task_id=task_id, title=task["title"])
            await self.save()
            self.push_state()

    # ═════════════════════════════════════════════════════════════
    # Lead chat (founder ↔ lead architect, with management tools)
    # ═════════════════════════════════════════════════════════════

    LEAD_TOOLS = [
        {"type": "function", "function": {
            "name": "get_status",
            "description": "Live snapshot: phase, every agent's status, task board counts, recent activity.",
            "parameters": {"type": "object", "properties": {}}}},
        {"type": "function", "function": {
            "name": "inspect_employee",
            "description": "Deep-dive one employee: current task, queue, recent actions.",
            "parameters": {"type": "object", "properties": {
                "name": {"type": "string"}}, "required": ["name"]}}},
        {"type": "function", "function": {
            "name": "message_employee",
            "description": "Send an inbox directive to an employee (or 'all').",
            "parameters": {"type": "object", "properties": {
                "name": {"type": "string"}, "body": {"type": "string"}},
                "required": ["name", "body"]}}},
        {"type": "function", "function": {
            "name": "create_task",
            "description": "Create and queue a new task for an employee.",
            "parameters": {"type": "object", "properties": {
                "title": {"type": "string"}, "description": {"type": "string"},
                "assignee": {"type": "string"}, "priority": {"type": "integer"}},
                "required": ["title", "description", "assignee"]}}},
        {"type": "function", "function": {
            "name": "requeue_task",
            "description": "Requeue a blocked/stale task (optionally reassign it).",
            "parameters": {"type": "object", "properties": {
                "task_id": {"type": "string"}, "assignee": {"type": "string"}},
                "required": ["task_id"]}}},
        {"type": "function", "function": {
            "name": "list_deliverables",
            "description": "List the files the company has produced in its workspace.",
            "parameters": {"type": "object", "properties": {}}}},
    ]

    async def lead_chat(self, user_text: str, thinking_cb: Callable = None):
        """Founder chats with the Lead. Emits live thinking via callback,
        returns the final reply. Serialized: one chat turn at a time."""
        while self._lead_busy:
            await asyncio.sleep(0.3)
        self._lead_busy = True
        try:
            return await self._lead_chat_inner(user_text, thinking_cb)
        finally:
            self._lead_busy = False

    async def _lead_chat_inner(self, user_text: str, thinking_cb):
        def think(label, detail=""):
            if thinking_cb:
                try:
                    thinking_cb(label, detail)
                except Exception:
                    pass

        team_brief = "; ".join(
            f"{a['name']} ({a['title']}, {a.get('status', 'idle')})"
            for a in self.state.get("team", [])) or "(no team yet)"
        system = LEAD_CHAT_SYSTEM.format(
            business=self.state["name"], summary=self.state.get("summary", ""),
            phase=self.state.get("phase"), team_brief=team_brief)

        hist = self._lead_chat_history[-16:]
        messages = ([{"role": "system", "content": system}] + hist
                    + [{"role": "user", "content": user_text}])
        model = self.state.get("lead_model", LEAD_DEFAULT_MODEL)
        final = ""
        for _ in range(8):
            try:
                msg, used = await chat_with_fallback(
                    model, messages, tools=self.LEAD_TOOLS,
                    temperature=0.4, max_tokens=2500)
                model = used
            except Exception as e:
                final = (f"I'm having trouble reaching my reasoning engines right now "
                         f"({str(e)[:120]}). The team keeps working — try me again "
                         f"in a moment.")
                break
            assistant = {"role": "assistant", "content": msg.content or ""}
            if msg.tool_calls:
                assistant["tool_calls"] = [{
                    "id": tc.id, "type": "function",
                    "function": {"name": tc.function.name,
                                 "arguments": tc.function.arguments or "{}"}}
                    for tc in msg.tool_calls]
            messages.append(assistant)
            if not msg.tool_calls:
                final = (msg.content or "").strip()
                break
            for tc in msg.tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                    if not isinstance(args, dict):
                        args = {}
                except json.JSONDecodeError:
                    args = {}
                out = self._lead_tool(tc.function.name, args, think)
                messages.append({"role": "tool", "tool_call_id": tc.id,
                                 "content": out[:6000]})
        if not final:
            final = "Status checked — the team is on it. Ask me anything specific."
        self._lead_chat_history += [{"role": "user", "content": user_text},
                                    {"role": "assistant", "content": final}]
        self._lead_chat_history = self._lead_chat_history[-24:]
        return final

    def _lead_tool(self, name: str, args: dict, think) -> str:
        if name == "get_status":
            think("Checking company status")
            counts = {}
            for t in self.state.get("tasks", []):
                counts[t["status"]] = counts.get(t["status"], 0) + 1
            agents = [f"{a['name']}: {a.get('status', 'idle')}"
                      f"{' — ' + a.get('status_detail', '') if a.get('status_detail') else ''}"
                      for a in self.state.get("team", [])]
            acts = [e.get("label") or e.get("title") or e["type"]
                    for e in self.state.get("activity", [])[-8:]]
            return json.dumps({"phase": self.state.get("phase"),
                               "task_counts": counts, "agents": agents,
                               "recent_activity": acts})
        if name == "inspect_employee":
            who = str(args.get("name", ""))
            think(f"Inspecting {who}")
            a = self.agent(who)
            if not a:
                return f"No employee named {who}."
            their = [{"id": t["id"], "title": t["title"], "status": t["status"]}
                     for t in self.state.get("tasks", [])
                     if t.get("assignee", "").lower() == a["name"].lower()]
            current = next((t for t in their if t["status"] == "in_progress"), None)
            recent = []
            for t in self.state.get("tasks", []):
                if t.get("assignee", "").lower() == a["name"].lower():
                    recent += [l["label"] for l in t.get("log", [])[-5:]]
            return json.dumps({"name": a["name"], "title": a["title"],
                               "status": a.get("status"), "current": current,
                               "queue": their, "recent_actions": recent[-8:]})
        if name == "message_employee":
            who = str(args.get("name", "all"))
            think(f"Messaging {who}")
            self.post_message("lead", who, "Directive from the Lead",
                              str(args.get("body", ""))[:2000])
            return "Delivered."
        if name == "create_task":
            think(f"Creating task for {args.get('assignee', '')}")
            a = self.agent(str(args.get("assignee", "")))
            if not a:
                return f"No employee named {args.get('assignee')}. Team: " + \
                    ", ".join(x["name"] for x in self.state.get("team", []))
            t = self.add_task(str(args.get("title", ""))[:120],
                              str(args.get("description", ""))[:1500],
                              a["name"], int(args.get("priority") or 3))
            asyncio.get_event_loop().create_task(self.save())
            self.push_state()
            return f"Task {t['id']} queued for {a['name']}."
        if name == "requeue_task":
            t = self.task(str(args.get("task_id", "")))
            if not t:
                return "Task not found."
            think(f"Requeuing: {t['title']}")
            if args.get("assignee"):
                a = self.agent(str(args["assignee"]))
                if a:
                    t["assignee"] = a["name"]
            t["revision_round"] = 0
            self._touch_task(t, "queued")
            self.push_state()
            return f"Requeued {t['title']} → {t['assignee']}."
        if name == "list_deliverables":
            think("Listing deliverables")
            files = self.list_files()[:40]
            return json.dumps([f["path"] for f in files]) or "[]"
        return f"Unknown tool {name}"

    # ═════════════════════════════════════════════════════════════
    # Finance (Stripe)
    # ═════════════════════════════════════════════════════════════

    async def stripe_connect(self, secret_key: str) -> dict:
        secret_key = (secret_key or "").strip()
        if not secret_key.startswith("sk_") and not secret_key.startswith("rk_"):
            return {"success": False, "error": "That doesn't look like a Stripe secret key (sk_...)."}
        import requests as _rq

        def _check():
            return _rq.get("https://api.stripe.com/v1/balance",
                           auth=(secret_key, ""), timeout=12)
        try:
            resp = await asyncio.to_thread(_check)
            if resp.status_code != 200:
                detail = resp.json().get("error", {}).get("message", resp.text[:150])
                return {"success": False, "error": f"Stripe rejected the key: {detail}"}
        except Exception as e:
            return {"success": False, "error": f"Could not reach Stripe: {e}"}
        self.set_secret("stripe_secret_key", secret_key)
        self.state["finance"] = {
            "connected": True,
            "key_masked": secret_key[:7] + "…" + secret_key[-4:],
            "mode": "live" if secret_key.startswith("sk_live") else "test",
        }
        self.emit("finance", label="Stripe account connected.")
        await self.save()
        self.push_state()
        return {"success": True}

    async def stripe_overview(self) -> dict:
        key = self.get_secret("stripe_secret_key")
        if not key:
            return {"connected": False}
        import requests as _rq

        def _fetch(url, params=None):
            r = _rq.get(url, auth=(key, ""), params=params or {}, timeout=12)
            r.raise_for_status()
            return r.json()
        try:
            balance = await asyncio.to_thread(
                _fetch, "https://api.stripe.com/v1/balance")
            charges = await asyncio.to_thread(
                _fetch, "https://api.stripe.com/v1/charges", {"limit": 12})
            avail = [{"amount": b["amount"] / 100, "currency": b["currency"].upper()}
                     for b in balance.get("available", [])]
            pend = [{"amount": b["amount"] / 100, "currency": b["currency"].upper()}
                    for b in balance.get("pending", [])]
            recent = [{"amount": c["amount"] / 100,
                       "currency": c["currency"].upper(),
                       "paid": c.get("paid"), "desc": c.get("description") or "",
                       "ts": c.get("created")}
                      for c in charges.get("data", [])]
            return {"connected": True, "available": avail, "pending": pend,
                    "recent": recent,
                    "mode": self.state.get("finance", {}).get("mode", "test"),
                    "key_masked": self.state.get("finance", {}).get("key_masked", "")}
        except Exception as e:
            return {"connected": True, "error": str(e)[:200],
                    "key_masked": self.state.get("finance", {}).get("key_masked", "")}

    async def stripe_disconnect(self):
        self.set_secret("stripe_secret_key", "")
        self.state["finance"] = {"connected": False, "key_masked": "", "mode": ""}
        self.emit("finance", label="Stripe account disconnected.")
        await self.save()
        self.push_state()


# ─────────────────────────────────────────────────────────────────────────────
# Manager (module-level singleton) — owns every business + WS subscribers
# ─────────────────────────────────────────────────────────────────────────────

class BusinessManager:
    def __init__(self):
        self.engines: dict[str, BusinessEngine] = {}
        self.orchestrator = None
        self._subscribers: dict[str, set] = {}   # biz_id -> set of send callables
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def attach_orchestrator(self, orchestrator):
        self.orchestrator = orchestrator
        self._loop = asyncio.get_event_loop()
        self._load_all()
        # 24/7: resume every business that was running when JARVIS shut down
        for eng in self.engines.values():
            if eng.state.get("phase") == "running":
                eng.start_runtime()
                log.info(f"[BIZ] resumed 24/7 operations: {eng.state['name']}")

    def _load_all(self):
        root = _data_root()
        for entry in os.listdir(root):
            if os.path.isfile(os.path.join(root, entry, "business.json")):
                eng = BusinessEngine.load(self, entry)
                if eng:
                    self.engines[entry] = eng

    # ── WS pub/sub ──────────────────────────────────────────────

    def subscribe(self, biz_id: str, send: Callable):
        self._subscribers.setdefault(biz_id, set()).add(send)

    def unsubscribe(self, biz_id: str, send: Callable):
        self._subscribers.get(biz_id, set()).discard(send)

    def broadcast(self, biz_id: str, payload: dict):
        subs = self._subscribers.get(biz_id)
        if not subs:
            return
        data = json.dumps(payload, default=str)
        for send in list(subs):
            try:
                send(data)
            except Exception:
                subs.discard(send)

    # ── lifecycle ───────────────────────────────────────────────

    async def create(self, prompt: str) -> BusinessEngine:
        eng = BusinessEngine.new(self, prompt)
        self.engines[eng.id] = eng
        asyncio.create_task(eng.draft_plan())
        return eng

    def get(self, biz_id: str) -> Optional[BusinessEngine]:
        return self.engines.get(biz_id)

    def overview(self) -> list:
        out = []
        for eng in sorted(self.engines.values(),
                          key=lambda e: -e.state.get("created_at", 0)):
            s = eng.state
            done = sum(1 for t in s.get("tasks", []) if t["status"] == "done")
            out.append({"id": s["id"], "name": s["name"], "phase": s["phase"],
                        "summary": (s.get("summary") or "")[:180],
                        "team": len(s.get("team", [])),
                        "tasks_done": done, "tasks_total": len(s.get("tasks", [])),
                        "created_at": s.get("created_at")})
        return out

    async def delete(self, biz_id: str) -> bool:
        eng = self.engines.pop(biz_id, None)
        if not eng:
            return False
        eng.stop_runtime()
        try:
            await asyncio.to_thread(shutil.rmtree, eng._dir, True)
        except Exception:
            pass
        return True


business_manager = BusinessManager()
