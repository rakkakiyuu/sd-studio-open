"""Generation safety guard for sleep prevention, resource gating, and crash forensics, created after recurring nvlddmkm event 153 GPU engine errors preceded hangs, forced reboots, Kernel-Power 41 and EventLog 6008 outages, and c10.dll 0xc0000005 crashes on an 8 GB RTX 4070 Laptop with 16 GB RAM whose page file swelled to tens of GB under SDXL."""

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

# Constants.

GUARD_LOG = LOGS_DIR / "guard.log"
_LOG_MAX_BYTES = 2 * 1024 * 1024          # Rotate to guard.log.1 when the limit is exceeded.
_JOB_SAMPLE_SECONDS = 15.0                # Sampling interval during generation.
_IDLE_TICK_SECONDS = 30.0                 # Idle check interval.
_PREFLIGHT_POLL_SECONDS = 10.0            # Polling interval when resources do not meet requirements.

# Recognizes only these keys and leaves all other settings untouched.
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
    # Legacy key is kept only to read old settings.json; new logic no longer treats 85 as an implicit limit.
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
except (AttributeError, OSError):          # On non-Windows systems, downgrade all decisions to allow.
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
    """Return physical memory and commit usage, or an empty dict when unavailable."""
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
    """Power state where ac 0 means battery, 1 means AC, and 255 means unknown."""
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
    """Return a full resource snapshot using an empty dict if any item is unreadable without raising exceptions."""
    try:
        gpu = engine.gpu_status()
    except Exception:                       # Lint suppression BLE001 keeps nvidia-smi glitches from affecting generation.
        gpu = {"available": False}
    return {
        "at": datetime.now().isoformat(timespec="seconds"),
        "memory": memory_info(),
        "power": power_info(),
        "gpu": gpu,
        "awake": _hold_active(),
    }


# Settings.

def settings() -> dict:
    """Read guard-related settings, preferring settings.json and falling back to DEFAULT_SETTINGS."""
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


# Logs.

_log_lock = threading.Lock()


def _write(text: str) -> None:
    """Write one guard log line while swallowing all exceptions so logging failures never affect image generation."""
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
    """Keeps only task hashes and lengths in ordinary guard logs without spreading user prompts."""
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


# Sleep prevention

_hold_lock = threading.Lock()
_hold_count = 0


def _set_execution_state(on: bool) -> None:
    """SetThreadExecutionState is thread-level, so hold_awake and release_awake must be called from the same worker thread that runs generation."""
    if _k32 is None:
        return
    try:
        flags = _ES_CONTINUOUS | (_ES_SYSTEM_REQUIRED if on else 0)
        _k32.SetThreadExecutionState(ctypes.c_uint32(flags))
    except OSError:
        pass


def hold_awake() -> None:
    """Begin generation by blocking idle sleep or modern standby via a nestable reference count."""
    global _hold_count
    with _hold_lock:
        _hold_count += 1
        first = _hold_count == 1
    if first:
        _set_execution_state(True)
        _write("跑图开始：已挡住系统空闲睡眠/待机")


def release_awake() -> None:
    """Release the sleep prevention at the end of a run, actually releasing only when the reference count reaches zero."""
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


# Checks.

def evaluate(snap: dict | None = None, cfg: dict | None = None) -> list[dict]:
    """Returns current issues with empty meaning runnable, block-level for dangerous commit usage, VRAM, temperature, or unavailable monitoring, and wait-level for mild physical memory pressure because normal CPU-resident SDXL models leave little free RAM, using stable codes for monitoring failure, unconfirmed power, pre-start commit threshold, memory pressure, and VRAM."""
    snap = snapshot() if snap is None else snap
    cfg = settings() if cfg is None else cfg
    problems: list[dict] = []
    if not cfg.get("guard_enabled", True):
        return problems

    # Monitoring failure and ample resources are distinct states; never treat unknown as permission to execute.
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
        vram_floor = int(cfg.get("guard_min_vram_mb") or 0)
        if vram_floor and free < vram_floor:
            problems.append({
                "key": "vram", "code": "vram", "level": "block",
                "text": f"显存只剩 {free} MB（硬底线 {vram_floor} MB）",
            })
        # Thermal protection is removed; GPU temperature is still recorded and shown but no longer blocks or interrupts generation.
    return problems


def start_problems(snap: dict, cfg: dict | None = None) -> list[dict]:
    """Check resource limits before starting a job."""
    return evaluate(snap, settings() if cfg is None else cfg)


# Runtime temperature debounce state: jobs._monitor_job calls it every 3 seconds, stopping only after sustained overheating and minimum samples, and clearing hysteresis once temperature falls below recover.
_temp_lock = threading.Lock()
_runtime_temp = {"over_since": None, "samples": 0, "latched": False,
                 "last_temp": None, "reason": ""}


def reset_runtime_temperature() -> None:
    with _temp_lock:
        _runtime_temp.update({"over_since": None, "samples": 0, "latched": False,
                              "last_temp": None, "reason": ""})


def _runtime_temp_problems(snap: dict, cfg: dict, *, now: float | None = None) -> list[dict]:
    """Temperature protection is removed; only update the latest temperature reading for status display without blocking active runs."""
    gpu = snap.get("gpu") or {}
    if gpu.get("available") and "temp_c" in gpu:
        with _temp_lock:
            _runtime_temp.update({
                "over_since": None, "samples": 0, "latched": False,
                "last_temp": int(gpu.get("temp_c") or 0), "reason": "",
            })
    return []


def runtime_warnings(snap: dict, cfg: dict | None = None) -> list[dict]:
    """Thermal protection is removed, so temperature alerts are no longer shown."""
    return []


def runtime_memory_problems(mem: dict, cfg: dict | None = None) -> list[dict]:
    """Use a memory fast path that avoids nvidia-smi so GPU probing does not delay system protection."""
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
    """Running-mode checks block only real danger without using startup thresholds to interrupt active generation, keeping monitor failure, power, commit headroom, and temperature debounce or hysteresis while ignoring ordinary commit percentage spikes during sampling and VAE."""
    cfg = dict(settings() if cfg is None else cfg)
    if not cfg.get("guard_enabled", True):
        return []
    # The evaluate startup temperature is handled separately by _runtime_temp_problems, so set its startup threshold unreachable here to avoid the 78 degrees C startup line penalizing short running peaks.
    cfg["guard_start_max_temp_c"] = 10_000
    cfg["guard_warn_temp_c"] = 0
    ignore = {"commit", "vram"}
    problems = [p for p in evaluate(snap, cfg)
                if p["level"] == "block" and p.get("code") not in ignore]
    problems.extend(_runtime_temp_problems(snap, cfg, now=now))
    # Percentage peaks may fluctuate normally, but the system must still be protected when submit headroom is nearly exhausted.
    mem = snap.get("memory") or {}
    problems.extend(runtime_memory_problems(mem, cfg))
    return problems


# Model offload.

_unload_lock = threading.Lock()
_last_unload_at: float = 0.0
_last_unload_note = ""
_unload_broken = False


def unload_checkpoint(reason: str = "") -> dict:
    """Attempt one unload-checkpoint only after confirming the backend is idle while holding the GPU mutex, in the order acquire mutex, recheck no local run, query backend job_count, then unload; ok only means the call succeeded and callers must resample because A1111 only moves the model to CPU without releasing submissions."""
    global _last_unload_at, _last_unload_note, _unload_broken
    if _unload_broken:
        return {"ok": False, "reason": "后端不支持 unload-checkpoint"}
    try:
        # Lock order must be GPU mutex then unload lock; jobs.preflight holds the GPU slot first, and reversing the order would deadlock with the generation thread.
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
                # Already holding the lock, use the low-level call that does not re-enter the mutex so there is no window between check and unload.
                a1111.unload_checkpoint(gpu_locked=True)
                gc.collect()                # Clear completed temporary objects on the client side without pretending to unload backend models.
                time.sleep(0.2)             # Give torch_gc and Windows commit charge some time to fall back.
                _last_unload_at = time.time()
                _last_unload_note = reason or "手动"
                _stats["unloads"] += 1
                _stats["reclaims"] += 1
                _write(f"已尝试释放底模（{_last_unload_note}；仅确认调用成功，需复测内存）")
                return {"ok": True}
    except a1111.ApiError as exc:
        if exc.status == 404:
            # For early versions or other backends without this endpoint, record it once and stop retrying.
            _unload_broken = True
            _write(f"后端不支持 unload-checkpoint（HTTP 404），以后不再尝试：{exc}")
        else:
            _write(f"释放底模失败：{exc}")
        return {"ok": False, "reason": str(exc)}
    except Exception as exc:            # noqa: BLE001
        _write(f"释放底模异常：{exc!r}")
        return {"ok": False, "reason": str(exc)}


# Gate.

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
    """Record a runtime-triggered protection event in logs and increment the stability-reason counter for jobs.py."""
    _stats["runtime_pauses"] += 1
    _count_reasons(problems or [])
    _write(f"运行中拦截：{reason}")


def preflight(title: str = "") -> dict:
    """Act as the pre-run gate where ok=False means the caller should fail the task; it may block for tens of seconds up to guard_wait_seconds (default 120), so call it from a worker thread without holding locks."""
    try:
        return _preflight(title)
    except Exception as exc:                # Catch-all is intentional because decision failures must explicitly block.
        _write(f"preflight 内部出错（拦截）：{exc!r}")
        return {"ok": False, "reason": f"资源安全检查失败：{exc}"}


def _reclaim_metrics(snap: dict) -> dict:
    """Keeps only comparable resource numbers instead of writing the full snapshot into task state."""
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
    """Prefer lightweight recovery, falling back to a bounded idle restart in backend_recovery only when memory remains above the limit."""
    try:
        import backend_recovery
    except Exception as exc:                # Lint suppression BLE001 requires wiring failures to be reported instead of pretending the action happened.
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
        # During the warning phase, reclaim discardable cache first to leave headroom for sampling and decoding; this is not a new blocking condition and normal protection rules still apply when busy, unavailable, or ineffective.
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
        # Try reclaiming only when blocked by VRAM or commit charge, never unloading for power, overheating, or unknown monitoring; commit-only blocking also uses this path because old logic checked only vram and waited 120 seconds, and each preflight tries once regardless of success to avoid worsening state in an unload loop.
        reclaimable = bool(blocks) and all(
            item["key"] in ("vram", "commit") for item in blocks)
        if not attempted_unload and reclaimable:
            attempted_unload = True
            before = _reclaim_metrics(snap)
            # When submitted load is insufficient, do not move the model from VRAM to RAM first because reclamation would only increase pressure.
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
                # A successful unload only confirms the call succeeded; if memory is still over the limit, try lightweight cache reclamation, and only if still over allow one bounded idle restart via backend_recovery.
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
                # Unloading or lightweight reclamation changed the metrics, so retest from the top of the loop.
                next_snap = after_snap
                continue
        if not blocks:
            # Warn-only condition: do not wait or block because low available memory from resident models is normal and waiting only slows generation, and log one line for later review.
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
    _idle_unloaded = False          # New idle cycle; allow another release after the deadline.
    reset_runtime_temperature()


def idle_tick() -> None:
    """Perform idle-queue maintenance by unloading the checkpoint once per idle period, setting _idle_unloaded after success so throttled repeated unloads and CUDA OOMs do not recur until the next job ends."""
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
        # This idle attempt runs only once whether it succeeds or fails; old logic updated the throttle only on success, so an unload 500 such as CUDA OOM retried every 5 idle seconds and produced 17 OOM log entries.
        _idle_unloaded = True
        if result.get("ok"):
            _stats["idle_unloads"] += 1
            _write("空闲释放完成，下次出图会自动重新加载底模（本次空闲只释放一次）")
        else:
            _write(f"空闲释放失败：{result.get('reason') or '未知原因'}；本次空闲不再重试")
    except Exception as exc:                # noqa: BLE001
        _write(f"idle_tick 出错（忽略）：{exc!r}")


# Status

_status_cache: dict = {"at": 0.0, "data": None}


def status(max_age: float = 3.0) -> dict:
    """Provide the overview for /api/status and the UI, caching for the same 3-second polling interval to avoid spawning nvidia-smi on every request."""
    try:
        now = time.time()
        cached = _status_cache.get("data")
        if cached is not None and now - float(_status_cache.get("at") or 0) <= max_age:
            return cached
        snap = snapshot()
        cfg = settings()
        if _hold_active():
            # Running status is read-only display; do not advance the jobs monitor thread temperature debounce counter here.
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
    """Starts the background sampling thread idempotently, called once when server.serve() starts."""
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
        except Exception as exc:            # Catch-all is intentional because the sampling thread must not die.
            _write(f"采样出错（继续跑）：{exc!r}")
            time.sleep(_IDLE_TICK_SECONDS)

