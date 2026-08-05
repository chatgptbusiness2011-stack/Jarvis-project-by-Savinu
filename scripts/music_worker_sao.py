"""
Stable Audio Open Small worker — runs inside D:\\jarvis-audio\\sao-venv, NOT the
main JARVIS venv.

341M-param latent diffusion, CPU-friendly, up to 11s of 44.1kHz stereo. Great
for loops, stingers, SFX and background beds. It cannot sing — anything with
lyrics belongs to the ACE-Step worker.

Usage:
    D:\\jarvis-audio\\sao-venv\\Scripts\\python.exe scripts/music_worker_sao.py \
        --prompt "128 BPM tech house drum loop" --output out.wav --duration 11

Protocol on stdout: PROG:<pct>|<label> · DONE:<path> · ERR:<msg>
"""

import os
import sys

# Cache redirection MUST happen before torch / huggingface import — C: is full.
os.environ.setdefault("HF_HOME", r"D:\hf-cache")
os.environ.setdefault("TMP", r"D:\jarvis-audio\tmp")
os.environ.setdefault("TEMP", r"D:\jarvis-audio\tmp")

import argparse
import inspect

MODEL_ID = os.environ.get("SAO_MODEL_ID", "stabilityai/stable-audio-open-small")


def prog(pct: float, label: str) -> None:
    print(f"PROG:{pct:.1f}|{label}", flush=True)


def fail(msg: str) -> int:
    print(f"ERR:{msg}", flush=True)
    return 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--duration", type=float, default=11.0)
    ap.add_argument("--steps", type=int, default=8)
    ap.add_argument("--cfg", type=float, default=7.0)
    ap.add_argument("--seed", type=int, default=-1)
    ap.add_argument("--negative-prompt", default="")
    ap.add_argument("--sampler", default="pingpong")
    args = ap.parse_args()

    prog(4, "loading libraries")
    import torch
    import torchaudio
    from einops import rearrange
    from stable_audio_tools import get_pretrained_model
    from stable_audio_tools.inference.generation import generate_diffusion_cond

    device = "cuda" if torch.cuda.is_available() else "cpu"
    # The MX230 is slower than this laptop's CPU for a 341M model once you
    # account for PCIe transfers, and CPU keeps the 4GB free for ACE-Step.
    if os.environ.get("SAO_FORCE_CPU", "1") == "1":
        device = "cpu"
    torch.set_num_threads(max(1, (os.cpu_count() or 4)))

    prog(10, f"loading model on {device} (first run downloads ~1.5GB)")
    try:
        model, model_config = get_pretrained_model(MODEL_ID)
    except Exception as e:
        return fail(f"could not load {MODEL_ID}: {e}")

    sample_rate = model_config["sample_rate"]
    sample_size = model_config["sample_size"]
    max_secs = round(sample_size / sample_rate, 2)
    duration = max(1.0, min(float(args.duration), max_secs))

    model = model.to(device).eval()
    prog(34, f"model ready · {max_secs}s window @ {sample_rate}Hz")

    # Conditioning keys vary between checkpoints — only send what this one wants.
    wanted = set()
    try:
        for c in model_config["model"]["conditioning"]["configs"]:
            wanted.add(c["id"])
    except Exception:
        wanted = {"prompt", "seconds_total"}

    def build(text: str) -> list:
        cond = {"prompt": text}
        if "seconds_start" in wanted:
            cond["seconds_start"] = 0
        if "seconds_total" in wanted:
            cond["seconds_total"] = duration
        return [cond]

    gen_kwargs = dict(
        steps=int(args.steps),
        conditioning=build(args.prompt),
        sample_size=sample_size,
        device=device,
    )

    # Not every stable-audio-tools release exposes the same knobs.
    supported = set(inspect.signature(generate_diffusion_cond).parameters)
    if "sampler_type" in supported:
        gen_kwargs["sampler_type"] = args.sampler or "pingpong"
    if "cfg_scale" in supported:
        gen_kwargs["cfg_scale"] = float(args.cfg)
    if args.seed is not None and int(args.seed) >= 0 and "seed" in supported:
        gen_kwargs["seed"] = int(args.seed)
    if args.negative_prompt and "negative_conditioning" in supported:
        gen_kwargs["negative_conditioning"] = build(args.negative_prompt)

    # Stream denoising progress when the installed version supports a callback.
    if "callback" in supported:
        total = max(1, int(args.steps))
        state = {"i": 0}

        def _cb(info=None, *a, **kw):
            state["i"] += 1
            prog(38 + 52.0 * min(1.0, state["i"] / total),
                 f"denoising · step {min(state['i'], total)}/{total}")

        gen_kwargs["callback"] = _cb
    else:
        prog(40, f"denoising · {args.steps} steps")

    try:
        output = generate_diffusion_cond(model, **gen_kwargs)
    except Exception as e:
        return fail(f"generation failed: {e}")

    prog(92, "rendering waveform")
    output = rearrange(output, "b d n -> d (b n)")

    # Trim the fixed-size window down to the requested length.
    want = int(duration * sample_rate)
    if output.shape[-1] > want:
        output = output[..., :want]

    peak = output.abs().max()
    if float(peak) <= 0:
        return fail("model returned silence — try a more descriptive prompt")
    output = (output.to(torch.float32) / peak).clamp(-1, 1).mul(32767).to(torch.int16).cpu()

    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    try:
        torchaudio.save(args.output, output, sample_rate)
    except Exception as e:
        return fail(f"could not write {args.output}: {e}")

    prog(100, "complete")
    print(f"DONE:{os.path.abspath(args.output)}", flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as exc:  # never let a raw traceback be the only output
        print(f"ERR:{type(exc).__name__}: {exc}", flush=True)
        raise
