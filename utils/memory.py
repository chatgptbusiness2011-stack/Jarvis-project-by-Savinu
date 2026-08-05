"""
JARVIS Agent — Advanced Cognitive Memory System
Handles hierarchical memory: Semantic (Facts), Episodic (Events), and Procedural (Routines).
Supports per-user account isolation and smart context retrieval.
"""

import json
import os
import datetime
from typing import List, Dict, Any, Optional
from utils.logger import get_logger

log = get_logger(__name__)

# Optional semantic layer (knowledge graph + vector search via cognee).
# Jarvis works fine without it — every call degrades to a no-op.
try:
    from utils.cognee_memory import cognee_memory
except Exception as _e:  # broken install/config must never take memory down
    log.warning(f"Cognee layer not loaded: {_e}")
    cognee_memory = None

class SmartMemoryManager:
    """
    Hierarchical Memory System for JARVIS.
    - Semantic Layer: Durable facts and preferences.
    - Episodic Layer: Narrative history of past interactions.
    - Procedural Layer: Learned routines and workflows.
    """

    def __init__(self, user_name: str, data_dir: str):
        self.user_name = user_name
        self.memory_dir = os.path.join(data_dir, "users", user_name, "memory")
        os.makedirs(self.memory_dir, exist_ok=True)

        # File paths
        self.semantic_path = os.path.join(self.memory_dir, "semantic.json")
        self.episodic_path = os.path.join(self.memory_dir, "episodic.jsonl")
        self.procedural_path = os.path.join(self.memory_dir, "procedural.json")
        self.metadata_path = os.path.join(self.memory_dir, "metadata.json")
        self.interactions_path = os.path.join(self.memory_dir, "interactions.jsonl")

        # In-memory caches
        self.semantic_data = self._load_json(self.semantic_path, {
            "profile": {"name": user_name},
            "preferences": {},
            "favorites": {},
            "facts": []
        })
        self.procedural_data = self._load_json(self.procedural_path, self._default_procedural_data())
        self.metadata = self._load_json(self.metadata_path, {
            "last_interaction": None,
            "total_episodes": 0,
            "personality_summary": "User is professional and prefers concise communication."
        })
        self._migrate_procedural_memory()

        # Kick off the semantic layer in the background (non-blocking).
        if cognee_memory:
            try:
                cognee_memory.initialize_for_user(user_name)
            except Exception as e:
                log.warning(f"Cognee init skipped: {e}")

    def _load_json(self, path: str, default: Any) -> Any:
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                log.error(f"Failed to load memory file {path}: {e}")
                return default
        return default

    def _default_procedural_data(self) -> Dict[str, Any]:
        return {
            "routines": [],
            "learned_workflows": {},
        }

    def _migrate_procedural_memory(self):
        """Clean deprecated seed data without overwriting user-learned routines."""
        routines = self.procedural_data.setdefault("routines", [])
        self.procedural_data["routines"] = [
            r for r in routines
            if str(r.get("name", "")).lower() != "morning stream setup"
        ]
        self.procedural_data.setdefault("learned_workflows", {})
        self.save_all()

    def _save_json(self, path: str, data: Any):
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4, ensure_ascii=False)
        except Exception as e:
            log.error(f"Failed to save memory file {path}: {e}")

    def save_all(self):
        """Save all memory layers to disk."""
        self._save_json(self.semantic_path, self.semantic_data)
        self._save_json(self.procedural_path, self.procedural_data)
        self._save_json(self.metadata_path, self.metadata)

    # --- Semantic Layer (Facts) ---

    def add_fact(self, fact: str, category: str = "general"):
        """Add a permanent fact about the user."""
        entry = {
            "fact": fact,
            "timestamp": datetime.datetime.now().isoformat(),
            "category": category
        }
        if "facts" not in self.semantic_data:
            self.semantic_data["facts"] = []
        
        # Avoid exact duplicates
        if not any(f["fact"] == fact for f in self.semantic_data["facts"]):
            self.semantic_data["facts"].append(entry)
            self.save_all()
            log.info(f"Learned new fact: {fact}")
            if cognee_memory:
                cognee_memory.add_text(fact, kind="fact")

    def update_preference(self, key: str, value: Any):
        """Update a specific user preference."""
        self.semantic_data["preferences"][key] = value
        self.save_all()

    def add_routine(self, routine: Dict[str, Any]):
        """Store a user-taught routine without creating domain assumptions."""
        routines = self.procedural_data.setdefault("routines", [])
        name = routine.get("name", "").strip()
        if not name:
            return

        normalized = {
            "name": name,
            "trigger": routine.get("trigger", "startup"),
            "triggers": routine.get("triggers", ["startup", "session_start"]),
            "description": routine.get("description", ""),
            "user_goal": routine.get("user_goal", "reduce setup friction"),
            "steps": [
                {
                    "kind": s.get("kind") or s.get("action"),
                    **{k: v for k, v in s.items() if k not in ("kind", "action")}
                }
                for s in routine.get("steps", [])
            ],
        }

        for idx, existing in enumerate(routines):
            if str(existing.get("name", "")).lower() == name.lower():
                routines[idx] = normalized
                self.save_all()
                return

        routines.append(normalized)
        self.save_all()

    # --- Episodic Layer (Events) ---

    def log_episode(self, event_type: str, description: str, outcome: str = "success"):
        """Log a significant event for long-term recall."""
        episode = {
            "timestamp": datetime.datetime.now().isoformat(),
            "type": event_type,
            "description": description,
            "outcome": outcome
        }
        try:
            with open(self.episodic_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(episode, ensure_ascii=False) + "\n")
            self.metadata["total_episodes"] += 1
            self._save_json(self.metadata_path, self.metadata)
            if cognee_memory:
                cognee_memory.add_text(
                    f"{episode['timestamp'][:16]} {event_type}: {description}",
                    kind="episode",
                )
        except Exception as e:
            log.error(f"Failed to log episode: {e}")

    # --- Context Synthesis (Solving the Window Problem) ---

    def get_context_summary(self, query: str = "") -> str:
        """
        Returns a synthesized context string for the LLM.
        This pulls from all layers based on relevance.
        """
        # 1. User Profile & Preferences
        profile = self.semantic_data.get("profile", {})
        prefs = self.semantic_data.get("preferences", {})
        
        summary = f"--- USER PROFILE: {profile.get('name', 'Sir')} ---\n"
        if prefs:
            summary += "Preferences: " + ", ".join([f"{k}={v}" for k, v in prefs.items()]) + "\n"
        
        # 2. Memories relevant to the current query (semantic vector search)
        semantic_hits: List[str] = []
        if query and cognee_memory:
            # Short timeout: prompt building must never stall on search.
            semantic_hits = cognee_memory.search(query, top_k=5, timeout=3.0)
        if semantic_hits:
            summary += ("Memories relevant to the current request "
                        "(semantic search):\n- " + "\n- ".join(semantic_hits) + "\n")

        # 3. Key Facts (recency fallback — always included so memory works
        # even while the semantic layer is warming up or disabled)
        facts = self.semantic_data.get("facts", [])
        if facts:
            relevant_facts = facts[-10:]
            summary += "Notable Facts:\n- " + "\n- ".join([f["fact"] for f in relevant_facts]) + "\n"

        # 3. Recent Episodes (Episodic)
        # We could read the last few lines of the episodic file
        summary += "\n--- RECENT SIGNIFICANT EVENTS ---\n"
        episodes = self._get_recent_episodes(5)
        if episodes:
            for ep in episodes:
                summary += f"- [{ep['timestamp'][:10]}] {ep['type']}: {ep['description']}\n"
        else:
            summary += "No significant recent events logged.\n"

        # 4. Routine/Procedural
        routines = self.procedural_data.get("routines", [])
        if routines:
            summary += "\n--- DETECTED ROUTINES ---\n"
            for r in routines:
                summary += f"- {r.get('name')}: {r.get('description')}\n"

        # 5. Learned behavior patterns + live predictions
        patterns = self.analyze_patterns()
        if patterns:
            summary += "\n--- LEARNED BEHAVIOR PATTERNS ---\n"
            if patterns.get("top_topics"):
                summary += f"Frequent topics: {', '.join(patterns['top_topics'])}\n"
            if patterns.get("peak_hours"):
                summary += ("Most active hours: "
                            + ", ".join(f"{h}:00" for h in patterns["peak_hours"]) + "\n")
            if patterns.get("busiest_days"):
                summary += f"Busiest days: {', '.join(patterns['busiest_days'])}\n"
            if patterns.get("recurring_problems"):
                summary += ("Recurring problem areas: "
                            + ", ".join(patterns["recurring_problems"]) + "\n")
            preds = self.get_predictions()
            if preds:
                summary += ("Predictions for right now (offer these proactively "
                            "when natural):\n- " + "\n- ".join(preds) + "\n")

        return summary

    def _get_recent_episodes(self, count: int = 5) -> List[Dict]:
        if not os.path.exists(self.episodic_path):
            return []
        try:
            with open(self.episodic_path, "r", encoding="utf-8") as f:
                lines = f.readlines()
                last_lines = lines[-count:]
                return [json.loads(l) for l in last_lines]
        except Exception:
            return []

    # --- Behavioral Patterns & Prediction ---

    _STOPWORDS = {
        "the", "a", "an", "and", "or", "but", "for", "with", "about", "into",
        "please", "can", "you", "your", "jarvis", "what", "when", "where",
        "how", "why", "who", "this", "that", "these", "those", "there",
        "have", "has", "had", "will", "would", "could", "should", "shall",
        "just", "like", "want", "need", "make", "made", "get", "got", "let",
        "from", "them", "they", "then", "than", "some", "any", "all", "not",
        "now", "new", "out", "off", "are", "was", "were", "been", "being",
        "its", "his", "her", "him", "she", "our", "their", "mine", "very",
    }
    _PROBLEM_MARKERS = ("error", "fail", "broken", "not working", "doesn't work",
                        "won't", "crash", "stuck", "issue", "problem",
                        "help me", "wrong", "again")
    _DAYPARTS = [(5, 12, "morning"), (12, 17, "afternoon"),
                 (17, 22, "evening"), (22, 29, "night")]  # 22–05 wraps

    @classmethod
    def _daypart(cls, hour: int) -> str:
        h = hour if hour >= 5 else hour + 24
        for lo, hi, name in cls._DAYPARTS:
            if lo <= h < hi:
                return name
        return "day"

    @classmethod
    def _keywords(cls, text: str, limit: int = 6) -> List[str]:
        words = [w.strip(".,!?:;\"'()[]").lower() for w in text.split()]
        return [w for w in words
                if len(w) > 3 and w.isalpha() and w not in cls._STOPWORDS][:limit]

    def log_interaction(self, text: str, kind: str = "command"):
        """Record every user request so patterns can be learned over time."""
        if not (text or "").strip():
            return
        low = text.lower()
        if kind == "command" and any(m in low for m in self._PROBLEM_MARKERS):
            kind = "problem"
        now = datetime.datetime.now()
        entry = {
            "ts": now.isoformat(),
            "hour": now.hour,
            "weekday": now.strftime("%A"),
            "kind": kind,
            "keywords": self._keywords(text),
        }
        try:
            with open(self.interactions_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception as e:
            log.error(f"Failed to log interaction: {e}")

    def _recent_interactions(self, count: int = 600) -> List[Dict]:
        if not os.path.exists(self.interactions_path):
            return []
        try:
            with open(self.interactions_path, "r", encoding="utf-8") as f:
                lines = f.readlines()[-count:]
            return [json.loads(l) for l in lines if l.strip()]
        except Exception:
            return []

    def analyze_patterns(self) -> Dict[str, Any]:
        """Aggregate the interaction log into human-readable habits."""
        rows = self._recent_interactions()
        if len(rows) < 5:
            return {}
        by_daypart: Dict[str, Dict[str, int]] = {}
        hour_counts: Dict[int, int] = {}
        topic_counts: Dict[str, int] = {}
        problem_topics: Dict[str, int] = {}
        weekday_counts: Dict[str, int] = {}
        for r in rows:
            hour_counts[r["hour"]] = hour_counts.get(r["hour"], 0) + 1
            weekday_counts[r["weekday"]] = weekday_counts.get(r["weekday"], 0) + 1
            dp = self._daypart(r["hour"])
            bucket = by_daypart.setdefault(dp, {})
            for k in r.get("keywords", []):
                topic_counts[k] = topic_counts.get(k, 0) + 1
                bucket[k] = bucket.get(k, 0) + 1
                if r.get("kind") == "problem":
                    problem_topics[k] = problem_topics.get(k, 0) + 1
        top = lambda d, n: [k for k, _ in
                            sorted(d.items(), key=lambda kv: -kv[1])[:n]]
        peak_hours = top(hour_counts, 3)
        return {
            "sample_size": len(rows),
            "peak_hours": peak_hours,
            "busiest_days": top(weekday_counts, 2),
            "top_topics": top(topic_counts, 8),
            "daypart_topics": {dp: top(b, 4) for dp, b in by_daypart.items()},
            "recurring_problems": top(problem_topics, 4),
        }

    def get_predictions(self) -> List[str]:
        """What the user probably wants right now — for greeting hints,
        proactive suggestions, and the system prompt."""
        p = self.analyze_patterns()
        if not p:
            return []
        now = datetime.datetime.now()
        dp = self._daypart(now.hour)
        out: List[str] = []
        dp_topics = (p.get("daypart_topics") or {}).get(dp) or []
        if dp_topics:
            out.append(f"It's {dp} — you usually work on "
                       f"{', '.join(dp_topics[:2])} around now.")
        for r in self.procedural_data.get("routines", []):
            trigs = [str(t).lower() for t in r.get("triggers", [])]
            if dp in trigs or "session_start" in trigs or "startup" in trigs:
                out.append(f"Routine ready: {r.get('name')} — say the word to run it.")
                break
        if p.get("recurring_problems"):
            out.append("You've had recurring trouble with "
                       f"{', '.join(p['recurring_problems'][:2])} — "
                       "I can watch for that proactively.")
        if p.get("top_topics"):
            out.append(f"Your current focus areas: {', '.join(p['top_topics'][:3])}.")
        return out[:4]

    def detect_routine(self, event: str):
        """Kept for compatibility — pattern learning now lives in
        log_interaction / analyze_patterns / get_predictions."""
        pass

# Legacy support / Singleton for main app
# In a multi-user app, we'll initialize this per-session
class JarvisMemory:
    """Wrapper to maintain compatibility while transitioning to SmartMemoryManager."""
    def __init__(self):
        # Default to a generic user until auth is complete
        # The orchestrator will re-initialize this properly
        self.manager = None
        self._generic_data = {"user_name": "Sir", "facts": []}

    def initialize_for_user(self, user_name: str, data_dir: str):
        self.manager = SmartMemoryManager(user_name, data_dir)

    def get_summary(self, query: str = "") -> str:
        if self.manager:
            return self.manager.get_context_summary(query)
        return f"User Name: {self._generic_data['user_name']}\nFacts learned: None (Awaiting Login)"

    def add_fact(self, fact: str):
        if self.manager:
            self.manager.add_fact(fact)
        else:
            self._generic_data["facts"].append(fact)

    def add_routine(self, routine: Dict[str, Any]):
        if self.manager:
            self.manager.add_routine(routine)

    def set_user_name(self, name: str):
        if self.manager:
            self.manager.semantic_data["profile"]["name"] = name
            self.manager.save_all()
        else:
            self._generic_data["user_name"] = name

    def log_interaction(self, text: str, kind: str = "command"):
        if self.manager:
            self.manager.log_interaction(text, kind)

    def get_predictions(self) -> List[str]:
        if self.manager:
            return self.manager.get_predictions()
        return []

    def search_semantic(self, query: str, deep: bool = False) -> List[str]:
        """Search the cognee knowledge graph. deep=True uses LLM graph
        completion (slower, richer); otherwise fast local vector search."""
        if cognee_memory:
            return cognee_memory.search(query, top_k=8, deep=deep)
        return []
