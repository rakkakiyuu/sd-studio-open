"""提交量/显存压力持续时的有界恢复。

顺序固定为：GPU 互斥 → 本客户端空闲 → 后端 job_count=0 → 轻量缓存回收
→ 复测 → 仍超标才做一次空闲重启兜底。15 分钟内最多尝试一次，失败也节流；
远端后端不自动重启；不在每张图结束后无条件重启。
"""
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
    """偏高提醒阶段提前清缓存；一分钟最多一次，绝不在此路径重启。"""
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
                log(f"内存偏高，提前清理闲置缓存（{reason}）："
                    f"{'调用完成，复测资源' if result.get('ok') else '未执行'}")
                return {**result, "attempted": not bool(result.get("busy"))}
            except a1111.ApiError as exc:
                if exc.status == 409:
                    _last_light_attempt = previous
                return {"ok": False, "attempted": exc.status != 409,
                        "busy": exc.status == 409, "reason": str(exc)}


def reclaim_idle_backend(reason: str, *, log=None, pressure=None,
                         metrics=None, allow_restart: bool = True) -> dict:
    """轻量回收优先；只有仍然超内存线且本机空闲时才允许重启。

    ``pressure`` 是零参数回调，回收后返回 True 表示仍超内存线；没有这个回调时
    不自动重启（无法证明“仍超标”就不做不可逆动作）。``metrics`` 返回可比较的
    内存数字，调用方负责保证它不包含用户提示词。
    """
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

            # 忙/未知不算一次恢复尝试；实际清理开始后，无论成败都节流。
            previous_attempt = _last_attempt
            _last_attempt = time.monotonic()
            log(f"提交内存仍超标，先尝试轻量缓存回收：{reason}")
            light: dict = {"available": False, "ok": False, "reason": "未调用"}
            try:
                light = dict(a1111.maintenance_reclaim() or {})
                light["available"] = True
            except a1111.ApiError as exc:
                # 404 = 维护扩展尚未安装；这不是“回收成功”，继续按压力判断兜底。
                available = exc.status != 404
                light = {"available": available, "ok": False, "busy": exc.status == 409,
                         "reason": str(exc)}
                log("维护扩展不可用，跳过轻量回收" if not available
                    else f"轻量回收接口失败：{exc}")
            except Exception as exc:        # noqa: BLE001 - 恢复失败不能掩盖原保护
                light = {"available": True, "ok": False, "reason": str(exc)}
                log(f"轻量回收异常：{exc}")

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
                except Exception as exc:    # noqa: BLE001 - 指标未知时不重启
                    still_high = None
                    log(f"回收后复测失败，不做自动重启：{exc}")
            after = metrics() if metrics else None
            if light.get("ok") and still_high is False:
                log("轻量回收后已低于内存线，不重启后端")
                return {"attempted": True, "ok": True, "restarted": False,
                        "light": light, "light_ok": True, "before": before,
                        "after": after, "reason": "轻量回收生效"}

            if not allow_restart or still_high is not True:
                log("轻量回收后仍无法确认可重启条件，保留保护拦截")
                return {"attempted": True, "ok": False, "restarted": False,
                        "light": light, "light_ok": bool(light.get("ok")),
                        "before": before, "after": after,
                        "reason": "轻量回收未生效，且不满足有界重启条件"}

            # 轻量回收结束后，第三方调用可能已开始；重启前再复核一次。
            try:
                state = a1111.progress(skip_current_image=True).get("state") or {}
                if "job_count" not in state or state.get("job_count") != 0:
                    return {"attempted": True, "ok": False, "restarted": False,
                            "busy": True, "light": light,
                            "reason": "回收后后端已忙，不执行重启"}
            except Exception as exc:
                return {"attempted": True, "ok": False, "restarted": False,
                        "light": light, "reason": f"重启前空闲复核失败：{exc}"}
            log(f"轻量回收后仍超标，开始空闲重启兜底：{reason}")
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
            log("内存兜底重启已就绪" if ok else "内存兜底重启未成功，保留保护拦截")
            return restart
