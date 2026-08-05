"""
ACE-Step weights downloader — runs inside D:\\jarvis-audio\\ACE-Step-1.5\\.venv.

Why this exists as its own step: ACE-Step downloads its ~10GB of checkpoints
lazily, from inside `initialize_service()`. That call is one long blocking
operation with no progress output, so the first generation looked like it was
frozen at 8% for as long as the download took. Pulling the download forward
into an explicit, resumable, progress-reporting step means a generation only
ever starts once the weights are already on disk.

`snapshot_download` resumes, so re-running after an interrupted download is
cheap — it only fetches what is missing.

Protocol on stdout: PROG:<pct>|<label> · DONE:<checkpoints dir> · ERR:<msg>
"""

import os
import sys

os.environ.setdefault("HF_HOME", r"D:\hf-cache")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")

import argparse
import threading
import time

# Component -> bytes, from the ACE-Step/Ace-Step1.5 repo manifest. Used only to
# turn "bytes on disk" into an honest percentage while the download runs.
COMPONENT_BYTES = {
    "acestep-v15-turbo": 4_791_800_000,
    "acestep-5Hz-lm-1.7B": 3_753_000_000,
    "Qwen3-Embedding-0.6B": 1_207_000_000,
    "vae": 337_500_000,
}
TOTAL_BYTES = sum(COMPONENT_BYTES.values())


def prog(pct: float, label: str) -> None:
    print(f"PROG:{pct:.1f}|{label}", flush=True)


def fail(msg: str) -> int:
    print(f"ERR:{msg}", flush=True)
    return 1


def dir_bytes(path: str) -> int:
    """Bytes of real payload under `path`, ignoring hub bookkeeping.

    huggingface_hub streams into `.cache/huggingface/download/*.incomplete`
    before moving files into place, so those are counted too — otherwise the
    bar would sit at 0% for the whole of a 4.8GB file.
    """
    total = 0
    for root, dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


class SizePoller:
    """Turns 'bytes on disk' into a progress line every few seconds."""

    def __init__(self, target: str, start: float, ceiling: float):
        self.target, self.start, self.ceiling = target, start, ceiling
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        t0 = time.time()
        base = dir_bytes(self.target)
        while not self._stop.wait(4.0):
            have = dir_bytes(self.target)
            frac = min(1.0, have / TOTAL_BYTES)
            elapsed = max(time.time() - t0, 1.0)
            rate = (have - base) / elapsed          # bytes/sec, this session only
            line = (f"downloading weights · {have / 1e9:.1f}/"
                    f"{TOTAL_BYTES / 1e9:.1f} GB")
            # Until a few MB have actually moved, any rate is noise and would
            # project a nonsense ETA — say nothing rather than something wrong.
            if rate > 50_000 and have - base > 5e6:
                mins = int(max(TOTAL_BYTES - have, 0) / rate / 60)
                line += f" · {rate / 1e6:.1f} MB/s · ~{mins} min left"
            else:
                line += " · connecting"
            prog(self.start + (self.ceiling - self.start) * frac, line)

    def __enter__(self):
        self._t.start()
        return self

    def __exit__(self, *a):
        self._stop.set()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--checkpoints", required=True,
                    help="ACE-Step checkpoints dir (usually <repo>/checkpoints)")
    ap.add_argument("--repo", default="ACE-Step/Ace-Step1.5")
    args = ap.parse_args()

    os.makedirs(args.checkpoints, exist_ok=True)

    try:
        from huggingface_hub import snapshot_download
    except Exception as e:
        return fail(f"huggingface_hub missing from the ACE-Step venv ({e}) — re-run INSTALL")

    have = dir_bytes(args.checkpoints)
    prog(2, f"checking weights ({have / 1e9:.1f} GB already on disk)")

    try:
        with SizePoller(args.checkpoints, 2, 98):
            snapshot_download(
                repo_id=args.repo,
                local_dir=args.checkpoints,
                max_workers=4,
                token=os.environ.get("HF_TOKEN") or None,
            )
    except Exception as e:
        msg = str(e)
        low = msg.lower()
        if "no space" in low or "errno 28" in low:
            return fail("Out of disk space — ACE-Step needs ~10GB free on D:")
        if "connection" in low or "timed out" in low or "resolve" in low:
            return fail("Lost connection to Hugging Face. Press INSTALL again — "
                        "the download resumes where it stopped.")
        return fail(f"weights download failed: {msg[:300]}")

    prog(99, "verifying")
    missing = [c for c in COMPONENT_BYTES
               if not os.path.isdir(os.path.join(args.checkpoints, c))]
    if missing:
        return fail(f"download finished but these components are missing: {', '.join(missing)}")

    prog(100, f"weights ready ({dir_bytes(args.checkpoints) / 1e9:.1f} GB)")
    print(f"DONE:{os.path.abspath(args.checkpoints)}", flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as exc:
        print(f"ERR:{type(exc).__name__}: {exc}", flush=True)
        raise
