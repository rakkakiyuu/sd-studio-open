"""Call ComfyUI using the existing image generation request and response format."""

from __future__ import annotations

import asyncio
import base64
from contextlib import contextmanager
from io import BytesIO
from inspect import signature
import json
import os
from pathlib import Path, PurePosixPath
import re
from secrets import randbits
import subprocess
import sys
from threading import Event, RLock, Thread
from uuid import uuid4

from PIL import Image, ImageDraw, ImageFilter, ImageOps

import comfy_workflow as workflow
from comfy_backend import ComfyBackend, ComfyError
import generation_request


def enabled() -> bool:
    return os.environ.get("SD_STUDIO_COMFY_MIGRATION") == "1"


def port() -> int:
    return int(os.environ.get("SD_STUDIO_COMFY_PORT", "8188"))


def _api() -> ComfyBackend:
    return ComfyBackend(port())


_lock = RLock()
_run: dict | None = None
_last_diffusion_model: str = ""
_SAMPLING_CLASSES = {"KSampler", "KSamplerAdvanced"}
_SAMPLERS = {
    "euler a": "euler_ancestral", "dpm++ 2m": "dpmpp_2m",
    "dpm++ 2s a": "dpmpp_2s_ancestral", "unipc": "uni_pc",
    "dpm++ 2m sde": "dpmpp_2m_sde", "dpm++ sde": "dpmpp_sde",
    "dpm++ 3m sde": "dpmpp_3m_sde", "dpm2": "dpm_2", "dpm2 a": "dpm_2_ancestral",
    "er sde": "er_sde", "er_sde": "er_sde",
}
_SCHEDULERS = {"automatic": "normal", "sgm uniform": "sgm_uniform"}
_MODEL_EXTENSIONS = (".safetensors", ".ckpt", ".pt2", ".pt", ".bin", ".pth", ".pkl", ".sft")
UPSCALER_ALIASES = {
    "R-ESRGAN 4x+": "RealESRGAN_x4plus.pth",
    "R-ESRGAN 4x+ Anime6B": "RealESRGAN_x4plus_anime_6B.pth",
}
_SD_ROOT = Path(__file__).resolve().parent.parent
_RUNTIME = _SD_ROOT / "comfyui" / "runtime"
_AUX_PYTHON_DEFAULT = _RUNTIME / "aux-python" / "Scripts" / "python.exe"
if not _AUX_PYTHON_DEFAULT.is_file():
    _AUX_PYTHON_DEFAULT = Path(sys.executable)


def _default_path(variable: str, fallback: Path) -> Path:
    return Path(os.environ.get(variable) or fallback)


def alive(timeout: float) -> bool:
    try:
        stats = json.loads(_api()._request("/system_stats", timeout=timeout))
        return bool(stats.get("system", {}).get("comfyui_version"))
    except (ComfyError, ValueError):
        return False


def memory() -> dict:
    system = _api().status()["system"]
    total, free = system["ram_total"], system["ram_free"]
    return {"ram": {"total": total, "free": free, "used": total - free}}


def _object_options(api: ComfyBackend, node: str, key: str) -> list[str]:
    result = json.loads(api._request("/object_info/" + node))
    entry = result.get(node, {}).get("input", {}).get("required", {}).get(key)
    if entry and isinstance(entry[0], list):
        return entry[0]
    if entry and entry[0] == "COMBO" and len(entry) > 1 and isinstance(entry[1], dict):
        options = entry[1].get("options")
        if isinstance(options, list):
            return options
    if entry:
        raise ComfyError(f"ComfyUI 资源字段类型不兼容：{node}.{key}")
    else:
        raise ComfyError(f"无法读取 ComfyUI 资源：{node}.{key}")


def match_model_option(wanted: str, names: list[str]) -> str:
    """Returns the unique resource name under actual ComfyUI matching rules, or an empty string when missing or duplicated."""
    requested = re.sub(r"\s+\[[a-fA-F0-9]+\]$", "", str(wanted or ""))
    requested = requested.replace("\\", "/").casefold()
    exact = [name for name in names if name.replace("\\", "/").casefold() == requested]
    if len(exact) == 1:
        return exact[0]
    # LoRA version names often contain dots such as chen-bin_v4.0, and Path.stem treats .0 as an extension, so strip only model suffixes recognized by ComfyUI before comparing the filename itself.
    path_matches = [name for name in names if _without_model_extension(name) == requested]
    if len(path_matches) == 1:
        return path_matches[0]
    stem = _model_stem(requested)
    matches = [name for name in names
               if _model_stem(name) == stem]
    return matches[0] if len(matches) == 1 else ""


def _without_model_extension(name: str) -> str:
    normalized = str(name or "").replace("\\", "/").casefold()
    for suffix in sorted(_MODEL_EXTENSIONS, key=len, reverse=True):
        if normalized.endswith(suffix):
            return normalized[:-len(suffix)]
    return normalized


def _model_stem(name: str) -> str:
    normalized = _without_model_extension(name)
    return PurePosixPath(normalized).name


def model_options(node: str, key: str) -> list[str]:
    return _object_options(_api(), node, key)


def sampler_name(label: str) -> str:
    key = label.strip().lower()
    return _SAMPLERS.get(key, key.replace(" ", "_"))


def scheduler_name(label: str) -> str:
    key = label.strip().lower()
    return _SCHEDULERS.get(key, key.replace(" ", "_"))


def _pose_config() -> tuple[Path, Path, Path] | None:
    python = _default_path("SD_STUDIO_COMFY_AUX_PYTHON", _AUX_PYTHON_DEFAULT)
    src = _default_path("SD_STUDIO_COMFY_AUX_SRC", _RUNTIME / "controlnet_aux" / "src")
    models = _default_path(
        "SD_STUDIO_COMFY_POSE_WEIGHTS",
        _RUNTIME / "pose-weights",
    )
    if python.is_file() and (src / "custom_controlnet_aux" / "dwpose").is_dir() and all(
        (models / name).is_file() for name in ("yolox_l.onnx", "dw-ll_ucoco_384.onnx")
    ):
        return python, src, models
    return None


def pose_available() -> bool:
    return _pose_config() is not None


def detect_pose(image: str, resolution: int, timeout: float) -> dict:
    config = _pose_config()
    if not config:
        raise ComfyError("ComfyUI 姿势预处理环境尚未配置")
    return _preprocess(config, image, resolution, timeout)


def _depth_config() -> tuple[Path, Path, Path] | None:
    python = _default_path("SD_STUDIO_COMFY_AUX_PYTHON", _AUX_PYTHON_DEFAULT)
    source = _default_path("SD_STUDIO_COMFY_AUX_SRC", _RUNTIME / "controlnet_aux" / "src")
    weights = _default_path(
        "SD_STUDIO_COMFY_DEPTH_WEIGHTS",
        _RUNTIME / "depth-weights" / "depth_anything_v2_vitl.safetensors",
    )
    if python.is_file() and (source / "custom_controlnet_aux" / "depth_anything_v2").is_dir() and weights.is_file():
        return python, source, weights
    return None


def depth_available() -> bool:
    return _depth_config() is not None


_EDGE_MODELS = {
    "lineart_anime": ("SD_STUDIO_COMFY_LINEART_WEIGHTS", "lineart_anime", _RUNTIME / "edge" / "netG.pth"),
    "softedge_anyline": ("SD_STUDIO_COMFY_ANYLINE_WEIGHTS", "teed", _RUNTIME / "edge" / "MTEED.pth"),
}


def _edge_config(module: str) -> tuple[Path, Path, Path] | None:
    weight_var, package, weight_default = _EDGE_MODELS[module]
    python = _default_path("SD_STUDIO_COMFY_AUX_PYTHON", _AUX_PYTHON_DEFAULT)
    source = _default_path("SD_STUDIO_COMFY_AUX_SRC", _RUNTIME / "controlnet_aux" / "src")
    weights = _default_path(weight_var, weight_default)
    if python.is_file() and (source / "custom_controlnet_aux" / package).is_dir() and weights.is_file():
        return python, source, weights
    return None


def edge_available(module: str) -> bool:
    return _edge_config(module) is not None


def _preprocess(config: tuple[Path, Path, Path], image: str, resolution: int,
                timeout: float, *, depth: bool = False, edge: str = "") -> dict:
    python, source, weights = config
    script = Path(__file__).resolve().parent / "tools" / "comfy_pose_worker.py"
    args = [str(python), "-B", str(script), str(source), str(weights), str(max(64, min(1536, resolution)))]
    if depth:
        args.append("--depth")
    if edge:
        args.extend(("--edge", edge))
    name = edge or ("深度图生成" if depth else "姿势检测")
    try:
        result = subprocess.run(
            args,
            input=_png(image), capture_output=True, timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=True,
        )
        return json.loads(result.stdout)
    except subprocess.CalledProcessError as exc:
        message = (exc.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        raise ComfyError(f"ComfyUI {name}失败：{message[-1] if message else exc.returncode}") from exc
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ComfyError(f"ComfyUI {name}失败：{exc}") from exc


def _detail_boxes(image: str, model: str, confidence: float) -> list:
    python = _default_path("SD_STUDIO_COMFY_AUX_PYTHON", _AUX_PYTHON_DEFAULT)
    directory = _default_path("SD_STUDIO_COMFY_DETAIL_WEIGHTS", _RUNTIME / "detailer-weights")
    if model not in ("face_yolov8n.pt", "hand_yolov8n.pt"):
        raise ComfyError("所选自动细化模型尚未配置")
    weights = Path(directory) / model
    if not weights.is_file():
        raise ComfyError(f"未安装自动细化检测权重：{model}")
    worker = Path(__file__).resolve().parent / "tools" / "comfy_detail_worker.py"
    env = {**os.environ, "YOLO_CONFIG_DIR": str(directory), "CUDA_VISIBLE_DEVICES": "-1"}
    try:
        result = subprocess.run(
            [python, "-B", str(worker), str(weights), str(confidence)], input=_decode(image),
            env=env, capture_output=True, check=True, timeout=90,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ComfyError(f"自动细化检测失败：{exc}") from exc


def detail_models() -> list[str]:
    python = _default_path("SD_STUDIO_COMFY_AUX_PYTHON", _AUX_PYTHON_DEFAULT)
    directory = _default_path("SD_STUDIO_COMFY_DETAIL_WEIGHTS", _RUNTIME / "detailer-weights")
    if not python.is_file():
        return []
    return [name for name in ("face_yolov8n.pt", "hand_yolov8n.pt") if (Path(directory) / name).is_file()]


def _asset(api: ComfyBackend, node: str, key: str, wanted: str) -> str:
    names = _object_options(api, node, key)
    matched = match_model_option(wanted, names)
    if matched:
        return matched
    raise ComfyError(f"ComfyUI 缺少资源或名字不唯一：{wanted}")


def _decode(value: str) -> bytes:
    return base64.b64decode(value.split(",", 1)[-1], validate=True)


def _upscaler(api: ComfyBackend, name: str, *, latent: bool = False) -> str:
    if latent and name in workflow.LATENT_RESIZERS:
        return name
    if name in ("Lanczos", "Nearest"):
        return name
    return _asset(api, "UpscaleModelLoader", "model_name", UPSCALER_ALIASES.get(name, name))


def _png(value: str, *, mask: bool = False, blur: float = 0, binary: bool = False) -> bytes:
    with Image.open(BytesIO(_decode(value))) as source:
        if mask:
            if "A" in source.getbands() and source.getchannel("A").getextrema()[0] < 255:
                im = source.getchannel("A")
            else:
                im = source.convert("L")
            if binary:
                im = im.point(lambda value: 255 if value >= 128 else 0)
            if blur:
                im = im.filter(ImageFilter.GaussianBlur(blur))
        else:
            im = source.convert("RGB")
        return _encode(im)


def _encode(image: Image.Image) -> bytes:
    buf = BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def _fill_from_surroundings(data: bytes, mask: bytes) -> bytes:
    with Image.open(BytesIO(data)) as source, Image.open(BytesIO(mask)) as selection:
        visible = Image.new("RGBa", source.size)
        visible.paste(source.convert("RGBa"), mask=ImageOps.invert(selection))
        filled = Image.new("RGBA", source.size)
        for radius, count in ((256, 1), (64, 1), (16, 2), (4, 4), (2, 2), (0, 1)):
            blurred = visible.filter(ImageFilter.GaussianBlur(radius)).convert("RGBA")
            for _ in range(count):
                filled.alpha_composite(blurred)
        return _encode(filled.convert("RGB"))


def _mask_crop(mask: Image.Image, padding: int) -> tuple[int, int, int, int]:
    box = mask.getbbox()
    if box is None:
        raise ComfyError("蒙版没有选中任何像素")
    left, top, right, bottom = box
    left, top = max(0, left - padding), max(0, top - padding)
    right, bottom = min(mask.width, right + padding), min(mask.height, bottom + padding)
    ratio = mask.width / mask.height
    width, height = right - left, bottom - top
    crop_width = min(mask.width, max(width, round(height * ratio)))
    crop_height = min(mask.height, max(height, round(width / ratio)))
    x = max(0, min(mask.width - crop_width, left - (crop_width - width) // 2))
    y = max(0, min(mask.height - crop_height, top - (crop_height - height) // 2))
    return x, y, x + crop_width, y + crop_height


def _inpaint_sampling_size(original_size: tuple[int, int],
                           crop_box: tuple[int, int, int, int], *, adaptive: bool,
                           alignment: int = 8) -> tuple[int, int]:
    width, height = original_size
    longest = max(width, height)
    crop_width, crop_height = crop_box[2] - crop_box[0], crop_box[3] - crop_box[1]
    # Anima Turbo comparison range; large masks and narrow crops keep the base image dimensions.
    if adaptive and 1024 < longest <= 1536 and max(crop_width, crop_height) <= 768:
        scaled_width = width * 1024 // longest // 8 * 8
        scaled_height = height * 1024 // longest // 8 * 8
        if min(scaled_width, scaled_height) >= 768:
            return scaled_width, scaled_height
    return width // alignment * alignment, height // alignment * alignment


def _aligned_input(data: bytes, *, padding: int = 0, alignment: int = 8) -> tuple[bytes, tuple[int, int]]:
    with Image.open(BytesIO(data)) as image:
        width, height = image.size
        target = tuple((side + alignment - 1) // alignment * alignment for side in (width, height))
        if (width, height) == target:
            return data, image.size
        canvas = Image.new(image.mode, target, padding)
        canvas.paste(image, (0, 0))
        return _encode(canvas), image.size


def _control_input(value: str, size: tuple[int, int], mode: str) -> bytes:
    with Image.open(BytesIO(_decode(value))) as source:
        image = source.convert("RGB")
    if image.size == size:
        return _encode(image)
    sampling = Image.Resampling.LANCZOS
    if mode == "Crop and Resize":
        out = ImageOps.fit(image, size, method=sampling)
    elif mode == "Resize and Fill":
        out = ImageOps.pad(image, size, method=sampling)
    elif mode == "Just Resize":
        out = image.resize(size, sampling)
    else:
        raise ComfyError(f"尚未迁移 ControlNet 缩放模式：{mode}")
    return _encode(out)


@contextmanager
def _operation():
    global _run
    with _lock:
        if _run:
            raise ComfyError("已有出图台任务正在调用 ComfyUI")
        _run = {"id": None, "canceled": Event(), "fraction": 0.0, "step": 0,
                "steps": 0, "progress_error": ""}
    try:
        yield
    finally:
        with _lock:
            _run = None


def _sampling_node_ids(graph: dict) -> set[str]:
    return {
        str(node_id)
        for node_id, node in (graph or {}).items()
        if isinstance(node, dict) and node.get("class_type") in _SAMPLING_CLASSES
    }


def _update_sampling_progress(state: dict, node_id: str, value, maximum) -> bool:
    sampling_nodes = state.get("sampling_nodes") or set()
    if not sampling_nodes or str(node_id) not in sampling_nodes:
        return False
    try:
        steps = int(maximum or 0)
        step = int(value or 0)
    except (TypeError, ValueError):
        return False
    if steps <= 0:
        return False
    with _lock:
        state.update(step=step, steps=steps, fraction=max(0.0, min(0.99, step / steps)))
    return True


def _apply_progress_event(state: dict, event: dict) -> bool:
    data = event.get("data") or {}
    prompt_id = str(data.get("prompt_id") or "")
    if prompt_id and prompt_id != state.get("id"):
        return False
    if event.get("type") == "progress_state":
        nodes = data.get("nodes") or {}
        candidates = [
            node for node in nodes.values()
            if isinstance(node, dict)
            and str(node.get("real_node_id") or node.get("node_id") or "")
            in (state.get("sampling_nodes") or set())
        ]
        changed = False
        for node in candidates:
            changed = _update_sampling_progress(
                state, str(node.get("real_node_id") or node.get("node_id") or ""),
                node.get("value"), node.get("max"),
            ) or changed
        return changed
    if event.get("type") == "progress":
        return _update_sampling_progress(
            state, str(data.get("node") or ""), data.get("value"), data.get("max"),
        )
    return False


def _set_progress_error(state: dict, exc: BaseException) -> None:
    with _lock:
        state["progress_error"] = f"{type(exc).__name__}: {exc}"


def _completed_event(state: dict, event: dict) -> bool:
    if event.get("type") != "executing":
        return False
    data = event.get("data") or {}
    prompt_id = data.get("prompt_id")
    if not prompt_id or "node" not in data or data["node"] is not None:
        return False
    with _lock:
        # Each workflow uses a distinct client_id; a cached completion event may arrive before the POST response.
        if state["id"] not in (None, prompt_id):
            return False
        state["completed"].set()
    return True


def _generate(api: ComfyBackend, graph: dict, output: str, timeout: float) -> str:
    with _lock:
        if _run is None:
            raise ComfyError("ComfyUI 任务未登记")
        state = _run
        canceled = state["canceled"]
        state["sampling_nodes"] = _sampling_node_ids(graph)
        completed = state["completed"] = Event()
    client_id = uuid4().hex
    ready, stopped = Event(), Event()
    watcher = Thread(target=_watch_progress, args=(api, client_id, state, ready, stopped), daemon=True)
    watcher.start()
    try:
        ready.wait(3)
        if canceled.is_set():
            raise ComfyError("ComfyUI 任务已取消")
        prompt_id = api.submit(graph, client_id=client_id)
        with _lock:
            state["id"] = prompt_id
            if canceled.is_set():
                api.cancel(prompt_id)
        image = api.wait_image(prompt_id, output, timeout=timeout, canceled=canceled, completed=completed)
        return base64.b64encode(image).decode("ascii")
    finally:
        stopped.set()
        watcher.join(timeout=1)
        with _lock:
            state["id"] = None


def _watch_progress(api: ComfyBackend, client_id: str, state: dict, ready: Event, stop: Event) -> None:
    try:
        import aiohttp
    except ImportError:
        aiohttp = None
    if aiohttp is not None:
        try:
            asyncio.run(_watch_progress_aiohttp(api, client_id, state, ready, stop, aiohttp))
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError, TypeError) as exc:
            _set_progress_error(state, exc)
        finally:
            ready.set()
        return

    try:
        from websockets.exceptions import WebSocketException
        from websockets.sync.client import connect
    except ImportError as exc:
        _set_progress_error(state, exc)
        ready.set()
        return

    try:
        address = api.base.replace("http://", "ws://", 1) + "/ws?clientId=" + client_id
        direct = {"proxy": None} if "proxy" in signature(connect).parameters else {}
        with connect(address, open_timeout=2, close_timeout=0.5, **direct) as conn:
            ready.set()
            while not stop.is_set():
                try:
                    message = conn.recv(timeout=0.5)
                except TimeoutError:
                    continue
                if isinstance(message, bytes):
                    _save_preview(message, state)
                    continue
                event = json.loads(message)
                if _completed_event(state, event):
                    break
                _apply_progress_event(state, event)
    except (OSError, RuntimeError, ValueError, TypeError, WebSocketException) as exc:
        # Results can still be fetched with history after disconnection; progress keeps the last real sampling event.
        _set_progress_error(state, exc)
    finally:
        ready.set()


async def _watch_progress_aiohttp(api: ComfyBackend, client_id: str, state: dict,
                                  ready: Event, stop: Event, aiohttp) -> None:
    """Prefer reusing the bundled ComfyUI aiohttp to prevent silently zeroed progress when clients lack websockets."""
    address = api.base.replace("http://", "ws://", 1) + "/ws?clientId=" + client_id
    async with aiohttp.ClientSession(trust_env=False) as session:
        async with session.ws_connect(address, timeout=2, heartbeat=30) as conn:
            ready.set()
            while not stop.is_set():
                try:
                    message = await conn.receive(timeout=0.5)
                except asyncio.TimeoutError:
                    continue
                if message.type == aiohttp.WSMsgType.BINARY:
                    _save_preview(message.data, state)
                    continue
                if message.type == aiohttp.WSMsgType.TEXT:
                    try:
                        event = json.loads(message.data)
                    except (TypeError, ValueError):
                        continue
                    if _completed_event(state, event):
                        break
                    _apply_progress_event(state, event)
                    continue
                if message.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED,
                                    aiohttp.WSMsgType.CLOSING, aiohttp.WSMsgType.ERROR):
                    break


def _save_preview(message: bytes, state: dict) -> None:
    if not 8 < len(message) <= 1024 * 1024:
        return
    kind = int.from_bytes(message[:4], "big")
    if kind == 1:
        data = message[8:]
    elif kind == 4:
        boundary = 8 + int.from_bytes(message[4:8], "big")
        if boundary >= len(message):
            return
        metadata = json.loads(message[8:boundary])
        with _lock:
            if metadata.get("prompt_id") != state["id"]:
                return
        data = message[boundary:]
    else:
        return
    try:
        with Image.open(BytesIO(data)) as opened:
            opened.thumbnail((512, 512))
            preview = base64.b64encode(_encode(opened)).decode("ascii")
    except (OSError, ValueError):
        return
    with _lock:
        state["preview"] = preview


def interrupt() -> dict:
    with _lock:
        if not _run:
            return {}
        if _run["id"]:
            _api().cancel(_run["id"])
        _run["canceled"].set()
    return {}


def release(*, timeout: float = 10) -> dict:
    _api()._request("/free", {"unload_models": True, "free_memory": True}, timeout=timeout)
    global _last_diffusion_model
    _last_diffusion_model = ""
    return {}


def progress(skip_current_image: bool = False) -> dict:
    with _lock:
        state = _run or {}
        return {"progress": state.get("fraction", 0.0), "eta_relative": 0.0,
                "current_image": None if skip_current_image else state.get("preview"),
                "state": {"job_count": int(bool(state)), "sampling_step": state.get("step", 0),
                          "sampling_steps": state.get("steps", 0)},
                "progress_error": state.get("progress_error", "")}


def diffusion(kind: str, p: dict, timeout: float) -> dict:
    with _operation():
        return _diffusion(kind, p, timeout)


def active_control_unit(unit: dict) -> bool:
    if not unit.get("enabled", True):
        return False
    weight = unit.get("weight")
    try:
        return weight in (None, "") or float(weight) != 0
    except (TypeError, ValueError):
        # Let existing request validation report the error instead of treating invalid weights as zero.
        return True


def _controls(api: ComfyBackend, units: list[dict], size: tuple[int, int],
              crop: tuple[tuple[int, int, int, int], tuple[int, int]] | None,
              architecture: str = "sdxl") -> tuple[workflow.Control, ...]:
    controls = []
    for unit in units:
        module = str(unit.get("module") or "none").casefold()
        image = unit["image"]["image"]
        if module in ("dw_openpose_full", "depth_anything_v2", *_EDGE_MODELS):
            resolution = int(unit.get("processor_res", -1))
            if resolution <= 0:
                resolution = min(size)
            if module == "dw_openpose_full":
                image = detect_pose(image, resolution, 180)["images"][0]
            elif module == "depth_anything_v2":
                config = _depth_config()
                if config is None:
                    raise ComfyError("ComfyUI 深度预处理环境尚未配置")
                image = _preprocess(config, image, resolution, 180, depth=True)["images"][0]
            else:
                config = _edge_config(module)
                if config is None:
                    raise ComfyError(f"ComfyUI 预处理环境尚未配置：{module}")
                image = _preprocess(config, image, resolution, 180, edge=module)["images"][0]
        elif module not in ("none", "tile_resample"):
            raise ComfyError("此 ControlNet 预处理器尚未迁移；可使用已处理的控制图")
        if unit.get("control_mode") not in (None, "", "Balanced") or unit.get("union_control_type"):
            raise ComfyError("此 ControlNet 控制模式尚未迁移")
        if architecture == "anima":
            asset = _asset(api, "ModelPatchLoader", "name", unit["model"])
            if Path(asset).name not in workflow.ANIMA_CONTROL_PATCHES.values():
                raise ComfyError("所选控制模型不兼容 Anima")
        else:
            asset = _asset(api, "ControlNetLoader", "control_net_name", unit["model"])
        data = _control_input(image, size, unit.get("resize_mode") or "Crop and Resize")
        if crop:
            box, target_size = crop
            with Image.open(BytesIO(data)) as control:
                data = _encode(control.crop(box).resize(target_size, Image.Resampling.LANCZOS))
        controls.append(workflow.Control(
            api.upload_png(data), asset, unit["weight"], unit["guidance_start"], unit["guidance_end"],
        ))
    return tuple(controls)


def _diffusion(kind: str, p: dict, timeout: float, *, adaptive_inpaint: bool = True) -> dict:
    api = _api()
    alwayson = p.get("alwayson_scripts") or {}
    unsupported = [key for key in alwayson if key.casefold() not in ("controlnet", "adetailer")]
    if unsupported:
        raise ComfyError("ComfyUI 尚未迁移这些扩展：" + "、".join(unsupported))
    if int(p.get("n_iter", 1)) != 1 or int(p.get("batch_size", 1)) != 1:
        raise ComfyError("ComfyUI 请求必须由出图台逐张排队")
    opts = p.get("override_settings") or {}
    checkpoint = opts.get("sd_model_checkpoint")
    if not checkpoint:
        raise ComfyError("ComfyUI 需要明确选择底模")
    if opts.get("CLIP_stop_at_last_layers", 1) != 1:
        raise ComfyError("ComfyUI 迁移模式尚未支持自定义 Clip skip")
    # Lazy runtime import avoids the resources to comfy_compat module initialization cycle.
    import resources
    capability = resources.checkpoint_capabilities(checkpoint)
    if not capability["supported"]:
        raise ComfyError(capability["unsupported_reason"])
    architecture = capability["workflow"]
    anima = architecture == "anima"
    moss = architecture == "moss_image"
    alignment = 16 if moss else 8
    loader, option = (("UNETLoader", "unet_name") if architecture in workflow.SPLIT_MODEL_FAMILIES
                      else ("CheckpointLoaderSimple", "ckpt_name"))
    model = _asset(api, loader, option, checkpoint)
    prompt = p.get("prompt", "")
    loras = []
    tags = generation_request.prompt_lora_tags(prompt)
    available_loras = _object_options(api, "LoraLoader", "lora_name") if tags else []
    for tag in tags:
        filename = match_model_option(tag["name"], available_loras)
        if not filename:
            raise ComfyError(f"ComfyUI 找不到或无法唯一识别 LoRA：{tag['name']}")
        te, unet = generation_request.effective_lora_weights(tag)
        loras.append(workflow.Lora(filename, unet, te))
    control_units = [unit for unit in (alwayson.get("ControlNet") or {}).get("args", [])
                     if active_control_unit(unit)]
    if architecture == "anima" and len(control_units) > 1:
        raise ComfyError("Anima 每次支持一个 ControlNet 控制")
    if moss and control_units:
        raise ComfyError("MOSS-Image 工作流不支持现有 ControlNet 控制")
    control_size = (p["width"], p["height"])
    seed = int(p.get("seed", -1))
    if seed < 0:
        seed = randbits(32)
    common = dict(
        architecture=architecture, checkpoint=model,
        prompt=generation_request.strip_lora_tokens(prompt),
        negative=p.get("negative_prompt", ""), seed=seed, steps=p["steps"], cfg=p["cfg_scale"],
        sampler=sampler_name(p["sampler_name"]),
        scheduler=scheduler_name(p.get("scheduler") or "Automatic"),
        loras=tuple(loras),
    )
    if moss:
        for argument, node, field, names in (
            ("text_encoder", "CLIPLoader", "clip_name", workflow.MOSS_ENCODERS),
            ("vae_name", "VAELoader", "vae_name", workflow.MOSS_VAES),
        ):
            options = _object_options(api, node, field)
            match = next((matched for name in names if (matched := match_model_option(name, options))), "")
            if not match:
                raise ComfyError("MOSS-Image 缺少 " + " / ".join(names))
            common[argument] = match
    composite = None
    unpadded_size = None
    if kind == "img2img":
        mask = None
        control_crop = None
        fill_image = None
        fill = p.get("inpainting_fill", 1)
        data = _png(p["init_images"][0])
        if p.get("mask"):
            if fill not in (0, 1, 2, 3):
                raise ComfyError("遮罩填充模式不合法")
            raw_mask = _png(p["mask"], mask=True, blur=float(p.get("mask_blur_x", 0)),
                            binary=bool(p.get("mask_round")))
            if p.get("inpaint_full_res"):
                with Image.open(BytesIO(data)) as original, Image.open(BytesIO(raw_mask)) as original_mask:
                    box = _mask_crop(original_mask, int(p["inpaint_full_res_padding"]))
                    adaptive = (adaptive_inpaint and anima and _model_stem(model) == _model_stem(workflow.ANIMA_TURBO)
                                and fill == 1 and p["denoising_strength"] <= 0.5)
                    size = _inpaint_sampling_size(original.size, box, adaptive=adaptive, alignment=alignment)
                    if min(size) <= 0:
                        raise ComfyError("底图太小，无法编码")
                    data = _encode(original.crop(box).resize(size, Image.Resampling.LANCZOS))
                    # Compose only once; the node generates the crop region and the mask on the old size controls paste-back opacity.
                    raw_mask = _encode(original_mask.crop(box).resize(size, Image.Resampling.LANCZOS))
                    composite = (original.copy(), original_mask.crop(box), box)
                    control_size = original.size
                    control_crop = (box, size)
            if composite is None:
                raw_mask, _ = _aligned_input(raw_mask, alignment=alignment)
            mask = api.upload_png(raw_mask)
        if composite is None:
            data, unpadded_size = _aligned_input(data, alignment=alignment)
        if mask and fill == 0:
            fill_image = api.upload_png(_fill_from_surroundings(data, raw_mask))
        source = api.upload_png(data)
        graph, output = workflow.img2img(
            **common, image_name=source, mask_name=mask, denoise=p["denoising_strength"],
            composite_mask=composite is None,
            controls=_controls(api, control_units, control_size, control_crop, architecture),
            fill_image_name=fill_image, mask_fill=fill,
        )
    else:
        hires = None
        if p.get("enable_hr"):
            scale = p["hr_scale"]
            hires = workflow.HighRes(
                int(p["width"] * scale) // alignment * alignment,
                int(p["height"] * scale) // alignment * alignment,
                p["hr_second_pass_steps"] or p["steps"], p["denoising_strength"],
                _upscaler(api, p["hr_upscaler"], latent=True),
            )
        graph, output = workflow.txt2img(
            **common, width=p["width"], height=p["height"], hires=hires,
            controls=_controls(api, control_units, control_size, None, architecture),
        )
    global _last_diffusion_model
    if _last_diffusion_model and _last_diffusion_model != model:
        try:
            api._request("/free", {"unload_models": True, "free_memory": True})
        except Exception:
            pass
    image = _generate(api, graph, output, timeout)
    _last_diffusion_model = model
    if composite:
        original, mask, box = composite
        with Image.open(BytesIO(_decode(image))) as patch:
            original.paste(patch.resize(mask.size, Image.Resampling.LANCZOS), box[:2], mask)
        image = base64.b64encode(_encode(original)).decode("ascii")
    elif unpadded_size:
        with Image.open(BytesIO(_decode(image))) as generated:
            if generated.size != unpadded_size:
                cropped = generated.crop((0, 0, *unpadded_size))
                image = base64.b64encode(_encode(cropped)).decode("ascii")
    detailer = next((value.get("args", []) for key, value in alwayson.items()
                     if key.casefold() == "adetailer"), [])
    if detailer and detailer[0]:
        image = _refine(image, p, seed, detailer[2:], timeout)
    return {"images": [image], "info": json.dumps({"seed": seed, "all_seeds": [seed]})}


def _refine(image: str, request: dict, seed: int, units: list[dict], timeout: float) -> str:
    for unit in units:
        boxes = _detail_boxes(image, unit["ad_model"], unit["ad_confidence"])
        if not boxes:
            continue
        with Image.open(BytesIO(_decode(image))) as source:
            size = source.size
        if unit.get("ad_mask_merge_invert") == "Merge":
            groups = [boxes]
        else:
            groups = [[box] for box in boxes]
        for group in groups:
            mask = Image.new("L", size)
            drawing = ImageDraw.Draw(mask)
            for box in group:
                drawing.rectangle(tuple(map(round, box)), fill=255)
            dilate = int(unit.get("ad_dilate_erode") or 0)
            if dilate > 0:
                mask = mask.filter(ImageFilter.MaxFilter(dilate * 2 + 1))
            if mask.getbbox() is None:
                continue
            stage = {
                **request, "alwayson_scripts": {}, "init_images": [image], "seed": seed,
                "prompt": unit.get("ad_prompt") or request["prompt"],
                "negative_prompt": unit.get("ad_negative_prompt") or request["negative_prompt"],
                "mask": base64.b64encode(_encode(mask)).decode("ascii"),
                "denoising_strength": unit["ad_denoising_strength"],
                "mask_blur_x": unit.get("ad_mask_blur", 4), "inpaint_full_res": True,
                "inpaint_full_res_padding": unit["ad_inpaint_only_masked_padding"],
                "inpainting_fill": 1,
            }
            image = _diffusion("img2img", stage, timeout, adaptive_inpaint=False)["images"][0]
    return image


def available_moss_encoder(api: ComfyBackend | None = None) -> str:
    """Return the installed ComfyUI MOSS or Qwen3.5 text encoder filenames, or an empty string if missing."""
    client = api or _api()
    options = _object_options(client, "CLIPLoader", "clip_name")
    for name in workflow.MOSS_ENCODERS:
        matched = match_model_option(name, options)
        if matched:
            return matched
    return ""


def generate_text(
    *, prompt: str, system_prompt: str = "", image_bytes: bytes | None = None,
    max_length: int = 1024, seed: int = 42, temperature: float = 0.65,
    timeout: float = 180,
) -> str:
    """Run text and multimodal generation through ComfyUI built-in Qwen3.5-9B with TextGenerateV2."""
    api = _api()
    encoder = available_moss_encoder(api)
    if not encoder:
        raise ComfyError("未找到 Qwen3.5 文本编码器（需要安装 " + " / ".join(workflow.MOSS_ENCODERS) + "）")
    image_name = ""
    if image_bytes:
        # Convert to PNG and cap the longest side at 768px to speed up Qwen3.5-VL encoding without extra VRAM.
        with Image.open(BytesIO(image_bytes)) as opened:
            img = opened.convert("RGB")
            if max(img.size) > 768:
                img.thumbnail((768, 768), Image.Resampling.LANCZOS)
            image_name = api.upload_png(_encode(img))
    graph, output = workflow.text_generate(
        text_encoder=encoder,
        prompt=prompt,
        system_prompt=system_prompt,
        image_name=image_name,
        max_length=max_length,
        seed=seed,
        temperature=temperature,
        thinking=False,
    )
    prompt_id = api.submit(graph, client_id=uuid4().hex)
    try:
        return api.wait_text(prompt_id, output, timeout=timeout)
    finally:
        # Release TextGenerateV2 KV and execution caches while keeping loaded Qwen3.5 weights for the following image generation.
        try:
            api._request("/free", {"unload_models": False, "free_memory": True})
        except Exception:
            pass


def extras(p: dict, timeout: float) -> dict:
    with _operation():
        return _extras(p, timeout)


def _extras(p: dict, timeout: float) -> dict:
    if p.get("gfpgan_visibility"):
        raise ComfyError("GFPGAN 后处理尚未迁移")
    api = _api()
    model = _upscaler(api, p["upscaler_1"])
    visibility = float(p.get("extras_upscaler_2_visibility") or 0)
    second_name = p.get("upscaler_2")
    second = _upscaler(api, second_name) if visibility > 0 and second_name not in (None, "", "None") else ""
    data = _png(p["image"])
    restore = float(p.get("codeformer_visibility") or 0)
    fidelity = float(p.get("codeformer_weight", 0.5))
    if restore and not p.get("upscale_first"):
        data = _restore_faces(data, fidelity, restore)
    with Image.open(BytesIO(data)) as image:
        width, height = image.size
    if p["resize_mode"] == 1:
        width, height = p["upscaling_resize_w"], p["upscaling_resize_h"]
    else:
        width, height = int(width * p["upscaling_resize"]), int(height * p["upscaling_resize"])
    graph, output = workflow.upscale(
        image_name=api.upload_png(data), model=model, width=width, height=height,
        second=second, visibility=visibility,
    )
    result = _generate(api, graph, output, timeout)
    if restore and p.get("upscale_first"):
        result = base64.b64encode(_restore_faces(_decode(result), fidelity, restore)).decode("ascii")
    return {"image": result}


def _face_restoration_weights() -> Path:
    return _default_path("SD_STUDIO_COMFY_RESTORE_WEIGHTS", _RUNTIME / "face-restoration-weights")


def face_restoration_available() -> bool:
    weights = _face_restoration_weights()
    return all((weights / file).is_file() for file in (
        "codeformer.pth", "detection_Resnet50_Final.pth", "parsing_parsenet.pth",
    ))


def _restore_faces(data: bytes, fidelity: float, visibility: float) -> bytes:
    python = _default_path("SD_STUDIO_COMFY_AUX_PYTHON", _AUX_PYTHON_DEFAULT)
    weights = _face_restoration_weights()
    if not face_restoration_available():
        raise ComfyError("CodeFormer 修复权重尚未安装")
    script = Path(__file__).resolve().parent / "tools" / "comfy_face_restore_worker.py"
    try:
        result = subprocess.run(
            [str(python), "-B", str(script), str(weights), str(fidelity), str(visibility)],
            input=data, capture_output=True, check=True, timeout=180,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        with Image.open(BytesIO(result.stdout)) as image:
            image.verify()
        return result.stdout
    except subprocess.CalledProcessError as exc:
        message = (exc.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        raise ComfyError(f"CodeFormer 修复失败：{message[-1] if message else exc.returncode}") from exc
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ComfyError(f"CodeFormer 修复失败：{exc}") from exc
