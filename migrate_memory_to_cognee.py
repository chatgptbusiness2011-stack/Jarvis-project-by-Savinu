"""
One-time migration: ingest each user's existing JSON memories
(semantic.json facts + episodic.jsonl) into the cognee knowledge graph.

Safe to re-run — cognee deduplicates identical documents by content hash.

Usage:
    .venv\\Scripts\\python.exe migrate_memory_to_cognee.py [user_name]
    (no argument = migrate every user found under data/users/)
"""

import json
import os
import sys
import time

# Moderate request rate during bulk migration — nested instructor retries
# can burst past cognee's limiter accounting on strict free tiers.
os.environ.setdefault("LLM_RATE_LIMIT_REQUESTS", "15")

from utils.paths import get_data_dir
from utils.cognee_memory import cognee_memory


def collect_texts(memory_dir: str) -> list[str]:
    texts: list[str] = []

    semantic_path = os.path.join(memory_dir, "semantic.json")
    if os.path.exists(semantic_path):
        with open(semantic_path, "r", encoding="utf-8") as f:
            semantic = json.load(f)
        profile = semantic.get("profile", {})
        if profile.get("name"):
            texts.append(f"[fact] The user's name is {profile['name']}.")
        for key, value in (semantic.get("preferences") or {}).items():
            texts.append(f"[fact] User preference: {key} = {value}")
        for fav_kind, fav in (semantic.get("favorites") or {}).items():
            texts.append(f"[fact] User favorite {fav_kind}: {fav}")
        for entry in semantic.get("facts", []):
            fact = entry.get("fact", "").strip()
            if fact:
                texts.append(f"[fact] {fact}")

    episodic_path = os.path.join(memory_dir, "episodic.jsonl")
    if os.path.exists(episodic_path):
        with open(episodic_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    ep = json.loads(line)
                except json.JSONDecodeError:
                    continue
                desc = ep.get("description", "").strip()
                if desc:
                    ts = str(ep.get("timestamp", ""))[:16]
                    texts.append(f"[episode] {ts} {ep.get('type', 'event')}: {desc}")

    return texts


def migrate_user(user_name: str, memory_dir: str):
    texts = collect_texts(memory_dir)
    if not texts:
        print(f"  {user_name}: nothing to migrate.")
        return

    print(f"  {user_name}: ingesting {len(texts)} memories...")
    cognee_memory.initialize_for_user(user_name)
    if not cognee_memory.wait_ready(timeout=300):
        raise RuntimeError("Cognee failed to initialize — check logs above.")
    cognee_memory.ingest_blocking(texts)
    print(f"  {user_name}: building knowledge graph (LLM calls — may take a few minutes)...")

    # Cognify is incremental per document, so on a rate-limit failure we
    # wait for the free-tier quota window to reset and resume.
    attempts = 8
    for attempt in range(1, attempts + 1):
        try:
            cognee_memory.cognify_blocking(timeout=1800)
            break
        except Exception as e:
            if attempt == attempts:
                raise
            print(f"  {user_name}: cognify attempt {attempt} failed "
                  f"({str(e)[:120]}) — waiting 90s for quota reset...")
            time.sleep(90)
    print(f"  {user_name}: done.")


def main():
    users_root = os.path.join(get_data_dir(), "users")
    if not os.path.isdir(users_root):
        print(f"No users directory at {users_root} — nothing to migrate.")
        return

    only_user = sys.argv[1] if len(sys.argv) > 1 else None
    targets = []
    for name in os.listdir(users_root):
        if only_user and name != only_user:
            continue
        memory_dir = os.path.join(users_root, name, "memory")
        if os.path.isdir(memory_dir):
            targets.append((name, memory_dir))

    if not targets:
        print("No matching users with memory data found.")
        return

    print(f"Migrating {len(targets)} user(s) into cognee...")
    for name, memory_dir in targets:
        migrate_user(name, memory_dir)
    print("Migration complete.")


if __name__ == "__main__":
    main()
