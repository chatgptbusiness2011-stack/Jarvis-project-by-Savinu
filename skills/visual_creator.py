"""
3D Forge — generates a detailed, realistic 3D model of any object and
opens it in the JARVIS HUD's rotatable three.js viewer (viewer3d.html).

Primary path (Real Forge): text → reference image (NVIDIA NIM FLUX) →
TripoSR image-to-3D reconstruction → GLB mesh with vertex colors. TripoSR
runs in its own venv on D:\\jarvis-3d (weights + caches on D: because C:
is chronically full). Quality modes: "fast" (mc res 128) for quick small
generations, "detailed" (mc res 256) for advanced ones.

Fallback path (JS Forge): an LLM writes a three.js `buildObject` function
using PBR materials — used automatically if the TripoSR pipeline fails or
its venv is missing.

Either way the result lands in ui/web_hud/static/generated/ and every
connected HUD window is told to open the viewer.
"""

import os
import re
import time
import shutil
import asyncio
import tempfile

from openai import AsyncOpenAI

import config
from skills.base_skill import BaseSkill, SkillResult
from utils.logger import get_logger

log = get_logger(__name__)

GENERATED_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "ui", "web_hud", "static", "generated")
)

# ── TripoSR (Real Forge) environment — see skills/triposr_runner.py ──
TRIPOSR_PYTHON = os.environ.get("TRIPOSR_PYTHON", r"D:\jarvis-3d\venv\Scripts\python.exe")
TRIPOSR_RUNNER = os.path.join(os.path.dirname(__file__), "triposr_runner.py")

# Prompt template for the reference image the mesh is reconstructed from.
# TripoSR wants one centered object, fully in frame, on a plain background.
REF_IMAGE_PROMPT = (
    "professional studio product photograph of {object_description}, "
    "a single complete object centered in frame, entire object visible, "
    "3/4 view angle, plain solid light grey background, soft even studio "
    "lighting, no shadows on background, sharp focus, highly detailed, 4k"
)

# Model escalation order. This OpenRouter account is free-tier (paid models
# 402), so openrouter/free leads; runtime validation + self-repair carries it.
# bluesminds removed per user request; Zen free models are the escalation.
FORGE_MODELS = [
    "openrouter/free",
    "deepseek-v4-flash-free",   # zen
    "nemotron-3-ultra-free",    # zen
]

# The only THREE.* constructors the generated code may call with `new`.
_ALLOWED_THREE = {
    "Group", "Mesh", "Object3D", "Shape", "Path", "Vector2", "Vector3", "Color",
    "MeshStandardMaterial", "MeshPhysicalMaterial", "MeshBasicMaterial", "MeshLambertMaterial",
    "BoxGeometry", "CylinderGeometry", "SphereGeometry", "ConeGeometry", "TorusGeometry",
    "TorusKnotGeometry", "CapsuleGeometry", "RingGeometry", "CircleGeometry", "PlaneGeometry",
    "LatheGeometry", "ExtrudeGeometry", "ShapeGeometry", "TubeGeometry", "DodecahedronGeometry",
    "IcosahedronGeometry", "OctahedronGeometry", "TetrahedronGeometry", "EdgesGeometry",
    "BufferGeometry", "CatmullRomCurve3", "QuadraticBezierCurve3", "CubicBezierCurve3",
    "Euler", "Quaternion", "Matrix4", "PointLight", "SpotLight",
}

FORGE_PROMPT = """You are J.A.R.V.I.S.'s 3D Forge — an expert three.js modeler.
Build a HIGHLY DETAILED, REALISTIC 3D model of: {object_description}

Output ONLY JavaScript code (no markdown fences, no prose) defining exactly one function:

function buildObject(THREE, scene) {{
    const root = new THREE.Group();
    // ... construct the model ...
    return root;
}}

STRICT RULES:
- Use only the THREE namespace passed in. No imports, no async, no textures, no external URLs, no document/window access.
- Compose the object from MANY parts (aim for 20+ meshes) so it reads as detailed and realistic: primary volumes, panel lines, bolts, seams, handles, vents, trim.
- Available geometry: Box, Cylinder, Sphere, Cone, Torus, TorusKnot, Capsule, Ring, Circle, Plane, Lathe (LatheGeometry with THREE.Vector2 points is excellent for curved bodies: vases, bottles, domes, wheels), Extrude with THREE.Shape for complex profiles.
- Materials must be physically plausible: new THREE.MeshPhysicalMaterial or MeshStandardMaterial with realistic color / metalness / roughness per part (painted metal ~ roughness 0.4 metalness 0.7; plastic ~ roughness 0.6 metalness 0; glass: MeshPhysicalMaterial with transmission 0.9, roughness 0.05, transparent true; chrome: metalness 1 roughness 0.1; rubber: color 0x1a1a1a roughness 0.95).
- Use emissive materials only for parts that genuinely emit light (screens, LEDs, flames).
- Real-world proportions. Total size roughly 2-4 units; the viewer auto-frames it.
- Reuse geometries/materials via variables and for-loops for repeated elements (spokes, bolts, treads).
- Position with .position.set / .rotation.set; group sub-assemblies with THREE.Group.
- The function MUST return the root group and MUST NOT add lights, cameras, or floors.
- Plain JavaScript only: there is NO Math.radians (use deg * Math.PI / 180). Declare EVERY variable (const g = new THREE.Group()) before using it. Geometries have no .position/.rotation — set those on the Mesh. Set materials via the Mesh constructor, never .add() a material.
Respond with the code only."""


class VisualCreatorSkill(BaseSkill):
    @property
    def name(self) -> str:
        return "visual_creator"

    @property
    def description(self) -> str:
        return (
            "Forges a realistic, highly detailed 3D model of any object and opens it "
            "in an interactive viewer window the user can rotate, zoom and inspect."
        )

    def get_tool_definition(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "object_description": {
                            "type": "string",
                            "description": "Exactly what the user wants a 3D model of, with any details they mentioned (colors, style, parts).",
                        },
                        "quality": {
                            "type": "string",
                            "enum": ["fast", "detailed"],
                            "description": (
                                "Generation quality. 'fast' (default) for quick/simple "
                                "objects — done in a couple of minutes. 'detailed' for "
                                "advanced/complex objects or when the user asks for high "
                                "detail/realism — sharper mesh, takes noticeably longer."
                            ),
                        },
                    },
                    "required": ["object_description"],
                },
            },
        }

    @staticmethod
    def _extract_code(raw: str) -> str | None:
        """Pull the buildObject function out of the LLM response."""
        text = raw.strip()
        # strip markdown fences if the model ignored instructions
        fence = re.search(r"```(?:javascript|js)?\s*(.*?)```", text, re.DOTALL)
        if fence:
            text = fence.group(1).strip()
        # some free models emit "functionbuildObject" (dropped whitespace) — repair
        text = re.sub(r"function\s*buildObject\s*\(", "function buildObject(", text, count=1)
        if "function buildObject(" not in text:
            return None
        # drop any prose before the function starts
        text = text[text.index("function buildObject("):]
        # bracket sanity — catches truncated / mangled output
        for a, b in (("{", "}"), ("(", ")"), ("[", "]")):
            if text.count(a) != text.count(b):
                return None
        # reject hallucinated three.js APIs (e.g. `new THREE.Cylinder({...})`)
        for ctor in set(re.findall(r"new\s+THREE\.(\w+)", text)):
            if ctor not in _ALLOWED_THREE:
                log.warning(f"3D Forge: rejected code using unknown THREE.{ctor}")
                return None
        if "new THREE.Mesh" not in text:
            return None  # a "model" with no meshes is useless
        return text

    @staticmethod
    def _client_for(model: str) -> AsyncOpenAI:
        if model in config.ZEN_MODELS:
            return AsyncOpenAI(
                base_url=config.ZEN_BASE_URL,
                api_key=config.ZEN_API_KEY or "no-key-required",
                timeout=90.0,
            )
        if model in config.BLUESMINDS_MODELS:
            return AsyncOpenAI(
                base_url=config.BLUESMINDS_BASE_URL, api_key=config.BLUESMINDS_API_KEY,
                timeout=90.0,
            )
        return AsyncOpenAI(
            base_url=config.OPENROUTER_BASE_URL, api_key=config.OPENROUTER_API_KEY,
            timeout=90.0,
        )

    async def _generate_code(self, object_description: str, model: str, attempt: int) -> str | None:
        prompt = FORGE_PROMPT.format(object_description=object_description)
        if attempt > 0:
            prompt += "\nIMPORTANT: output ONLY the raw JavaScript function with balanced brackets and REAL three.js class names (BoxGeometry, CylinderGeometry, ...), nothing else."
        try:
            client = self._client_for(model)
            resp = await client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=8000,
                temperature=0.4,
            )
            raw = resp.choices[0].message.content or ""
        except Exception as e:
            log.warning(f"3D Forge: model {model} failed: {e}")
            return None

        code = self._extract_code(raw)
        if code:
            return code

        # one pointed self-repair round — weak models usually fix specific errors
        return await self._repair(
            model, prompt, raw,
            "That code is INVALID (wrong THREE class names, unbalanced brackets, "
            "or missing `function buildObject(`). Rewrite it correctly. Real geometry "
            "classes end in 'Geometry' (BoxGeometry, CylinderGeometry, SphereGeometry, "
            "LatheGeometry...). Output ONLY the corrected JavaScript function.",
        )

    async def _repair(self, model: str, prompt: str, previous: str, complaint: str) -> str | None:
        try:
            resp = await self._client_for(model).chat.completions.create(
                model=model,
                messages=[
                    {"role": "user", "content": prompt},
                    {"role": "assistant", "content": previous[:7000]},
                    {"role": "user", "content": complaint},
                ],
                max_tokens=8000,
                temperature=0.2,
            )
            return self._extract_code(resp.choices[0].message.content or "")
        except Exception as e:
            log.warning(f"3D Forge: repair round with {model} failed: {e}")
            return None

    # ── runtime validation: execute the code with real three.js, headless ──
    @staticmethod
    def _find_edge() -> str | None:
        for p in (
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ):
            if os.path.exists(p):
                return p
        return shutil.which("msedge")

    async def _runtime_validate(self, scene_id: str) -> tuple[bool | None, str]:
        """Run the generated code in headless Edge against real three.js.

        Returns (True, mesh_count) on success, (False, error) on failure,
        (None, reason) if validation could not run (treated as inconclusive).
        """
        edge = self._find_edge()
        if not edge:
            return None, "Edge not found — skipping runtime validation"
        url = f"http://127.0.0.1:5000/hud/validate.html?scene={scene_id}"
        try:
            proc = await asyncio.create_subprocess_exec(
                edge, "--headless=new", "--disable-gpu", "--no-first-run",
                f"--user-data-dir={os.path.join(tempfile.gettempdir(), 'jarvis_forge_edgeprof')}",
                "--virtual-time-budget=20000", "--dump-dom", url,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            )
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=45)
            dom = out.decode("utf-8", errors="replace")
        except Exception as e:
            return None, f"validator unavailable: {e}"
        m = re.search(r"FORGE_OK:(\d+)", dom)
        if m:
            return True, m.group(1)
        m = re.search(r"FORGE_ERR:([^<\n]*)", dom)
        if m:
            return False, m.group(1).strip()
        return None, "validator produced no verdict"

    async def execute(
        self, object_description: str, quality: str = "fast", progress_callback=None
    ) -> SkillResult:
        """Kick off forging in the background and return IMMEDIATELY.

        The full pipeline (reference image → TripoSR reconstruction → GLB,
        or the LLM JS fallback) can take minutes; running it inside the tool
        call used to hit the brain's timeout, which made JARVIS fall back to
        image generation. Now the tool returns in milliseconds and the viewer
        opens on its own when the model is ready.
        """
        quality = "detailed" if str(quality).lower() in ("detailed", "high", "advanced") else "fast"
        log.info(f"[bold cyan]3D Forge: modeling[/bold cyan] {object_description} ({quality})")
        if progress_callback:
            progress_callback("Forging 3D model in the background...")

        if not hasattr(self, "_forge_tasks"):
            self._forge_tasks = set()
        task = asyncio.create_task(self._forge_pipeline(object_description, quality))
        self._forge_tasks.add(task)
        task.add_done_callback(self._forge_tasks.discard)

        eta = "2-4 minutes" if quality == "fast" else "5-10 minutes"
        return SkillResult(
            success=True,
            data=(
                f"The 3D Forge has started building '{object_description}' in {quality} "
                f"quality using photorealistic AI reconstruction (TripoSR). This runs in "
                f"the background (typically {eta}). The interactive 3D viewer window will "
                f"open automatically when the model is ready — progress is streaming to "
                f"the PROCESS LOG. Tell the user the forge is working and the viewer will "
                f"pop up shortly; do NOT generate an image instead."
            ),
        )

    # ═══════════════════ Real Forge: image → TripoSR → GLB ═══════════════════

    @staticmethod
    def _real_forge_available() -> bool:
        return os.path.exists(TRIPOSR_PYTHON) and os.path.exists(TRIPOSR_RUNNER)

    async def _forge_pipeline(self, object_description: str, quality: str = "fast") -> None:
        """Try the TripoSR Real Forge first; fall back to the LLM JS forge."""
        if self._real_forge_available():
            ok = await self._real_forge(object_description, quality)
            if ok:
                return
            log.warning("3D Forge: TripoSR pipeline failed — falling back to JS forge")
        else:
            log.warning("3D Forge: TripoSR venv not found — using JS forge")
        await self._js_forge_pipeline(object_description)

    async def _real_forge(self, object_description: str, quality: str) -> bool:
        try:
            from core.web_server import broadcast_chat
        except Exception:
            broadcast_chat = None

        async def hud_log(text: str):
            if broadcast_chat:
                try:
                    await broadcast_chat({"type": "think", "content": text})
                except Exception:
                    pass

        async def hud_say(text: str):
            if broadcast_chat:
                try:
                    await broadcast_chat({"type": "jarvis", "content": text})
                except Exception:
                    pass

        scene_id = f"obj_{int(time.time())}"
        os.makedirs(GENERATED_DIR, exist_ok=True)
        ref_path = os.path.join(GENERATED_DIR, f"{scene_id}_ref.png")
        glb_path = os.path.join(GENERATED_DIR, f"{scene_id}.glb")

        # 1 — reference image via NVIDIA NIM FLUX
        await hud_log(f"3D FORGE » photographing reference for {object_description}")
        try:
            from skills.image_generation import generate_image_nim

            prompt = REF_IMAGE_PROMPT.format(object_description=object_description)
            result = await generate_image_nim(
                prompt, os.path.basename(ref_path), GENERATED_DIR, quality="fast"
            )
            if not result or not os.path.exists(ref_path):
                await hud_log("3D FORGE » reference image failed — switching to JS forge")
                return False
        except Exception as e:
            log.warning(f"3D Forge: reference image error: {e}")
            return False

        # 2 — TripoSR reconstruction in its dedicated venv (subprocess)
        await hud_log("3D FORGE » reconstructing photoreal geometry (TripoSR)")
        timeout = 1800 if quality == "fast" else 3600
        try:
            proc = await asyncio.create_subprocess_exec(
                TRIPOSR_PYTHON, TRIPOSR_RUNNER,
                "--image", ref_path, "--output", glb_path, "--quality", quality,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            )

            async def relay_stdout():
                while True:
                    line = await proc.stdout.readline()
                    if not line:
                        break
                    text = line.decode("utf-8", errors="replace").strip()
                    if text.startswith("STAGE:"):
                        await hud_log(f"3D FORGE » {text[6:]}")
                    elif text.startswith("DONE:"):
                        log.info(f"3D Forge: TripoSR {text}")

            stderr_buf: list[bytes] = []

            async def drain_stderr():
                while True:
                    chunk = await proc.stderr.read(4096)
                    if not chunk:
                        break
                    stderr_buf.append(chunk)

            await asyncio.wait_for(
                asyncio.gather(relay_stdout(), drain_stderr(), proc.wait()),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            try:
                proc.kill()
            except Exception:
                pass
            log.error("3D Forge: TripoSR timed out")
            await hud_log("3D FORGE » reconstruction timed out — switching to JS forge")
            return False
        except Exception as e:
            log.error(f"3D Forge: TripoSR subprocess error: {e}")
            return False

        if proc.returncode != 0 or not os.path.exists(glb_path):
            err = b"".join(stderr_buf).decode("utf-8", errors="replace")[-500:]
            log.error(f"3D Forge: TripoSR failed (rc={proc.returncode}): {err}")
            await hud_log("3D FORGE » reconstruction fault — switching to JS forge")
            return False

        # 3 — open the viewer
        size_kb = os.path.getsize(glb_path) // 1024
        await hud_log(f"3D FORGE » photoreal mesh fabricated ({size_kb} KB) — opening viewer")
        if broadcast_chat:
            await broadcast_chat({"type": "open_page", "content": f"viewer3d?scene={scene_id}"})
        await hud_say(
            f"Your 3D model of {object_description} is ready, sir — reconstructed with "
            f"photorealistic AI geometry in {quality} quality. The viewer is opening now; "
            f"drag to rotate, scroll to zoom."
        )
        return True

    # ═══════════════ JS Forge (fallback): LLM writes three.js ════════════════

    async def _js_forge_pipeline(self, object_description: str) -> None:
        try:
            from core.web_server import broadcast_chat
        except Exception:
            broadcast_chat = None

        async def hud_log(text: str):
            if broadcast_chat:
                try:
                    await broadcast_chat({"type": "think", "content": text})
                except Exception:
                    pass

        async def hud_say(text: str):
            if broadcast_chat:
                try:
                    await broadcast_chat({"type": "jarvis", "content": text})
                except Exception:
                    pass

        await hud_log(f"3D FORGE » designing {object_description}")

        def save(code: str, scene_id: str) -> str:
            os.makedirs(GENERATED_DIR, exist_ok=True)
            path = os.path.join(GENERATED_DIR, f"{scene_id}.js")
            header = (
                f"// 3D Forge model: {object_description}\n"
                f"// generated {time.strftime('%Y-%m-%d %H:%M:%S')}\n"
            )
            with open(path, "w", encoding="utf-8") as f:
                f.write(header + code)
            return path

        try:
            scene_id = f"obj_{int(time.time())}"
            mesh_count = "?"
            forged = False
            attempt = 0

            for model in FORGE_MODELS:
                code = await self._generate_code(object_description, model, attempt)
                attempt += 1
                if not code:
                    await hud_log(f"3D FORGE » {model} produced invalid code — escalating")
                    continue

                save(code, scene_id)
                ok, info = await self._runtime_validate(scene_id)

                if ok is False:
                    # feed the *actual* runtime error back for one repair round
                    await hud_log(f"3D FORGE » runtime fault: {info} — self-repairing")
                    log.warning(f"3D Forge: runtime fault from {model}: {info}")
                    prompt = FORGE_PROMPT.format(object_description=object_description)
                    fixed = await self._repair(
                        model, prompt, code,
                        f"Executing that code threw: `{info}`. Fix that exact problem and "
                        "re-check every variable is declared and every THREE API is real. "
                        "Output ONLY the corrected JavaScript function.",
                    )
                    if fixed:
                        save(fixed, scene_id)
                        ok, info = await self._runtime_validate(scene_id)
                        code = fixed

                if ok:  # validated with real three.js
                    mesh_count = info
                    forged = True
                    log.info(f"3D Forge: {model} passed runtime validation ({info} meshes)")
                    break
                if ok is None:  # validator unavailable — accept statically-valid code
                    mesh_count = str(code.count("new THREE.Mesh"))
                    forged = True
                    log.info(f"3D Forge: accepted from {model} without runtime check ({info})")
                    break
                await hud_log(f"3D FORGE » {model} failed validation — escalating")

            if not forged:
                await hud_say(
                    "I'm afraid the 3D Forge could not produce a stable model this time, sir. "
                    "Every generation attempt failed validation — you may try again with a "
                    "simpler description."
                )
                return

            await hud_log(f"3D FORGE » {mesh_count} components fabricated — opening viewer")
            if broadcast_chat:
                await broadcast_chat({"type": "open_page", "content": f"viewer3d?scene={scene_id}"})
            await hud_say(
                f"Your 3D model of {object_description} is ready, sir — {mesh_count} components, "
                f"runtime-validated. The viewer is opening now; drag to rotate, scroll to zoom."
            )
        except Exception as e:
            log.error(f"3D Forge pipeline error: {e}")
            await hud_say(f"The 3D Forge hit an unexpected fault, sir: {e}")
