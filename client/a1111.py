"""HTTP adapter layer for A1111 WebUI using only the standard library, with endpoints and field names verified against the locally installed A1111 v1.10.1 source; this version has no /sdapi/v1/loras endpoint so LoRAs can only be discovered by scanning the filesystem."""

from __future__ import annotations

import base64
import binascii
import json
import socket
import time
import urllib.error
import urllib.request
from typing import Any

from paths import API_BASE, WEBUI_HOST, WEBUI_URL
from negative_prompts import generation_conditioning
import comfy_compat
from comfy_backend import ComfyError
import generation_request
import generation_safety as safety

# ControlNet extension endpoints are not under /sdapi/v1 but use separate /controlnet/ paths.
CONTROLNET_BASE = f"{WEBUI_URL}/controlnet"
# Fixed prefix after installation for the lightweight maintenance extension delivered here but not yet installed on the backend.
MAINTENANCE_BASE = f"{WEBUI_URL}/sd-client-maintenance/v1"
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}

# Each request explicitly carries this set of overrides so no state leaks across requests.
#
# Keys map to verified A1111 v1.10.1 behavior: cache flags disable checkpoint and VAE caching, sd_checkpoints_limit=1 keeps only the current base model, lora_in_memory_limit=0 purges all networks, and persistent_cond_cache=False clears cached conditioning.
#
# Set override_settings_restore_afterwards=False so the restriction persists in the backend process instead of reverting to default caching, tightening cache rather than raising the protection threshold.
_CACHE_ISOLATION_SETTINGS = {
    "sd_checkpoint_cache": 0,
    "sd_checkpoints_limit": 1,
    "sd_vae_checkpoint_cache": 0,
    "lora_in_memory_limit": 0,
    "persistent_cond_cache": False,
    "control_net_model_cache_size": 0,
    # Explicitly reset Clip skip to the A1111 default of 1 when unchecked instead of keeping the previous image value of 2.
    "CLIP_stop_at_last_layers": 1,
}


def _request_cache_settings(alwayson: dict | None) -> dict:
    """Reuses only one ControlNet weight set while keeping reference images, hooks, and conditioning isolated per request; the maintenance extension handles 30-second idle and pressure reclaim, and multi-ControlNet models skip this fast path."""
    settings = dict(_CACHE_ISOLATION_SETTINGS)
    args = ((alwayson or {}).get("ControlNet") or {}).get("args") or []
    active = [unit for unit in args if isinstance(unit, dict) and unit.get("enabled")
              and unit.get("model") not in (None, "", "None")]
    if len(active) == 1:
        settings["control_net_model_cache_size"] = 1
    return settings

# The studio exposes only control types and auto-selects preprocessors; default_module is preferred, fallbacks apply when missing, and model_hints suggest matching models from model_list.
#
# As of 2026-09-28 keep only dedicated SDXL ControlNet types openpose, depth, MistoLine, and tile, dropping normal, segmentation, inpaint, and union models because fallback quality was poor; the union_control_type field is sent only when the model name contains union.
CONTROLNET_TYPES = [
    {"key": "openpose", "label": "姿势 / 骨架", "union_control_type": "OpenPose",
     "default_module": "dw_openpose_full",
     "fallbacks": ["openpose_full", "openpose"], "model_hints": ["openpose"],
     "hint": "保留参考图里的人物姿势（专用模型 openpose）"},
    {"key": "depth", "label": "景深 / 立体", "union_control_type": "Depth",
     "default_module": "depth_anything_v2",
     "fallbacks": ["depth_leres++", "depth_zoe", "depth"], "model_hints": ["depth"],
     "hint": "保留景深和前后关系，姿势允许变（专用模型 depth）"},
    {"key": "softedge", "label": "软边缘 / 线稿风", "union_control_type": "Soft Edge",
     "default_module": "softedge_anyline",
     "fallbacks": ["softedge_teed", "pidinet"], "model_hints": ["misto", "softedge"],
     "hint": "保留轮廓，线条柔和，适合换画风（专用模型 MistoLine）"},
    {"key": "hardedge", "label": "硬边缘 / 描线", "union_control_type": "Hard Edge",
     "default_module": "lineart_anime",
     "fallbacks": ["lineart", "canny", "mlsd"], "model_hints": ["misto", "lineart"],
     "hint": "动漫线稿那种明确描边（专用模型 MistoLine）"},
    {"key": "tile", "label": "瓦片 / 放大不跑偏", "union_control_type": "Tile",
     "default_module": "tile_resample",
     "fallbacks": ["tile_colorfix", "tile_colorfix+sharp"], "model_hints": ["tile"],
     "hint": "放大时按原图细节补，抑制「瓦片里长出小人」（专用模型 tile）"},
]


class ApiError(RuntimeError):
    """A1111 returned an error or is unreachable, and status=0 indicates a transport-layer failure."""

    def __init__(self, status: int, body: str) -> None:
        super().__init__(f"HTTP {status}: {body[:400]}")
        self.status = status
        self.body = body


def _request(method: str, url: str, payload: Any = None, timeout: float = 60.0) -> Any:
    # Interrupt and progress probes never hold the GPU lock so long tasks cannot block rescue requests.
    endpoint = url.rstrip("/").rsplit("/", 1)[-1]
    gpu = method == "POST" and endpoint in {
        "txt2img", "img2img", "extra-single-image", "detect", "unload-checkpoint",
    }
    if not gpu:
        return _request_unlocked(method, url, payload, timeout)
    with safety.gpu_slot():
        if endpoint in {"txt2img", "img2img", "extra-single-image"}:
            safety.require_battery()
        if endpoint == "detect":
            import guard
            check = guard.preflight("ControlNet 姿势检测")
            if not check.get("ok", False):
                raise ApiError(0, check.get("reason") or "资源安全检查失败")
        try:
            return _request_unlocked(method, url, payload, timeout)
        except Exception as exc:
            if safety.is_memory_failure(exc):
                import jobs
                jobs.pause(str(exc) or "系统内存分配失败")
            raise


def _request_unlocked(method: str, url: str, payload: Any = None, timeout: float = 60.0) -> Any:
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload, allow_nan=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        raise ApiError(exc.code, exc.read().decode("utf-8", "replace")) from None
    except (urllib.error.URLError, socket.timeout, ConnectionError, OSError) as exc:
        raise ApiError(0, f"连不上 A1111（{exc}）") from None
    if not raw:
        return {}
    try:
        return json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError:
        return {"raw": raw.decode("utf-8", "replace")}


def _get(path: str, timeout: float = 30.0) -> Any:
    return _request("GET", f"{API_BASE}{path}", None, timeout)


def _post(path: str, payload: Any = None, timeout: float = 60.0) -> Any:
    return _request("POST", f"{API_BASE}{path}", payload if payload is not None else {}, timeout)


# Status.

def is_alive(timeout: float = 2.0) -> bool:
    """Whether the backend can already serve API requests, which does not mean the model is loaded."""
    if comfy_compat.enabled():
        return comfy_compat.alive(timeout)
    try:
        _get("/options", timeout)
        return True
    except ApiError:
        return False


def progress(skip_current_image: bool = False) -> dict:
    if comfy_compat.enabled():
        return comfy_compat.progress(skip_current_image)
    flag = "true" if skip_current_image else "false"
    return _get(f"/progress?skip_current_image={flag}", timeout=10)


def interrupt() -> dict:
    if comfy_compat.enabled():
        return _comfy_call(comfy_compat.interrupt)
    # Do not block the default 60 seconds on the interrupt endpoint when system memory is tight.
    return _post("/interrupt", timeout=3)


def memory() -> dict:
    if comfy_compat.enabled():
        return _comfy_call(comfy_compat.memory)
    return _get("/memory", timeout=10)


# Resource list.

def sd_models() -> list[dict]:
    return _get("/sd-models")


def samplers(timeout: float = 30.0) -> list[dict]:
    return _get("/samplers", timeout)


def schedulers(timeout: float = 30.0) -> list[dict]:
    return _get("/schedulers", timeout)


def upscalers(timeout: float = 30.0) -> list[dict]:
    if comfy_compat.enabled():
        from pathlib import PureWindowsPath

        aliases = {filename: label for label, filename in comfy_compat.UPSCALER_ALIASES.items()}
        names = ["Lanczos", "Nearest"]
        names.extend(aliases.get(PureWindowsPath(name).name, PureWindowsPath(name).stem)
                     for name in _comfy_call(comfy_compat.model_options, "UpscaleModelLoader", "model_name"))
        return [{"name": name} for name in names]
    return _get("/upscalers", timeout)


def options() -> dict:
    return _get("/options")


def refresh_checkpoints(timeout: float = 60.0) -> dict:
    if comfy_compat.enabled():
        _comfy_call(comfy_compat.model_options, "CheckpointLoaderSimple", "ckpt_name")
        return {}
    return _post("/refresh-checkpoints", timeout=timeout)


def unload_checkpoint(*, gpu_locked: bool = False) -> dict:
    """Call A1111 unload-checkpoint, which moves the model to CPU and runs GC to free VRAM but not process commit; callers only treat it as a verifiable reclamation attempt, log snapshots before and after, never infer a commit drop from HTTP 200, and set gpu_locked only when already holding safety.gpu_slot()."""
    if comfy_compat.enabled():
        if gpu_locked:
            return _comfy_call(comfy_compat.release)
        with safety.gpu_slot():
            return _comfy_call(comfy_compat.release)
    if gpu_locked:
        return _request_unlocked("POST", f"{API_BASE}/unload-checkpoint", {}, 120)
    return _post("/unload-checkpoint", timeout=120)


def maintenance_reclaim() -> dict:
    """Calls the local maintenance extension lightweight cache reclaim endpoint without unloading the current base model; loopback only, and HTTP 404 means unavailable rather than success or a reason to restart, with no extra GPU lock because guard/backend_recovery holds it outside and calls this only when job_count is 0."""
    if comfy_compat.enabled():
        raise ApiError(404, "ComfyUI 没有保留已加载底模的轻量缓存回收接口")
    if WEBUI_HOST not in _LOOPBACK_HOSTS:
        raise ApiError(0, "远端后端不允许本机维护扩展调用")
    return _request_unlocked(
        "POST", f"{MAINTENANCE_BASE}/reclaim", {"confirm_idle": True}, 120)


def maintenance_status() -> dict:
    if comfy_compat.enabled():
        return {"available": False, "reason": "comfyui"}
    if WEBUI_HOST not in _LOOPBACK_HOSTS:
        return {"available": False, "reason": "remote"}
    return _request_unlocked("GET", f"{MAINTENANCE_BASE}/status", None, 10)


def server_restart() -> dict:
    """Restart A1111 itself, where webui.py reruns via os.execl on restart; this endpoint exists only when started with - -api-server-stop and returns plain text Restarting which _request wraps as raw."""
    return _post("/server-restart", timeout=15)


def png_info(image_b64: str) -> dict:
    return _post("/png-info", {"image": image_b64}, timeout=120)


# Generation.

def _post_generation(path: str, payload: dict, timeout: float) -> dict:
    if comfy_compat.enabled():
        return _comfy_call(comfy_compat.diffusion, path.lstrip("/"), payload, timeout)
    tags = generation_request.prompt_lora_tags(payload.get("prompt", ""))
    names = [item["name"].casefold() for item in tags]
    repeated = len(names) != len(set(names))
    if repeated:
        status = maintenance_status()
        if not (status.get("lora_instances") or {}).get("installed"):
            raise RuntimeError("后端未启用同名 LoRA 独立加载，请更新维护扩展并重启后端")
    response = _post(path, payload, timeout)
    if repeated:
        info = response.get("info") or {}
        if isinstance(info, str):
            info = json.loads(info)
        evidence = (info.get("extra_generation_params") or {}).get("SD LoRA instances")
        if isinstance(evidence, str):
            evidence = json.loads(evidence)
        if not isinstance(evidence, dict) or evidence.get("independent") is not True:
            raise RuntimeError("后端没有返回 LoRA 独立加载证据，拒绝把结果记为叠加成功")
        actual_prompt = generation_request.compose_prompt("", evidence.get("entries") or [])
        if not generation_request._lora_matches(tags, actual_prompt):
            raise RuntimeError("实际加载的 LoRA 份数或独立权重与请求不一致")
    return response


def txt2img(payload: dict, timeout: float = 3600.0) -> dict:
    return _post_generation("/txt2img", payload, timeout)


def img2img(payload: dict, timeout: float = 3600.0) -> dict:
    return _post_generation("/img2img", payload, timeout)


def extra_single_image(payload: dict, timeout: float = 900.0) -> dict:
    """Extras post-processing with algorithm upscaling without sampling plus optional GFPGAN or CodeFormer face restoration."""
    if comfy_compat.enabled():
        return _comfy_call(comfy_compat.extras, payload, timeout)
    return _post("/extra-single-image", payload, timeout)


def _comfy_call(operation, *args):
    try:
        return operation(*args)
    except ComfyError as exc:
        raise ApiError(0, str(exc)) from exc


# Payload construction.

def lora_tag(name: str, weight: float) -> str:
    """A1111 LoRA reference syntax where name is the file name without extension."""
    return f"<lora:{name}:{weight:g}>"


def _adetailer_unit(*, model: str, prompt: str = "", negative: str = "",
                    confidence: float = 0.3, mask_k: int = 0,
                    padding: int = 32, denoise: float = 0.4,
                    merge: str = "None", dilate: int = 4) -> dict:
    """Explicit fields for an ADetailer unit where ad_mask_k=0 means unlimited detection boxes rather than top1 and ad_use_inpaint_width_height must be False to avoid forcing every box to 512x512, matching ADetailerArgs in the local extension args.py."""
    unit = {
        "ad_model": str(model),
        "ad_confidence": float(confidence),
        "ad_mask_filter_method": "Area",
        "ad_mask_k": int(mask_k),
        "ad_mask_min_ratio": 0.0,
        "ad_mask_max_ratio": 1.0,
        "ad_mask_merge_invert": str(merge),
        "ad_dilate_erode": int(dilate),
        "ad_mask_blur": 4,
        "ad_denoising_strength": float(denoise),
        "ad_inpaint_only_masked": True,
        "ad_inpaint_only_masked_padding": int(padding),
        "ad_use_inpaint_width_height": False,
        "ad_prompt": str(prompt or ""),
        "ad_negative_prompt": str(negative or ""),
    }
    if prompt:
        unit["ad_prompt"] = str(prompt)
    if negative:
        unit["ad_negative_prompt"] = str(negative)
    return unit


def build_alwayson(*, adetailer_key: str | None = None,
                   face_model: str | None = None,
                   hand_model: str | None = None,
                   ad_prompt: str = "",
                   ad_negative_prompt: str = "",
                   ad_denoise: float | None = None,
                   hand_prompt: str | None = None,
                   hand_negative_prompt: str | None = None,
                   hand_mode: str = "both",
                   hand_confidence: float = 0.30,
                   hand_padding: int = 64,
                   hand_denoise: float = 0.40) -> dict:
    """ADetailer alwayson_scripts layout matching local v1.10.1 extension fields: args are the master switch, skip-img2img flag, and detection units, with face and hand as independent units each having prompt, negative, denoise, and padding; hand_mode defaults to both to merge all boxes into one mask while preserving hand interaction, and each keeps boxes separate without limiting box count or top1."""
    units: list[dict] = []
    if face_model:
        units.append(_adetailer_unit(
            model=face_model,
            prompt=ad_prompt,
            negative=ad_negative_prompt,
            confidence=0.35,
            mask_k=0,
            padding=32,
            denoise=0.35 if ad_denoise is None else float(ad_denoise),
            merge="None",
            dilate=4,
        ))
    if hand_model:
        mode = str(hand_mode or "both").lower()
        units.append(_adetailer_unit(
            model=hand_model,
            prompt=(ad_prompt if hand_prompt is None else hand_prompt),
            negative=(ad_negative_prompt if hand_negative_prompt is None
                      else hand_negative_prompt),
            confidence=hand_confidence,
            mask_k=0,
            padding=max(32, min(160, int(hand_padding))),
            denoise=hand_denoise,
            merge="Merge" if mode == "both" else "None",
            dilate=6,
        ))
    if not units:
        return {}
    return {adetailer_key or "ADetailer": {"args": [True, False, *units]}}


# ---------------------------------------------------------------- ControlNet

def _pick_module(item: dict, available: list) -> str:
    for name in [item.get("default_module"), *(item.get("fallbacks") or [])]:
        if name and name in available:
            return name
    return ""


_cn_cache: dict = {}


def controlnet_info(timeout: float = 5.0, ttl: float = 60.0, *, family: str = "sdxl") -> dict:
    """Ask the ControlNet extension whether it is installed and which models and preprocessors exist, aligning UI control types with locally installed preprocessors so unavailable options such as depth_anything are hidden, with a 60-second cache because every generation queries it."""
    if comfy_compat.enabled():
        from comfy_workflow import ANIMA_CONTROL_PATCHES

        anima = family == "anima"
        try:
            if anima:
                models = [name for name in comfy_compat.model_options("ModelPatchLoader", "name")
                          if name.replace("\\", "/").rsplit("/", 1)[-1] in ANIMA_CONTROL_PATCHES.values()]
            else:
                models = comfy_compat.model_options("ControlNetLoader", "control_net_name")
        except ComfyError as exc:
            return {"available": False, "version": 0, "models": [], "modules": [],
                    "types": [], "error": str(exc)}
        processors = {"tile": "tile_resample"}
        if comfy_compat.pose_available():
            processors["openpose"] = "dw_openpose_full"
        if comfy_compat.depth_available():
            processors["depth"] = "depth_anything_v2"
        if comfy_compat.edge_available("lineart_anime"):
            processors["hardedge"] = "lineart_anime"
        if comfy_compat.edge_available("softedge_anyline"):
            processors["softedge"] = "softedge_anyline"
        type_items = ([{**item, "model_hints": [ANIMA_CONTROL_PATCHES[item["key"]]]}
                        for item in CONTROLNET_TYPES if item["key"] in ANIMA_CONTROL_PATCHES]
                      if anima else CONTROLNET_TYPES)
        types = [{**item, "module": processors.get(item["key"], ""), "available": (
                    item["key"] in processors and any(
                        hint in name.casefold() for name in models for hint in item["model_hints"]))
                  } for item in type_items]
        available = any(item["available"] for item in types)
        return {"available": available, "version": 0, "models": models, "modules": ["none", *processors.values()],
                "types": types, "error": "" if available else "需要安装 ControlNet 模型和对应预处理权重"}
    if _cn_cache.get("data") and time.time() - _cn_cache.get("at", 0) < ttl:
        return _cn_cache["data"]
    info: dict = {"available": False, "version": 0, "models": [], "modules": [],
                  "types": [], "error": ""}
    try:
        version = _request("GET", f"{CONTROLNET_BASE}/version", None, timeout)
        modules = _request("GET", f"{CONTROLNET_BASE}/module_list", None, timeout)
        models = _request("GET", f"{CONTROLNET_BASE}/model_list", None, timeout)
    except ApiError as exc:
        info["error"] = f"ControlNet 扩展没就绪：{exc}"
        _cn_cache.update({"at": time.time(), "data": info})
        return info
    info["version"] = int((version or {}).get("version") or 0)
    info["modules"] = list((modules or {}).get("module_list") or [])
    info["models"] = list((models or {}).get("model_list") or [])
    for item in CONTROLNET_TYPES:
        module = _pick_module(item, info["modules"])
        if module:
            info["types"].append({**{key: value for key, value in item.items()
                                     if key != "fallbacks"}, "module": module})
    if not info["models"]:
        info["error"] = "装好了扩展，但 models\\ControlNet 里没有控制模型"
    info["available"] = bool(info["types"] and info["models"])
    _cn_cache.update({"at": time.time(), "data": info})
    return info


def controlnet_detect(*, image: str, module: str, processor_res: int = 1024,
                      threshold_a: float = -1.0, threshold_b: float = -1.0,
                      timeout: float = 180.0) -> dict:
    """Call ControlNet /controlnet/detect to run the backend preprocessor; image accepts a data URL or raw base64, poses are returned only when the module name contains openpose, detection can take tens of seconds so use a generous timeout, and processor_res sets the detection resolution with 1024 sufficient for full-body photos."""
    if comfy_compat.enabled():
        if module != "dw_openpose_full":
            raise ApiError(0, "ComfyUI 尚未迁移所选姿势预处理器")
        return _comfy_call(comfy_compat.detect_pose, image, processor_res, timeout)
    if not (image and module):
        return {}
    payload = {
        "controlnet_module": module,
        "controlnet_input_images": [image],
        "controlnet_processor_res": int(processor_res),
        "controlnet_threshold_a": float(threshold_a),
        "controlnet_threshold_b": float(threshold_b),
    }
    return _request("POST", f"{CONTROLNET_BASE}/detect", payload, timeout)


MAX_CONTROLNET_UNITS = 3   # An alwayson block defaults to recognizing only 3 units (unit 0/1/2).


def controlnet_unit(*, image: str, module: str, model: str, weight: float = 0.8,
                    guidance_start: float = 0.0, guidance_end: float = 1.0,
                    resize_mode: str = "Crop and Resize", pixel_perfect: bool = True,
                    control_mode: str = "Balanced", processor_res: int = -1,
                    union_control_type: str = "", save_detected_map: bool = True,
                    hr_option: str = "Both") -> dict:
    """Builds a ControlNet unit payload and returns an empty object when key fields are missing so callers can drop it, with image passed as a data URL and field names matching the extension ControlNetUnit."""
    if not (image and module and model):
        return {}
    unit = {
        "enabled": True,
        "image": {"image": image},
        "module": module,
        "model": model,
        "weight": float(weight),
        "guidance_start": float(guidance_start),
        "guidance_end": float(guidance_end),
        "resize_mode": resize_mode,
        "pixel_perfect": bool(pixel_perfect),
        "control_mode": control_mode,
        "processor_res": int(processor_res),
        "save_detected_map": bool(save_detected_map),
        "hr_option": hr_option,
        # SDXL ControlNet on 8 GB machines must participate in offload scheduling and must not stay fully resident on the GPU.
        "low_vram": True,
    }
    if union_control_type and union_control_type != "Unknown":
        unit["union_control_type"] = union_control_type
    return unit


def build_controlnets(units: list) -> dict:
    """Combine 0 to 3 unit parameters into one alwayson block where multiple units run simultaneously such as depth and pose, and return an empty dict when all are invalid due to missing images or models so callers treat it as no ControlNet."""
    args = [unit for unit in (controlnet_unit(**(item or {})) for item in (units or []))
            if unit]
    if not args:
        return {}
    return {"ControlNet": {"args": args[:MAX_CONTROLNET_UNITS]}}


def build_controlnet(**kwargs) -> dict:
    """Legacy single-unit form equivalent to build_controlnets([kwargs])."""
    return build_controlnets([kwargs])


def build_txt2img(
    *,
    prompt: str,
    negative: str,
    model: str | None,
    loras: list[dict] | None = None,
    width: int,
    height: int,
    steps: int,
    cfg: float,
    sampler: str,
    scheduler: str,
    seed: int = -1,
    batch_count: int = 1,
    clip_skip: int | None = None,
    hires: dict | None = None,
    alwayson: dict | None = None,
) -> dict:
    """Build the txt2img request body, appending LoRAs as <lora:name:weight> at the end of the prompt."""
    checked = safety.validate_params("txt2img", {
        "width": width, "height": height, "steps": steps, "cfg": cfg,
        "seed": seed, "batch_count": batch_count, "hires": hires, "loras": loras,
    })
    width, height = checked["width"], checked["height"]
    hires = checked.get("hires")
    # Rewrite managed LoRA legacy tags only from the current structured list and preserve unknown LoRA tags written manually by users.
    negative, cfg = generation_conditioning(prompt, negative, model, cfg)
    full_prompt = generation_request.compose_prompt(prompt, loras)

    payload: dict = {
        "prompt": full_prompt,
        "negative_prompt": negative or "",
        "width": int(width),
        "height": int(height),
        "steps": int(steps),
        "cfg_scale": float(cfg),
        "sampler_name": sampler,
        "scheduler": scheduler,
        "seed": int(seed),
        "batch_size": 1,
        "n_iter": int(batch_count),
        "send_images": True,
        "save_images": False,
    }
    payload["override_settings"] = _request_cache_settings(alwayson)
    payload["override_settings_restore_afterwards"] = False
    if model:
        payload["override_settings"]["sd_model_checkpoint"] = model
    if clip_skip:
        payload["override_settings"]["CLIP_stop_at_last_layers"] = clip_skip
    # Always send an explicit alwayson_scripts field, using an empty object when absent, and clear script_name and script_args so backend defaults or extension caches cannot reuse previous request state.
    payload["alwayson_scripts"] = generation_request.deep_copy(alwayson or {})
    payload["script_name"] = None
    payload["script_args"] = []
    if hires:
        payload.update({
            "enable_hr": True,
            "hr_scale": float(hires.get("scale", 1.5)),
            "hr_upscaler": hires.get("upscaler", "4x-UltraSharp"),
            "hr_second_pass_steps": int(hires.get("steps", 0)),
            "denoising_strength": float(hires.get("denoise", 0.3)),
        })
    return payload


def build_img2img(
    *,
    prompt: str,
    negative: str,
    model: str | None,
    init_image_b64: str,
    denoise: float,
    width: int | None = None,
    height: int | None = None,
    loras: list[dict] | None = None,
    steps: int = 28,
    cfg: float = 5.5,
    sampler: str = "Euler a",
    scheduler: str = "Automatic",
    seed: int = -1,
    alwayson: dict | None = None,
    mask_b64: str | None = None,
    mask_blur: int | None = None,
    inpaint_full_res: bool | None = None,
    inpaint_full_res_padding: int | None = None,
    inpainting_fill: int | None = None,
    mask_round: bool | None = None,
) -> dict:
    safety.validate_params("img2img", {"width": width or 512, "height": height or 512,
        "steps": steps, "cfg": cfg, "seed": seed, "denoise": denoise, "loras": loras})
    negative, cfg = generation_conditioning(prompt, negative, model, cfg)
    full_prompt = generation_request.compose_prompt(prompt, loras)
    payload: dict = {
        "prompt": full_prompt,
        "negative_prompt": negative or "",
        "init_images": [init_image_b64],
        "denoising_strength": float(denoise),
        "steps": int(steps),
        "cfg_scale": float(cfg),
        "sampler_name": sampler,
        "scheduler": scheduler,
        "seed": int(seed),
        "batch_size": 1,
        "n_iter": 1,
        "send_images": True,
        "save_images": False,
    }
    # A1111 img2img does not inherit source dimensions; omitting width/height defaults to 512x512, so pass them explicitly.
    if width and height:
        payload["width"] = int(width)
        payload["height"] = int(height)
    # With a mask this is inpainting; on-device verification on 2026-10-03 confirmed that mask_blur 8, Only masked, padding 32, and denoise 0.75 take about 19 to 34 seconds and pixels outside the mask are pasted back unchanged with mean difference 0.01.
    if mask_b64:
        payload["mask"] = mask_b64
        blur = int(mask_blur if mask_blur is not None else 8)
        payload["mask_blur_x"] = blur
        payload["mask_blur_y"] = blur
        payload["inpaint_full_res"] = True if inpaint_full_res is None else bool(inpaint_full_res)
        payload["inpaint_full_res_padding"] = int(
            inpaint_full_res_padding if inpaint_full_res_padding is not None else 32
        )
        payload["inpainting_fill"] = int(
            inpainting_fill if inpainting_fill is not None else 1  # 1 = original
        )
        # A translucent mask (the PixAI mask opacity) must preserve grayscale; A1111 binarizes at 128 by default, and only round=false uses alpha as grayscale in blending.
        payload["mask_round"] = False if mask_round is None else bool(mask_round)
    payload["override_settings"] = _request_cache_settings(alwayson)
    payload["override_settings_restore_afterwards"] = False
    if model:
        payload["override_settings"]["sd_model_checkpoint"] = model
    payload["alwayson_scripts"] = generation_request.deep_copy(alwayson or {})
    payload["script_name"] = None
    payload["script_args"] = []
    return payload


def build_extras(
    *,
    image_b64: str,
    resize: float = 2.0,
    upscaler_1: str = "4x-UltraSharp",
    upscaler_2: str = "None",
    upscaler_2_visibility: float = 0.0,
    codeformer_visibility: float = 0.0,
    codeformer_weight: float = 0.5,
    gfpgan_visibility: float = 0.0,
    target_width: int | None = None,
    target_height: int | None = None,
) -> dict:
    """Builds an extra-single-image request where resize_mode=0 scales by multiplier, resize_mode=1 scales to the given width and height, and upscale_first=False means face repair before upscaling by default."""
    payload: dict = {
        "resize_mode": 1 if target_width and target_height else 0,
        "show_extras_results": True,
        "gfpgan_visibility": float(gfpgan_visibility),
        "codeformer_visibility": float(codeformer_visibility),
        "codeformer_weight": float(codeformer_weight),
        "upscaling_resize": float(resize),
        "upscaling_resize_w": int(target_width or 512),
        "upscaling_resize_h": int(target_height or 512),
        "upscaling_crop": False,
        "upscaler_1": upscaler_1,
        "upscaler_2": upscaler_2,
        "extras_upscaler_2_visibility": float(upscaler_2_visibility),
        "upscale_first": False,
        "image": image_b64,
    }
    return payload


# Metadata.

def b64decode_image(data: str) -> bytes:
    """Base64 returned by A1111 may include a data:image/png;base64, prefix."""
    if "," in data[:64] and data.strip().startswith("data:"):
        data = data.split(",", 1)[1]
    try:
        return base64.b64decode(data, validate=False)
    except (binascii.Error, ValueError) as exc:  # pragma: no cover
        raise ValueError(f"图片 base64 解码失败：{exc}") from exc


def b64encode_image(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


# Map A1111 parameter field names to our field names.
_PARAM_ALIASES = {
    "steps": "steps",
    "sampler": "sampler",
    "schedule type": "scheduler",
    "scheduler": "scheduler",
    "cfg scale": "cfg",
    "seed": "seed",
    "size": "size",
    "model": "model",
    "model hash": "model_hash",
    "denoising strength": "denoise",
    "hires upscale": "hires_scale",
    "hires upscaler": "hires_upscaler",
    "hires steps": "hires_steps",
    "clip skip": "clip_skip",
    "vae": "vae",
}


def parse_parameters(text: str) -> dict:
    """Parse the A1111 parameters text block embedded in PNGs, including positive prompt, Negative prompt, and normalized key-value fields from the alias table."""
    out: dict = {"prompt": "", "negative": "", "raw": text}
    if not text:
        return out

    lines = text.split("\n")
    # The parameter row is the last line starting with Steps:.
    param_idx = None
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].startswith("Steps:"):
            param_idx = i
            break

    head = lines if param_idx is None else lines[:param_idx]
    negative = ""
    prompt_lines: list[str] = []
    for line in head:
        if line.startswith("Negative prompt:"):
            negative = line[len("Negative prompt:"):].strip()
        elif negative:
            negative += "\n" + line
        else:
            prompt_lines.append(line)
    out["prompt"] = "\n".join(prompt_lines).strip()
    out["negative"] = negative.strip()

    if param_idx is not None:
        # Splits comma-separated key: value pairs only on XX: patterns because prompts may contain commas.
        import re
        for key, value in re.findall(r"([A-Za-z][A-Za-z0-9 _\-]+?):\s*([^,]*)(?:,|$)", lines[param_idx]):
            norm = _PARAM_ALIASES.get(key.strip().lower())
            if norm:
                out[norm] = value.strip()

    if out.get("size") and "x" in out["size"]:
        w, _, h = out["size"].partition("x")
        try:
            out["width"], out["height"] = int(w), int(h)
        except ValueError:
            pass

    import re
    out["loras"] = generation_request.prompt_lora_tags(out["prompt"])
    return out


def format_parameters(*, prompt: str, negative: str, steps: int, sampler: str,
                      scheduler: str, cfg: float, seed: int, width: int, height: int,
                      model: str, hires: dict | None = None,
                      denoise: float | None = None,
                      adetailer: str | None = None,
                      controlnet: str | None = None,
                      inpaint: str | None = None) -> str:
    """Generate an A1111 PNG Info compatible parameter string and write it into the PNG tEXt chunk."""
    parts = [
        f"Steps: {steps}",
        f"Sampler: {sampler}",
        f"Schedule type: {scheduler}",
        f"CFG scale: {cfg}",
        f"Seed: {seed}",
        f"Size: {width}x{height}",
        f"Model: {model}",
    ]
    if hires:
        parts += [
            f"Hires upscale: {hires.get('scale')}",
            f"Hires upscaler: {hires.get('upscaler')}",
            f"Hires steps: {hires.get('steps')}",
            f"Denoising strength: {hires.get('denoise')}",
        ]
    elif denoise is not None:
        parts.append(f"Denoising strength: {denoise}")
    if adetailer:
        parts.append(f"ADetailer model: {adetailer}")
    if controlnet:
        # Write this into the PNG parameters field so later lookups can show how the image was made.
        parts.append(f"ControlNet: {controlnet}")
    if inpaint:
        # As above, this image came from inpainting, so record both mask feathering and mask-only redraw.
        parts.append(f"Inpaint: {inpaint}")
    return f"{prompt}\nNegative prompt: {negative}\n" + ", ".join(parts)
