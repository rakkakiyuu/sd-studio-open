"""Bounded recovery under sustained commit or VRAM pressure follows a fixed order of GPU lock, local client idle, backend job_count=0, lightweight cache reclaim, recheck, and one idle restart only if still over limit; attempts at most once per 15 minutes, throttles failures too, never restarts remote backends, and does not restart after every image."""
from __future__ import annotations

import gc
import threading
import time

import a1111
import engine
import generation_safety as safety

_recovery_lock = threading.Lock()
_last_attempt = float("-inf")
_COOLDOWN_SECONDS = 900
_last_light_attempt = float("-inf")
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _local_backend() -> bool:
    return str(getattr(engine, "WEBUI_HOST", "")) in _LOOPBACK_HOSTS


def light_cleanup_idle(reason: str, *, log=None) -> dict:
    """Clear the cache early during high-temperature alerts at most once per minute and never restart on this path."""
    global _last_light_attempt
    if not _local_backend():
        return {"ok": False, "attempted": False}
    log = log or (lambda message: None)
    with safety.gpu_slot():
        with _recovery_lock:
            if time.monotonic() - _last_light_attempt < 60:
                return {"ok": False, "attempted": False, "reason": "轻量清理冷却中"}
            state = a1111.progress(skip_current_image=True).get("state") or {}
            if "job_count" not in state or state.get("job_count") != 0:
                return {"ok": False, "attempted": False, "busy": True}
            previous = _last_light_attempt
            _last_light_attempt = time.monotonic()
            try:
                result = dict(a1111.maintenance_reclaim() or {})
                if result.get("busy"):
                    _last_light_attempt = previous
                log(f"Memory is high; clearing idle cache early ({reason}）："
                    f"{'Call completed; rechecking resources' if result.get('ok') else 'Not executed'}")
                return {**result, "attempted": not bool(result.get("busy"))}
            except a1111.ApiError as exc:
                if exc.status == 409:
                    _last_light_attempt = previous
                return {"ok": False, "attempted": exc.status != 409,
                        "busy": exc.status == 409, "reason": str(exc)}


def reclaim_idle_backend(reason: str, *, log=None, pressure=None,
                         metrics=None, allow_restart: bool = True) -> dict:
    """Prefer lightweight reclamation and restart only if memory is still over the limit and the machine is idle, with pressure as a zero-argument callback returning True when still over limit, no automatic restart without it, and metrics returning comparable memory numbers kept free of user prompts by callers."""
    global _last_attempt
    log = log or (lambda message: None)
    if not _local_backend():
        return {"attempted": False, "ok": False, "restarted": False,
                "reason": "远端后端不自动重启"}

    with safety.gpu_slot():
        with _recovery_lock:
            remaining = _COOLDOWN_SECONDS - (time.monotonic() - _last_attempt)
            if remaining > 0:
                return {"attempted": False, "ok": False, "restarted": False,
                        "reason": f"内存恢复冷却中，还需 {int(remaining) + 1} 秒"}
            before = metrics() if metrics else None
            if not a1111.is_alive(2.0):
                return {"attempted": True, "ok": False, "restarted": False,
                        "before": before, "reason": "后端不可达，不执行自动重启"}
            try:
                state = a1111.progress(skip_current_image=True).get("state") or {}
                if "job_count" not in state:
                    return {"attempted": True, "ok": False, "restarted": False,
                            "busy": True, "before": before,
                            "reason": "无法确认后端空闲"}
                if state.get("job_count") != 0:
                    return {"attempted": True, "ok": False, "restarted": False,
                            "busy": True, "before": before,
                            "reason": "后端正在出图"}
            except a1111.ApiError as exc:
                return {"attempted": True, "ok": False, "restarted": False,
                        "busy": True, "before": before,
                        "reason": f"无法确认后端空闲：{exc}"}

            # Busy or unknown does not count as a recovery attempt; once actual cleanup starts, throttle regardless of success or failure.
            previous_attempt = _last_attempt
            _last_attempt = time.monotonic()
            log(f"Committed memory is still over the limit; trying lightweight cache cleanup first: {reason}")
            light: dict = {"available": False, "ok": False, "reason": "未调用"}
            try:
                light = dict(a1111.maintenance_reclaim() or {})
                light["available"] = True
            except a1111.ApiError as exc:
                # A 404 means the maintenance extension is not installed, not reclaim success; fall back to pressure-based decisions.
                available = exc.status != 404
                light = {"available": available, "ok": False, "busy": exc.status == 409,
                         "reason": str(exc)}
                log("Maintenance extension unavailable; skipping lightweight cleanup" if not available
                    else f"Lightweight cleanup API failed: {exc}")
            except Exception as exc:        # Lint suppression BLE001 keeps restore failures from hiding the original protection error.
                light = {"available": True, "ok": False, "reason": str(exc)}
                log(f"Lightweight cleanup error: {exc}")

            if light.get("busy"):
                _last_attempt = previous_attempt
                return {"attempted": False, "ok": False, "restarted": False,
                        "busy": True, "light": light, "before": before,
                        "reason": "后端维护锁被占用，不执行重启"}
            gc.collect()
            still_high = None
            if pressure is not None:
                try:
                    still_high = bool(pressure())
                except Exception as exc:    # Ignore broad exception warnings here; do not restart when the metric is unknown.
                    still_high = None
                    log(f"Recheck failed after cleanup; not auto-restarting: {exc}")
            after = metrics() if metrics else None
            if light.get("ok") and still_high is False:
                log("Below memory threshold after lightweight cleanup; not restarting backend")
                return {"attempted": True, "ok": True, "restarted": False,
                        "light": light, "light_ok": True, "before": before,
                        "after": after, "reason": "轻量回收生效"}

            if not allow_restart or still_high is not True:
                log("Still cannot confirm restart conditions after lightweight cleanup; keeping protective block")
                return {"attempted": True, "ok": False, "restarted": False,
                        "light": light, "light_ok": bool(light.get("ok")),
                        "before": before, "after": after,
                        "reason": "轻量回收未生效，且不满足有界重启条件"}

            # Third-party calls may already have started after lightweight reclamation, so recheck once before restarting.
            try:
                state = a1111.progress(skip_current_image=True).get("state") or {}
                if "job_count" not in state or state.get("job_count") != 0:
                    return {"attempted": True, "ok": False, "restarted": False,
                            "busy": True, "light": light,
                            "reason": "回收后后端已忙，不执行重启"}
            except Exception as exc:
                return {"attempted": True, "ok": False, "restarted": False,
                        "light": light, "reason": f"重启前空闲复核失败：{exc}"}
            log(f"Still over the limit after lightweight cleanup; starting idle restart fallback: {reason}")
            result = engine.restart_webui(
                note=lambda phase, message: log(message))
            ok = bool(result.get("ok"))
            restart = {
                "attempted": True,
                "ok": ok,
                "restarted": ok,
                "light": light,
                "light_ok": bool(light.get("ok")),
                "before": before,
                "after": metrics() if metrics else None,
                "mode": result.get("mode"),
                "reason": result.get("reason") or ("空闲重启完成" if ok else "空闲重启失败"),
            }
            log("Memory fallback restart is ready" if ok else "Memory fallback restart did not succeed; keeping protective block")
            return restart
