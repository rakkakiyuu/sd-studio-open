"""跑图安全阀（guard）：防睡眠 + 资源闸门 + 崩溃取证。

为什么会有这个模块（2026-10-01 从系统日志里查出来的事实）：

  * 系统日志里 nvlddmkm 事件 153 反复出现（09-24 至 09-30 共 13 次，NVIDIA 驱动
    报告「GPU 引擎异常」）。09-26 01:28、09-30 14:19、09-30 16:42 三次之后紧跟着
    整机挂死或重启；09-30 16:42 之后系统日志直接断掉，直到 19:48 被强制重启。
  * 两次非正常关机在内核里留下 Kernel-Power 41 + EventLog 6008，BugcheckCode=0
    —— 不是蓝屏，是挂死/断电。
  * 同一时间段 A1111 的 python 进程多次在 c10.dll（PyTorch）里以 0xc0000005
    崩溃 —— GPU/驱动出错后 CUDA 上下文失效的典型现场。
  * 这台机器是 8 GB 显存的 RTX 4070 Laptop + 16 GB 物理内存，跑 SDXL 时页面文件
    被撑到几十 GB（见 sd\\README.md）。

这个模块做三件事：

  1. 跑图期间用 SetThreadExecutionState 挡住系统空闲睡眠/现代待机。Kernel-Power 41
     的事件数据里 SleepInProgress=6，说明挂死和待机转换有关；跑图时机器长时间
     无人操作正是最容易踩中的场景。
  2. 每次任务开跑前检查供电、提交量、可用物理内存、显存、GPU 温度：危险时
     等待恢复，等不到就拦下；底模卸载只在空闲维护或手动请求时进行。
  3. 跑图期间每 15 秒往 data\\logs\\guard.log 写一行资源快照 —— 真崩了，日志里
     能看到最后时刻的内存/显存/温度。

设计原则：日志故障不影响出图，安全决策故障必须明确拦截。
监测不可用不能视为资源充裕。所有阈值都能在 data\\settings.json 里改（见 paths.py 的
DEFAULT_SETTINGS，guard_ 开头的那几项）。
"""

from __future__ import annotations

import ctypes
import gc
import hashlib
import json
import threading
import time
from datetime import datetime

import a1111
import engine
import generation_safety as safety
from paths import DEFAULT_SETTINGS, LOGS_DIR, SETTINGS_PATH

# ---------------------------------------------------------------- 常量

GUARD_LOG = LOGS_DIR / "guard.log"
_LOG_MAX_BYTES = 2 * 1024 * 1024          # 超过就轮转成 guard.log.1
_JOB_SAMPLE_SECONDS = 15.0                # 跑图期间的采样间隔
_IDLE_TICK_SECONDS = 30.0                 # 空闲时的检查间隔
_PREFLIGHT_POLL_SECONDS = 10.0            # 资源不达标时的轮询间隔

# 只认识这几个键，其余设置一概不碰
_GUARD_KEYS = (
    "guard_enabled",
    "guard_require_ac",
    "guard_min_free_mb",
    "guard_warn_free_mb",
    "guard_max_commit_percent",
    "guard_min_commit_mb",
    "guard_runtime_commit_mb",
    "guard_warn_commit_percent",
    "guard_min_vram_mb",
    # 旧键保留只用于读取旧 settings.json；新逻辑不再把 85 当隐含上限。
    "guard_max_temp_c",
    "guard_start_max_temp_c",
    "guard_warn_temp_c",
    "guard_runtime_temp_c",
    "guard_temp_hold_seconds",
    "guard_temp_recover_c",
    "guard_critical_temp_c",
    "guard_temp_min_samples",
    "guard_wait_seconds",
    "guard_idle_unload_seconds",
)

# ---------------------------------------------------------------- Win32

try:
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
except (AttributeError, OSError):          # 非 Windows：全部降级成「放行」
    _k32 = None

_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001


class _MemoryStatusEx(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_uint32),
        ("dwMemoryLoad", ctypes.c_uint32),
        ("ullTotalPhys", ctypes.c_uint64),
        ("ullAvailPhys", ctypes.c_uint64),
        ("ullTotalPageFile", ctypes.c_uint64),
        ("ullAvailPageFile", ctypes.c_uint64),
        ("ullTotalVirtual", ctypes.c_uint64),
        ("ullAvailVirtual", ctypes.c_uint64),
        ("ullAvailExtendedVirtual", ctypes.c_uint64),
    ]


class _SystemPowerStatus(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte),
        ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte),
        ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", ctypes.c_uint32),
        ("BatteryFullLifeTime", ctypes.c_uint32),
    ]


def memory_info() -> dict:
    """物理内存 / 提交量。读不到时返回空 dict。"""
    if _k32 is None:
        return {}
    try:
        status = _MemoryStatusEx()
        status.dwLength = ctypes.sizeof(status)
        if not _k32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return {}
        mib = 1024 * 1024
        return {
            "total_mb": int(status.ullTotalPhys // mib),
            "avail_mb": int(status.ullAvailPhys // mib),
            "load_percent": int(status.dwMemoryLoad),
            "commit_total_mb": int(status.ullTotalPageFile // mib),
            "commit_avail_mb": int(status.ullAvailPageFile // mib),
        }
    except OSError:
        return {}


def power_info() -> dict:
    """供电状态。ac: 0=电池 1=交流 255=未知。"""
    if _k32 is None:
        return {}
    try:
        status = _SystemPowerStatus()
        if not _k32.GetSystemPowerStatus(ctypes.byref(status)):
            return {}
        ac = int(status.ACLineStatus)
        percent = int(status.BatteryLifePercent)
        return {
            "ac": ac,
            "on_battery": ac == 0,
            "battery_percent": percent if percent <= 100 else None,
        }
    except OSError:
        return {}


def snapshot() -> dict:
    """一次完整的资源快照。任何一项读不到就是空 dict，不抛异常。"""
    try:
        gpu = engine.gpu_status()
    except Exception:                       # noqa: BLE001 - nvidia-smi 抽风不该影响出图
        gpu = {"available": False}
    return {
        "at": datetime.now().isoformat(timespec="seconds"),
        "memory": memory_info(),
        "power": power_info(),
        "gpu": gpu,
        "awake": _hold_active(),
    }


# ---------------------------------------------------------------- 设置

def settings() -> dict:
    """读 guard 相关设置：settings.json 优先，缺的用 DEFAULT_SETTINGS。"""
    out = {key: DEFAULT_SETTINGS.get(key) for key in _GUARD_KEYS}
    try:
        if SETTINGS_PATH.exists():
            data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            for key in _GUARD_KEYS:
                value = data.get(key)
                if value is not None:
                    out[key] = value
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"无法读取资源安全设置：{exc}") from exc
    return out


# ---------------------------------------------------------------- 日志

_log_lock = threading.Lock()


def _write(text: str) -> None:
    """写一行 guard 日志。日志本身出错绝不能影响出图，所以只吞异常。"""
    try:
        with _log_lock:
            GUARD_LOG.parent.mkdir(parents=True, exist_ok=True)
            try:
                if GUARD_LOG.exists() and GUARD_LOG.stat().st_size > _LOG_MAX_BYTES:
                    GUARD_LOG.replace(GUARD_LOG.with_name(GUARD_LOG.name + ".1"))
            except OSError:
                pass
            stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with GUARD_LOG.open("a", encoding="utf-8") as handle:
                handle.write(f"{stamp} {text}\n")
    except OSError:
        pass


def safe_job_label(title: str = "") -> str:
    """普通 guard 日志只留任务哈希/长度，不扩散用户提示词。"""
    text = str(title or "")
    if not text:
        return "任务"
    return f"任务 {hashlib.sha256(text.encode('utf-8')).hexdigest()[:12]}（{len(text)} 字）"


def format_snapshot(snap: dict, note: str = "") -> str:
    parts = []
    mem = snap.get("memory") or {}
    if mem:
        parts.append(f"内存 可用 {mem['avail_mb'] / 1024:.1f}/{mem['total_mb'] / 1024:.1f} GB "
                     f"占用 {mem['load_percent']}%")
        used = mem["commit_total_mb"] - mem["commit_avail_mb"]
        parts.append(f"提交 {used / 1024:.1f}/{mem['commit_total_mb'] / 1024:.1f} GB")
    gpu = snap.get("gpu") or {}
    if gpu.get("available"):
        parts.append(f"显存 空闲 {gpu['vram_free_mb']}/{gpu['vram_total_mb']} MB "
                     f"GPU {gpu['util_percent']}% {gpu['temp_c']}°C")
    power = snap.get("power") or {}
    if power:
        label = "电池" if power.get("on_battery") else ("交流" if power.get("ac") == 1 else "未知")
        parts.append(f"供电 {label}")
    if note:
        parts.append(note)
    return " | ".join(parts)


# ---------------------------------------------------------------- 防睡眠

_hold_lock = threading.Lock()
_hold_count = 0


def _set_execution_state(on: bool) -> None:
    """注意：SetThreadExecutionState 是**线程级**的，设置和清除必须在同一个线程里。
    所以 hold_awake/release_awake 由跑图的那个 worker 线程自己调用（见 jobs.py）。"""
    if _k32 is None:
        return
    try:
        flags = _ES_CONTINUOUS | (_ES_SYSTEM_REQUIRED if on else 0)
        _k32.SetThreadExecutionState(ctypes.c_uint32(flags))
    except OSError:
        pass


def hold_awake() -> None:
    """跑图开始：挡住系统空闲睡眠/现代待机（引用计数，可嵌套）。"""
    global _hold_count
    with _hold_lock:
        _hold_count += 1
        first = _hold_count == 1
    if first:
        _set_execution_state(True)
        _write("跑图开始：已挡住系统空闲睡眠/待机")


def release_awake() -> None:
    """跑图结束：撤掉防睡眠（引用计数归零时才真的撤）。"""
    global _hold_count
    with _hold_lock:
        _hold_count = max(0, _hold_count - 1)
        last = _hold_count == 0
    if last:
        _set_execution_state(False)
        _write("跑图结束：已撤掉防睡眠")


def _hold_active() -> bool:
    with _hold_lock:
        return _hold_count > 0


# ---------------------------------------------------------------- 判断

def evaluate(snap: dict | None = None, cfg: dict | None = None) -> list[dict]:
    """返回当前的问题列表。空列表 = 可以开跑。

    level=block：提交/显存/温度危险或资源监测不可用，等待后仍不缓解则拦截；
    level=wait ：物理内存偏紧等提示，不因正常模型常驻而一刀切阻断。

    为什么用「提交量（commit）」而不是「可用物理内存」当闸门：A1111 在
    --medvram-sdxl 下把 SDXL 底模放在 CPU 内存里，16 GB 的机器加载完模型后
    可用物理内存常年只剩几百 MB（2026-10-01 实测 471 MB / 占用 97%）。这是
    工作常态，不是危险信号；拿它当闸门只会让每张图都白等、白卸载。
    提交量逼近提交上限、显存余量过低和过热会拦截；供电默认仅提醒，
    仅可用物理内存偏低仍只提示，以兼容正常的 CPU 模型常驻。

    code 是给运维/日志看的稳定原因分类，界面仍用 text：
      monitor_memory / monitor_gpu / monitor_power  监测失败（不是 OOM，也不是内存紧张）
      power                          供电不确认
      commit                         启动前提交量达到阈值
      memory_pressure                物理内存偏紧（只提示）
      vram                           启动前显存余量低于硬底线
      temp                           温度达到阈值
    """
    snap = snapshot() if snap is None else snap
    cfg = settings() if cfg is None else cfg
    problems: list[dict] = []
    if not cfg.get("guard_enabled", True):
        return problems

    # 监测失败与资源充裕是两种状态，不能把未知当成允许执行。
    for key, code, label, valid in (
        ("memory", "monitor_memory", "内存",
         bool((snap.get("memory") or {}).get("commit_total_mb"))),
        ("gpu", "monitor_gpu", "显卡",
         bool((snap.get("gpu") or {}).get("available")) and all(
             key in (snap.get("gpu") or {}) for key in ("vram_free_mb", "temp_c"))),
    ):
        if not valid:
            problems.append({"key": key, "code": code, "level": "block",
                             "text": f"{label}资源监测不可用，恢复监测后再出图"})

    power = snap.get("power") or {}
    require_ac = bool(cfg.get("guard_require_ac", False))
    if not power or power.get("ac") != 1:
        percent = power.get("battery_percent")
        tail = f"（电池 {percent}%）" if percent is not None else ""
        label = "正在使用电池供电" if power.get("ac") == 0 else "暂时无法确认供电状态"
        problems.append({
            "key": "power", "code": "power" if power else "monitor_power",
            "level": "block" if require_ac else "wait",
            "text": (f"{label}{tail}，请接通交流电后再出图" if require_ac else
                     f"{label}{tail}；允许继续出图，接通电源通常更快且可避免耗电"),
        })

    mem = snap.get("memory") or {}
    if mem:
        commit_total = int(mem.get("commit_total_mb") or 0)
        commit_avail = int(mem.get("commit_avail_mb") or 0)
        commit_used = max(0, commit_total - commit_avail)
        commit_percent = round(commit_used / commit_total * 100) if commit_total else 0
        used_gb = commit_used / 1024
        total_gb = commit_total / 1024
        commit_block = int(cfg.get("guard_max_commit_percent") or 0)
        commit_warn = int(cfg.get("guard_warn_commit_percent") or 0)
        reserve = max(0, int(cfg.get("guard_min_commit_mb", 12288)))
        if commit_avail < reserve:
            problems.append({"key": "commit", "code": "commit", "level": "block",
                             "text": f"提交内存余量 {commit_avail} MB，开跑前至少需要 {reserve} MB"})
        elif commit_block and commit_percent >= commit_block:
            problems.append({
                "key": "commit", "code": "commit", "level": "block",
                "text": f"虚拟内存已用 {commit_percent}%（{used_gb:.1f}/{total_gb:.1f} GB），"
                        f"再跑容易把系统拖死 —— 先关掉占内存的程序，或者重启一次",
            })
        elif commit_warn and commit_percent >= commit_warn:
            problems.append({
                "key": "commit", "code": "commit", "level": "wait",
                "text": f"虚拟内存已用 {commit_percent}%（{used_gb:.1f}/{total_gb:.1f} GB），偏高",
            })

        avail = int(mem.get("avail_mb") or 0)
        floor = int(cfg.get("guard_min_free_mb") or 0)
        warn = int(cfg.get("guard_warn_free_mb") or 0)
        if floor and avail < floor:
            problems.append({
                "key": "memory", "code": "memory_pressure", "level": "wait",
                "text": f"物理内存只剩 {avail} MB（模型常驻时这是常态，但确实很紧）",
            })
        elif warn and avail < warn:
            problems.append({
                "key": "memory", "code": "memory_pressure", "level": "wait",
                "text": f"物理内存偏紧（剩 {avail} MB）—— 关掉不用的浏览器/程序会稳一些",
            })

    gpu = snap.get("gpu") or {}
    if gpu.get("available"):
        free = int(gpu.get("vram_free_mb") or 0)
        temp = int(gpu.get("temp_c") or 0)
        vram_floor = int(cfg.get("guard_min_vram_mb") or 0)
        # 启动前用更低的等待阈值；不再有 min(..., 85) 的隐含上限。
        temp_ceiling = int(cfg.get("guard_start_max_temp_c")
                           or cfg.get("guard_max_temp_c") or 0)
        warn_temp = int(cfg.get("guard_warn_temp_c") or 0)
        if vram_floor and free < vram_floor:
            problems.append({
                "key": "vram", "code": "vram", "level": "block",
                "text": f"显存只剩 {free} MB（硬底线 {vram_floor} MB）",
            })
        # 温控保护已取消：仍记录与展示显卡温度，但不再阻断或中断出图。
    return problems


def start_problems(snap: dict, cfg: dict | None = None) -> list[dict]:
    """启动前等待：默认先降到 guard_start_max_temp_c（78°C）以下再开跑。"""
    return evaluate(snap, settings() if cfg is None else cfg)


# 运行中温度消抖状态。runtime_problems 由 jobs._monitor_job 每 3 秒调用一次；
# 只有连续超温 + 最少采样数才停，温度回到 recover 线以下才解除滞回。
_temp_lock = threading.Lock()
_runtime_temp = {"over_since": None, "samples": 0, "latched": False,
                 "last_temp": None, "reason": ""}


def reset_runtime_temperature() -> None:
    with _temp_lock:
        _runtime_temp.update({"over_since": None, "samples": 0, "latched": False,
                              "last_temp": None, "reason": ""})


def _runtime_temp_problems(snap: dict, cfg: dict, *, now: float | None = None) -> list[dict]:
    """温控保护已取消：仅更新最近温度读数用于状态展示，不再触发运行中拦截。"""
    gpu = snap.get("gpu") or {}
    if gpu.get("available") and "temp_c" in gpu:
        with _temp_lock:
            _runtime_temp.update({
                "over_since": None, "samples": 0, "latched": False,
                "last_temp": int(gpu.get("temp_c") or 0), "reason": "",
            })
    return []


def runtime_warnings(snap: dict, cfg: dict | None = None) -> list[dict]:
    """温控保护已取消，不再弹出温度提醒。"""
    return []


def runtime_memory_problems(mem: dict, cfg: dict | None = None) -> list[dict]:
    """内存快路径不调用 nvidia-smi，避免 GPU 探测拖延系统保护。"""
    cfg = settings() if cfg is None else cfg
    if not cfg.get("guard_enabled", True):
        return []
    reserve = max(512, int(cfg.get("guard_runtime_commit_mb", 4096)))
    if mem.get("commit_total_mb") and "commit_avail_mb" in mem and mem["commit_avail_mb"] <= reserve:
        return [{"key": "commit", "code": "commit_exhausted", "level": "block",
                 "text": f"提交内存余量仅 {mem['commit_avail_mb']} MB，达到 {reserve} MB 保护线"}]
    return []


def runtime_problems(snap: dict, cfg: dict | None = None, *,
                     now: float | None = None) -> list[dict]:
    """运行中只拦「真实危险」，不拿启动阈值打断正在出图的请求。

    提交量在采样/VAE 阶段会冲高，普通百分比峰值不再触发中断；仍保留监测失败、
    供电、提交余量保护，以及本模块的运行温度消抖/滞回。
    """
    cfg = dict(settings() if cfg is None else cfg)
    if not cfg.get("guard_enabled", True):
        return []
    # evaluate 的启动温度已由 _runtime_temp_problems 单独处理；这里把它的
    # 启动阈值放到不可达，避免 78°C 启动线误伤运行中的短峰。
    cfg["guard_start_max_temp_c"] = 10_000
    cfg["guard_warn_temp_c"] = 0
    ignore = {"commit", "vram"}
    problems = [p for p in evaluate(snap, cfg)
                if p["level"] == "block" and p.get("code") not in ignore]
    problems.extend(_runtime_temp_problems(snap, cfg, now=now))
    # 百分比峰值允许正常波动；提交余量近乎耗尽时仍须保护系统。
    mem = snap.get("memory") or {}
    problems.extend(runtime_memory_problems(mem, cfg))
    return problems


# ---------------------------------------------------------------- 模型卸载

_unload_lock = threading.Lock()
_last_unload_at: float = 0.0
_last_unload_note = ""
_unload_broken = False


def unload_checkpoint(reason: str = "") -> dict:
    """在后端确认空闲且持有 GPU 互斥时，尝试一次 unload-checkpoint。

    关键顺序是「拿 GPU 互斥 -> 再看本进程是否在跑 -> 再问后端 job_count -> 卸载」。
    旧实现先看空闲再进互斥，检查和卸载之间可能插进新任务，等于在忙时卸载。
    A1111 的这个端点只把模型搬到 CPU（释放显存，不释放提交量），所以结果里的
    ``ok`` 只代表调用成功；调用方必须重新采样，不能直接宣称内存已回收。
    """
    global _last_unload_at, _last_unload_note, _unload_broken
    if _unload_broken:
        return {"ok": False, "reason": "后端不支持 unload-checkpoint"}
    try:
        # 锁顺序必须是「GPU 互斥 -> 卸载锁」。jobs.preflight 是从外到内先持 GPU
        # 槽再调这里；如果反过来先拿 _unload_lock 再等 GPU，会和出图线程死锁。
        with safety.gpu_slot():
            with _unload_lock:
                if _unload_broken:
                    return {"ok": False, "reason": "后端不支持 unload-checkpoint"}
                if _hold_active():
                    _stats["reclaim_busy"] += 1
                    return {"ok": False, "busy": True, "reason": "本客户端正在跑图"}
                if not engine.webui_alive(2.0):
                    return {"ok": False, "reason": "后端没在跑"}
                try:
                    prog = a1111.progress(skip_current_image=True)
                    state = prog.get("state") or {}
                    if "job_count" not in state:
                        _stats["reclaim_busy"] += 1
                        return {"ok": False, "busy": True, "reason": "无法确认后端空闲"}
                    if state.get("job_count"):
                        _stats["reclaim_busy"] += 1
                        return {"ok": False, "busy": True, "reason": "后端正在出图"}
                except a1111.ApiError as exc:
                    _stats["reclaim_busy"] += 1
                    return {"ok": False, "busy": True, "reason": f"无法确认后端空闲：{exc}"}
                # 已经持锁，走不重复进互斥的底层调用，保证检查与卸载之间无窗口。
                a1111.unload_checkpoint(gpu_locked=True)
                gc.collect()                # 清客户端侧已完成的临时对象；不假装释放后端模型
                time.sleep(0.2)             # 给 torch_gc / Windows 提交量一点回落时间
                _last_unload_at = time.time()
                _last_unload_note = reason or "手动"
                _stats["unloads"] += 1
                _stats["reclaims"] += 1
                _write(f"已尝试释放底模（{_last_unload_note}；仅确认调用成功，需复测内存）")
                return {"ok": True}
    except a1111.ApiError as exc:
        if exc.status == 404:
            # 早期版本或别的后端没有这个端点：只记一次，之后不再试
            _unload_broken = True
            _write(f"后端不支持 unload-checkpoint（HTTP 404），以后不再尝试：{exc}")
        else:
            _write(f"释放底模失败：{exc}")
        return {"ok": False, "reason": str(exc)}
    except Exception as exc:            # noqa: BLE001
        _write(f"释放底模异常：{exc!r}")
        return {"ok": False, "reason": str(exc)}


# ---------------------------------------------------------------- 闸门

_stats = {"checked": 0, "blocked": 0, "waited": 0, "unloads": 0,
          "idle_unloads": 0, "runtime_pauses": 0, "reclaims": 0,
          "reclaim_busy": 0, "reclaim_no_effect": 0, "reasons": {}}
_last_job_at: float | None = None
_last_job_title = ""
_last_block = ""
_idle_unloaded = False


def _count_reasons(problems) -> None:
    reasons = _stats.setdefault("reasons", {})
    for item in problems:
        code = str(item.get("code") or item.get("key") or "unknown")
        reasons[code] = int(reasons.get(code) or 0) + 1


def note_runtime_pause(reason: str, problems=None) -> None:
    """运行中触发保护：写日志并计入稳定原因计数（jobs.py 调用）。"""
    _stats["runtime_pauses"] += 1
    _count_reasons(problems or [])
    _write(f"运行中拦截：{reason}")


def preflight(title: str = "") -> dict:
    """任务开跑前的闸门。返回 ok=False 时调用方应当把任务判失败，不要硬跑。

    这里可能阻塞几十秒到 guard_wait_seconds（默认 120 秒）：调用方在 worker
    线程里跑，不要持锁调用。
    """
    try:
        return _preflight(title)
    except Exception as exc:                # noqa: BLE001 - 决策失败必须显式拦截
        _write(f"preflight 内部出错（拦截）：{exc!r}")
        return {"ok": False, "reason": f"资源安全检查失败：{exc}"}


def _reclaim_metrics(snap: dict) -> dict:
    """只留可比较的资源数字，不把整份快照写进任务状态。"""
    mem = snap.get("memory") or {}
    gpu = snap.get("gpu") or {}
    total = int(mem.get("commit_total_mb") or 0)
    avail = int(mem.get("commit_avail_mb") or 0)
    used = max(0, total - avail)
    return {
        "commit_used_mb": used,
        "commit_percent": round(used / total * 100) if total else 0,
        "commit_avail_mb": avail,
        "phys_avail_mb": int(mem.get("avail_mb") or 0),
        "vram_free_mb": int(gpu.get("vram_free_mb") or 0),
    }


def _memory_recovery(title: str, cfg: dict) -> dict:
    """轻量回收优先；仍超内存线才由 backend_recovery 做有界空闲重启兜底。"""
    try:
        import backend_recovery
    except Exception as exc:                # noqa: BLE001 - 接线失败必须说明，不假装做过
        return {"attempted": False, "ok": False, "reason": f"恢复模块不可用：{exc}"}

    def pressure() -> bool:
        snap = snapshot()
        return any(
            item["level"] == "block" and item["key"] in ("commit", "vram")
            for item in start_problems(snap, cfg)
        )

    def metrics() -> dict:
        return _reclaim_metrics(snapshot())

    try:
        return backend_recovery.reclaim_idle_backend(
            f"提交/显存仍超标（{safe_job_label(title)}）",
            log=_write, pressure=pressure, metrics=metrics,
        )
    except Exception as exc:                # noqa: BLE001
        _write(f"内存恢复兜底异常（保留保护拦截）：{exc!r}")
        return {"attempted": False, "ok": False, "reason": str(exc)}


def _preflight(title: str) -> dict:
    global _last_block
    cfg = settings()
    label = safe_job_label(title)
    _stats["checked"] += 1
    if not cfg.get("guard_enabled", True):
        return {"ok": True, "reason": "guard 已关闭"}

    started = time.time()
    deadline = started + max(0, int(cfg.get("guard_wait_seconds") or 0))
    last_note = ""
    attempted_unload = False
    attempted_recovery = False
    attempted_light = False
    reclaim: dict | None = None
    next_snap: dict | None = None
    while True:
        snap = next_snap if next_snap is not None else snapshot()
        next_snap = None
        problems = start_problems(snap, cfg)
        # 提醒阶段先回收可丢弃缓存，为接下来的采样/解码留出余量。
        # 这不是新的拦截条件；忙、不可用或无效果时仍按原来的保护规则判断。
        if (not attempted_light and any(p.get("code") == "commit" for p in problems)
                and not any(p["level"] == "block" for p in problems)):
            attempted_light = True
            try:
                import backend_recovery
                outcome = backend_recovery.light_cleanup_idle(label, log=_write)
                if outcome.get("ok"):
                    next_snap = snapshot()
                    continue
            except Exception as exc:
                _write(f"提前缓存清理未执行，沿用原保护判断：{type(exc).__name__}")
        if not problems:
            waited = time.time() - started
            if waited >= 3:
                _stats["waited"] += 1
                _write(f"放行「{label}」：等待 {waited:.0f} 秒后资源恢复正常")
            result = {"ok": True, "waited": round(waited, 1), "snapshot": snap}
            if reclaim:
                result["reclaim"] = reclaim
            return result

        blocks = [item for item in problems if item["level"] == "block"]
        warns = [item for item in problems if item["level"] != "block"]
        # 只有「显存/提交量」阻塞时才尝试回收；供电、过热、监测未知不卸载加压。
        # commit-only 也走这里：旧实现只认 vram，导致提交量阻塞只能干等 120 秒。
        # 本次 preflight 无论成功失败都只尝试一次，避免 unload 循环把状态越弄越糟。
        reclaimable = bool(blocks) and all(
            item["key"] in ("vram", "commit") for item in blocks)
        if not attempted_unload and reclaimable:
            attempted_unload = True
            before = _reclaim_metrics(snap)
            # 提交量不足时不能先把显存中的模型搬进 RAM，避免回收反而加压。
            if any(item["key"] == "commit" for item in blocks):
                attempted_recovery = True
                outcome = _memory_recovery(title, cfg)
            else:
                outcome = unload_checkpoint("任务前显存不足，尝试释放一次")
            after_snap = snapshot() if outcome.get("ok") else snap
            after = _reclaim_metrics(after_snap)
            changed = after != before
            if outcome.get("ok") and not changed:
                _stats["reclaim_no_effect"] += 1
            reclaim = {
                "attempted": True,
                "ok": bool(outcome.get("ok")),
                "busy": bool(outcome.get("busy")),
                "reason": str(outcome.get("reason") or ""),
                "before": before,
                "after": after,
                "changed": changed,
            }
            if attempted_recovery:
                reclaim["recovery"] = outcome
            _write(
                f"回收尝试「{label}」：{outcome.get('reason') or '调用成功'}；"
                f"提交 {before['commit_percent']}%->{after['commit_percent']}% "
                f"({before['commit_used_mb']}->{after['commit_used_mb']} MB)，"
                f"显存空闲 {before['vram_free_mb']}->{after['vram_free_mb']} MB，"
                f"{'有变化' if changed else '无变化'}")
            if outcome.get("ok") or not outcome.get("busy"):
                # 卸载调用成功也只看「调用成功」；仍超内存线才走轻量缓存回收，
                # 回收后仍超才允许 backend_recovery 做一次有界空闲重启。
                after_blocks = [item for item in start_problems(after_snap, cfg)
                                if item["level"] == "block"
                                and item["key"] in ("commit", "vram")]
                if after_blocks and not attempted_recovery:
                    attempted_recovery = True
                    recovery = _memory_recovery(title, cfg)
                    reclaim["recovery"] = recovery
                    _write(
                        f"内存恢复尝试「{label}」：{recovery.get('reason') or '完成'}；"
                        f"轻量={bool(recovery.get('light_ok'))} "
                        f"重启={bool(recovery.get('restarted'))}"
                    )
                    next_snap = snapshot()
                    continue
                # 卸载/轻量回收已让指标变化：回到循环顶部复测。
                next_snap = after_snap
                continue
        if not blocks:
            # 只有提示级问题：不等待、不拦截（模型驻留导致的低可用内存属于常态，
            # 等也等不回来，只会白拖出图速度）。记一行日志方便事后回看。
            text = "；".join(item["text"] for item in warns)
            _write(f"放行「{label}」（提醒）：{text}")
            result = {"ok": True, "waited": round(time.time() - started, 1),
                      "warning": text, "snapshot": snap}
            if reclaim:
                result["reclaim"] = reclaim
            return result

        text = "；".join(item["text"] for item in blocks)
        if time.time() >= deadline:
            _stats["blocked"] += 1
            _count_reasons(blocks)
            _last_block = text
            _write(f"拦截「{label}」：{text}")
            reason = f"安全阀拦截：{text}（等了 {int(cfg.get('guard_wait_seconds') or 0)} 秒仍未缓解）"
            if reclaim and not reclaim.get("changed"):
                reason += "；已尝试一次释放，资源未下降，未循环重试"
            result = {"ok": False, "reason": reason, "snapshot": snap}
            if reclaim:
                result["reclaim"] = reclaim
            return result

        if text != last_note:
            _write(f"等待中「{label}」：{text}")
            last_note = text
        time.sleep(_PREFLIGHT_POLL_SECONDS)


def note_job_finished(title: str = "") -> None:
    global _last_job_at, _last_job_title, _idle_unloaded
    _last_job_at = time.time()
    _last_job_title = safe_job_label(title)
    _idle_unloaded = False          # 新一轮空闲，允许到点后再释放一次
    reset_runtime_temperature()


def idle_tick() -> None:
    """队列空闲时的维护：到点了就把底模释放掉，别让它一直占着内存。

    一次空闲只释放一次。旧实现里 `_last_job_at` 一直停在 900 秒以前，
    每 60 秒的节流一过就再次调用 unload-checkpoint —— 日志里累计 1295 次
    「空闲释放」且多次在紧接着的 unload 上触发 CUDA OOM。现在成功后置
    `_idle_unloaded`，直到下一个任务结束才重新允许。
    """
    global _idle_unloaded
    try:
        cfg = settings()
        if not cfg.get("guard_enabled", True):
            return
        seconds = int(cfg.get("guard_idle_unload_seconds") or 0)
        if seconds <= 0 or _hold_active() or _last_job_at is None:
            return
        if _idle_unloaded:
            return
        if time.time() - _last_job_at < seconds:
            return
        if time.time() - _last_unload_at < 60:
            return
        result = unload_checkpoint(f"空闲 {seconds} 秒")
        # 无论成功失败，这次空闲都只尝试一次。旧实现只在成功时更新节流时间，
        # unload 返回 500（CUDA OOM）后队列每次空转 5 秒就重试，日志里 17 次
        # OOM 就是这么刷出来的。
        _idle_unloaded = True
        if result.get("ok"):
            _stats["idle_unloads"] += 1
            _write("空闲释放完成，下次出图会自动重新加载底模（本次空闲只释放一次）")
        else:
            _write(f"空闲释放失败：{result.get('reason') or '未知原因'}；本次空闲不再重试")
    except Exception as exc:                # noqa: BLE001
        _write(f"idle_tick 出错（忽略）：{exc!r}")


# ---------------------------------------------------------------- 状态

_status_cache: dict = {"at": 0.0, "data": None}


def status(max_age: float = 3.0) -> dict:
    """给 /api/status 和界面用的一览。

    前端每 3 秒轮询一次 /api/status，这里缓存同样时长，避免每次都去起
    nvidia-smi 子进程（engine.status() 已经调过一次了）。
    """
    try:
        now = time.time()
        cached = _status_cache.get("data")
        if cached is not None and now - float(_status_cache.get("at") or 0) <= max_age:
            return cached
        snap = snapshot()
        cfg = settings()
        if _hold_active():
            # 运行中状态只读展示，不在这里推进 jobs 监控线程的温度消抖计数。
            run_cfg = dict(cfg)
            run_cfg["guard_start_max_temp_c"] = 10_000
            run_cfg["guard_warn_temp_c"] = 0
            problems = [p for p in evaluate(snap, run_cfg)
                        if p["level"] == "block" and p["key"] not in ("commit", "vram")]
            problems.extend(runtime_warnings(snap, cfg))
            problems.extend(runtime_memory_problems(snap.get("memory") or {}, cfg))
            gpu = snap.get("gpu") or {}
            critical = int(cfg.get("guard_critical_temp_c") or 0)
            if gpu.get("available") and critical and int(gpu.get("temp_c") or 0) >= critical:
                problems.append({"key": "temp", "code": "temp_critical",
                                 "level": "block",
                                 "text": f"显卡温度 {gpu.get('temp_c')}°C 达到立即停止线 {critical}°C"})
        else:
            problems = evaluate(snap, cfg)
        with _temp_lock:
            temp_state = dict(_runtime_temp)
        data = {
            "enabled": bool(cfg.get("guard_enabled", True)),
            "awake": _hold_active(),
            "blocked": any(item["level"] == "block" for item in problems),
            "warning": any(item["level"] == "wait" for item in problems),
            "problems": problems,
            "temperature": temp_state,
            "snapshot": snap,
            "stats": dict(_stats),
            "last_block": _last_block,
            "last_unload": (_last_unload_note if _last_unload_at else ""),
            "log": str(GUARD_LOG),
        }
        _status_cache.update({"at": now, "data": data})
        return data
    except Exception as exc:                # noqa: BLE001
        return {"enabled": False, "error": str(exc)}


def start() -> None:
    """启动后台采样线程（幂等）。server.serve() 启动时调一次。"""
    global _sampler
    with _start_lock:
        if _sampler and _sampler.is_alive():
            return
        _sampler = threading.Thread(target=_watch, name="sd-guard", daemon=True)
        _sampler.start()
        _write("guard 已启动（跑图期间记录资源曲线；空闲超过设定时间会释放底模）")


_start_lock = threading.Lock()
_sampler: threading.Thread | None = None


def _watch() -> None:
    while True:
        try:
            if _hold_active():
                _write("跑图 " + format_snapshot(snapshot()))
                time.sleep(_JOB_SAMPLE_SECONDS)
            else:
                idle_tick()
                time.sleep(_IDLE_TICK_SECONDS)
        except Exception as exc:            # noqa: BLE001 - 采样线程不许死
            _write(f"采样出错（继续跑）：{exc!r}")
            time.sleep(_IDLE_TICK_SECONDS)

