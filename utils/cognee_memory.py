"""
JARVIS Agent — Cognee Semantic Memory Layer
Optional knowledge-graph + vector memory on top of the JSON-based
SmartMemoryManager. Fully local storage (SQLite + LanceDB + Kuzu on D:),
Gemini free tier for graph extraction, fastembed for local embeddings.

Design rules:
- Never block the conversation: writes are fire-and-forget, cognify is
  debounced and runs on a dedicated worker thread with its own event loop.
- Never break Jarvis: if cognee is missing or misconfigured, every call
  becomes a silent no-op / empty result.
"""

import os
import re
import threading
import asyncio
import concurrent.futures
from typing import List, Optional

from utils.logger import get_logger

log = get_logger(__name__)

# Where cognee keeps its databases and where model caches live.
# D: has the space; C: is nearly full.
COGNEE_DATA_ROOT = os.environ.get("COGNEE_DATA_ROOT", r"D:\cognee-data")
MODEL_CACHE_DIR = os.environ.get("JARVIS_MODEL_CACHE", r"D:\hf-cache")

# Seconds of quiet after the last add() before a cognify pass runs.
COGNIFY_DEBOUNCE_S = 30.0
SEARCH_TIMEOUT_S = 12.0


def _configure_env():
    """Set cognee/fastembed env vars before cognee is imported.

    setdefault so anything explicitly set in .env wins.
    """
    import config  # loads .env

    os.environ.setdefault("HF_HOME", MODEL_CACHE_DIR)
    os.environ.setdefault("FASTEMBED_CACHE_PATH", MODEL_CACHE_DIR)

    # Storage on D: — must be set BEFORE cognee is imported, otherwise it
    # defaults to site-packages on the nearly-full C: drive.
    os.environ.setdefault("DATA_ROOT_DIRECTORY", os.path.join(COGNEE_DATA_ROOT, "data"))
    os.environ.setdefault("SYSTEM_ROOT_DIRECTORY", os.path.join(COGNEE_DATA_ROOT, "system"))

    # Primary LLM: Zen free models (OpenAI-compatible, no strict RPM cap like
    # Gemini's 20/min free tier which cognify's parallel extraction blows past).
    # Fallback: Gemini, if Zen is down.
    os.environ.setdefault("LLM_PROVIDER", "custom")
    os.environ.setdefault("LLM_MODEL", "openai/deepseek-v4-flash-free")
    os.environ.setdefault("LLM_ENDPOINT", config.ZEN_BASE_URL)
    os.environ.setdefault("LLM_API_KEY", config.ZEN_API_KEY or "no-key-required")
    if config.GOOGLE_GEMINI_API_KEY:
        os.environ.setdefault("FALLBACK_MODEL", "gemini/gemini-2.5-flash")
        os.environ.setdefault("FALLBACK_API_KEY", config.GOOGLE_GEMINI_API_KEY)

    # Keep a gentle request rate — free endpoints throttle bursts too.
    os.environ.setdefault("LLM_RATE_LIMIT_ENABLED", "true")
    os.environ.setdefault("LLM_RATE_LIMIT_REQUESTS", "20")
    os.environ.setdefault("LLM_RATE_LIMIT_INTERVAL", "60")
    # The pre-pipeline connection test is NOT rate-limited and burns free-tier
    # quota on every add/cognify run — skip it (config is known-good).
    os.environ.setdefault("COGNEE_SKIP_CONNECTION_TEST", "true")
    # Session memory makes extra LLM calls on every search — off to protect
    # the free-tier quota; Jarvis keeps its own conversation history anyway.
    os.environ.setdefault("CACHING", "false")

    # Local, free embeddings — no API quota involved.
    os.environ.setdefault("EMBEDDING_PROVIDER", "fastembed")
    os.environ.setdefault("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
    os.environ.setdefault("EMBEDDING_DIMENSIONS", "384")
    os.environ.setdefault("EMBEDDING_MAX_TOKENS", "256")


class CogneeMemory:
    """Per-user semantic memory backed by cognee. Safe to use even when
    cognee is unavailable (all methods degrade to no-ops)."""

    def __init__(self):
        self._cognee = None
        self._SearchType = None
        self._available: Optional[bool] = None  # None = not yet probed
        self._ready_event = threading.Event()
        self._init_lock = threading.Lock()
        self._dataset = "jarvis_default"
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._cognify_timer: Optional[threading.Timer] = None
        self._dirty = False          # adds pending a cognify pass
        self._cognify_running = threading.Lock()

    # ── lifecycle ────────────────────────────────────────────────

    def initialize_for_user(self, user_name: str):
        """Called by SmartMemoryManager once the user is known.
        Heavy setup (cognee import, first model download) runs on a
        background thread so login is never delayed."""
        safe = re.sub(r"[^a-zA-Z0-9_]", "_", user_name.strip().lower()) or "default"
        self._dataset = f"jarvis_{safe}"

        def _init():
            if self._ensure_ready():
                log.info(f"Cognee semantic memory ready (dataset: {self._dataset})")

        threading.Thread(target=_init, name="cognee-init", daemon=True).start()

    def wait_ready(self, timeout: float = 0.0) -> bool:
        """True once cognee is usable. timeout=0 → non-blocking check."""
        if self._available is not None:
            return self._available
        if timeout <= 0:
            return False
        self._ready_event.wait(timeout)
        return bool(self._available)

    def _ensure_ready(self) -> bool:
        with self._init_lock:
            if self._available is not None:
                return self._available
            ok = self._do_init()
            self._available = ok
            self._ready_event.set()
            return ok

    def _do_init(self) -> bool:
        try:
            _configure_env()
            os.makedirs(COGNEE_DATA_ROOT, exist_ok=True)
            os.makedirs(MODEL_CACHE_DIR, exist_ok=True)
            import cognee
            from cognee.modules.search.types import SearchType
            cognee.config.data_root_directory(os.path.join(COGNEE_DATA_ROOT, "data"))
            cognee.config.system_root_directory(os.path.join(COGNEE_DATA_ROOT, "system"))
            self._cognee = cognee
            self._SearchType = SearchType
            self._start_worker()
            self._warmup()
            return True
        except Exception as e:
            log.warning(f"Cognee unavailable — semantic memory disabled: {e}")
            return False

    def _warmup(self):
        """Fire a throwaway search so the vector engine + embedding model
        are loaded before the first real query (cold search is ~10s)."""

        async def _w():
            try:
                await self._cognee.search(
                    query_type=self._SearchType.CHUNKS,
                    query_text="warmup",
                    datasets=[self._dataset],
                    top_k=1,
                )
            except Exception:
                pass  # empty dataset etc. — warmup is best-effort

        self._submit(_w())

    def _start_worker(self):
        """Dedicated thread + event loop so cognee's async work never
        touches Jarvis's main loop."""
        self._loop = asyncio.new_event_loop()

        def _run():
            asyncio.set_event_loop(self._loop)
            self._loop.run_forever()

        self._thread = threading.Thread(target=_run, name="cognee-worker", daemon=True)
        self._thread.start()

    def _submit(self, coro) -> concurrent.futures.Future:
        return asyncio.run_coroutine_threadsafe(coro, self._loop)

    # ── writes (fire-and-forget) ─────────────────────────────────

    def add_text(self, text: str, kind: str = "fact"):
        """Queue a memory for ingestion. Returns immediately."""
        text = (text or "").strip()
        if not text or not self.wait_ready():
            return  # not ready yet — the JSON layer still has it

        payload = f"[{kind}] {text}"

        async def _add():
            try:
                await self._cognee.add(payload, dataset_name=self._dataset)
                self._dirty = True
            except Exception as e:
                log.warning(f"Cognee add failed: {e}")

        fut = self._submit(_add())
        fut.add_done_callback(lambda f: self._schedule_cognify())

    def _schedule_cognify(self):
        """Debounce: run cognify only after a quiet period, so bursts of
        facts become one LLM pass (kind to the Gemini free tier)."""
        if not self._dirty:
            return
        if self._cognify_timer:
            self._cognify_timer.cancel()
        self._cognify_timer = threading.Timer(COGNIFY_DEBOUNCE_S, self._run_cognify)
        self._cognify_timer.daemon = True
        self._cognify_timer.start()

    def _run_cognify(self):
        if not self._dirty or not self._available:
            return
        if not self._cognify_running.acquire(blocking=False):
            # A pass is already running; try again later.
            self._schedule_cognify()
            return
        self._dirty = False

        async def _cognify():
            try:
                await self._cognee.cognify(datasets=[self._dataset])
                log.info("Cognee graph updated in background.")
            except Exception as e:
                log.warning(f"Cognee cognify failed (will retry on next add): {e}")
                self._dirty = True
            finally:
                self._cognify_running.release()

        self._submit(_cognify())

    def ingest_blocking(self, texts: List[str], timeout: float = 600.0):
        """Add many memories synchronously (migration / smoke tests).
        Does NOT cognify — call cognify_blocking() after."""
        texts = [t.strip() for t in texts if t and t.strip()]
        if not texts:
            return
        if not self._ensure_ready():
            raise RuntimeError("Cognee is not available — check install/config.")

        async def _add_all():
            # One batched pipeline run — far cheaper than per-item adds.
            await self._cognee.add(texts, dataset_name=self._dataset)

        self._submit(_add_all()).result(timeout=timeout)
        self._dirty = True

    def cognify_blocking(self, timeout: float = 600.0):
        """Synchronous cognify — for the migration script / smoke tests."""
        if not self._ensure_ready():
            raise RuntimeError("Cognee is not available — check install/config.")

        async def _cognify():
            await self._cognee.cognify(datasets=[self._dataset])

        self._submit(_cognify()).result(timeout=timeout)
        self._dirty = False

    # ── reads ────────────────────────────────────────────────────

    def search(self, query: str, top_k: int = 5, deep: bool = False,
               timeout: float = SEARCH_TIMEOUT_S) -> List[str]:
        """Semantic search over the user's memory graph.

        deep=False → pure vector chunk search (fast, no LLM call).
        deep=True  → graph completion (LLM-synthesized answer, slower).
        Returns [] on any failure or if the layer isn't ready yet.
        """
        query = (query or "").strip()
        if not query or not self.wait_ready():
            return []

        search_type = (self._SearchType.GRAPH_COMPLETION if deep
                       else self._SearchType.CHUNKS)

        async def _search():
            return await self._cognee.search(
                query_type=search_type,
                query_text=query,
                datasets=[self._dataset],
                top_k=top_k,
            )

        try:
            results = self._submit(_search()).result(timeout=timeout)
        except Exception as e:
            log.warning(f"Cognee search failed: {e}")
            return []

        out: List[str] = []

        def _collect(item):
            if item is None:
                return
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, (list, tuple)):
                for sub in item:
                    _collect(sub)
            elif isinstance(item, dict):
                # cognee 1.4 wraps hits as {'dataset_id':…, 'search_result': [...]}
                inner = (item.get("search_result") or item.get("text")
                         or item.get("content") or item.get("chunk"))
                if inner is not None:
                    _collect(inner)
            else:
                text = getattr(item, "text", None) or getattr(item, "content", None)
                if text:
                    out.append(str(text))

        _collect(results)
        return [t.strip() for t in out if t and t.strip()][:top_k]


# Module-level singleton, mirroring how JarvisMemory is used.
cognee_memory = CogneeMemory()
