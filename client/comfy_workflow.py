"""Builds ComfyUI API workflows controlled by the image studio itself."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath
import re

from negative_prompts import generation_conditioning


ANIMA_TURBO = "anima-turbo-v1.2b.safetensors"
_ANIMA_TURBO_RE = re.compile(r"(?:^|[^a-z])(?:turbo|distill(?:ed|ation)?)(?:[^a-z]|$)", re.I)


def is_anima_turbo_model(name: str) -> bool:
    stem = PurePosixPath(str(name or "").replace("\\", "/")).stem
    return bool(stem and _ANIMA_TURBO_RE.search(stem))
ANIMA_ENCODER = "qwen_3_06b_base.safetensors"
ANIMA_VAE = "qwen_image_vae.safetensors"
MOSS_ENCODERS = (
    "qwen3.5_9b_uncensored_w4a8.safetensors",
    "qwen3.5_9b_uncensored_int8_convrot.safetensors",
    "qwen3.5_9b_uncensored_fp8_e4m3fn.safetensors",
    "qwen3.5_9b_w4a8_gptq.safetensors",
    "qwen3.5_9b_int8_convrot.safetensors",
    "qwen3.5_9b_bf16.safetensors",
)
MOSS_VAES = ("flux2-vae_small.safetensors", "flux2-vae.safetensors")
ANIMA_CONTROL_PATCHES = {
    "depth": "anima-lllite-depth-1.safetensors",
    "openpose": "anima-lllite-pose-1.safetensors",
    "hardedge": "anima-lllite-lineart-1.safetensors",
}
LATENT_RESIZERS = {
    "Latent": "bilinear",
    "Latent (bicubic)": "bicubic",
    "Latent (nearest-exact)": "nearest-exact",
}
WORKFLOW_CAPABILITIES = {
    "anima": {
        "supported": True,
        "label": "Anima",
        "controlnet": True,
    },
    "sdxl": {
        "supported": True,
        "label": "SDXL",
        "controlnet": True,
    },
    "moss_image": {
        "supported": True,
        "label": "MOSS-Image",
        "controlnet": False,
    },
}
SPLIT_MODEL_FAMILIES = frozenset({"anima", "moss_image"})


@dataclass(frozen=True)
class Lora:
    filename: str
    model_strength: float
    clip_strength: float


@dataclass(frozen=True)
class HighRes:
    width: int
    height: int
    steps: int
    denoise: float
    model: str


@dataclass(frozen=True)
class Control:
    image_name: str
    model: str
    strength: float
    start: float = 0.0
    end: float = 1.0


class Workflow:
    def __init__(self) -> None:
        self.nodes: dict[str, dict] = {}

    def add(self, class_type: str, **inputs) -> str:
        node_id = str(len(self.nodes) + 1)
        self.nodes[node_id] = {"class_type": class_type, "inputs": inputs}
        return node_id


def is_anima_model(name: str) -> bool:
    """Anima models use a separate UNET, text encoder, and VAE and cannot be loaded as ordinary SDXL base models."""
    return PurePosixPath(str(name).replace("\\", "/")).name.casefold().startswith("anima-")


def is_moss_model(name: str) -> bool:
    stem = PurePosixPath(str(name).replace("\\", "/")).stem.casefold().replace("-", "_")
    return (
        stem == "moss_image"
        or stem.startswith("moss_image_")
        or "_moss_" in f"_{stem}_"
        or "mossyume" in stem
        or "mossad" in stem
        or "seemoss" in stem
        or "hassakumoss" in stem
    )


def workflow_capabilities(family: str, declared_label: str = "") -> dict:
    """Map Civitai base model categories to workflows currently executable by the generation console."""
    key = str(family or "").casefold()
    capability = WORKFLOW_CAPABILITIES.get(key)
    if capability:
        return {
            "workflow": key,
            "workflow_label": capability["label"],
            "supported": True,
            "controlnet": bool(capability["controlnet"]),
            "unsupported_reason": "",
        }
    label = str(declared_label or family or "").strip()
    return {
        "workflow": "unsupported",
            "workflow_label": label or "未知架构",
        "supported": False,
        "controlnet": False,
        "unsupported_reason": (
            f"当前 ComfyUI 工作流不支持 {label} 模型"
            if label else "缺少可确认的 Civitai 底模类别"
        ),
    }


def txt2img(
    *, architecture: str, checkpoint: str, prompt: str, negative: str,
    width: int, height: int, seed: int, steps: int, cfg: float,
    sampler: str, scheduler: str, loras: tuple[Lora, ...] = (),
    hires: HighRes | None = None, controls: tuple[Control, ...] = (),
    text_encoder: str = "", vae_name: str = "",
) -> tuple[dict, str]:
    alignment = 16 if architecture == "moss_image" else 8
    if width <= 0 or height <= 0 or width % alignment or height % alignment:
        raise ValueError(f"生成尺寸必须为正数且能被 {alignment} 整除")
    return _diffuse(
        architecture=architecture, checkpoint=checkpoint, prompt=prompt, negative=negative,
        seed=seed, steps=steps, cfg=cfg, sampler=sampler, scheduler=scheduler, loras=loras,
        width=width, height=height, hires=hires, controls=controls,
        text_encoder=text_encoder, vae_name=vae_name,
    )


def img2img(
    *, architecture: str, checkpoint: str, prompt: str, negative: str,
    image_name: str, denoise: float, seed: int, steps: int, cfg: float,
    sampler: str, scheduler: str, loras: tuple[Lora, ...] = (),
    mask_name: str | None = None, controls: tuple[Control, ...] = (),
    composite_mask: bool = True, fill_image_name: str | None = None, mask_fill: int = 1,
    text_encoder: str = "", vae_name: str = "",
) -> tuple[dict, str]:
    if not image_name or not 0 < denoise <= 1:
        raise ValueError("图生图需要底图和大于 0、不超过 1 的重绘幅度")
    return _diffuse(
        architecture=architecture, checkpoint=checkpoint, prompt=prompt, negative=negative,
        seed=seed, steps=steps, cfg=cfg, sampler=sampler, scheduler=scheduler, loras=loras,
        image_name=image_name, denoise=denoise, mask_name=mask_name, controls=controls,
        composite_mask=composite_mask, fill_image_name=fill_image_name, mask_fill=mask_fill,
        text_encoder=text_encoder, vae_name=vae_name,
    )


def _diffuse(
    *, architecture: str, checkpoint: str, prompt: str, negative: str,
    seed: int, steps: int, cfg: float, sampler: str, scheduler: str,
    loras: tuple[Lora, ...], width: int = 0, height: int = 0,
    image_name: str | None = None, denoise: float = 1.0, mask_name: str | None = None,
    hires: HighRes | None = None, controls: tuple[Control, ...] = (),
    composite_mask: bool = True, fill_image_name: str | None = None, mask_fill: int = 1,
    text_encoder: str = "", vae_name: str = "",
) -> tuple[dict, str]:
    if seed < 0:
        raise ValueError("提交前必须确定种子")
    negative, cfg = generation_conditioning(prompt, negative, checkpoint, cfg, family=architecture)
    workflow = Workflow()
    if architecture == "sdxl":
        loader = workflow.add("CheckpointLoaderSimple", ckpt_name=checkpoint)
        model, clip, vae = [loader, 0], [loader, 1], [loader, 2]
    elif architecture == "anima":
        diffusion = workflow.add("UNETLoader", unet_name=checkpoint, weight_dtype="default")
        sampling = workflow.add("ModelSamplingAuraFlow", model=[diffusion, 0], shift=3.0)
        encoder = workflow.add(
            "CLIPLoader", clip_name=ANIMA_ENCODER, type="stable_diffusion", device="default",
        )
        decoder = workflow.add("VAELoader", vae_name=ANIMA_VAE)
        model, clip, vae = [sampling, 0], [encoder, 0], [decoder, 0]
    elif architecture == "moss_image":
        if not text_encoder or not vae_name:
            raise ValueError("MOSS-Image 需要文本编码器和 VAE")
        if any(control.strength for control in controls):
            raise ValueError("MOSS-Image 工作流不支持现有 ControlNet 控制")
        diffusion = workflow.add("UNETLoader", unet_name=checkpoint, weight_dtype="default")
        encoder = workflow.add("CLIPLoader", clip_name=text_encoder, type="moss_image", device="default")
        decoder = workflow.add("VAELoader", vae_name=vae_name)
        model, clip, vae = [diffusion, 0], [encoder, 0], [decoder, 0]
    else:
        raise ValueError(f"未知模型架构：{architecture}")
    for lora in loras:
        loader = workflow.add(
            "LoraLoader", model=model, clip=clip, lora_name=lora.filename,
            strength_model=lora.model_strength, strength_clip=lora.clip_strength,
        )
        model, clip = [loader, 0], [loader, 1]
    if architecture == "moss_image" and not image_name:
        guidance = workflow.add(
            "SkipLayerGuidanceDiTSimple", model=model, single_layers="22", double_layers="",
            start_percent=0.0, end_percent=0.5,
        )
        model = [guidance, 0]
    positive = [workflow.add("CLIPTextEncode", clip=clip, text=prompt), 0]
    negative_node = [workflow.add("CLIPTextEncode", clip=clip, text=negative), 0]
    for control in controls:
        if not 0 <= control.start <= control.end <= 1 or not 0 <= control.strength <= 2:
            raise ValueError("ControlNet 强度或介入范围不合法")
        if control.strength == 0:
            continue
        control_image = workflow.add("LoadImage", image=control.image_name)
        if architecture == "anima":
            control_model = workflow.add("ModelPatchLoader", name=control.model)
            patched = workflow.add("AnimaLLLiteApply", model=model, model_patch=[control_model, 0],
                                   image=[control_image, 0], strength=control.strength,
                                   start_percent=control.start, end_percent=control.end)
            model = [patched, 0]
            continue
        control_model = workflow.add("ControlNetLoader", control_net_name=control.model)
        conditioning = workflow.add(
            "ControlNetApplyAdvanced", positive=positive, negative=negative_node,
            control_net=[control_model, 0], image=[control_image, 0], vae=vae,
            strength=control.strength, start_percent=control.start, end_percent=control.end,
        )
        positive, negative_node = [conditioning, 0], [conditioning, 1]
    if image_name:
        image = workflow.add("LoadImage", image=image_name)
        encode_image = workflow.add("LoadImage", image=fill_image_name) if fill_image_name else image
        latent = workflow.add("VAEEncode", pixels=[encode_image, 0], vae=vae)
        if mask_name:
            mask = workflow.add("LoadImageMask", image=mask_name, channel="red")
            if mask_fill in (2, 3):
                fill = workflow.add("LatentMultiply", samples=[latent, 0], multiplier=0)
                if mask_fill == 2:
                    noise = workflow.add("RandomNoise", noise_seed=seed)
                    sigma = workflow.add("ManualSigmas", sigmas="1")
                    fill = workflow.add("AddNoise", model=model, noise=[noise, 0], sigmas=[sigma, 0],
                                        latent_image=[fill, 0])
                latent = workflow.add("LatentCompositeMasked", destination=[latent, 0], source=[fill, 0],
                                      x=0, y=0, resize_source=False, mask=[mask, 0])
            latent = workflow.add("SetLatentNoiseMask", samples=[latent, 0], mask=[mask, 0])
    else:
        latent_node = "EmptyFlux2LatentImage" if architecture == "moss_image" else "EmptyLatentImage"
        latent = workflow.add(latent_node, width=width, height=height, batch_size=1)
    sampled = workflow.add(
        "KSampler", model=model, positive=positive, negative=negative_node,
        latent_image=[latent, 0], seed=seed, steps=steps, cfg=cfg,
        sampler_name=sampler, scheduler=scheduler, denoise=denoise,
    )
    if hires:
        alignment = 16 if architecture == "moss_image" else 8
        if hires.width <= 0 or hires.height <= 0 or hires.width % alignment or hires.height % alignment:
            raise ValueError(f"高清修复的目标尺寸必须为正数且能被 {alignment} 整除")
        if hires.steps <= 0 or not 0 < hires.denoise <= 1:
            raise ValueError("高清修复需要正步数和大于 0、不超过 1 的重绘幅度")
        latent_method = LATENT_RESIZERS.get(hires.model)
        if latent_method:
            # LatentUpscale converts size by 8x while MOSS Flux2 latent uses 16x.
            scale = alignment // 8
            encoded = workflow.add("LatentUpscale", samples=[sampled, 0], upscale_method=latent_method,
                                   width=hires.width // scale, height=hires.height // scale, crop="disabled")
        else:
            decoded = workflow.add("VAEDecode", samples=[sampled, 0], vae=vae)
            resized = _resize_with_model(workflow, decoded, hires.model, hires.width, hires.height)
            encoded = workflow.add("VAEEncode", pixels=[resized, 0], vae=vae)
        sampled = workflow.add(
            "KSampler", model=model, positive=positive, negative=negative_node,
            latent_image=[encoded, 0], seed=seed, steps=hires.steps, cfg=cfg,
            sampler_name=sampler, scheduler=scheduler, denoise=hires.denoise,
        )
    decoded = workflow.add("VAEDecode", samples=[sampled, 0], vae=vae)
    if image_name and mask_name and composite_mask:
        decoded = workflow.add(
            "ImageCompositeMasked", destination=[image, 0], source=[decoded, 0],
            x=0, y=0, resize_source=False, mask=[mask, 0],
        )
    output = workflow.add("SaveImage", images=[decoded, 0], filename_prefix="sd-studio")
    return workflow.nodes, output


def upscale(*, image_name: str, model: str, width: int, height: int,
            second: str = "", visibility: float = 0.0) -> tuple[dict, str]:
    if width <= 0 or height <= 0:
        raise ValueError("放大目标尺寸必须为正数")
    workflow = Workflow()
    original = workflow.add("LoadImage", image=image_name)
    resized = _resize_with_model(workflow, original, model, width, height)
    if second and visibility > 0:
        secondary = _resize_with_model(workflow, original, second, width, height)
        resized = workflow.add("ImageBlend", image1=[resized, 0], image2=[secondary, 0],
                               blend_factor=visibility, blend_mode="normal")
    output = workflow.add("SaveImage", images=[resized, 0], filename_prefix="sd-studio")
    return workflow.nodes, output


def _resize_with_model(workflow: Workflow, image: str, model: str, width: int, height: int) -> str:
    method = "lanczos"
    if model in ("Lanczos", "Nearest"):
        enlarged = image
        method = "nearest-exact" if model == "Nearest" else "lanczos"
    else:
        loader = workflow.add("UpscaleModelLoader", model_name=model)
        enlarged = workflow.add("ImageUpscaleWithModel", image=[image, 0], upscale_model=[loader, 0])
    return workflow.add(
        "ImageScale", image=[enlarged, 0], upscale_method=method,
        width=width, height=height, crop="disabled",
    )


def text_generate(
    *, text_encoder: str, prompt: str, system_prompt: str = "",
    image_name: str = "", max_length: int = 1024, seed: int = 42,
    temperature: float = 0.65, top_k: int = 50, top_p: float = 0.9,
    repetition_penalty: float = 1.08, thinking: bool = False,
) -> tuple[dict, str]:
    """Generate text with ComfyUI built-in TextGenerateV2 reusing the MOSS Qwen3.5-9B vision-language encoder."""
    if not text_encoder:
        raise ValueError("缺少 Qwen3.5 文本编码器")
    workflow = Workflow()
    encoder = workflow.add("CLIPLoader", clip_name=text_encoder, type="moss_image", device="default")
    gen_inputs: dict = {
        "clip": [encoder, 0],
        "prompt": str(prompt or ""),
        "max_length": max(64, min(4096, int(max_length))),
        "sampling_mode": "on",
        "sampling_mode.temperature": float(temperature),
        "sampling_mode.top_k": int(top_k),
        "sampling_mode.top_p": float(top_p),
        "sampling_mode.min_p": 0.05,
        "sampling_mode.repetition_penalty": float(repetition_penalty),
        "sampling_mode.presence_penalty": 0.0,
        "sampling_mode.seed": max(0, int(seed)),
        "thinking": bool(thinking),
        "use_default_template": True,
        "mtp": "auto",
    }
    if system_prompt:
        sys_node = workflow.add("PrimitiveStringMultiline", value=str(system_prompt))
        gen_inputs["system_prompt"] = [sys_node, 0]
    if image_name:
        img_node = workflow.add("LoadImage", image=image_name)
        gen_inputs["images.image1"] = [img_node, 0]
    generated = workflow.add("TextGenerateV2", **gen_inputs)
    preview = workflow.add("PreviewAny", source=[generated, 0])
    return workflow.nodes, preview
