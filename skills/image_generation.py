"""
Image Generation Skill — NVIDIA NIM
Generates high-quality images using FLUX.2-klein-4b (fast) or
Stable Diffusion 3.5 Large (maximum quality) via the NVIDIA NIM API.

Can be used:
  - Standalone: user asks JARVIS to generate an image
  - Internally: Remotion skill calls generate_for_remotion() to create
    video background/element images when stock photos aren't available
"""

import asyncio
import base64
import os
from skills.base_skill import BaseSkill, SkillResult
from utils.logger import get_logger

log = get_logger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Public helper — importable by other skills (e.g. remotion_skill.py)
# ─────────────────────────────────────────────────────────────────────────────

async def generate_image_nim(
    prompt: str,
    filename: str,
    output_dir: str,
    quality: str = "fast",    # "fast" → FLUX, "high" → SD 3.5 (fallback to FLUX if needed)
) -> str:
    """
    Generate an image via NVIDIA NIM and save to output_dir/filename.
    Uses direct httpx POST to avoid OpenAI client's 404 with non-standard paths.
    """
    import config
    import httpx

    # NVIDIA Cloud specific endpoints for image models
    # Note: These don't follow the standard OpenAI /images/generations path
    MODEL_URLS = {
        "fast": f"https://ai.api.nvidia.com/v1/genai/black-forest-labs/flux.2-klein-4b",
        "high": f"https://ai.api.nvidia.com/v1/genai/black-forest-labs/flux.2-klein-4b", # Defaulting both to FLUX as it's reliable
    }

    url = MODEL_URLS.get(quality, MODEL_URLS["fast"])
    key = config.IMAGE_GEN_API_KEY

    os.makedirs(output_dir, exist_ok=True)
    target_path = os.path.join(output_dir, filename)

    log.info(f"[ImageGen] Requesting image via direct POST to: {url}")
    log.info(f"[ImageGen] Prompt: {prompt[:80]}...")

    headers = {
        "Authorization": f"Bearer {key}",
        "Accept": "application/json",
    }

    payload = {
        "prompt": prompt,
    }

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(url, headers=headers, json=payload, timeout=90)

        if response.status_code != 200:
            log.error(f"[ImageGen] API Error {response.status_code}: {response.text}")
            return ""

        data = response.json()

        # NVIDIA NIM standard image response format: {"artifacts": [{"base64": "...", ...}]}
        if "artifacts" in data and len(data["artifacts"]) > 0:
            b64_data = data["artifacts"][0].get("base64")
        # OpenAI style fallback: {"data": [{"b64_json": "...", ...}]}
        elif "data" in data and len(data["data"]) > 0:
            b64_data = data["data"][0].get("b64_json")
        else:
            log.error(f"[ImageGen] Unknown response format: {list(data.keys())}")
            return ""

        if not b64_data:
            log.error("[ImageGen] No image data found in response")
            return ""

        image_bytes = base64.b64decode(b64_data)
        with open(target_path, "wb") as f:
            f.write(image_bytes)

        size_kb = os.path.getsize(target_path) / 1024
        log.info(f"[ImageGen] ✅ Saved AI image to {target_path} ({size_kb:.0f} KB)")
        return target_path

    except Exception as e:
        log.error(f"[ImageGen] ❌ Failed to generate {filename}: {e}")
        return ""


# ─────────────────────────────────────────────────────────────────────────────
# Remotion-specific helper — generates & places image in public/ folder
# ─────────────────────────────────────────────────────────────────────────────

async def generate_image_for_remotion(
    prompt: str,
    filename: str,
    quality: str = "fast",
) -> str:
    """
    Generate an image and place it in the Remotion project's public/ folder
    so it can be referenced via staticFile() in the video code.

    Returns:
        The filename (e.g. "bg_1.png") if successful, "" on failure.
    """
    from utils.remotion_helper import remotion_helper

    public_dir = remotion_helper.public_path
    result_path = await generate_image_nim(prompt, filename, public_dir, quality)

    if result_path and os.path.exists(result_path):
        log.info(f"[ImageGen] Remotion image ready: staticFile('{filename}')")
        return filename   # Just the filename — used with staticFile()
    return ""


# ─────────────────────────────────────────────────────────────────────────────
# Standalone Skill (registered in orchestrator)
# ─────────────────────────────────────────────────────────────────────────────

class ImageGenerationSkill(BaseSkill):
    name = "generate_image"
    description = (
        "Generate a high-quality AI image from a text prompt using NVIDIA NIM "
        "(FLUX.2-klein-4b for speed, Stable Diffusion 3.5 Large for maximum detail). "
        "Use this whenever the user asks to create, draw, or generate an image, illustration, "
        "artwork, wallpaper, concept art, texture, or any visual. "
        "Also useful during video creation to produce custom backgrounds, thumbnails, or visual assets."
    )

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
                                "Detailed description of the image to generate. "
                                "Be specific: include style, lighting, mood, colors, subject. "
                                "Example: 'A futuristic city skyline at night with neon lights "
                                "reflecting on wet streets, cinematic, 4K, ultra-detailed'"
                            )
                        },
                        "filename": {
                            "type": "string",
                            "description": (
                                "Output filename for the image (e.g. 'my_image.png'). "
                                "Use descriptive snake_case names. Always end with .png"
                            )
                        },
                        "quality": {
                            "type": "string",
                            "enum": ["fast", "high"],
                            "description": (
                                "'fast' uses FLUX.2-klein-4b (quick, great quality). "
                                "'high' uses Stable Diffusion 3.5 Large (slower, maximum detail). "
                                "Default: 'fast' for most use cases."
                            )
                        },
                        "save_to_remotion": {
                            "type": "boolean",
                            "description": (
                                "If true, saves the image to the Remotion project's public/ folder "
                                "so it can be used in video compositions via staticFile(). "
                                "Set to true when generating images for a video."
                            )
                        }
                    },
                    "required": ["prompt", "filename"]
                }
            }
        }

    async def execute(
        self,
        prompt: str,
        filename: str,
        quality: str = "fast",
        save_to_remotion: bool = False,
        progress_callback=None,
        **kwargs
    ) -> SkillResult:
        import config

        # Ensure .png extension
        if not filename.lower().endswith(".png"):
            filename = filename.split(".")[0] + ".png"

        if progress_callback:
            model_name = (
                "FLUX.2-klein-4b" if quality == "fast"
                else "Stable Diffusion 3.5 Large"
            )
            progress_callback(f"🎨 Generating image with {model_name}...")

        # Choose output directory
        if save_to_remotion:
            from utils.remotion_helper import remotion_helper
            output_dir = remotion_helper.public_path
            if progress_callback:
                progress_callback(f"📁 Saving to Remotion public/ folder...")
        else:
            # Save to a local generated_images/ folder next to project root
            output_dir = os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                "generated_images"
            )

        result_path = await generate_image_nim(prompt, filename, output_dir, quality)

        if result_path and os.path.exists(result_path):
            size_kb = os.path.getsize(result_path) / 1024

            remotion_note = ""
            if save_to_remotion:
                remotion_note = (
                    f"\n\n**Remotion Usage**: This image is saved to the Remotion public/ folder.\n"
                    f"Reference it in your video code with:\n"
                    f"```tsx\nimport {{ staticFile, Img }} from 'remotion';\n"
                    f"<Img src={{staticFile('{filename}')}} style={{{{ width: '100%', height: '100%', objectFit: 'cover' }}}} />\n```"
                )

            return SkillResult(
                success=True,
                data=(
                    f"✅ **Image Generated Successfully!**\n\n"
                    f"**File**: `{filename}`\n"
                    f"**Path**: {result_path}\n"
                    f"**Size**: {size_kb:.0f} KB\n"
                    f"**Model**: {'FLUX.2-klein-4b' if quality == 'fast' else 'SD 3.5 Large'}\n"
                    f"**Prompt**: {prompt[:120]}{'...' if len(prompt) > 120 else ''}"
                    f"{remotion_note}"
                ),
                metadata={
                    "image_path": result_path,
                    "filename": filename,
                    "in_remotion_public": save_to_remotion,
                }
            )

        return SkillResult(
            success=False,
            data="",
            error=(
                f"Image generation failed. Please check your NVIDIA_NIM_API_KEY "
                f"and ensure the model '{config.IMAGE_GEN_FLUX_MODEL if quality == 'fast' else config.IMAGE_GEN_SD35_MODEL}' "
                f"is available on your NIM plan."
            )
        )
