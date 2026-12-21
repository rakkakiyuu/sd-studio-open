"""A1111 WebUI 的 HTTP 适配层（只用标准库）。

端点与字段名都是从本机已装的 A1111 v1.10.1 源码核对过的，不是猜的：
    modules\\api\\api.py    -> 路由表
    modules\\api\\models.py -> 请求字段（ExtrasBaseRequest 等）

注意：这一版 A1111 **没有** /sdapi/v1/loras 端点，LoRA 只能扫文件系统。
"""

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

# ControlNet 扩展的接口不在 /sdapi/v1 下面，是独立的 /controlnet/*
CONTROLNET_BASE = f"{WEBUI_URL}/controlnet"
# 本次交付的轻量维护扩展（尚未安装到后端）安装后的固定前缀。
MAINTENANCE_BASE = f"{WEBUI_URL}/sd-client-maintenance/v1"
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}

# 每次请求都显式带上这套「不留跨请求状态」的覆盖项。
#
# 这些键对应的 A1111 v1.10.1 实现（本机源码已核对）：
#   sd_checkpoint_cache=0      -> sd_models.load_model_weights 不再 checkpoints_loaded[...]
#   sd_checkpoints_limit=1     -> reuse_model_from_already_loaded 只保留当前底模
#   sd_vae_checkpoint_cache=0  -> sd_vae 不缓存 VAE state_dict
#   lora_in_memory_limit=0     -> Lora/networks.load_networks 末尾 purge 全部网络
#   persistent_cond_cache=False-> StableDiffusionProcessing.close 清空 cached_c/cached_uc
#
# override_settings_restore_afterwards=False 让这套限制留在后端进程里，避免
# 一两次请求后又回到默认缓存；它不是“提高保护阈值”，而是收紧缓存。
_CACHE_ISOLATION_SETTINGS = {
    "sd_checkpoint_cache": 0,
    "sd_checkpoints_limit": 1,
    "sd_vae_checkpoint_cache": 0,
    "lora_in_memory_limit": 0,
    "persistent_cond_cache": False,
    "control_net_model_cache_size": 0,
    # 不勾 Clip skip 时也显式回到 A1111 默认 1，别沿用上一张图的 2。
    "CLIP_stop_at_last_layers": 1,
}


def _request_cache_settings(alwayson: dict | None) -> dict:
    """只复用一个 ControlNet 的权重；参考图、钩子和条件仍按请求隔离。

    维护扩展负责30秒闲置和压力回收；多控制模型不启用此快速路径。
    """
    settings = dict(_CACHE_ISOLATION_SETTINGS)
    args = ((alwayson or {}).get("ControlNet") or {}).get("args") or []
    active = [unit for unit in args if isinstance(unit, dict) and unit.get("enabled")
              and unit.get("model") not in (None, "", "None")]
    if len(active) == 1:
        settings["control_net_model_cache_size"] = 1
    return settings

# 出图台只暴露「控制类型」，预处理器由它自动配 —— 72 个预处理器对用户没有意义。
# default_module 是首选项，fallbacks 里是「本机没装首选项时按顺序退」的备胎。
# model_hints：这个类型该配哪种模型（前端会拿它去 model_list 里挑专用模型）。
#
# 2026-09-28 收窄：只保留**有专用 SDXL 模型**的类型 —— 姿势(openpose)、景深(depth)、
# 线稿/软边缘 + 描线/硬边缘(MistoLine)、瓦片(tile)。法线 / 物体分区 / 局部重绘 这三种
# 找不到靠谱的 SDXL 专用模型，只靠 union 兜底时用户反馈「效果差」，所以连同 union 模型一起撤掉。
# （要恢复的话：把类型加回来，再把 union 模型放回 models\ControlNet 即可 ——
#  union 模型必须同时告诉它控制类型，字段名 union_control_type，取值见扩展的
#  ControlNetUnionControlType，服务端只在模型名含 union 时才带这个字段。）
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
    """A1111 返回错误或连不上。status=0 表示连接层失败。"""

    def __init__(self, status: int, body: str) -> None:
        super().__init__(f"HTTP {status}: {body[:400]}")
        self.status = status
        self.body = body


def _request(method: str, url: str, payload: Any = None, timeout: float = 60.0) -> Any:
    # 中断/进度探测始终不持 GPU 锁，防止长任务阻塞救援请求。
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


# ---------------------------------------------------------------- 状态

def is_alive(timeout: float = 2.0) -> bool:
    """后端是否已经能响应 API（不等于模型已加载）。"""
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
    # 系统内存紧张时不能在中断接口上再阻塞默认的 60 秒。
    return _post("/interrupt", timeout=3)


def memory() -> dict:
    if comfy_compat.enabled():
        return _comfy_call(comfy_compat.memory)
    return _get("/memory", timeout=10)


# ---------------------------------------------------------------- 资源列表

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
    """调 A1111 的 unload-checkpoint。

    重要事实（本机 v1.10.1 源码核对）：``/sdapi/v1/unload-checkpoint`` 最终是
    ``sd_models.unload_model_weights()`` -> ``send_model_to_cpu()``。它把模型
    搬到 CPU 并 ``torch_gc()``，**释放的是显存，不是进程提交量**；CPU 里的
    模型对象仍在，不能宣称“内存已回收”。客户端只把它当作一次可验证的回收尝试，
    调用前后都记录快照，不以接口 200 推断提交量下降。

    ``gpu_locked=True`` 只给 guard 在已经持有 ``safety.gpu_slot()`` 时使用，
    避免为了再进一次命名互斥而把“检查空闲 -> 真正卸载”拆成两个窗口。
    """
    if comfy_compat.enabled():
        if gpu_locked:
            return _comfy_call(comfy_compat.release)
        with safety.gpu_slot():
            return _comfy_call(comfy_compat.release)
    if gpu_locked:
        return _request_unlocked("POST", f"{API_BASE}/unload-checkpoint", {}, 120)
    return _post("/unload-checkpoint", timeout=120)


def maintenance_reclaim() -> dict:
    """调用本机维护扩展的轻量缓存回收端点（不卸载当前底模）。

    只允许本机 loopback；未安装扩展时返回 HTTP 404，调用方应视为“不可用”，
    不能把 404 当成回收成功，也不能因此直接重启。请求不另取 GPU 互斥，
    由 guard/backend_recovery 在外层持有并在 job_count=0 时调用。
    """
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
    """让 A1111 自己重启（webui.py 收到 restart 就 os.execl 重跑一遍）。

    这个端点只在启动参数带了 --api-server-stop 时才有（modules\\api\\api.py 里
    三个 server-* 路由一起注册）。本机客户端拉起后端时一直带着这个参数。
    返回体是纯文本 "Restarting."，不是 JSON —— _request 会包成 {"raw": ...}。
    """
    return _post("/server-restart", timeout=15)


def png_info(image_b64: str) -> dict:
    return _post("/png-info", {"image": image_b64}, timeout=120)


# ---------------------------------------------------------------- 生成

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
    """Extras 后处理：无采样的算法放大 + 可选 GFPGAN/CodeFormer 面部修复。"""
    if comfy_compat.enabled():
        return _comfy_call(comfy_compat.extras, payload, timeout)
    return _post("/extra-single-image", payload, timeout)


def _comfy_call(operation, *args):
    try:
        return operation(*args)
    except ComfyError as exc:
        raise ApiError(0, str(exc)) from exc


# ---------------------------------------------------------------- payload 构造

def lora_tag(name: str, weight: float) -> str:
    """A1111 的 LoRA 引用语法。name 是不带扩展名的文件名。"""
    return f"<lora:{name}:{weight:g}>"


def _adetailer_unit(*, model: str, prompt: str = "", negative: str = "",
                    confidence: float = 0.3, mask_k: int = 0,
                    padding: int = 32, denoise: float = 0.4,
                    merge: str = "None", dilate: int = 4) -> dict:
    """一个 ADetailer unit 的显式字段。

    ``ad_mask_k=0`` 表示不限制检测框数量（不是 top1）；``ad_use_inpaint_width_height``
    必须为 False，否则 ADetailer 会把每个框强行重画成 512×512。字段名与本机
    extensions/sd-webui-adetailer/adetailer/args.py 的 ADetailerArgs 一致。
    """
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
    """ADetailer 的 alwayson_scripts 结构（对齐本机 v1.10.1 扩展字段）。

    args = [总开关, 是否跳过图生图阶段, 检测单元1, 检测单元2, ...]

    面部与手部是两个独立 unit，各自有 prompt / negative / denoise / padding。
    手部默认 ``hand_mode="both"``：所有检测框合并成一个 mask 一起重画，保留双手
    交互；``"each"`` 则保持每个框独立处理。两者都不限制框数量，不做 top1。
    """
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
    """问 ControlNet 扩展：装没装、有哪些模型 / 预处理器。

    返回的 types 已经把「出图台给用户看的控制类型」和「本机实际装的预处理器」对齐过，
    所以界面上不会出现「选了却跑不了」的选项（比如没装的 depth_anything）。
    带 60 秒缓存 —— 出图时每张图都会问一次，没必要反复打接口。
    """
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
    """调 ControlNet 的 /controlnet/detect，让后端跑预处理器。

    image 传 data URL 或纯 base64 都行（扩展的 decode_base64_to_image 两种都认）。
    只有 module 名字里含 openpose 时，返回里才带 poses —— 那就是关键点 JSON，
    姿势编辑器靠它把图片读成可编辑的骨架。检测在 A1111 侧跑，慢的时候要几十秒，
    超时给足；processor_res 是检测分辨率，1024 对全身照够用。
    """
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


MAX_CONTROLNET_UNITS = 3   # 扩展一个 alwayson 块里默认只认 3 个 unit（unit 0/1/2）


def controlnet_unit(*, image: str, module: str, model: str, weight: float = 0.8,
                    guidance_start: float = 0.0, guidance_end: float = 1.0,
                    resize_mode: str = "Crop and Resize", pixel_perfect: bool = True,
                    control_mode: str = "Balanced", processor_res: int = -1,
                    union_control_type: str = "", save_detected_map: bool = True,
                    hr_option: str = "Both") -> dict:
    """拼一个 ControlNet unit 的参数（缺关键项就返回 {}，方便调用方直接丢掉）。

    image 传 data URL（"data:image/png;base64,..."）。
    字段名对照扩展的 ControlNetUnit：见 sd-webui-controlnet/internal_controlnet/args.py。
    """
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
        # 8 GB 机器上的 SDXL ControlNet 必须参与卸载调度，不能整块常驻 GPU。
        "low_vram": True,
    }
    if union_control_type and union_control_type != "Unknown":
        unit["union_control_type"] = union_control_type
    return unit


def build_controlnets(units: list) -> dict:
    """把 0～3 个 unit 参数拼成**一个** alwayson 块。

    一个块里挂多个 unit 就是「同时控制」：比如 unit0 走景深、unit1 走姿势。
    全都不合格（图不存在 / 缺模型）时返回 {}，调用方照原样当成「不用 ControlNet」。
    """
    args = [unit for unit in (controlnet_unit(**(item or {})) for item in (units or []))
            if unit]
    if not args:
        return {}
    return {"ControlNet": {"args": args[:MAX_CONTROLNET_UNITS]}}


def build_controlnet(**kwargs) -> dict:
    """单个 unit 的老写法，等价于 build_controlnets([kwargs])。"""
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
    """拼 txt2img 请求体。LoRA 以 <lora:名:权重> 追加到提示词末尾。"""
    checked = safety.validate_params("txt2img", {
        "width": width, "height": height, "steps": steps, "cfg": cfg,
        "seed": seed, "batch_count": batch_count, "hires": hires, "loras": loras,
    })
    width, height = checked["width"], checked["height"]
    hires = checked.get("hires")
    # 受管 LoRA 旧标签只按本次结构化列表重写；用户手工写的未知 LoRA 标签保留。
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
    # 始终显式给出 alwayson_scripts（没有就空对象），不把“上一请求的扩展开没开”
    # 留给后端默认值或扩展自己的缓存来决定。script_name/script_args 为空，
    # 也明确切断上一请求可能残留的普通脚本参数。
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
    # A1111 的 img2img 接口**不会**自动沿用底图尺寸：不传 width/height 就按默认
    # 512×512 生成（实测 832×1216 的底图被压成了 512×512）。所以必须显式传。
    if width and height:
        payload["width"] = int(width)
        payload["height"] = int(height)
    # 带蒙版 = 局部重绘（inpaint）。这几个字段 2026-10-03 在实机上验过：
    # mask_blur 8 / Only masked / padding 32 / denoise 0.75 一组约 19~34 秒，
    # 蒙版外的像素原样贴回（平均差 0.01）。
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
        # 半透明蒙版（= PixAI 的「マスク不透明度」）要保留灰度：
        # A1111 默认在 128 上二值化，round=false 才会把 alpha 当灰度参与混合。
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
    """build 一个 extra-single-image 请求。

    resize_mode=0 按倍率放大；resize_mode=1 放大到指定的宽x高。
    upscale_first=False 表示先修脸再放大（默认）。
    """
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


# ---------------------------------------------------------------- 元数据

def b64decode_image(data: str) -> bytes:
    """A1111 返回的 base64 可能带 data:image/png;base64, 前缀。"""
    if "," in data[:64] and data.strip().startswith("data:"):
        data = data.split(",", 1)[1]
    try:
        return base64.b64decode(data, validate=False)
    except (binascii.Error, ValueError) as exc:  # pragma: no cover
        raise ValueError(f"图片 base64 解码失败：{exc}") from exc


def b64encode_image(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


# A1111 参数行的字段名 -> 我们的字段名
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
    """解析 A1111 写进 PNG 的 parameters 文本块。

    格式：正面提示词 / Negative prompt: ... / Steps: 28, Sampler: ..., CFG scale: ...
    返回的 dict 里，提示词之外的键都用上面的别名表归一化。
    """
    out: dict = {"prompt": "", "negative": "", "raw": text}
    if not text:
        return out

    lines = text.split("\n")
    # 参数行是最后一段以 "Steps:" 开头的行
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
        # 逗号分隔的 key: value，但提示词里也可能有逗号 —— 只切 "XX: " 这种模式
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
    """生成兼容 A1111「PNG Info」的参数字符串，写进 PNG 的 tEXt 块。"""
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
        # 写在 PNG 的参数字段里：以后往回查「这张是怎么来的」时能看见
        parts.append(f"ControlNet: {controlnet}")
    if inpaint:
        # 同上：这张是局部重绘来的，蒙版羽化 / 只重绘蒙版区 都记下来
        parts.append(f"Inpaint: {inpaint}")
    return f"{prompt}\nNegative prompt: {negative}\n" + ", ".join(parts)
