"""
Video Agent Clients — Pre-built AsyncOpenAI clients for the 5-agent parallel pipeline.

Pipeline Architecture:
  Agent 1: Skeleton Generator       (OpenRouter / Free Router)     ── asyncio.gather
  Agent 2: Animation Detail Engine  (OpenRouter / Free Router) ──┘
  Agent 3: Design & Visual Engine   (OpenRouter / Free Router) sequential
  Agent 4: Asset-Integration & Sync (OpenRouter / Free Router) sequential
  Agent 5: Validation & Refactor    (OpenRouter / Free Router) sequential

Each function call returns a fresh dict of {client, model} pairs.
All use existing API keys from config.py — no new secrets needed.
"""

import config
from openai import AsyncOpenAI


def get_video_clients() -> dict:
    """
    Create and return the five specialized LLM clients for video generation.

    Returns dict with keys: 'skeleton', 'animation', 'design', 'asset_sync', 'validator'
    Each value is a dict with 'client' (AsyncOpenAI) and 'model' (str).
    """
    return {
        "skeleton": {
            "client": AsyncOpenAI(
                base_url=config.VIDEO_SKELETON_BASE_URL,
                api_key=config.VIDEO_SKELETON_API_KEY,
                timeout=120.0,  # Thinking models can be slow
            ),
            "model": config.VIDEO_SKELETON_MODEL,
        },
        "animation": {
            "client": AsyncOpenAI(
                base_url=config.VIDEO_ANIMATION_BASE_URL,
                api_key=config.VIDEO_ANIMATION_API_KEY,
                timeout=90.0,
            ),
            "model": config.VIDEO_ANIMATION_MODEL,
        },
        "design": {
            "client": AsyncOpenAI(
                base_url=config.VIDEO_DESIGN_BASE_URL,
                api_key=config.VIDEO_DESIGN_API_KEY,
                timeout=120.0,  # Design generation can be complex
            ),
            "model": config.VIDEO_DESIGN_MODEL,
        },
        "asset_sync": {
            "client": AsyncOpenAI(
                base_url=config.VIDEO_ASSET_SYNC_BASE_URL,
                api_key=config.VIDEO_ASSET_SYNC_API_KEY,
                timeout=90.0,
            ),
            "model": config.VIDEO_ASSET_SYNC_MODEL,
        },
        "validator": {
            "client": AsyncOpenAI(
                base_url=config.VIDEO_VALIDATOR_BASE_URL,
                api_key=config.VIDEO_VALIDATOR_API_KEY,
                timeout=90.0,
            ),
            "model": config.VIDEO_VALIDATOR_MODEL,
        },
    }
