"""
Music Generation Skill — the single `generate_music` entry point.

Ask JARVIS for a song by chat or voice and this runs a LOCAL model — nothing
leaves the machine. Two engines (see core/music_engine.py):

  ACE-Step 1.5      full songs, real vocals, lyrics, up to 10 minutes
  Stable Audio Open fast instrumental loops / beds, up to 11 seconds

Lyrics follow the same rule as the video skill's voiceover: if the user hands
them over we use them verbatim; if they want a sung track and didn't write any,
JARVIS writes them first, then sings them.

The engine popup only appears when both engines could actually do the job —
asking "ACE-Step or Stable Audio?" for a track with lyrics would be a fake
choice, since only one of them can sing.
"""

import re

from skills.base_skill import BaseSkill, SkillResult
from core.music_engine import (
    ENGINE_OPTIONS,
    ENGINES,
    estimate_seconds,
    engine_installed,
    music_engine,
)
from utils.logger import get_logger

log = get_logger(__name__)

LYRICS_SYSTEM = (
    "You are a professional songwriter. Write original song lyrics — never "
    "reproduce or closely imitate existing copyrighted songs.\n"
    "Format them with structure tags on their own lines, exactly like:\n"
    "[Verse]\n...\n[Chorus]\n...\n[Verse 2]\n...\n[Bridge]\n...\n[Outro]\n\n"
    "Rules: keep it singable, concrete imagery over abstraction, and size the "
    "song to the requested duration (roughly 8-12 sung lines per 30 seconds). "
    "Output ONLY the lyrics with their tags — no title, no commentary, no "
    "markdown fences."
)


async def write_lyrics(brief: str, duration: float = 60, style: str = "") -> str:
    """Have the model pool draft structured lyrics for ACE-Step."""
    from core.business_builder import chat_with_fallback

    ask = f"Write song lyrics for: {brief}"
    if style:
        ask += f"\nMusical style: {style}"
    ask += f"\nTarget length: about {int(duration)} seconds of music."

    msg, model = await chat_with_fallback(
        "openrouter/free",
        [{"role": "system", "content": LYRICS_SYSTEM},
         {"role": "user", "content": ask}],
        temperature=0.85, max_tokens=1200,
    )
    text = (msg.content or "").strip()
    text = re.sub(r"^```[a-z]*\n|\n```$", "", text).strip()
    log.info(f"[Music] lyrics written by {model} ({len(text)} chars)")
    return text


def pick_engine(has_lyrics: bool, duration: float, requested: str = None) -> tuple:
    """Return (engine, reason). `None` engine means: ask the user."""
    if requested in ENGINES:
        return requested, "you asked for it"
    if has_lyrics:
        return "acestep", "only ACE-Step can sing lyrics"
    if duration and float(duration) > ENGINES["sao"]["max_secs"]:
        return "acestep", f"Stable Audio tops out at {ENGINES['sao']['max_secs']}s"
    return None, ""


class MusicGenerationSkill(BaseSkill):
    name = "generate_music"
    description = (
        "Generate original music with a LOCAL AI model running on this machine. "
        "Use whenever the user asks to create, compose, make or write a song, "
        "track, beat, loop, jingle, background music, theme or sound bed. "
        "Handles full songs WITH SUNG VOCALS: if the user supplies lyrics they "
        "are used exactly; if they want a song with vocals but give no lyrics, "
        "JARVIS writes the lyrics automatically first. Also does fast "
        "instrumental loops. The finished track is saved and previewed in the HUD."
    )
    timeout = 5400.0

    def get_tool_definition(self):
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "prompt": {
                            "type": "string",
                            "description": (
                                "Musical description: genre, mood, instruments, tempo, "
                                "vocal type. E.g. 'melancholy indie folk, fingerpicked "
                                "acoustic guitar, warm female vocal, 82 BPM'."
                            )
                        },
                        "title": {
                            "type": "string",
                            "description": "Short name for the track (e.g. 'midnight-drive')."
                        },
                        "duration_in_seconds": {
                            "type": "number",
                            "description": (
                                "Length in seconds. ACE-Step: 10-600. Stable Audio: up to 11. "
                                "Default 60 for songs, 11 for loops."
                            )
                        },
                        "lyrics": {
                            "type": "string",
                            "description": (
                                "The EXACT lyrics to sing, if the user provided them. "
                                "Use structure tags like [Verse] / [Chorus] on their own lines. "
                                "Omit if the user didn't give any."
                            )
                        },
                        "auto_lyrics": {
                            "type": "string", "enum": ["true", "false"],
                            "description": (
                                "'true' → the user wants a song WITH VOCALS but didn't supply "
                                "lyrics, so JARVIS should write them. Set 'false' for a purely "
                                "instrumental track."
                            )
                        },
                        "engine": {
                            "type": "string", "enum": ["acestep", "sao"],
                            "description": (
                                "ONLY set if the user explicitly named a model. Otherwise omit — "
                                "JARVIS picks, or asks via a GUI popup."
                            )
                        },
                        "seed": {
                            "type": "number",
                            "description": "Seed for a reproducible result. Omit for random."
                        },
                    },
                    "required": ["prompt", "title"]
                }
            }
        }

    async def execute(self, prompt: str, title: str,
                      duration_in_seconds=None, lyrics: str = None,
                      auto_lyrics: str = "false", engine: str = None,
                      seed=None, progress_callback=None, **kwargs) -> SkillResult:

        from core.web_server import (broadcast_music_progress, broadcast_music_ready,
                                     request_choice)

        slug = re.sub(r"[^a-zA-Z0-9_-]", "-", str(title)).strip("-").lower() or "jarvis-track"
        lyrics = (lyrics or "").strip()
        wants_vocals = bool(lyrics) or str(auto_lyrics).lower() == "true"

        # ── Which engine? ────────────────────────────────────────────────
        chosen, reason = pick_engine(wants_vocals, duration_in_seconds, engine)
        if chosen is None:
            try:
                chosen = await request_choice(
                    text=f'Which model should compose "{prompt[:70]}"?',
                    options=ENGINE_OPTIONS, default="sao", timeout=60.0)
                reason = "you picked it"
            except Exception as e:
                log.warning(f"[Music] engine popup unavailable ({e}) — using Stable Audio.")
                chosen, reason = "sao", "no HUD connected"

        meta = ENGINES[chosen]
        if not engine_installed(chosen):
            # Shared wording so "no venv" and "venv but no weights" stay
            # distinguishable here too — they look identical to the user
            # otherwise, and only one of them is resumable.
            from core.music_engine import _not_installed_error
            return SkillResult(
                success=False, data="",
                error=(_not_installed_error(chosen) +
                       " (Music Lab lives in the MORE menu; weights land on D:, not C:.)"))

        duration = float(duration_in_seconds or meta["default_secs"])
        duration = max(meta["min_secs"], min(duration, meta["max_secs"]))

        # ── Lyrics ───────────────────────────────────────────────────────
        if wants_vocals and not lyrics and meta["vocals"]:
            await broadcast_music_progress(4, "✍️ writing lyrics...", chosen)
            if progress_callback:
                progress_callback("✍️ Writing the lyrics...")
            try:
                lyrics = await write_lyrics(prompt, duration, prompt)
            except Exception as e:
                log.warning(f"[Music] lyric writing failed ({e}) — going instrumental")
                lyrics = ""

        if lyrics and not meta["vocals"]:
            log.info("[Music] engine cannot sing — lyrics dropped, instrumental only")
            lyrics = ""

        eta = estimate_seconds(chosen, duration)
        await broadcast_music_progress(
            6, f"{meta['label']} · {int(duration)}s · ~{eta // 60}m {eta % 60}s", chosen)
        if progress_callback:
            progress_callback(f"🎼 {meta['label']} composing {int(duration)}s "
                              f"(estimated {eta // 60}m {eta % 60}s)...")

        # ── Generate ─────────────────────────────────────────────────────
        async def on_prog(pct, label):
            await broadcast_music_progress(pct, label, chosen)
            if progress_callback:
                progress_callback(f"🎼 {label}")

        job = await music_engine.generate(chosen, {
            "prompt": prompt, "title": title, "slug": slug,
            "duration": duration, "lyrics": lyrics,
            "seed": seed, "steps": meta["default_steps"], "cfg": meta["default_cfg"],
        }, on_progress=on_prog)

        if job.state != "done":
            await broadcast_music_progress(100, "❌ generation failed", chosen)
            return SkillResult(success=False, data="",
                               error=job.error or "Music generation failed.")

        await broadcast_music_progress(100, "✅ track complete!", chosen)
        await broadcast_music_ready(job.filename, job.path, title,
                                    chosen, lyrics, job.public()["elapsed"])

        lyric_block = f"\n\n**Lyrics**\n```\n{lyrics.strip()}\n```" if lyrics else ""
        return SkillResult(
            success=True,
            data=(f"🎵 **\"{title}\"** is ready.\n\n"
                  f"**Model**: {meta['label']} ({meta['params']}, local)\n"
                  f"**Length**: {int(duration)}s · "
                  f"{'sung vocals' if lyrics else 'instrumental'}\n"
                  f"**Took**: {job.public()['elapsed']:.0f}s\n"
                  f"**Saved**: {job.path}"
                  f"{lyric_block}"),
            metadata={"audio_path": job.path, "filename": job.filename,
                      "engine": chosen, "lyrics": lyrics, "job_id": job.id},
        )
