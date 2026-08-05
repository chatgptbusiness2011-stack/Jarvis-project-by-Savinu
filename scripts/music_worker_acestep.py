"""
ACE-Step 1.5 worker — runs inside D:\\jarvis-audio\\ACE-Step-1.5\\.venv, NOT the
main JARVIS venv. Must be launched with that repo as cwd.

2B turbo DiT, INT8 weights + CPU offload so it fits the MX230's 4GB. This is
the engine that actually sings: pass real lyrics, or "[Instrumental]".

Be patient with it. ACE-Step quotes <10s per song on an RTX 3090; this GPU has
no tensor cores and a 64-bit bus, so minutes is the honest expectation.

Usage:
    <acestep venv python> scripts/music_worker_acestep.py \
        --prompt "dream pop, female vocal, 90 BPM" --lyrics "[Verse]..." \
        --output out.wav --duration 60

Protocol on stdout: PROG:<pct>|<label> · DONE:<path> · ERR:<msg>
"""

import os
import sys

os.environ.setdefault("HF_HOME", r"D:\hf-cache")
os.environ.setdefault("TMP", r"D:\jarvis-audio\tmp")
os.environ.setdefault("TEMP", r"D:\jarvis-audio\tmp")
# Keeps allocator fragmentation down on a 4GB card.
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")

import argparse
import dataclasses
import glob
import inspect
import shutil
import threading
import time

ACESTEP_DIR = os.environ.get("ACESTEP_DIR", r"D:\jarvis-audio\ACE-Step-1.5")


def prog(pct: float, label: str) -> None:
    print(f"PROG:{pct:.1f}|{label}", flush=True)


def fail(msg: str) -> int:
    print(f"ERR:{msg}", flush=True)
    return 1


def _accepts(fn, kwargs: dict) -> dict:
    """Only pass kwargs this build of ACE-Step actually declares.

    The memory knobs (offload / quantization) have moved between releases, so
    we probe rather than assume and let the unsupported ones fall away.
    """
    try:
        if dataclasses.is_dataclass(fn):
            allowed = {f.name for f in dataclasses.fields(fn)}
        else:
            sig = inspect.signature(fn)
            if any(p.kind == p.VAR_KEYWORD for p in sig.parameters.values()):
                return kwargs
            allowed = set(sig.parameters)
    except (TypeError, ValueError):
        return kwargs
    return {k: v for k, v in kwargs.items() if k in allowed}


MAIN_COMPONENTS = ("acestep-v15-turbo", "acestep-5Hz-lm-1.7B",
                   "Qwen3-Embedding-0.6B", "vae")
WEIGHT_FILES = ("model.safetensors", "model.safetensors.index.json",
                "pytorch_model.bin", "pytorch_model.bin.index.json",
                "diffusion_pytorch_model.safetensors",
                "diffusion_pytorch_model.safetensors.index.json",
                "diffusion_pytorch_model.bin",
                "diffusion_pytorch_model.bin.index.json")


def missing_components(checkpoints: str) -> list:
    """Which of the four required checkpoints aren't on disk.

    ACE-Step auto-downloads ~10GB from inside `initialize_service()` when these
    are missing. That call emits nothing, so the HUD used to sit at 8% for the
    entire download while the ETA — which only budgeted seconds — ran out. We
    refuse to start instead, and let the installer own the download.
    """
    return [c for c in MAIN_COMPONENTS
            if not any(os.path.exists(os.path.join(checkpoints, c, w))
                       for w in WEIGHT_FILES)]


def _explain(detail: str) -> str:
    """Turn ACE-Step's internal failure text into something the HUD can act on."""
    low = detail.lower()
    if "nan" in low or "inf" in low:
        return ("the model produced NaN latents — this GPU is pre-Ampere and "
                "overflows in float16. Re-run: the worker now picks bfloat16 "
                "here, so this should not recur. Details: " + detail[:200])
    if "out of memory" in low:
        return "GPU ran out of memory — try a shorter duration or fewer steps"
    return f"generation failed: {detail[:280]}"


class Ticker:
    """Creeps the progress bar while the model is inside one long blocking call
    so the HUD doesn't look frozen for several minutes."""

    def __init__(self, start: float, ceiling: float, seconds: float, label: str):
        self.start, self.ceiling = start, ceiling
        self.seconds, self.label = max(seconds, 1.0), label
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        t0 = time.time()
        while not self._stop.wait(3.0):
            frac = min(1.0, (time.time() - t0) / self.seconds)
            # ease-out: fast at first, then asymptotic — never claims to finish
            eased = 1 - (1 - frac) ** 2
            prog(self.start + (self.ceiling - self.start) * eased,
                 f"{self.label} · {int(time.time() - t0)}s")

    def __enter__(self):
        self._t.start()
        return self

    def __exit__(self, *a):
        self._stop.set()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--lyrics", default="[Instrumental]")
    ap.add_argument("--duration", type=float, default=60.0)
    ap.add_argument("--steps", type=int, default=8)
    ap.add_argument("--cfg", type=float, default=7.0)
    ap.add_argument("--shift", type=float, default=3.0)
    ap.add_argument("--seed", type=int, default=-1)
    ap.add_argument("--bpm", type=int, default=0)
    ap.add_argument("--checkpoint", default="acestep-v15-turbo")
    ap.add_argument("--audio-format", default="wav")
    ap.add_argument("--no-offload", action="store_true")
    ap.add_argument("--no-quant", action="store_true")
    ap.add_argument("--no-bf16-fix", action="store_true",
                    help="don't force bfloat16 on pre-Ampere GPUs (will likely NaN)")
    args = ap.parse_args()

    if ACESTEP_DIR not in sys.path:
        sys.path.insert(0, ACESTEP_DIR)

    # Fail fast and loudly rather than silently starting a 10GB download.
    checkpoints = os.environ.get("ACESTEP_CHECKPOINTS_DIR") or os.path.join(
        ACESTEP_DIR, "checkpoints")
    missing = missing_components(checkpoints)
    if missing:
        return fail(
            "model weights are not downloaded yet (missing: "
            + ", ".join(missing)
            + "). Press INSTALL on ACE-Step in the Music Lab — it pulls ~10GB "
              "once, with a progress bar, and resumes if interrupted."
        )

    prog(3, "loading ACE-Step libraries")
    try:
        import torch
        from acestep import gpu_config
        from acestep.handler import AceStepHandler
        from acestep.inference import GenerationConfig, GenerationParams, generate_music
    except Exception as e:
        return fail(f"ACE-Step import failed — re-run INSTALL for this model ({e})")

    # ── float16 is unusable on this class of GPU ────────────────────────────
    # initialize_service picks bfloat16 when the card supports it and float16
    # otherwise. On pre-Ampere hardware (the MX230 here is sm_61) float16's
    # exponent range is too narrow for the DiT: every latent comes back NaN and
    # generation dies at the decode boundary. bfloat16 has float32's range and
    # is emulated rather than native here — slower, but it actually produces
    # audio. ACE-Step's own hint says to set ACESTEP_DTYPE=float32; that
    # variable is never read anywhere in the codebase, so this is the seam.
    if torch.cuda.is_available() and not args.no_bf16_fix:
        try:
            major = torch.cuda.get_device_capability(0)[0]
        except Exception:
            major = 8
        if major < 8 and not gpu_config.cuda_supports_bfloat16():
            gpu_config.cuda_supports_bfloat16 = lambda *a, **k: True
            prog(4, "pre-Ampere GPU — forcing bfloat16 (float16 overflows here)")

    device = "cuda" if torch.cuda.is_available() else "cpu"
    vram_gb = 0.0
    if device == "cuda":
        try:
            vram_gb = torch.cuda.get_device_properties(0).total_mem / (1024 ** 3)
        except Exception:
            try:
                vram_gb = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
            except Exception:
                vram_gb = 4.0

    # Below ~6GB ACE-Step's own docs say: DiT only, INT8, full CPU offload,
    # and no LM. We follow that rather than fighting it.
    low_vram = device == "cpu" or vram_gb < 6.5
    offload = (not args.no_offload) and low_vram
    quant = None if args.no_quant else ("int8_weight_only" if low_vram else None)

    prog(8, f"init {args.checkpoint} on {device}"
            + (f" · {vram_gb:.1f}GB · INT8 + offload" if low_vram else ""))

    dit = AceStepHandler()
    init_kwargs = _accepts(dit.initialize_service, dict(
        project_root=ACESTEP_DIR,
        config_path=args.checkpoint,
        device=device,
        offload_to_cpu=offload,
        quantization=quant,
        compile_model=False,
    ))
    try:
        # Loading ~6GB of weights off disk, quantising, and paging them onto a
        # 4GB card takes minutes here — tick so it doesn't read as a hang.
        with Ticker(8, 25, 150, "loading model into memory"):
            init_result = dit.initialize_service(**init_kwargs)
    except Exception as e:
        return fail(f"could not initialise the DiT model: {e}")

    # initialize_service reports failure by RETURN VALUE, not by raising. Ignoring
    # it left self.model as None and produced a baffling error much later.
    if isinstance(init_result, tuple) and len(init_result) == 2 and not init_result[1]:
        return fail(str(init_result[0]).removeprefix("ERROR: ") or "model init failed")

    prog(26, "model resident — preparing generation")

    duration = max(10.0, min(float(args.duration), 600.0))
    lyrics = (args.lyrics or "").strip() or "[Instrumental]"

    p_kwargs = _accepts(GenerationParams, dict(
        caption=args.prompt[:512],
        lyrics=lyrics,
        duration=duration,
        inference_steps=int(args.steps),
        guidance_scale=float(args.cfg),
        shift=float(args.shift),
        seed=int(args.seed),
        bpm=int(args.bpm) if args.bpm else None,
    ))
    p_kwargs = {k: v for k, v in p_kwargs.items() if v is not None}

    c_kwargs = _accepts(GenerationConfig, dict(
        batch_size=1,
        audio_format=(args.audio_format or "wav"),
        offload_to_cpu=offload,
        quantization=quant,
    ))
    c_kwargs = {k: v for k, v in c_kwargs.items() if v is not None}

    save_dir = os.path.join(os.path.dirname(os.path.abspath(args.output)), "_acestep")
    os.makedirs(save_dir, exist_ok=True)
    before = set(glob.glob(os.path.join(save_dir, "*")))

    try:
        params = GenerationParams(**p_kwargs)
        gconfig = GenerationConfig(**c_kwargs)
    except Exception as e:
        return fail(f"unsupported generation parameters: {e}")

    is_instrumental = lyrics.lower().startswith("[instrumental")
    label = "composing" if is_instrumental else "composing & singing"

    # ACE-Step drives a real progress callback off measured per-step timing and
    # self-calibrates across runs, so prefer it over guessing from a clock.
    # Its `value` is a 0..1 fraction; map it onto our 28..94 band.
    t_gen = time.time()
    last = [0.0]

    def on_step(value, desc=None, **_kw):
        try:
            frac = min(max(float(value), 0.0), 1.0)
        except (TypeError, ValueError):
            return
        pct = 28 + (94 - 28) * frac
        if pct - last[0] < 0.4:
            return                       # don't spam the websocket
        last[0] = pct
        elapsed = int(time.time() - t_gen)
        eta_txt = ""
        if frac > 0.02:
            eta_txt = f" · ~{int(elapsed / frac - elapsed)}s left"
        prog(pct, f"{desc or label} · {elapsed}s{eta_txt}")

    gen_kwargs = _accepts(generate_music, dict(save_dir=save_dir, progress=on_step))
    # Only fall back to the blind clock if this build can't report progress.
    fallback = None if "progress" in gen_kwargs else Ticker(
        28, 94, 60 + duration * 45, label)
    try:
        if fallback is not None:
            with fallback:
                result = generate_music(dit, None, params, gconfig, **gen_kwargs)
        else:
            result = generate_music(dit, None, params, gconfig, **gen_kwargs)
    except Exception as e:
        msg = str(e)
        if "out of memory" in msg.lower():
            return fail("GPU ran out of memory — try a shorter duration or fewer steps")
        return fail(f"generation failed: {msg}")

    # generate_music swallows pipeline exceptions and returns success=False with
    # the reason attached, so the `except` above never sees them. Read the
    # result before assuming "no file" — otherwise a precise, actionable error
    # (NaN latents, OOM, bad checkpoint) is reported as a missing-file mystery.
    if getattr(result, "success", True) is False:
        detail = (getattr(result, "error", "") or
                  getattr(result, "status_message", "") or "no reason given")
        return fail(_explain(str(detail)))

    prog(95, "writing audio")

    # Prefer the path the pipeline reports; fall back to whatever appeared.
    produced = ""
    try:
        audios = getattr(result, "audios", None) or result.get("audios")
        produced = audios[0]["path"]
    except Exception:
        new = [f for f in glob.glob(os.path.join(save_dir, "*")) if f not in before]
        audio = [f for f in new if f.lower().endswith((".wav", ".flac", ".mp3", ".ogg"))]
        if audio:
            produced = max(audio, key=os.path.getmtime)

    if not produced or not os.path.exists(produced):
        return fail("ACE-Step finished but produced no audio file. "
                    + (str(getattr(result, "status_message", "")) or "")[:200])

    target = args.output
    if not target.lower().endswith(os.path.splitext(produced)[1].lower()):
        target = os.path.splitext(target)[0] + os.path.splitext(produced)[1]
    try:
        shutil.move(produced, target)
    except Exception as e:
        return fail(f"could not move rendered audio: {e}")

    prog(100, "complete")
    print(f"DONE:{os.path.abspath(target)}", flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as exc:
        print(f"ERR:{type(exc).__name__}: {exc}", flush=True)
        raise
