"""
TripoSR runner — executed by the dedicated 3D venv (D:\\jarvis-3d\\venv), NOT
the main JARVIS venv. Turns a single reference image into a textured GLB mesh.

Usage:
    D:\\jarvis-3d\\venv\\Scripts\\python.exe skills/triposr_runner.py \
        --image path/to/ref.png --output path/to/model.glb --quality fast

Quality modes:
    fast     — marching-cubes resolution 128, quickest turnaround
    detailed — marching-cubes resolution 256, sharper geometry (slower)

Everything heavy (model weights, rembg weights, temp) lives on D: because C:
is chronically full on this machine.
"""

import os
import sys

# Cache/temp redirection MUST happen before torch / huggingface / rembg import.
os.environ.setdefault("HF_HOME", r"D:\hf-cache")
os.environ.setdefault("U2NET_HOME", r"D:\jarvis-3d\u2net")
os.environ.setdefault("TMP", r"D:\jarvis-3d\tmp")
os.environ.setdefault("TEMP", r"D:\jarvis-3d\tmp")

TRIPOSR_DIR = os.environ.get("TRIPOSR_DIR", r"D:\jarvis-3d\TripoSR")
sys.path.insert(0, TRIPOSR_DIR)

import argparse
import time


def log(stage: str) -> None:
    """Progress lines the parent skill tails and relays to the HUD."""
    print(f"STAGE:{stage}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True, help="Reference image (any format).")
    ap.add_argument("--output", required=True, help="Output .glb path.")
    ap.add_argument("--quality", default="fast", choices=["fast", "detailed"])
    ap.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"])
    args = ap.parse_args()

    t0 = time.time()
    log("importing libraries")
    import numpy as np
    import rembg
    import torch
    import trimesh
    from PIL import Image

    from tsr.system import TSR
    from tsr.utils import remove_background, resize_foreground

    mc_resolution = 128 if args.quality == "fast" else 256

    if args.device == "auto":
        device = "cuda:0" if torch.cuda.is_available() else "cpu"
    else:
        device = "cuda:0" if args.device == "cuda" else "cpu"

    log(f"loading TripoSR model (device={device})")
    model = TSR.from_pretrained(
        "stabilityai/TripoSR",
        config_name="config.yaml",
        weight_name="model.ckpt",
    )
    # Small chunks keep peak VRAM under the MX230's 4 GB.
    model.renderer.set_chunk_size(8192 if device.startswith("cuda") else 0)
    model.to(device)

    log("removing background from reference image")
    image = Image.open(args.image)
    image = remove_background(image.convert("RGBA"), rembg.new_session())
    image = resize_foreground(image, 0.85)
    # composite onto neutral grey, as TripoSR expects
    arr = np.array(image).astype("float32") / 255.0
    arr = arr[:, :, :3] * arr[:, :, 3:4] + (1 - arr[:, :, 3:4]) * 0.5
    image = Image.fromarray((arr * 255.0).astype("uint8"))

    def run_forward(dev: str):
        with torch.no_grad():
            return model([image], device=dev)

    log("reconstructing 3D shape")
    try:
        scene_codes = run_forward(device)
    except torch.cuda.OutOfMemoryError:
        log("GPU out of memory — retrying on CPU")
        device = "cpu"
        torch.cuda.empty_cache()
        model.to(device)
        model.renderer.set_chunk_size(0)
        scene_codes = run_forward(device)

    log(f"extracting mesh (marching cubes @ {mc_resolution})")
    meshes = model.extract_mesh(
        scene_codes, has_vertex_color=True, resolution=mc_resolution
    )
    mesh: trimesh.Trimesh = meshes[0]

    # PyMCubes winding differs from torchmcubes — make normals consistent
    # and outward so the mesh doesn't render inside-out.
    mesh.fix_normals()

    # TripoSR meshes are Z-up; glTF (and the HUD viewer) are Y-up.
    mesh.apply_transform(
        trimesh.transformations.rotation_matrix(-3.141592653589793 / 2, [1, 0, 0])
    )

    log("exporting GLB")
    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    mesh.export(args.output)

    print(f"DONE:{args.output}:{len(mesh.faces)}:{time.time() - t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # surfaced to the skill via stderr + exit code
        print(f"ERROR:{type(e).__name__}: {e}", file=sys.stderr, flush=True)
        sys.exit(1)
