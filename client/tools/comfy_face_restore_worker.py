"""Run CodeFormer restoration on CPU while preserving input image dimensions."""

import argparse
from io import BytesIO
from pathlib import Path
import sys

import cv2
from facexlib.utils.face_restoration_helper import FaceRestoreHelper
import numpy as np
from PIL import Image
import spandrel
import spandrel_extra_arches
import torch


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("weights", type=Path)
    parser.add_argument("fidelity", type=float)
    parser.add_argument("visibility", type=float)
    args = parser.parse_args()
    if not 0 <= args.fidelity <= 1 or not 0 <= args.visibility <= 1:
        parser.error("强度必须在 0 到 1 之间")
    with Image.open(BytesIO(sys.stdin.buffer.read())) as opened:
        original = opened.convert("RGB")
    helper = FaceRestoreHelper(
        upscale_factor=1, face_size=512, crop_ratio=(1, 1), det_model="retinaface_resnet50",
        use_parse=True, device=torch.device("cpu"), model_rootpath=str(args.weights),
    )
    helper.read_image(cv2.cvtColor(np.asarray(original), cv2.COLOR_RGB2BGR))
    helper.get_face_landmarks_5(only_center_face=False, resize=640, eye_dist_threshold=5)
    helper.align_warp_face()
    if not helper.cropped_faces:
        original.save(sys.stdout.buffer, format="PNG")
        return
    spandrel.MAIN_REGISTRY.add(*spandrel_extra_arches.EXTRA_REGISTRY)
    state = torch.load(args.weights / "codeformer.pth", map_location="cpu", weights_only=True)
    net = spandrel.ModelLoader(device="cpu").load_from_state_dict(state).model.float().eval()
    with torch.inference_mode():
        for crop in helper.cropped_faces:
            rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
            tensor = torch.from_numpy(rgb.transpose(2, 0, 1)).float().unsqueeze(0) / 127.5 - 1
            output = net(tensor, weight=args.fidelity, adain=True)[0].squeeze(0)
            repaired = ((output.clamp(-1, 1) + 1) * 127.5).byte().permute(1, 2, 0).numpy()
            helper.add_restored_face(cv2.cvtColor(repaired, cv2.COLOR_RGB2BGR))
    helper.get_inverse_affine(None)
    restored = Image.fromarray(cv2.cvtColor(helper.paste_faces_to_input_image(), cv2.COLOR_BGR2RGB))
    if restored.size != original.size:
        restored = restored.resize(original.size, Image.Resampling.BILINEAR)
    Image.blend(original, restored, args.visibility).save(sys.stdout.buffer, format="PNG")


if __name__ == "__main__":
    main()
