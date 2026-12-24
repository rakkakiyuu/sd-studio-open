"""Run the local HTTP service with standard-library ThreadingHTTPServer serving the frontend API and static pages, binding desktop access to 127.0.0.1 and requiring a local-CA client certificate on the mobile port so unpaired devices can only reach /api/pair/claim."""

from __future__ import annotations

import base64
import binascii
import email.utils
import hashlib
import http.client
import io
import json
import math
import mimetypes
import os
import re
import secrets
import shutil
import ssl
import struct
import subprocess
import threading
import tempfile
import time
import traceback
import urllib.parse
import urllib.request
import uuid
import zipfile
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import a1111
import comfy_compat
import detect
import engine
import gallery
import gallery_batch
from gallery_operations import GalleryMaintenance, export_images
import guard
import jobs
import generation_request
import generation_safety as safety
import pairing
import prompt_attention
import resources
import model_generation_presets
import online_catalog
import update
import settings_store
from paths import (A1111_CKPT_DIR, A1111_MODELS, API_VERSION, APP_DIST_DIR, BACKEND, BACKEND_KIND,
                   BACKEND_NOTE, BACKEND_SOURCE, CLIENT_DIR, CLIENT_PORT, CLIENT_VERSION,
                   PRODUCT_ID, PUBLIC_VERSION, RELEASE_CHANNEL,
                   CUSTOM_LIBRARY_PATH, DATA_DIR, DEFAULT_SETTINGS,
                   DETECT_CACHE_PATH, DOWNLOADS_STATE_PATH, EXPORT_DIR, LOGS_DIR,
                   MOBILE_PORT, SETTINGS_PATH,
                   IMAGES_DIR, OUT_DIR, POSES_DIR, SHELL_MIN_VERSION, THUMBS_DIR,
                   UPLOADS_DIR, WEB_DIR, ensure_dirs)
import download_metadata
from negative_prompts import upgrade_negative

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("application/vnd.android.package-archive", ".apk")

_gallery_deletions = gallery_batch.DeletionJobs(gallery.delete_images)

# Immutable files like images may be cached by the browser for one day with an ETag that invalidates immediately on change, while pages and APIs remain no-store so frontend and mobile updates appear after refresh.
IMAGE_CACHE = "private, max-age=86400"
ONLINE_IMAGE_CACHE = "private, max-age=604800, immutable"

# User-initiated exit marker: the UI Exit writes it and the tray exits too; previously exit only closed the client while the tray icon stayed lit and Open UI showed only connection refused, making shutdown invisible (2026-09-28 requirement that exit be visible).
QUIT_MARKER = LOGS_DIR / "client-quit.marker"

_DIAGNOSTIC_LOGS = (
    "startup.log", "launcher.log", "client.log", "client.err.log",
    "comfyui.log", "guard.log", "generation-audit.jsonl", "tray.log",
)
_LOG_TAIL_BYTES = 64 * 1024
_PRIVATE_LOG_LINE = re.compile(
    r"authorization|cookie|\bbearer\b|(?:\b|[_-])token\b|api[ _-]?key|secret|password|"
    r"pair(?:ing)?[ _-]?code|prompt[\w _-]*[\x22']?\s*[:=]|"
    r"密钥|令牌|配对码|密码|提示词|パスワード|ペアリングコード|"
    r"\b[a-z]:[\\/]|https?://|\\\\[^\\\s]+\\|/(?:home|Users)/",
    re.IGNORECASE,
)


_TASKBAR_GUARD_STARTED = False
_TASKBAR_ICON_HANDLES: list[int] = []


def _start_taskbar_icon_guard() -> None:
    """Background guard that rewrites a sharp high-DPI HICON when an Edge or Chrome app window resets to a low-resolution 16px gray icon after page navigation."""
    global _TASKBAR_GUARD_STARTED
    if os.name != "nt" or _TASKBAR_GUARD_STARTED:
        return
    _TASKBAR_GUARD_STARTED = True

    def _guard() -> None:
        ico_path = WEB_DIR / "favicon.ico"
        if not ico_path.exists():
            return
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            try:
                user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
            except Exception:
                pass
            WM_GETICON = 0x007F
            WM_SETICON = 0x0080
            ICON_SMALL = 0
            ICON_BIG = 1
            IMAGE_ICON = 1
            LR_LOADFROMFILE = 0x0010

            cx_big = max(48, int(user32.GetSystemMetrics(11) or 48))
            cy_big = max(48, int(user32.GetSystemMetrics(12) or 48))
            cx_sm = max(24, int(user32.GetSystemMetrics(49) or 24))
            cy_sm = max(24, int(user32.GetSystemMetrics(50) or 24))
            user32.LoadImageW.restype = wintypes.HANDLE
            user32.SendMessageW.restype = wintypes.LPARAM
            h_big = user32.LoadImageW(None, str(ico_path), IMAGE_ICON, cx_big, cy_big, LR_LOADFROMFILE)
            h_sm = user32.LoadImageW(None, str(ico_path), IMAGE_ICON, cx_sm, cy_sm, LR_LOADFROMFILE)
            if not h_big and not h_sm:
                return
            _TASKBAR_ICON_HANDLES.extend([int(h_big or 0), int(h_sm or 0)])
            big_val = int(h_big or 0)
            sm_val = int(h_sm or 0)

            EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

            def _cb(hwnd, _lparam):
                if not user32.IsWindowVisible(hwnd):
                    return True
                cls_buf = ctypes.create_unicode_buffer(64)
                user32.GetClassNameW(hwnd, cls_buf, 64)
                if not cls_buf.value.startswith("Chrome_WidgetWin_"):
                    return True
                title_buf = ctypes.create_unicode_buffer(256)
                user32.GetWindowTextW(hwnd, title_buf, 256)
                if title_buf.value == "SD Studio" or title_buf.value.startswith("SD Studio"):
                    if big_val:
                        cur_big = int(user32.SendMessageW(hwnd, WM_GETICON, ICON_BIG, 0) or 0)
                        if cur_big != big_val:
                            user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, big_val)
                    if sm_val:
                        cur_sm = int(user32.SendMessageW(hwnd, WM_GETICON, ICON_SMALL, 0) or 0)
                        if cur_sm != sm_val:
                            user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, sm_val)
                return True

            cb_ref = EnumWindowsProc(_cb)
            while True:
                try:
                    user32.EnumWindows(cb_ref, 0)
                except Exception:
                    pass
                time.sleep(2.0)
        except Exception:
            pass

    threading.Thread(target=_guard, daemon=True, name="taskbar-icon-guard").start()


def _diagnostic_zip() -> bytes:
    installer = CLIENT_DIR.parent / "installer"
    sources = [(LOGS_DIR / name, f"client/{name}") for name in _DIAGNOSTIC_LOGS]
    sources.extend((installer / name, f"installer/{name}") for name in ("setup.log", "setup.log.core.log"))
    failures = sorted(
        (path for path in (installer / "logs").glob("*.log")
         if re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{8}\.log", path.name)),
        reverse=True,
    )[:2]
    sources.extend((path, f"installer/logs/{path.name}") for path in failures)
    bundle = io.BytesIO()
    with zipfile.ZipFile(bundle, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        report = {"public_version": PUBLIC_VERSION, "build_version": CLIENT_VERSION,
                  "api": API_VERSION, "backend": BACKEND_KIND,
                  "exported_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                  "included": [], "unavailable": []}
        for path, name in sources:
            try:
                if path.is_symlink() or not path.is_file():
                    raise OSError("log unavailable")
                with path.open("rb") as stream:
                    offset = max(0, os.fstat(stream.fileno()).st_size - _LOG_TAIL_BYTES)
                    stream.seek(offset)
                    tail = stream.read(_LOG_TAIL_BYTES)
                if offset:
                    tail = tail.partition(b"\n")[2]
            except OSError:
                report["unavailable"].append(name)
                continue
            lines = tail.decode("utf-8", errors="replace").splitlines()
            redacted = ["[redacted]" if _PRIVATE_LOG_LINE.search(line) else line for line in lines]
            archive.writestr(name, "\n".join(redacted) + "\n")
            report["included"].append(name)
        archive.writestr("diagnostics.json", json.dumps(report, ensure_ascii=False, indent=2))
    return bundle.getvalue()


def _write_quit_marker() -> None:
    try:
        QUIT_MARKER.parent.mkdir(parents=True, exist_ok=True)
        QUIT_MARKER.write_text(datetime.now().isoformat(timespec="seconds"), encoding="utf-8")
    except OSError as exc:                         # Catch-all is intentional because a write failure must not block exit.
        print(f"Exit marker was not written (tray may not exit with it): {exc}")

_settings_lock = threading.RLock()
WEB_LANGUAGE_PATH = DATA_DIR / "web-ui-language.txt"
WEB_LANGUAGES = frozenset({"en", "ja", "zh"})
_maintenance = GalleryMaintenance(gallery)

# Do not open console windows for child processes because the client runs under pythonw and black windows look bad.
_CREATE_NO_WINDOW = 0x08000000

# Identity and age of this process, used by the launcher to detect a stale page instance and by the frontend to detect a backend restart.
SERVER_BOOT = uuid.uuid4().hex[:12]
SERVER_STARTED = time.time()


def newest_code_mtime() -> float:
    """Report the newest .py modification time in this directory, where anything newer than SERVER_STARTED means stale code, counting only .py files and excluding launcher.py since frontend files and JSON are reread per request."""
    newest = 0.0
    for path in Path(__file__).resolve().parent.glob("*.py"):
        if path.name == "launcher.py":
            continue
        try:
            newest = max(newest, path.stat().st_mtime)
        except OSError:
            pass
    return newest


# Settings.

def load_settings() -> dict:
    data = settings_store.load(SETTINGS_PATH, DEFAULT_SETTINGS)
    prompts = data.get("model_negative_prompts")
    if isinstance(prompts, dict):
        upgraded = {name: upgrade_negative(value, name) for name, value in prompts.items()}
        if upgraded != prompts:
            data = {**data, "model_negative_prompts": upgraded}
    return data


def save_settings(patch: dict) -> dict:
    if isinstance(patch, dict) and "quality_tags" in patch:
        tags = []
        seen = set()
        for item in patch.get("quality_tags") if isinstance(patch.get("quality_tags"), list) else []:
            if isinstance(item, dict):
                content = item.get("tags", item.get("tag", item.get("prompt", item.get("value", ""))))
                name = item.get("name", item.get("label", ""))
            else:
                content = item
                name = item
            content = str(content or "").strip()[:20000]
            name = re.sub(r"\s+", " ", str(name or "").strip())[:120] or content[:40]
            key = name.casefold()
            if not name or not content or key in seen:
                continue
            seen.add(key)
            tags.append({"name": name, "tags": content})
            if len(tags) >= 10:
                break
        patch = {**patch, "quality_tags": tags}
    return settings_store.save(SETTINGS_PATH, DEFAULT_SETTINGS, patch)


def _save_model_negative(body: dict) -> dict:
    model, negative = body.get("model"), body.get("negative")
    if not isinstance(model, str) or not isinstance(negative, str) or len(negative) > 8000:
        return {"ok": False, "error": "无效的模型负面提示词"}
    if not any(item["name"] == model for item in resources.snapshot().get("checkpoints", [])):
        return {"ok": False, "error": "本机未找到此模型"}
    def change(data):
        prompts = data["model_negative_prompts"]
        prompts[model] = negative.strip()
        return {"model_negative_prompts": prompts}
    settings = settings_store.update(SETTINGS_PATH, DEFAULT_SETTINGS, change)
    return {"ok": True, "settings": settings}


def _save_model_family(body: dict) -> dict:
    model = str(body.get("model") or "")
    family = str(body.get("family") or "")
    try:
        resources_snapshot = resources.set_checkpoint_family(model, family)
    except (OSError, ValueError) as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "resources": resources_snapshot}


def _save_model_generation_preset(body: dict) -> dict:
    model = str(body.get("model") or "").strip()
    if not model:
        return {"ok": False, "error": "缺少模型名称"}
    snap = resources.snapshot()
    record = next((item for item in snap.get("checkpoints") or []
                   if str(item.get("name") or "") == model), None)
    if not record:
        return {"ok": False, "error": "本机未找到此模型"}
    action = str(body.get("action") or "save").casefold()
    try:
        if action == "reset":
            saved = model_generation_presets.reset_manual(record)
        elif action == "save":
            saved = model_generation_presets.save_manual(record, body.get("preset") or {})
        else:
            return {"ok": False, "error": "不支持的模型参数操作"}
    except (OSError, ValueError) as exc:
        return {"ok": False, "error": str(exc)}
    resources.invalidate()
    if action == "reset":
        effective = model_generation_presets.resolve(record)
    else:
        effective = {
            "generation_preset": saved.get("preset"),
            "generation_preset_source": "manual",
        }
    return {
        "ok": True,
        "saved": saved,
        "preset": effective.get("generation_preset"),
        "preset_source": effective.get("generation_preset_source"),
    }


def read_web_language() -> str:
    try:
        value = WEB_LANGUAGE_PATH.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return ""
    return value if value in WEB_LANGUAGES else ""


def _inject_web_language(html_text: str, language: str | None = None) -> str:
    """Inject the saved language at a fixed position in the PC page HTML starting point without relying on other attributes."""
    value = read_web_language() if language is None else language
    if value not in WEB_LANGUAGES:
        value = ""
    html_text = re.sub(r'\sdata-web-language="[^"]*"', "", html_text, count=1)
    return re.sub(
        r"<html(?=\s|>)",
        f'<html data-web-language="{value}"',
        html_text,
        count=1,
    )


# Where the SD backend is

def _backend_public(info: dict) -> dict:
    """Return backend information to the UI over localhost only because it contains local paths that mobile clients must not read."""
    if not info:
        return {}
    return {"root": info.get("root") or "", "kind": info.get("kind") or "",
            "api": info.get("api") or "", "python": info.get("python") or "",
            "source": info.get("source") or "", "evidence": info.get("evidence") or "",
            "ckpt_dir": info.get("ckpt_dir") or "", "lora_dir": info.get("lora_dir") or "",
            "note": info.get("note") or ""}


def backend_report() -> dict:
    """Returns the currently active backend plus other candidates seen at the last disk scan."""
    cache = detect.cached(DETECT_CACHE_PATH)
    current = _backend_public(dict(BACKEND, source=BACKEND_SOURCE, note=BACKEND_NOTE))
    candidates = [dict(item) for item in cache.get("all") or []]
    try:
        candidates.extend(detect.find_all(budget=2.0))
    except Exception:
        pass
    unique = {}
    for item in [current, *candidates]:
        if item.get("root"):
            unique[str(item["root"]).casefold()] = item
    return {"ok": True, "version": CLIENT_VERSION, "api": API_VERSION,
            "current": current,
            "candidates": [_backend_public(item) for item in unique.values()],
            "scanned_at": cache.get("at") or 0.0,
            "manual": BACKEND_SOURCE == "manual",
            "args": list(engine.WEBUI_ARGS)}


# Self-update (background periodic check).

_update_lock = threading.Lock()
_update_state: dict = {"checked_at": 0.0, "configured": False, "available": False,
                       "current": CLIENT_VERSION, "current_public": PUBLIC_VERSION,
                       "remote": "", "public_version": "", "channel": "",
                       "notes": "", "error": ""}
UPDATE_INTERVAL = 6 * 3600          # Check every 6 hours and do nothing when update_url is unset.


def check_update_once(force: bool = False) -> dict:
    """Check once for a new version and record the result in _update_state for /api/status."""
    source = str((load_settings() or {}).get("update_url") or "")
    state = update.check(source, CLIENT_VERSION, force=force)
    with _update_lock:
        _update_state.update({
            "checked_at": time.time(),
            "configured": bool(state.get("configured")),
            "available": bool(state.get("available")),
            "current": CLIENT_VERSION,
            "current_public": state.get("current_public") or PUBLIC_VERSION,
            "remote": state.get("remote") or "",
            "public_version": state.get("public_version") or "",
            "channel": state.get("channel") or "",
            "notes": state.get("notes") or "",
            "error": state.get("error") or "",
        })
        return dict(_update_state)


def _update_loop() -> None:
    """Run a background thread that checks once 1 minute after startup and then every 6 hours, idling harmlessly without requests or errors when update_url is unset."""
    time.sleep(60)
    while True:
        try:
            if str((load_settings() or {}).get("update_url") or ""):
                check_update_once()
        except Exception as exc:                     # Lint suppression BLE001 keeps background threads from dying on network problems.
            with _update_lock:
                _update_state.update({"checked_at": time.time(), "error": f"检查更新出错：{exc}"})
        time.sleep(UPDATE_INTERVAL)


# Phone channel.

_mobile_lock = threading.Lock()
_mobile: dict = {"server": None, "thread": None, "error": "", "started_at": 0.0}
_dist_cache: dict = {}
# Page size self-reported by mobile, the only way to confirm actual layout width when mobile layout breaks, where about 980 means WebView used a wide viewport and needs a shell fix while about screen width means CSS needs a style fix.
_screen_report: dict = {}
# JS errors reported from the phone; devtools cannot be opened on mobile, so this is the only way to see real errors.
_mobile_logs: list = []


def remember_screen(body: dict, ip: str) -> dict:
    report = {
        "inner_width": body.get("inner_width"),
        "inner_height": body.get("inner_height"),
        "visual_width": body.get("visual_width"),
        "scale": body.get("scale"),
        "dpr": body.get("dpr"),
        "screen": body.get("screen") if isinstance(body.get("screen"), dict) else {},
        "ua": str(body.get("ua") or "")[:160],
        "at": datetime.now().isoformat(timespec="seconds"),
        "ip": ip,
    }
    _screen_report.clear()
    _screen_report.update(report)
    return {"ok": True, "screen": _screen_report}


def remember_error(body: dict, ip: str) -> dict:
    entry = {
        "at": datetime.now().isoformat(timespec="seconds"),
        "ip": ip,
        "message": str(body.get("message") or "")[:300],
        "source": str(body.get("source") or "")[:200],
        "stack": str(body.get("stack") or "")[:1500],
    }
    _mobile_logs.append(entry)
    del _mobile_logs[:-8]                 # Keep only the latest 8 entries.
    return {"ok": True, "count": len(_mobile_logs)}


def mobile_status() -> dict:
    return {"running": _mobile.get("server") is not None,
            "port": MOBILE_PORT,
            "error": _mobile.get("error") or _mobile.get("certificate_error") or "",
            "started_at": _mobile.get("started_at") or 0.0,
            "certificate_auto_refresh": bool(_mobile.get("server") and _mobile.get("cert_thread")
                                              and _mobile["cert_thread"].is_alive()),
            "certificate_checked_at": _mobile.get("certificate_checked_at") or 0.0,
            "paired": pairing.device_count()}


def _configure_mobile_tls(httpd, context) -> None:
    httpd.tls_context = context

    def select_context(connection, hostname, initial_context):
        # The callback runs on every handshake with an SSL object available, where IP connections have a None hostname.
        connection.context = httpd.tls_context

    context.set_servername_callback(select_context)
    # Keep the listener on plain TCP and run the TLS handshake in the request thread so one half-open connection does not block all phone requests.
    stat = pairing.PAIR_SERVER_CRT.stat()
    httpd.cert_stamp = (stat.st_mtime_ns, stat.st_size)
    httpd.cert_stop = threading.Event()


def _refresh_mobile_tls(httpd) -> bool:
    """Update the listening certificate after network changes without affecting existing connections or granted client authorizations."""
    pairing.ensure_server_cert()
    stat = pairing.PAIR_SERVER_CRT.stat()
    stamp = (stat.st_mtime_ns, stat.st_size)
    if stamp == httpd.cert_stamp:
        return False
    context = pairing.server_context()
    if httpd.cert_stop.is_set():
        return False
    # Handshake callback selects the fully built new context while existing connections keep using the old context.
    httpd.tls_context = context
    httpd.cert_stamp = stamp
    return True


def _watch_mobile_tls(httpd) -> None:
    while not httpd.cert_stop.wait(10):
        try:
            _refresh_mobile_tls(httpd)
            error = ""
        except Exception as exc:
            error = f"手机通道证书更新失败：{exc}"
        if _mobile.get("server") is httpd and not httpd.cert_stop.is_set():
            _mobile["certificate_error"] = error
            _mobile["certificate_checked_at"] = time.time()


def start_mobile() -> dict:
    """Opens the mobile endpoint on 0.0.0.0:MOBILE_PORT with TLS and client certificates as a separate listener and authentication path isolated from the unaffected 127.0.0.1 desktop endpoint."""
    with _mobile_lock:
        if _mobile.get("server") is not None:
            return mobile_status()
        try:
            context = pairing.server_context()
        except Exception as exc:                  # noqa: BLE001 - certificate generation failure must show the reason to the user.
            _mobile["error"] = str(exc)
            return mobile_status()
        try:
            httpd = Server(("0.0.0.0", MOBILE_PORT), Handler)
            httpd.mobile = True
            _configure_mobile_tls(httpd, context)
            thread = threading.Thread(target=httpd.serve_forever, daemon=True, name="sd-mobile")
            thread.start()
        except OSError as exc:
            _mobile["error"] = f"端口 {MOBILE_PORT} 起不来：{exc}"
            return mobile_status()
        _mobile.update({"server": httpd, "thread": thread, "error": "", "certificate_error": "", "started_at": time.time()})
        watcher = threading.Thread(target=_watch_mobile_tls, args=(httpd,), daemon=True,
                                   name="sd-mobile-cert")
        _mobile.update({"cert_thread": watcher, "certificate_checked_at": 0.0})
        watcher.start()
        return mobile_status()


def stop_mobile() -> dict:
    with _mobile_lock:
        httpd = _mobile.get("server")
        if httpd is None:
            return mobile_status()
        httpd.cert_stop.set()
        try:
            httpd.shutdown()
            httpd.server_close()
        except Exception:                         # noqa BLE001: do not block the user even if it cannot be disabled.
            pass
        _mobile.update({"server": None, "thread": None, "started_at": 0.0})
        return mobile_status()


def _version_from_apk_name(name: str) -> int:
    """Extract the version number from filenames such as sd-shell-10.apk."""
    match = re.search(r"-(\d+)\.apk$", name or "", re.IGNORECASE)
    return int(match.group(1)) if match else 0


def _read_dist_manifest() -> dict:
    """Read latest.json in utf-8-sig because PowerShell 5.1 UTF8 Set-Content writes a BOM that breaks plain utf-8 JSON parsing and could falsely show phones as up to date."""
    path = APP_DIST_DIR / "latest.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _apk_sha256(path: Path) -> str:
    stat = path.stat()
    key = f"{int(stat.st_mtime)}:{stat.st_size}"
    cached = _dist_cache.get(path.name) or {}
    if cached.get("key") != key:
        digest = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                digest.update(chunk)
        cached = {"key": key, "sha256": digest.hexdigest()}
        _dist_cache[path.name] = cached
    return cached["sha256"]


def app_latest() -> dict:
    """Provide shell APK distribution info for Wi-Fi self-update without public internet or app stores, taking the version from latest.json or the file name and always including version so the mobile side never mistakes a missing version for being current."""
    try:
        APP_DIST_DIR.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return {"ok": False, "available": False, "error": f"分发目录建不出来：{exc}"}
    files = sorted(APP_DIST_DIR.glob("*.apk"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        return {"ok": True, "available": False, "dir": str(APP_DIST_DIR),
                "hint": "把 app-release.apk 放进这个目录，手机端就能检查到更新"}
    manifest = _read_dist_manifest()
    newest = files[0]
    claimed = APP_DIST_DIR / str(manifest.get("file") or "")
    if claimed.is_file():                      # Use whichever source the manifest points to; do not let file and url conflict.
        newest = claimed
    stat = newest.stat()
    info = {"ok": True, "available": True, "file": newest.name, "url": f"/app/{newest.name}",
            "size": stat.st_size, "sha256": _apk_sha256(newest),
            "built_at": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
            "dir": str(APP_DIST_DIR), "count": len(files),
            "version": _version_from_apk_name(newest.name), "versionName": ""}
    info.update(manifest)
    info.update({"file": newest.name, "url": f"/app/{newest.name}", "size": stat.st_size})
    return info


class _InvalidBody(ValueError):
    pass


def _mobile_payload(data):
    # The phone needs the computer to proxy catalog requests and stores no computer download credentials locally.
    def filtered(settings):
        return {k: v for k, v in settings.items() if k not in ("civitai_token", "network_proxy")}

    if isinstance(data.get("settings"), dict):
        data = {**data, "settings": filtered(data["settings"])}
    return filtered(data) if "civitai_token" in data or "network_proxy" in data else data


class Handler(BaseHTTPRequestHandler):
    server_version = "SDClient/0.1"
    protocol_version = "HTTP/1.1"

    # Tools.

    def log_message(self, fmt: str, *args) -> None:      # Silence access logs.
        return

    def _send(self, code: int, body: bytes, content_type: str, extra: dict | None = None,
              cache: str = "no-store") -> None:
        # Browser refresh or tab close drops connections routinely rather than indicating an error, so do not flood logs with tracebacks.
        try:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
        except (ConnectionError, BrokenPipeError, OSError):
            self.close_connection = True

    def _json(self, data, code: int = 200) -> None:
        from error_codes import enrich_payload
        if getattr(self.server, "mobile", False) and isinstance(data, dict):
            data = _mobile_payload(data)
        payload = enrich_payload(data, code)
        self._send(code, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _error(self, message: str, code: int = 400, *, error_code: str = "", error_params: dict | None = None) -> None:
        body: dict = {"ok": False, "error": message}
        if error_code:
            body["error_code"] = error_code
        if error_params:
            body["error_params"] = error_params
        self._json(body, code)

    def handle_one_request(self):
        # Idle persistent connections should not tie up request threads for long, while remaining body and response read and write timeouts are preserved.
        self.connection.settimeout(self.server.KEEP_ALIVE_TIMEOUT)
        super().handle_one_request()

    def parse_request(self):
        self.connection.settimeout(self.server.CONNECTION_IDLE_TIMEOUT)
        return super().parse_request()

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > 128 * 1024 * 1024:
            self.close_connection = True
            raise _InvalidBody("Content-Length")
        if not length:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise _InvalidBody("JSON") from exc
        if not isinstance(data, dict) or len(raw) != length:
            raise _InvalidBody("JSON object")
        return data

    def _file(self, path: Path, download_name: str | None = None,
              cache: str = "no-store") -> None:
        if not path.exists() or not path.is_file():
            self._error("文件不存在", 404)
            return
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        extra = {}
        if download_name:
            extra["Content-Disposition"] = f'attachment; filename="{download_name}"'
        if cache != "no-store":
            # Redownloading images every time is wasteful, especially on mobile; provide an ETag so the browser asks whether it changed and gets 304 with no bytes when unchanged.
            try:
                stat = path.stat()
            except OSError:
                stat = None
            if stat is not None:
                etag = f'"{int(stat.st_mtime)}-{stat.st_size}"'
                extra["ETag"] = etag
                if self.headers.get("If-None-Match") == etag:
                    try:
                        self.send_response(304)
                        self.send_header("ETag", etag)
                        self.send_header("Cache-Control", cache)
                        self.end_headers()
                    except (ConnectionError, BrokenPipeError, OSError):
                        self.close_connection = True
                    return
        self._send(200, path.read_bytes(), ctype, extra, cache=cache)

    def _image(self, data: bytes, content_type: str, cache: str = IMAGE_CACHE) -> None:
        """Serve image responses with content ETags so expired caches still need only one 304."""
        etag = f'"{hashlib.sha256(data).hexdigest()}"'
        extra = {"ETag": etag, "X-Content-Type-Options": "nosniff"}
        if self.headers.get("If-None-Match") == etag:
            try:
                self.send_response(304)
                for key, value in (*extra.items(), ("Cache-Control", cache)):
                    self.send_header(key, value)
                self.end_headers()
            except (ConnectionError, BrokenPipeError, OSError):
                self.close_connection = True
            return
        self._send(200, data, content_type, extra, cache=cache)

    # Phone channel.

    def _client_fingerprint(self) -> str:
        """Return the SHA-256 hex fingerprint of the client certificate presented on this connection, or an empty string when none is presented."""
        try:
            der = self.connection.getpeercert(binary_form=True)
        except (AttributeError, ValueError, OSError):
            return ""
        return hashlib.sha256(der).hexdigest() if der else ""

    def _is_local(self) -> bool:
        """Checks whether the request comes from this machine because pairing management is local-only."""
        host = (self.client_address or ("",))[0]
        return host in ("127.0.0.1", "::1", "localhost")

    def _require_local(self) -> bool:
        if self._is_local():
            return True
        self._error("配对只能在电脑本机上操作（这个页面不要在手机上开）。", 403)
        return False

    def _mobile_gate(self, path: str) -> bool:
        """Gate the phone entry so only pairing and version queries are allowed without a registered non-revoked client certificate, which clients without certificates cannot use after the CERT_OPTIONAL handshake."""
        if path in ("/api/pair/claim", "/api/version"):
            return True
        fingerprint = self._client_fingerprint()
        if not pairing.is_allowed(fingerprint):
            self._json({"ok": False, "pair_required": True,
                        "error": "这台设备还没配对（或已被撤销）。"}, 403)
            return False
        pairing.touch_device(fingerprint, self.client_address[0])
        return True

    def _serve_app(self, name: str):
        """Distribute the shell APK by dropping new APKs into the dist android folder so phones update themselves over LAN."""
        if not name or ".." in name or "/" in name or "\\" in name:
            return self._error("非法路径", 403)
        target = APP_DIST_DIR / name
        if not target.is_file():
            return self._error("分发目录里没有这个文件", 404)
        return self._file(target, cache="private, max-age=600")

    def _index(self) -> None:
        """Serve the homepage with mtime version query parameters on static assets so updated files change URL and browsers or WebViews cannot mix new HTML with cached old CSS."""
        try:
            html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        except OSError:
            return self._error("首页读不出来了", 500)
        if not getattr(self.server, "mobile", False):
            html = _inject_web_language(html)
        for name in ("style.css", "studio.css", "studio.js", "ui-language.js", "ui-theme.js",
                     "model_picker.js",
                     "library_order.js", "sentence_builder.js",
                     "app.js", "pose.js", "i2i.js", "inpaint.js",
                     "favicon.ico", "favicon.png", "apple-touch-icon.png",
                     "icon-192.png", "icon-512.png", "manifest.webmanifest"):
            try:
                stamp = int((WEB_DIR / name).stat().st_mtime)
            except OSError:
                continue
            # Replace only references in tag attributes and never same-named paths in JS strings, because a direct replace corrupted the style.css version query concatenation into ?v=a?v=b.
            html = html.replace(f'href="/static/{name}"', f'href="/static/{name}?v={stamp}"')
            html = html.replace(f'src="/static/{name}"', f'src="/static/{name}?v={stamp}"')
        self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")

    # Routes.

    def do_GET(self) -> None:                        # noqa: N802
        self._route("GET")

    def do_POST(self) -> None:                       # noqa: N802
        self._route("POST")

    def _route(self, method: str) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        try:
            if getattr(self.server, "mobile", False):
                if not self._mobile_gate(path):
                    return

            # Dispatch only after the mobile authentication gate.
            if method == "POST" and path in _JSON_ACTIONS:
                return self._json(_JSON_ACTIONS[path](self._body()))

            if path in ("/", "/index.html"):
                return self._index()

            if path.startswith("/static/"):
                name = path[len("/static/"):]
                if ".." in name:
                    return self._error("非法路径", 403)
                return self._file(WEB_DIR / name)

            # Mobile channel: pairing page, version number, and shell APK distribution.

            if path in ("/pair", "/pair.html"):
                # The pairing page opens only on the computer itself, so phones cannot reach it and others cannot pair themselves.
                if not self._require_local():
                    return
                return self._file(WEB_DIR / "pair.html")

            if path == "/api/version" and method == "GET":
                # Before pairing, phones can query API version, minimum shell version, and channel enabled status; this endpoint is reachable without certificates, so it must carry no secrets such as pairing codes and no local paths such as backend directory or username, only whether found.
                return self._json({"ok": True, "api": API_VERSION,
                                   "shell_min": SHELL_MIN_VERSION,
                                   "client": CLIENT_VERSION,
                                   "public_version": PUBLIC_VERSION,
                                   "channel": RELEASE_CHANNEL,
                                   "product": PRODUCT_ID,
                                   "backend_ready": bool(BACKEND.get("root")),
                                   "backend_kind": BACKEND_KIND,
                                   "mobile": {"running": mobile_status()["running"],
                                              "port": MOBILE_PORT},
                                   "paired": pairing.device_count()})

            if path == "/api/diagnostics/export" and method == "POST":
                port = self.server.server_port
                host = self.headers.get("Host", "").lower()
                local_hosts = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
                origin = self.headers.get("Origin")
                if (getattr(self.server, "mobile", False) or not self._is_local() or
                        host not in local_hosts or (origin is not None and origin != f"http://{host}") or
                        self.headers.get("Sec-Fetch-Site") == "cross-site"):
                    return self._error("请在电脑本机导出日志", 403)
                return self._send(200, _diagnostic_zip(), "application/zip", {
                    "Content-Disposition": 'attachment; filename="SD-Studio-diagnostics.zip"',
                    "X-Content-Type-Options": "nosniff",
                })

            if path == "/api/mobile/status" and method == "GET":
                if not self._require_local():
                    return
                return self._json({"ok": True, **mobile_status()})

            if path in ("/api/mobile/start", "/api/mobile/stop") and method == "POST":
                if not self._require_local():
                    return
                start = path.endswith("start")
                save_settings({"mobile_enabled": start})
                result = start_mobile() if start else stop_mobile()
                return self._json({"ok": bool(result.get("running")) == start, **result})

            if path == "/api/pair/status" and method == "GET":
                if not self._require_local():
                    return
                return self._json({"ok": True, **pairing.status(),
                                   "mobile": mobile_status(),
                                   "screen": _screen_report,
                                   "logs": _mobile_logs,
                                   "devices": pairing.devices()})

            if path == "/api/mobile/screen":
                if method == "GET":
                    # Phones report via POST while the computer reads locally via GET restricted to localhost.
                    if not self._require_local():
                        return
                    return self._json({"ok": True, "screen": _screen_report})
                return self._json(remember_screen(self._body(), self.client_address[0]))

            if path == "/api/mobile/log" and method == "POST":
                # Automatically send mobile JS errors here so the pairing page can display them.
                return self._json(remember_error(self._body(), self.client_address[0]))

            if path == "/api/pair/code" and method == "POST":
                if not self._require_local():
                    return
                return self._json({"ok": True, **pairing.new_code(force=True)})

            if path == "/api/pair/claim" and method == "POST":
                body = self._body()
                try:
                    result = pairing.claim(str(body.get("code") or ""),
                                           csr=str(body.get("csr") or ""),
                                           pubkey=str(body.get("pubkey") or ""),
                                           name=str(body.get("name") or ""),
                                           ip=self.client_address[0])
                except pairing.PairingError as exc:
                    return self._error(str(exc), 403)
                return self._json({"ok": True, **result})

            if path == "/api/pair/devices" and method == "GET":
                if not self._require_local():
                    return
                return self._json({"ok": True, "devices": pairing.devices()})

            if path == "/api/pair/revoke" and method == "POST":
                if not self._require_local():
                    return
                body = self._body()
                try:
                    result = pairing.revoke(str(body.get("fp") or ""))
                except pairing.PairingError as exc:
                    return self._error(str(exc), 404)
                return self._json({"ok": True, **result})

            if path == "/app/latest.json" and method == "GET":
                return self._json(app_latest())

            if path.startswith("/app/"):
                return self._serve_app(path[len("/app/"):])

            if path == "/api/status" and method == "GET":
                return self._json({**engine.status(), "import": _maintenance.status(),
                                   "generation_reference": True,
                                   "comfy_ui": self._is_local() and resources.comfy_compat.enabled(),
                                   "gallery": gallery.stats(),
                                   "mobile": mobile_status(),
                                   "update": dict(_update_state),
                                   "restart": engine.restart_state(),
                                   "guard": guard.status(),
                                   "queue": jobs.safety_status(),
                                   "version": {"client": CLIENT_VERSION,
                                               "api": API_VERSION,
                                               "shell_min": SHELL_MIN_VERSION,
                                               "public_version": PUBLIC_VERSION,
                                               "channel": RELEASE_CHANNEL,
                                               "product": PRODUCT_ID},
                                   "server": {"pid": os.getpid(), "boot": SERVER_BOOT,
                                              "started_at": SERVER_STARTED,
                                              "code_mtime": newest_code_mtime()}})

            # Generation safety guard in guard.py: status and manual base model release.
            if path == "/api/guard" and method == "GET":
                if not self._require_local():
                    return
                return self._json({"ok": True, **guard.status(max_age=0.0)})

            if path == "/api/guard/unload" and method == "POST":
                if not self._require_local():
                    return
                result = guard.unload_checkpoint("界面手动")
                return self._json({"ok": bool(result.get("ok")), **result,
                                   "guard": guard.status(max_age=0.0)})

            if path == "/api/engine/start" and method == "POST":
                result = engine.start_webui()
                if result.get("started") and query.get("wait") != ["0"]:
                    result["ready"] = engine.wait_ready(timeout=90)
                elif not result.get("started") and not result.get("starting"):
                    result["ready"] = engine.webui_alive()
                backend_kind = "comfyui" if resources.comfy_compat.enabled() else BACKEND_KIND
                return self._json({"ok": True, "backend_kind": backend_kind, **result})

            if path == "/api/engine/comfy-ui" and method == "GET":
                if not self._is_local():
                    return self._error("请在电脑本机打开 ComfyUI", 403)
                if not resources.comfy_compat.enabled():
                    return self._error("当前后端不是 ComfyUI", 404)
                try:
                    port = engine.start_comfy_workspace()
                except (OSError, ValueError) as exc:
                    return self._error(str(exc), 503)
                return self._send(302, b"", "text/plain; charset=utf-8",
                                  extra={"Location": f"http://127.0.0.1:{port}/"})

            # Closing the backend is desktop-local only, and active generation requests are interrupted when the process exits.
            if path == "/api/engine/stop" and method == "POST":
                if not self._require_local():
                    return
                if engine.restart_state().get("running"):
                    reason = "后端正在重启，不能关闭"
                    return self._json({
                        "ok": False, "stopped": False, "reason": reason, "error": reason,
                    }, 409)
                result = engine.stop_webui()
                return self._json({"ok": bool(result.get("stopped")), **result})

            # Restarts the backend by stopping the old process and starting a new one, which takes a minute or two; this only initiates it, and progress comes from the restart field in /api/status for the UI restarting label.
            if path == "/api/engine/restart" and method == "POST":
                return self._json({"ok": True, **engine.begin_restart()})

            if path == "/api/resources" and method == "GET":
                snap = resources.snapshot(force="force" in query)
                # defaults: locally effective defaults plus overridden values so machine changes can be explained.
                return self._json({**snap, "defaults": resources.effective_defaults(load_settings(), snap)})

            # Reference images for ControlNet.
            if path == "/api/controlnet" and method == "GET":
                # Ask once at frontend startup which controls and models are installed; force=1 bypasses the 60-second cache after installing a new model.
                data = a1111.controlnet_info(ttl=0.0 if "force" in query else 60.0)
                if comfy_compat.enabled():
                    data = {**data, "anima": a1111.controlnet_info(family="anima")}
                return self._json({"ok": True, **data})

            # Pose editor stores skeletons as JSON files alongside client data.
            if path == "/api/poses" and method == "GET":
                return self._json(_handle_pose_list())

            # Read pose runs on the A1111 side and can take a dozen-plus seconds when slow while the frontend waits with a spinner.
            if path.startswith("/uploads/") and method == "GET":
                name = path[len("/uploads/"):]
                if not name or ".." in name or "/" in name or "\\" in name:
                    return self._error("非法路径", 403)
                target = UPLOADS_DIR / name
                if not target.is_file():
                    return self._error("这张参考图不在了", 404)
                # dl=1 lets the download listener intercept the file, and the Android shell saves it to the gallery; without the parameter the file displays inline normally.
                download = "dl" in query
                return self._file(target, download_name=name if download else None,
                                  cache="private, max-age=3600")

            if path == "/api/models/delete" and method == "POST":
                return self._json(_handle_checkpoint_delete(self._body()))
            if path == "/api/resources/refresh" and method == "POST":
                sync_result = resources.sync_loras_to_webui()
                resources.invalidate()
                try:
                    if not resources.comfy_compat.enabled() and engine.webui_alive():
                        a1111.refresh_checkpoints(timeout=2.0)
                except a1111.ApiError:
                    pass
                return self._json({"ok": True, "sync": sync_result,
                                   "resources": resources.snapshot(force=True)})

            if path == "/api/loras/sync" and method == "POST":
                result = resources.sync_loras_to_webui()
                resources.invalidate()
                return self._json({"ok": True, "sync": result,
                                   "resources": resources.snapshot(force=True)})


            if path == "/api/online/cover" and method == "GET":
                try:
                    retry = bool(query.get("retry", [""])[0])
                    data, mime = online_catalog.cover(
                        query.get("url", [""])[0], _net_opener, retry=retry)
                    return self._image(data, mime, ONLINE_IMAGE_CACHE)
                except online_catalog.CatalogLimited as exc:
                    body = json.dumps(
                        {"ok": False, "retry_after": exc.seconds,
                         "error": f"请求过于频繁，请在 {exc.seconds} 秒后重试"},
                        ensure_ascii=False,
                    ).encode("utf-8")
                    return self._send(429, body, "application/json; charset=utf-8",
                                      extra={"Retry-After": str(exc.seconds)})
                except ValueError as exc:
                    return self._error(str(exc), 400)
                except Exception:
                    return self._error("封面暂时无法加载", 502)

            if path == "/api/online/models" and method == "GET":
                return self._json(_handle_online_models(query))

            if path == "/api/online/file-info" and method == "GET":
                return self._json(_handle_online_file_info(query))

            if path == "/api/online/download" and method == "POST":
                result = _handle_online_download(self._body())
                if result.get("ok"):
                    resources.invalidate()
                return self._json(result)

            if path == "/api/online/downloads" and method == "GET":
                return self._json(_handle_download_list())

            if path == "/api/settings":
                if method == "GET":
                    return self._json(load_settings())
                return self._json({"ok": True, "settings": save_settings(self._body())})

            if path == "/api/web-language" and method == "POST":
                if not self._is_local() or getattr(self.server, "mobile", False):
                    return self._error("仅电脑本机可保存网页语言", 403)
                body = self._body()
                value = body.get("language")
                if not isinstance(value, str) or value not in WEB_LANGUAGES:
                    return self._error("无效的网页语言", 400)
                with _settings_lock:
                    if body.get("only_if_unset") is not True or not read_web_language():
                        WEB_LANGUAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
                        staged = WEB_LANGUAGE_PATH.with_suffix(".tmp")
                        staged.write_text(value, encoding="utf-8")
                        staged.replace(WEB_LANGUAGE_PATH)
                return self._json({"ok": True})

            # SD backend: probe results and reprobe (local-only, includes local machine paths).
            if path == "/api/backend" and method == "GET":
                if not self._require_local():
                    return
                return self._json(backend_report())

            if path == "/api/backend/redetect" and method == "POST":
                if not self._require_local():
                    return
                result = detect.redetect(SETTINGS_PATH, DETECT_CACHE_PATH, budget=4.0)
                best = result.get("best") or {}
                changed = str(best.get("root") or "") != str(BACKEND.get("root") or "")
                return self._json({
                    "ok": True,
                    "current": _backend_public(best),
                    "candidates": [_backend_public(item) for item in result.get("all") or []],
                    "manual": bool(result.get("manual")),
                    "changed": changed,
                    # Paths are computed at import time, so switching backends requires restarting the client.
                    "restart_required": bool(changed or not BACKEND.get("root")),
                })

            if path == "/api/backend/select" and method == "POST":
                if not self._require_local():
                    return
                body = self._body()
                root = str(body.get("root") or "").strip()
                info = detect.inspect(root)
                if not info:
                    return self._error("选择的目录不是可用的 SD 后端", 400)
                saved = save_settings({
                    "webui_dir": info["root"],
                    "webui_python": info.get("python") or "",
                    "webui_port": info.get("port") or 0,
                })
                return self._json({
                    "ok": True,
                    "selected": _backend_public(info),
                    "settings": saved,
                    "restart_required": True,
                    "message": "后端已保存，重新启动 SD出图台 后生效",
                })

            # Self-update check and install, available only from the local machine.
            if path == "/api/update/check" and method in ("GET", "POST"):
                if not self._require_local():
                    return
                source = str((load_settings() or {}).get("update_url") or "")
                return self._json(update.check(source, CLIENT_VERSION, force="force" in query))

            if path == "/api/update/apply" and method == "POST":
                if not self._require_local():
                    return
                source = str((load_settings() or {}).get("update_url") or "")
                state = update.check(source, CLIENT_VERSION, force=True)
                if not state.get("configured"):
                    return self._error(state.get("hint") or "没填更新地址", 400)
                if state.get("error"):
                    return self._error(str(state["error"]), 400)
                if not state.get("available"):
                    return self._json({"ok": True, "installed": "", "current": CLIENT_VERSION,
                                       "reason": f"已经是最新版本（v{CLIENT_VERSION}）"})
                try:
                    manifest, _base = update.fetch_manifest(source)
                    result = update.install(source, manifest, CLIENT_DIR, DATA_DIR)
                except update.UpdateError as exc:
                    return self._error(str(exc), 500)
                update.invalidate_cache()
                return self._json({**result, "previous": CLIENT_VERSION})

            if path == "/api/import":
                if method == "POST":
                    return self._json(_maintenance.start_import())
                return self._json(_maintenance.status())

            if path == "/api/prompt/analyze" and method == "POST":
                body = self._body()
                settings = load_settings()
                return self._json(prompt_attention.analyze_prompt(
                    str(body.get("prompt") or "")[:20000],
                    enabled=_attention_enabled(body, settings),
                    loras=_clean_loras(body.get("loras")),
                ))

            if path == "/api/lora/cover" and method == "GET":
                cover_lookup = resources.cover_original_file if query.get("original", [""])[0] == "1" else resources.cover_file
                target = cover_lookup(query.get("name", [""])[0])
                if target is None:
                    return self._error("原始封面不可用，请重新选择封面保存原图" if query.get("original", [""])[0] == "1" else "这个 LoRA 还没设封面", 404)
                return self._file(target, cache=IMAGE_CACHE)

            if path == "/api/model/cover" and method == "GET":
                target = resources.checkpoint_cover_file(query.get("name", [""])[0])
                if target is None:
                    return self._error("这个底模还没有封面", 404)
                return self._file(target, cache=IMAGE_CACHE)

            if path == "/api/jobs" and method == "GET":
                return self._json({"jobs": jobs.list_jobs(available_only=True), "queue": jobs.safety_status(),
                                   "history_session": SERVER_BOOT})

            if path == "/api/jobs/resume" and method == "POST":
                return self._json(jobs.resume())

            if path == "/api/jobs/clear-failed" and method == "POST":
                return self._json({"ok": True, "removed": jobs.clear_failed()})

            if path == "/api/jobs/clear" and method == "POST":
                return self._json({"ok": True, "removed": jobs.clear_finished()})

            match_cancel = re.fullmatch(r"/api/jobs/([0-9a-f]+)/cancel", path)
            if match_cancel and method == "POST":
                return self._json(jobs.cancel(match_cancel.group(1)))

            match_retry = re.fullmatch(r"/api/jobs/([0-9a-f]+)/retry", path)
            if match_retry and method == "POST":
                return self._json(jobs.retry(match_retry.group(1)))

            if path == "/api/progress" and method == "GET":
                want_preview = query.get("preview", ["1"])[0] != "0"
                try:
                    return self._json(a1111.progress(skip_current_image=not want_preview))
                except a1111.ApiError as exc:
                    return self._json({"offline": True, "error": str(exc)})

            if path == "/api/interrupt" and method == "POST":
                try:
                    return self._json({"ok": True, "result": a1111.interrupt()})
                except a1111.ApiError as exc:
                    return self._error(str(exc))

            if path == "/api/mobile/gallery" and method == "GET":
                return self._json(gallery.mobile_manifest(
                    after=int(query.get("after", ["0"])[0]),
                    ceiling=int(query.get("ceiling", ["0"])[0]),
                    limit=int(query.get("limit", ["100"])[0])))

            if path == "/api/gallery" and method == "GET":
                _maintenance.scan()
                return self._json(gallery.list_images(
                    query=query.get("query", [""])[0],
                    favorite=query.get("favorite", ["0"])[0] == "1",
                    model=query.get("model", [""])[0],
                    source=query.get("source", [""])[0],
                    limit=int(query.get("limit", ["60"])[0]),
                    offset=int(query.get("offset", ["0"])[0]),
                    grouped=query.get("grouped", ["0"])[0] == "1",
                ))

            if path == "/api/gallery/batch/status" and method == "GET":
                return self._json(_gallery_deletions.status(query.get("id", [""])[0]))

            if path == "/api/gallery/batch/cancel" and method == "POST":
                return self._json(_gallery_deletions.status(str(self._body().get("id", "")), cancel=True))

            if path == "/api/quit" and method == "POST":
                if not self._is_local():
                    return self._error("请在电脑本机退出出图台", 403)
                result = engine.stop_backend_for_exit()
                if not result["stopped"]:
                    return self._error(result["reason"], 409)
                _write_quit_marker()
                threading.Timer(0.6, lambda: os._exit(0)).start()
                return self._json({"ok": True, "stopped_backend_pids": result["pids"]})

            if path == "/api/library/custom":
                if method == "GET":
                    return self._json({"items": _load_custom_library()})
                return self._json(_handle_custom_library(self._body()))

            if path == "/api/gallery/export" and method == "POST":
                return self._json(export_images(_batch_ids(self._body()), gallery.get_image, EXPORT_DIR))

            match_export = re.fullmatch(r"/api/export/([A-Za-z0-9_.\-]+)", path)
            if match_export and method == "GET":
                name = match_export.group(1)
                if ".." in name or "/" in name or "\\" in name:
                    return self._error("非法文件名", 403)
                return self._file(EXPORT_DIR / name, download_name=name)

            match_image = re.fullmatch(r"/api/gallery/(\d+)", path)
            if match_image and method == "GET":
                row = gallery.get_image(int(match_image.group(1)))
                return self._json(row) if row else self._error("图不存在", 404)

            match_action = re.fullmatch(r"/api/gallery/(\d+)/(favorite|delete)", path)
            if match_action and method == "POST":
                image_id, action = int(match_action.group(1)), match_action.group(2)
                if action == "favorite":
                    return self._json({"ok": True, "favorite": gallery.toggle_favorite(image_id)})
                return self._json(gallery.delete_image(image_id))

            match_thumb = re.fullmatch(r"/api/thumb/(\d+)", path)
            if match_thumb:
                thumb = gallery.ensure_thumbnail(int(match_thumb.group(1)))
                if not thumb:
                    return self._error("缩略图不可用", 404)
                return self._file(thumb, cache=IMAGE_CACHE)

            match_full = re.fullmatch(r"/api/image/(\d+)", path)
            if match_full:
                row = gallery.get_image(int(match_full.group(1)))
                if not row:
                    return self._error("图不存在", 404)
                return self._file(Path(row["path"]), cache=IMAGE_CACHE)

            match_dl = re.fullmatch(r"/api/download/(\d+)", path)
            if match_dl:
                row = gallery.get_image(int(match_dl.group(1)))
                if not row:
                    return self._error("图不存在", 404)
                src = Path(row["path"])
                return self._file(src, download_name=src.name)

            match_reveal = re.fullmatch(r"/api/reveal/(\d+)", path)
            if match_reveal and method == "POST":
                row = gallery.get_image(int(match_reveal.group(1)))
                if not row:
                    return self._error("图不存在", 404)
                target = Path(row["path"])
                if not target.exists():
                    return self._error(f"文件不在了：{target}", 404)
                try:
                    # Explorer /select needs commas in the same parameter value, and paths do not need quotes.
                    subprocess.Popen(["explorer", f"/select,{target}"])
                except OSError as exc:
                    return self._error(f"打不开资源管理器：{exc}")
                return self._json({"ok": True, "path": str(target)})

            # Open data directory is desktop-local only and requests from the mobile pairing channel are always rejected.
            if path == "/api/open-folder" and method == "POST":
                if not self._require_local():
                    return
                return self._json(_handle_open_folder(self._body()))

            # The frontend is read from disk on each refresh but the backend needs a restart to switch code, so an endpoint missing usually means the page is newer than the process and restarting the client fixes it.
            return self._error(
                f"没有这个接口：{path}\n"
                "这个功能需要重启客户端（页面是新版，后端还是旧进程）——"
                "关掉那个控制台窗口，重新双击 启动SD客户端.cmd", 404)
        except _InvalidBody as exc:
            return self._error(f"请求正文无效：{exc}", 400)
        except a1111.ApiError as exc:
            return self._error(f"A1111 出错：{exc}", 502)
        except Exception as exc:                      # noqa: BLE001
            if safety.is_memory_failure(exc):
                jobs.pause(str(exc) or type(exc).__name__)
            traceback.print_exc()
            return self._error(f"服务端异常：{exc}", 500)


# Request handling.

def _family_from_base(base: str) -> str:
    """Maps Civitai base-model names to generations using the shared mapping table in resources.py."""
    return resources.family_from_base(base)


class _DownloadRedirect(urllib.request.HTTPRedirectHandler):
    """Support Python 3.10 missing 308 GET and HEAD redirect handling while preserving Range and loop detection."""

    def redirect_request(self, request, fp, code, msg, headers, newurl):
        if code == 308 and request.get_method() in ("GET", "HEAD"):
            code = 307
        return super().redirect_request(request, fp, code, msg, headers, newurl)

    http_error_308 = urllib.request.HTTPRedirectHandler.http_error_302


def _net_opener() -> urllib.request.OpenerDirector:
    """Provide a network opener for Civitai search, covers, and downloads using data settings network_proxy first, then environment proxies, then Windows system proxy, avoiding the urllib NO_PROXY quirk while local addresses bypass the proxy."""
    def pick(source: dict) -> dict:
        return {key: value for key, value in (source or {}).items()
                if key in ("http", "https") and value}

    explicit = str(load_settings().get("network_proxy") or "").strip()
    if explicit:
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": explicit, "https": explicit}), _DownloadRedirect())
    proxies = pick(urllib.request.getproxies())
    if not proxies:
        try:
            proxies = pick(urllib.request.getproxies_registry())
        except Exception:                      # Catch-all is intentional for non-Windows systems and registry read failures.
            proxies = {}
    if not proxies:
        return urllib.request.build_opener(_DownloadRedirect())
    return urllib.request.build_opener(urllib.request.ProxyHandler(proxies), _DownloadRedirect())


CIVITAI_HOSTS = {"civitai.com", "civitai.red"}


def _civitai_host(value: str | None) -> str:
    """Allow only Civitai official domains so the frontend cannot proxy arbitrary hosts."""
    host = str(value or "").strip().lower()
    if not host or host == "civitai":
        return "civitai.com"
    if host == "www.civitai.com":
        return "civitai.com"
    if host in CIVITAI_HOSTS:
        return host
    raise ValueError("在线搜索来源只能是 civitai.com 或 civitai.red")


_catalog_gates = {host: online_catalog.CatalogGate() for host in CIVITAI_HOSTS}


def _civitai_items(query: str, kind: str, base_filter: str = "",
                   cursor: str = "", source_host: str = "civitai.com") -> tuple[list[dict], str]:
    """Provides directory queries and full version adaptation while preserving the existing download metadata contract."""
    host = _civitai_host(source_host)
    token = str(load_settings().get("civitai_token") or "").strip()
    scope = hashlib.sha256(token.encode()).digest()

    def get_json(url):
        def fetch():
            headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
            if token:
                headers["Authorization"] = "Bearer " + token
            request = urllib.request.Request(url, headers=headers)
            with _net_opener().open(request, timeout=25) as response:
                return response.read()

        gate = _catalog_gates[urllib.parse.urlsplit(url).hostname]
        return gate.load((scope, url), fetch, _retry_after_seconds)

    return online_catalog.search(query, kind, base_filter, cursor, host, get_json, _family_from_base)


def _fetch_civitai_version(version_id, source_host: str = "civitai.com") -> dict:
    """Fetch complete metadata for a single version by versionId as the persistent download source, rereading it for downloads so triggers, base model, and sidecar match, marking failures clearly while keeping the request body."""
    try:
        vid = int(version_id)
    except (TypeError, ValueError) as exc:
        raise ValueError("versionId 不合法") from exc
    host = _civitai_host(source_host)
    url = f"https://{host}/api/v1/model-versions/{vid}"
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
    token = str(load_settings().get("civitai_token") or "").strip()
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(url, headers=headers)
    with _net_opener().open(request, timeout=30) as response:
        data = json.loads(response.read().decode("utf-8"))
    if not isinstance(data, dict):
        raise RuntimeError("Civitai 版本接口返回的不是 JSON 对象")
    fetched_id = data.get("id")
    if fetched_id is None or str(fetched_id) != str(vid):
        raise RuntimeError(f"版本接口返回了别的版本：{fetched_id} != {vid}")
    model = data.get("model") if isinstance(data.get("model"), dict) else {}
    model_id = data.get("modelId") or model.get("id") or ""
    page = f"https://{host}/models/{model_id}" if model_id else ""
    if page and vid:
        page += f"?modelVersionId={vid}"
    primary_file = online_catalog.primary_file(data)
    file_size = online_catalog.file_size(primary_file)
    hashes = primary_file.get("hashes") if isinstance(primary_file.get("hashes"), dict) else {}
    return {
        "versionId": vid,
        "modelId": model_id,
        "versionName": data.get("name") or "",
        "baseModel": data.get("baseModel") or "",
        "trainedWords": [str(w).strip() for w in (data.get("trainedWords") or [])
                         if str(w).strip()],
        "description": data.get("description") or "",
        "modelDescription": model.get("description") or "",
        "page": page,
        "source_host": host,
        "metadata_fetched": True,
        "paidAccess": data.get("paidAccess") if isinstance(data.get("paidAccess"), dict) else {},
        "fileId": primary_file.get("id") or "",
        "fileName": primary_file.get("name") or "",
        "preview_urls": online_catalog.images_from(data),
        "fileSize": file_size,
        "fileSha256": str(hashes.get("SHA256") or "").upper(),
    }


def _merge_version_meta(meta: dict) -> dict:
    """Attach request-body metadata plus version-fetched full metadata, keeping the request body with a failure marker if fetching fails."""
    merged = dict(meta or {})
    version_id = merged.get("versionId")
    if not version_id:
        merged.setdefault("metadata_fetched", False)
        return merged
    try:
        fetched = _fetch_civitai_version(version_id, merged.get("source_host") or "civitai.com")
    except Exception as exc:                     # Lint suppression BLE001 allows the download itself to continue.
        merged["metadata_fetched"] = False
        merged["metadata_error"] = f"{type(exc).__name__}: {exc}"
        return merged
    # Override metadata fields only; keep download parameters such as name, kind, and thumb from the request body.
    for key, value in fetched.items():
        # Empty fields for the selected version are facts, so do not keep old triggers or descriptions from other versions in the list.
        if key in {"modelDescription", "preview_urls"} and not value:
            continue
        merged[key] = value
    merged["metadata_fetched"] = True
    return merged


def _handle_online_models(params: dict) -> dict:
    """Search models and LoRAs online through Civitai only, with optional base model filter and pagination cursor."""
    query = (params.get("query", [""])[0] or "").strip()[:2048]
    kind = (params.get("type", ["LORA"])[0] or "").strip()
    base_filter = (params.get("base", [""])[0] or "").strip()
    cursor = (params.get("cursor", [""])[0] or "").strip()
    try:
        source_host = _civitai_host(params.get("source", [""])[0])
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    items: list[dict] = []
    errors: list[str] = []
    next_cursor = ""
    try:
        if not (query or base_filter or cursor) and kind in {"Checkpoint", "LORA"}:
            civitai_items, next_cursor = online_catalog.recommendations(
                source_host, kind, lambda: _civitai_items(query, kind, "", "", source_host))
        else:
            civitai_items, next_cursor = _civitai_items(query, kind, base_filter, cursor, source_host)
        if kind == "Checkpoint":
            civitai_items = [item for item in civitai_items if item.get("type") == "Checkpoint"]
        if str(params.get("hide_paid", ["false"])[0]).lower() in {"true", "1"}:
            civitai_items = online_catalog.without_paid(civitai_items)
        items.extend(civitai_items)
        if not cursor:
            online_catalog.prefetch(items, _net_opener)
    except online_catalog.CatalogLimited as exc:
        return {"ok": False, "retry_after": exc.seconds, "error": f"请求过于频繁，请在 {exc.seconds} 秒后重试"}
    except Exception as exc:                      # noqa: BLE001
        errors.append(f"目录请求失败（HTTP {exc.code}）" if isinstance(exc, urllib.error.HTTPError) else str(exc) if isinstance(exc, ValueError) else f"目录暂时不可用（{type(exc).__name__}）")
    if not items and errors:
        return {"ok": False, "error": "；".join(errors)
                                      + f"。检查网络后重试——需要能打开 {source_host}。"}
    return {"ok": True, "count": len(items), "items": items, "errors": errors,
            "next_cursor": next_cursor, "source_host": source_host}


# Online download and install

_downloads: dict[str, dict] = {}
_downloads_lock = threading.Lock()
_DOWNLOAD_CHUNK = 1 << 20
_DOWNLOAD_READ_CHUNK = 256 << 10
_DOWNLOAD_MIN_SEGMENT = 4 << 20
_DOWNLOAD_MAX_CONNECTIONS = 8
_DOWNLOAD_LAYOUT_VERSION = 1
# Auto-cleanup on restart: completed records stay 24 hours in the task center; failure records without checkpoints stay 7 days; canceled records have no resume value and are cleaned on restart; failed tasks with a valid .part are exempt from these limits.
_DOWNLOAD_MAX_ROWS = 30
_DOWNLOAD_DONE_TTL = 24 * 60 * 60
_DOWNLOAD_FAILED_TTL = 7 * 24 * 60 * 60
_download_cooldown_lock = threading.Lock()
_download_cooldown_until: dict[str, float] = {}
_download_slots_lock = threading.Lock()
_download_source_slots = {
    host: threading.BoundedSemaphore(1) for host in ("civitai.com", "civitai.red")}
_download_waiting: dict[str, int] = {}
_download_start_lock = threading.Lock()
_download_next_start: dict[str, float] = {}


class _DownloadCancelled(Exception):
    """Treats user cancellation as a normal separate completion branch rather than an error."""


class _IncompleteDownload(RuntimeError):
    """Retain the .part file when connections end early so retries resume from the breakpoint."""


class _DownloadReconnect(Exception):
    """When the user switches routes, actively close the old connection and open a new one from the current byte position."""


class _DownloadCooling(Exception):
    """Handle rate limiting from a download source by yielding bandwidth to in-flight connections and resuming after the host cooldown ends."""


class _DownloadUnavailable(RuntimeError):
    """Stops automatic retries and keeps the original task when the origin returns an HTML page instead of the selected version file."""


def _download_limits() -> tuple[int, int]:
    settings = load_settings()
    try:
        connections = int(settings.get("download_connections") or 4)
    except (TypeError, ValueError):
        connections = 4
    try:
        retries = int(settings.get("download_retries") or 5)
    except (TypeError, ValueError):
        retries = 5
    return max(1, min(_DOWNLOAD_MAX_CONNECTIONS, connections)), max(1, min(10, retries))


def _download_route_limits() -> tuple[int, int, int]:
    settings = load_settings()
    try:
        chunk_mb = int(settings.get("download_route_chunk_mb") or 8)
    except (TypeError, ValueError):
        chunk_mb = 8
    try:
        stall_seconds = int(settings.get("download_stall_seconds") or 30)
    except (TypeError, ValueError):
        stall_seconds = 30
    try:
        stall_min_kb = int(settings.get("download_stall_min_kb") or 32)
    except (TypeError, ValueError):
        stall_min_kb = 32
    return (max(1, min(32, chunk_mb)) << 20,
            max(5, min(120, stall_seconds)),
            max(16, min(4096, stall_min_kb)) * 1024)


def _download_transport_limits(source_host: str, connections: int,
                               route_chunk: int) -> tuple[int, int]:
    """Reduce short-interval Range requests from one source with a fixed single stream and 256 MB chunks for Civitai, greatly lowering 429 risk."""
    host = str(source_host or "").lower()
    if host in {"civitai.com", "civitai.red"}:
        return 1, max(route_chunk, 256 << 20)
    return connections, route_chunk


def _download_url(version_id, source_host: str = "civitai.com", file_id=None) -> str:
    """Rebuild the download URL from current settings to avoid persisting tokenized URLs to disk."""
    host = _civitai_host(source_host)
    url = f"https://{host}/api/download/models/{int(version_id)}"
    params = {}
    if file_id is not None and str(file_id).strip():
        selected_file = int(file_id)
        if selected_file <= 0:
            raise ValueError("文件 ID 不合法")
        params["fileId"] = selected_file
    token = str(load_settings().get("civitai_token") or "").strip()
    if token:
        params["token"] = token
    if params:
        url += "?" + urllib.parse.urlencode(params)
    return url


_online_header_slots = threading.BoundedSemaphore(1)
_online_header_lock = threading.Lock()
_online_header_cache: dict[str, dict] = {}
_online_header_cache_loaded = False
_online_header_next_probe: dict[str, float] = {}
_legacy_probe_after: dict[str, float] = {}
_ONLINE_HEADER_CACHE_PATH = Path(online_catalog.COVER_CACHE_DIR) / "file-info-cache.json"


def _load_online_header_cache() -> None:
    global _online_header_cache_loaded
    if _online_header_cache_loaded:
        return
    _online_header_cache_loaded = True
    try:
        raw = json.loads(_ONLINE_HEADER_CACHE_PATH.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            for key, value in raw.items():
                if isinstance(value, dict) and value.get("header_inspected"):
                    _online_header_cache[str(key)] = value
    except (OSError, ValueError, TypeError):
        pass


def _save_online_header_cache() -> None:
    try:
        _ONLINE_HEADER_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        trimmed = dict(list(_online_header_cache.items())[-1500:])
        tmp = _ONLINE_HEADER_CACHE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(trimmed, ensure_ascii=False), encoding="utf-8")
        tmp.replace(_ONLINE_HEADER_CACHE_PATH)
    except OSError:
        pass


def _has_active_download_for_host(host: str) -> bool:
    wanted = str(host or "").lower()
    if not wanted:
        return False
    with _downloads_lock:
        for item in _downloads.values():
            if item.get("status") not in ("starting", "running", "cancelling", "downloading", "queued"):
                continue
            request = _download_request(item)
            item_host = (item.get("source_host") or request.get("source_host")
                         or _download_host(request.get("url") or item.get("url") or "")).lower()
            if item_host == wanted:
                return True
    return False


def _handle_online_file_info(params: dict) -> dict:
    """Limit reads to parse only the safetensors header of actual weights, with persistent caching and cooperation with ongoing downloads."""
    size = 0
    target = ""
    inspected = False
    failure = ""
    try:
        version = int(params.get("version", [""])[0])
        if version <= 0:
            raise ValueError("版本号无效")
    except (TypeError, ValueError) as exc:
        return {"ok": True, "file_size": 0, "train_target": "",
                "header_inspected": False, "error": str(exc)}
    source_host = _civitai_host(params.get("source", [""])[0])
    cache_key = f"{source_host}:{version}"
    with _online_header_lock:
        _load_online_header_cache()
        cached = _online_header_cache.get(cache_key)
        if cached:
            return {"ok": True, "file_size": int(cached.get("file_size") or 0),
                    "train_target": str(cached.get("train_target") or ""),
                    "header_inspected": bool(cached.get("header_inspected")), "error": ""}
    # Skip probing /api/download/models during active downloads or source rate-limit cooldowns to avoid 429 responses.
    if _has_active_download_for_host(source_host) or _download_cooldown_remaining(f"https://{source_host}/") > 0:
        return {"ok": False, "error": "下载源限流或下载中，暂缓头探测"}
    if not _online_header_slots.acquire(blocking=False):
        return {"ok": False, "error": "正在检查其他版本，请稍后重试"}
    try:
        with _online_header_lock:
            now = time.monotonic()
            # Older Android shells probe every visible card automatically.
            if params.get("inspect", [""])[0] != "1":
                if _legacy_probe_after.get(source_host, 0.0) > now:
                    return {"ok": False, "error": "训练组件 · 暂时无法读取"}
                _legacy_probe_after[source_host] = now + 30
            wait = _online_header_next_probe.get(source_host, 0.0) - now
            if wait > 0:
                _online_header_next_probe[source_host] = now + wait + 1.5
            else:
                _online_header_next_probe[source_host] = now + 1.5
        if wait > 0:
            time.sleep(min(wait, 2.0))
        if _has_active_download_for_host(source_host) or _download_cooldown_remaining(f"https://{source_host}/") > 0:
            return {"ok": False, "error": "下载源限流或下载中，暂缓头探测"}
        url = _download_url(version, source_host)
        max_header = 4 * 1024 * 1024
        request = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0", "Accept-Encoding": "identity",
            "Range": f"bytes=0-{7 + max_header}"})
        with _net_opener().open(request, timeout=8) as response:
            available = 0
            if response.status == 206:
                match = re.fullmatch(
                    r"bytes\s+(\d+)-(\d+)/(\d+|\*)",
                    response.headers.get("Content-Range", "").strip(),
                    re.IGNORECASE)
                if not match:
                    raise ValueError("下载源返回的分段范围无效")
                first, last = int(match.group(1)), int(match.group(2))
                total = 0 if match.group(3) == "*" else int(match.group(3))
                if first != 0 or (total and last >= total):
                    raise ValueError("下载源返回的分段范围无效")
                size, available = total, last + 1
            elif response.status == 200:
                size = available = int(response.headers.get("Content-Length") or 0)
            else:
                raise ValueError("下载源无法读取")
            prefix = response.read(8)
            length = int.from_bytes(prefix, "little")
            if len(prefix) != 8 or not 2 <= length <= max_header or (available and 8 + length > available):
                raise ValueError("文件头长度无效")
            raw = response.read(length)
            if len(raw) == length and raw.startswith(b"{"):
                header = json.loads(raw)
                if isinstance(header, dict):
                    tensors = {name: info for name, info in header.items()
                               if isinstance(info, dict) and {"dtype", "shape", "data_offsets"} <= info.keys()}
                    inspected = bool(tensors)
                    target = resources.train_target_from_header(tensors)
        if inspected:
            with _online_header_lock:
                _online_header_cache[cache_key] = {
                    "file_size": size,
                    "train_target": target,
                    "header_inspected": True,
                }
                _save_online_header_cache()
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            _set_download_cooldown(f"https://{source_host}/", _download_retry_delay(exc, 1))
        failure = str(exc)
    except Exception as exc:
        # Keep the existing list size when upstream rejects, times out, or returns an unsupported format.
        failure = str(exc)
    finally:
        _online_header_slots.release()
    return {"ok": True, "file_size": size, "train_target": target,
            "header_inspected": inspected, "error": failure}


def _download_request(item: dict) -> dict:
    request = item.get("request")
    return request if isinstance(request, dict) else {}


def _download_request_meta(item: dict) -> dict:
    meta = _download_request(item).get("meta")
    return meta if isinstance(meta, dict) else {}


def _download_target_dir(item: dict) -> str:
    raw = item.get("dir") or _download_request(item).get("target_dir") or ""
    return os.path.normcase(os.path.abspath(str(raw))) if str(raw).strip() else ""


def _download_identity(item: dict) -> tuple:
    """Defines download task identity so the same version installed into the same directory has one record, falling back to name plus directory for old records without version_id."""
    meta = _download_request_meta(item)
    version = item.get("version_id") or meta.get("versionId")
    kind = str(item.get("kind") or meta.get("kind") or "").casefold()
    host = str(item.get("source_host") or meta.get("source_host") or "civitai.com").casefold()
    target = _download_target_dir(item)
    if version:
        return ("version", str(version), kind, target, host)
    # Old records without a version number include the id to avoid merging two unrelated tasks as duplicates.
    return ("name", str(item.get("name") or "").casefold(), kind, target, host,
            str(item.get("id") or ""))


def _download_match_rank(item: dict) -> tuple:
    status = str(item.get("status") or "")
    return (1 if status in ("running", "starting", "cancelling") else 0,
            1 if _download_output_available(item) else 0,
            _download_finished_at(item))


def _matching_download_locked(identity: tuple) -> dict | None:
    """Caller holds _downloads_lock and receives the most reusable record for the same version and directory."""
    matches = [item for item in _downloads.values()
               if _download_identity(item) == identity]
    return max(matches, key=_download_match_rank) if matches else None


def _download_file_path(item: dict) -> Path | None:
    raw = str(item.get("file") or item.get("path") or "").strip()
    return Path(raw) if raw else None


def _download_tmp_path(item: dict) -> Path | None:
    final = _download_file_path(item)
    if final is None:
        return None
    # Always use string concatenation so the result matches the downloader path using Path.with_suffix with a .part suffix.
    return Path(str(final) + ".part")


def _download_partial_bytes(item: dict) -> int:
    """Count resume progress from actual .part and .part.segments files on disk rather than trusting the last saved done value."""
    tmp = _download_tmp_path(item)
    if tmp is None:
        return 0
    total = 0
    try:
        if tmp.is_file():
            total += tmp.stat().st_size
    except OSError:
        pass
    try:
        segments = Path(str(tmp) + ".segments")
        if segments.is_dir():
            for path in segments.glob("segment-*.part"):
                try:
                    total += path.stat().st_size
                except OSError:
                    pass
    except OSError:
        pass
    return total


def _download_int(value) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _download_output_available(item: dict) -> bool:
    target = str(item.get("path") or "").strip()
    if not target:
        return False
    try:
        path = Path(target)
        if not path.is_file():
            return False
        size = path.stat().st_size
    except OSError:
        return False
    expected = _download_int(item.get("total")) or _download_int(item.get("done"))
    return size > 0 and (not expected or size == expected)


def _download_finished_at(item: dict) -> float:
    try:
        return float(item.get("finished_at") or item.get("created_at") or 0)
    except (TypeError, ValueError):
        return 0.0


def _download_row_priority(item: dict) -> tuple:
    """Prefer duplicate records with a resumable checkpoint first, then those whose file still exists, then the newer one."""
    return (1 if _download_partial_bytes(item) > 0 else 0,
            1 if _download_output_available(item) else 0,
            _download_finished_at(item))


def _prune_download_rows(rows: list[dict], now: float | None = None) -> list[dict]:
    """Restart cleanup removes expired, invalid, cancelled, and duplicate old tasks while keeping valid checkpoints and retryable failed tasks."""
    now = time.time() if now is None else now
    kept: list[dict] = []
    for item in rows:
        status = item.get("status")
        finished = _download_finished_at(item)
        if status == "done":
            # Completed records whose local files are already deleted have no display value and are cleared after restart.
            if not _download_output_available(item):
                continue
            if finished and now - finished > _DOWNLOAD_DONE_TTL:
                continue
        elif status == "failed":
            # Failed tasks with checkpoints are kept indefinitely; those without are cleaned after 7 days.
            if (_download_partial_bytes(item) <= 0 and finished
                    and now - finished > _DOWNLOAD_FAILED_TTL):
                continue
        elif status == "cancelled":
            # After cancellation the checkpoint is cleared, the record is no longer retryable, and restart cleans it up.
            continue
        elif status not in ("running", "starting", "cancelling"):
            continue
        kept.append(item)

    best: dict[tuple, dict] = {}
    for item in kept:
        key = _download_identity(item)
        current = best.get(key)
        if current is None or _download_row_priority(item) > _download_row_priority(current):
            best[key] = item
    kept = sorted(best.values(),
                  key=lambda x: (_download_partial_bytes(x) > 0, _download_finished_at(x)),
                  reverse=True)
    return kept[:_DOWNLOAD_MAX_ROWS]


def _download_snapshot(item):
    # Use one redacted snapshot for task creation, deduplication, listing, and persistence.
    row = {k: v for k, v in item.items() if not k.startswith("_")}
    row["request"] = {k: v for k, v in _download_request(item).items() if k != "url"}
    for field in ("error", "note", "meta_error", "group_error"):
        if row.get(field):
            row[field] = re.sub(r"(?i)([?&]token=)[^&\s]+", lambda m: m[1] + "***", str(row[field]))
    return row


def _recent_downloads_locked(limit: int) -> list[dict]:
    # Keep insertion order for ties and sanitize only the rows being returned.
    newest = sorted(_downloads.values(),
                    key=lambda row: row.get("created_at") or row.get("finished_at") or 0,
                    reverse=True)
    return [_download_snapshot(item) for item in newest[:limit]]


def _persisted_download_rows_locked() -> list[dict]:
    rows = _recent_downloads_locked(_DOWNLOAD_MAX_ROWS)
    for row in rows:
        row["cancel"] = False
        row["speed_mb"] = 0 if row.get("status") != "running" else row.get("speed_mb", 0)
    return rows


def _persist_downloads_locked() -> None:
    """Save task description and state without the Civitai token, requiring the caller to hold the download lock."""
    payload = {"version": 1, "downloads": _persisted_download_rows_locked()}
    try:
        DOWNLOADS_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        temp = DOWNLOADS_STATE_PATH.with_suffix(DOWNLOADS_STATE_PATH.suffix + ".tmp")
        temp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        temp.replace(DOWNLOADS_STATE_PATH)
    except OSError as exc:
        print(f"Failed to save online download task: {exc}")


def _restore_downloads() -> None:
    """Restore failed or completed records at startup and convert previously running tasks to resumable failures while cleaning up expired entries and keeping failed tasks with valid .part files or recent retryable failures."""
    if not DOWNLOADS_STATE_PATH.is_file():
        return
    try:
        payload = json.loads(DOWNLOADS_STATE_PATH.read_text(encoding="utf-8"))
        rows = payload.get("downloads") if isinstance(payload, dict) else payload
        if not isinstance(rows, list):
            return
    except (OSError, ValueError, TypeError) as exc:
        print(f"Failed to read online download task records: {exc}")
        return
    now = time.time()
    candidates: list[dict] = []
    seen_ids: set[str] = set()
    for raw in rows:
        if not isinstance(raw, dict):
            continue
        item = dict(raw)
        task_id = str(item.get("id") or "")
        if not task_id or task_id in seen_ids:
            continue
        seen_ids.add(task_id)
        item["cancel"] = False
        item.pop("output_status", None)
        item["speed_mb"] = 0
        item["note"] = ""
        item["route_generation"] = 0
        meta = _download_request_meta(item)
        status = item.get("status")
        if status in ("running", "starting", "cancelling"):
            restored_file = _restored_complete_download(item)
            if restored_file:
                size, finished_at = restored_file
                item.update({
                    "status": "done",
                    "percent": 100,
                    "done": size,
                    "total": size or item.get("total") or 0,
                    "speed_mb": 0,
                    "error": "",
                    "error_kind": "",
                    "finished_at": finished_at,
                })
            else:
                done = _download_partial_bytes(item)
                expected = _download_int(item.get("total")) or _download_int(meta.get("fileSize"))
                if expected and done > expected:
                    done = expected
                item.update({
                    "status": "failed",
                    "done": done,
                    "total": expected or done,
                    "percent": round(done / expected * 100, 1) if expected else 0,
                    "speed_mb": 0,
                    "error_kind": "incomplete" if done else "error",
                    "error": ("客户端重启时下载中断；已保留断点，点「重试」会继续下载"
                              if done else
                              "客户端重启时下载中断；没有可续传的断点，点「重试」会重新下载"),
                    "finished_at": item.get("finished_at") or now,
                })
        elif status == "done":
            target = str(item.get("path") or "")
            if target:
                try:
                    size = Path(target).stat().st_size
                except OSError:
                    size = 0
                if size:
                    item.update({"percent": 100, "done": size, "total": item.get("total") or size})
        elif status == "failed":
            # Refresh failed tasks to the real disk checkpoint so the panel does not stay at stale progress after restart.
            done = _download_partial_bytes(item)
            if done:
                expected = _download_int(item.get("total")) or _download_int(meta.get("fileSize"))
                if expected and done > expected:
                    done = expected
                item.update({
                    "done": done,
                    "total": expected or done,
                    "percent": round(done / expected * 100, 1) if expected else 0,
                    "speed_mb": 0,
                })
                if "断点" not in str(item.get("error") or ""):
                    item["error"] = (str(item.get("error") or "下载中断")
                                     + "；已保留断点，点「重试」会继续下载")
        candidates.append(item)

    restored_rows = _prune_download_rows(candidates, now)
    restored = {str(item["id"]): item for item in restored_rows}
    with _downloads_lock:
        _downloads.clear()
        _downloads.update(restored)
        _persist_downloads_locked()


def _restored_complete_download(item: dict) -> tuple[int, float] | None:
    """Recover records as completed before restart when the file is fully on disk but the state was not yet saved."""
    target = str(item.get("path") or "")
    if not target:
        return None
    path = Path(target)
    try:
        if not path.is_file():
            return None
        stat = path.stat()
        created = float(item.get("created_at") or 0)
        if created and stat.st_mtime + 2 < created:
            return None
        meta = _download_request_meta(item)
        expected = int(item.get("total") or meta.get("fileSize") or 0)
        if expected:
            if stat.st_size != expected:
                return None
        elif not created:
            return None
        return stat.st_size, stat.st_mtime or time.time()
    except (OSError, TypeError, ValueError):
        return None


def _download_cancel_requested(state: dict) -> bool:
    with _downloads_lock:
        return bool(state.get("cancel") or state.get("_abort"))


def _download_route_generation(state: dict) -> int:
    with _downloads_lock:
        return int(state.get("route_generation") or 0)


def _download_retryable(exc: BaseException) -> bool:
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code in (408, 425, 429) or 500 <= exc.code < 600
    return isinstance(exc, (urllib.error.URLError, http.client.HTTPException,
                            TimeoutError, ConnectionError, OSError))


def _retry_after_seconds(exc: BaseException | None) -> float:
    if not isinstance(exc, urllib.error.HTTPError):
        return 0.0
    raw = str((exc.headers or {}).get("Retry-After") or "").strip()
    if not raw:
        return 0.0
    try:
        return max(0.0, float(raw))
    except ValueError:
        try:
            target = email.utils.parsedate_to_datetime(raw)
            return max(0.0, target.timestamp() - time.time())
        except (TypeError, ValueError, OverflowError):
            return 0.0


def _download_retry_delay(exc: BaseException | None, attempt: int) -> float:
    if isinstance(exc, urllib.error.HTTPError) and exc.code == 429:
        # 429 means server rate limiting and short retries only hit the wall again, so wait at least 15 seconds first and then back off exponentially while honoring Retry-After when present.
        return max(_retry_after_seconds(exc),
                   min(90.0, 15.0 * (2 ** min(6, max(0, attempt - 1)))))
    if isinstance(exc, urllib.error.HTTPError) and exc.code in (502, 503, 504):
        return max(_retry_after_seconds(exc),
                   min(30.0, 2.0 * (2 ** max(0, attempt - 1))))
    return min(8.0, 0.5 * (2 ** max(0, attempt - 1)))


def _download_host(url: str) -> str:
    host = str(urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _download_source_slot(url: str):
    """Allows two files from the same source to download concurrently while keeping independent per-file segment limits."""
    host = _download_host(url) or "unknown"
    with _download_slots_lock:
        return _download_source_slots.setdefault(host, threading.BoundedSemaphore(2))


def _wait_download_start(state, url):
    host = _download_host(url)
    spacing = 2.0 if host in ("civitai.com", "civitai.red") else 0.5
    while True:
        _wait_download_cooldown(state, url)
        if _download_cancel_requested(state):
            raise _DownloadCancelled
        with _download_start_lock:
            now = time.monotonic()
            delay = _download_next_start.get(host, 0) - now
            if delay <= 0:
                _download_next_start[host] = now + spacing
                return
        time.sleep(min(0.1, delay))


def _open_download(state, url, headers, timeout):
    # Reuse the parsed signed CDN URL for this file to avoid calling the download authorization API again for every Range request.
    target = state.get("_transfer_url") or url
    if target == url:
        _wait_download_start(state, url)
    try:
        response = _net_opener().open(urllib.request.Request(target, headers=headers), timeout=timeout)
    except urllib.error.HTTPError as error:
        if target == url or error.code not in (401, 403):
            raise
        state.pop("_transfer_url", None)  # When a signed URL expires, re-resolve only the same file and never switch versions.
        _wait_download_start(state, url)
        response = _net_opener().open(urllib.request.Request(url, headers=headers), timeout=timeout)
    try:
        _download_response_check(response)
    except Exception:
        response.close()
        raise
    resolved = response.geturl() or ""
    if resolved.startswith("https://") and resolved != url:
        state["_transfer_url"] = resolved  # Underscore-prefixed fields are never exposed or persisted.
    return response


def _download_cooldown_remaining(url: str) -> float:
    host = _download_host(url)
    if not host:
        return 0.0
    with _download_cooldown_lock:
        return max(0.0, _download_cooldown_until.get(host, 0.0) - time.monotonic())


def _set_download_cooldown(url: str, seconds: float) -> None:
    host = _download_host(url)
    if not host or seconds <= 0:
        return
    with _download_cooldown_lock:
        _download_cooldown_until[host] = max(
            _download_cooldown_until.get(host, 0.0), time.monotonic() + seconds)


def _wait_download_cooldown(state: dict, url: str) -> None:
    host = _download_host(url)
    while host:
        remaining = _download_cooldown_remaining(url)
        if remaining <= 0:
            with _downloads_lock:
                if str(state.get("note") or "").startswith("下载源限流，"):
                    state["note"] = _download_request(state).get("note", "")
            return
        if _download_cancel_requested(state):
            raise _DownloadCancelled
        with _downloads_lock:
            state["note"] = f"下载源限流，等待 {math.ceil(remaining)} 秒后继续"
        time.sleep(min(0.5, remaining))


def _wait_download_retry(state: dict, attempt: int,
                         exc: BaseException | None = None, url: str = "") -> None:
    delay = _download_retry_delay(exc, attempt)
    if isinstance(exc, urllib.error.HTTPError) and exc.code == 429:
        _set_download_cooldown(url, delay)
    deadline = time.monotonic() + delay
    while time.monotonic() < deadline:
        if _download_cancel_requested(state):
            raise _DownloadCancelled
        time.sleep(min(0.2, max(0.0, deadline - time.monotonic())))


def _download_response_check(response) -> None:
    final_url = (response.geturl() or "").lower()
    if any(key in final_url for key in ("/login", "auth/authorize", "download-auth")):
        raise RuntimeError("这个模型需要先在 Civitai 登录/授权才能下载 —— "
                           "去「目录…」设置里填 Civitai API key")
    ctype = (response.headers.get("Content-Type") or "").lower()
    if "text/html" in ctype:
        if urllib.parse.urlsplit(final_url).path.startswith(("/models/", "/model-versions/")):
            raise _DownloadUnavailable("源站未返回当前版本的模型文件，而是模型介绍页；已保留任务，不会更换版本")
        raise _DownloadUnavailable("下载源返回了网页而不是模型文件；已保留任务，请检查该版本的下载条件")


def _response_filename(response, base_name: str) -> str:
    filename = ""
    disposition = response.headers.get("Content-Disposition") or ""
    match = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', disposition)
    if match:
        filename = urllib.parse.unquote(match.group(1))
    if not filename.lower().endswith((".safetensors", ".ckpt", ".pt")):
        filename = f"{base_name}.safetensors"
    return _safe_filename(filename, f"{base_name}.safetensors")


def _bump_download_progress(state: dict, count: int) -> None:
    if not count:
        return
    with _downloads_lock:
        total = int(state.get("total") or 0)
        done = int(state.get("done") or 0) + count
        if total:
            done = min(done, total)
        state["done"] = done
        state["percent"] = round(done / total * 100, 1) if total else 0
        started = float(state.get("_speed_started") or time.monotonic())
        elapsed = max(0.2, time.monotonic() - started)
        base = int(state.get("_speed_base_done") or 0)
        state["speed_mb"] = round(max(0, done - base) / elapsed / 1024 ** 2, 2)


def _probe_download(url: str, state: dict, target_dir: Path, base_name: str,
                    task_id: str, expected_size: int, retries: int) -> tuple[Path, Path, int, bool]:
    """Probe total length, filename, and range support with a 1-byte Range request."""
    headers = {"User-Agent": "Mozilla/5.0", "Accept-Encoding": "identity", "Range": "bytes=0-0"}
    last_exc: BaseException | None = None
    attempt = 0
    while attempt < retries:
        attempt += 1
        if _download_cancel_requested(state):
            raise _DownloadCancelled
        try:
            _wait_download_cooldown(state, url)
            with _open_download(state, url, headers, 60) as response:
                _download_response_check(response)
                status = int(getattr(response, "status", 200) or 200)
                content_range = response.headers.get("Content-Range") or ""
                match = re.fullmatch(r"bytes\s+0-0/(\d+)", content_range.strip(), re.IGNORECASE)
                content_length = int(response.headers.get("Content-Length") or 0)
                total = int(match.group(1)) if match else (
                    expected_size if status == 200 and content_length <= 1 else content_length)
                supports_range = status == 206 and bool(match) and total > 0
                filename = _response_filename(response, base_name)
            path = target_dir / filename
            tmp = path.with_suffix(path.suffix + ".part")
            return path, tmp, total, supports_range
        except _DownloadCancelled:
            raise
        except Exception as exc:                       # noqa: BLE001
            last_exc = exc
            if not _download_retryable(exc) or attempt >= retries:
                raise
            with _downloads_lock:
                state["note"] = f"连接失败，正在第 {attempt + 1} 次重试"
            _wait_download_retry(state, attempt, exc, url)
    raise RuntimeError(f"下载连接失败：{last_exc}")


def _download_segment(url: str, destination: Path, start: int, end: int,
                      state: dict, retries: int, route_chunk: int,
                      stall_seconds: int, stall_min_bytes: int) -> None:
    """Download one inclusive byte range with a fresh connection per chunk, resuming from the current length after interruption or route changes."""
    expected = end - start + 1
    if expected <= 0:
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    existing = destination.stat().st_size if destination.is_file() else 0
    if existing > expected:
        with destination.open("r+b") as handle:
            handle.truncate(expected)
        existing = expected
    last_exc: BaseException | None = None
    attempts = 0
    seen_generation = _download_route_generation(state)
    while existing < expected:
        if _download_cancel_requested(state):
            raise _DownloadCancelled
        _wait_download_cooldown(state, url)
        current_generation = _download_route_generation(state)
        if current_generation != seen_generation:
            seen_generation = current_generation
            raise _DownloadReconnect
        attempts += 1
        if attempts > retries:
            break
        offset = start + existing
        request_end = min(end, offset + route_chunk - 1)
        request_expected = request_end - offset + 1
        request_received = 0
        attempt_start = existing
        request_started = time.monotonic()
        headers = {
            "User-Agent": "Mozilla/5.0",
            "Accept-Encoding": "identity",
            "Range": f"bytes={offset}-{request_end}",
        }
        try:
            with _open_download(state, url, headers, max(20, stall_seconds + 5)) as response:
                _download_response_check(response)
                status = int(getattr(response, "status", 200) or 200)
                content_range = response.headers.get("Content-Range") or ""
                match = re.fullmatch(r"bytes\s+(\d+)-(\d+)/(\d+|\*)",
                                     content_range.strip(), re.IGNORECASE)
                if status != 206 or not match or int(match.group(1)) != offset:
                    raise RuntimeError(
                        f"分段续传响应不对：请求从 {offset:,} 开始，"
                        f"收到 HTTP {status} / {content_range or '无 Content-Range'}")
                with destination.open("ab" if existing else "wb") as handle:
                    while request_received < request_expected:
                        if _download_cancel_requested(state):
                            raise _DownloadCancelled
                        current_generation = _download_route_generation(state)
                        if current_generation != seen_generation:
                            raise _DownloadReconnect
                        # 429 blocks only new requests; already approved healthy responses finish reading to avoid creating more reconnects.
                        chunk = response.read(min(_DOWNLOAD_READ_CHUNK,
                                                  request_expected - request_received))
                        if not chunk:
                            break
                        handle.write(chunk)
                        existing += len(chunk)
                        request_received += len(chunk)
                        _bump_download_progress(state, len(chunk))
                        elapsed = time.monotonic() - request_started
                        if (elapsed >= stall_seconds
                                and request_received / elapsed < stall_min_bytes):
                            raise _IncompleteDownload(
                                f"本条连接持续低速（{request_received / elapsed / 1024:.0f} KB/s），"
                                "正在换连接")
                    handle.flush()
            if request_received == request_expected:
                attempts = 0
                continue
            raise _IncompleteDownload(
                f"分段未收全：本次 {request_received:,} / {request_expected:,} 字节")
        except _DownloadCancelled:
            raise
        except _DownloadCooling:
            # Cooldown is not a failed retry; return to the loop top and wait for host cooldown before resuming.
            attempts = max(0, attempts - 1)
            with _downloads_lock:
                state["note"] = "下载源正在限流，暂停当前连接等待冷却"
            continue
        except _DownloadReconnect:
            seen_generation = _download_route_generation(state)
            attempts = 0
            with _downloads_lock:
                state["reconnects"] = int(state.get("reconnects") or 0) + 1
                state["note"] = "已按新线路重连下载"
            continue
        except Exception as exc:                       # noqa: BLE001
            last_exc = exc
            if not _download_retryable(exc) and not isinstance(exc, _IncompleteDownload):
                raise
            # A growing valid resume point does not consume the consecutive no-progress failure budget, so a slow connection that gets switched or a stream with repeated partial data can keep resuming.
            if existing > attempt_start:
                attempts = 0
            if attempts >= retries:
                break
            with _downloads_lock:
                state["note"] = ("断点持续增长，正在继续续传" if existing > attempt_start
                                 else f"分段断流，正在第 {attempts} 次续传")
            _wait_download_retry(state, attempts, exc, url)
    if existing >= expected:
        return
    if isinstance(last_exc, urllib.error.HTTPError) and last_exc.code == 429:
        raise last_exc
    raise RuntimeError(f"分段下载失败（已重试 {retries} 次）：{last_exc}")


def _check_download_cancelled(state):
    if state is not None and _download_cancel_requested(state):
        raise _DownloadCancelled


def _merge_download_segments(tmp: Path, segments: list[Path], segments_dir: Path,
                             expected_size: int, *, state=None) -> None:
    _check_download_cancelled(state)
    # The complete single-connection file is already in tmp, and copying it again would needlessly occupy an entire extra model copy.
    if len(segments) == 1 and segments[0] == tmp:
        actual = tmp.stat().st_size
        if expected_size and actual != expected_size:
            raise _IncompleteDownload(f"单段下载大小不对：{actual:,} / {expected_size:,} 字节")
        shutil.rmtree(segments_dir, ignore_errors=True)
        return
    merged = tmp.with_name(tmp.name + ".merge")
    try:
        with merged.open("wb") as output:
            for part in segments:
                with part.open("rb") as source:
                    while True:
                        _check_download_cancelled(state)
                        chunk = source.read(_DOWNLOAD_CHUNK)
                        if not chunk:
                            break
                        output.write(chunk)
        actual = merged.stat().st_size
        if expected_size and actual != expected_size:
            raise _IncompleteDownload(f"分段合并后大小不对：{actual:,} / {expected_size:,} 字节")
        merged.replace(tmp)
    finally:
        merged.unlink(missing_ok=True)
    shutil.rmtree(segments_dir, ignore_errors=True)


def _download_segment_specs(total: int, connections: int) -> list[tuple[int, int, int]]:
    connections = max(1, min(connections, max(1, total // _DOWNLOAD_MIN_SEGMENT)))
    segment_size = math.ceil(total / connections)
    specs = []
    for index in range(connections):
        start = index * segment_size
        end = min(total, (index + 1) * segment_size) - 1
        if start <= end:
            specs.append((index, start, end))
    return specs


def _legacy_segment_connections(segments_dir: Path) -> int:
    """Recover the old layout of legacy directories without a manifest from consecutive segment-00N.part files."""
    indices = set()
    try:
        for path in segments_dir.glob("segment-*.part"):
            match = re.fullmatch(r"segment-(\d{3})\.part", path.name)
            if match:
                indices.add(int(match.group(1)))
    except OSError:
        return 1
    if not indices or min(indices) != 1:
        return 1
    connections = max(indices) + 1
    return connections if indices == set(range(1, connections)) else 1


def _partial_fits_layout(tmp: Path, segments_dir: Path,
                         specs: list[tuple[int, int, int]]) -> bool:
    paths = [tmp] + [segments_dir / f"segment-{index:03d}.part"
                     for index, _start, _end in specs[1:]]
    for path, (_index, start, end) in zip(paths, specs):
        try:
            if path.is_file() and path.stat().st_size > end - start + 1:
                return False
        except OSError:
            return False
    return True


def _read_download_layout(manifest: Path, total: int) -> list[tuple[int, int, int]] | None:
    try:
        payload = json.loads(manifest.read_text(encoding="utf-8"))
        if payload.get("version") != _DOWNLOAD_LAYOUT_VERSION or int(payload.get("total")) != total:
            return None
        specs = []
        for row in payload.get("segments") or []:
            index, start, end = int(row["index"]), int(row["start"]), int(row["end"])
            if specs and start != specs[-1][2] + 1:
                return None
            if index != len(specs) or start < 0 or end < start or end >= total:
                return None
            specs.append((index, start, end))
        return specs if specs and specs[-1][2] == total - 1 else None
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        return None


def _write_download_layout(manifest: Path,
                           specs: list[tuple[int, int, int]], total: int) -> None:
    payload = {
        "version": _DOWNLOAD_LAYOUT_VERSION,
        "total": total,
        "segments": [
            {"index": index, "start": start, "end": end}
            for index, start, end in specs
        ],
    }
    temp = manifest.with_name(manifest.name + ".tmp")
    temp.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    temp.replace(manifest)


def _download_segmented(url: str, tmp: Path, total: int, state: dict,
                        connections: int, retries: int, route_chunk: int,
                        stall_seconds: int, stall_min_bytes: int) -> None:
    """Uses up to connections concurrent Range requests and treats an old single-stream .part file as segment zero for resumption."""
    segments_dir = tmp.with_name(tmp.name + ".segments")
    segments_dir.mkdir(parents=True, exist_ok=True)
    manifest = segments_dir / "manifest.json"
    specs = _read_download_layout(manifest, total)
    if specs is None:
        legacy_connections = _legacy_segment_connections(segments_dir)
        candidate = _download_segment_specs(total, legacy_connections)
        if legacy_connections > 1 and _partial_fits_layout(tmp, segments_dir, candidate):
            specs = candidate
        else:
            default = _download_segment_specs(total, connections)
            if tmp.is_file() and tmp.stat().st_size > default[0][2] - default[0][1] + 1:
                _remove_download_partial(tmp)
            if legacy_connections > 1:
                _remove_download_partial(tmp)
            segments_dir.mkdir(parents=True, exist_ok=True)
            specs = _download_segment_specs(total, connections)
        _write_download_layout(manifest, specs, total)
    else:
        for path in segments_dir.glob("segment-*.part"):
            match = re.fullmatch(r"segment-(\d{3})\.part", path.name)
            if match and int(match.group(1)) >= len(specs):
                path.unlink(missing_ok=True)
    paths = [tmp] + [segments_dir / f"segment-{index:03d}.part"
                     for index, _start, _end in specs[1:]]
    sizes = [path.stat().st_size if path.is_file() else 0 for path in paths]
    with _downloads_lock:
        state.update({
            "total": total,
            "done": min(total, sum(sizes)),
            "percent": round(min(total, sum(sizes)) / total * 100, 1),
            "transfers": min(connections, len(specs)),
            "_speed_started": time.monotonic(),
            "_speed_base_done": min(total, sum(sizes)),
            "_abort": "",
        })
    errors: list[BaseException] = []
    errors_lock = threading.Lock()

    def worker(index: int, start: int, end: int, path: Path) -> None:
        try:
            _download_segment(url, path, start, end, state, retries, route_chunk,
                              stall_seconds, stall_min_bytes)
        except Exception as exc:                       # noqa: BLE001
            with errors_lock:
                errors.append(exc)
            with _downloads_lock:
                if not isinstance(exc, _DownloadCancelled):
                    state["_abort"] = str(exc)

    # Preserve the segment layout of old checkpoints while respecting current concurrency limits.
    parts = [(*spec, path) for spec, path in zip(specs, paths)]
    for offset in range(0, len(parts), connections):
        threads = [threading.Thread(target=worker, args=part, daemon=True)
                   for part in parts[offset:offset + connections]]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        if errors:
            break
    real_errors = [exc for exc in errors if not isinstance(exc, _DownloadCancelled)]
    if real_errors:
        raise real_errors[0]
    if errors:
        raise _DownloadCancelled
    expected_sizes = [end - start + 1 for _index, start, end in specs]
    actual_sizes = [path.stat().st_size if path.is_file() else 0 for path in paths]
    if actual_sizes != expected_sizes:
        raise _IncompleteDownload(
            f"分段未收全：{sum(actual_sizes):,} / {total:,} 字节")
    _merge_download_segments(tmp, paths, segments_dir, total, state=state)


def _download_single_stream(url: str, tmp: Path, state: dict) -> None:
    """Provide a fallback when Range is unavailable while still resuming from an existing .part if the server accepts Range."""
    _wait_download_cooldown(state, url)
    resume_from = tmp.stat().st_size if tmp.is_file() else 0
    headers = {"User-Agent": "Mozilla/5.0", "Accept-Encoding": "identity"}
    if resume_from:
        headers["Range"] = f"bytes={resume_from}-"
    with _open_download(state, url, headers, 60) as response:
        _download_response_check(response)
        content_length = int(response.headers.get("Content-Length") or 0)
        status = int(getattr(response, "status", 200) or 200)
        mode = "wb"
        if resume_from and status == 206:
            content_range = response.headers.get("Content-Range") or ""
            match = re.fullmatch(r"bytes\s+(\d+)-(\d+)/(\d+|\*)",
                                 content_range.strip(), re.IGNORECASE)
            if not match or int(match.group(1)) != resume_from:
                raise RuntimeError("断点续传响应范围不对")
            total = int(match.group(3)) if match.group(3) != "*" else resume_from + content_length
            mode = "ab"
        else:
            resume_from = 0
            total = content_length
        with _downloads_lock:
            state.update({
                "total": total,
                "done": resume_from,
                "percent": round(resume_from / total * 100, 1) if total else 0,
                "transfers": 1,
                "_speed_started": time.monotonic(),
                "_speed_base_done": resume_from,
            })
        with tmp.open(mode) as handle:
            while True:
                if _download_cancel_requested(state):
                    raise _DownloadCancelled
                chunk = response.read(_DOWNLOAD_CHUNK)
                if not chunk:
                    break
                handle.write(chunk)
                _bump_download_progress(state, len(chunk))
    actual = tmp.stat().st_size
    if state.get("total") and actual != state["total"]:
        raise _IncompleteDownload(
            f"下载不完整：已收到 {actual:,} / {state['total']:,} 字节")


def _has_download_partial(tmp: Path | None) -> bool:
    if tmp is None:
        return False
    try:
        if tmp.is_file() and tmp.stat().st_size > 0:
            return True
    except OSError:
        pass
    segments = tmp.with_name(tmp.name + ".segments")
    try:
        return segments.is_dir() and any(
            path.is_file() and path.stat().st_size > 0 for path in segments.iterdir())
    except OSError:
        return False


def _remove_download_partial(tmp: Path | None) -> None:
    if tmp is None:
        return
    for path in (tmp, tmp.with_name(tmp.name + ".merge")):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
    shutil.rmtree(tmp.with_name(tmp.name + ".segments"), ignore_errors=True)


def _safe_filename(name: str, fallback: str) -> str:
    """Convert a model name into a safe filename."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", (name or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if not cleaned:
        cleaned = fallback
    return cleaned[:120]


def _verify_weight_file(path: Path, expected_size: int = 0,
                        expected_sha256: str = "", *, state=None) -> None:
    """Validate completed downloads by blocking silent failures such as a login-page HTML returned with HTTP 200 instead of a safetensors file."""
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise RuntimeError(f"文件不见了：{exc}") from exc
    if expected_size and size != expected_size:
        raise RuntimeError(f"下载不完整：已收到 {size:,} / {expected_size:,} 字节")
    if size < 4096:
        raise RuntimeError(f"下到的文件只有 {size} 字节，明显不是模型")
    try:
        with open(path, "rb") as handle:
            head = handle.read(16)
    except OSError as exc:
        raise RuntimeError(f"读不了下载的文件：{exc}") from exc
    looks_like_text_payload = head.lstrip()[:1] in (b"<", b"{")
    is_safetensors = path.name.lower().endswith((".safetensors", ".safetensors.part"))
    if not is_safetensors and looks_like_text_payload:
        raise RuntimeError("下到的是网页/JSON（多半是需要登录，或者这个模型不让下载），不是模型文件") from None
    if is_safetensors:
        (header_len,) = struct.unpack("<Q", head[:8])
        if not 0 < header_len < 100_000_000:
            if looks_like_text_payload:
                raise RuntimeError(
                    "下到的是网页/JSON（多半是需要登录，或者这个模型不让下载），不是模型文件") from None
            raise RuntimeError("下到的文件不是有效的 safetensors（文件头不对）") from None
        try:
            with open(path, "rb") as handle:
                handle.read(8)
                header = json.loads(handle.read(min(header_len, 5_000_000)).decode("utf-8"))
        except (OSError, ValueError, UnicodeDecodeError):
            if looks_like_text_payload:
                raise RuntimeError(
                    "下到的是网页/JSON（多半是需要登录，或者这个模型不让下载），不是模型文件") from None
            raise RuntimeError("下到的文件不是有效的 safetensors（头部读不出来）") from None
        if not isinstance(header, dict) or not header:
            raise RuntimeError("下到的文件不是有效的 safetensors（头部是空的）") from None
    expected_sha256 = str(expected_sha256 or "").strip().upper()
    if expected_sha256:
        digest = hashlib.sha256()
        try:
            with open(path, "rb") as handle:
                for chunk in iter(lambda: handle.read(1 << 20), b""):
                    _check_download_cancelled(state)
                    digest.update(chunk)
        except OSError as exc:
            raise RuntimeError(f"校验下载文件失败：{exc}") from exc
        actual = digest.hexdigest().upper()
        if actual != expected_sha256:
            raise RuntimeError(f"SHA256 不一致：本地 {actual}，来源 {expected_sha256}")


def _save_source_cover(path: Path, meta: dict | None) -> str:
    """Saves download-source preview images as local covers only when the user has not set one, returning an empty string when no preview is available."""
    meta = meta or {}
    base = path.stem if meta.get("kind") == "Checkpoint" else resources.parse_variant(path.stem)[0]
    urls = list(dict.fromkeys(filter(None, [*(meta.get("preview_urls") or []), meta.get("thumb")])))
    for url in urls[:4]:
        if resources.cover_path(base, path)[0]:
            break
        try:
            data, _ = online_catalog.cover(url, _net_opener, retry=True)
            if resources.cover_path(base, path)[0]:
                break
            saved = resources.save_cover_bytes(base, data)
        except Exception:  # Catch-all is intentional because failing to fetch an image must not affect weight installation.
            continue
        resources.invalidate()
        return saved.name
    return ""


def _reserve_download_locked(state, path):
    """Perform this in the same critical section as writing state.file to prevent same-name breakpoints shared across versions."""
    reserved = {_download_file_path(item) for item in _downloads.values()
                if item is not state and item.get("status") != "done"}
    reserved.update(item.get("_final_path") for item in _downloads.values() if item is not state)
    candidate = path
    index = 0
    remembered = _download_file_path(state)
    while (candidate in reserved or candidate.exists() or
           (candidate != remembered and _has_download_partial(Path(str(candidate) + ".part")))):
        index += 1
        suffix = state["id"] if index == 1 else f"{state['id']}_{index}"
        candidate = path.with_name(f"{path.stem}_{suffix}{path.suffix}")
    return candidate


def _install_verified_download(state, tmp, path, expected_size):
    """Make cancellation mutually exclusive with entering the install phase and avoid holding the download list lock during file moves."""
    with _downloads_lock:
        if state.get("cancel") or state.get("_abort"):
            raise _DownloadCancelled
        state["_installing"] = True
    if path.exists():
        raise FileExistsError(f"目标目录已有同名文件：{path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        tmp.rename(path)
    except OSError as exc:
        import errno
        if exc.errno != errno.EXDEV:
            raise
        # Copy across drives to a temporary file in the target directory first to avoid exposing a partial file.
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".part", delete=False) as fh:
            staged = Path(fh.name)
        try:
            shutil.copyfile(tmp, staged)
            staged.rename(path)
        finally:
            staged.unlink(missing_ok=True)
        tmp.unlink(missing_ok=True)
    with _downloads_lock:
        request = dict(_download_request(state))
        request["target_dir"] = str(path.parent)
        state.update(path=str(path), file=str(path), dir=str(path.parent), request=request,
                     total=expected_size, note="已安装，正在保存模型信息")
        _persist_downloads_locked()


def _download_worker(task_id: str, url: str, target_dir: Path, base_name: str,
                     meta: dict | None = None) -> None:
    """Download in segments to .part files with automatic single-segment resume and install only after full length and source hash verification."""
    state = _downloads[task_id]
    # Resumed tasks may be canceled while waiting for a download slot, so locate the old checkpoint early for cleanup.
    tmp: Path | None = _download_tmp_path(state)
    path: Path | None = None
    total = 0
    connections, retries = _download_limits()
    route_chunk, stall_seconds, stall_min_bytes = _download_route_limits()
    source_slot = _download_source_slot(url)
    slot_acquired = False
    queued = False
    host = _download_host(url) or "unknown"
    try:
        with _download_slots_lock:
            _download_waiting[host] = _download_waiting.get(host, 0) + 1
            ahead = _download_waiting[host] - 1
        queued = True
        if ahead:
            with _downloads_lock:
                state["note"] = f"排队等待同一下载源（前方 {ahead} 项任务）"
        while not _download_cancel_requested(state) and not slot_acquired:
            slot_acquired = source_slot.acquire(timeout=0.25)
        with _downloads_lock:
            state["note"] = _download_request(state).get("note", "")
        if state.get("cancel"):
            raise _DownloadCancelled
        meta = _merge_version_meta(meta or {})
        resolved_target = target_dir
        if resources.comfy_compat.enabled():
            kind = str(meta.get("kind") or state.get("kind") or "")
            package_layout = resources.weight_package_layout(tmp) if tmp and tmp.is_file() else ""
            resolved_target = _model_download_dir(
                kind, load_settings(), name=base_name,
                base_model=str(meta.get("baseModel") or ""),
                package_layout=package_layout,
            )
        if resolved_target.resolve() != target_dir.resolve():
            target_dir = resolved_target
            with _downloads_lock:
                request = dict(_download_request(state))
                request["target_dir"] = str(target_dir)
                state["dir"] = str(target_dir)
                state["request"] = request
                state["note"] = "已按模型类型切换到 ComfyUI 对应目录"
                _persist_downloads_locked()
        target_dir.mkdir(parents=True, exist_ok=True)
        source_host = str(meta.get("source_host") or state.get("source_host") or "")
        # One version can have multiple quantization files, so select exactly by official primary file ID instead of relying on the source site default file choice.
        version_id = meta.get("versionId") or state.get("version_id")
        if version_id and meta.get("fileId"):
            url = _download_url(version_id, source_host, file_id=meta["fileId"])
            with _downloads_lock:
                request = dict(_download_request(state))
                request.update({"url": url, "meta": meta})
                state["request"] = request
                state["file_id"] = meta["fileId"]
        connections, route_chunk = _download_transport_limits(
            source_host, connections, route_chunk)
        remembered = str(state.get("file") or "").strip()
        if remembered:
            candidate = Path(remembered)
            if candidate.parent == target_dir and not candidate.exists():
                path = candidate
                tmp = candidate.with_suffix(candidate.suffix + ".part")
        expected_size = int(meta.get("fileSize") or 0)
        total = expected_size
        probed_path, _, total, supports_range = _probe_download(
            url, state, target_dir, base_name, task_id, expected_size, retries)
        with _downloads_lock:
            if state.get("cancel"):
                raise _DownloadCancelled
            path = _reserve_download_locked(state, path or probed_path)
            tmp = path.with_suffix(path.suffix + ".part")
            state.update({"status": "running", "file": str(path), "total": total,
                          "error": "", "_abort": ""})
            _persist_downloads_locked()
        if supports_range and total >= 4096:
            _download_segmented(url, tmp, total, state, connections, retries,
                                route_chunk, stall_seconds, stall_min_bytes)
        else:
            attempt = 0
            while attempt < retries:
                attempt += 1
                try:
                    _download_single_stream(url, tmp, state)
                    break
                except (_IncompleteDownload, OSError, http.client.HTTPException) as exc:
                    if not _download_retryable(exc) and not isinstance(exc, _IncompleteDownload):
                        raise
                    if attempt == retries:
                        if isinstance(exc, urllib.error.HTTPError) and exc.code == 429:
                            _set_download_cooldown(url, _download_retry_delay(exc, attempt))
                        raise
                    _wait_download_retry(state, attempt, exc, url)
        actual_size = tmp.stat().st_size
        if total and actual_size != total:
            raise _IncompleteDownload(
                f"下载不完整：已收到 {actual_size:,} / {total:,} 字节")
        expected_size = total or int(meta.get("fileSize") or 0)
        if expected_size and actual_size != expected_size:
            raise _IncompleteDownload(
                f"下载不完整：已收到 {actual_size:,} / {expected_size:,} 字节")
        _check_download_cancelled(state)
        _verify_weight_file(tmp, expected_size=expected_size, state=state,
                            expected_sha256=str(meta.get("fileSha256") or ""))
        if resources.comfy_compat.enabled():
            final_dir = _model_download_dir(
                str(meta.get("kind") or state.get("kind") or ""),
                load_settings(), name=path.name,
                base_model=str(meta.get("baseModel") or ""),
                package_layout=resources.weight_package_layout(tmp),
            )
            if final_dir != path.parent:
                with _downloads_lock:
                    path = _reserve_download_locked(state, final_dir / path.name)
                    state["_final_path"] = path
        _install_verified_download(state, tmp, path, actual_size)
        extras = download_metadata.record(path, meta, _save_source_cover) if meta else {}
        with _downloads_lock:
            state.update(extras)
            state.update({"status": "done", "percent": 100, "done": actual_size,
                          "total": expected_size or total or actual_size,
                           "path": str(path), "finished_at": time.time(),
                           "speed_mb": 0, "_abort": ""})
            _persist_downloads_locked()
    except Exception as exc:                       # noqa: BLE001
        done = int(state.get("done") or 0)
        if isinstance(exc, _DownloadCancelled):
            keep_partial = False
        else:
            keep_partial = bool(done) or _has_download_partial(tmp)
        if not keep_partial:
            _remove_download_partial(tmp)
        if isinstance(exc, _DownloadCancelled):
            with _downloads_lock:
                state.update({"status": "cancelled", "error": "", "speed_mb": 0,
                              "cancel": False, "finished_at": time.time()})
                _persist_downloads_locked()
            return
        hint = ""
        if isinstance(exc, urllib.error.HTTPError) and exc.code in (401, 403):
            hint = "（这个模型需要登录 Civitai，去设置里填 API key）"
        # A RuntimeError raised by our own code is already human-readable, so do not prefix it with the exception class name.
        message = str(exc) if isinstance(exc, RuntimeError) else f"{type(exc).__name__} {exc}"
        error_kind = ("unavailable" if isinstance(exc, _DownloadUnavailable)
                      else "checksum" if "SHA256 不一致" in message
                      else "rate_limit" if ((isinstance(exc, urllib.error.HTTPError) and exc.code == 429)
                                            or "HTTP Error 429" in message
                                            or "Too Many Requests" in message)
                      else "incomplete" if isinstance(exc, _IncompleteDownload)
                      else "error")
        if error_kind == "unavailable" and (meta or {}).get("paidAccess"):
            message = "此版本带有付费访问标记，源站未向当前 API key 返回文件；请确认账号下载权限及 API key 后重试，已保留原版本和任务"
        if error_kind == "rate_limit":
            _set_download_cooldown(url, _download_retry_delay(exc, retries))
            message += "；Civitai 正在限流，稍等几分钟再重试"
        if keep_partial and error_kind == "checksum":
            message += "；已保留损坏断点，点「重试」会先清理再从零下载"
        elif keep_partial:
            message += "；已保留断点，点「重试」会继续下载"
        with _downloads_lock:
            state.update({"status": "failed", "error": f"{message}{hint}",
                          "done": done, "total": total, "speed_mb": 0,
                          "finished_at": time.time(), "_abort": "", "error_kind": error_kind})
            _persist_downloads_locked()
    finally:
        with _downloads_lock:
            state.pop("_final_path", None)
        if queued:
            with _download_slots_lock:
                _download_waiting[host] = max(0, _download_waiting.get(host, 1) - 1)
        if slot_acquired:
            source_slot.release()


def _model_download_dir(kind: str, settings: dict, *, name: str, base_model: str,
                        package_layout: str = "") -> Path:
    """Unifies ComfyUI mode under the model root and preserves legacy settings for A1111 compatibility mode."""
    if resources.comfy_compat.enabled():
        return resources.comfy_model_dir(
            kind, name=name, base_model=base_model, package_layout=package_layout,
        )
    if str(kind) == "Checkpoint":
        return Path(settings.get("webui_ckpt_dir") or A1111_CKPT_DIR)
    folder = str(settings.get("webui_lora_dir") or "").strip()
    if not folder:
        raise ValueError("没有配置 LoRA 目标目录")
    return Path(folder)


def _handle_online_download(body: dict) -> dict:
    """Download a model to a local directory from Civitai only, with backend-built URLs rather than frontend-supplied URLs."""
    kind = str(body.get("kind") or "")
    settings = load_settings()
    note = ""
    try:
        version_id = int(body.get("version_id"))
    except (TypeError, ValueError):
        return {"ok": False, "error": "缺少 version_id"}
    if version_id <= 0:
        return {"ok": False, "error": "版本号无效"}
    try:
        source_host = _civitai_host(body.get("source_host"))
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    name = _safe_filename(str(body.get("name") or ""), f"model_{version_id}")
    try:
        target_dir = _model_download_dir(
            kind, settings, name=name, base_model=str(body.get("base") or ""),
        )
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    if not target_dir.is_absolute():
        return {"ok": False, "error": "请配置绝对路径作为下载目标目录"}
    url = _download_url(version_id, source_host)
    # Author-provided preview image; use the 512-wide version as cover because the 300-wide card version is too small.
    thumb = str(body.get("thumb") or "")
    if thumb:
        thumb = thumb.replace("/width=300/", "/width=512/")
    meta = {
        "name": name,
        "kind": kind,
        "versionId": body.get("version_id"),
        "modelId": body.get("model_id"),
        "versionName": str(body.get("version_name") or ""),
        "baseModel": str(body.get("base") or ""),
        # Do not truncate because authors may write dozens of outfit lines; the request body is only a fallback and the worker fetches the full version by versionId.
        "trainedWords": [str(w).strip() for w in (body.get("trained_words") or [])
                         if str(w).strip()],
        "description": str(body.get("description") or ""),
        "modelDescription": str(body.get("model_description") or ""),
        "page": str(body.get("page") or ""),
        "source_host": source_host,
        "thumb": thumb,
        "preview_urls": [url for url in (body.get("preview_urls") or [])[:4] if isinstance(url, str)]
                        if isinstance(body.get("preview_urls"), list) else [],
        "metadata_fetched": False,
    }

    identity = _download_identity({
        "version_id": version_id, "kind": kind, "source_host": source_host,
        "dir": str(target_dir), "name": name,
    })
    def create_locked():
        task_id = uuid.uuid4().hex[:8]
        _downloads[task_id] = {
            "id": task_id, "name": name, "kind": kind, "status": "starting",
            "version_id": version_id, "source_host": source_host, "created_at": time.time(),
            "percent": 0, "done": 0, "total": 0, "speed_mb": 0,
            "path": "", "error": "", "dir": str(target_dir), "note": note, "cover": "",
            "cancel": False,
            # Remember the original request so retry can reopen it in place without returning to search results.
            "request": {"url": url, "target_dir": str(target_dir), "base_name": name,
                        "meta": meta, "note": note},
        }
        _persist_downloads_locked()
        return _download_snapshot(_downloads[task_id])

    reuse_id = ""
    task: dict = {}
    with _downloads_lock:
        existing = _matching_download_locked(identity)
        if existing is not None:
            state = existing.get("status")
            # Repeated clicks on a running task return the same task without spawning a second worker; installed tasks whose files still exist are not downloaded again.
            if (state in ("running", "starting", "cancelling")
                    or (state == "done" and _download_output_available(existing))):
                return {"ok": True, "task": _download_snapshot(existing), "deduplicated": True}
            # If a task failed or completed but the file is gone, reuse the old task keeping its .part breakpoint and reopen it.
            reuse_id = str(existing.get("id") or "")
        if not reuse_id:
            task = create_locked()
    if reuse_id:
        result = _handle_download_retry({"id": reuse_id})
        with _downloads_lock:
            current = _downloads.get(reuse_id)
            if result.get("ok") and current is not None:
                return {"ok": True, "task": _download_snapshot(current), "deduplicated": True}
            if current is not None and current.get("status") in (
                    "running", "starting", "cancelling"):
                return {"ok": True, "task": _download_snapshot(current), "deduplicated": True}
            # Recreate only when the old task has been removed so concurrent retries do not start duplicates.
            if current is not None:
                return result
            existing = _matching_download_locked(identity)
            if existing is not None:
                return {"ok": True, "task": _download_snapshot(existing), "deduplicated": True}
            task = create_locked()
    task_id = str(task.get("id") or "")
    threading.Thread(target=_download_worker,
                     args=(task_id, url, target_dir, name, meta), daemon=True).start()
    return {"ok": True, "task": task}


def _handle_download_list() -> dict:
    with _downloads_lock:
        items = _recent_downloads_locked(20)
    for item in items:
        meta = _download_request_meta(item)
        item["version_id"] = item.get("version_id") or meta.get("versionId")
        item["source_host"] = item.get("source_host") or meta.get("source_host") or "civitai.com"
        if item.get("status") != "done":
            continue
        item["output_status"] = "missing"
        target = str(item.get("path") or "")
        if not target:
            continue
        try:
            path = Path(target)
            if path.is_file():
                size = path.stat().st_size
                expected = item.get("total") or item.get("done") or 0
                item["output_status"] = "available" if size > 0 and (not expected or size == expected) else "changed"
        except OSError:
            item["output_status"] = "unavailable"
    return {"ok": True, "downloads": items}


def _handle_download_cancel(body: dict) -> dict:
    """Cancel a running download by setting a flag checked by the worker after every chunk."""
    task_id = str(body.get("id") or "")
    with _downloads_lock:
        state = _downloads.get(task_id)
        if state is None:
            return {"ok": False, "error": "没有这个任务"}
        if state.get("status") in ("done", "failed", "cancelled"):
            return {"ok": False, "error": "这个任务已经结束了"}
        if state.get("_installing"):
            return {"ok": False, "error": "正在安装已校验的文件，无法取消"}
        state["cancel"] = True
        state["status"] = "cancelling"
        _persist_downloads_locked()
    return {"ok": True}


def _handle_download_reconnect(body: dict) -> dict:
    """Force all segments to close old connections and reroute immediately after the user switches Clash or network nodes."""
    task_id = str(body.get("id") or "")
    with _downloads_lock:
        state = _downloads.get(task_id)
        if state is None:
            return {"ok": False, "error": "没有这个任务"}
        if state.get("status") not in ("running", "starting", "cancelling"):
            return {"ok": False, "error": "这个任务已经结束了"}
        if state.get("cancel") or state.get("_installing"):
            return {"ok": False, "error": "正在取消或安装，不能换线"}
        state["route_generation"] = int(state.get("route_generation") or 0) + 1
        state["note"] = "已请求换线重连；下一段会使用新节点"
        _persist_downloads_locked()
    return {"ok": True}


def _handle_download_retry(body: dict) -> dict:
    """Reopens failed or cancelled tasks in place and rebuilds download URLs from version_id after restart."""
    task_id = str(body.get("id") or "")
    with _downloads_lock:
        state = _downloads.get(task_id)
        if state is None:
            return {"ok": False, "error": "没有这个任务，回搜索结果里重新下载"}
        info = _download_request(state)
        meta = _download_request_meta(state)
        if state.get("status") in ("running", "starting", "cancelling"):
            return {"ok": False, "error": "还在跑，先点「取消」"}
        version_id = state.get("version_id") or meta.get("versionId")
        target_dir = str(info.get("target_dir") or state.get("dir") or "").strip()
        if not target_dir:
            return {"ok": False, "error": "这个任务没有目标目录，请回搜索结果里重新下载"}
        try:
            url = _download_url(version_id, state.get("source_host") or meta.get("source_host"),
                                file_id=state.get("file_id") or meta.get("fileId") or None)
        except (TypeError, ValueError) as exc:
            return {"ok": False, "error": f"无法重建下载地址：{exc}"}
        previous_error = str(state.get("error") or "")
        retry_note = str(info.get("note") or "")
        if state.get("error_kind") == "checksum" or "SHA256 不一致" in previous_error:
            remembered = str(state.get("file") or "").strip()
            if remembered:
                _remove_download_partial(Path(remembered).with_suffix(
                    Path(remembered).suffix + ".part"))
            retry_note = "校验失败，已清理损坏断点；这次会从零重新下载"
        state.pop("_installing", None)
        state.update({"status": "starting", "percent": 0, "done": 0, "total": 0,
                      "speed_mb": 0, "error": "", "cover": "", "path": "",
                      "cancel": False, "note": retry_note, "error_kind": "",
                      "finished_at": 0, "_abort": ""})
        info["url"] = url
        state["request"] = info
        _persist_downloads_locked()
        args = (task_id, url, Path(target_dir),
                info.get("base_name") or state.get("name") or "model", meta)
    threading.Thread(target=_download_worker, args=args, daemon=True).start()
    return {"ok": True}


def _handle_download_dismiss(body: dict) -> dict:
    """Remove finished tasks from the list while cancelling running ones first instead of deleting their records."""
    task_id = str(body.get("id") or "")
    with _downloads_lock:
        state = _downloads.get(task_id)
        if state is None:
            return {"ok": True}                      # Treat an already-gone item as success.
        if state.get("status") in ("running", "starting", "cancelling"):
            return {"ok": False, "error": "还在跑，先点「取消」"}
        if state.get("status") != "done":
            tmp = _download_tmp_path(state)
            _remove_download_partial(tmp)
            if tmp is not None and any(path.exists() for path in (
                    tmp, tmp.with_name(tmp.name + ".merge"), tmp.with_name(tmp.name + ".segments"))):
                return {"ok": False, "error": "下载临时文件仍被占用，释放文件后再删除任务"}
        _downloads.pop(task_id, None)
        _persist_downloads_locked()
    return {"ok": True}


# Delete installed LoRA.

def _allowed_model_dirs() -> list[Path]:
    """Allow deletion only in whitelisted directories including configured LoRA directories plus A1111 LoRA and base model directories."""
    settings = load_settings()
    raw = list(settings.get("lora_dirs") or [])
    for key in ("webui_lora_dir", "webui_ckpt_dir"):
        if settings.get(key):
            raw.append(settings[key])
    if resources.comfy_compat.enabled():
        raw.extend([
            str(A1111_MODELS / "checkpoints"),
            str(A1111_MODELS / "diffusion_models"),
            str(A1111_MODELS / "loras"),
            str(A1111_MODELS / "controlnet"),
            str(A1111_MODELS / "vae"),
            str(A1111_MODELS / "upscale_models"),
        ])
    out: list[Path] = []
    for item in raw:
        try:
            path = Path(item).resolve()
        except OSError:
            continue
        if path not in out:
            out.append(path)
    return out


def _lora_files_for(base: str) -> tuple[list[Path], list[Path]]:
    """Find all files of a LoRA group including epoch snapshots, adjacent .civitai.info files and manual covers, returning deletable and skipped lists while never touching files outside the whitelisted directories."""
    allowed = _allowed_model_dirs()

    def inside(path: Path) -> bool:
        try:
            resolved = path.resolve()
        except OSError:
            return False
        return any(resolved.is_relative_to(root) for root in allowed)

    targets: list[Path] = []
    skipped: list[Path] = []
    for entry in resources.list_loras(only_base=base):
        if entry.get("base") != base:
            continue
        for variant in entry.get("variants") or []:
            path = Path(variant.get("path") or "")
            if not path.name:
                continue
            (targets if inside(path) else skipped).append(path)
            from file_delete import model_companions
            for sidecar in [*model_companions(path), resources.group_sidecar_path(path)]:
                if not sidecar.is_file():
                    continue
                (targets if inside(sidecar) else skipped).append(sidecar)
        break
    cover, cover_source = resources.cover_path(base)
    if cover is not None and cover_source == "user":
        targets.append(cover)                        # Clear the manual cover as well.
        original = resources.cover_original_file(base)
        if original is not None:
            targets.append(original)

    seen: set[str] = set()
    uniq: list[Path] = []
    for path in targets:
        key = str(path).lower()
        if key not in seen:
            seen.add(key)
            uniq.append(path)
    return uniq, skipped


def _model_in_active_jobs(name: str, active: dict) -> bool:
    text = str(name or "").strip()
    if not text:
        return False
    p = Path(text.replace("\\", "/"))
    candidates = {text.casefold(), p.name.casefold(), p.stem.casefold()}
    return bool(candidates & active["models"])


def _lora_in_active_jobs(base: str, paths: list[Path], active: dict) -> bool:
    candidates: set[str] = set()
    if str(base or "").strip():
        p = Path(str(base).replace("\\", "/"))
        candidates.update({str(base).strip().casefold(), p.name.casefold(), p.stem.casefold()})
    for path in paths:
        candidates.update({path.name.casefold(), path.stem.casefold()})
    return bool(candidates & active["loras"])


class _AssetDeletion:
    """Operates on local files first and attempts one release only when the file is busy and the queue is idle."""
    def __init__(self):
        self.attempted = False
        self.warning = ""

    def delete(self, path: Path) -> None:
        from file_delete import permanent_delete
        try:
            permanent_delete(path)
            return
        except PermissionError:
            if self.attempted or not resources.comfy_compat.enabled() or jobs.active_assets()["busy"]:
                raise
            self.attempted = True
            try:
                resources.comfy_compat.release(timeout=1.0)
            except Exception as exc:
                self.warning = f"后端释放失败：{exc}"
                raise PermissionError(f"{path}: {self.warning}") from exc
        # /free releases file mappings asynchronously with a short wait and does not send unload commands repeatedly.
        for delay in (0.05, 0.15, 0.3):
            time.sleep(delay)
            try:
                permanent_delete(path)
                return
            except PermissionError:
                continue
        permanent_delete(path)


def _delete_asset(check, operation):
    active = jobs.active_assets()
    if error := check(active):
        return {"ok": False, "error": error}
    try:
        # While generating, only unrelated files may be deleted and unload is never allowed; when idle, acquire the lock quickly and recheck the queue.
        if active["busy"]:
            return operation(None)
        with safety.gpu_slot(wait_for_slot=False):
            active = jobs.active_assets()
            if error := check(active):
                return {"ok": False, "error": error}
            return operation(None if active["busy"] else _AssetDeletion())
    except (OSError, ValueError, RuntimeError) as exc:
        return {"ok": False, "error": str(exc)}


def _handle_checkpoint_delete(body: dict) -> dict:
    name = str(body.get("name") or "")
    def check(active):
        if _model_in_active_jobs(name, active):
            return "该底模正在当前生成任务中使用，请等待任务结束后再删除"

    def remove(deletion):
        from file_delete import permanent_delete
        return {"ok": True, "resources": resources.remove_checkpoint(
            name, delete=deletion.delete if deletion else permanent_delete)}

    result = _delete_asset(check, remove)
    if not result["ok"]:
        return result
    updated = result["resources"]

    def refresh_backend():
        try:
            a1111.refresh_checkpoints(timeout=8.0)
        except Exception:  # noqa BLE001: the local index can still update when the backend is offline.
            pass

    threading.Thread(target=refresh_backend, daemon=True, name="checkpoint-refresh").start()
    return {
        "ok": True,
        "warning": "",
        "resources": updated if updated is not None else resources.snapshot(force=True),
    }


def _handle_lora_delete(body: dict) -> dict:
    """Delete an installed LoRA, defaulting to dry_run so the frontend lists files before confirmed deletion."""
    # base is the exact group identifier from the list and trailing spaces may be part of the filename; do not clean it before matching or lookup may fail or select another model without spaces.
    base = str(body.get("base") or "")
    if not base.strip():
        return {"ok": False, "error": "缺少 base"}
    targets, skipped = _lora_files_for(base)
    existing = []
    for path in targets:
        try:
            if path.exists():
                existing.append(path)
        except OSError:
            continue
    if not existing:
        updated = resources.invalidate(removed_lora=base)
        return {
            "ok": False,
            "already_deleted": True,
            "error": "没找到这个 LoRA 的文件（可能已经被删了）",
            "resources": updated if updated is not None else resources.snapshot(force=True),
        }

    files = [{"path": str(p), "size_mb": round(p.stat().st_size / 1024 ** 2, 1)}
             for p in existing]
    if body.get("dry_run"):
        return {"ok": True, "dry_run": True, "files": files, "count": len(files),
                "total_mb": round(sum(f["size_mb"] for f in files), 1),
                "skipped": [str(p) for p in skipped]}

    def check(active):
        if _lora_in_active_jobs(base, existing, active):
            return "该 LoRA 正在当前生成任务中使用，请等待任务结束后再删除"

    deleted, failed = [], []
    freed_bytes = 0
    def remove(deletion):
        nonlocal freed_bytes
        from file_delete import permanent_delete
        delete = deletion.delete if deletion else permanent_delete
        for path in existing:
            # If weight deletion fails, keep the remaining sidecars and cover to avoid breaking a model that still works.
            if failed:
                break
            try:
                size = path.stat().st_size
                delete(path)
                freed_bytes += size
                deleted.append(str(path))
            except OSError as exc:
                failed.append(f"{path}: {exc}")
        return {"ok": True, "warning": deletion.warning if deletion else ""}

    result = _delete_asset(check, remove)
    if not result["ok"]:
        return result
    if not failed:
        resources.save_trigger_override(base, None)
        updated = resources.invalidate(removed_lora=base)
        snap = updated if updated is not None else resources.snapshot(force=True)
    else:
        resources.invalidate()
        snap = resources.snapshot(force=True)
    return {"ok": True, "deleted": deleted, "failed": failed, "permanent": True,
            "count": len(deleted), "freed_bytes": freed_bytes,
            "warning": result["warning"],
            "resources": snap}


def _handle_lora_triggers(body: dict) -> dict:
    """Edit or restore a LoRA trigger words in the lora_triggers.json file under data by group name, supporting structured per-outfit editing and legacy raw or manual modes with full validation before disk writes and reset=true restoring auto-detection."""
    base = str(body.get("base") or "").strip()
    if not base:
        return {"ok": False, "error": "缺少 base"}
    if body.get("reset"):
        if body.get("reparse"):
            current = next((l for l in resources.list_loras() if l["base"] == base), None)
            if current is None:
                return {"ok": False, "error": "LoRA 已不在本地，请刷新资源"}
            try:
                for variant in current["variants"]:
                    resources.reparse_download_groups(Path(variant["path"]))
            except (OSError, ValueError) as exc:
                return {"ok": False, "error": f"重新分流失败：{exc}"}
        resources.save_trigger_override(base, None)
        resources.invalidate()
        return {"ok": True, "reset": True}
    mode = str(body.get("mode") or "").strip().lower()
    if mode == "structured":
        try:
            payload = resources.normalize_structured_override(
                body.get("base_triggers"), body.get("groups"))
            current = next((l for l in resources.list_loras() if l["base"] == base), None)
            if current is None:
                raise ValueError("LoRA 已不在本地，请刷新资源")
            # The manual editor allows adding a version from scratch and deleting any version, so the old rule requiring the group ID set to equal the snapshot is removed; saving still uses the current popup submission, normalize_structured_override validates empty groups, duplicate names, and duplicate IDs, failure leaves old files untouched, and an explicit empty trigger-word array is a valid override rather than a reset to automatic values.
            resources.save_trigger_override(base, payload)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        resources.invalidate()
        return {"ok": True, "mode": mode, "count": len(payload["groups"])}
    if mode == "manual" or (not mode and "groups" in body):
        try:
            payload = resources.normalize_manual_override(
                body.get("base_triggers"), body.get("groups"))
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        try:
            resources.save_trigger_override(base, payload)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        resources.invalidate()
        return {"ok": True, "mode": "manual",
                "base_triggers": payload["base"],
                "groups": [{"name": g["name"], "prompt": g["prompt"]}
                           for g in payload["groups"]],
                "count": len(payload["groups"])}
    if mode and mode != "raw":
        return {"ok": False, "error": "mode 只能是 structured / raw / manual"}
    raw = body.get("triggers")
    if isinstance(raw, str):
        # Split groups only on newlines or semicolons and keep commas inside groups, so fubuki_base, white blouse, and similar lines form one group rather than seven terms.
        parts = re.split(r"[\n;；]+", raw)
    elif isinstance(raw, list):
        if not all(isinstance(x, str) for x in raw):
            return {"ok": False, "error": "triggers 数组里必须都是字符串"}
        parts = list(raw)
    else:
        return {"ok": False, "error": "triggers 得是字符串或数组"}
    words: list[str] = []
    for item in parts:
        word = item.strip()
        if word and word not in words:
            words.append(word)
    words = words[:40]
    resources.save_trigger_override(base, {"mode": "raw", "triggers": words})
    resources.invalidate()
    return {"ok": True, "mode": "raw", "triggers": words, "count": len(words)}


def _handle_lora_favorite(body: dict) -> dict:
    """Favorite or unfavorite a LoRA by changing only the separate favorites file without modifying weights or trigger words."""
    name = str(body.get("name") or "")
    favorite = body.get("favorite")
    if not name:
        return {"ok": False, "error": "缺少 LoRA 名称"}
    if not isinstance(favorite, bool):
        return {"ok": False, "error": "favorite 必须是布尔值"}
    try:
        resources.set_lora_favorite(name, favorite)
    except (OSError, ValueError) as exc:
        return {"ok": False, "error": f"保存收藏状态失败：{exc}"}
    resources.invalidate()
    return {"ok": True, "favorite": favorite}


# LoRA covers.

def _handle_lora_cover(body: dict) -> dict:
    """Sets a LoRA cover from a gallery image_id or clears it, accepting only gallery image_ids and storing a resized copy so deleting the original later does not break the cover."""
    name = str(body.get("name") or "").strip()
    if not name:
        return {"ok": False, "error": "缺少 name"}
    if body.get("clear"):
        removed = resources.clear_cover(name)
        resources.invalidate()
        return {"ok": True, "cleared": removed}
    try:
        image_id = int(body.get("image_id"))
    except (TypeError, ValueError):
        return {"ok": False, "error": "缺少 image_id"}
    row = gallery.get_image(image_id)
    if not row:
        return {"ok": False, "error": f"图库里没有 id={image_id} 这张图"}
    source = Path(row["path"])
    if not source.exists():
        return {"ok": False, "error": "这张图的原文件已经不在了"}
    try:
        saved = resources.save_cover(name, source)
    except Exception as exc:                      # noqa BLE001: pass Pillow errors to the frontend unchanged.
        return {"ok": False, "error": f"封面生成失败：{exc}"}
    resources.invalidate()                        # Include the new cover on the next resource refresh.
    try:
        mtime = int(saved.stat().st_mtime_ns)
    except OSError:
        mtime = 0
    # Pass the new version to the frontend so cover URLs include it and browsers do not show stale images.
    return {"ok": True, "cover": True, "file": saved.name, "mtime": mtime}


def _attention_enabled(body: dict, settings: dict) -> bool:
    """Use the explicit request value when provided, otherwise follow settings which default to enabled."""
    value = (body or {}).get("attention_preserve")
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() not in ("0", "false", "off", "no", "")
    return bool((settings or {}).get("attention_preserve", True))


def _attention_for_request(prompt: str, body: dict, settings: dict,
                           loras: list[dict]) -> dict:
    """Return the full analysis while callers pass only effective to tasks and write summary to the audit log."""
    return prompt_attention.analyze_prompt(
        prompt, enabled=_attention_enabled(body, settings), loras=loras)


def _batch_ids(body: dict, limit: int = 10000) -> list[int]:
    raw = body.get("ids") or []
    ids: list[int] = []
    seen: set[int] = set()
    for item in raw if isinstance(raw, list) else []:
        try:
            value = int(item)
        except (TypeError, ValueError):
            continue
        if value > 0 and value not in seen:
            ids.append(value)
            seen.add(value)
    if len(ids) > limit:
        raise ValueError(f"每次最多处理 {limit} 张图片，请分批重试")
    return ids


def _load_custom_library() -> list[dict]:
    """Store custom prompts in data/custom_library.json with the structure items containing id, name and text."""
    if not CUSTOM_LIBRARY_PATH.exists():
        return []
    try:
        data = json.loads(CUSTOM_LIBRARY_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    items = data.get("items") if isinstance(data, dict) else None
    return [x for x in items if isinstance(x, dict) and x.get("text")] if isinstance(items, list) else []


def _save_custom_library(items: list[dict]) -> None:
    ensure_dirs()
    CUSTOM_LIBRARY_PATH.write_text(
        json.dumps({"items": items}, ensure_ascii=False, indent=1), encoding="utf-8")


def _custom_library_tags(text: str) -> list[str]:
    """Splits custom combinations by English commas, dropping empties and duplicates while keeping the first spelling."""
    tags: list[str] = []
    seen: set[str] = set()
    for raw in str(text or "").split(","):
        tag = raw.strip()
        key = tag.lower()
        if tag and key not in seen:
            seen.add(key)
            tags.append(tag)
    return tags


def _handle_custom_library(body: dict) -> dict:
    """Add or delete custom prompts where name is only a note and text is what gets inserted into prompts."""
    action = str(body.get("action") or "")
    items = _load_custom_library()
    if action == "add":
        tags = _custom_library_tags(str(body.get("text") or "")[:2000])
        if not tags:
            return {"ok": False, "error": "提示词不能空"}
        text = ", ".join(tags)
        name = (body.get("name") or "").strip()[:60] or text[:24]
        # Overwrite entries with the same name directly to avoid accumulating duplicates.
        items = [x for x in items if x.get("name") != name]
        items.insert(0, {"id": uuid.uuid4().hex[:8], "name": name, "text": text,
                         "created": datetime.now().isoformat(timespec="seconds")})
    elif action == "delete":
        target = str(body.get("id") or "")
        items = [x for x in items if x.get("id") != target]
    elif action == "update":
        target = str(body.get("id") or "")
        for item in items:
            if item.get("id") == target:
                if body.get("text"):
                    tags = _custom_library_tags(str(body["text"])[:2000])
                    if not tags:
                        return {"ok": False, "error": "提示词不能空"}
                    item["text"] = ", ".join(tags)
                if body.get("name"):
                    item["name"] = str(body["name"]).strip()[:60]
                break
    else:
        return {"ok": False, "error": f"不认识的操作：{action}"}
    _save_custom_library(items)
    return {"ok": True, "items": items}


def _handle_batch(body: dict) -> dict:
    """Perform gallery batch operations for favoriting, unfavoriting, and permanent deletion."""
    ids = _batch_ids(body)
    if not ids:
        return {"ok": False, "error": "没有选中任何图片"}
    action = str(body.get("action") or "")
    if action in ("favorite", "unfavorite"):
        for image_id in ids:
            gallery.set_favorite(image_id, action == "favorite")
        return {"ok": True, "done": len(ids), "action": action}
    if action == "delete":
        if body.get("async"):
            return _gallery_deletions.submit(ids, body.get("request_id"))
        result = gallery.delete_images(ids)
        return {"ok": True, **result, "gallery": gallery.stats()}
    return {"ok": False, "error": f"不认识的操作：{action}"}





def _request_negative(body, settings, model):
    value = str(body.get("negative") or "").strip()
    if not value and "negative" not in body:
        presets = settings.get("model_negative_prompts")
        if isinstance(presets, dict):
            value = str(presets.get(model) or "").strip()
    return upgrade_negative(value, model)


def _request_loras(body: dict) -> list[dict]:
    """Keep each explicit entry from the generation request individually so default settings on the other side cannot absorb it."""
    enabled = body.get("experimental_lora_stack")
    if enabled is not None and not isinstance(enabled, bool):
        raise ValueError("LoRA 叠加开关必须为布尔值")
    entries = _clean_loras(body.get("loras"), allow_duplicates=True)
    names = [entry["name"].casefold() for entry in entries]
    if enabled is False and len(names) != len(set(names)):
        raise ValueError("请求含多份同名 LoRA，但本页叠加开关已关闭，请刷新页面后重试")
    # Older Android shells lack the request toggle field, but actively submitting multiple items is this run explicit choice, so keep compatibility.
    return entries


def _clean_loras(raw, allow_duplicates: bool = False) -> list[dict]:
    """Normalizes request LoRA lists by wrapping a single object and dropping malformed entries while preserving group for multi-outfit selections that can be saved and restored."""
    items = raw or []
    if isinstance(items, dict):
        items = [items]
    cleaned: list[dict] = []
    seen: dict[str, int] = {}
    for item in items:
        if not isinstance(item, dict) or not item.get("name"):
            continue
        # Consistent with the resource list and delete entry, spaces in a name are part of file identity and are not merged fuzzily.
        name = str(item["name"])
        if not name.strip():
            continue
        entry = {"name": name, "weight": float(item.get("weight", 1.0))}
        # The independent value is an absolute weight and must not be dropped during request normalization before falling back to the old total weight.
        for field in ("unet_weight", "te_weight"):
            if item.get(field) is not None:
                entry[field] = float(item[field])
        group = str(item.get("group") or "").strip()
        if group:
            entry["group"] = group
        # If the same LoRA appears multiple times in one request, the later occurrence wins, preventing duplicate <lora:X> appends.
        key = name.casefold()
        if key in seen and not allow_duplicates:
            cleaned[seen[key]] = entry
        else:
            seen[key] = len(cleaned)
            cleaned.append(entry)
    return cleaned


# Reference images for ControlNet.

UPLOAD_MAX_BYTES = 12 * 1024 * 1024
UPLOAD_SUFFIX = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                 ".webp": "image/webp", ".bmp": "image/bmp", ".gif": "image/gif"}
# The image itself determines the saved extension, as in _handle_upload, because the phone may send an empty MIME type.
PIL_SUFFIX = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp", "BMP": ".bmp", "GIF": ".gif"}


def _suffix_from_mime(head: str) -> str:
    """Fall back to guessing an extension from the browser MIME type when PIL cannot recognize the format."""
    for ext, mime in UPLOAD_SUFFIX.items():
        if mime in head:
            return ext
    return ".png"


def _handle_upload(body: dict) -> dict:
    """Save a reference image from browser file picker or phone album into the data uploads folder, accepting only data URLs up to 12 MB so queued or retried tasks can reference a stable name."""
    blob, width, height, suffix, error = _decode_image_data_url(str(body.get("data") or ""))
    if error:
        return {"ok": False, "error": error}
    # Reference images and masks share this endpoint with different prefixes so the uploads directory remains understandable.
    prefix = str(body.get("prefix") or "ref")
    if prefix not in ("ref", "mask"):
        prefix = "ref"
    name = f"{prefix}-{secrets.token_hex(6)}{suffix}"
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    (UPLOADS_DIR / name).write_bytes(blob)
    return {"ok": True, "id": name, "url": f"/uploads/{name}",
            "width": width, "height": height}


def _decode_image_data_url(raw: str) -> tuple:
    """Decode an image data URL into blob, width, height, suffix and error message as the single validity standard shared by upload and pose reading."""
    # Only require that the value is a data URL because mobile MIME may be application/octet-stream and the PIL check below decides whether it is an image, so usable images are not rejected at the door.
    if not raw.startswith("data:"):
        return None, 0, 0, "", "只接受图片"
    head, _, payload = raw.partition(",")
    if not payload:
        return None, 0, 0, "", "图片数据是空的"
    try:
        blob = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError):
        return None, 0, 0, "", "图片数据解不开（base64 坏了）"
    if len(blob) > UPLOAD_MAX_BYTES:
        return None, 0, 0, "", f"图太大了（上限 {UPLOAD_MAX_BYTES // 1024 // 1024} MB）"
    try:
        from PIL import Image
        with Image.open(io.BytesIO(blob)) as img:
            width, height = img.size
            fmt = (img.format or "").upper()
    except Exception:                              # noqa BLE001: any image read failure counts as a wrong format.
        return None, 0, 0, "", "这张图读不出来（HEIC / RAW 先转成 JPG 或 PNG）"
    # The extension follows the image actual format because mobile-selected images sometimes lack MIME and saving by MIME would mislabel them.
    suffix = PIL_SUFFIX.get(fmt) or _suffix_from_mime(head)
    return blob, width, height, suffix, ""


# Opening the data directory allows only these fixed directories and never accepts arbitrary frontend paths.
OPEN_FOLDER_TARGETS = {
    "images": ("图片（按月分目录）", IMAGES_DIR),
    "thumbs": ("缩略图缓存", THUMBS_DIR),
    "uploads": ("参考图 / 读姿势的原图", UPLOADS_DIR),
    "poses": ("姿势库", POSES_DIR),
    "exports": ("批量导出", EXPORT_DIR),
    "data": ("客户端数据根目录", DATA_DIR),
    "out": ("历史出图池", OUT_DIR),
}


def _handle_open_folder(body: dict) -> dict:
    """Opens a data directory on the desktop only, with mobile callers responsible for blocking it."""
    which = str(body.get("which") or "images").strip().lower()
    entry = OPEN_FOLDER_TARGETS.get(which)
    if entry is None:
        return {"ok": False, "error": "不能打开这个目录"}
    label, target = entry
    if not target.exists():
        return {"ok": False, "error": f"{label}还没有生成：{target}", "path": str(target)}
    try:
        # This is the only way to open a directory in explorer; Popen returns immediately and does not block the request.
        subprocess.Popen(["explorer", str(target)])
    except OSError as exc:
        return {"ok": False, "error": f"打不开资源管理器：{exc}", "path": str(target)}
    return {"ok": True, "path": str(target)}


# Poses (OpenPose skeletons).

POSE_MAX_PEOPLE = 8
POSE_POINTS = 18
POSE_ID_RE = re.compile(r"^[0-9a-f]{12}$")


def _pose_clean(payload: dict) -> tuple:
    """Validate pose data returning record and error description, with an empty error string meaning valid."""
    name = str(payload.get("name") or "").strip()
    if not name:
        return None, "给姿势起个名字"
    if len(name) > 40:
        return None, "名字太长了（40 个字以内）"
    try:
        width = int(payload.get("width") or 0)
        height = int(payload.get("height") or 0)
    except (TypeError, ValueError):
        return None, "画布尺寸不对"
    if not (64 <= width <= 4096 and 64 <= height <= 4096):
        return None, "画布尺寸超出范围（64〜4096）"
    raw_people = payload.get("people")
    if not isinstance(raw_people, list) or not raw_people:
        return None, "画布上还没有人"
    if len(raw_people) > POSE_MAX_PEOPLE:
        return None, f"最多 {POSE_MAX_PEOPLE} 个人"
    people = []
    for person in raw_people:
        if not isinstance(person, list) or len(person) != POSE_POINTS:
            return None, f"骨架点数不对（要 {POSE_POINTS} 个）"
        points = []
        for point in person:
            if not isinstance(point, (list, tuple)) or len(point) != 2:
                return None, "骨架坐标格式不对"
            try:
                x = float(point[0])
                y = float(point[1])
            except (TypeError, ValueError):
                return None, "骨架坐标不是数字"
            if not (math.isfinite(x) and math.isfinite(y)):
                return None, "骨架坐标不是有限数"
            points.append([round(min(max(x, 0.0), float(width)), 1),
                           round(min(max(y, 0.0), float(height)), 1)])
        people.append(points)
    return {"name": name, "width": width, "height": height, "people": people}, ""


def _handle_pose_list() -> dict:
    """List all saved poses and include people in the payload since skeletons are small, avoiding another request on load."""
    POSES_DIR.mkdir(parents=True, exist_ok=True)
    poses = []
    for path in POSES_DIR.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        poses.append({
            "id": path.stem,
            "name": str(data.get("name") or path.stem),
            "updated": float(data.get("updated") or 0),
            "width": int(data.get("width") or 0),
            "height": int(data.get("height") or 0),
            "people": data.get("people") or [],
        })
    poses.sort(key=lambda item: (-item["updated"], item["name"]))
    return {"ok": True, "poses": poses}


def _handle_pose_save(body: dict) -> dict:
    record, error = _pose_clean(body)
    if error:
        return {"ok": False, "error": error}
    raw_id = str(body.get("id") or "").strip()
    if raw_id and not POSE_ID_RE.match(raw_id):
        return {"ok": False, "error": "姿势编号不对"}
    pose_id = raw_id or secrets.token_hex(6)
    record["id"] = pose_id
    record["updated"] = time.time()
    POSES_DIR.mkdir(parents=True, exist_ok=True)
    try:
        (POSES_DIR / f"{pose_id}.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError as exc:
        return {"ok": False, "error": f"姿势文件写不进去：{exc}"}
    # Return the whole record to the frontend so it inserts directly into the local list without another /api/poses call, because on 2026-10-01 that list request failed under memory pressure and the UI showed success while the list stayed unchanged.
    return {"ok": True, "id": pose_id, "pose": record}


def _handle_pose_delete(body: dict) -> dict:
    pose_id = str(body.get("id") or "").strip()
    if not POSE_ID_RE.match(pose_id):
        return {"ok": False, "error": "姿势编号不对"}
    target = POSES_DIR / f"{pose_id}.json"
    if target.is_file():
        target.unlink()
    return {"ok": True}


# Read poses with DWPose first as the most accurate option, then CMU with hands and face, then body-only.
POSE_DETECT_MODULES = ("dw_openpose_full", "openpose_full", "openpose")
# The two CMU preprocessors download models first; when they cannot run on this machine, record the error and stop retrying or every pose read stalls for one to two minutes.
_POSE_MODULE_BROKEN: set[str] = set()

# Use the same 18-point template and reference pairs as frontend pose.js, filling missing points by relative positions.
POSE_TEMPLATE = [[241, 77], [241, 120], [191, 118], [177, 183], [163, 252], [298, 118],
                 [317, 182], [332, 245], [225, 241], [213, 359], [215, 454], [270, 240],
                 [282, 360], [286, 456], [232, 59], [253, 60], [225, 70], [260, 72]]
POSE_REF_PAIRS = ((1, 8), (1, 11), (1, 2), (1, 5), (8, 9), (9, 10), (11, 12), (12, 13),
                  (2, 3), (3, 4), (5, 6), (6, 7))
POSE_TEMPLATE_HEIGHT = max(point[1] for point in POSE_TEMPLATE) - min(point[1] for point in POSE_TEMPLATE)


def _fill_pose_points(points: list, width: int, height: int) -> list:
    """Fill in missing joints among the 18 detected points using template relative positions, scale and rotation because DWPose and OpenPose report zeroed occluded joints that would otherwise leave limbs missing in the editor."""
    out = [list(point) if point else None for point in points]
    present = [index for index, point in enumerate(out) if point]
    if not present:
        return []
    reference = next(((a, b) for a, b in POSE_REF_PAIRS if out[a] and out[b]), None)
    if reference is None:
        # With fewer than two paired points, estimate scale from the known-point bounding box, anchor at the centroid, and use zero rotation.
        xs = [out[index][0] for index in present]
        ys = [out[index][1] for index in present]
        scale = min(max(max(xs) - min(xs), 1.0) / 169.0,
                    max(max(ys) - min(ys), 1.0) / POSE_TEMPLATE_HEIGHT)
        anchor_index = 1 if out[1] else present[0]
        anchor = out[anchor_index]
        angle = 0.0
    else:
        a, b = reference
        template_dx = POSE_TEMPLATE[b][0] - POSE_TEMPLATE[a][0]
        template_dy = POSE_TEMPLATE[b][1] - POSE_TEMPLATE[a][1]
        detect_dx = out[b][0] - out[a][0]
        detect_dy = out[b][1] - out[a][1]
        template_length = math.hypot(template_dx, template_dy) or 1.0
        scale = math.hypot(detect_dx, detect_dy) / template_length or 1.0
        angle = math.atan2(detect_dy, detect_dx) - math.atan2(template_dy, template_dx)
        anchor_index = a
        anchor = out[a]
    cos_angle = math.cos(angle)
    sin_angle = math.sin(angle)
    anchor_template = POSE_TEMPLATE[anchor_index]
    for index, point in enumerate(out):
        if point is not None:
            continue
        offset_x = (POSE_TEMPLATE[index][0] - anchor_template[0]) * scale
        offset_y = (POSE_TEMPLATE[index][1] - anchor_template[1]) * scale
        out[index] = [
            anchor[0] + offset_x * cos_angle - offset_y * sin_angle,
            anchor[1] + offset_x * sin_angle + offset_y * cos_angle,
        ]
    return [[round(min(max(point[0], 0.0), float(width)), 1),
             round(min(max(point[1], 0.0), float(height)), 1)] for point in out]


def _handle_pose_detect(body: dict) -> dict:
    """Uploads an image, has A1111 ControlNet detect the pose, and returns an editable 18-point skeleton."""
    raw = str(body.get("data") or "")
    blob, image_width, image_height, suffix, error = _decode_image_data_url(raw)
    if error:
        return {"ok": False, "error": error}
    info = a1111.controlnet_info()
    if not info.get("available"):
        return {"ok": False, "error": info.get("error") or "ControlNet 不可用，先启动后端"}
    modules = {str(item).lower() for item in (info.get("modules") or [])}
    available = [name for name in POSE_DETECT_MODULES if name in modules]
    if not available:
        return {"ok": False, "error": "这台机器的 ControlNet 里没有 openpose 预处理器"}
    mime = UPLOAD_SUFFIX.get(suffix.lower(), "image/png")
    data_url = f"data:{mime};base64,{base64.b64encode(blob).decode('ascii')}"
    # Fallback order: use DWPose first, lower the threshold to 0.25 if no one is detected, then try CMU models, which download online, get blacklisted after one failure, and use short timeouts.
    attempts = [(available[0], -1.0, 180.0),
                (available[0], 0.25, 180.0)]
    attempts += [(name, -1.0, 20.0) for name in available[1:]
                 if name not in _POSE_MODULE_BROKEN]
    people: list = []
    module = ""
    width = height = 1
    last_error = ""
    for name, threshold, timeout in attempts:
        try:
            result = a1111.controlnet_detect(image=data_url, module=name,
                                             processor_res=1024, threshold_a=threshold,
                                             timeout=timeout)
        except a1111.ApiError as exc:
            if name != available[0]:
                _POSE_MODULE_BROKEN.add(name)
            last_error = f"{name}：{exc}"
            continue
        poses = result.get("poses") or []
        pose = poses[0] if poses and isinstance(poses[0], dict) else {}
        width = int(pose.get("canvas_width") or image_width or 1)
        height = int(pose.get("canvas_height") or image_height or 1)
        found = []
        for person in (pose.get("people") or [])[:POSE_MAX_PEOPLE]:
            flat = (person or {}).get("pose_keypoints_2d") or []
            points = []
            for index in range(POSE_POINTS):
                chunk = flat[index * 3:index * 3 + 3]
                if (len(chunk) == 3 and float(chunk[2]) > 0.05
                        and not (float(chunk[0]) == 0.0 and float(chunk[1]) == 0.0)):
                    points.append((float(chunk[0]), float(chunk[1])))
                else:
                    points.append(None)
            if sum(1 for point in points if point) < 4:
                continue
            found.append(_fill_pose_points(points, width, height))
        if found:
            people, module = found, name
            break
    if not people:
        return {
            "ok": False,
            "error": "没读出姿势：图里没有能认出来的人体。"
                     "只拍脸/只拍手/半身特写、人物太小、多人叠在一起都读不出来，"
                     "换一张「全身、单人、清晰」的图最稳；实在没有就用左侧手动摆。",
            "detail": last_error,
        }
    # Store the original image as well because the frontend uses it as a tracing background and keeps an id for later reuse.
    name = f"ref-{secrets.token_hex(6)}{suffix}"
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    (UPLOADS_DIR / name).write_bytes(blob)
    return {"ok": True, "width": width, "height": height, "people": people,
            "module": module, "image_id": name, "image_url": f"/uploads/{name}"}


def _controlnet_slot(cn: dict, info: dict, *, embed_image: bool = True) -> tuple:
    """Resolve a ControlNet slot into unit keyword arguments and a gallery label, auto-picking the preprocessor by type and the first local model when unspecified, queuing only image_id when embed_image is False while still checking file existence."""
    name = str(cn.get("image_id") or "").strip()
    if not name or ".." in name or "/" in name or "\\" in name:
        return None, ""
    path = UPLOADS_DIR / name
    if not path.is_file():
        raise ValueError(f"ControlNet 参考图已不存在，请重新上传：{name}")
    mime = UPLOAD_SUFFIX.get(path.suffix.lower(), "image/png")
    data_url = (f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"
                if embed_image else "")

    kinds = {item["key"]: item for item in (info.get("types") or [])}
    kind = kinds.get(str(cn.get("type") or ""), {})
    module = str(cn.get("module") or kind.get("module") or "")
    if kind.get("available") is False and module.casefold() != "none":
        raise ValueError("需要安装对应的 ControlNet 模型和预处理权重")
    model = resources.select_controlnet_model(cn, info)
    weight = safety.number(cn.get("weight") if cn.get("weight") not in (None, "") else 0.8,
                           "ControlNet 权重", 0, 2)
    image_field = {"image": data_url} if embed_image else {"image_id": name}
    params = {
        **image_field,
        "module": module,
        "model": model,
        "weight": weight,
        "guidance_start": safety.number(cn.get("guidance_start", 0.0), "ControlNet 起点", 0, 1),
        "guidance_end": safety.number(cn.get("guidance_end", 1.0), "ControlNet 终点", 0, 1),
        "resize_mode": str(cn.get("resize_mode") or "Crop and Resize"),
        "pixel_perfect": bool(cn.get("pixel_perfect", True)),
        "control_mode": str(cn.get("control_mode") or "Balanced"),
        # union_control_type is recognized only by union-family models; do not pass it to dedicated models like openpose or lineart.
        "union_control_type": (str(kind.get("union_control_type") or "")
                               if "union" in model.lower() else ""),
        "processor_res": safety.number(cn.get("processor_res") or -1,
                                       "ControlNet 预处理尺寸", -1, 1536, integer=True),
        # Do not let the extension return detected skeleton or line-art images too; that 2 KB image would enter the gallery with results as a stray junk image (learned the hard way).
        "save_detected_map": bool(cn.get("save_detected_map", False)),
    }
    if params["guidance_start"] > params["guidance_end"]:
        raise ValueError("ControlNet 开始介入不能晚于结束介入")
    label = (f"{kind.get('label') or cn.get('type') or module} 权重{weight:g} "
             f"{params['guidance_start']:.0%}～{params['guidance_end']:.0%}")
    return params, label


def _controlnet_units(body: dict, *, embed_image: bool = True, model: str = "") -> tuple:
    """Parse the posted group of ControlNet slots into units and gallery labels, limiting each block to 3 units, returning empty results without slots, and avoiding base64 retention in queued tasks when embed_image=False."""
    raw = body.get("controlnets")
    if raw is None:
        raw = [body.get("controlnet") or {}]
    if not isinstance(raw, list):
        raw = [raw]
    slots = [item for item in raw
             if isinstance(item, dict) and item.get("enabled", True)
             and item.get("image_id")
             and (not comfy_compat.enabled() or comfy_compat.active_control_unit(item))]
    if not slots:
        return [], ""

    family = resources.checkpoint_capabilities(model or body.get("model"))["workflow"] if comfy_compat.enabled() else "sdxl"
    if family == "anima" and len(slots) > 1:
        raise ValueError("Anima 每次支持一个 ControlNet 控制")
    info = a1111.controlnet_info(family="anima") if family == "anima" else a1111.controlnet_info()
    if not info.get("available"):
        raise ValueError("已选择参考图，但 ControlNet 当前不可用")
    units, labels = [], []
    for item in slots[:a1111.MAX_CONTROLNET_UNITS]:
        unit, label = _controlnet_slot(item, info, embed_image=embed_image)
        if unit:
            units.append(unit)
            labels.append(label)
    return units, " + ".join(labels)


def _controlnet_block(body: dict) -> tuple:
    """Support legacy calls by assembling slots directly into alwayson blocks."""
    units, label = _controlnet_units(body, embed_image=True)
    block = a1111.build_controlnets(units) if units else {}
    return (block, label) if block else ({}, "")


def _generation_input(kind: str):
    """Rejects invalid parameters before implicit int/min/max truncation and gives callers a clear reason."""
    def decorate(handler):
        def wrapped(body: dict) -> dict:
            try:
                if not isinstance(body, dict):
                    raise ValueError("生成参数必须是对象")
                checked = {key: value for key, value in body.items()
                           if value not in (None, "")}
                if kind == "txt2img":
                    checked.setdefault("width", 832)
                    checked.setdefault("height", 1216)
                checked = safety.validate_params(kind, checked)
                if kind == "upscale" and "resize" not in body:
                    checked.pop("resize", None)  # Preserve the user-configured default multiplier.
                # Optional extension values must not pass NaN or Infinity into the backend.
                soft = checked.get("soft_inpainting")
                if isinstance(soft, dict):
                    for key, value in soft.items():
                        safety.number(value, f"Soft Inpainting {key}", 0, 100)
                return handler(checked)
            except (ValueError, TypeError, OverflowError) as exc:
                return {"ok": False, "error": str(exc)}
        return wrapped
    return decorate


def _adetailer_for_body(body: dict, defaults: dict) -> tuple[dict, str]:
    """Build ADetailer from current selections without carrying over the previous request, treating hands as an independent unit with unlimited boxes, separate prompts, larger padding, and mask merging by default or per-hand repair."""
    face = bool(body.get("face_fix"))
    hand = bool(body.get("hand_fix"))
    if face and defaults.get("face_available") is False:
        raise ValueError("需要安装面部检测模型")
    if hand and defaults.get("hand_available") is False:
        raise ValueError("需要安装手部检测模型")
    if not (face or hand) or not defaults.get("adetailer_available"):
        return {}, ""
    mode = str(body.get("hand_mode") or "both").lower()
    if mode not in ("both", "each"):
        mode = "both"
    alwayson = a1111.build_alwayson(
        adetailer_key=defaults.get("adetailer_key") or "ADetailer",
        face_model=defaults.get("face_model") if face else None,
        hand_model=defaults.get("hand_model") if hand else None,
        ad_prompt=str(body.get("ad_prompt") or "")[:2000],
        ad_negative_prompt=str(body.get("ad_negative_prompt") or "")[:2000],
        hand_prompt=str(body.get("hand_prompt") or "")[:2000],
        hand_negative_prompt=str(body.get("hand_negative_prompt") or "")[:2000],
        hand_mode=mode,
        hand_confidence=0.30,
        hand_padding=64,
        hand_denoise=0.40,
    )
    labels = []
    if face:
        labels.append(str(defaults.get("face_model") or "face"))
    if hand:
        labels.append(str(defaults.get("hand_model") or "hand")
                      + ("(双手一起)" if mode == "both" else "(逐手)"))
    return alwayson, "+".join(labels)


def _generation_settings_snapshot(body: dict, params: dict, *,
                                  reference_image: dict | None = None) -> dict:
    """Freeze generation settings needed for reusing image parameters without large images or mask binaries."""
    editor = params.get("prompt_editor")
    editor = editor if isinstance(editor, dict) else {}
    settings = {
        "width": params.get("width"),
        "height": params.get("height"),
        "steps": params.get("steps"),
        "cfg": params.get("cfg"),
        "sampler": params.get("sampler"),
        "scheduler": params.get("scheduler"),
        "batch_count": max(1, int(params.get("batch_count") or 1)),
        "direct_finish": editor.get("direct_finish") or "off",
        "face_fix": bool(body.get("face_fix")),
        "hand_fix": bool(body.get("hand_fix")),
        "hand_mode": str(body.get("hand_mode") or "both").lower(),
        "ad_prompt": str(body.get("ad_prompt") or "")[:2000],
        "ad_negative_prompt": str(body.get("ad_negative_prompt") or "")[:2000],
        "hand_prompt": str(body.get("hand_prompt") or "")[:2000],
        "hand_negative_prompt": str(body.get("hand_negative_prompt") or "")[:2000],
    }
    if settings["hand_mode"] not in ("both", "each"):
        settings["hand_mode"] = "both"
    if reference_image:
        settings["reference_image"] = dict(reference_image)
    if params.get("hires"):
        settings["hires"] = dict(params["hires"])
    return settings


@_generation_input("txt2img")
def _handle_generate(body: dict) -> dict:
    settings = load_settings()
    if not engine.webui_alive():
        return {"ok": False, "error": "后端没在运行，先点「启动后端」"}
    prompt = (body.get("prompt") or "").strip()
    if not prompt:
        return {"ok": False, "error": "提示词是空的"}
    reference = body.get("reference_image")
    source = {}
    if reference is not None:
        if not isinstance(reference, dict):
            raise ValueError("参考图参数必须是对象")
        source_id, upload_id = reference.get("source_id"), reference.get("upload_id")
        if (source_id is None) == (upload_id is None):
            raise ValueError("请选择一张参考图")
        if source_id is not None:
            source["source_id"] = safety.number(source_id, "图库图片 ID", 1, 2**53 - 1, integer=True)
        elif isinstance(upload_id, str) and upload_id and not any(part in upload_id for part in ("..", "/", "\\")):
            source["upload_id"] = upload_id
        else:
            raise ValueError("参考图文件名无效")
        strength = safety.number(reference.get("strength", 0.45), "参考图强度", 0.15, 0.9)
        source["denoise"] = round(1 - strength, 4)
    # Validate defaults against what this machine actually has, since default_model, upscaler, and ADetailer model names may come from another machine and fail or waste a run.
    defaults = resources.effective_defaults(settings)
    model = body.get("model") or defaults.get("default_model")
    if not model:
        raise ValueError("请先安装可用的出图底模")
    resources.validate_selection(body, model=model)

    negative_original = _request_negative(body, settings, model)
    effective_prompt, negative, finish = generation_request.direct_finish(
        body.get("direct_finish"), prompt, negative_original)
    editor = body.get("prompt_editor")
    editor = {**(editor if isinstance(editor, dict) else {}),
              "direct_finish": finish, "direct_negative_original": negative_original}
    loras = _request_loras(body)
    attention = _attention_for_request(effective_prompt, body, settings, loras)
    alwayson, adetailer_label = _adetailer_for_body(body, defaults)

    # ControlNet reference images store only lightweight units and jobs read and encode them before running, avoiding multiple data URLs kept in queued tasks, while small ADetailer alwayson params are stored as usual.
    controlnet_units, controlnet_label = _controlnet_units(body, embed_image=False, model=model)

    params = {
        "client_request_id": str(body.get("client_request_id") or "").strip()[:64],
        "prompt": attention["effective"],
        "prompt_original": prompt,
        "prompt_editor": editor,
        "attention": prompt_attention.summary(attention),
        "negative": negative,
        "model": model,
        "loras": loras,
        "width": int(body.get("width") or 832),
        "height": int(body.get("height") or 1216),
        "steps": int(body.get("steps") or settings.get("default_steps", 28)),
        "cfg": float(body.get("cfg") if body.get("cfg") not in (None, "") else settings.get("default_cfg", 5.5)),
        "sampler": body.get("sampler") or defaults.get("default_sampler") or "Euler a",
        "scheduler": body.get("scheduler") or defaults.get("default_scheduler") or "Automatic",
        "seed": int(body.get("seed") if body.get("seed") not in (None, "") else -1),
        "batch_count": max(1, min(8, int(body.get("batch_count") or 1))),
        "hires": body.get("hires"),
        "alwayson": alwayson,
        "controlnets": controlnet_units,
        "adetailer": adetailer_label,
        "controlnet": controlnet_label,
        "moss_auto_expand": bool(body.get("moss_auto_expand", True)),
    }
    replay_reference = None
    if source:
        replay_reference = {
            **({"source_id": source["source_id"]} if "source_id" in source else
               {"upload_id": source["upload_id"]}),
            "strength": round(1 - float(source["denoise"]), 4),
        }
    if source:
        params.pop("hires", None)
    params["generation_settings"] = _generation_settings_snapshot(
        body, params, reference_image=replay_reference)
    if source:
        params.update(source)
        job = jobs.submit("img2img", params, title=prompt[:40], mode="img2img")
    else:
        job = jobs.submit("txt2img", params, title=prompt[:40], mode="txt2img")
    return {"ok": True, "job": job}


@_generation_input("img2img")
def _handle_img2img(body: dict) -> dict:
    """Run img2img by redrawing from a gallery image or freshly uploaded image, requiring a base image and denoise while reusing the txt2img settings for model, LoRA, ControlNet and ADetailer, with lower denoise retaining composition and 0.45 to 0.55 for outfit changes and 0.55 to 0.65 for character changes."""
    settings = load_settings()
    if not engine.webui_alive():
        return {"ok": False, "error": "后端没在运行，先点「启动后端」"}
    source_id = body.get("source_id")
    upload_id = str(body.get("upload_id") or "").strip()
    if source_id in (None, "") and not upload_id:
        return {"ok": False, "error": "先选一张底图"}
    prompt = (body.get("prompt") or "").strip()
    if not prompt:
        return {"ok": False, "error": "提示词是空的（图生图也要写「想画成什么」）"}
    defaults = resources.effective_defaults(settings)
    resources.validate_selection(body, model=body.get("model") or defaults.get("default_model"))
    negative = _request_negative(body, settings, body.get("model") or defaults.get("default_model"))
    loras = _request_loras(body)
    attention = _attention_for_request(prompt, body, settings, loras)
    try:
        denoise = float(body.get("denoise") or 0.55)
    except (TypeError, ValueError):
        denoise = 0.55
    denoise = min(max(denoise, 0.05), 0.95)

    alwayson, adetailer_label = _adetailer_for_body(body, defaults)
    # Adding another ControlNet layer over the base image, such as inpainting plus a skeleton for double safety, is optional.
    controlnet_units, controlnet_label = _controlnet_units(
        body, embed_image=False, model=body.get("model") or defaults.get("default_model"))

    params = {
        "client_request_id": str(body.get("client_request_id") or "").strip()[:64],
        "source_id": int(source_id) if source_id not in (None, "") else None,
        "upload_id": upload_id,
        "prompt": attention["effective"],
        "prompt_original": prompt,
        "prompt_editor": body.get("prompt_editor") if isinstance(body.get("prompt_editor"), dict) else {},
        "attention": prompt_attention.summary(attention),
        "negative": negative,
        "model": body.get("model") or defaults.get("default_model"),
        "loras": loras,
        "denoise": denoise,
        "steps": int(body.get("steps") or settings.get("default_steps", 28)),
        "cfg": float(body.get("cfg") if body.get("cfg") not in (None, "") else settings.get("default_cfg", 5.5)),
        "sampler": body.get("sampler") or defaults.get("default_sampler") or "Euler a",
        "scheduler": body.get("scheduler") or defaults.get("default_scheduler") or "Automatic",
        "seed": int(body.get("seed") if body.get("seed") not in (None, "") else -1),
        "alwayson": alwayson,
        "controlnets": controlnet_units,
        "adetailer": adetailer_label,
        "controlnet": controlnet_label,
        # Texture mode: when the base image has transparency, keep the output transparent (see jobs._prepare_texture and _restore_alpha).
        "keep_alpha": bool(body.get("keep_alpha", True)),
    }
    params["generation_settings"] = _generation_settings_snapshot(body, params)
    job = jobs.submit("img2img", params, title=f"图生图：{prompt[:30]}", mode="img2img")
    return {"ok": True, "job": job}


@_generation_input("img2img")
def _handle_inpaint(body: dict) -> dict:
    """Inpaint adds a mask to image-to-image and redraws only painted areas, with mask_round=False blending translucent mask regions by grayscale, mask_blur 0 to 32 feathering edges, Only masked mode pasting outside pixels back, denoise default 0.50 controlling strength, and optional soft_inpainting using the built-in script; masks come from the frontend canvas via /api/upload and tasks store only filenames to keep /api/jobs free of large base64 data."""
    settings = load_settings()
    if not engine.webui_alive():
        return {"ok": False, "error": "后端没在运行，先点「启动后端」"}
    source_id = body.get("source_id")
    upload_id = str(body.get("upload_id") or "").strip()
    mask_id = str(body.get("mask_id") or "").strip()
    if source_id in (None, "") and not upload_id:
        return {"ok": False, "error": "先选一张底图"}
    if not mask_id:
        return {"ok": False, "error": "先涂抹要改的地方（蒙版是空的）"}
    if ".." in mask_id or "/" in mask_id or "\\" in mask_id:
        return {"ok": False, "error": "蒙版文件名不对"}
    prompt = (body.get("prompt") or "").strip()
    if not prompt:
        return {"ok": False, "error": "提示词是空的（写「涂过的地方要画成什么」）"}

    defaults = resources.effective_defaults(settings)
    resources.validate_selection(body, model=body.get("model") or defaults.get("default_model"))
    negative = _request_negative(body, settings, body.get("model") or defaults.get("default_model"))
    loras = _request_loras(body)
    attention = _attention_for_request(prompt, body, settings, loras)
    try:
        denoise = float(body.get("denoise") if body.get("denoise") not in (None, "") else 0.50)
    except (TypeError, ValueError):
        denoise = 0.50
    denoise = min(max(denoise, 0.05), 0.95)
    try:
        mask_blur = int(body.get("mask_blur") if body.get("mask_blur") not in (None, "") else 8)
    except (TypeError, ValueError):
        mask_blur = 8
    mask_blur = min(max(mask_blur, 0), 32)

    alwayson, adetailer_label = _adetailer_for_body(body, defaults)
    controlnet_units, controlnet_label = _controlnet_units(
        body, embed_image=False, model=body.get("model") or defaults.get("default_model"))
    # For the built-in Soft Inpainting extension the key must be the script title, since soft_inpainting returns 422 Script not found.
    soft = body.get("soft_inpainting")
    if isinstance(soft, dict) or soft is True:
        soft = soft if isinstance(soft, dict) else {}
        alwayson["Soft Inpainting"] = {"args": [
            True,
            float(soft.get("schedule_bias", 1)),
            float(soft.get("preservation_strength", 0.5)),
            float(soft.get("transition_contrast_boost", 4)),
            float(soft.get("mask_influence", 0)),
            float(soft.get("difference_threshold", 0.5)),
            float(soft.get("difference_contrast", 2)),
        ]}

    params = {
        "client_request_id": str(body.get("client_request_id") or "").strip()[:64],
        "source_id": int(source_id) if source_id not in (None, "") else None,
        "upload_id": upload_id,
        "mask_id": mask_id,
        "prompt": attention["effective"],
        "prompt_original": prompt,
        "prompt_editor": body.get("prompt_editor") if isinstance(body.get("prompt_editor"), dict) else {},
        "attention": prompt_attention.summary(attention),
        "negative": negative,
        "model": body.get("model") or defaults.get("default_model"),
        "loras": loras,
        "denoise": denoise,
        "mask_blur": mask_blur,
        "mask_round": False,
        "inpaint_full_res": bool(body.get("inpaint_full_res", True)),
        "inpaint_full_res_padding": max(0, min(256, int(body.get("inpaint_full_res_padding", 128)))),
        "inpainting_fill": 1,
        "steps": int(body.get("steps") or settings.get("default_steps", 28)),
        "cfg": float(body.get("cfg") if body.get("cfg") not in (None, "") else settings.get("default_cfg", 5.5)),
        "sampler": body.get("sampler") or defaults.get("default_sampler") or "Euler a",
        "scheduler": body.get("scheduler") or defaults.get("default_scheduler") or "Automatic",
        "seed": int(body.get("seed") if body.get("seed") not in (None, "") else -1),
        "alwayson": alwayson,
        "controlnets": controlnet_units,
        "adetailer": adetailer_label,
        "controlnet": controlnet_label,
        "keep_alpha": bool(body.get("keep_alpha", True)),
    }
    params["generation_settings"] = _generation_settings_snapshot(body, params)
    job = jobs.submit("img2img", params, title=f"重绘：{prompt[:30]}", mode="inpaint")
    return {"ok": True, "job": job}


@_generation_input("upscale")
def _handle_hires(body: dict) -> dict:
    settings = load_settings()
    if not engine.webui_alive():
        return {"ok": False, "error": "后端没在运行，先点「启动后端」"}
    try:
        source_id = int(body.get("source_id"))
    except (TypeError, ValueError):
        return {"ok": False, "error": "缺少 source_id"}
    snap = resources.snapshot(force=True)
    resources.validate_selection(body, snap=snap)
    available = snap.get("model_upscalers", snap.get("upscalers", []))
    if comfy_compat.enabled() and not available:
        raise ValueError("需要安装放大模型")
    detail_refine = max(0.0, min(0.5, float(body.get("detail_refine") or 0.0)))
    codeformer_val = 0.0 if detail_refine > 0 else float(body.get("codeformer") or 0.0)
    if codeformer_val and snap.get("face_restoration") is False:
        raise ValueError("需要安装 CodeFormer 权重")
    params = {
        "source_id": source_id,
        "resize": float(body.get("resize") or settings.get("default_resize", 2.0)),
        "upscaler": (body.get("upscaler")
                     or (settings.get("default_upscaler") if settings.get("default_upscaler") in available else None)
                     or next(iter(available), None)
                     or "4x-UltraSharp"),
        "detail_refine": detail_refine,
        "fallback_model": str(body.get("model") or "").strip(),
        "codeformer": codeformer_val,
        "codeformer_weight": float(body.get("codeformer_weight") or 0.5),
    }
    job = jobs.submit("upscale", params, title=f"高清 #{source_id}", mode="upscale")
    return {"ok": True, "job": job}


def _handle_lora_import(body: dict) -> dict:
    """Copy a training LoRA into the A1111 LoRA directory only after explicit user import confirmation, requiring the source to be within a configured LoRA directory and outside the A1111 directory."""
    raw = str(body.get("path") or "").strip()
    if not raw:
        return {"ok": False, "error": "没有指定文件"}
    src = Path(raw)
    if not src.is_file():
        return {"ok": False, "error": f"文件不存在：{src}"}

    settings = load_settings()
    webui_dir_raw = settings.get("webui_lora_dir") or ""
    if not webui_dir_raw:
        return {"ok": False, "error": "设置里没有 webui_lora_dir"}
    webui_dir = Path(webui_dir_raw)
    allowed = [Path(p) for p in (settings.get("lora_dirs") or []) if p]

    try:
        src_res = src.resolve()
        webui_res = webui_dir.resolve()
    except OSError as exc:
        return {"ok": False, "error": f"路径无法解析：{exc}"}

    if src_res.is_relative_to(webui_res):
        return {"ok": False, "error": "这个文件已经在 A1111 的 LoRA 目录里了"}
    if not any(d.exists() and src_res.is_relative_to(d.resolve()) for d in allowed):
        return {"ok": False, "error": "只允许导入设置里 lora_dirs 列出的目录"}

    dst = webui_dir / src.name
    if dst.exists():
        return {"ok": False, "error": f"目标已经存在：{dst.name}"}

    try:
        webui_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    except OSError as exc:
        return {"ok": False, "error": f"复制失败：{exc}"}

    refreshed = False
    try:
        if engine.webui_alive():
            a1111.refresh_checkpoints()
            refreshed = True
    except a1111.ApiError:
        pass
    resources.invalidate()
    return {
        "ok": True,
        "copied": str(dst),
        "name": dst.stem,
        "size_mb": round(dst.stat().st_size / 1024 ** 2, 1),
        "webui_refreshed": refreshed,
        "resources": resources.snapshot(force=True),
    }


# Only simple JSON actions belong here. Keep endpoint-specific checks inline.
_JSON_ACTIONS = {
    "/api/gallery/batch": _handle_batch,
    "/api/generate": _handle_generate,
    "/api/hires": _handle_hires,
    "/api/img2img": _handle_img2img,
    "/api/inpaint": _handle_inpaint,
    "/api/lora/cover": _handle_lora_cover,
    "/api/loras/delete": _handle_lora_delete,
    "/api/loras/favorite": _handle_lora_favorite,
    "/api/loras/import": _handle_lora_import,
    "/api/loras/triggers": _handle_lora_triggers,
    "/api/models/family": _save_model_family,
    "/api/models/generation-preset": _save_model_generation_preset,
    "/api/models/negative": _save_model_negative,
    "/api/online/download/cancel": _handle_download_cancel,
    "/api/online/download/dismiss": _handle_download_dismiss,
    "/api/online/download/reconnect": _handle_download_reconnect,
    "/api/online/download/retry": _handle_download_retry,
    "/api/pose/detect": _handle_pose_detect,
    "/api/poses/delete": _handle_pose_delete,
    "/api/poses/save": _handle_pose_save,
    "/api/upload": _handle_upload,
}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64
    TLS_HANDSHAKE_TIMEOUT = 5
    CONNECTION_IDLE_TIMEOUT = 30
    KEEP_ALIVE_TIMEOUT = 4

    # Limit concurrent requests because ThreadingHTTPServer spawns a thread per request and memory pressure can raise can not start new thread followed by MemoryError, leaving no request handled and flooding logs; return 503 quickly above the limit so the frontend retries instead of collapsing.
    _active = 0
    _active_lock = threading.Lock()
    MAX_ACTIVE_REQUESTS = 32

    def process_request(self, request, client_address) -> None:
        with Server._active_lock:
            if Server._active >= Server.MAX_ACTIVE_REQUESTS:
                busy = True
            else:
                Server._active += 1
                busy = False
        if busy:
            try:
                if not getattr(self, "mobile", False):
                    request.sendall(b"HTTP/1.1 503 Service Unavailable\r\n"
                                    b"Content-Length: 0\r\nConnection: close\r\n\r\n")
            except OSError:
                pass
            self.close_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:                     # Ignore broad exception warnings here because the slot must be released even if thread startup fails.
            with Server._active_lock:
                Server._active = max(0, Server._active - 1)
            self.close_request(request)
            raise

    def process_request_thread(self, request, client_address) -> None:
        try:
            if getattr(self, "mobile", False):
                request.settimeout(self.TLS_HANDSHAKE_TIMEOUT)
                request = self.tls_context.wrap_socket(request, server_side=True,
                                                       do_handshake_on_connect=False)
                try:
                    request.do_handshake()
                except (OSError, ssl.SSLError):
                    self.shutdown_request(request)
                    return
            request.settimeout(self.CONNECTION_IDLE_TIMEOUT)
            super().process_request_thread(request, client_address)
        except (OSError, ssl.SSLError):
            self.shutdown_request(request)
        finally:
            with Server._active_lock:
                Server._active = max(0, Server._active - 1)

    def handle_error(self, request, client_address) -> None:
        """Logs only real exceptions because browser-disconnected connections are routine."""
        import sys
        exc = sys.exc_info()[1]
        # SSLError occurs here for the mobile TLS path when clients lack certificates or disconnect midway, which is normal.
        if isinstance(exc, (ConnectionError, BrokenPipeError, TimeoutError, ssl.SSLError)):
            return
        super().handle_error(request, client_address)


def serve(port: int = CLIENT_PORT) -> None:
    ensure_dirs()
    _start_taskbar_icon_guard()
    _restore_downloads()
    # Clear the marker left by the previous UI exit first because it belongs to the previous tray; keeping it would make the new tray think the user just clicked exit and immediately shut itself down.
    try:
        QUIT_MARKER.unlink(missing_ok=True)
    except OSError:                                # noqa: BLE001
        pass
    gallery.init_db()
    # On startup, automatically hard-link training-output LoRA into A1111 directories to avoid manual imports.
    try:
        result = resources.sync_loras_to_webui()
        if result.get("linked") or result.get("copied"):
            print(f"Auto-sync LoRA: hard links {len(result['linked'])} items, copied {len(result['copied'])} total")
        for item in result.get("failed") or []:
            print(f"  LoRA sync failed: {item}")
    except Exception as exc:                     # Catch-all is intentional because sync failure must not block startup.
        print(f"LoRA auto-sync error (does not affect use): {exc}")
    if (load_settings() or {}).get("mobile_enabled"):
        result = start_mobile()
        if result.get("running"):
            addresses = pairing.local_ipv4()
            shown = addresses[0] if addresses else "本机地址"
            print(f"Mobile channel started: https://{shown}:{MOBILE_PORT} (pair at "
                  f"http://127.0.0.1:{port}/pair)")
        else:
            print(f"Mobile channel failed to start: {result.get('error') or 'Unknown reason'}")
    # Background update checks send a request only when update_url is configured, as in _update_loop.
    threading.Thread(target=_update_loop, daemon=True, name="update-check").start()
    # Generation safety guard: prevent sleep, sample resources during runs, and release the base model when idle, as documented at the top of guard.py.
    guard.start()
    httpd = Server(("127.0.0.1", port), Handler)
    print(f"SD client started: http://127.0.0.1:{port}")
    # Background scans the resource manifest once so the first mobile or browser open does not wait for base models and LoRAs.
    threading.Thread(target=lambda: resources.snapshot(force=True), daemon=True,
                     name="resources-warmup").start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("Interrupted, exiting")
    finally:
        httpd.server_close()

