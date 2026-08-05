"""
Remotion Skill — Professional-Grade Video Generation with 5-Agent Parallel Architecture

Pipeline:
  Stage A (Research) — Web search + Groq + Pexels stock image download
  Stage B (Render)   — 5-agent pipeline:
    Agent 1: Skeleton Generator       (OpenRouter / Free Router)     ── asyncio.gather
    Agent 2: Animation Detail Engine  (OpenRouter / Free Router)       ──┘
    Agent 3: Design & Visual Engine   (OpenRouter / Free Router)        sequential — injects SVG elements, icons, particles, gradients
    Agent 4: Asset-Integration & Sync (OpenRouter / Free Router)        sequential
    Agent 5: Validation & Refactor    (OpenRouter / Free Router)        sequential
"""

import asyncio
import os
import json
import re
from skills.base_skill import BaseSkill, SkillResult
from utils.remotion_helper import remotion_helper
from utils.logger import get_logger

log = get_logger(__name__)

# ═══════════════════════════════════════════════════════════════════════════════
# PROMPT EXAMPLES — Concrete code that models can follow
# ═══════════════════════════════════════════════════════════════════════════════

SKELETON_EXAMPLE = '''import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig, interpolate, spring, Sequence, Easing, Img, staticFile } from "remotion";

export const DemoComp: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  // ANIMATION_SLOT

  return (
    <AbsoluteFill style={{ background: "linear-gradient(135deg, #0f0c29 0%, #302b63 50%, #24243e 100%)", overflow: "hidden" }}>
      {/* ═══ Animated Background Layer ═══ */}
      {/* Floating gradient orbs */}
      <div style={{
        position: "absolute", width: 800, height: 800, borderRadius: "50%",
        background: "radial-gradient(circle, rgba(102,126,234,0.2) 0%, transparent 70%)",
        top: "-10%", left: "55%", transform: `scale(${bgPulse}) rotate(${bgRotate}deg)`,
        filter: "blur(60px)",
      }} />
      <div style={{
        position: "absolute", width: 500, height: 500, borderRadius: "50%",
        background: "radial-gradient(circle, rgba(240,147,251,0.15) 0%, transparent 70%)",
        bottom: "-5%", left: "-5%", transform: `scale(${bgPulse * 0.9})`,
        filter: "blur(40px)",
      }} />

      {/* Grid overlay for tech feel */}
      <div style={{
        position: "absolute", inset: 0,
        backgroundImage: "linear-gradient(rgba(255,255,255,0.02) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.02) 1px, transparent 1px)",
        backgroundSize: "60px 60px",
        opacity: interpolate(frame, [0, 30], [0, 0.5], { extrapolateRight: "clamp" }),
      }} />

      {/* Animated accent line */}
      <div style={{
        position: "absolute", top: 0, left: 0, right: 0, height: 3,
        background: "linear-gradient(90deg, transparent, #667eea, #f093fb, transparent)",
        transform: `translateX(${interpolate(frame, [0, durationInFrames], [-100, 100])}%)`,
      }} />

      {/* ═══ Floating Particles ═══ */}
      {[...Array(8)].map((_, i) => {
        const particleY = interpolate(
          frame, [0, durationInFrames],
          [100 + (i * 120), -200 - (i * 80)],
          { extrapolateRight: "clamp" }
        );
        const particleOpacity = interpolate(
          frame, [i * 15, i * 15 + 30, durationInFrames - 30, durationInFrames],
          [0, 0.6, 0.6, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
        );
        return (
          <div key={i} style={{
            position: "absolute",
            left: `${10 + (i * 12)}%`,
            top: `${particleY}%`,
            width: 4 + (i % 3) * 3,
            height: 4 + (i % 3) * 3,
            borderRadius: "50%",
            background: i % 2 === 0
              ? "rgba(102,126,234,0.5)"
              : "rgba(240,147,251,0.4)",
            opacity: particleOpacity,
            filter: "blur(1px)",
          }} />
        );
      })}

      {/* Scene 0: Intro — Logo Reveal */}
      <Sequence from={0} durationInFrames={90}>
        <AbsoluteFill style={{
          display: "flex", justifyContent: "center", alignItems: "center", flexDirection: "column",
          opacity: s0Opacity, transform: `scale(${s0Scale}) translateY(${s0Y}px)`,
        }}>
          {/* Decorative ring behind title */}
          <div style={{
            position: "absolute", width: 400, height: 400, borderRadius: "50%",
            border: "2px solid rgba(102,126,234,0.2)",
            transform: `scale(${s0Scale * 1.2}) rotate(${frame * 0.5}deg)`,
          }} />
          <div style={{
            position: "absolute", width: 320, height: 320, borderRadius: "50%",
            border: "1px solid rgba(240,147,251,0.15)",
            transform: `scale(${s0Scale}) rotate(${-frame * 0.3}deg)`,
          }} />

          <div style={{
            fontSize: 82, fontWeight: 800, color: "#ffffff",
            textAlign: "center", lineHeight: 1.15, fontFamily: "'Inter', sans-serif",
            textShadow: "0 4px 30px rgba(102,126,234,0.4)",
            background: "linear-gradient(135deg, #ffffff 0%, #a5b4fc 100%)",
            WebkitBackgroundClip: "text", WebkitTextFillColor: "transparent",
          }}>
            Welcome to the Future
          </div>

          {/* Animated underline */}
          <div style={{
            width: interpolate(frame, [15, 50], [0, 400], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }),
            height: 3, borderRadius: 2, marginTop: 16,
            background: "linear-gradient(90deg, #667eea, #f093fb)",
          }} />

          <div style={{
            fontSize: 28, color: "rgba(255,255,255,0.6)", marginTop: 24,
            fontWeight: 400, letterSpacing: 4, textTransform: "uppercase",
          }}>
            A stunning visual experience
          </div>
        </AbsoluteFill>
      </Sequence>

      {/* Scene 1: Key Message — Glassmorphism Card */}
      <Sequence from={90} durationInFrames={90}>
        <AbsoluteFill style={{
          display: "flex", justifyContent: "center", alignItems: "center",
          opacity: s1Opacity, transform: `translateX(${s1X}px)`,
        }}>
          {/* Decorative diamond shapes */}
          <div style={{
            position: "absolute", top: "15%", right: "10%",
            width: 40, height: 40, border: "2px solid rgba(102,126,234,0.3)",
            transform: `rotate(45deg) scale(${s1Scale})`,
          }} />
          <div style={{
            position: "absolute", bottom: "20%", left: "8%",
            width: 25, height: 25, background: "rgba(240,147,251,0.2)",
            transform: `rotate(45deg) scale(${s1Scale})`,
          }} />

          <div style={{
            fontSize: 56, fontWeight: 700, color: "#fff", maxWidth: 1100,
            textAlign: "center", lineHeight: 1.3,
            background: "rgba(255,255,255,0.05)", backdropFilter: "blur(20px)",
            padding: "60px 80px", borderRadius: 24,
            border: "1px solid rgba(255,255,255,0.1)",
            boxShadow: "0 20px 60px rgba(0,0,0,0.3), inset 0 1px 0 rgba(255,255,255,0.1)",
          }}>
            Transforming ideas into reality
          </div>
        </AbsoluteFill>
      </Sequence>

      {/* Scene 2: Outro — Glow Effect */}
      <Sequence from={180} durationInFrames={90}>
        <AbsoluteFill style={{
          display: "flex", justifyContent: "center", alignItems: "center", flexDirection: "column",
          opacity: s2Opacity, transform: `scale(${s2Scale})`,
        }}>
          {/* Glow ring */}
          <div style={{
            position: "absolute", width: 250, height: 250, borderRadius: "50%",
            background: "radial-gradient(circle, rgba(102,126,234,0.15) 0%, transparent 70%)",
            filter: "blur(30px)",
          }} />
          <div style={{
            fontSize: 64, fontWeight: 800,
            background: "linear-gradient(135deg, #667eea, #f093fb)",
            WebkitBackgroundClip: "text", WebkitTextFillColor: "transparent",
            textShadow: "none", position: "relative",
          }}>
            Thank You
          </div>
          <div style={{
            width: 80, height: 3, borderRadius: 2, marginTop: 20,
            background: "linear-gradient(90deg, #667eea, #f093fb)",
          }} />
        </AbsoluteFill>
      </Sequence>
    </AbsoluteFill>
  );
};'''

ANIMATION_EXAMPLE = '''// Background animations
const bgPulse = interpolate(frame, [0, totalFrames], [1, 1.3], { extrapolateRight: "clamp" });
const bgRotate = interpolate(frame, [0, totalFrames], [0, 360], { extrapolateRight: "clamp" });

// Scene 0 animations (frames 0-89) — staggered entry
const s0Opacity = interpolate(frame, [0, 25], [0, 1], { extrapolateRight: "clamp" });
const s0Scale = spring({ frame, fps, from: 0.7, to: 1, config: { damping: 12, mass: 0.8, stiffness: 120 } });
const s0Y = interpolate(frame, [0, 30], [40, 0], { extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) });
const s0X = interpolate(frame, [5, 35], [30, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });

// Scene 1 animations (frames 90-179) — slide from right
const s1Opacity = interpolate(frame, [90, 115], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
const s1Scale = spring({ frame: frame - 90, fps, from: 0.85, to: 1, config: { damping: 14, mass: 0.7, stiffness: 130 } });
const s1X = interpolate(frame, [90, 120], [80, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.bezier(0.33, 1, 0.68, 1) });
const s1Y = interpolate(frame, [95, 125], [20, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });

// Scene 2 animations (frames 180-269) — scale up entrance
const s2Opacity = interpolate(frame, [180, 205], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
const s2Scale = spring({ frame: frame - 180, fps, from: 0.5, to: 1, config: { damping: 10, mass: 0.6, stiffness: 100 } });
const s2X = interpolate(frame, [185, 215], [0, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
const s2Y = interpolate(frame, [180, 210], [50, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });'''


# Professional design element examples for the design agent
DESIGN_ELEMENTS_EXAMPLE = '''
// ═══ SVG Icon Components (inline, no external deps) ═══

// Glowing circle icon
const GlowIcon = ({ x, y, size, color, pulse }: { x: string, y: string, size: number, color: string, pulse: number }) => (
  <div style={{
    position: "absolute", left: x, top: y,
    width: size, height: size, borderRadius: "50%",
    background: `radial-gradient(circle, ${color}40 0%, transparent 70%)`,
    border: `2px solid ${color}30`,
    transform: `scale(${pulse})`,
    boxShadow: `0 0 ${size/2}px ${color}20`,
  }} />
);

// Animated progress bar
const ProgressBar = ({ progress, color }: { progress: number, color: string }) => (
  <div style={{
    width: 300, height: 4, borderRadius: 2,
    background: "rgba(255,255,255,0.1)",
    overflow: "hidden",
  }}>
    <div style={{
      width: `${progress * 100}%`, height: "100%", borderRadius: 2,
      background: `linear-gradient(90deg, ${color}, ${color}80)`,
      boxShadow: `0 0 10px ${color}40`,
    }} />
  </div>
);

// Floating diamond shapes
const FloatingDiamond = ({ x, y, size, color, rotation }: any) => (
  <div style={{
    position: "absolute", left: x, top: y,
    width: size, height: size,
    border: `2px solid ${color}`,
    transform: `rotate(${45 + rotation}deg)`,
    opacity: 0.3,
  }} />
);

// Gradient text with glow
const GradientText = ({ children, size, gradient }: any) => (
  <div style={{
    fontSize: size, fontWeight: 800,
    background: gradient || "linear-gradient(135deg, #667eea, #f093fb)",
    WebkitBackgroundClip: "text", WebkitTextFillColor: "transparent",
    fontFamily: "'Inter', 'Helvetica Neue', sans-serif",
    filter: "drop-shadow(0 4px 20px rgba(102,126,234,0.3))",
  }}>
    {children}
  </div>
);

// Stats card with icon
const StatCard = ({ value, label, icon, color, scale }: any) => (
  <div style={{
    background: "rgba(255,255,255,0.05)",
    backdropFilter: "blur(20px)",
    borderRadius: 16, padding: "30px 40px",
    border: "1px solid rgba(255,255,255,0.08)",
    textAlign: "center", transform: `scale(${scale})`,
    boxShadow: "0 8px 32px rgba(0,0,0,0.2)",
    minWidth: 200,
  }}>
    <div style={{ fontSize: 14, color: color, marginBottom: 8, textTransform: "uppercase", letterSpacing: 2 }}>{icon} {label}</div>
    <div style={{ fontSize: 48, fontWeight: 800, color: "#fff" }}>{value}</div>
  </div>
);

// Animated circle ring
const CircleRing = ({ size, color, rotation, strokeWidth }: any) => (
  <svg width={size} height={size} style={{ position: "absolute", left: "50%", top: "50%", marginLeft: -size/2, marginTop: -size/2, transform: `rotate(${rotation}deg)`, opacity: 0.2 }}>
    <circle cx={size/2} cy={size/2} r={size/2 - strokeWidth} fill="none" stroke={color} strokeWidth={strokeWidth}
      strokeDasharray={`${size * 0.3} ${size * 0.2}`} />
  </svg>
);
'''

# ═══════════════════════════════════════════════════════════════════════════════
# PEXELS FREE STOCK IMAGE DOWNLOADER
# ═══════════════════════════════════════════════════════════════════════════════

async def download_pexels_images(search_query: str, count: int = 3) -> list:
    """Download free stock images from Pexels for video backgrounds/elements.
    Uses the free Pexels API (no key needed for small volumes, uses scraping fallback).
    Returns list of downloaded filenames.
    """
    import httpx

    downloaded = []
    # Use Pexels-compatible free image sources
    search_urls = [
        f"https://source.unsplash.com/1920x1080/?{search_query.replace(' ', ',')}",
    ]

    # Download themed stock images
    keywords = search_query.split()[:3]
    for i in range(min(count, 3)):
        try:
            kw = keywords[i % len(keywords)]
            url = f"https://source.unsplash.com/1920x1080/?{kw},technology,abstract"
            filename = f"stock_{i+1}.jpg"
            target_path = os.path.join(remotion_helper.public_path, filename)
            os.makedirs(remotion_helper.public_path, exist_ok=True)

            async with httpx.AsyncClient(follow_redirects=True, timeout=15.0) as client:
                resp = await client.get(url, headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
                })
                if resp.status_code == 200 and len(resp.content) > 5000:
                    with open(target_path, "wb") as f:
                        f.write(resp.content)
                    downloaded.append(filename)
                    log.info(f"Downloaded stock image: {filename} ({len(resp.content)/1024:.0f}KB)")
        except Exception as e:
            log.warning(f"Stock image download {i} failed: {e}")

    # Also try to get a decorative SVG pattern
    try:
        svg_pattern = _generate_svg_pattern()
        svg_path = os.path.join(remotion_helper.public_path, "pattern.svg")
        with open(svg_path, "w") as f:
            f.write(svg_pattern)
        downloaded.append("pattern.svg")
        log.info("Generated decorative SVG pattern")
    except Exception as e:
        log.warning(f"SVG pattern generation failed: {e}")

    return downloaded


def _generate_svg_pattern() -> str:
    """Generate a reusable SVG pattern for video backgrounds."""
    return '''<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080" viewBox="0 0 1920 1080">
  <defs>
    <linearGradient id="g1" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" style="stop-color:#667eea;stop-opacity:0.1"/>
      <stop offset="100%" style="stop-color:#f093fb;stop-opacity:0.1"/>
    </linearGradient>
    <radialGradient id="g2" cx="50%" cy="50%" r="50%">
      <stop offset="0%" style="stop-color:#667eea;stop-opacity:0.2"/>
      <stop offset="100%" style="stop-color:transparent;stop-opacity:0"/>
    </radialGradient>
  </defs>
  <rect width="1920" height="1080" fill="url(#g1)"/>
  <circle cx="1400" cy="300" r="250" fill="url(#g2)"/>
  <circle cx="300" cy="700" r="180" fill="url(#g2)" opacity="0.5"/>
  <path d="M960 100 L1060 200 L960 300 L860 200 Z" fill="none" stroke="rgba(102,126,234,0.15)" stroke-width="2"/>
  <path d="M200 400 L260 460 L200 520 L140 460 Z" fill="none" stroke="rgba(240,147,251,0.12)" stroke-width="1.5"/>
  <line x1="0" y1="540" x2="1920" y2="540" stroke="rgba(255,255,255,0.03)" stroke-width="1"/>
  <line x1="960" y1="0" x2="960" y2="1080" stroke="rgba(255,255,255,0.02)" stroke-width="1"/>
</svg>'''


# ═══════════════════════════════════════════════════════════════════════════════
# MAIN SKILL CLASS
# ═══════════════════════════════════════════════════════════════════════════════

class RemotionSkill(BaseSkill):
    name = "create_video_remotion"
    description = (
        "Create an advanced custom video or animation using React and Remotion. "
        "Performs research, gathers assets (logos, music), and generates the video."
    )
    timeout = 3600.0  # renders are long-running; the 30s default would kill them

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
                            "description": "Detailed description of the video content/topic."
                        },
                        "composition_name": {
                            "type": "string",
                            "description": "Unique camelCase name for the composition."
                        },
                        "resume": {
                            "type": "string",
                            "description": "Set to 'true' to skip research and use gathered assets to render the video. Default is 'false'.",
                            "enum": ["true", "false"]
                        },
                        "duration_in_seconds": {
                            "type": "number",
                            "description": "Desired length of the video in seconds (e.g. 30, 60, 120). Provide as a number."
                        },
                        "voiceover_text": {
                            "type": "string",
                            "description": "Text to be spoken in the video voiceover. If provided, video length will match audio length."
                        }
                    },
                    "required": ["video_prompt", "composition_name"]
                }
            }
        }

    # ═════════════════════════════════════════════════════════════════════════
    # ROBUST LLM ROUTING
    # ═════════════════════════════════════════════════════════════════════════
    
    async def _robust_llm_call(self, client, default_model, messages, timeout=120, response_format=None, **kwargs):
        """Intelligently retry LLM calls with fallbacks if the primary model fails or rate limits."""
        fallback_models = [
            default_model,
            "google/gemini-2.0-flash-exp:free",
            "meta-llama/llama-3.3-70b-instruct:free",
            "qwen/qwen-2.5-coder-32b-instruct:free",
            "mistralai/mistral-7b-instruct:free"
        ]
        
        last_error = None
        for model in fallback_models:
            try:
                # log.info(f"Attempting with model: {model}")
                kwargs_copy = kwargs.copy()
                if response_format:
                    kwargs_copy['response_format'] = response_format
                    
                response = await asyncio.wait_for(
                    client.chat.completions.create(
                        model=model,
                        messages=messages,
                        **kwargs_copy
                    ),
                    timeout=timeout
                )
                
                content = response.choices[0].message.content
                if content:
                    return response
                else:
                    last_error = Exception(f"Model {model} returned empty content.")
            except Exception as e:
                last_error = e
                # log.warning(f"Model {model} failed: {e}. Trying next...")
                
        raise Exception(f"All fallback models failed. Last error: {last_error}")

    # ═════════════════════════════════════════════════════════════════════════
    # MAIN EXECUTE
    # ═════════════════════════════════════════════════════════════════════════

    async def execute(self, video_prompt: str, composition_name: str, resume: str = "false",
                      duration_in_seconds=None, voiceover_text: str = None,
                      progress_callback=None, **kwargs) -> SkillResult:
        import config
        from openai import AsyncOpenAI
        from skills.web_search import WebSearchSkill

        # Remotion composition IDs cannot contain underscores
        composition_name = composition_name.replace("_", "-").replace(" ", "-")

        # ── Type safety: coerce duration to int regardless of what the LLM sent ──
        if duration_in_seconds is not None:
            try:
                duration_in_seconds = int(float(str(duration_in_seconds)))
            except (ValueError, TypeError):
                duration_in_seconds = None

        # Use unified OpenRouter client for research phase
        client = AsyncOpenAI(base_url=config.OPENROUTER_BASE_URL, api_key=config.OPENROUTER_API_KEY)
        FAST_MODEL = "openrouter/free"

        is_resume = str(resume).lower() == "true"
        research_file = os.path.join(remotion_helper.project_path, f"{composition_name}_research.json")

        # ─── STAGE A: SMART RESEARCH (LLM-DRIVEN) ─────────────────────────
        if not is_resume:
            log.info(f"Initiating smart research for: {video_prompt}")
            if progress_callback: progress_callback("🧠 Planning research strategy...")

            # ── Step 1: Let the LLM decide WHAT to research ──
            planning_prompt = f"""You are an intelligent research planner for a video creation tool.
The user wants to create a video about: "{video_prompt}"
Voiceover text provided: {"YES — '" + voiceover_text + "'" if voiceover_text else "NO"}
Duration requested: {duration_in_seconds or 'not specified'} seconds

Analyze this request and decide WHAT assets and information are needed.
Return a JSON object with:

1. "search_query": The BEST search query to gather relevant context (NOT "[topic] logo" unless it's about a brand/product)
   - For general topics (AI, science, history): search for facts, context, key points
   - For brands/products (Red Bull, Apple, Nike): search for branding, colors, identity
   - For advertisements: search for the brand's visual identity and competitor ads

2. "needs_logo": true/false — Set true ONLY if the video is about a specific company/brand/product.
   Do NOT search for logos if the topic is general (e.g., "future of AI", "climate change", "space exploration")

3. "brand_name": The brand name to search logo for (only if needs_logo is true, else null)

4. "needs_background_music": true/false — Set true ONLY if the user hasn't indicated they don't want music.
   Default to true for most videos, but false if the user says "no music" or "silent".

5. "music_search_query": Search query for royalty-free music matching the video mood (null if not needed)

6. "needs_stock_images": true/false — Whether to download stock photos for visual backgrounds

7. "stock_image_keywords": list of 2-3 keywords for stock image search (null if not needed)

8. "suggested_visual_theme": one of "tech-futuristic", "corporate-clean", "creative-vibrant", "minimal-elegant", "dark-premium", "neon-cyberpunk", "nature-organic", "warm-cinematic"

9. "video_type": one of "informational", "advertisement", "presentation", "cinematic", "tutorial", "social-media"

Be SMART. Don't waste time searching for things that aren't relevant."""

            try:
                plan_res = await self._robust_llm_call(client, FAST_MODEL,
                    messages=[{"role": "user", "content": planning_prompt}],
                    response_format={"type": "json_object"}
                )
                raw_content = plan_res.choices[0].message.content
                if not raw_content:
                    raise ValueError("Empty or None response from OpenRouter.")
                research_plan = json.loads(raw_content)
                log.info(f"Research plan: {json.dumps(research_plan, indent=2)}")
            except Exception as e:
                log.warning(f"Research planning failed ({e}). Using default plan.")
                research_plan = {
                    "search_query": video_prompt,
                    "needs_logo": False,
                    "needs_background_music": True,
                    "needs_stock_images": True,
                    "suggested_visual_theme": "tech-futuristic",
                    "video_type": "informational"
                }

            # ── Step 2: Execute the planned searches ──
            if progress_callback: progress_callback("🔍 Searching for relevant context...")
            search_skill = WebSearchSkill()
            search_query = research_plan.get('search_query', video_prompt)
            search_res = await search_skill.execute(
                action="search",
                query=search_query,
                num_results=5
            )

            # ── Step 3: Extract branding/context from search results ──
            if progress_callback: progress_callback("📊 Extracting context & branding details...")
            video_type = research_plan.get('video_type', 'informational')
            extraction_prompt = f"""Analyze these search results and extract details for a {video_type} video about '{video_prompt}'.
Provide a JSON object with:
- 'colors': list of 5-6 hex codes (vibrant, modern palette suitable for the topic)
- 'font_style': typography description ("Inter 800 for headlines, Inter 400 for body")
- 'context': 4-5 sentences with SPECIFIC details, facts, numbers about the topic
- 'visual_theme': "{research_plan.get('suggested_visual_theme', 'tech-futuristic')}"
- 'key_points': list of 4-6 short bullet points — the main messages to display in the video
- 'title': a compelling short title for the video (max 6 words)
- 'subtitle': a one-line tagline/subtitle
Search Results: {search_res.data}
"""
            try:
                extract_res = await self._robust_llm_call(client, FAST_MODEL,
                    messages=[{"role": "user", "content": extraction_prompt}],
                    response_format={"type": "json_object"}
                )
                raw_extract = extract_res.choices[0].message.content
                if not raw_extract:
                    raise ValueError("Empty or None extraction response.")
                research_data = json.loads(raw_extract)
            except Exception as e:
                log.warning(f"Research extraction failed ({e}). Using fallback data.")
                research_data = {
                    "colors": ["#0ea5e9", "#6366f1", "#8b5cf6", "#d946ef", "#f43f5e"],
                    "context": video_prompt,
                    "visual_theme": research_plan.get('suggested_visual_theme', 'tech-futuristic'),
                    "key_points": [video_prompt],
                    "title": "Generated Video",
                    "subtitle": ""
                }
            research_data['video_type'] = video_type

            downloaded = []

            # ── Step 4: Get visual assets (stock images OR AI-generated) ──
            if research_plan.get('needs_stock_images', True):
                stock_kws = research_plan.get('stock_image_keywords', video_prompt.split()[:3])
                stock_query = " ".join(stock_kws) if isinstance(stock_kws, list) else str(stock_kws)

                if progress_callback: progress_callback("📸 Downloading stock images...")
                stock_images = []
                try:
                    stock_images = await download_pexels_images(stock_query, count=2)
                    downloaded.extend(stock_images)
                except Exception as e:
                    log.warning(f"Stock image download failed: {e}")

                # ── AI Image Generation fallback (or primary if stock fails) ──
                if not any(img.endswith('.jpg') or img.endswith('.png') for img in stock_images):
                    if progress_callback: progress_callback("🎨 Stock unavailable — generating AI images with NVIDIA NIM...")
                    try:
                        from skills.image_generation import generate_image_for_remotion

                        # Build cinematic background prompts from research context
                        context_snippet = research_data.get('context', video_prompt)[:120]
                        visual_theme = research_data.get('visual_theme', 'tech-futuristic')
                        theme_map = {
                            'tech-futuristic':  'futuristic digital technology, holographic neon glows, cyberpunk aesthetic',
                            'corporate-clean':  'clean modern office, professional minimalist, soft gradient light',
                            'creative-vibrant': 'vibrant colorful abstract art, dynamic splashes of color',
                            'minimal-elegant':  'elegant minimalist white and gold, premium luxury aesthetic',
                            'dark-premium':     'dark moody cinematic lighting, premium dark background',
                            'neon-cyberpunk':   'neon lights cyberpunk city, rain reflection, electric colors',
                            'nature-organic':   'beautiful nature landscape, soft bokeh, organic textures',
                            'warm-cinematic':   'warm golden hour cinematic, film grain, dramatic shadows',
                        }
                        theme_desc = theme_map.get(visual_theme, 'cinematic digital art')

                        ai_img_1 = await generate_image_for_remotion(
                            prompt=f"{context_snippet}, {theme_desc}, 16:9 widescreen, ultra-detailed, 4K",
                            filename="ai_bg_1.png",
                            quality="fast",
                        )
                        if ai_img_1:
                            downloaded.append(ai_img_1)
                            log.info(f"[ImageGen] AI background 1 ready: {ai_img_1}")

                        ai_img_2 = await generate_image_for_remotion(
                            prompt=f"Abstract {theme_desc} texture, seamless design element, vibrant, high contrast",
                            filename="ai_bg_2.png",
                            quality="fast",
                        )
                        if ai_img_2:
                            downloaded.append(ai_img_2)
                            log.info(f"[ImageGen] AI background 2 ready: {ai_img_2}")

                    except Exception as e:
                        log.warning(f"AI image generation also failed: {e}")

            # ── Step 5: Download logo (only if LLM decided it's a brand/product) ──
            if research_plan.get('needs_logo', False):
                brand_name = research_plan.get('brand_name', video_prompt)
                if progress_callback: progress_callback(f"🏷️ Fetching {brand_name} logo...")
                final_logo_url = await self._fetch_logo_url(search_skill, brand_name)
                if final_logo_url and final_logo_url.startswith("http"):
                    logo_name = await remotion_helper.download_asset(final_logo_url, "logo.png")
                    if logo_name: downloaded.append(logo_name)
            else:
                log.info("Skipping logo download — not relevant for this topic.")

            # ── Step 6: Download background music (only if needed) ──
            if research_plan.get('needs_background_music', True):
                if progress_callback: progress_callback("🎵 Fetching background music...")
                music_query = research_plan.get('music_search_query', 'ambient technology')
                music_url = await self._fetch_stock_item(search_skill, music_query, "music")
                if music_url and music_url.startswith("http"):
                    music_name = await remotion_helper.download_asset(music_url, "background_music.mp3")
                    if music_name: downloaded.append(music_name)
            else:
                log.info("Skipping music download — not requested for this video.")

            # ── Step 7: Generate voiceover (only if user provided text) ──
            if voiceover_text:
                if progress_callback: progress_callback("🎙️ Generating natural voiceover...")
                voice_file = await self._generate_voiceover(voiceover_text)
                if voice_file:
                    downloaded.append("voiceover.mp3")
                    if not duration_in_seconds:
                        duration_in_seconds = max(5, int(len(voiceover_text) / 13) + 2)
                else:
                    log.warning("Voiceover generation failed, proceeding without it.")

            research_data["downloaded_assets"] = downloaded
            research_data["duration_in_seconds"] = duration_in_seconds or 10
            research_data["voiceover_text"] = voiceover_text
            research_data["video_prompt"] = video_prompt
            research_data["research_plan"] = research_plan

            with open(research_file, "w") as f:
                json.dump(research_data, f, indent=2)

            # Build a smart summary
            skipped = []
            if not research_plan.get('needs_logo', False): skipped.append("logo (not a brand topic)")
            if not research_plan.get('needs_background_music', True): skipped.append("music (not requested)")
            if not voiceover_text: skipped.append("voiceover (no text provided)")
            skipped_str = f"\n**Skipped**: {', '.join(skipped)}" if skipped else ""

            return SkillResult(
                success=True,
                data=(
                    f"### Research Completed for '{video_prompt}'\n"
                    f"**Type**: {video_type.replace('-', ' ').title()}\n"
                    f"**Context**: {research_data.get('context')}\n"
                    f"**Title**: {research_data.get('title', video_prompt)}\n"
                    f"**Assets Gathered**: {', '.join(downloaded) if downloaded else 'None'}\n"
                    f"**Branding**: Colors: {', '.join(research_data.get('colors', []))}, "
                    f"Fonts: {research_data.get('font_style')}\n"
                    f"**Visual Theme**: {research_data.get('visual_theme', 'tech-futuristic')}"
                    f"{skipped_str}\n\n"
                    "Sir, I've gathered all requirements and assets. "
                    "Shall I proceed with the final motion graphics render? (Say 'GO' or 'Render')"
                ),
                metadata={"research": research_data, "paused": True}
            )

        # ─── STAGE B: PARALLEL AGENT PIPELINE (RENDER) ────────────────────
        if not os.path.exists(research_file):
            return SkillResult(success=False, data="", error="Research data missing. Please run without 'resume' first.")

        with open(research_file, "r") as f:
            research_data = json.load(f)

        fps = 30
        total_seconds = research_data.get("duration_in_seconds", 10)
        total_frames = int(total_seconds * fps)

        if progress_callback: await progress_callback("⚡ Launching 5-agent parallel pipeline...")

        react_code = await self._run_parallel_pipeline(
            research_data, composition_name, total_frames, fps, progress_callback
        )

        if not react_code or len(react_code.strip()) < 50:
            return SkillResult(success=False, data="", error="Parallel pipeline failed to produce valid code.")

        await remotion_helper.initialize()
        remotion_helper.inject_composition(
            composition_name, react_code, duration_in_frames=total_frames, fps=fps
        )
        output_name = f"{composition_name}.mp4"

        if progress_callback: await progress_callback("🎬 Starting production render...")
        video_file = await remotion_helper.render(
            composition_name, output_name, progress_callback=progress_callback
        )

        if video_file and os.path.exists(video_file):
            base_url = remotion_helper.start_preview_server()
            project_path = os.path.abspath(remotion_helper.project_path)
            studio_cmd = remotion_helper.get_studio_command()
            return SkillResult(
                success=True,
                data=(
                    f"🎬 Video successfully rendered, Sir!\n\n"
                    f"**Preview**: {base_url}/{output_name}\n"
                    f"**Video File**: {video_file}\n"
                    f"**Remotion Project**: {project_path}\n"
                    f"**Open in Remotion Studio** (for manual editing):\n"
                    f"```\n{studio_cmd}\n```\n"
                    f"The Remotion project is fully editable — you can open it in VS Code or run the studio command above."
                ),
                metadata={"video_path": video_file, "project_path": project_path}
            )
        return SkillResult(success=False, data="", error="Rendering failed. See console for details.")

    # ═════════════════════════════════════════════════════════════════════════
    # PARALLEL PIPELINE COORDINATOR (5 AGENTS)
    # ═════════════════════════════════════════════════════════════════════════

    async def _run_parallel_pipeline(self, research_data, composition_name,
                                     total_frames, fps, progress_callback=None):
        """Coordinate the 5-agent parallel pipeline for video code generation."""
        from utils.video_agent_clients import get_video_clients

        clients = get_video_clients()
        scenes = self._compute_scenes(total_frames, fps, research_data)

        log.info(f"Pipeline: {len(scenes)} scenes, {total_frames} frames, {fps} fps")

        # ── Phase 1: Parallel — Skeleton + Animation (180s hard timeout) ──
        if progress_callback:
            progress_callback(f"⚡ Agents 1 & 2 racing (skeleton + animations for {len(scenes)} scenes)...")

        log.info("Phase 1: Dispatching Skeleton (Qwen) + Animation (Gemma) in parallel...")

        skeleton_code = None
        animation_code = None

        try:
            results = await asyncio.wait_for(
                asyncio.gather(
                    self._agent_skeleton(clients['skeleton'], composition_name, research_data, scenes, total_frames, fps),
                    self._agent_animation(clients['animation'], research_data, scenes, total_frames, fps),
                    return_exceptions=True
                ),
                timeout=180  # 3 minute hard timeout for Phase 1
            )
            skeleton_code, animation_code = results
        except asyncio.TimeoutError:
            log.error("Phase 1 TIMED OUT after 180s!")
            if progress_callback: await progress_callback("⚠️ Phase 1 timed out — using fallback generators...")
        except Exception as e:
            log.error(f"Parallel dispatch failed: {e}")

        # Handle individual failures with fallbacks
        if skeleton_code is None or isinstance(skeleton_code, Exception):
            err = skeleton_code if isinstance(skeleton_code, Exception) else "timeout"
            log.warning(f"Agent 1 (Skeleton) FAILED ({err}). Using fallback skeleton.")
            skeleton_code = self._fallback_skeleton(composition_name, research_data, scenes, total_frames, fps)

        if animation_code is None or isinstance(animation_code, Exception):
            err = animation_code if isinstance(animation_code, Exception) else "timeout"
            log.warning(f"Agent 2 (Animation) FAILED ({err}). Using fallback animations.")
            animation_code = self._fallback_animations(scenes, total_frames, fps)

        log.info(f"Phase 1 complete. Skeleton: {len(skeleton_code)} chars, Animation: {len(animation_code)} chars")

        # ── Phase 2: Merge ──
        if progress_callback: await progress_callback("🔗 Merging skeleton + animations...")
        merged_code = self._merge_outputs(skeleton_code, animation_code)
        log.info(f"Phase 2 complete. Merged: {len(merged_code)} chars")

        # ── Phase 3: Design & Visual Enhancement ── NEW!
        if progress_callback: await progress_callback("🎨 Agent 3 (OpenRouter): Adding professional motion graphics & visual elements...")
        try:
            designed_code = await asyncio.wait_for(
                self._agent_design(clients['design'], merged_code, research_data, scenes, total_frames, fps),
                timeout=120
            )
        except (asyncio.TimeoutError, Exception) as e:
            log.warning(f"Agent 3 (Design) FAILED: {e}. Using Python design fallback.")
            designed_code = self._python_design_fallback(merged_code, research_data, scenes, total_frames, fps)

        log.info(f"Phase 3 complete. Designed: {len(designed_code)} chars")

        # ── Phase 4: Asset Integration (120s timeout) ──
        if progress_callback: await progress_callback("📦 Agent 4 (OpenRouter): Integrating assets & voiceover...")
        try:
            integrated_code = await asyncio.wait_for(
                self._agent_asset_sync(clients['asset_sync'], designed_code, research_data, total_frames),
                timeout=120
            )
        except (asyncio.TimeoutError, Exception) as e:
            log.warning(f"Agent 4 (Asset Sync) FAILED: {e}. Applying Python fallback.")
            integrated_code = self._python_asset_fallback(designed_code, research_data)

        log.info(f"Phase 4 complete. Integrated: {len(integrated_code)} chars")

        # ── Phase 5: Validation (60s timeout) ──
        if progress_callback: await progress_callback("✅ Agent 5 (OpenRouter): Validating & polishing code...")
        try:
            final_code = await asyncio.wait_for(
                self._agent_validator(clients['validator'], integrated_code),
                timeout=60
            )
        except (asyncio.TimeoutError, Exception) as e:
            log.warning(f"Agent 5 (Validator) FAILED: {e}. Applying Python cleanup.")
            final_code = self._python_code_cleanup(integrated_code)

        log.info(f"Phase 5 complete. Final code: {len(final_code)} chars")
        return final_code

    # ═════════════════════════════════════════════════════════════════════════
    # SCENE COMPUTATION
    # ═════════════════════════════════════════════════════════════════════════

    def _compute_scenes(self, total_frames, fps, research_data):
        """Compute scene structure based on video duration and content."""
        duration_sec = total_frames / fps

        # Scale scene count with duration
        if duration_sec <= 8:
            num_scenes = 3
        elif duration_sec <= 20:
            num_scenes = 4
        elif duration_sec <= 40:
            num_scenes = 5
        elif duration_sec <= 60:
            num_scenes = 6
        else:
            num_scenes = min(10, max(6, int(duration_sec / 10)))

        # Named scene roles with VISUAL INSTRUCTIONS
        scene_roles = [
            ("intro", "Grand opening — logo reveal with spinning ring ornament, gradient title text, particle burst, brand identity"),
            ("hook", "Key hook message — bold animated text in glassmorphism card, floating decorative shapes, progress bar animation"),
            ("main1", "First main point — split layout: text left + animated stat cards right, accent lines, icon elements"),
            ("main2", "Second main point — full-width cinematic text with parallax floating elements, data visualization"),
            ("main3", "Third key point — card grid layout with animated borders, glowing icons, staggered entry"),
            ("highlight", "Feature highlight — large centered number/stat with animated circular progress, radial glow"),
            ("detail", "Deep dive detail — multi-column layout with animated list items, connecting lines, tech grid"),
            ("transition", "Transition bridge — abstract particle wave, morphing shapes, color gradient shift"),
            ("recap", "Recap and summary — animated checklist with checkmark icons, key points highlighted"),
            ("outro", "Closing — call to action with gradient button shape, thank you text, brand sign-off, final glow"),
        ]

        # Pick roles for the number of scenes we need
        if num_scenes <= 3:
            selected = [scene_roles[0], scene_roles[2], scene_roles[-1]]
        elif num_scenes <= 5:
            selected = [scene_roles[0], scene_roles[1], scene_roles[2], scene_roles[3], scene_roles[-1]]
        else:
            selected = scene_roles[:num_scenes]

        # Distribute frames across scenes
        frames_per_scene = total_frames // num_scenes
        remainder = total_frames % num_scenes

        scenes = []
        current_frame = 0
        for i, (name, role) in enumerate(selected):
            scene_frames = frames_per_scene + (1 if i < remainder else 0)
            scenes.append({
                "index": i,
                "name": name,
                "role": role,
                "start_frame": current_frame,
                "end_frame": current_frame + scene_frames,
                "duration_frames": scene_frames,
            })
            current_frame += scene_frames

        return scenes

    def _split_voiceover_to_scenes(self, voiceover_text, scenes):
        """Split voiceover text into per-scene segments proportional to scene duration."""
        if not voiceover_text:
            return {s['name']: '' for s in scenes}

        sentences = re.split(r'(?<=[.!?])\s+', voiceover_text.strip())
        if not sentences:
            return {s['name']: '' for s in scenes}

        total_frames = sum(s['duration_frames'] for s in scenes)
        result = {}
        sent_idx = 0

        for scene in scenes:
            proportion = scene['duration_frames'] / total_frames
            num_sents = max(1, round(len(sentences) * proportion))
            scene_sents = sentences[sent_idx:sent_idx + num_sents]
            result[scene['name']] = ' '.join(scene_sents)
            sent_idx += num_sents

        # Assign any remaining sentences to the last scene
        if sent_idx < len(sentences):
            last = scenes[-1]['name']
            result[last] += ' ' + ' '.join(sentences[sent_idx:])

        return result

    # ═════════════════════════════════════════════════════════════════════════
    # AGENT 1: SKELETON GENERATOR (Qwen-3.6-Plus / Nexum)
    # ═════════════════════════════════════════════════════════════════════════

    async def _agent_skeleton(self, agent_config, composition_name, research_data,
                              scenes, total_frames, fps):
        """Generate the TSX component skeleton with multi-scene structure."""
        client = agent_config['client']
        model = agent_config['model']

        colors = research_data.get('colors', ['#667eea', '#764ba2', '#f093fb', '#4facfe', '#00f2fe'])
        context = research_data.get('context', 'Professional technology video')
        font_style = research_data.get('font_style', 'Modern sans-serif (Inter, Helvetica)')
        visual_theme = research_data.get('visual_theme', 'tech-futuristic')
        key_points = research_data.get('key_points', [])
        assets = research_data.get('downloaded_assets', [])
        voiceover_segments = self._split_voiceover_to_scenes(
            research_data.get('voiceover_text'), scenes
        )

        # Build scene description for the prompt
        scene_lines = []
        for s in scenes:
            vo_text = voiceover_segments.get(s['name'], '')
            text_hint = f' — Display text: "{vo_text}"' if vo_text else ''
            kp = key_points[s['index']] if s['index'] < len(key_points) else ''
            kp_hint = f' — Key point: "{kp}"' if kp else ''
            scene_lines.append(
                f"  Scene {s['index']} \"{s['name']}\": "
                f"from={s['start_frame']} durationInFrames={s['duration_frames']} "
                f"({s['role']}){text_hint}{kp_hint}"
            )
        scenes_desc = "\n".join(scene_lines)

        color_str = ", ".join(colors[:6])

        # Build the animation variable list the skeleton should reference
        var_refs = []
        for s in scenes:
            i = s['index']
            var_refs.append(f"  s{i}Opacity, s{i}Scale, s{i}X, s{i}Y")
        var_refs_str = "\n".join(var_refs)

        # Available stock images
        stock_imgs = [a for a in assets if a.endswith(('.jpg', '.png', '.svg')) and a != 'logo.png']
        has_stock = len(stock_imgs) > 0

        # Get video metadata
        title = research_data.get('title', research_data.get('video_prompt', 'Video'))
        subtitle = research_data.get('subtitle', '')
        video_type = research_data.get('video_type', 'informational')

        prompt = (
            f"You are an ELITE motion graphics designer AND coder. You use Remotion (React) to create\n"
            f"STUNNING professional-grade videos entirely with code — no external assets needed.\n"
            f"You design every visual element yourself: SVG shapes, animated icons, particle systems,\n"
            f"data visualizations, progress rings, morphing shapes — all built with React/CSS/SVG.\n\n"
            f"COMPOSITION NAME: {composition_name}\n"
            f"TOTAL FRAMES: {total_frames} ({total_frames/fps:.0f}s at {fps}fps)\n"
            f"VIDEO TYPE: {video_type}\n"
            f"TITLE: {title}\n"
            f"SUBTITLE: {subtitle}\n"
            f"CONTEXT: {context}\n"
            f"BRAND COLORS: {color_str}\n"
            f"FONT STYLE: {font_style}\n"
            f"VISUAL THEME: {visual_theme}\n\n"
            f"SCENE STRUCTURE (use <Sequence> for each):\n{scenes_desc}\n\n"
            f"ANIMATION VARIABLES to reference in styles (do NOT define them — they will be injected):\n"
            f"  bgPulse, bgRotate  (background animations)\n{var_refs_str}\n\n"
            f"═══ YOUR MISSION: DESIGN EVERYTHING IN CODE ═══\n\n"
            f"You have FULL creative freedom. Design and code professional motion graphics yourself.\n"
            f"Think like a motion designer at a top agency. Examples of what you CAN and SHOULD build:\n\n"
            f"VISUAL ELEMENTS YOU MUST CODE (pick the best ones for this topic):\n"
            f"  • ANIMATED SVG ICONS: Create inline <svg> elements with animated paths, circles, polygons.\n"
            f"    Example: A pulsing play button, a spinning gear, a growing chart, a network graph.\n"
            f"  • ANIMATED COUNTERS: Use Math.floor(interpolate(frame, ...)) to count up numbers/stats.\n"
            f"  • CIRCULAR PROGRESS RINGS: SVG <circle> with strokeDasharray animated by frame.\n"
            f"  • PARTICLE SYSTEMS: [...Array(N)].map() to create floating dots/circles with staggered motion.\n"
            f"  • DATA VISUALIZATION: Animated bar charts, radial charts, or line graphs using divs/SVG.\n"
            f"  • MORPHING GRADIENT ORBS: Large blurred circles (radial-gradient) that pulse and drift.\n"
            f"  • TECH GRID OVERLAYS: backgroundImage with repeating linear-gradient lines.\n"
            f"  • GLASSMORPHISM CARDS: rgba(255,255,255,0.05) + backdropFilter: blur(20px) + borders.\n"
            f"  • ANIMATED GRADIENT TEXT: Headlines with linear-gradient + WebkitBackgroundClip: text.\n"
            f"  • ACCENT LINES & BORDERS: Animated width/scale growing lines with gradient colors.\n"
            f"  • ROTATING DECORATIVE SHAPES: Diamonds, hexagons, rings using CSS transform + frame.\n"
            f"  • STAGGERED LIST ITEMS: Items that appear one after another with spring() delays.\n"
            f"  • ICON BADGES: Small SVG icons (checkmarks, arrows, stars) next to text.\n\n"
            f"STRICT CODE RULES:\n"
            f"1. Output ONLY valid TypeScript/TSX code. NO markdown fences, NO explanation.\n"
            f"2. Export: export const {composition_name}: React.FC = () => {{ ... }}\n"
            f"3. Import from 'remotion': {{ AbsoluteFill, useCurrentFrame, useVideoConfig, interpolate, spring, Sequence, Easing }}\n"
            f"4. Place this EXACT comment on its own line after useVideoConfig(): // ANIMATION_SLOT\n"
            f"5. Use <Sequence from={{N}} durationInFrames={{M}}> for each scene with exact frame values above.\n"
            f"6. Each scene MUST have a DIFFERENT layout and different visual elements — NO repetition.\n"
            f"7. Use brand colors ({color_str}) in gradients, accents, and text.\n"
            f"8. fontFamily: \"'Inter', 'Helvetica Neue', sans-serif\" for all text.\n"
            f"9. DO NOT use staticFile() or <Audio> — another agent handles that.\n"
            f"10. DO NOT define the animation variables — they are injected at ANIMATION_SLOT.\n"
            f"11. Add overflow: 'hidden' to the root AbsoluteFill.\n"
            f"12. Use the ACTUAL title '{title}' and key points in the video text, NOT placeholder text.\n\n"
            f"EXAMPLE of the minimum visual quality expected:\n{SKELETON_EXAMPLE}"
        )

        log.info(f"Agent 1 (Skeleton): Sending prompt ({len(prompt)} chars) to {model}...")

        response = await self._robust_llm_call(client, model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.4,
            max_tokens=12000
        )

        raw = response.choices[0].message.content
        code = self._extract_code_block(raw)
        log.info(f"Agent 1 (Skeleton): Received {len(code)} chars of code")
        return code

    # ═════════════════════════════════════════════════════════════════════════
    # AGENT 2: ANIMATION DETAIL ENGINE (Gemma-4-31B-IT / NIM)
    # ═════════════════════════════════════════════════════════════════════════

    async def _agent_animation(self, agent_config, research_data, scenes, total_frames, fps):
        """Generate sophisticated animation variable declarations."""
        client = agent_config['client']
        model = agent_config['model']

        # Build frame-range info for each scene
        scene_timing = []
        for s in scenes:
            scene_timing.append(
                f"  Scene {s['index']} \"{s['name']}\": frames {s['start_frame']}-{s['end_frame']-1} "
                f"({s['duration_frames']} frames, {s['duration_frames']/fps:.1f}s)"
            )
        timing_desc = "\n".join(scene_timing)

        prompt = (
            f"You are a Remotion animation specialist. Generate ONLY animation variable declarations.\n\n"
            f"TOTAL FRAMES: {total_frames} (referenced as totalFrames in code)\n"
            f"FPS: {fps}\n"
            f"SCENES:\n{timing_desc}\n\n"
            f"Generate these TypeScript variable declarations using `frame` and `fps` (already in scope):\n\n"
            f"GLOBAL ANIMATIONS (define these first):\n"
            f"  const totalFrames = {total_frames};\n"
            f"  const bgPulse — slow background scale pulse from 1 to 1.3 over total duration\n"
            f"  const bgRotate — slow background rotation from 0 to 360 over total duration\n\n"
            f"For EACH scene index i, create:\n"
            f"  const s{{i}}Opacity — fade in over first 20-30 frames of scene, clamp both sides\n"
            f"  const s{{i}}Scale  — spring from 0.7-0.85 to 1, with damping 10-14, mass 0.6-0.8\n"
            f"  const s{{i}}X     — horizontal slide (start 60-100px offset, ease to 0)\n"
            f"  const s{{i}}Y     — vertical slide (start 30-50px offset, ease to 0)\n\n"
            f"RULES:\n"
            f"1. Output ONLY TypeScript variable declarations. NO imports, NO exports, NO JSX, NO function.\n"
            f"2. Each interpolate MUST use extrapolateLeft: 'clamp' and extrapolateRight: 'clamp'.\n"
            f"3. Use spring() for scale animations: spring({{ frame: frame - START, fps, from: X, to: 1, config: {{ damping: 12, mass: 0.8, stiffness: 120 }} }})\n"
            f"4. Use Easing.bezier(0.33, 1, 0.68, 1) or Easing.out(Easing.cubic) for slide animations.\n"
            f"5. Stagger entries: opacity starts first, then scale 5 frames later, then slide 5 more frames later.\n"
            f"6. IMPORTANT: For scene N, the interpolate input ranges MUST start at scene's start_frame.\n"
            f"   Example: Scene 2 starts at frame 180, so s2Opacity = interpolate(frame, [180, 205], [0, 1], ...)\n"
            f"7. NO markdown fences, NO explanation text.\n\n"
            f"EXAMPLE (adapt frame values to YOUR scenes):\n{ANIMATION_EXAMPLE}"
        )

        log.info(f"Agent 2 (Animation): Sending prompt ({len(prompt)} chars) to {model}...")

        response = await self._robust_llm_call(client, model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.7,
            max_tokens=4096
        )

        raw = response.choices[0].message.content
        code = self._extract_code_block(raw)
        log.info(f"Agent 2 (Animation): Received {len(code)} chars of code")
        return code

    # ═════════════════════════════════════════════════════════════════════════
    # MERGE STEP (Pure Python — No LLM)
    # ═════════════════════════════════════════════════════════════════════════

    def _merge_outputs(self, skeleton_code, animation_code):
        """Replace the // ANIMATION_SLOT placeholder with animation declarations."""
        if "// ANIMATION_SLOT" in skeleton_code:
            merged = skeleton_code.replace("// ANIMATION_SLOT", animation_code, 1)
            log.info("Merge: Replaced ANIMATION_SLOT placeholder successfully.")
        else:
            # Fallback: inject after useVideoConfig line
            log.warning("Merge: ANIMATION_SLOT not found. Injecting after useVideoConfig.")
            lines = skeleton_code.split("\n")
            insert_idx = None
            for i, line in enumerate(lines):
                if "useVideoConfig" in line:
                    insert_idx = i + 1
                    break
            if insert_idx is not None:
                lines.insert(insert_idx, "\n" + animation_code + "\n")
                merged = "\n".join(lines)
            else:
                # Last resort: inject after all imports
                log.warning("Merge: Could not find useVideoConfig. Injecting after imports.")
                merged = skeleton_code.replace(
                    "const frame = useCurrentFrame();",
                    f"const frame = useCurrentFrame();\n{animation_code}",
                    1
                )
        return merged

    def _fallback_animations(self, scenes, total_frames, fps):
        """Generate rich animation code if Agent 2 fails."""
        lines = [f"  const totalFrames = {total_frames};"]
        lines.append(f"  const bgPulse = interpolate(frame, [0, totalFrames], [1, 1.3], {{ extrapolateRight: 'clamp' }});")
        lines.append(f"  const bgRotate = interpolate(frame, [0, totalFrames], [0, 360], {{ extrapolateRight: 'clamp' }});")

        for s in scenes:
            i = s['index']
            sf = s['start_frame']
            lines.append(f"  const s{i}Opacity = interpolate(frame, [{sf}, {sf + 25}], [0, 1], {{ extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }});")
            lines.append(f"  const s{i}Scale = spring({{ frame: frame - {sf}, fps, from: 0.75, to: 1, config: {{ damping: 12, mass: 0.8, stiffness: 120 }} }});")
            lines.append(f"  const s{i}X = interpolate(frame, [{sf + 5}, {sf + 35}], [80, 0], {{ extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.bezier(0.33, 1, 0.68, 1) }});")
            lines.append(f"  const s{i}Y = interpolate(frame, [{sf + 3}, {sf + 28}], [40, 0], {{ extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic) }});")

        return "\n".join(lines)

    # ═════════════════════════════════════════════════════════════════════════
    # AGENT 3: DESIGN & VISUAL ENGINE (MiniMax M2.7 / NIM) — NEW!
    # ═════════════════════════════════════════════════════════════════════════

    async def _agent_design(self, agent_config, merged_code, research_data, scenes, total_frames, fps):
        """Use MiniMax M2.7 to enhance the video with professional motion graphics elements."""
        client = agent_config['client']
        model = agent_config['model']

        colors = research_data.get('colors', ['#667eea', '#764ba2', '#f093fb'])
        context = research_data.get('context', 'Professional video')
        visual_theme = research_data.get('visual_theme', 'tech-futuristic')
        key_points = research_data.get('key_points', [])
        assets = research_data.get('downloaded_assets', [])
        stock_images = [a for a in assets if a.endswith(('.jpg', '.png')) and a != 'logo.png']

        # Build a scene summary
        scene_summary = []
        for s in scenes:
            scene_summary.append(f"Scene {s['index']} \"{s['name']}\": frames {s['start_frame']}-{s['end_frame']-1}")
        scenes_str = "\n".join(scene_summary)

        color_str = ", ".join(colors[:6])

        prompt = (
            f"You are a WORLD-CLASS motion graphics engineer. Your job is to transform basic video code "
            f"into a BREATHTAKING, premium visual production worth $50,000+.\n\n"
            f"CONTEXT: {context}\n"
            f"VISUAL THEME: {visual_theme}\n"
            f"BRAND COLORS: {color_str}\n"
            f"SCENES:\n{scenes_str}\n"
            f"TOTAL FRAMES: {total_frames} ({total_frames/fps:.0f}s)\n"
            f"AVAILABLE STOCK IMAGES: {json.dumps(stock_images)}\n\n"
            f"CURRENT CODE TO ENHANCE (take this code and add visual elements to it):\n"
            f"```\n{merged_code}\n```\n\n"
            f"YOUR MISSION — Add ALL of these visual enhancements to the existing code:\n\n"
            f"1. **BACKGROUND LAYER** (place right after opening <AbsoluteFill>, before any <Sequence>):\n"
            f"   - 2-3 large floating gradient orbs (600-900px circles with radial-gradient,\n"
            f"     brand colors at 10-20% opacity, filter: blur(50-80px), animate with bgPulse)\n"
            f"   - A subtle grid overlay pattern (repeating linear-gradient lines at 0.03 opacity)\n"
            f"   - An animated accent line strip across the top (3px height, gradient, animated translateX)\n"
            f"   - Floating particles: Use [...Array(8)].map((_, i) => {{ ... }}) to create 8 small\n"
            f"     circles (3-8px) that float from bottom to top using interpolate(frame, ..., [bottom, top])\n\n"
            f"2. **PER-SCENE DECORATIONS** (add inside each <Sequence>):\n"
            f"   - Decorative shapes: rotating diamonds, spinning circle outlines, hexagon borders\n"
            f"   - Progress indicators: animated underlines under titles (width from 0 to full)\n"
            f"   - Glow halos behind important elements (radial-gradient circles, blur)\n"
            f"   - Stat/number counters where appropriate (Math.floor(interpolate(...)))\n\n"
            f"3. **TEXT STYLING** — Upgrade all text:\n"
            f"   - Replace plain color: '#fff' headlines with gradient text:\n"
            f"     background: 'linear-gradient(135deg, #fff, {colors[0]})',\n"
            f"     WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent'\n"
            f"   - Add textShadow: '0 4px 30px rgba(...)' with brand color for glow\n"
            f"   - Add letterSpacing: 2-4 to subtitles, textTransform: 'uppercase'\n\n"
            f"4. **GLASSMORPHISM CARDS** for content containers:\n"
            f"   - background: 'rgba(255,255,255,0.05)'\n"
            f"   - backdropFilter: 'blur(20px)'\n"
            f"   - border: '1px solid rgba(255,255,255,0.08)'\n"
            f"   - borderRadius: 20-24, padding: 40-60px\n"
            f"   - boxShadow: '0 20px 60px rgba(0,0,0,0.3)'\n\n"
            f"5. **STOCK IMAGES** — If available ({json.dumps(stock_images)}), add them:\n"
            f"   - Use: <img src={{staticFile('{stock_images[0] if stock_images else 'stock_1.jpg'}')}} style={{...}} />\n"
            f"   - Style: position: absolute, width/height: 100%, objectFit: 'cover', opacity: 0.08-0.15\n"
            f"   - Place as subtle background textures behind scenes\n"
            f"   - Make sure to add 'staticFile' to the remotion import if using images!\n\n"
            f"6. **TRANSITIONS between scenes**: At the end of each scene's content,\n"
            f"   add a fade-out using the LAST 15-20 frames of the scene:\n"
            f"   - Apply opacity fade: interpolate(frame, [scene_end-20, scene_end], [1, 0], clamp)\n\n"
            f"OUTPUT RULES:\n"
            f"- Return the COMPLETE modified TSX code with all enhancements added.\n"
            f"- Do NOT remove any existing code — only ADD to it.\n"
            f"- Do NOT change imports, exports, or animation variables.\n"
            f"- Keep all existing <Sequence> structure intact.\n"
            f"- Output ONLY valid TypeScript/TSX. NO markdown fences, NO explanation.\n"
            f"- overflow: 'hidden' MUST be on the root <AbsoluteFill>.\n"
        )

        log.info(f"Agent 3 (Design): Sending prompt ({len(prompt)} chars) to {model}...")

        response = await self._robust_llm_call(client, model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.5,
            max_tokens=16000
        )

        raw = response.choices[0].message.content
        code = self._extract_code_block(raw)
        log.info(f"Agent 3 (Design): Received {len(code)} chars of code")

        # Validate the design agent didn't break the code
        if "export const" not in code or len(code) < len(merged_code) * 0.5:
            log.warning("Agent 3 (Design): Output looks broken, using fallback.")
            return self._python_design_fallback(merged_code, research_data, scenes, total_frames, fps)

        return code

    def _python_design_fallback(self, code, research_data, scenes, total_frames, fps):
        """Fallback: inject professional visual elements using Python string manipulation."""
        colors = research_data.get('colors', ['#667eea', '#764ba2', '#f093fb', '#4facfe', '#00f2fe'])
        c1 = colors[0] if len(colors) > 0 else '#667eea'
        c2 = colors[1] if len(colors) > 1 else '#764ba2'
        c3 = colors[2] if len(colors) > 2 else '#f093fb'

        # 1. Inject background visual layer AFTER the opening <AbsoluteFill>
        bg_elements = f'''
      {{/* ═══ Professional Background Layer ═══ */}}
      {{/* Floating gradient orb 1 */}}
      <div style={{{{
        position: "absolute", width: 800, height: 800, borderRadius: "50%",
        background: "radial-gradient(circle, {c1}25 0%, transparent 70%)",
        top: "-15%", right: "-10%",
        transform: `scale(${{bgPulse}}) rotate(${{bgRotate}}deg)`,
        filter: "blur(60px)", pointerEvents: "none",
      }}}} />
      {{/* Floating gradient orb 2 */}}
      <div style={{{{
        position: "absolute", width: 600, height: 600, borderRadius: "50%",
        background: "radial-gradient(circle, {c3}20 0%, transparent 70%)",
        bottom: "-10%", left: "-5%",
        transform: `scale(${{bgPulse * 0.85}})`,
        filter: "blur(50px)", pointerEvents: "none",
      }}}} />
      {{/* Floating gradient orb 3 */}}
      <div style={{{{
        position: "absolute", width: 400, height: 400, borderRadius: "50%",
        background: "radial-gradient(circle, {c2}15 0%, transparent 70%)",
        top: "40%", left: "50%",
        transform: `scale(${{bgPulse * 0.7}})`,
        filter: "blur(40px)", pointerEvents: "none",
      }}}} />

      {{/* Grid overlay */}}
      <div style={{{{
        position: "absolute", inset: 0,
        backgroundImage: "linear-gradient(rgba(255,255,255,0.03) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.03) 1px, transparent 1px)",
        backgroundSize: "60px 60px",
        opacity: 0.5, pointerEvents: "none",
      }}}} />

      {{/* Animated accent line */}}
      <div style={{{{
        position: "absolute", top: 0, left: 0, right: 0, height: 3,
        background: "linear-gradient(90deg, transparent, {c1}, {c3}, transparent)",
        transform: `translateX(${{interpolate(frame, [0, {total_frames}], [-100, 100])}})`,
        pointerEvents: "none",
      }}}} />

      {{/* Bottom accent line */}}
      <div style={{{{
        position: "absolute", bottom: 0, left: 0, right: 0, height: 2,
        background: "linear-gradient(90deg, transparent, {c2}60, transparent)",
        opacity: 0.5, pointerEvents: "none",
      }}}} />

      {{/* Floating particles */}}
      {{[...Array(8)].map((_, i) => {{
        const pY = interpolate(frame, [0, {total_frames}], [100 + i * 12, -20 - i * 10], {{ extrapolateRight: "clamp" }});
        const pOp = interpolate(frame, [i * 15, i * 15 + 30, {total_frames} - 30, {total_frames}], [0, 0.5, 0.5, 0], {{ extrapolateLeft: "clamp", extrapolateRight: "clamp" }});
        return (
          <div key={{i}} style={{{{
            position: "absolute",
            left: `${{8 + i * 11}}%`,
            top: `${{pY}}%`,
            width: 3 + (i % 3) * 3,
            height: 3 + (i % 3) * 3,
            borderRadius: "50%",
            background: i % 2 === 0 ? "{c1}80" : "{c3}60",
            opacity: pOp,
            filter: "blur(1px)",
            pointerEvents: "none",
          }}}} />
        );
      }})}}

      {{/* Decorative diamond shapes */}}
      <div style={{{{
        position: "absolute", top: "12%", right: "8%",
        width: 40, height: 40,
        border: "2px solid {c1}30",
        transform: `rotate(${{45 + frame * 0.3}}deg)`,
        pointerEvents: "none",
      }}}} />
      <div style={{{{
        position: "absolute", bottom: "15%", left: "6%",
        width: 25, height: 25,
        background: "{c3}15",
        transform: `rotate(${{45 - frame * 0.2}}deg)`,
        pointerEvents: "none",
      }}}} />
      <div style={{{{
        position: "absolute", top: "60%", right: "15%",
        width: 18, height: 18,
        border: "1.5px solid {c2}25",
        transform: `rotate(${{frame * 0.4}}deg)`,
        pointerEvents: "none",
      }}}} />
'''

        # Find the first child content after the root AbsoluteFill opening
        # We need to inject AFTER the opening <AbsoluteFill ...> tag
        root_fill_match = re.search(r'(<AbsoluteFill\s+style=\{\{[^}]*\}\}[^>]*>)', code)
        if root_fill_match:
            insert_pos = root_fill_match.end()
            code = code[:insert_pos] + "\n" + bg_elements + "\n" + code[insert_pos:]
            log.info("Design fallback: Injected background visual layer.")
        else:
            log.warning("Design fallback: Could not find root AbsoluteFill to inject into.")

        # 2. Add overflow: hidden to root AbsoluteFill
        code = code.replace(
            'style={{ background:',
            'style={{ overflow: "hidden", background:'
        )
        if 'overflow:' not in code and 'overflow: ' not in code:
            code = code.replace(
                'style={{background:',
                'style={{overflow:"hidden",background:'
            )

        # 3. Upgrade plain white text to gradient text
        code = re.sub(
            r'color:\s*"#fff",\s*marginBottom',
            f'background: "linear-gradient(135deg, #ffffff, {c1})", WebkitBackgroundClip: "text", WebkitTextFillColor: "transparent", marginBottom',
            code,
            count=2  # Only upgrade first 2 occurrences
        )

        # 4. Enhance text shadows on remaining white text
        code = re.sub(
            r'(color:\s*"#fff")(,\s*maxWidth)',
            f'\\1, textShadow: "0 4px 30px {c1}40"\\2',
            code,
            count=3
        )

        return code

    # ═════════════════════════════════════════════════════════════════════════
    # AGENT 4: ASSET-INTEGRATION & SYNC (MiniMax M2.7 / NIM)
    # ═════════════════════════════════════════════════════════════════════════

    async def _agent_asset_sync(self, agent_config, merged_code, research_data, total_frames):
        """Insert staticFile calls, Audio tags, and sync voiceover timing."""
        client = agent_config['client']
        model = agent_config['model']

        assets = research_data.get('downloaded_assets', [])
        voiceover = research_data.get('voiceover_text', '')

        prompt = (
            f"You are a Remotion asset integration specialist.\n\n"
            f"AVAILABLE ASSETS in public folder: {json.dumps(assets)}\n"
            f"TOTAL FRAMES: {total_frames}\n"
            f"VOICEOVER TEXT: {voiceover or 'None'}\n\n"
            f"TASK: Take the code below and make these modifications:\n\n"
            f"1. Add 'staticFile, Audio' to the remotion import if not present.\n"
            f"2. If 'voiceover.mp3' is in assets: Add <Audio src={{staticFile('voiceover.mp3')}} /> inside the root <AbsoluteFill> (NOT inside a Sequence).\n"
            f"3. If 'background_music.mp3' is in assets: Add <Audio src={{staticFile('background_music.mp3')}} volume={{0.15}} /> inside the root <AbsoluteFill>.\n"
            f"4. If 'logo.png' is in assets: In the first scene (intro), add an <img> tag:\n"
            f"   <img src={{staticFile('logo.png')}} style={{{{ width: 120, height: 120, objectFit: 'contain', marginBottom: 20, borderRadius: 16 }}}} />\n"
            f"5. For any asset referenced in the code that is NOT in the available assets list, COMMENT OUT that line.\n"
            f"6. Output ONLY the complete modified TypeScript code. NO markdown fences, NO explanation.\n\n"
            f"CODE TO MODIFY:\n{merged_code}"
        )

        log.info(f"Agent 4 (Asset Sync): Sending prompt ({len(prompt)} chars) to {model}...")

        response = await self._robust_llm_call(client, model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
            max_tokens=16000
        )

        raw = response.choices[0].message.content
        code = self._extract_code_block(raw)
        log.info(f"Agent 4 (Asset Sync): Received {len(code)} chars of code")
        return code

    def _python_asset_fallback(self, code, research_data):
        """Fallback: integrate assets with Python string manipulation if Agent 4 fails."""
        assets = research_data.get('downloaded_assets', [])

        # Add Audio/staticFile imports if needed using robust regex
        remotion_import_match = re.search(r'import\s*\{([^}]+)\}\s*from\s*["\']remotion["\']', code)
        if remotion_import_match:
            current_imports = [i.strip() for i in remotion_import_match.group(1).split(",")]
            needed_imports = []
            if ("voiceover.mp3" in assets or "background_music.mp3" in assets or "logo.png" in assets) and "staticFile" not in current_imports:
                needed_imports.append("staticFile")
            if ("voiceover.mp3" in assets or "background_music.mp3" in assets) and "Audio" not in current_imports:
                needed_imports.append("Audio")
            if ("Img" not in current_imports):
                needed_imports.append("Img")
            
            if needed_imports:
                new_imports_str = ", ".join(current_imports + needed_imports)
                new_import_line = f'import {{ {new_imports_str} }} from "remotion"'
                code = code.replace(remotion_import_match.group(0), new_import_line)

        # Add Audio tags before closing </AbsoluteFill>
        audio_tags = []
        if "voiceover.mp3" in assets:
            audio_tags.append("      <Audio src={staticFile('voiceover.mp3')} />")
        if "background_music.mp3" in assets:
            audio_tags.append("      <Audio src={staticFile('background_music.mp3')} volume={0.15} />")

        if audio_tags:
            audio_block = "\n".join(audio_tags)
            # Find the last </AbsoluteFill>
            if "</AbsoluteFill>" in code:
                parts = code.rsplit("</AbsoluteFill>", 1)
                code = parts[0] + audio_block + "\n    </AbsoluteFill>" + parts[1]

        # Comment out missing assets
        for asset in ["logo.png", "background_music.mp3", "voiceover.mp3"]:
            if asset not in assets:
                if f"staticFile('{asset}')" in code or f'staticFile("{asset}")' in code:
                    code = re.sub(
                        rf'^.*staticFile\([\'\\"]{asset}[\\\'\\"].*$',
                        f"      {{'{'{/* '}{asset} not available {'*/}'}'}}'",
                        code,
                        flags=re.MULTILINE
                    )

        return code

    # ═════════════════════════════════════════════════════════════════════════
    # AGENT 5: VALIDATION & REFACTOR (GLM-5.1 / NIM)
    # ═════════════════════════════════════════════════════════════════════════

    async def _agent_validator(self, agent_config, code):
        """Validate, deduplicate imports, fix syntax, ensure compilability."""
        client = agent_config['client']
        model = agent_config['model']

        prompt = (
            f"You are a TypeScript/React code validator. Fix the code below so it compiles cleanly.\n\n"
            f"TASKS:\n"
            f"1. Remove any markdown code fences (``` or ```tsx) if present.\n"
            f"2. Ensure there is exactly ONE import statement from 'remotion' with all needed symbols.\n"
            f"3. Fix any duplicate variable declarations.\n"
            f"4. Fix unbalanced brackets, braces, or parentheses.\n"
            f"5. Ensure the component is properly exported.\n"
            f"6. Remove any explanation text that isn't valid code.\n"
            f"7. Ensure all referenced variables (s0Opacity, s1Scale, bgPulse, bgRotate, etc.) are defined.\n"
            f"   If any are missing, add a fallback: const varName = 1; (for opacity/scale) or const varName = 0; (for X/Y/rotate)\n"
            f"8. Ensure the root <AbsoluteFill> has overflow: 'hidden' in its style.\n"
            f"9. Fix any JSX syntax errors (missing closing tags, wrong attribute syntax, etc.).\n"
            f"10. Output ONLY the final clean TypeScript code. NO markdown, NO explanation.\n\n"
            f"CODE:\n{code}"
        )

        log.info(f"Agent 5 (Validator): Sending prompt ({len(prompt)} chars) to {model}...")

        response = await self._robust_llm_call(client, model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=16000
        )

        raw = response.choices[0].message.content
        cleaned = self._extract_code_block(raw)

        # Final Python safety pass
        cleaned = self._python_code_cleanup(cleaned)

        log.info(f"Agent 5 (Validator): Final code {len(cleaned)} chars")
        return cleaned

    def _python_code_cleanup(self, code):
        """Final Python-based cleanup — always runs even if Agent 5 succeeds."""
        # Strip markdown fences
        code = re.sub(r'^```\w*\n?', '', code, flags=re.MULTILINE)
        code = re.sub(r'\n?```$', '', code, flags=re.MULTILINE)
        code = code.strip()

        # Ensure the file starts with an import
        if not code.startswith("import"):
            # Try to find where imports start
            match = re.search(r'^import\s', code, re.MULTILINE)
            if match:
                code = code[match.start():]

        # Ensure the file has a component export
        if "export const" not in code and "export default" not in code:
            log.warning("Cleanup: No export found in code!")

        # Ensure bgRotate is defined (commonly missing)
        if "bgRotate" in code and "const bgRotate" not in code:
            # Add bgRotate after bgPulse
            if "const bgPulse" in code:
                code = code.replace(
                    "const bgPulse",
                    f"const bgRotate = interpolate(frame, [0, {9999}], [0, 360], {{ extrapolateRight: 'clamp' }});\n  const bgPulse",
                    1
                )
            else:
                # Add after useVideoConfig
                code = code.replace(
                    "// ANIMATION_SLOT",
                    "const bgRotate = 0;\n  // ANIMATION_SLOT",
                    1
                )

        return code

    # ═════════════════════════════════════════════════════════════════════════
    # CODE EXTRACTION HELPER
    # ═════════════════════════════════════════════════════════════════════════

    def _extract_code_block(self, raw: str) -> str:
        """Extract TypeScript code from potentially markdown-wrapped LLM output."""
        raw = raw.strip()

        # If wrapped in code fences, extract content
        if "```" in raw:
            # Find the largest code block
            blocks = re.findall(r'```(?:tsx?|typescript|jsx?|javascript)?\n?(.*?)```', raw, re.DOTALL)
            if blocks:
                # Return the longest block (most likely the actual code)
                code = max(blocks, key=len).strip()
                return code

        # If it starts with import or export, it's likely raw code
        if raw.startswith("import") or raw.startswith("export") or raw.startswith("//") or raw.startswith("const"):
            return raw

        # Try to find code starting from first import statement
        match = re.search(r'^(import\s.+)', raw, re.MULTILINE | re.DOTALL)
        if match:
            return match.group(1).strip()

        # Last resort: return as-is
        return raw

    # ═════════════════════════════════════════════════════════════════════════
    # ASSET HELPERS (from original — improved)
    # ═════════════════════════════════════════════════════════════════════════

    async def _fetch_stock_item(self, search_skill, query: str, item_type: str = "image") -> str:
        """Search Pixabay for a high-quality asset URL using robust scraping."""
        log.info(f"Smart Hunting for {item_type}: {query}")
        base_url = "https://pixabay.com/images/search/" if item_type == "image" else "https://pixabay.com/music/search/"
        search_url = f"{base_url}{query.replace(' ', '%20')}/"

        try:
            await search_skill.execute(action="navigate", url=search_url)

            if item_type == "image":
                js_script = "() => { const img = document.querySelector('div.container--3Y77us img'); return img ? img.src : ''; }"
                res = await search_skill.execute(action="run_js", script=js_script)
                return res.data if res.success and isinstance(res.data, str) and res.data.startswith("http") else ""
            else:
                log.info("Triggering playback to reveal audio source...")
                await search_skill.execute(action="click", query='button[class*="playOverlay"]')
                await asyncio.sleep(2)

                js_script = "() => { const audio = document.querySelector('audio'); return audio ? audio.src : ''; }"
                res = await search_skill.execute(action="run_js", script=js_script)
                return res.data if res.success and isinstance(res.data, str) and res.data.startswith("http") else ""
        except Exception as e:
            log.warning(f"Smart Hunt failed: {e}")
            return ""

    async def _fetch_logo_url(self, search_skill, brand_name: str) -> str:
        """Attempt to find a clean logo URL for a brand."""
        log.info(f"Hunting for official {brand_name} logo...")

        # Try Clearbit first (most reliable for known brands)
        clean_name = re.sub(r'[^a-zA-Z0-9]', '', brand_name.lower())
        clearbit_url = f"https://logo.clearbit.com/{clean_name}.com"

        # Quick check if Clearbit works
        try:
            import httpx
            async with httpx.AsyncClient(follow_redirects=True) as client:
                resp = await client.head(clearbit_url, timeout=5.0)
                if resp.status_code == 200:
                    log.info(f"Clearbit logo found for {brand_name}")
                    return clearbit_url
        except Exception:
            pass

        # Fallback to web search
        query = f"{brand_name} official logo transparent png svg"
        res = await search_skill.execute(action="search", query=query, num_results=3)

        import config
        from openai import AsyncOpenAI
        client = AsyncOpenAI(base_url=config.OPENROUTER_BASE_URL, api_key=config.OPENROUTER_API_KEY)

        pick_prompt = (
            f"Pick the most likely DIRECT high-res logo image URL (PNG/SVG) from these results: {res.data}. "
            f"Return ONLY the direct URL string. No markdown, no quotes, no explanation."
        )
        pick_res = await self._robust_llm_call(client, "openrouter/free",
            messages=[{"role": "user", "content": pick_prompt}]
        )
        url = pick_res.choices[0].message.content.strip().strip("`'\"")

        # Validate it looks like a URL
        if url.startswith("http") and ("." in url):
            return url
        return ""

    # ═════════════════════════════════════════════════════════════════════════
    # VOICEOVER GENERATION (Edge-TTS — free, neural, human-like)
    # ═════════════════════════════════════════════════════════════════════════

    async def _generate_voiceover(self, text: str) -> str:
        """Generate a natural voiceover using Microsoft Edge Neural TTS (free, high-quality)."""
        try:
            import edge_tts
        except ImportError:
            log.error("edge-tts not installed. Run: pip install edge-tts")
            return ""

        target_path = os.path.join(remotion_helper.public_path, "voiceover.mp3")

        # Ensure public directory exists
        os.makedirs(remotion_helper.public_path, exist_ok=True)

        # en-US-GuyNeural: Professional male narrator voice (natural, warm)
        # Alternatives: en-US-AriaNeural (female, expressive), en-US-JennyNeural (female, natural)
        voice = "en-US-GuyNeural"

        try:
            log.info(f"Generating voiceover with Edge TTS ({voice})... Text length: {len(text)} chars")
            communicate = edge_tts.Communicate(text, voice)
            await communicate.save(target_path)

            if os.path.exists(target_path) and os.path.getsize(target_path) > 500:
                size_kb = os.path.getsize(target_path) / 1024
                log.info(f"Voiceover generated successfully: {target_path} ({size_kb:.1f} KB)")
                return "voiceover.mp3"
            else:
                log.error(f"TTS output file is empty or too small: {target_path}")
                return ""
        except Exception as e:
            log.error(f"Edge TTS generation failed: {e}")
            return ""

    # ═════════════════════════════════════════════════════════════════════════
    # FALLBACK GENERATORS (Pure Python — Professional Grade)
    # ═════════════════════════════════════════════════════════════════════════

    def _fallback_skeleton(self, composition_name, research_data, scenes, total_frames, fps):
        """Generate a PROFESSIONAL TSX skeleton if Agent 1 fails — now with full visual elements."""
        voiceover_segments = self._split_voiceover_to_scenes(
            research_data.get('voiceover_text', ''), scenes
        )
        colors = research_data.get('colors', ['#667eea', '#764ba2', '#f093fb', '#4facfe', '#00f2fe'])
        c1 = colors[0] if len(colors) > 0 else '#667eea'
        c2 = colors[1] if len(colors) > 1 else '#764ba2'
        c3 = colors[2] if len(colors) > 2 else '#f093fb'
        context = research_data.get('context', 'Professional video presentation')
        key_points = research_data.get('key_points', [])

        # Different layout templates for variety
        layout_templates = [
            # 0: Centered with decorative rings (intro)
            lambda i, name, vo, kp: f'''
      <Sequence from={{{scenes[i]['start_frame']}}} durationInFrames={{{scenes[i]['duration_frames']}}}>
        <AbsoluteFill style={{{{
          display: "flex", justifyContent: "center", alignItems: "center", flexDirection: "column",
          opacity: s{i}Opacity, transform: `scale(${{s{i}Scale}}) translateY(${{s{i}Y}}px)`,
        }}}}>
          {{/* Spinning ring ornament */}}
          <div style={{{{ position: "absolute", width: 450, height: 450, borderRadius: "50%", border: "2px solid {c1}20", transform: `rotate(${{frame * 0.5}}deg)` }}}} />
          <div style={{{{ position: "absolute", width: 380, height: 380, borderRadius: "50%", border: "1px solid {c3}15", transform: `rotate(${{-frame * 0.3}}deg)` }}}} />
          {{/* Glow halo */}}
          <div style={{{{ position: "absolute", width: 300, height: 300, borderRadius: "50%", background: "radial-gradient(circle, {c1}15 0%, transparent 70%)", filter: "blur(30px)" }}}} />
          <div style={{{{
            fontSize: 82, fontWeight: 800,
            background: "linear-gradient(135deg, #ffffff, {c1})",
            WebkitBackgroundClip: "text", WebkitTextFillColor: "transparent",
            textAlign: "center", lineHeight: 1.15, fontFamily: "'Inter', sans-serif",
            position: "relative",
          }}}}>
            {name.replace('_', ' ').title()}
          </div>
          {{/* Animated underline */}}
          <div style={{{{ width: interpolate(frame, [{scenes[i]['start_frame'] + 15}, {scenes[i]['start_frame'] + 50}], [0, 350], {{ extrapolateLeft: "clamp", extrapolateRight: "clamp" }}), height: 3, borderRadius: 2, marginTop: 16, background: "linear-gradient(90deg, {c1}, {c3})" }}}} />
          <div style={{{{ fontSize: 28, color: "rgba(255,255,255,0.6)", marginTop: 24, fontWeight: 400, letterSpacing: 4, textTransform: "uppercase", maxWidth: 900, textAlign: "center" }}}}>
            {vo}
          </div>
        </AbsoluteFill>
      </Sequence>''',

            # 1: Glassmorphism card layout
            lambda i, name, vo, kp: f'''
      <Sequence from={{{scenes[i]['start_frame']}}} durationInFrames={{{scenes[i]['duration_frames']}}}>
        <AbsoluteFill style={{{{
          display: "flex", justifyContent: "center", alignItems: "center",
          opacity: s{i}Opacity, transform: `translateX(${{s{i}X}}px)`,
        }}}}>
          {{/* Decorative shapes */}}
          <div style={{{{ position: "absolute", top: "12%", right: "10%", width: 45, height: 45, border: "2px solid {c1}30", transform: `rotate(${{45 + frame * 0.3}}deg)` }}}} />
          <div style={{{{ position: "absolute", bottom: "18%", left: "7%", width: 30, height: 30, background: "{c3}15", transform: `rotate(${{45 - frame * 0.2}}deg)` }}}} />
          <div style={{{{
            maxWidth: 1100, textAlign: "center",
            background: "rgba(255,255,255,0.05)", backdropFilter: "blur(20px)",
            padding: "60px 80px", borderRadius: 24,
            border: "1px solid rgba(255,255,255,0.1)",
            boxShadow: "0 20px 60px rgba(0,0,0,0.3), inset 0 1px 0 rgba(255,255,255,0.1)",
            transform: `scale(${{s{i}Scale}})`,
          }}}}>
            <div style={{{{ fontSize: 14, color: "{c1}", letterSpacing: 4, textTransform: "uppercase", marginBottom: 20, fontWeight: 600 }}}}>
              {name.replace('_', ' ').upper()}
            </div>
            <div style={{{{
              fontSize: 52, fontWeight: 700,
              background: "linear-gradient(135deg, #ffffff 0%, {c1} 100%)",
              WebkitBackgroundClip: "text", WebkitTextFillColor: "transparent",
              lineHeight: 1.3,
            }}}}>
              {vo if vo else kp if kp else name.replace('_', ' ').title()}
            </div>
          </div>
        </AbsoluteFill>
      </Sequence>''',

            # 2: Split layout with accent bar
            lambda i, name, vo, kp: f'''
      <Sequence from={{{scenes[i]['start_frame']}}} durationInFrames={{{scenes[i]['duration_frames']}}}>
        <AbsoluteFill style={{{{
          display: "flex", justifyContent: "center", alignItems: "center",
          opacity: s{i}Opacity,
          padding: "0 120px",
        }}}}>
          <div style={{{{ display: "flex", alignItems: "center", gap: 60, transform: `translateY(${{s{i}Y}}px)` }}}}>
            {{/* Left accent bar */}}
            <div style={{{{ width: 4, height: 200, borderRadius: 2, background: "linear-gradient(180deg, {c1}, {c3})", transform: `scaleY(${{s{i}Scale}})` }}}} />
            <div style={{{{ flex: 1 }}}}>
              <div style={{{{ fontSize: 16, color: "{c1}", letterSpacing: 3, textTransform: "uppercase", marginBottom: 16, fontWeight: 600 }}}}>
                {name.replace('_', ' ').upper()}
              </div>
              <div style={{{{ fontSize: 56, fontWeight: 800, color: "#fff", lineHeight: 1.2, marginBottom: 20, textShadow: "0 4px 30px {c1}30" }}}}>
                {kp if kp else name.replace('_', ' ').title()}
              </div>
              <div style={{{{ fontSize: 24, color: "rgba(255,255,255,0.6)", lineHeight: 1.6, maxWidth: 800 }}}}>
                {vo}
              </div>
              {{/* Progress bar */}}
              <div style={{{{ width: 300, height: 3, borderRadius: 2, marginTop: 30, background: "rgba(255,255,255,0.1)", overflow: "hidden" }}}}>
                <div style={{{{ width: `${{interpolate(frame, [{scenes[i]['start_frame']}, {scenes[i]['start_frame'] + scenes[i]['duration_frames'] * 0.6}], [0, 100], {{ extrapolateLeft: "clamp", extrapolateRight: "clamp" }})}}%`, height: "100%", background: "linear-gradient(90deg, {c1}, {c3})", borderRadius: 2 }}}} />
              </div>
            </div>
          </div>
        </AbsoluteFill>
      </Sequence>''',

            # 3: Centered stat / highlight style
            lambda i, name, vo, kp: f'''
      <Sequence from={{{scenes[i]['start_frame']}}} durationInFrames={{{scenes[i]['duration_frames']}}}>
        <AbsoluteFill style={{{{
          display: "flex", justifyContent: "center", alignItems: "center", flexDirection: "column",
          opacity: s{i}Opacity, transform: `scale(${{s{i}Scale}})`,
        }}}}>
          {{/* Radial glow */}}
          <div style={{{{ position: "absolute", width: 400, height: 400, borderRadius: "50%", background: "radial-gradient(circle, {c1}15 0%, transparent 70%)", filter: "blur(40px)" }}}} />
          <div style={{{{
            fontSize: 72, fontWeight: 800,
            background: "linear-gradient(135deg, {c1}, {c3})",
            WebkitBackgroundClip: "text", WebkitTextFillColor: "transparent",
            textAlign: "center", lineHeight: 1.2,
            position: "relative",
          }}}}>
            {kp if kp else name.replace('_', ' ').title()}
          </div>
          {{/* Divider */}}
          <div style={{{{ width: 80, height: 3, borderRadius: 2, marginTop: 20, marginBottom: 20, background: "linear-gradient(90deg, {c1}, {c3})" }}}} />
          <div style={{{{ fontSize: 26, color: "rgba(255,255,255,0.6)", maxWidth: 900, textAlign: "center", lineHeight: 1.5 }}}}>
            {vo}
          </div>
        </AbsoluteFill>
      </Sequence>''',
        ]

        scene_jsx = []
        for idx, s in enumerate(scenes):
            i = s['index']
            vo_text = voiceover_segments.get(s['name'], '')
            kp = key_points[i] if i < len(key_points) else ''
            # Cycle through layout templates for variety
            template = layout_templates[idx % len(layout_templates)]
            scene_jsx.append(template(i, s['name'], vo_text, kp))

        jsx = "\n".join(scene_jsx)

        return f'''import React from "react";
import {{ AbsoluteFill, useCurrentFrame, useVideoConfig, interpolate, spring, Sequence, Easing }} from "remotion";

export const {composition_name}: React.FC = () => {{
  const frame = useCurrentFrame();
  const {{ fps, durationInFrames }} = useVideoConfig();

  // ANIMATION_SLOT

  return (
    <AbsoluteFill style={{{{ overflow: "hidden", background: "linear-gradient(135deg, #0f0c29 0%, #302b63 50%, #24243e 100%)" }}}}>
      {{/* ═══ Professional Background Layer ═══ */}}
      {{/* Floating gradient orb 1 */}}
      <div style={{{{ position: "absolute", width: 800, height: 800, borderRadius: "50%", background: "radial-gradient(circle, {c1}20 0%, transparent 70%)", top: "-15%", right: "-10%", transform: `scale(${{bgPulse}}) rotate(${{bgRotate}}deg)`, filter: "blur(60px)", pointerEvents: "none" }}}} />
      {{/* Floating gradient orb 2 */}}
      <div style={{{{ position: "absolute", width: 600, height: 600, borderRadius: "50%", background: "radial-gradient(circle, {c3}18 0%, transparent 70%)", bottom: "-10%", left: "-5%", transform: `scale(${{bgPulse * 0.85}})`, filter: "blur(50px)", pointerEvents: "none" }}}} />
      {{/* Floating gradient orb 3 */}}
      <div style={{{{ position: "absolute", width: 400, height: 400, borderRadius: "50%", background: "radial-gradient(circle, {c2}12 0%, transparent 70%)", top: "40%", left: "50%", transform: `scale(${{bgPulse * 0.7}})`, filter: "blur(40px)", pointerEvents: "none" }}}} />

      {{/* Grid overlay */}}
      <div style={{{{ position: "absolute", inset: 0, backgroundImage: "linear-gradient(rgba(255,255,255,0.03) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.03) 1px, transparent 1px)", backgroundSize: "60px 60px", opacity: 0.5, pointerEvents: "none" }}}} />

      {{/* Animated accent line */}}
      <div style={{{{ position: "absolute", top: 0, left: 0, right: 0, height: 3, background: "linear-gradient(90deg, transparent, {c1}, {c3}, transparent)", transform: `translateX(${{interpolate(frame, [0, durationInFrames], [-100, 100])}}%)`, pointerEvents: "none" }}}} />

      {{/* Floating particles */}}
      {{[...Array(8)].map((_, i) => {{
        const pY = interpolate(frame, [0, durationInFrames], [100 + i * 12, -20 - i * 10], {{ extrapolateRight: "clamp" }});
        const pOp = interpolate(frame, [i * 15, i * 15 + 30, durationInFrames - 30, durationInFrames], [0, 0.5, 0.5, 0], {{ extrapolateLeft: "clamp", extrapolateRight: "clamp" }});
        return (
          <div key={{i}} style={{{{ position: "absolute", left: `${{8 + i * 11}}%`, top: `${{pY}}%`, width: 3 + (i % 3) * 3, height: 3 + (i % 3) * 3, borderRadius: "50%", background: i % 2 === 0 ? "{c1}80" : "{c3}60", opacity: pOp, filter: "blur(1px)", pointerEvents: "none" }}}} />
        );
      }})}}

      {{/* Decorative diamonds */}}
      <div style={{{{ position: "absolute", top: "12%", right: "8%", width: 40, height: 40, border: "2px solid {c1}30", transform: `rotate(${{45 + frame * 0.3}}deg)`, pointerEvents: "none" }}}} />
      <div style={{{{ position: "absolute", bottom: "15%", left: "6%", width: 25, height: 25, background: "{c3}15", transform: `rotate(${{45 - frame * 0.2}}deg)`, pointerEvents: "none" }}}} />

      {jsx}
    </AbsoluteFill>
  );
}};
'''
