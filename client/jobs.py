"""Run generation tasks in a serial queue sending one A1111 request at a time because concurrency on 8GB VRAM pushes latency to two or three times higher and queuing is faster."""

from __future__ import annotations

import base64
import json
import mimetypes
import queue
import re
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

import a1111
import comfy_compat
import engine
import gallery
import task_store
import guard
import generation_request
import generation_safety as safety
import moss_prompt
import resources
import submission_identity
from paths import LOGS_DIR, UPLOADS_DIR
from negative_prompts import generation_conditioning

# Maximum in-process task records; params are cleared when a task ends or is canceled, this caps successful and canceled history while failures are kept for cross-restart diagnosis and explicit retry.
MAX_RETAINED_JOBS = 200
AUDIT_LOG = LOGS_DIR / "generation-audit.jsonl"
_AUDIT_MAX_BYTES = 2 * 1024 * 1024

_jobs: dict[str, dict] = {}
_order: list[str] = []
_lock = threading.Lock()
_audit_lock = threading.Lock()
_queue: "queue.Queue[str]" = queue.Queue()
_worker: threading.Thread | None = None
_running_id: str | None = None
_worker_lock = threading.Lock()
_resume = threading.Event()
_resume.set()
_pause_reason = ""
_history_loaded = False
_history_lock = threading.Lock()
_retry_lock = threading.Lock()
_prior_ids: set[str] = set()


def _ensure_history() -> None:
    global _history_loaded
    with _history_lock:
        if _history_loaded:
            return
        restored = task_store.load(MAX_RETAINED_JOBS, include_failed=True)
        for job in restored:
            job.pop("_recovered_this_session", None)
            if job["status"] in ("queued", "running"):
                job.update(status="failed", error="客户端运行中断，可使用原种子重试",
                           finished_at=_now(), can_retry=job["kind"] in ("txt2img", "img2img"),
                           _recovered_this_session=True)
                task_store.save(job)
        with _lock:
            for job in restored:
                _prior_ids.add(job["id"])
                _jobs[job["id"]] = job
                _order.append(job["id"])
        _history_loaded = True


def safety_status() -> dict:
    with _lock:
        return {"paused": not _resume.is_set(), "reason": _pause_reason,
                "resume_endpoint": "/api/jobs/resume"}


def pause(reason: str) -> None:
    global _pause_reason
    with _lock:
        _pause_reason = f"资源故障，队列已暂停：{reason}"[:800]
        _resume.clear()
        for job in _jobs.values():
            if job["status"] == "queued":
                job["error"] = _pause_reason + "；恢复后从待执行任务继续，不重试失败任务"


def resume() -> dict:
    """Perform explicit recovery without starting or restarting the backend or automatically retrying failed items."""
    global _pause_reason
    try:
        with safety.gpu_slot():
            if not a1111.is_alive():
                return {"ok": False, "reason": "后端未就绪，请恢复后端后再恢复队列"}
            problems = guard.start_problems(guard.snapshot())
            blocks = [p["text"] for p in problems if p["level"] == "block"]
            if blocks:
                return {"ok": False, "reason": "；".join(blocks)}
            with _lock:
                _pause_reason = ""
                for job in _jobs.values():
                    if job["status"] == "queued":
                        job["error"] = None
                _resume.set()
    except Exception as exc:
        return {"ok": False, "reason": f"恢复检查失败：{exc}"}
    return {"ok": True, "reason": "待执行任务继续，失败任务不自动重试"}


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _public(job: dict) -> dict:
    """Poll and return status only, never re-serializing the GPU request body because it may contain multiple base64 images."""
    return {key: value for key, value in job.items()
            if key not in ("params", "_recovered_this_session")}


def _prune_finished_locked() -> None:
    """Prunes only succeeded and cancelled records while keeping failure history and queued or running tasks."""
    if len(_jobs) <= MAX_RETAINED_JOBS:
        return
    keep: list[str] = []
    for job_id in _order:
        job = _jobs.get(job_id)
        if (job and job.get("status") in ("done", "canceled")
                and len(_jobs) > MAX_RETAINED_JOBS):
            _jobs.pop(job_id, None)
            _prior_ids.discard(job_id)
            task_store.remove([job_id])
            continue
        keep.append(job_id)
    _order[:] = keep


def _record_audit(job_id: str, audit: dict) -> None:
    """Save an auditable summary to JSONL with only hashes and summaries, never full prompts."""
    payload = {**audit, "at": _now()}
    _set(job_id, request_audit=payload)
    try:
        with _audit_lock:
            AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)
            try:
                if AUDIT_LOG.exists() and AUDIT_LOG.stat().st_size > _AUDIT_MAX_BYTES:
                    AUDIT_LOG.replace(AUDIT_LOG.with_name(AUDIT_LOG.name + ".1"))
            except OSError:
                pass
            with AUDIT_LOG.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(payload, ensure_ascii=False,
                                        sort_keys=True, separators=(",", ":")) + "\n")
    except OSError:
        # Audit write failures must not affect completed images; request_audit stays in task status.
        pass


def _request_id(params: dict) -> str:
    return str(params.get("client_request_id") or "")


def _ensure_worker() -> None:
    global _worker
    with _worker_lock:
        if _worker and _worker.is_alive():
            return
        _worker = threading.Thread(target=_loop, name="sd-client-worker", daemon=True)
        _worker.start()


def submit(kind: str, params: dict, title: str = "", mode: str = "") -> dict:
    return _submit(kind, params, title, mode=mode)


def _submit(kind: str, params: dict, title: str = "", *, reuse: bool = False,
            mode: str = "") -> dict:
    safety.require_battery()
    _ensure_history()
    checked = safety.validate_params(kind, params)
    if kind in ("txt2img", "img2img"):
        checked["negative"], checked["cfg"] = generation_conditioning(
            checked.get("prompt"), checked.get("negative"), checked.get("model"), checked.get("cfg", 5.5))
        if isinstance(checked.get("generation_settings"), dict):
            checked["generation_settings"] = {**checked["generation_settings"], "cfg": checked["cfg"]}
    if kind == "upscale":
        row = gallery.get_image(int(checked.get("source_id")))
        if not row:
            raise ValueError("图库里找不到待放大的原图")
        width, height = _image_size(Path(row["path"]))
        safety.validate_params(kind, {**checked, "width": width, "height": height})
    # Freeze at enqueue with independent copies for nested alwayson, loras, and hires so later caller edits cannot change queued tasks, and add a request number shared by logs and infotext correlation.
    params = generation_request.deep_copy(checked)
    params["client_request_id"] = str(params.get("client_request_id") or uuid.uuid4().hex[:12])
    digest = submission_identity.fingerprint(kind, mode or kind, params)
    params["_submission_fingerprint"] = digest
    job = {
        "id": uuid.uuid4().hex[:12],
        "kind": kind,                     # txt2img / upscale
        "mode": mode or kind,              # txt2img / img2img / inpaint / upscale
        "title": title or kind,
        "params": params,
        "status": "queued",               # queued / running / done / failed / canceled
        "created_at": _now(),
        "started_at": None,
        "finished_at": None,
        "duration": None,
        "error": None,
        "images": [],
        "source_id": params.get("source_id"),
        "request_id": params.get("client_request_id"),
        "request_audit": None,
        "can_retry": False,
    }
    with _lock:
        # Deduplication and creation share the queue lock so concurrent retransmits from both sides persist and enqueue only once; no deduplication by prompt or seed, so different request IDs may still intentionally repeat generation.
        existing = task_store.find_request(params["client_request_id"])
        if existing is not None:
            submission_identity.check_existing(existing, digest)
            return _public(_jobs.get(existing["id"], existing))
        if not _resume.is_set():
            raise ValueError(_pause_reason + "；请先恢复后端并显式恢复队列")
        task_store.create(job, reuse=reuse)
        if reuse and params.get("_group_id"):
            job["images"] = [row["id"] for row in gallery.group_images(params["_group_id"])]
            task_store.save(job)
        _jobs[job["id"]] = job
        _order.append(job["id"])
        _prune_finished_locked()
    _ensure_worker()
    _queue.put(job["id"])
    return _public(job)


def _asset_keys(name: str) -> set[str]:
    text = str(name or "").strip()
    if not text:
        return set()
    p = Path(text.replace("\\", "/"))
    return {text.casefold(), p.name.casefold(), p.stem.casefold()}


def active_assets() -> dict:
    """Return the set of checkpoint and LoRA keys used by currently running or queued tasks for precise deletion blocking."""
    models: set[str] = set()
    loras: set[str] = set()
    busy = False
    with _lock:
        for job in _jobs.values():
            if job.get("status") not in {"queued", "running"}:
                continue
            busy = True
            params = job.get("params") or {}
            model_name = params.get("model")
            if model_name:
                models.update(_asset_keys(model_name))
            for item in params.get("loras") or []:
                lname = item.get("name") if isinstance(item, dict) else item
                if lname:
                    loras.update(_asset_keys(lname))
            for field in ("prompt", "prompt_original"):
                for m in re.finditer(r"<lora:([^:>]+):[^>]+>", str(params.get(field) or ""), re.IGNORECASE):
                    loras.update(_asset_keys(m.group(1)))
    return {"busy": busy, "models": models, "loras": loras}


def list_jobs(limit: int = 40, *, available_only: bool = False) -> list[dict]:
    _ensure_history()
    with _lock:
        # Successful results show only this session; failure history persists across restarts and is not truncated by recent count; unfinished tasks from a previous process become failed and require explicit user retry; _order is the FIFO execution order, so select only the newest tasks here and return newest first without reversing again, keeping newest-first order on desktop and Android web.
        visible = [job_id for job_id in reversed(_order)
               if (job_id not in _prior_ids
                   or _jobs[job_id].get("status") == "failed")]
        ids = [job_id for index, job_id in enumerate(visible)
               if index < limit or _jobs[job_id].get("status") == "failed"]
        live = gallery.existing_image_ids(
            [image_id for i in ids for image_id in _jobs[i].get("images", [])], require_file=available_only)
        return [{**_public(_jobs[i]), "history_current": i not in _prior_ids,
                 "images": [image_id for image_id in _jobs[i].get("images", [])
                                                if image_id in live]} for i in ids]


def get(job_id: str) -> dict | None:
    _ensure_history()
    with _lock:
        job = _jobs.get(job_id)
        return dict(job) if job else None


def cancel(job_id: str) -> dict:
    with _lock:
        job = _jobs.get(job_id)
        if not job:
            return {"ok": False, "reason": "任务不存在"}
        status = job["status"]
        if status == "queued":
            job["status"] = "canceled"
            job["params"] = {}
            job["finished_at"] = _now()
            task_store.save(job)
            return {"ok": True, "action": "出队"}
        if status == "running":
            try:
                a1111.interrupt()
                job["cancel_requested"] = True
                return {"ok": True, "action": "已发送中断"}
            except a1111.ApiError as exc:
                return {"ok": False, "reason": str(exc)}
    return {"ok": False, "reason": f"任务已经 {status} 了"}


def retry(job_id: str) -> dict:
    """On explicit user retry, reuse the original snapshot and seed and fill in only unsaved members."""
    _ensure_history()
    with _retry_lock:
        old = get(job_id)
        if not old or old["status"] != "failed" or not old.get("can_retry"):
            return {"ok": False, "reason": "任务不能重试，或已提交过重试"}
        if not _resume.is_set():
            return {"ok": False, "reason": _pause_reason + "；请先恢复后端并显式恢复队列"}
        if not a1111.is_alive():
            return {"ok": False, "reason": "后端未就绪，请启动后端后使用原种子重试"}
        params = task_store.snapshot(job_id)
        if not params:
            return {"ok": False, "reason": "未找到原任务快照"}
        params["client_request_id"] = uuid.uuid4().hex[:12]
        try:
            job = _submit(old["kind"], params, old["title"], reuse=True,
                          mode=old.get("mode") or old["kind"])
        except (ValueError, RuntimeError) as exc:
            return {"ok": False, "reason": str(exc)}
        _set(job_id, can_retry=False, retry_job_id=job["id"])
        return {"ok": True, "job": job}


def clear_failed() -> list[str]:
    """Clears only failed records and retry snapshots while keeping other tasks and gallery files."""
    _ensure_history()
    with _retry_lock, _lock:
        removed = [jid for jid in _order if _jobs[jid]["status"] == "failed"]
        if removed:
            task_store.remove(removed)
            for jid in removed:
                _jobs.pop(jid, None)
            _order[:] = [jid for jid in _order if jid in _jobs]
            _prior_ids.difference_update(removed)
        return removed


def clear_finished() -> int:
    """Let the user clear all finished tasks, including failed records and their retry snapshots."""
    _ensure_history()
    removed = 0
    with _lock:
        keep = []
        for jid in _order:
            if _jobs[jid]["status"] in ("done", "failed", "canceled"):
                _jobs.pop(jid, None)
                task_store.remove([jid])
                removed += 1
            else:
                keep.append(jid)
        _order[:] = keep
        _prior_ids.intersection_update(_jobs)
    return removed


def _set(job_id: str, **fields) -> None:
    with _lock:
        if job_id in _jobs:
            _jobs[job_id].update(fields)
            task_store.save(_jobs[job_id])


def _monitor_job(job_id: str, stop: threading.Event) -> None:
    """Pause queue concurrency and interrupt at the threshold independently of blocking generation requests without holding the GPU lock."""
    next_full_sample = 0.0
    while not stop.wait(1):
        problems = []
        try:
            problems = guard.runtime_memory_problems(guard.memory_info())
            if not problems:
                now = time.monotonic()
                if now < next_full_sample:
                    continue
                next_full_sample = now + 3
                problems = guard.runtime_problems(guard.snapshot())
            if not problems:
                continue
            reason = "运行保护：" + "；".join(p["text"] for p in problems)
        except Exception as exc:
            reason = f"运行资源监测失败：{exc}"
        guard.note_runtime_pause(reason, problems)
        with _lock:
            current = _jobs.get(job_id)
            if stop.is_set() or not current or current["status"] != "running":
                return
            current["safety_interrupted"] = reason
        pause(reason)
        try:
            a1111.interrupt()
        except Exception as exc:
            guard._write(f"运行保护中断接口失败：{type(exc).__name__}")
        if any(p.get("code") == "commit_exhausted" for p in problems):
            # Interrupt is only a request ignored during VAE or model allocation; after a grace period retest and bounded-stop the local backend only if still dangerous and owned by this task, never auto-restart or resume the queue.
            if not stop.wait(8):
                mem = guard.memory_info()
                limit = max(512, int(guard.settings().get("guard_runtime_commit_mb", 4096)))
                with _lock:
                    current = _jobs.get(job_id)
                    active = bool(current and current["status"] == "running" and not stop.is_set())
                if active and mem.get("commit_total_mb") and mem.get("commit_avail_mb", limit + 1) <= limit:
                    try:
                        outcome = engine.emergency_stop_memory()
                        guard._write(f"运行保护紧急停止：{outcome}")
                    except Exception as exc:
                        guard._write(f"运行保护紧急停止失败：{type(exc).__name__}；队列保持暂停")
        return


def _loop() -> None:
    global _running_id
    while True:
        _resume.wait()
        try:
            job_id = _queue.get(timeout=5)
        except queue.Empty:
            # Run idle maintenance once when the queue is empty; when due, the guard releases base models so two SDXL bases do not keep occupying several GB of 16 GB.
            guard.idle_tick()
            continue
        with _lock:
            job = _jobs.get(job_id)
            if not job or job["status"] == "canceled":
                continue
            params = generation_request.deep_copy(job["params"])
            kind = job["kind"]
            title = job["title"]
        started = time.time()
        awake = False
        monitor_stop = threading.Event()
        monitor = None
        try:
            # One mutex covers resource checks, model loading, and generation so another client cannot load right after a check.
            with safety.gpu_slot():
                if not _resume.is_set():
                    _queue.put(job_id)
                    continue
                safety.require_battery()
                check = guard.preflight(title)
                if not check.get("ok", False):
                    raise RuntimeError(str(check.get("reason") or "资源不足，被安全阀拦下"))
                with _lock:
                    job = _jobs.get(job_id)
                    if not job or job["status"] == "canceled":
                        continue
                    if not _resume.is_set():
                        _queue.put(job_id)
                        continue
                    job["status"] = "running"
                    job["started_at"] = _now()
                    task_store.save(job)
                _running_id = job_id
                guard.hold_awake()
                awake = True
                monitor = threading.Thread(target=_monitor_job, args=(job_id, monitor_stop),
                                           name="sd-runtime-guard", daemon=True)
                monitor.start()
                if kind == "txt2img":
                    images = _run_txt2img(job_id, params)
                elif kind == "img2img":
                    images = _run_img2img(job_id, params)
                elif kind == "upscale":
                    images = _run_upscale(job_id, params)
                else:
                    raise ValueError(f"未知任务类型：{kind}")
                with _lock:
                    canceled = bool(_jobs.get(job_id, {}).get("cancel_requested"))
                    safety_reason = _jobs.get(job_id, {}).get("safety_interrupted")
                if safety_reason:
                    _set(job_id, status="failed", images=images, error=safety_reason,
                         can_retry=kind in ("txt2img", "img2img"),
                         duration=round(time.time() - started, 1), finished_at=_now())
                    continue
                status = "canceled" if canceled else "done"
                if not images and not canceled:
                    raise RuntimeError("后端没有返回图片")
                _set(job_id, status=status, images=images,
                     duration=round(time.time() - started, 1), finished_at=_now())
        except Exception as exc:                  # noqa: BLE001 - any failure must land in task status.
            reason = str(exc) or type(exc).__name__
            if safety.is_memory_failure(exc):
                pause(reason)
            with _lock:
                current = _jobs.get(job_id)
                if current and current["status"] != "canceled":
                    canceled = bool(current.get("cancel_requested")) and not current.get("safety_interrupted")
                    current.update(status="canceled" if canceled else "failed", error=None if canceled else reason[:800],
                                   can_retry=not canceled and kind in ("txt2img", "img2img"),
                                   duration=round(time.time() - started, 1), finished_at=_now())
                    task_store.save(current)
        finally:
            monitor_stop.set()
            if monitor:
                monitor.join(timeout=5)
            if awake:
                guard.release_awake()
                guard.note_job_finished(title)
            with _lock:
                completed = _jobs.get(job_id)
                if completed and completed["status"] in ("done", "failed", "canceled"):
                    completed["params"] = {}
            params.clear()
            _running_id = None


def _controlnet_alwayson(params: dict) -> dict:
    """Restore lightweight ControlNet units from queued tasks into alwayson blocks for the current request, reading and base64-encoding images only here since submission stores only image_id and params are cleared after completion or failure so reference data URLs do not linger."""
    raw_units = params.get("controlnets") or []
    if not isinstance(raw_units, list):
        return {}
    units: list[dict] = []
    for raw in raw_units:
        if not isinstance(raw, dict):
            continue
        if comfy_compat.enabled() and not comfy_compat.active_control_unit(raw):
            continue
        unit = generation_request.deep_copy(raw)
        image_id = str(unit.pop("image_id", "") or "").strip()
        if not unit.get("image") and image_id:
            if ".." in image_id or "/" in image_id or "\\" in image_id:
                raise RuntimeError("ControlNet 参考图文件名不对")
            path = UPLOADS_DIR / image_id
            if not path.is_file():
                raise RuntimeError(f"ControlNet 参考图已不存在：{image_id}")
            mime = mimetypes.guess_type(path.name)[0] or "image/png"
            unit["image"] = (f"data:{mime};base64,"
                             f"{base64.b64encode(path.read_bytes()).decode('ascii')}")
        if unit.get("image"):
            units.append(unit)
    return a1111.build_controlnets(units) if units else {}


def _alwayson_for_job(params: dict) -> dict:
    """Always builds alwayson from the current task without merging any previous task extension state."""
    alwayson = generation_request.deep_copy(params.get("alwayson") or {})
    if "ControlNet" not in alwayson:
        alwayson.update(_controlnet_alwayson(params))
    return alwayson


def _run_txt2img(job_id: str, params: dict) -> list[int]:
    return _run_generation_batch(job_id, params, _run_txt2img_one)


def _run_generation_batch(job_id: str, params: dict, generate_one) -> list[int]:
    seeds = params.get("_seed_plan") or [int(params.get("seed", -1))]
    existing = gallery.group_images(params["_group_id"]) if params.get("_group_id") else []
    done = {int(row["group_index"]): row["id"] for row in existing}
    for index, seed in enumerate(seeds):
        if index in done:
            continue
        current = get(job_id) or {}
        if current.get("cancel_requested") or current.get("safety_interrupted"):
            break
        _set(job_id, current_index=index + 1)
        one = {**params, "seed": seed, "batch_count": 1, "_group_index": index}
        ids = generate_one(job_id, one)
        if ids:
            done[index] = ids[0]
            _set(job_id, images=[done[i] for i in sorted(done)])
        current = get(job_id) or {}
        if current.get("cancel_requested") or current.get("safety_interrupted"):
            break
        if len(ids) != 1:
            raise RuntimeError(f"第 {index + 1} 张未完整保存，可使用原种子重试")
    return [done[i] for i in sorted(done)]


def _run_txt2img_one(job_id: str, params: dict) -> list[int]:
    prompt_to_send = params.get("prompt", "")
    model_name = params.get("model")
    moss_source = str(params.get("prompt_original") or prompt_to_send)
    if (
        model_name
        and params.get("moss_auto_expand")
        and resources.checkpoint_capabilities(model_name).get("workflow") == "moss_image"
        and moss_prompt.should_auto_expand(moss_source)
    ):
        expanded = moss_prompt.expand_prompt(
            moss_source,
            width=int(params.get("width", 1024)),
            height=int(params.get("height", 1024)),
            mode="auto",
            seed=int(params.get("seed", -1)),
        )
        if expanded.get("prompt"):
            prompt_to_send = expanded["prompt"]
            editor = params.get("prompt_editor")
            editor = {**(editor if isinstance(editor, dict) else {}),
                      "moss_expanded": True,
                      "moss_expand_engine": expanded.get("engine", ""),
                      "moss_expand_mode": expanded.get("mode", "caption")}
            params = {**params, "prompt": prompt_to_send, "prompt_editor": editor}
    payload = a1111.build_txt2img(
        prompt=prompt_to_send,
        negative=params.get("negative", ""),
        model=params.get("model"),
        loras=params.get("loras") or [],
        width=int(params.get("width", 832)),
        height=int(params.get("height", 1216)),
        steps=int(params.get("steps", 28)),
        cfg=float(params.get("cfg", 5.5)),
        sampler=params.get("sampler", "Euler a"),
        scheduler=params.get("scheduler", "Automatic"),
        seed=int(params.get("seed", -1)),
        batch_count=int(params.get("batch_count", 1)),
        hires=params.get("hires"),
        alwayson=_alwayson_for_job(params) or None,
    )
    audit = generation_request.request_audit(
        "txt2img", payload, request_id=_request_id(params), loras=params.get("loras"))
    audit["attention"] = params.get("attention") or {}
    audit["prompt_original_sha256"] = generation_request.digest_text(
        params.get("prompt_original") or params.get("prompt", ""))
    audit["prompt_original_length"] = len(
        str(params.get("prompt_original") or params.get("prompt", "")))
    try:
        resp = a1111.txt2img(payload)
    except Exception as exc:
        audit.update({"ok": False, "error_type": type(exc).__name__,
                      "error_sha256": generation_request.digest_text(str(exc))})
        _record_audit(job_id, audit)
        raise
    expected_model = str((payload.get("override_settings") or {}).get("sd_model_checkpoint") or "")
    audit = generation_request.with_response(
        audit, resp, expected_model=expected_model, expected_loras=params.get("loras"))
    audit["ok"] = True
    _record_audit(job_id, audit)
    current = get(job_id) or {}
    if current.get("safety_interrupted"):
        raise RuntimeError(current["safety_interrupted"])
    if current.get("cancel_requested"):
        return []
    # Persist and record the full prompt including LoRA tags with name and weight, otherwise the LoRA used cannot be reconstructed from the image.
    params = {**params, "prompt": payload["prompt"]}
    try:
        info = json.loads(resp.get("info") or "{}")
    except json.JSONDecodeError:
        info = {}
    seeds = info.get("all_seeds") or [info.get("seed", params.get("seed"))]
    saved = _store_images(
        resp.get("images") or [], params, seeds, source="generate", source_id=None,
    )
    return saved


def _run_img2img(job_id: str, params: dict) -> list[int]:
    if len(params.get("_seed_plan") or []) > 1:
        return _run_generation_batch(job_id, params, _run_img2img_one)
    return _run_img2img_one(job_id, params)


def _run_img2img_one(job_id: str, params: dict) -> list[int]:
    """Use img2img with a library image source_id or upload upload_id as the base, sending it at original size and preserving mask or alpha pixels at the same size without resizing or changing the original; lower denoise stays closer to the base with 0.45 to 0.55 for clothes and 0.55 to 0.65 for characters, and mask_id adds an inpaint mask redrawing only masked areas."""
    source_id = params.get("source_id")
    upload_id = str(params.get("upload_id") or "").strip()
    if source_id not in (None, ""):
        row = gallery.get_image(int(source_id))
        if not row:
            raise RuntimeError(f"图库里找不到 #{source_id}")
        src = Path(row["path"])
        source_id = int(source_id)
    elif upload_id:
        if ".." in upload_id or "/" in upload_id or "\\" in upload_id:
            raise RuntimeError("底图文件名不对")
        src = UPLOADS_DIR / upload_id
        source_id = None
    else:
        raise RuntimeError("没有选底图")
    if not src.is_file():
        raise RuntimeError(f"底图已经不在了：{src}")

    # Use the image real dimensions, not gallery record values, which may not match the file.
    src_size = _image_size(src)

    mask_id = str(params.get("mask_id") or "").strip()
    mask_raw = None
    if mask_id:
        if ".." in mask_id or "/" in mask_id or "\\" in mask_id:
            raise RuntimeError("底图文件名不对")
        mask_path = UPLOADS_DIR / mask_id
        if not mask_path.is_file():
            raise RuntimeError(f"蒙版已经不在了：{mask_path}")
        mask_raw = _fit_mask(mask_path.read_bytes(), *src_size)

    # Validate format, guard corrupt images, and check bounded positive integers without scaling so original pixels reach the backend unchanged.
    source_bytes, mask_raw, source_size, original_size = safety.prepare_source(
        src.read_bytes(), mask_raw)
    src_width, src_height = source_size
    mask_b64 = a1111.b64encode_image(mask_raw) if mask_raw is not None else None

    # Texture mode: composite a transparent base onto the canvas color before sending to A1111 and keep alpha archived to restore after generation.
    texture_info = None
    if params.get("keep_alpha", True):
        source_bytes, texture_info = _prepare_texture(source_bytes)

    payload = a1111.build_img2img(
        prompt=params.get("prompt", ""),
        negative=params.get("negative", ""),
        model=params.get("model"),
        init_image_b64=a1111.b64encode_image(source_bytes),
        denoise=float(params.get("denoise", 0.55)),
        width=src_width,
        height=src_height,
        loras=params.get("loras") or [],
        steps=int(params.get("steps", 28)),
        cfg=float(params.get("cfg", 5.5)),
        sampler=params.get("sampler", "Euler a"),
        scheduler=params.get("scheduler", "Automatic"),
        seed=int(params.get("seed", -1)),
        alwayson=_alwayson_for_job(params) or None,
        mask_b64=mask_b64,
        mask_blur=int(params.get("mask_blur", 8)),
        inpaint_full_res=bool(params.get("inpaint_full_res", True)),
        inpaint_full_res_padding=int(params.get("inpaint_full_res_padding", 32)),
        inpainting_fill=int(params.get("inpainting_fill", 1)),
        mask_round=bool(params.get("mask_round", False)),
    )
    audit = generation_request.request_audit(
        "img2img", payload, request_id=_request_id(params), loras=params.get("loras"))
    audit["attention"] = params.get("attention") or {}
    audit["prompt_original_sha256"] = generation_request.digest_text(
        params.get("prompt_original") or params.get("prompt", ""))
    audit["prompt_original_length"] = len(
        str(params.get("prompt_original") or params.get("prompt", "")))
    try:
        resp = a1111.img2img(payload)
    except Exception as exc:
        audit.update({"ok": False, "error_type": type(exc).__name__,
                      "error_sha256": generation_request.digest_text(str(exc))})
        _record_audit(job_id, audit)
        raise
    expected_model = str((payload.get("override_settings") or {}).get("sd_model_checkpoint") or "")
    audit = generation_request.with_response(
        audit, resp, expected_model=expected_model, expected_loras=params.get("loras"))
    audit["ok"] = True
    _record_audit(job_id, audit)
    images = resp.get("images") or []
    current = get(job_id) or {}
    if current.get("safety_interrupted"):
        raise RuntimeError(current["safety_interrupted"])
    if current.get("cancel_requested"):
        return []
    if texture_info:
        # Generation is RGB; restore the original alpha channel to RGBA so transparent textures round-trip.
        images = [_restore_alpha(one, texture_info) for one in images]
    # Disk and database both use the full prompt containing lora tags, following the same rule as txt2img.
    base = {"width": src_width, "height": src_height}
    params = {**params, "prompt": payload["prompt"], **base, "source_id": source_id,
              "texture": bool(texture_info)}
    try:
        info = json.loads(resp.get("info") or "{}")
    except json.JSONDecodeError:
        info = {}
    seeds = info.get("all_seeds") or [info.get("seed")]
    return _store_images(images, params, seeds,
                         source="inpaint" if mask_id else "img2img", source_id=source_id)


def _image_size(path: Path) -> tuple[int, int]:
    from PIL import Image
    try:
        with Image.open(path) as image:
            return image.size
    except OSError as exc:
        raise RuntimeError(f"底图读不出来：{exc}") from exc


def _fit_mask(raw: bytes, width: int, height: int) -> bytes:
    """Resize the mask to the base image size and convert it to RGBA with alpha as mask opacity because A1111 uses alpha as a mask only for RGBA images that are not fully opaque."""
    from io import BytesIO
    from PIL import Image
    with Image.open(BytesIO(raw)) as opened:
        image = opened
        if image.size != (width, height):
            image = image.resize((width, height), Image.LANCZOS)
        if image.mode != "RGBA":
            alpha = image.convert("L")
            rgba = Image.new("RGBA", image.size, (255, 255, 255, 0))
            rgba.putalpha(alpha)
            image = rgba
        buffer = BytesIO()
        image.save(buffer, format="PNG")
    return buffer.getvalue()


# Texture (transparent) mode
#
# The A1111 pipeline is RGB only, so RGBA base images are flattened onto the configured background color (white by default); preserve alpha by compositing onto a high-contrast backdrop before sending, then restore original alpha and un-premultiply backdrop contamination on return for clean antialiased RGBA edges.

MATTE_CANDIDATES = [
    (255, 0, 255),   # Magenta.
    (0, 255, 0),     # Pure green.
    (0, 200, 255),   # Cyan-blue.
    (255, 128, 0),   # Orange.
    (255, 255, 0),   # Yellow
    (0, 0, 255),     # Blue.
]


def _pick_matte(rgb, alpha) -> tuple[int, int, int]:
    """Pick a backdrop color farthest from the subject color using the 5th percentile distance to avoid outlier pixels."""
    import numpy as np

    mask = np.asarray(alpha) > 200
    if not mask.any():
        return MATTE_CANDIDATES[0]
    pixels = np.asarray(rgb)[mask].astype(np.float32)
    if pixels.shape[0] > 20000:
        idx = np.random.default_rng(0).choice(pixels.shape[0], 20000, replace=False)
        pixels = pixels[idx]
    best, best_score = MATTE_CANDIDATES[0], -1.0
    for candidate in MATTE_CANDIDATES:
        dist = np.linalg.norm(pixels - np.asarray(candidate, np.float32), axis=1)
        score = float(np.percentile(dist, 5))
        if score > best_score:
            best, best_score = candidate, score
    return best


def _prepare_texture(raw: bytes):
    """Inpaint masking mode returns PNG bytes to send to A1111 along with restore info, returning the original unchanged when there are no transparent pixels."""
    from io import BytesIO
    from PIL import Image

    with Image.open(BytesIO(raw)) as opened:
        if "A" not in opened.getbands() and "transparency" not in opened.info:
            return raw, None
        rgba = opened.convert("RGBA")
    alpha = rgba.getchannel("A")
    if alpha.getextrema()[0] == 255:
        return raw, None
    rgb = rgba.convert("RGB")
    matte = _pick_matte(rgb, alpha)
    flat = Image.new("RGB", rgba.size, matte)
    flat.paste(rgb, (0, 0), alpha)
    buffer = BytesIO()
    flat.save(buffer, format="PNG")
    return buffer.getvalue(), {"alpha": alpha, "rgb": rgb, "matte": matte}


def _restore_alpha(b64: str, info: dict, *, edge_lo: float = 0.35,
                   edge_hi: float = 0.9, protect_band: int = 2) -> str:
    """Restore the original alpha onto output images while removing matte color contamination, returning an RGBA PNG as base64."""
    import base64
    import numpy as np
    from io import BytesIO
    from PIL import Image, ImageFilter

    with Image.open(BytesIO(a1111.b64decode_image(b64))) as opened:
        out = opened.convert("RGB")
    alpha = info["alpha"]
    original = info["rgb"]
    if out.size != alpha.size:
        out = out.resize(alpha.size, Image.LANCZOS)

    a = np.asarray(alpha, dtype=np.float32) / 255.0
    o = np.asarray(out, dtype=np.float32)
    c0 = np.asarray(original, dtype=np.float32)
    matte = np.asarray(info["matte"], dtype=np.float32)
    a3 = a[..., None]
    inv = np.clip((o - (1.0 - a3) * matte) / np.maximum(a3, 1e-3), 0, 255)
    base = np.where((a < 0.10)[..., None], c0, inv)
    t = np.clip((a3 - edge_lo) / max(edge_hi - edge_lo, 1e-6), 0.0, 1.0)
    t = t * t * (3.0 - 2.0 * t)
    rgb = c0 * (1.0 - t) + base * t
    if protect_band:
        solid = alpha.point(lambda v: 255 if v > 127 else 0).filter(
            ImageFilter.MinFilter(protect_band * 2 + 1))
        band = (np.asarray(alpha) > 0) & (np.asarray(solid) == 0)
        rgb = np.where(band[..., None], c0, rgb)

    merged = Image.fromarray(np.dstack([
        np.rint(np.clip(rgb, 0, 255)).astype(np.uint8),
        np.asarray(alpha, dtype=np.uint8)]))
    buffer = BytesIO()
    merged.save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def _tile_positions(total: int, tile: int, overlap: int, align: int) -> list[tuple[int, int]]:
    if total <= tile:
        return [(0, total)]
    step = max(align, ((tile - overlap) // align) * align)
    starts = list(range(0, max(1, total - tile + 1), step))
    last = total - tile
    if starts[-1] != last:
        starts.append(last)
    return [(s, s + tile) for s in starts]


def _feather_mask(h: int, w: int, overlap: int,
                  *, left: bool, right: bool, top: bool, bottom: bool):
    import numpy as np
    wx = np.ones(w, dtype=np.float32)
    wy = np.ones(h, dtype=np.float32)
    ov_x = min(overlap, w // 2)
    ov_y = min(overlap, h // 2)
    if ov_x > 1:
        ramp_x = 0.5 - 0.5 * np.cos(np.linspace(0.0, np.pi, ov_x, dtype=np.float32))
        if left:
            wx[:ov_x] = ramp_x
        if right:
            wx[-ov_x:] = ramp_x[::-1]
    if ov_y > 1:
        ramp_y = 0.5 - 0.5 * np.cos(np.linspace(0.0, np.pi, ov_y, dtype=np.float32))
        if top:
            wy[:ov_y] = ramp_y
        if bottom:
            wy[-ov_y:] = ramp_y[::-1]
    return (wy[:, None] * wx[None, :])[:, :, None]


def _check_upscale_active(job_id):
    with _lock:
        job = _jobs.get(job_id) or {}
        if job.get("safety_interrupted"):
            raise RuntimeError(job["safety_interrupted"])
        if job.get("cancel_requested") or job.get("status") == "canceled":
            raise RuntimeError("任务已取消")


def _refine_upscaled_image(
    job_id: str,
    image_b64: str,
    row: dict,
    params: dict,
    strength: float,
) -> str:
    """Apply low-strength diffusion detail correction to upscaled images using the original base model, with automatic tiled feathered stitching for 8 GB VRAM."""
    from io import BytesIO
    import numpy as np
    from PIL import Image

    # Prefer the original image base model and fall back to the selected or default base model if it is gone or unavailable.
    candidates = [
        str(row.get("model") or "").strip(),
        str(params.get("fallback_model") or "").strip(),
    ]
    model = ""
    cap = {}
    for cand in candidates:
        if not cand:
            continue
        c = resources.checkpoint_capabilities(cand)
        if c.get("supported"):
            model = cand
            cap = c
            break
    if not model:
        defaults = resources.effective_defaults(resources.load_settings())
        default_m = str(defaults.get("default_model") or "").strip()
        if default_m:
            c = resources.checkpoint_capabilities(default_m)
            if c.get("supported"):
                model = default_m
                cap = c
    if not model:
        return image_b64

    workflow = str(cap.get("workflow") or "sdxl")
    alignment = 16 if workflow == "moss_image" else 8
    import model_generation_presets
    preset = model_generation_presets.rule_preset({"family": workflow, "name": model})
    steps = int(preset.get("steps") or 28)
    if workflow == "moss_image":
        steps = min(steps, 30)
    elif preset.get("variant") == "anima-turbo":
        steps = max(8, min(steps, 12))
    else:
        steps = min(steps, 26)
    cfg = float(preset.get("cfg") if preset.get("cfg") is not None else 3.5)
    sampler = str(preset.get("sampler") or "Euler")
    scheduler = str(preset.get("scheduler") or "SGM Uniform")
    prompt = str(row.get("prompt") or row.get("prompt_original") or "").strip()
    negative = str(row.get("negative") or "").strip()
    try:
        seed = int(row.get("seed")) if row.get("seed") not in (None, "") else -1
    except (TypeError, ValueError):
        seed = -1

    raw = a1111.b64decode_image(image_b64)
    with Image.open(BytesIO(raw)) as opened:
        base_img = opened.convert("RGB")
    w, h = base_img.size

    def _encode_png(im: Image.Image) -> str:
        buf = BytesIO()
        im.save(buf, format="PNG")
        return a1111.b64encode_image(buf.getvalue())

    def _run_tile(tile_im: Image.Image) -> Image.Image:
        tw, th = tile_im.size
        aw = max(alignment, (tw // alignment) * alignment)
        ah = max(alignment, (th // alignment) * alignment)
        work_im = tile_im if (aw == tw and ah == th) else tile_im.resize((aw, ah), Image.Resampling.LANCZOS)
        payload = a1111.build_img2img(
            init_image_b64=_encode_png(work_im),
            prompt=prompt,
            negative=negative,
            model=model,
            loras=[],
            width=aw,
            height=ah,
            steps=steps,
            cfg=cfg,
            sampler=sampler,
            scheduler=scheduler,
            seed=seed,
            denoise=float(strength),
        )
        _check_upscale_active(job_id)
        res = a1111.img2img(payload)
        _check_upscale_active(job_id)
        imgs = res.get("images") or []
        if not imgs:
            return tile_im
        with Image.open(BytesIO(a1111.b64decode_image(imgs[0]))) as out_im:
            rgb = out_im.convert("RGB")
            return rgb if rgb.size == (tw, th) else rgb.resize((tw, th), Image.Resampling.LANCZOS)

    # 8 GB VRAM safe threshold: full-image redraw at or below 1280x1280 with longest side at or below 1408, otherwise tile automatically.
    if w * h <= 1280 * 1280 and max(w, h) <= 1408:
        refined = _run_tile(base_img)
        return _encode_png(refined)

    tile_w = min(1024, max(alignment, (w // alignment) * alignment))
    tile_h = min(1024, max(alignment, (h // alignment) * alignment))
    overlap = 128
    xs = _tile_positions(w, tile_w, overlap, alignment)
    ys = _tile_positions(h, tile_h, overlap, alignment)

    base_arr = np.asarray(base_img, dtype=np.float32)
    acc = np.zeros_like(base_arr, dtype=np.float32)
    wsum = np.zeros((h, w, 1), dtype=np.float32)

    # Precompute per-tile texture or edge strength and skip smooth sky or solid-color blocks to avoid hallucination and speed up processing.
    tile_specs = []
    for yi, (y0, y1) in enumerate(ys):
        for xi, (x0, x1) in enumerate(xs):
            patch = base_arr[y0:y1, x0:x1]
            gray = patch.mean(axis=2)
            edge = float(np.abs(np.diff(gray, axis=0)).mean() + np.abs(np.diff(gray, axis=1)).mean())
            tile_specs.append((yi, xi, x0, y0, x1, y1, edge))
    max_edge = max((t[6] for t in tile_specs), default=0.0)

    for yi, xi, x0, y0, x1, y1, edge in tile_specs:
        _check_upscale_active(job_id)
        mask = _feather_mask(
            y1 - y0, x1 - x0, overlap,
            left=(xi > 0), right=(xi < len(xs) - 1),
            top=(yi > 0), bottom=(yi < len(ys) - 1),
        )
        # Keep clean upscaled pixels in smooth areas such as cloudless sky or smooth gradient water and redraw only regions with subjects or sharp texture.
        if edge < 1.8 and edge < max_edge * 0.5:
            tile_arr = base_arr[y0:y1, x0:x1]
        else:
            tile_im = base_img.crop((x0, y0, x1, y1))
            refined_im = _run_tile(tile_im)
            tile_arr = np.asarray(refined_im, dtype=np.float32)
        acc[y0:y1, x0:x1] += tile_arr * mask
        wsum[y0:y1, x0:x1] += mask

    merged = np.clip(acc / np.maximum(wsum, 1e-6), 0.0, 255.0).astype(np.uint8)
    return _encode_png(Image.fromarray(merged, mode="RGB"))


def _run_upscale(job_id: str, params: dict) -> list[int]:
    source_id = int(params.get("source_id"))
    row = gallery.get_image(source_id)
    if not row:
        raise RuntimeError(f"图库里找不到 #{source_id}")
    src = Path(row["path"])
    if not src.exists():
        raise RuntimeError(f"原图已经不在：{src}")
    width, height = _image_size(src)
    safety.validate_params("upscale", {**params, "width": width, "height": height})

    detail_refine = max(0.0, min(0.5, float(params.get("detail_refine") or 0.0)))
    payload = a1111.build_extras(
        image_b64=a1111.b64encode_image(src.read_bytes()),
        resize=float(params.get("resize", 2.0)),
        upscaler_1=params.get("upscaler", "4x-UltraSharp"),
        upscaler_2=params.get("upscaler_2", "None"),
        upscaler_2_visibility=float(params.get("upscaler_2_visibility", 0.0)),
        codeformer_visibility=0.0 if detail_refine > 0 else float(params.get("codeformer", 0.0)),
        codeformer_weight=float(params.get("codeformer_weight", 0.5)),
        target_width=params.get("target_width"),
        target_height=params.get("target_height"),
    )
    audit = generation_request.request_audit(
        "upscale", payload, request_id=_request_id(params))
    try:
        resp = a1111.extra_single_image(payload)
    except Exception as exc:
        audit.update({"ok": False, "error_type": type(exc).__name__,
                      "error_sha256": generation_request.digest_text(str(exc))})
        _record_audit(job_id, audit)
        raise
    audit.update({"ok": True, "infotext": {"available": False}})
    _record_audit(job_id, audit)
    _check_upscale_active(job_id)
    image_b64 = resp.get("image")
    if not image_b64:
        return []
    upscaler_label = str(params.get("upscaler") or "4x-UltraSharp")
    if detail_refine > 0:
        image_b64 = _refine_upscaled_image(job_id, image_b64, row, params, detail_refine)
        upscaler_label = f"{upscaler_label} + detail {int(round(detail_refine * 100))}%"
    out_params = {
        **params,
        "upscaler": upscaler_label,
        "prompt": row.get("prompt", ""),
        "prompt_original": row.get("prompt_original", ""),
        "negative": row.get("negative", ""),
        "model": row.get("model", ""),
        "width": row.get("width"),
        "height": row.get("height"),
        "seed": row.get("seed"),
        "steps": row.get("steps"),
        "cfg": row.get("cfg"),
    }
    _check_upscale_active(job_id)
    return _store_images([image_b64], out_params, [row.get("seed")],
                         source="upscale", source_id=source_id)


def _store_images(images: list[str], params: dict, seeds: list, *,
                  source: str, source_id: int | None) -> list[int]:
    saved: list[int] = []
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    for i, b64 in enumerate(images):
        try:
            raw = a1111.b64decode_image(b64)
        except ValueError:
            continue
        seed = seeds[i] if i < len(seeds or []) and i < len(seeds or []) else (seeds[0] if seeds else "")
        try:
            seed_int = int(seed)
        except (TypeError, ValueError):
            seed_int = -1
        # The final size follows the returned image because hires, Extras, and extensions can all change the final width and height.
        from io import BytesIO
        from PIL import Image
        with Image.open(BytesIO(raw)) as image:
            width, height = image.size
        hires = dict(params["hires"]) if params.get("hires") else None
        if hires and source == "generate":
            # Store the sampling base size and final output size separately so the result is not multiplied by the scale factor twice.
            hires.update(base_width=params.get("width"), base_height=params.get("height"))
        inpaint_label = None
        if source == "inpaint":
            inpaint_label = (f"mask blur {int(params.get('mask_blur', 8))}, only masked, "
                             f"denoise {float(params.get('denoise', 0.75))}")
            if params.get("texture"):
                inpaint_label += ", texture (alpha kept)"
        param_text = a1111.format_parameters(
            prompt=params.get("prompt", ""),
            negative=params.get("negative", ""),
            steps=int(params.get("steps") or 28),
            sampler=params.get("sampler") or "Euler a",
            scheduler=params.get("scheduler") or "Automatic",
            cfg=float(params.get("cfg") or 5.5),
            seed=seed_int,
            width=int(width or 0),
            height=int(height or 0),
            model=params.get("model") or "",
            hires=hires,
            # Write denoising strength into PNG metadata for img2img and inpaint so results can be reproduced instead of lacking that value.
            denoise=(float(params["denoise"]) if params.get("denoise") is not None
                     and source in ("img2img", "inpaint") else None),
            adetailer=params.get("adetailer"),
            controlnet=params.get("controlnet"),
            inpaint=inpaint_label,
        )
        if hires and source == "generate":
            param_text += f", Generation size: {hires['base_width']}x{hires['base_height']}"
        record = {
            "prompt": params.get("prompt", ""),
            "prompt_original": params.get("prompt_original", ""),
            "prompt_editor": params.get("prompt_editor", {}),
            "negative": params.get("negative", ""),
            "model": params.get("model") or "",
            # The gallery must restore the outfit and version layer instead of inferring names and weights only from LoRA tags in the prompt, so group must be saved with the generation snapshot.
            "loras": (json.dumps(params.get("loras") or [], ensure_ascii=False)
                      if params.get("loras") else ""),
            "generation_settings": params.get("generation_settings") or {},
            "sampler": params.get("sampler") or "",
            "scheduler": params.get("scheduler") or "",
            "steps": params.get("steps"),
            "cfg": params.get("cfg"),
            "seed": seed_int,
            "width": width,
            "height": height,
            "hires": json.dumps(hires, ensure_ascii=False) if hires else "",
            "upscaler": params.get("upscaler", "") if source == "upscale" else "",
            "adetailer": params.get("adetailer", ""),
            "controlnet": params.get("controlnet", ""),
            "controlnets": json.dumps(params.get("controlnets") or [], ensure_ascii=False),
            "source": source,
            "batch": f"job:{source_id}" if source_id else "client",
            "group_id": params.get("_group_id", ""),
            "group_size": params.get("_group_size", 1),
            "group_index": params.get("_group_index", 0),
        }
        if source == "generate":
            stem = f"{stamp}_{seed_int}_{i}"
        elif source == "img2img":
            stem = f"{stamp}_i2i{source_id if source_id else 'up'}_{i}"
        elif source == "inpaint":
            stem = f"{stamp}_inp{source_id if source_id else 'up'}_{i}"
        else:
            stem = f"{stamp}_up{source_id}_{i}"
        image_id = gallery.save_generated(
            raw, stem=stem, param_text=param_text, record=record,
        )
        if image_id:
            saved.append(image_id)
    return saved
