"""Validate generation parameters and serialize GPU use without reading settings or touching services; only check illegal values such as non-finite, non-integer, or negative numbers, with no local VRAM budget or automatic downscaling, leaving sizing to callers and failing or pausing explicitly in guard/jobs when resources are insufficient."""
from __future__ import annotations

import math
import os
import threading
from contextlib import contextmanager
from io import BytesIO

# Rejects only clearly invalid values such as negative width, NaN/Infinity, bool, and non-integers; this is not a VRAM budget, does not shrink requested sizes, and invents no extra edge or total-pixel caps because the backend and VRAM determine the real drawable size.
_gpu_lock = threading.RLock()

# Production defaults share one named mutex with existing clients; tests can override it via an environment variable to a one-off name, preventing stale same-name object ACLs from test processes or other accounts from causing false creation failures.
GPU_MUTEX_NAME = (os.environ.get("SD_CLIENT_GPU_MUTEX")
                  or "Local\\SDClientGenerationSafety-v1")


def battery_status() -> dict:
    """Read the live battery level of the generation PC without relying on browser or phone Battery APIs."""
    import ctypes
    from ctypes import wintypes

    class PowerStatus(ctypes.Structure):
        _fields_ = [("ac", ctypes.c_ubyte), ("flags", ctypes.c_ubyte),
                    ("percent", ctypes.c_ubyte), ("reserved", ctypes.c_ubyte),
                    ("life", wintypes.DWORD), ("full_life", wintypes.DWORD)]

    status = PowerStatus()
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    read = kernel.GetSystemPowerStatus
    read.argtypes = [ctypes.POINTER(PowerStatus)]
    read.restype = wintypes.BOOL
    if not read(ctypes.byref(status)):
        raise OSError(ctypes.get_last_error(), "GetSystemPowerStatus 失败")
    # Allow generation when external power is connected, including full or paused charging, without depending on readable battery level.
    if status.ac == 1:
        return {"present": None if status.flags == 255 else not bool(status.flags & 128),
                "percent": int(status.percent) if status.percent <= 100 else None,
                "plugged": True}
    # Status 255 means unknown and its 0x80 bit cannot be used to infer no battery.
    if status.flags == 255:
        raise RuntimeError("电池状态未知")
    if status.flags & 128:
        return {"present": False, "percent": None, "plugged": status.ac == 1}
    if not 0 <= status.percent <= 100:
        raise RuntimeError("剩余电量未知")
    return {"present": True, "percent": int(status.percent), "plugged": status.ac == 1}


def require_battery() -> dict:
    """Allow charging when plugged in, block only when unplugged and below 20 percent, and error when power status cannot be confirmed."""
    try:
        status = battery_status()
    except Exception as exc:
        raise ValueError(f"无法确认电脑剩余电量，已禁止出图：{exc}") from exc
    if not status.get("plugged") and status["present"] and status["percent"] < 20:
        raise ValueError(f"电脑未充电且剩余电量 {status['percent']}%，低于20%，已禁止出图；请接通电源或充电至20%后重试")
    return status


def number(value, name: str, low: float, high: float, *, integer=False):
    """Rejects NaN, Infinity, boolean, non-integer, and out-of-range values to prevent silent truncation."""
    try:
        n = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{name} 必须是有限数字") from None
    if isinstance(value, bool) or not math.isfinite(n) or not low <= n <= high:
        raise ValueError(f"{name} 必须是 {low:g}～{high:g} 的有限数字")
    if integer and not n.is_integer():
        raise ValueError(f"{name} 必须是整数")
    return int(n) if integer else n


def dimensions(width, height, *, extras=False) -> tuple[int, int]:
    """Validate only finite positive integers with no VRAM budget, downscaling, alignment, or arbitrary upper limit."""
    w = number(width, "宽度", 1, math.inf, integer=True)
    h = number(height, "高度", 1, math.inf, integer=True)
    return w, h


def fit_size(width: int, height: int) -> tuple[int, int]:
    """Return dimensions unchanged, keeping the function only for compatibility with old call sites and performing no scaling or alignment."""
    if isinstance(width, bool) or isinstance(height, bool):
        raise ValueError("尺寸必须是整数")
    if not isinstance(width, int) or not isinstance(height, int):
        raise ValueError("尺寸必须是整数")
    return dimensions(width, height)


def prepare_source(raw: bytes, mask: bytes | None = None):
    """Decode the base image and mask at original size with only format and positive integer checks and no scaling or pixel changes; return original base bytes, optional mask bytes, size and original size, preserving per-pixel masks or alpha at matching size without modifying upstream files."""
    from PIL import Image
    with Image.open(BytesIO(raw)) as opened:
        original = opened.size
        width, height = fit_size(int(original[0]), int(original[1]))
        size = (width, height)
    if mask is None:
        return raw, None, size, original
    with Image.open(BytesIO(mask)) as opened:
        mw, mh = opened.size
        dimensions(int(mw), int(mh))
    return raw, mask, size, original


def validate_params(kind: str, params: dict) -> dict:
    """Runs before queueing and final payload construction so all entry points share one invalid-parameter validation path."""
    out = dict(params)
    if kind in ("txt2img", "img2img"):
        for key, low, high, integer in (
            ("steps", 1, 100, True), ("cfg", 0, 30, False),
            ("seed", -1, 2**53 - 1, True), ("batch_count", 1, 8, True),
            ("denoise", 0, 1, False), ("mask_blur", 0, 64, True),
            ("inpaint_full_res_padding", 0, 256, True), ("inpainting_fill", 0, 3, True),
        ):
            if key in out:
                out[key] = number(out[key], key, low, high, integer=integer)
        if "width" in out or "height" in out:
            out["width"], out["height"] = dimensions(out.get("width"), out.get("height"))
        for lora in out.get("loras") or []:
            number(lora.get("weight", 1), "LoRA 权重", -4, 4)
            for key in ("unet_weight", "te_weight"):
                if lora.get(key) is not None:
                    number(lora[key], "LoRA " + key, -4, 4)
        hires = out.get("hires")
        if hires:
            if not isinstance(hires, dict):
                raise ValueError("hires 必须是参数对象")
            hires = dict(hires)
            # Keep only the original UI magnification range and do not budget the final target size.
            scale = number(hires.get("scale", 1.5), "Hires 倍率", 1, 4)
            w, h = dimensions(out.get("width", 832), out.get("height", 1216))
            dimensions(math.ceil(w * scale), math.ceil(h * scale))
            hires["scale"] = scale
            hires["steps"] = number(hires.get("steps", 0), "Hires 步数", 0, 100, integer=True)
            hires["denoise"] = number(hires.get("denoise", 0.3), "Hires 重绘幅度", 0, 1)
            # jobs runs one image per seed and each backend request still sends only one image.
            out["hires"] = hires
    elif kind == "upscale":
        out["resize"] = number(out.get("resize", 2), "放大倍率", 1, 4)
        for key in ("codeformer", "codeformer_weight", "upscaler_2_visibility"):
            if key in out:
                out[key] = number(out[key], key, 0, 1)
        # Standalone upscaling no longer applies a 4 MP or 3072 budget and passes the 4x target size unchanged to the backend.
    else:
        raise ValueError(f"未知生成类型：{kind}")
    return out


def is_memory_failure(exc: BaseException) -> bool:
    text = str(exc).lower()
    return isinstance(exc, MemoryError) or any(s in text for s in (
        "out of memory", "outofmemory", "memoryerror", "not enough memory",
        "paging file", "页面文件太小", "winerror 1455", "bad allocation",
    ))


@contextmanager
def gpu_slot(*, wait_for_slot: bool = True):
    """Use an in-process thread mutex plus a Windows session named mutex, constraining only callers using this adapter layer."""
    if not _gpu_lock.acquire(blocking=wait_for_slot):
        raise TimeoutError("GPU 正忙，请稍后重试")
    try:
        handle = None
        kernel = None
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
            kernel.CreateMutexW.restype = wintypes.HANDLE
            kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            kernel.WaitForSingleObject.restype = wintypes.DWORD
            kernel.ReleaseMutex.argtypes = [wintypes.HANDLE]
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            handle = kernel.CreateMutexW(None, False, GPU_MUTEX_NAME)
            if not handle:
                error = ctypes.get_last_error()
                raise RuntimeError(f"无法创建 GPU 互斥（WinError {error}），已停止派发")
            wait = kernel.WaitForSingleObject(handle, 300000 if wait_for_slot else 0)
            if wait not in (0, 0x80):
                kernel.CloseHandle(handle)
                if not wait_for_slot:
                    raise TimeoutError("GPU 正忙，请稍后重试")
                raise RuntimeError("GPU 被其他客户端占用超过 300 秒，已停止本次请求")
        try:
            yield
        finally:
            if handle is not None:
                kernel.ReleaseMutex(handle)
                kernel.CloseHandle(handle)
    finally:
        _gpu_lock.release()
