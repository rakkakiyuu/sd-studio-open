"""Extract the pose image and OpenPose coordinates in an isolated CPU preprocessing environment."""

import argparse
import base64
from contextlib import redirect_stdout
from io import BytesIO
import json
import os
from pathlib import Path
import sys

from PIL import Image


def edge_map(image: Image.Image, weights: Path, resolution: int, mode: str) -> Image.Image:
    import torch

    state = torch.load(weights, map_location="cpu", weights_only=True)
    if mode == "lineart_anime":
        from functools import partial

        from custom_controlnet_aux.lineart_anime import LineartAnimeDetector, UnetGenerator

        norm = partial(torch.nn.InstanceNorm2d, affine=False, track_running_stats=False)
        net = UnetGenerator(3, 1, 8, 64, norm_layer=norm, use_dropout=False)
        net.load_state_dict({key.removeprefix("module."): value for key, value in state.items()})
        return LineartAnimeDetector(net.eval())(image, detect_resolution=resolution)

    import numpy as np
    from skimage.morphology import remove_small_objects

    from custom_controlnet_aux.lineart_standard import LineartStandardDetector
    from custom_controlnet_aux.teed import TED, TEDDetector

    net = TED()
    net.load_state_dict(state)
    edges = TEDDetector(net.eval())(image, detect_resolution=resolution, output_type="np")
    line = LineartStandardDetector()(image, detect_resolution=resolution, output_type="np")
    thin = remove_small_objects(line[..., 0] == 1, min_size=36, connectivity=1)
    merged = edges.astype(np.float32) / 255
    merged[thin] += (1 - merged[thin]) / 255
    return Image.fromarray(np.rint(merged * 255).astype(np.uint8))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("models", type=Path)
    parser.add_argument("resolution", type=int)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--depth", action="store_true")
    modes.add_argument("--edge", choices=("lineart_anime", "softedge_anyline"))
    args = parser.parse_args()
    os.environ["AUX_ORT_PROVIDERS"] = "CPUExecutionProvider"
    os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
    # Portable ComfyUI matplotlib may lack pyparsing while dwpose/util.py only uses colors.hsv_to_rgb.
    try:
        import matplotlib.colors  # noqa: F401
        import matplotlib.pyplot  # noqa: F401
    except Exception:
        import colorsys
        import types
        import numpy as np

        mpl = types.ModuleType("matplotlib")
        mpl.__path__ = []
        mpl_colors = types.ModuleType("matplotlib.colors")
        mpl_colors.hsv_to_rgb = lambda hsv: np.array(colorsys.hsv_to_rgb(float(hsv[0]), float(hsv[1]), float(hsv[2])), dtype=np.float64)
        mpl_pyplot = types.ModuleType("matplotlib.pyplot")
        mpl.colors = mpl_colors
        mpl.pyplot = mpl_pyplot
        sys.modules["matplotlib"] = mpl
        sys.modules["matplotlib.colors"] = mpl_colors
        sys.modules["matplotlib.pyplot"] = mpl_pyplot
    sys.path.insert(0, str(args.source))
    with redirect_stdout(sys.stderr):
        with Image.open(BytesIO(sys.stdin.buffer.read())) as image:
            if args.depth:
                from custom_controlnet_aux.depth_anything_v2 import (
                    DepthAnythingV2, DepthAnythingV2Detector, model_configs,
                )
                from safetensors.torch import load_file
                variant = "depth_anything_v2_vitl.pth"
                net = DepthAnythingV2(**model_configs[variant])
                net.load_state_dict(load_file(str(args.models), device="cpu"), assign=True)
                detector = DepthAnythingV2Detector(net.float().eval(), variant)
                control = detector(image.convert("RGB"), detect_resolution=args.resolution, output_type="pil")
                poses = None
            elif args.edge:
                control = edge_map(image.convert("RGB"), args.models, args.resolution, args.edge)
                poses = None
            else:
                from custom_controlnet_aux.dwpose import DwposeDetector, Wholebody

                detector = DwposeDetector(Wholebody(
                    str(args.models / "yolox_l.onnx"), str(args.models / "dw-ll_ucoco_384.onnx"),
                    torchscript_device="cpu",
                ))
                control, poses = detector(
                    image.convert("RGB"), detect_resolution=args.resolution,
                    include_body=True, include_hand=True, include_face=True, image_and_json=True,
                )
        output = BytesIO()
        control.save(output, format="PNG")
    print(json.dumps({"images": [base64.b64encode(output.getvalue()).decode("ascii")],
                      "poses": [poses] if poses else []}))


if __name__ == "__main__":
    main()
