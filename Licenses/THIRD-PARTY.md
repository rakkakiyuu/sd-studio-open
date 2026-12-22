# Third-party materials

This inventory separates files supplied with the Windows installer from downloads
made later. SD Studio's GPL-3.0-only license covers its own code. Check each
upstream grant for redistribution, commercial use and attribution restrictions.

## Supplied binaries

- Setup and the extraction core carry unmodified x64 7-Zip 26.02 executables
  (7z.exe, 7z.dll). See 7-Zip-License.txt, LGPL-2.1.txt and 7-Zip-Source.txt.
  The DLL includes BSD components and code subject to the unRAR restriction.
  Do not use it to develop a RAR-compatible archiver. The project invokes
  7-Zip as a separate process. The upstream binaries are excluded from project signing.
- The Android app uses the platform SDK without third-party runtime libraries.
  The desktop client ships source scripts, static pages, icons and tag data.
  The build tools, JDK, Windows system libraries and Android SDK are build or
  platform requirements. No model weights or Python interpreter are in the core.

## Downloads at installation or use

- [ComfyUI](https://github.com/Comfy-Org/ComfyUI) and its portable Python,
  CUDA and other runtime dependencies have separate licenses. The portable archive
  is verified by size and SHA-256. See ComfyUI-LICENSE, python_embeded-LICENSE.txt
  and the VC notices for background. These notices do not authorize rebundling.
- pip resolves ultralytics, facexlib, spandrel-extra-arches, scikit-image,
  onnxruntime and opencv-python-headless and their dependencies at install time.
  Versions may vary. Review the licenses for the resolved versions before any
  redistribution, particularly [Ultralytics](https://www.ultralytics.com/license).
- Optional weights use the [model catalog](https://github.com/rakkakiyuu/sd-studio-open/blob/main/installer/model-catalog.json).
  The catalog IDs below identify the primary download source. A repository license
  label alone does not establish the rights for every weight or output.

| Catalog IDs | Upstream and review notes |
| --- | --- |
| ill, noob | [Illustrious](https://huggingface.co/OnomaAIResearch/Illustrious-xl-early-release-v0), [NoobAI](https://huggingface.co/Laxhar/noobai-XL-1.1). See their model cards and Fair AI Public License terms. |
| pony-v6-xl | [Pony](https://huggingface.co/AstraliteHeart/pony-diffusion-v6). Review OpenRAIL and the model-specific terms. |
| animabase, animatrobo, anima-encoder, anima-vae | [CircleStone](https://huggingface.co/circlestone-labs/Anima). See anima-model-license.txt for non-commercial and non-production terms. |
| anima-depth, anima-pose, anima-lineart | [Anima LLLite](https://huggingface.co/Comfy-Org/Anima-LLLite). Check adapter and base terms separately. |
| moss-image-sft, moss-image-encoder, moss-image-vae | [MOSS-Image](https://huggingface.co/Comfy-Org/MOSS-Image). Repository labeled Apache-2.0. Check individual encoders and conversions. |
| aux-6, aux-7, aux-8 | [xinsir](https://huggingface.co/xinsir). SDXL ControlNet repositories labeled Apache-2.0. |
| aux-9, bundled-mteed | [MistoLine](https://huggingface.co/TheMistoAI/MistoLine). Check OpenRAIL++ and original detector terms. |
| aux-10, aux-11 | [UltraSharp](https://huggingface.co/lokCX/4x-Ultrasharp), [upscaler collection](https://huggingface.co/uwg/upscaler). Weight redistribution rights unresolved. |
| aux-12, aux-13, bundled-netg | [Annotators](https://huggingface.co/lllyasviel/Annotators), [Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN/releases/tag/v0.2.2.4). Check original weights separately from repository code. |
| aux-16 | The [conversion](https://huggingface.co/Kijai/DepthAnythingV2-safetensors) says CC BY 4.0 but the [original Large model](https://huggingface.co/depth-anything/Depth-Anything-V2-Large) says CC BY-NC 4.0. Treat as non-commercial pending clarification. |
| aux-18, aux-21 | [DWPose](https://huggingface.co/yzd-v/DWPose). Check pose and YOLOX components individually. |
| bundled-face_yolov8n, bundled-hand_yolov8n | [ADetailer detectors](https://huggingface.co/Bingsu/adetailer). Verify underlying Ultralytics terms before redistribution. |
| bundled-codeformer, bundled-detection_resnet50_final, bundled-parsing_parsenet | [Mirror](https://huggingface.co/fudan-generative-ai/hallo2). CodeFormer uses the non-commercial S-Lab License. See codeformer-model-license.txt and review each face model separately. |

The historical identifier prefix "bundled-" does not mean that weights are
included. Online marketplace resources have their own publisher terms.
The project does not grant blanket commercial or redistribution rights over them.
