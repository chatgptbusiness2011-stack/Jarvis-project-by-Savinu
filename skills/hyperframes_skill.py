"""
HyperFrames Skill — Professional video generation with HeyGen's open-source
HyperFrames engine (HTML/CSS/JS + GSAP → deterministic MP4).

Pipeline:
  1. Research      — LLM plan + web search for real facts/branding
  2. Voiceover     — Gemini TTS (realistic human voice), Edge-TTS fallback
  3. Composition   — LLM writes a HyperFrames HTML composition
                     (multi-model fallback chain + deterministic Python
                     template fallback, so generation NEVER hard-fails)
  4. Render        — hyperframes CLI → MP4, progress streamed to the HUD
  5. Delivery      — auto-saved to the Videos library + user's ~/Videos/JARVIS,
                     inline preview card pushed to the HUD chat

Videos can be any size (data-width/data-height are set to the exact request).
"""

import os
import re
import json
import html as html_mod
import asyncio

import config
from skills.base_skill import BaseSkill, SkillResult
from utils.hyperframes_helper import hyperframes_helper
from utils import voiceover_helper
from utils.logger import get_logger

log = get_logger(__name__)

FALLBACK_MODELS = [
    "openrouter/free",
    "google/gemini-2.0-flash-exp:free",
    "meta-llama/llama-3.3-70b-instruct:free",
    "qwen/qwen-2.5-coder-32b-instruct:free",
    "mistralai/mistral-7b-instruct:free",
]


# ─────────────────────────────────────────────────────────────────────────
# GUI event helpers (safe no-ops when the HUD backend isn't running)
# ─────────────────────────────────────────────────────────────────────────

async def emit_progress(percent: float, label: str = "", engine: str = "hyperframes"):
    try:
        from core.web_server import broadcast_video_progress
        await broadcast_video_progress(percent, label, engine)
    except Exception:
        pass


async def emit_video_ready(filename: str, video_path: str, title: str):
    try:
        from core.web_server import broadcast_video_ready
        await broadcast_video_ready(filename, video_path, title)
    except Exception:
        pass


# ─────────────────────────────────────────────────────────────────────────
# Skill
# ─────────────────────────────────────────────────────────────────────────

class HyperframesSkill(BaseSkill):
    name = "create_video_hyperframes"
    description = (
        "Create a professional video with the HyperFrames engine (HTML/CSS/GSAP "
        "motion graphics rendered to MP4). Supports any resolution, voiceover, "
        "research-driven content, and later editing."
    )
    timeout = 3600.0  # renders are long-running

    def get_tool_definition(self):
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "video_prompt": {
                            "type": "string",
                            "description": "Detailed description of the video content/topic/style."
                        },
                        "video_name": {
                            "type": "string",
                            "description": "Unique kebab-case name for the video (e.g. 'tesla-launch-promo')."
                        },
                        "duration_in_seconds": {
                            "type": "number",
                            "description": "Desired video length in seconds (default 15)."
                        },
                        "width": {
                            "type": "number",
                            "description": "Video width in pixels (default 1920). Any size is supported."
                        },
                        "height": {
                            "type": "number",
                            "description": "Video height in pixels (default 1080). Use 1080x1920 for vertical/shorts."
                        },
                        "voiceover_text": {
                            "type": "string",
                            "description": "Exact narration text to speak over the video. Omit for no voiceover."
                        },
                        "auto_voiceover": {
                            "type": "string",
                            "enum": ["true", "false"],
                            "description": "Set 'true' to have JARVIS write and generate a natural voiceover script automatically."
                        }
                    },
                    "required": ["video_prompt", "video_name"]
                }
            }
        }

    # ── Robust LLM routing ───────────────────────────────────────────────

    async def _llm(self, messages, timeout=120, json_mode=False, max_tokens=None):
        """Call OpenRouter with a fallback model chain. Raises only if every
        model fails — callers always have a deterministic fallback ready."""
        from openai import AsyncOpenAI
        client = AsyncOpenAI(base_url=config.OPENROUTER_BASE_URL,
                             api_key=config.OPENROUTER_API_KEY)
        last_error = None
        for model in FALLBACK_MODELS:
            try:
                kwargs = {}
                if json_mode:
                    kwargs["response_format"] = {"type": "json_object"}
                if max_tokens:
                    kwargs["max_tokens"] = max_tokens
                resp = await asyncio.wait_for(
                    client.chat.completions.create(model=model, messages=messages, **kwargs),
                    timeout=timeout,
                )
                content = resp.choices[0].message.content
                if content and content.strip():
                    return content
                last_error = Exception(f"{model} returned empty content")
            except Exception as e:
                last_error = e
        raise Exception(f"All LLM fallbacks failed: {last_error}")

    # ── Main execute ─────────────────────────────────────────────────────

    async def execute(self, video_prompt: str, video_name: str,
                      duration_in_seconds=None, width=None, height=None,
                      voiceover_text: str = None, auto_voiceover: str = "false",
                      progress_callback=None, **kwargs) -> SkillResult:

        video_name = re.sub(r"[^a-zA-Z0-9_-]", "-", str(video_name)).strip("-") or "jarvis-video"
        try:
            duration = int(float(str(duration_in_seconds))) if duration_in_seconds else 15
        except (ValueError, TypeError):
            duration = 15
        duration = max(3, min(duration, 300))
        try:
            width = int(float(str(width))) if width else 1920
            height = int(float(str(height))) if height else 1080
        except (ValueError, TypeError):
            width, height = 1920, 1080

        async def status(pct, label):
            await emit_progress(pct, label)
            if progress_callback:
                try:
                    result = progress_callback(label)
                    if asyncio.iscoroutine(result):
                        await result
                except Exception:
                    pass

        hyperframes_helper.ensure_project()

        # ── Stage 1: Research ────────────────────────────────────────────
        await status(3, "🧠 Planning video research...")
        research = await self._research(video_prompt, duration, status)

        # ── Stage 2: Voiceover ───────────────────────────────────────────
        vo_info = {"file": None, "rel_path": None, "text": None, "duration": 0.0}
        wants_auto_vo = str(auto_voiceover).lower() == "true"
        if voiceover_text or wants_auto_vo:
            await status(22, "🎙️ Generating realistic voiceover (Gemini TTS)...")
            if not voiceover_text:
                voiceover_text = await self._write_voiceover_script(
                    video_prompt, research, duration)
            if voiceover_text:
                vo_info = await self._make_voiceover(video_name, voiceover_text)
                if vo_info["duration"] > duration:
                    duration = int(vo_info["duration"]) + 1
                    log.info(f"Extended video to {duration}s to fit voiceover.")

        # ── Stage 3: Composition generation ──────────────────────────────
        await status(32, "🎨 Designing motion-graphics composition...")
        html = await self._generate_composition(
            video_name, video_prompt, research, duration, width, height, vo_info)
        html = self._sanitize(html, video_name, duration, width, height, vo_info)
        hyperframes_helper.write_composition(video_name, html)

        hyperframes_helper.save_meta(video_name, {
            "engine": "hyperframes",
            "video_prompt": video_prompt,
            "research": research,
            "duration": duration,
            "width": width,
            "height": height,
            "voiceover": {
                "text": voiceover_text,
                "file": vo_info["file"],
                "duration": vo_info["duration"],
            },
        })

        # ── Stage 4: Render ──────────────────────────────────────────────
        await status(55, "🎬 Rendering video (headless Chrome + FFmpeg)...")

        async def render_progress(pct, label):
            # Map the CLI's 0-100% into our 55-95% window
            await status(55 + pct * 0.40, f"🎬 {label}")

        video_path = await hyperframes_helper.render(
            video_name, progress_callback=render_progress)

        if not video_path:
            # One retry at draft quality before giving up
            await status(60, "⚠️ Retrying render at draft quality...")
            video_path = await hyperframes_helper.render(
                video_name, quality="draft", progress_callback=render_progress)

        if not video_path:
            return SkillResult(
                success=False, data="",
                error=("Rendering failed after retry. The composition file is saved at "
                       f"{hyperframes_helper.composition_path(video_name)} — check disk space "
                       "(renders need temp space) and try 'edit_video' or re-render."),
            )

        # ── Stage 5: Deliver ─────────────────────────────────────────────
        await status(96, "💾 Saving video to your library...")
        saved = hyperframes_helper.save_to_library(video_path, video_name)
        meta = hyperframes_helper.load_meta(video_name)
        meta["last_render"] = video_path
        meta["library"] = saved
        hyperframes_helper.save_meta(video_name, meta)

        await status(100, "✅ Video complete!")
        if saved.get("filename"):
            await emit_video_ready(saved["filename"], saved.get("user_path") or saved.get("library_path") or video_path,
                                   research.get("title", video_name))

        vo_line = ""
        if vo_info["file"]:
            vo_line = (f"**Voiceover**: {os.path.basename(vo_info['file'])} "
                       f"({vo_info['duration']:.1f}s, Gemini TTS)\n")
        return SkillResult(
            success=True,
            data=(
                f"🎬 Video rendered successfully with HyperFrames, Sir!\n\n"
                f"**Title**: {research.get('title', video_name)}\n"
                f"**Size**: {width}x{height} · {duration}s\n"
                f"{vo_line}"
                f"**Saved to**: {saved.get('user_path') or saved.get('library_path') or video_path}\n"
                f"**Composition**: {hyperframes_helper.composition_path(video_name)}\n\n"
                f"A preview has been posted to the HUD — click it to play. "
                f"Say the word and I can edit any part of it (visuals, timing, or voiceover) "
                f"with the 'edit_video' module."
            ),
            metadata={
                "video_path": saved.get("library_path") or video_path,
                "user_path": saved.get("user_path"),
                "filename": saved.get("filename"),
                "composition": video_name,
                "engine": "hyperframes",
            },
        )

    # ── Stage helpers ────────────────────────────────────────────────────

    async def _research(self, video_prompt, duration, status) -> dict:
        """LLM research plan + web search. Always returns a usable dict."""
        research = {
            "title": video_prompt[:48],
            "subtitle": "",
            "context": video_prompt,
            "colors": ["#0ea5e9", "#6366f1", "#8b5cf6", "#d946ef", "#f43f5e"],
            "key_points": [],
            "visual_theme": "tech-futuristic",
        }
        plan = {}
        try:
            plan_raw = await self._llm([{
                "role": "user",
                "content": (
                    f'A video will be created about: "{video_prompt}" ({duration}s).\n'
                    'Return JSON: {"needs_web_search": true/false, "search_query": "...", '
                    '"visual_theme": one of ["tech-futuristic","corporate-clean","creative-vibrant",'
                    '"minimal-elegant","dark-premium","neon-cyberpunk","nature-organic","warm-cinematic"]}\n'
                    "needs_web_search should be true when real facts, current events, brands or "
                    "products are involved; false for purely abstract/creative videos."
                ),
            }], json_mode=True, timeout=60)
            plan = json.loads(plan_raw)
            research["visual_theme"] = plan.get("visual_theme", research["visual_theme"])
        except Exception as e:
            log.warning(f"Research planning failed (continuing with defaults): {e}")

        search_context = ""
        if plan.get("needs_web_search", True):
            await status(8, "🔍 Searching the web for context...")
            try:
                from skills.web_search import WebSearchSkill
                res = await WebSearchSkill().execute(
                    action="search",
                    query=plan.get("search_query", video_prompt),
                    num_results=5,
                )
                if res.success:
                    search_context = str(res.data)[:6000]
            except Exception as e:
                log.warning(f"Web search failed (continuing without): {e}")

        await status(15, "📊 Extracting key points & visual identity...")
        try:
            extract_raw = await self._llm([{
                "role": "user",
                "content": (
                    f'Video topic: "{video_prompt}" ({duration}s).\n'
                    f"Web context (may be empty):\n{search_context}\n\n"
                    'Return JSON with: "title" (max 6 words), "subtitle" (one line), '
                    '"context" (3-4 factual sentences), "key_points" (4-6 short punchy strings, '
                    'with real numbers/facts when available), "colors" (5 hex codes forming a '
                    'modern palette that fits the topic).'
                ),
            }], json_mode=True, timeout=90)
            extracted = json.loads(extract_raw)
            for k in ("title", "subtitle", "context", "key_points", "colors"):
                if extracted.get(k):
                    research[k] = extracted[k]
        except Exception as e:
            log.warning(f"Research extraction failed (using defaults): {e}")
        return research

    async def _write_voiceover_script(self, video_prompt, research, duration) -> str:
        """Have the LLM write a tight narration script sized to the video."""
        words = max(10, int(duration * 2.3))  # ~140 wpm
        try:
            script = await self._llm([{
                "role": "user",
                "content": (
                    f'Write a voiceover narration for a {duration}-second video about '
                    f'"{video_prompt}".\nFacts: {research.get("context", "")}\n'
                    f'Key points: {research.get("key_points", [])}\n'
                    f"STRICT LIMIT: at most {words} words. Natural spoken English, confident "
                    "documentary tone, no headings, no emoji, no stage directions — return "
                    "ONLY the words to be spoken."
                ),
            }], timeout=60)
            return script.strip().strip('"')
        except Exception as e:
            log.warning(f"Voiceover script writing failed: {e}")
            return ""

    async def _make_voiceover(self, video_name, text) -> dict:
        info = {"file": None, "rel_path": None, "text": text, "duration": 0.0}
        try:
            out_base = os.path.join(hyperframes_helper.assets_path, f"{video_name}_voiceover.wav")
            path = await voiceover_helper.generate_voiceover(text, out_base)
            if path:
                info["file"] = path
                # Root-relative path — compositions are served with the project
                # root as base URL ("../" paths 404 in preview/Studio)
                info["rel_path"] = f"assets/{os.path.basename(path)}"
                info["duration"] = voiceover_helper.get_audio_duration(path)
        except Exception as e:
            log.warning(f"Voiceover generation failed (video continues silent): {e}")
        return info

    async def _generate_composition(self, name, video_prompt, research,
                                    duration, width, height, vo_info) -> str:
        """LLM-generated HyperFrames HTML with deterministic fallback."""
        colors = research.get("colors", ["#0ea5e9", "#6366f1", "#8b5cf6"])
        key_points = research.get("key_points", [])
        audio_tag = ""
        if vo_info.get("rel_path"):
            audio_tag = (
                f'<audio id="voiceover" class="clip" data-start="0" data-duration="{duration}" '
                f'data-track-index="9" data-volume="1.0" src="{vo_info["rel_path"]}"></audio>'
            )

        prompt = f"""You are an elite motion designer writing a HyperFrames video composition.
HyperFrames renders plain HTML/CSS/JS to MP4 — you write ONE complete HTML file.

VIDEO BRIEF
Topic: {video_prompt}
Title: {research.get('title')}
Subtitle: {research.get('subtitle')}
Facts: {research.get('context')}
Key points: {json.dumps(key_points)}
Palette: {', '.join(colors)}
Theme: {research.get('visual_theme')}
Duration: {duration} seconds | Canvas: {width}x{height} px

HYPERFRAMES RULES (MANDATORY)
1. Root element: <div id="root" data-composition-id="{name}" data-start="0" data-duration="{duration}" data-width="{width}" data-height="{height}">
2. html,body CSS must be width:{width}px; height:{height}px; overflow:hidden.
3. EVERY timed element needs class="clip" plus data-start, data-duration (seconds) and data-track-index.
4. Load GSAP with <script src="https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"></script> in <head>.
5. One paused GSAP timeline registered exactly like:
   window.__timelines = window.__timelines || {{}};
   const tl = gsap.timeline({{ paused: true }});
   ...tl.from(...) calls with absolute position offsets in seconds...
   window.__timelines["{name}"] = tl;
6. DETERMINISTIC ONLY: never use Math.random(), Date.now(), fetch(), or external images.
7. {"Include this exact audio element inside #root: " + audio_tag if audio_tag else "No audio elements."}
8. EVERY timed element (anything with data-start) MUST also have a unique id attribute —
   the renderer needs ids to discover media and Studio needs them as edit targets.
9. NEVER put two clips on the same data-track-index with overlapping time ranges —
   give each simultaneous element its own track index.
10. Asset paths are root-relative ("assets/file.wav") — never use "../".

DESIGN BRIEF (aim for a $10k agency look)
- 3-6 scenes sized to the duration; each scene is a full-canvas absolutely-positioned group whose clips have staggered data-start times.
- Rich layered backgrounds: gradients from the palette, blurred radial-gradient orbs, subtle grid overlays.
- Big typographic hierarchy (Inter font, weights 400-900), gradient text via background-clip:text.
- Animate everything with the GSAP timeline: y/opacity/scale entrances, letter-spacing shifts, slow drifting orbs, animated accent lines.
- Show the key points as styled cards / stat callouts with staggered entrances.
- SVG decorations welcome (rings, paths with stroke-dashoffset animation via gsap).
- End with a clean outro (title + tagline).

Return ONLY the complete HTML file, no markdown fences, no commentary."""

        try:
            html = await self._llm(
                [{"role": "user", "content": prompt}],
                timeout=240, max_tokens=16000,
            )
            html = self._strip_fences(html)
            if "<html" in html.lower() and "__timelines" in html:
                return html
            log.warning("LLM composition failed validation — using deterministic template.")
        except Exception as e:
            log.warning(f"LLM composition generation failed ({e}) — using deterministic template.")
        return self._fallback_composition(name, research, duration, width, height, vo_info)

    # ── Sanitization ─────────────────────────────────────────────────────

    @staticmethod
    def _strip_fences(text: str) -> str:
        text = text.strip()
        m = re.search(r"```(?:html)?\s*(.*?)```", text, re.S)
        if m and len(m.group(1)) > 200:
            text = m.group(1)
        start = text.find("<!doctype")
        if start == -1:
            start = text.find("<!DOCTYPE")
        if start == -1:
            start = text.find("<html")
        return text[start:].strip() if start != -1 else text

    def _sanitize(self, html, name, duration, width, height, vo_info) -> str:
        """Enforce determinism + required structure regardless of LLM quirks."""
        # Determinism: neutralize banned APIs
        html = re.sub(r"Math\.random\(\)", "0.5", html)
        html = re.sub(r"Date\.now\(\)", "0", html)
        # Ensure composition id/duration/dimensions on the root element
        if "data-composition-id" not in html:
            html = html.replace("<body>", f'<body><div id="root" data-composition-id="{name}" '
                                          f'data-start="0" data-duration="{duration}" '
                                          f'data-width="{width}" data-height="{height}">', 1)
            html = html.replace("</body>", "</div></body>", 1)
        # Ensure the voiceover audio survives the LLM (id is REQUIRED — the
        # renderer only discovers media elements that have one)
        if vo_info.get("rel_path") and vo_info["rel_path"] not in html:
            audio_tag = (
                f'<audio id="voiceover" class="clip" data-start="0" data-duration="{duration}" '
                f'data-track-index="11" data-volume="1.0" src="{vo_info["rel_path"]}"></audio>'
            )
            html = re.sub(r'(<div[^>]*data-composition-id[^>]*>)', r"\1" + audio_tag, html, count=1)
        # Ensure the timeline registry exists
        if "__timelines" not in html:
            html = html.replace(
                "</body>",
                f'<script>window.__timelines = window.__timelines || {{}};'
                f'window.__timelines["{name}"] = gsap.timeline({{ paused: true }});</script></body>',
                1,
            )
        return html

    # ── Deterministic fallback composition ───────────────────────────────

    def _fallback_composition(self, name, research, duration, width, height, vo_info) -> str:
        """Pure-Python professional template — guarantees a good-looking video
        even if every LLM call failed."""
        esc = html_mod.escape
        colors = (research.get("colors") or ["#0ea5e9", "#6366f1", "#8b5cf6", "#d946ef", "#f43f5e"])[:5]
        while len(colors) < 5:
            colors.append("#6366f1")
        title = esc(str(research.get("title", "Presentation"))[:60])
        subtitle = esc(str(research.get("subtitle", ""))[:90])
        points = [esc(str(p)[:90]) for p in (research.get("key_points") or [])][:5]

        # Scene layout: intro + one scene per point (max 3 shown as cards) + outro
        intro_d = min(4.0, duration * 0.25)
        outro_d = min(4.0, duration * 0.22)
        mid_d = max(0.5, duration - intro_d - outro_d)
        mid_start = intro_d
        base_font = int(min(width, height) * 0.085)

        cards_html, tl_lines = [], []
        if points:
            per = mid_d / len(points)
            for i, p in enumerate(points):
                s = mid_start + i * per
                cards_html.append(
                    f'<div id="card{i}" class="clip card" data-start="{s:.2f}" '
                    f'data-duration="{mid_d - i * per:.2f}" data-track-index="{4 + i}" '
                    f'style="top:{18 + i * (64 / max(1, len(points)))}%">'
                    f'<span class="num" style="color:{colors[i % 5]}">{i + 1:02d}</span>{p}</div>'
                )
                tl_lines.append(
                    f'tl.from("#card{i}", {{ opacity: 0, x: {60 if i % 2 == 0 else -60}, '
                    f'duration: 0.7, ease: "power3.out" }}, {s:.2f});'
                )

        audio_tag = ""
        if vo_info.get("rel_path"):
            audio_tag = (
                f'<audio id="voiceover" class="clip" data-start="0" data-duration="{duration}" '
                f'data-track-index="11" data-volume="1.0" src="{vo_info["rel_path"]}"></audio>'
            )

        outro_start = duration - outro_d
        tl_script = "\n      ".join(tl_lines)
        return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width={width}, height={height}" />
    <script src="https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"></script>
    <style>
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      html, body {{ width: {width}px; height: {height}px; overflow: hidden; background: #05060f; }}
      body {{ font-family: "Inter", sans-serif; color: #fff; }}
      .orb {{ position: absolute; border-radius: 50%; filter: blur({int(width * 0.03)}px); opacity: .55; }}
      .grid {{ position: absolute; inset: 0; opacity: .35;
        background-image: linear-gradient(rgba(255,255,255,.03) 1px, transparent 1px),
                          linear-gradient(90deg, rgba(255,255,255,.03) 1px, transparent 1px);
        background-size: {int(width * 0.031)}px {int(width * 0.031)}px; }}
      .center {{ position: absolute; inset: 0; display: flex; flex-direction: column;
                 align-items: center; justify-content: center; text-align: center; }}
      .title {{ font-size: {base_font}px; font-weight: 900; line-height: 1.1;
        background: linear-gradient(135deg, #ffffff 0%, {colors[0]} 60%, {colors[2]} 100%);
        -webkit-background-clip: text; -webkit-text-fill-color: transparent;
        padding: 0 {int(width * 0.06)}px; }}
      .subtitle {{ font-size: {int(base_font * 0.32)}px; font-weight: 400; letter-spacing: {int(base_font * 0.06)}px;
        text-transform: uppercase; color: rgba(255,255,255,.65); margin-top: {int(base_font * 0.4)}px; }}
      .rule {{ height: 4px; width: {int(width * 0.18)}px; border-radius: 2px; margin-top: {int(base_font * 0.35)}px;
        background: linear-gradient(90deg, {colors[0]}, {colors[3]}); }}
      .card {{ position: absolute; left: 50%; transform: translateX(-50%);
        width: {int(width * 0.62)}px; font-size: {int(base_font * 0.38)}px; font-weight: 600;
        background: rgba(255,255,255,.05); backdrop-filter: blur(18px);
        border: 1px solid rgba(255,255,255,.09); border-radius: {int(base_font * 0.35)}px;
        padding: {int(base_font * 0.45)}px {int(base_font * 0.6)}px;
        box-shadow: 0 18px 50px rgba(0,0,0,.35); }}
      .card .num {{ font-weight: 900; margin-right: {int(base_font * 0.35)}px; }}
      .outro-title {{ font-size: {int(base_font * 0.85)}px; font-weight: 900;
        background: linear-gradient(135deg, {colors[0]}, {colors[3]});
        -webkit-background-clip: text; -webkit-text-fill-color: transparent; }}
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="{name}" data-start="0" data-duration="{duration}"
         data-width="{width}" data-height="{height}"
         style="position:relative; width:{width}px; height:{height}px;
                background: linear-gradient(135deg, #0f0c29 0%, #1a1747 50%, #0b0d21 100%);">
      {audio_tag}
      <div id="bg-grid" class="clip grid" data-start="0" data-duration="{duration}" data-track-index="0"></div>
      <div id="orb1" class="clip orb" data-start="0" data-duration="{duration}" data-track-index="1"
           style="width:{int(width * 0.42)}px;height:{int(width * 0.42)}px;top:-12%;right:-8%;
                  background: radial-gradient(circle, {colors[1]}55 0%, transparent 70%);"></div>
      <div id="orb2" class="clip orb" data-start="0" data-duration="{duration}" data-track-index="2"
           style="width:{int(width * 0.3)}px;height:{int(width * 0.3)}px;bottom:-10%;left:-6%;
                  background: radial-gradient(circle, {colors[3]}44 0%, transparent 70%);"></div>

      <div id="intro" class="clip center" data-start="0" data-duration="{intro_d:.2f}" data-track-index="3">
        <div class="title" id="intro-title">{title}</div>
        <div class="rule" id="intro-rule"></div>
        <div class="subtitle" id="intro-sub">{subtitle}</div>
      </div>

      {"".join(cards_html)}

      <div id="outro" class="clip center" data-start="{outro_start:.2f}" data-duration="{outro_d:.2f}" data-track-index="10">
        <div class="outro-title">{title}</div>
        <div class="subtitle">{subtitle or "Generated by J.A.R.V.I.S."}</div>
      </div>
    </div>

    <script>
      window.__timelines = window.__timelines || {{}};
      const tl = gsap.timeline({{ paused: true }});
      tl.from("#intro-title", {{ opacity: 0, y: 70, scale: 0.92, duration: 1.0, ease: "power3.out" }}, 0.1);
      tl.from("#intro-rule", {{ scaleX: 0, duration: 0.8, ease: "power2.out" }}, 0.6);
      tl.from("#intro-sub", {{ opacity: 0, y: 24, duration: 0.8 }}, 0.8);
      tl.to("#orb1", {{ x: -{int(width * 0.06)}, y: {int(width * 0.04)}, duration: {duration}, ease: "none" }}, 0);
      tl.to("#orb2", {{ x: {int(width * 0.05)}, y: -{int(width * 0.03)}, duration: {duration}, ease: "none" }}, 0);
      {tl_script}
      tl.from("#outro", {{ opacity: 0, scale: 0.9, duration: 0.8, ease: "power3.out" }}, {outro_start:.2f});
      window.__timelines["{name}"] = tl;
    </script>
  </body>
</html>
"""
