"""
JARVIS Agent — Local Music Generation Runtime

Two local models, each in its own venv on D: (C: is chronically full on this
machine, and the weights are several GB):

  sao      Stable Audio Open Small (341M) — CPU, <=11s stereo loops/SFX/beds.
           Fast enough to feel interactive on the i7-1065G7. No vocals.
  acestep  ACE-Step 1.5 (2B turbo, INT8 + CPU offload) — full songs WITH
           vocals and lyrics, 10s-600s. Fits the MX230's 4GB, but this GPU
           has no tensor cores, so expect minutes, not seconds.

Both run as SUBPROCESSES. A model that OOMs or fails to import must never be
able to take the HUD down with it — same isolation used for TripoSR.

Worker protocol (stdout, one per line):
    PROG:<pct>|<label>      progress update
    DONE:<abs path>         finished, audio written
    ERR:<message>           failed
"""

import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
import uuid

import config
from utils.logger import get_logger
from utils.paths import get_base_dir, get_data_dir

log = get_logger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Locations — weights and venvs on D:, finished audio in data/music
# ─────────────────────────────────────────────────────────────────────────────

MUSIC_ROOT = os.environ.get("JARVIS_MUSIC_ROOT", r"D:\jarvis-audio")
HF_CACHE = os.environ.get("JARVIS_HF_CACHE", r"D:\hf-cache")

SAO_VENV = os.path.join(MUSIC_ROOT, "sao-venv")
ACESTEP_DIR = os.path.join(MUSIC_ROOT, "ACE-Step-1.5")
ACESTEP_VENV = os.path.join(ACESTEP_DIR, ".venv")
ACESTEP_CKPT = os.path.join(ACESTEP_DIR, "checkpoints")

_SCRIPTS = os.path.join(get_base_dir(), "scripts")
SAO_WORKER = os.path.join(_SCRIPTS, "music_worker_sao.py")
ACESTEP_WORKER = os.path.join(_SCRIPTS, "music_worker_acestep.py")
ACESTEP_DOWNLOADER = os.path.join(_SCRIPTS, "music_download_acestep.py")

# The four components ACE-Step's own `check_main_model_exists` insists on. If
# any is absent the model silently starts a ~10GB download from inside its init
# call, which is what used to freeze the HUD at 8% — see `weights_present`.
ACESTEP_COMPONENTS = ("acestep-v15-turbo", "acestep-5Hz-lm-1.7B",
                      "Qwen3-Embedding-0.6B", "vae")
# Mirrors acestep.model_downloader._contains_model_weights.
_WEIGHT_FILES = ("model.safetensors", "model.safetensors.index.json",
                 "pytorch_model.bin", "pytorch_model.bin.index.json",
                 "diffusion_pytorch_model.safetensors",
                 "diffusion_pytorch_model.safetensors.index.json",
                 "diffusion_pytorch_model.bin",
                 "diffusion_pytorch_model.bin.index.json")
ACESTEP_WEIGHTS_GB = 10.1


def _venv_python(venv_dir: str) -> str:
    if os.name == "nt":
        return os.path.join(venv_dir, "Scripts", "python.exe")
    return os.path.join(venv_dir, "bin", "python")


def output_dir() -> str:
    d = os.path.join(get_data_dir(), "music")
    os.makedirs(d, exist_ok=True)
    return d


# ─────────────────────────────────────────────────────────────────────────────
# Engine registry
#
# `vocals`     — can the engine sing lyrics at all
# `max_secs`   — hard ceiling the model was trained for
# `eta`        — seconds of compute per second of audio on THIS machine
# `load_secs`  — fixed cost per run: weights off disk, onto the card, quantised
#
# ACE-Step's figures are measured, not guessed: a 10s instrumental took 65s to
# load and 329s to render on 2026-07-28 (bfloat16, INT8, 8 steps) — 33 s/s. For
# scale, an MX230 benches ~76 GFLOP/s fp32, roughly 1.8x this laptop's CPU and
# ~450x slower than the RTX 3090 ACE-Step quotes its "<10s per song" on. Both
# figures are replaced by whatever the machine actually does — see
# `_calibration`. SAO's are still estimates; it has never been installed.
# ─────────────────────────────────────────────────────────────────────────────

ENGINES = {
    "sao": {
        "id": "sao",
        "label": "Stable Audio Open Small",
        "short": "SAO SMALL",
        "params": "341M",
        "desc": "Instant instrumentals, loops & SFX · CPU · up to 11s · no vocals",
        "device": "CPU",
        "vocals": False,
        "min_secs": 1,
        "max_secs": 11,
        "default_secs": 11,
        "default_steps": 8,
        "max_steps": 24,
        "default_cfg": 7.0,
        "license": "Stability AI Community License (free under $1M revenue)",
        "eta": 6.0,
        "load_secs": 25,
    },
    "acestep": {
        "id": "acestep",
        "label": "ACE-Step 1.5 Turbo",
        "short": "ACE-STEP",
        "params": "2B",
        "desc": "Full songs with real vocals & lyrics · GPU INT8 + offload · up to 10 min",
        "device": "GPU (4GB, INT8 + CPU offload)",
        "vocals": True,
        "min_secs": 10,
        "max_secs": 600,
        "default_secs": 60,
        "default_steps": 8,
        "max_steps": 20,
        "default_cfg": 7.0,
        "license": "MIT",
        "eta": 33.0,
        "load_secs": 90,
    },
}

DEFAULT_ENGINE = "sao"

# Engine chooser popup options (mirrors ENGINE_OPTIONS in video_router.py)
ENGINE_OPTIONS = [
    {"value": "acestep", "label": "ACE-Step 1.5",
     "desc": "Full song with vocals · lyrics · up to 10 min · slower on this GPU"},
    {"value": "sao", "label": "Stable Audio Open Small",
     "desc": "Fast instrumental loop / bed · up to 11s · CPU · no vocals"},
]


def venv_present(engine: str) -> bool:
    if engine == "sao":
        return os.path.exists(_venv_python(SAO_VENV))
    if engine == "acestep":
        return os.path.exists(_venv_python(ACESTEP_VENV))
    return False


def weights_present(engine: str) -> bool:
    """Are the model weights already on disk?

    A venv on its own is not "installed": ACE-Step will happily start and then
    block for an hour downloading 10GB from inside its init call. Treating
    weights as part of the install is what keeps that out of generation time.
    """
    if engine != "acestep":
        return True          # SAO pulls its 341M through HF cache on first use
    return all(
        any(os.path.exists(os.path.join(ACESTEP_CKPT, comp, w)) for w in _WEIGHT_FILES)
        for comp in ACESTEP_COMPONENTS
    )


def weights_bytes_on_disk(engine: str) -> int:
    if engine != "acestep" or not os.path.isdir(ACESTEP_CKPT):
        return 0
    total = 0
    for root, _dirs, files in os.walk(ACESTEP_CKPT):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def engine_installed(engine: str) -> bool:
    return venv_present(engine) and weights_present(engine)


def engine_status() -> list[dict]:
    """Everything the Music Lab needs to render its model selector."""
    out = []
    cal = _calibration()
    for e in ENGINES.values():
        eid = e["id"]
        venv = venv_present(eid)
        weights = weights_present(eid)
        measured = cal.get(eid, {})
        entry = {**e, "installed": venv and weights,
                 "venv_installed": venv, "weights_installed": weights,
                 # so the UI's own ETA line tracks reality after run one
                 "eta": measured.get("eta") or e["eta"],
                 "eta_measured": bool(measured.get("runs"))}
        if eid == "acestep":
            entry["weights_gb"] = ACESTEP_WEIGHTS_GB
            entry["weights_on_disk_gb"] = round(weights_bytes_on_disk(eid) / 1e9, 1)
        out.append(entry)
    return out


_CAL_PATH = os.path.join(get_data_dir(), "music", ".eta_calibration.json")


def _calibration() -> dict:
    """Measured seconds-per-second-of-audio, learned from real runs."""
    try:
        with open(_CAL_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def record_calibration(engine: str, duration: float, elapsed: float) -> None:
    """Fold a finished run into the ETA model so the next one is honest.

    A blended average, not a replacement — one unlucky run (thermal throttle,
    a browser hogging RAM) should nudge the estimate, not redefine it.
    """
    meta = ENGINES.get(engine)
    if not meta or duration <= 0 or elapsed <= 0:
        return
    load = meta.get("load_secs", 30)
    per_sec = max((elapsed - load) / float(duration), 0.1)
    cal = _calibration()
    prev = cal.get(engine, {}).get("eta")
    cal[engine] = {
        "eta": round(per_sec if prev is None else prev * 0.6 + per_sec * 0.4, 2),
        "runs": cal.get(engine, {}).get("runs", 0) + 1,
        "last_elapsed": round(elapsed, 1),
        "last_duration": duration,
        "updated": time.time(),
    }
    try:
        os.makedirs(os.path.dirname(_CAL_PATH), exist_ok=True)
        with open(_CAL_PATH, "w", encoding="utf-8") as f:
            json.dump(cal, f, indent=2)
    except Exception as e:
        log.debug(f"[Music] could not persist ETA calibration: {e}")


def estimate_seconds(engine: str, duration: float) -> int:
    """Wall-clock estimate, including the part that is not diffusion.

    `eta` alone was wildly optimistic because it only covered sampling. Loading
    a 6GB fp16 DiT + VAE + text encoder off disk and onto a 4GB card costs
    minutes on this machine every single run, and that is what the old 30s
    constant was trying (and failing) to represent.
    """
    meta = ENGINES.get(engine) or ENGINES[DEFAULT_ENGINE]
    per_sec = _calibration().get(engine, {}).get("eta") or meta["eta"]
    return int(meta.get("load_secs", 30) + float(duration) * float(per_sec))


# ─────────────────────────────────────────────────────────────────────────────
# Jobs
# ─────────────────────────────────────────────────────────────────────────────

class MusicJob:
    def __init__(self, engine: str, params: dict):
        self.id = uuid.uuid4().hex[:10]
        self.engine = engine
        self.params = params
        self.state = "queued"          # queued|running|done|error|cancelled
        self.pct = 0.0
        self.label = "queued"
        self.path = ""
        self.error = ""
        self.created = time.time()
        self.finished = 0.0
        self.eta = estimate_seconds(engine, params.get("duration") or 0)
        self._proc = None

    @property
    def filename(self) -> str:
        return os.path.basename(self.path) if self.path else ""

    def public(self) -> dict:
        return {
            "id": self.id,
            "engine": self.engine,
            "engine_label": ENGINES.get(self.engine, {}).get("label", self.engine),
            "state": self.state,
            "pct": round(self.pct, 1),
            "label": self.label,
            "title": self.params.get("title") or "untitled",
            "prompt": self.params.get("prompt", ""),
            "lyrics": self.params.get("lyrics", ""),
            "duration": self.params.get("duration"),
            "filename": self.filename,
            "url": f"/api/music/file/{self.filename}" if self.filename else "",
            "error": self.error,
            "eta": self.eta,
            "elapsed": round((self.finished or time.time()) - self.created, 1),
            "created": self.created,
        }


class MusicEngineManager:
    """Owns the job table and the subprocess lifecycle."""

    def __init__(self):
        self.jobs: dict[str, MusicJob] = {}
        self._listeners: list = []

    # ── progress fan-out ────────────────────────────────────────────────
    def subscribe(self, cb):
        self._listeners.append(cb)

    def unsubscribe(self, cb):
        if cb in self._listeners:
            self._listeners.remove(cb)

    async def _emit(self, job: MusicJob):
        payload = job.public()
        for cb in list(self._listeners):
            try:
                r = cb(payload)
                if asyncio.iscoroutine(r):
                    await r
            except Exception:
                pass

    # ── generation ──────────────────────────────────────────────────────
    async def generate(self, engine: str, params: dict, on_progress=None) -> MusicJob:
        """Run one generation to completion. Returns the finished job."""
        engine = engine if engine in ENGINES else DEFAULT_ENGINE
        job = MusicJob(engine, params)
        self.jobs[job.id] = job

        if not engine_installed(engine):
            job.state = "error"
            job.error = _not_installed_error(engine)
            await self._emit(job)
            return job

        await self._run(job, on_progress)
        return job

    def start(self, engine: str, params: dict) -> MusicJob:
        """Fire-and-forget variant used by the Music Lab (returns immediately)."""
        engine = engine if engine in ENGINES else DEFAULT_ENGINE
        job = MusicJob(engine, params)
        self.jobs[job.id] = job

        if not engine_installed(engine):
            job.state = "error"
            job.error = _not_installed_error(engine)
            return job

        asyncio.create_task(self._run(job, None))
        return job

    async def _run(self, job: MusicJob, on_progress=None):
        p = job.params
        engine = job.engine

        if engine == "sao":
            python = _venv_python(SAO_VENV)
            worker = SAO_WORKER
            cwd = get_base_dir()
        else:
            python = _venv_python(ACESTEP_VENV)
            worker = ACESTEP_WORKER
            cwd = ACESTEP_DIR

        out_name = f"{p.get('slug') or job.id}_{job.id}.wav"
        out_path = os.path.join(output_dir(), out_name)

        argv = [
            python, worker,
            "--prompt", str(p.get("prompt", "")),
            "--output", out_path,
            "--duration", str(p.get("duration") or ENGINES[engine]["default_secs"]),
            "--steps", str(p.get("steps") or ENGINES[engine]["default_steps"]),
            "--cfg", str(p.get("cfg") or ENGINES[engine]["default_cfg"]),
            "--seed", str(p.get("seed") if p.get("seed") not in (None, "") else -1),
        ]
        if engine == "acestep":
            argv += [
                "--lyrics", str(p.get("lyrics") or "[Instrumental]"),
                "--shift", str(p.get("shift") or 3.0),
                "--audio-format", str(p.get("audio_format") or "wav"),
            ]
            if p.get("bpm"):
                argv += ["--bpm", str(p["bpm"])]
            if p.get("checkpoint"):
                argv += ["--checkpoint", str(p["checkpoint"])]
            if p.get("no_offload"):
                argv += ["--no-offload"]
            if p.get("no_quant"):
                argv += ["--no-quant"]
        else:
            if p.get("negative_prompt"):
                argv += ["--negative-prompt", str(p["negative_prompt"])]
            if p.get("sampler"):
                argv += ["--sampler", str(p["sampler"])]

        env = dict(os.environ)
        env["HF_HOME"] = HF_CACHE
        env["TMP"] = env["TEMP"] = os.path.join(MUSIC_ROOT, "tmp")
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        os.makedirs(env["TMP"], exist_ok=True)

        job.state = "running"
        job.pct = 1.0
        job.label = f"starting {ENGINES[engine]['label']}"
        await self._emit(job)

        async def push(pct: float, label: str):
            job.pct = max(job.pct, min(float(pct), 99.0))
            job.label = label
            await self._emit(job)
            if on_progress:
                try:
                    r = on_progress(job.pct, label)
                    if asyncio.iscoroutine(r):
                        await r
                except Exception:
                    pass

        timeout = 600 if engine == "sao" else 5400
        stderr_buf: list[bytes] = []

        try:
            proc = await asyncio.create_subprocess_exec(
                *argv, cwd=cwd, env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            job._proc = proc

            async def relay():
                while True:
                    line = await proc.stdout.readline()
                    if not line:
                        break
                    text = line.decode("utf-8", errors="replace").strip()
                    if text.startswith("PROG:"):
                        body = text[5:]
                        pct, _, label = body.partition("|")
                        try:
                            await push(float(pct), label or job.label)
                        except ValueError:
                            pass
                    elif text.startswith("DONE:"):
                        job.path = text[5:].strip()
                    elif text.startswith("ERR:"):
                        job.error = text[4:].strip()
                    elif text:
                        log.info(f"[Music/{engine}] {text[:200]}")

            async def drain():
                while True:
                    chunk = await proc.stderr.read(4096)
                    if not chunk:
                        break
                    stderr_buf.append(chunk)

            await asyncio.wait_for(
                asyncio.gather(relay(), drain(), proc.wait()), timeout=timeout)

        except asyncio.TimeoutError:
            try:
                job._proc.kill()
            except Exception:
                pass
            job.state = "error"
            job.error = (
                f"Generation timed out after {timeout // 60} min. On this GPU, "
                f"try a shorter duration or fewer steps."
            )
            job.finished = time.time()
            await self._emit(job)
            return
        except Exception as e:
            job.state = "error"
            job.error = f"Could not start {ENGINES[engine]['label']}: {e}"
            job.finished = time.time()
            await self._emit(job)
            return

        if job.state == "cancelled":
            job.finished = time.time()
            await self._emit(job)
            return

        err_tail = b"".join(stderr_buf).decode("utf-8", errors="replace")[-800:]

        if proc.returncode != 0 or not job.path or not os.path.exists(job.path):
            job.state = "error"
            if not job.error:
                job.error = _friendly_error(err_tail, engine)
            job.finished = time.time()
            log.error(f"[Music/{engine}] failed rc={proc.returncode}: {err_tail[-400:]}")
            await self._emit(job)
            return

        job.state = "done"
        job.pct = 100.0
        job.label = "complete"
        job.finished = time.time()
        record_calibration(engine, float(p.get("duration") or 0),
                           job.finished - job.created)
        log.info(f"[Music/{engine}] ✅ {job.path} in {job.public()['elapsed']}s")
        await self._emit(job)

    async def cancel(self, job_id: str) -> bool:
        job = self.jobs.get(job_id)
        if not job or job.state not in ("queued", "running"):
            return False
        job.state = "cancelled"
        job.label = "cancelled"
        if job._proc:
            try:
                job._proc.kill()
            except Exception:
                pass
        await self._emit(job)
        return True

    # ── library ─────────────────────────────────────────────────────────
    def library(self, limit: int = 60) -> list[dict]:
        """Finished tracks on disk, newest first (survives restarts)."""
        d = output_dir()
        items = []
        try:
            for name in os.listdir(d):
                if not name.lower().endswith((".wav", ".flac", ".mp3")):
                    continue
                full = os.path.join(d, name)
                st = os.stat(full)
                items.append({
                    "filename": name,
                    "url": f"/api/music/file/{name}",
                    "title": name.rsplit("_", 1)[0].replace("-", " ").strip() or name,
                    "size_kb": st.st_size // 1024,
                    "created": st.st_mtime,
                })
        except FileNotFoundError:
            return []
        items.sort(key=lambda x: x["created"], reverse=True)
        return items[:limit]


def _not_installed_error(engine: str) -> str:
    """Distinguish 'no venv' from 'no weights' — they feel identical otherwise."""
    label = ENGINES[engine]["label"]
    if not venv_present(engine):
        return (f"{label} is not installed yet. Open the Music Lab and press "
                f"INSTALL on that model (one-time download).")
    have = weights_bytes_on_disk(engine) / 1e9
    return (f"{label}'s Python environment is ready but its weights are not on "
            f"disk yet ({have:.1f} of {ACESTEP_WEIGHTS_GB} GB). Press INSTALL in "
            f"the Music Lab — the download resumes where it left off. Generation "
            f"stays blocked until it finishes so it can't stall mid-render.")


def _friendly_error(stderr_tail: str, engine: str) -> str:
    """Turn the usual wall of traceback into something actionable."""
    t = stderr_tail.lower()
    if "out of memory" in t or "cuda oom" in t or "alloc" in t and "cuda" in t:
        return ("Ran out of memory. This machine has 4GB VRAM and 8GB RAM — try a "
                "shorter duration, fewer steps, or close other apps.")
    if "401" in t or "gated" in t or "restricted" in t or "authorization" in t:
        return ("The model weights are gated on Hugging Face. Accept the license on "
                "the model page and set HF_TOKEN, then retry.")
    if "no module named" in t:
        mod = stderr_tail.split("No module named")[-1].strip()[:60]
        return f"The engine venv is missing a dependency ({mod}). Re-run INSTALL for this model."
    if "connection" in t or "timed out" in t or "resolve" in t:
        return "Could not reach Hugging Face to download the weights. Check your connection."
    if "no space left" in t or "errno 28" in t:
        return "Out of disk space while downloading weights. Free space on D: and retry."
    return (stderr_tail.strip().splitlines() or ["Generation failed."])[-1][:300]


# ─────────────────────────────────────────────────────────────────────────────
# One-time installers (user-triggered from the Music Lab — these download GBs)
# ─────────────────────────────────────────────────────────────────────────────

def _uv() -> str | None:
    return shutil.which("uv")


async def install_engine(engine: str, on_log=None) -> bool:
    """Create the engine's venv and pull its dependencies. Streams log lines."""

    async def emit(line: str):
        log.info(f"[Music/install:{engine}] {line}")
        if on_log:
            try:
                r = on_log(line)
                if asyncio.iscoroutine(r):
                    await r
            except Exception:
                pass

    uv = _uv()
    if not uv:
        await emit("ERROR: `uv` is not on PATH — install it from https://astral.sh/uv")
        return False

    os.makedirs(MUSIC_ROOT, exist_ok=True)
    env = dict(os.environ)
    env["HF_HOME"] = HF_CACHE
    env["UV_CACHE_DIR"] = os.path.join(MUSIC_ROOT, "uv-cache")
    env["TMP"] = env["TEMP"] = os.path.join(MUSIC_ROOT, "tmp")
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    os.makedirs(env["TMP"], exist_ok=True)

    if engine == "sao":
        steps = [
            ([uv, "venv", SAO_VENV, "--python", "3.11"], MUSIC_ROOT,
             "creating venv"),
            ([uv, "pip", "install", "--python", _venv_python(SAO_VENV),
              "torch", "torchaudio", "--index-url",
              "https://download.pytorch.org/whl/cpu"], MUSIC_ROOT,
             "installing torch (CPU build, ~200MB)"),
            ([uv, "pip", "install", "--python", _venv_python(SAO_VENV),
              "stable-audio-tools", "einops"], MUSIC_ROOT,
             "installing stable-audio-tools"),
        ]
    elif engine == "acestep":
        steps = []
        if not os.path.isdir(ACESTEP_DIR):
            steps.append(([shutil.which("git") or "git", "clone", "--depth", "1",
                           "https://github.com/ace-step/ACE-Step-1.5.git", ACESTEP_DIR],
                          MUSIC_ROOT, "cloning ACE-Step 1.5"))
        if not venv_present("acestep"):
            steps.append(([uv, "sync"], ACESTEP_DIR,
                          "installing ACE-Step deps (large — torch + CUDA, several GB)"))
        # The weights are the actual install. Doing this here rather than
        # letting initialize_service do it lazily is the whole point: a 10GB
        # download inside a generation call is invisible to the progress bar.
        if not weights_present("acestep"):
            steps.append(([_venv_python(ACESTEP_VENV), ACESTEP_DOWNLOADER,
                           "--checkpoints", ACESTEP_CKPT], ACESTEP_DIR,
                          f"downloading model weights (~{ACESTEP_WEIGHTS_GB} GB, resumable)"))
    else:
        await emit(f"ERROR: unknown engine '{engine}'")
        return False

    for argv, cwd, label in steps:
        await emit(f"» {label}")
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv, cwd=cwd, env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            while True:
                line = await proc.stdout.readline()
                if not line:
                    break
                text = line.decode("utf-8", errors="replace").rstrip()
                if not text:
                    continue
                # The weights downloader speaks the worker protocol; unwrap it
                # so the install log reads as prose instead of PROG: lines.
                if text.startswith("PROG:"):
                    pct, _, body = text[5:].partition("|")
                    text = f"   {float(pct):5.1f}%  {body}"
                elif text.startswith("ERR:"):
                    text = f"ERROR: {text[4:]}"
                elif text.startswith("DONE:"):
                    continue
                await emit(text[:200])
            await proc.wait()
            if proc.returncode != 0:
                await emit(f"ERROR: step failed ({label}) rc={proc.returncode}")
                return False
        except Exception as e:
            await emit(f"ERROR: {label} — {e}")
            return False

    await emit(f"✅ {ENGINES[engine]['label']} installed and ready.")
    return True


music_engine = MusicEngineManager()
