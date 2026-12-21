"""生成参数校验与 GPU 串行；不读取设置、不触碰服务。

这里只做「非法参数」校验（非有限数、非整数、负数等），不再对生成尺寸、
Hires 目标尺寸或独立放大尺寸设本机显存预算，也不再自动缩小底图 ——
尺寸由用户/调用方决定，资源不足时由 guard/jobs 明确暂停或报错。
"""
from __future__ import annotations

import math
import os
import threading
from contextlib import contextmanager
from io import BytesIO

# 只挡「明显写错」的非法值（负宽、NaN/Infinity、bool、非整数），不是显存预算，
# 也不用来缩小用户请求的尺寸，更不额外发明一组边长/总像素上限。
# 真实可画尺寸由后端与显存决定。
_gpu_lock = threading.RLock()

# 生产默认与既有客户端共用同一命名互斥。测试可用环境变量换成一次性名字，
# 避免历史测试进程/别的账户留下的同名对象 ACL 让整组测试误报“创建失败”。
GPU_MUTEX_NAME = (os.environ.get("SD_CLIENT_GPU_MUTEX")
                  or "Local\\SDClientGenerationSafety-v1")


def battery_status() -> dict:
    """读取出图电脑的实时电量；不依赖浏览器或手机的 Battery API。"""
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
    # 接通外部电源即放行，包括充满/暂停充电；不依赖电池电量是否可读。
    if status.ac == 1:
        return {"present": None if status.flags == 255 else not bool(status.flags & 128),
                "percent": int(status.percent) if status.percent <= 100 else None,
                "plugged": True}
    # 255 表示状态未知，不能用其 0x80 位推断为无电池。
    if status.flags == 255:
        raise RuntimeError("电池状态未知")
    if status.flags & 128:
        return {"present": False, "percent": None, "plugged": status.ac == 1}
    if not 0 <= status.percent <= 100:
        raise RuntimeError("剩余电量未知")
    return {"present": True, "percent": int(status.percent), "plugged": status.ac == 1}


def require_battery() -> dict:
    """接电放行；仅未接电且低于20%拦截，无法确认供电状态时报错。"""
    try:
        status = battery_status()
    except Exception as exc:
        raise ValueError(f"无法确认电脑剩余电量，已禁止出图：{exc}") from exc
    if not status.get("plugged") and status["present"] and status["percent"] < 20:
        raise ValueError(f"电脑未充电且剩余电量 {status['percent']}%，低于20%，已禁止出图；请接通电源或充电至20%后重试")
    return status


def number(value, name: str, low: float, high: float, *, integer=False):
    """拒绝 NaN/Infinity、bool、非整数及越界值，避免静默截断。"""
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
    """只校验有限正整数，不设显存预算、不缩小、不对齐、不设任意上限。"""
    w = number(width, "宽度", 1, math.inf, integer=True)
    h = number(height, "高度", 1, math.inf, integer=True)
    return w, h


def fit_size(width: int, height: int) -> tuple[int, int]:
    """原样返回尺寸；保留函数只为兼容旧调用点，不做任何缩放与对齐。"""
    if isinstance(width, bool) or isinstance(height, bool):
        raise ValueError("尺寸必须是整数")
    if not isinstance(width, int) or not isinstance(height, int):
        raise ValueError("尺寸必须是整数")
    return dimensions(width, height)


def prepare_source(raw: bytes, mask: bytes | None = None):
    """原尺寸解码底图/蒙版，只做格式与正整数校验，不缩放、不改像素。

    返回 (原底图字节, 蒙版字节或 None, 尺寸, 原尺寸)：尺寸始终等于原尺寸，
    蒙版/alpha 与底图同尺寸时逐像素保留；上游原始文件不会被改写。
    """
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
    """在入队与最终 payload 构建前执行，所有入口共用同一套非法参数校验。"""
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
            # 只保留 UI 原有的倍率范围，不再对最终目标尺寸设预算。
            scale = number(hires.get("scale", 1.5), "Hires 倍率", 1, 4)
            w, h = dimensions(out.get("width", 832), out.get("height", 1216))
            dimensions(math.ceil(w * scale), math.ceil(h * scale))
            hires["scale"] = scale
            hires["steps"] = number(hires.get("steps", 0), "Hires 步数", 0, 100, integer=True)
            hires["denoise"] = number(hires.get("denoise", 0.3), "Hires 重绘幅度", 0, 1)
            # jobs 按种子逐张执行，每次后端请求仍然只有一张。
            out["hires"] = hires
    elif kind == "upscale":
        out["resize"] = number(out.get("resize", 2), "放大倍率", 1, 4)
        for key in ("codeformer", "codeformer_weight", "upscaler_2_visibility"):
            if key in out:
                out[key] = number(out[key], key, 0, 1)
        # 独立放大不再设 4 MP / 3072 预算：4x 目标尺寸原样交给后端。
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
    """本进程线程互斥 + Windows 会话命名互斥；只约束使用本适配层的调用。"""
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
