"""Detects the local SD backend location, Python interpreter, and API type in priority order of settings, environment variables, the process listening on 7860/7861/8188, and a bounded common-directory scan, then caches results in detected.json and revalidates with inspect on every use so removed or moved installations invalidate the cache."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

# A1111 family (A1111, Forge, reForge) share /sdapi/v1; ComfyUI uses a separate adapter layer.
API_A1111 = "a1111"
API_COMFY = "comfyui"

DEFAULT_PORTS = {"a1111": 7860, "forge": 7860, "comfyui": 8188}
PROBE_PORTS = (7860, 7861, 8188)

# Directory names containing these words are worth checking.
NAME_HINTS = ("stable-diffusion-webui", "stable diffusion webui", "sd-webui", "sdwebui",
              "webui-forge", "sd-webui-forge", "forge", "reforge", "comfyui")
# Common parent-directory candidates, since many people keep all AI environments under directories like this.
PARENT_HINTS = ("", "ai", "sd", "stable diffusion", "stable-diffusion", "tools", "work",
                "programs", "apps", "app", "webui", "comfyui", "genai", "ai-tools")

PY_CANDIDATES = ("venv/Scripts/python.exe", ".venv/Scripts/python.exe",
                 "python_embeded/python.exe", "python/python.exe",
                 "venv/bin/python", ".venv/bin/python")
PYW_CANDIDATES = ("venv/Scripts/pythonw.exe", ".venv/Scripts/pythonw.exe")

_CREATE_NO_WINDOW = 0x08000000


# Single directory.

def _pick_python(root: Path) -> str:
    for rel in PY_CANDIDATES:
        candidate = root / rel
        if candidate.is_file():
            return str(candidate)
    return ""


def _pick_pythonw(root: Path) -> str:
    for rel in PYW_CANDIDATES:
        candidate = root / rel
        if candidate.is_file():
            return str(candidate)
    return ""


def _first_dir(*candidates: Path) -> str:
    for candidate in candidates:
        if candidate.is_dir():
            return str(candidate)
    return ""


def inspect(root) -> dict | None:
    """Return None unless the directory is a usable SD environment identified by marker files rather than directory name since folders may be renamed to sd or drawings."""
    if not root:
        return None
    root = Path(root)
    try:
        if not root.is_dir():
            return None
    except OSError:
        return None

    kind = api = ""
    launch = ""
    base = root                      # The actual layer containing launch.py or main.py.

    if (root / "launch.py").is_file() and (root / "modules").is_dir():
        kind, api, launch = "a1111", API_A1111, str(root / "launch.py")
    elif (root / "main.py").is_file() and (root / "comfy").is_dir():
        kind, api, launch = "comfyui", API_COMFY, str(root / "main.py")
    elif (root / "ComfyUI" / "main.py").is_file():
        # Portable layout: ComfyUI_windows_portable with python_embeded, ComfyUI, and update directories.
        base = root / "ComfyUI"
        kind, api, launch = "comfyui", API_COMFY, str(base / "main.py")
    elif (root / "webui" / "launch.py").is_file():
        base = root / "webui"
        kind, api, launch = "a1111", API_A1111, str(base / "launch.py")
    else:
        return None

    if api == API_A1111 and any("forge" in str(part).lower() for part in (base.name, root.name)):
        kind = "forge"
    python = _pick_python(root) or _pick_python(base)
    models = base / "models"
    if api == API_A1111:
        ckpt = _first_dir(models / "Stable-diffusion", models / "stable-diffusion")
        lora = _first_dir(models / "Lora", models / "LoRA", models / "lora")
        esrgan = _first_dir(models / "ESRGAN", models / "esrgan")
    else:
        ckpt = _first_dir(models / "checkpoints", models / "Stable-diffusion")
        lora = _first_dir(models / "loras", models / "Lora")
        esrgan = _first_dir(models / "upscale_models", models / "ESRGAN")

    evidence = ["launch.py" if api == API_A1111 else "main.py"]
    if python:
        evidence.append(Path(python).parent.parent.name or "python")
    if ckpt:
        evidence.append("models")
    return {
        "root": str(root),
        "base": str(base),
        "kind": kind,
        "api": api,
        "launch": launch,
        "python": python,
        "pythonw": _pick_pythonw(root) or _pick_pythonw(base),
        "models_dir": str(models) if models.is_dir() else "",
        "ckpt_dir": ckpt,
        "lora_dir": lora,
        "esrgan_dir": esrgan,
        "port": DEFAULT_PORTS.get(kind, 7860),
        "evidence": " + ".join(evidence),
        "source": "scan",
    }


def brief(info: dict) -> str:
    """Human-readable one-line description."""
    if not info or not info.get("root"):
        return "没找到 SD 后端"
    name = {"a1111": "A1111", "forge": "Forge", "comfyui": "ComfyUI"}.get(info.get("kind"), info.get("kind") or "?")
    note = info.get("note") or ""
    return f"{name}：{info['root']}（Python：{info.get('python') or '没找到'}）{note}"


# Running processes.

def listening_pids(ports=PROBE_PORTS) -> dict:
    """Map each port to its PIDs using netstat without third-party libraries."""
    want = {str(port) for port in ports}
    found: dict = {}
    try:
        proc = subprocess.run(["netstat", "-ano"], capture_output=True, timeout=15,
                              creationflags=_CREATE_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return found
    text = proc.stdout.decode("utf-8", "replace")
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 5 or parts[0].upper() != "TCP" or parts[3].upper() != "LISTENING":
            continue
        port = parts[1].rsplit(":", 1)[-1]
        if port in want:
            found.setdefault(port, set()).add(parts[4])
    return found


def process_exe(pid) -> str:
    """Returns the executable path of a process, or an empty string when unavailable such as insufficient permissions."""
    script = (f"$p = Get-Process -Id {int(pid)} -ErrorAction SilentlyContinue; "
              f"if ($p) {{ $p.Path }}")
    try:
        proc = subprocess.run(["powershell", "-NoProfile", "-Command", script],
                              capture_output=True, timeout=20,
                              creationflags=_CREATE_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return ""
    return proc.stdout.decode("utf-8", "replace").strip()


def _root_from_exe(exe: str) -> dict | None:
    """Walk upward from python.exe to find the directory containing launch.py or main.py."""
    if not exe:
        return None
    path = Path(exe)
    for parent in list(path.parents)[:4]:
        info = inspect(parent)
        if info:
            info["source"] = "running"
            return info
    return None


def find_running() -> list:
    found = []
    for port, pids in listening_pids().items():
        for pid in sorted(pids):
            info = _root_from_exe(process_exe(pid))
            if info:
                info["port"] = int(port)
                found.append(info)
    return found


# Scanning disks.

def _drives() -> list:
    drives = []
    for letter in "CDEFGH":
        root = Path(f"{letter}:\\")
        try:
            if root.is_dir():
                drives.append(root)
        except OSError:
            continue
    return drives


def _parent_dirs() -> list:
    homes = [Path.home(), Path.home() / "Desktop", Path.home() / "Downloads"]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        homes.append(Path(local) / "Programs")
    out = []
    for drive in _drives():
        out.append(drive)
        for hint in PARENT_HINTS:
            if hint:
                child = drive / hint
                try:
                    if child.is_dir():
                        out.append(child)
                except OSError:
                    continue
    out.extend(homes)
    return out


def _looks_like_hint(name: str) -> bool:
    low = (name or "").lower()
    return any(hint in low for hint in NAME_HINTS)


def scan(budget: float = 2.0) -> list:
    """Scan common locations and return what was found once the budget in seconds is exceeded."""
    deadline = time.time() + max(0.5, budget)
    seen: set = set()
    found: list = []

    def take(candidate: Path) -> None:
        try:
            key = str(candidate.resolve()).lower()
        except OSError:
            return
        if key in seen:
            return
        seen.add(key)
        info = inspect(candidate)
        if info:
            found.append(info)

    for parent in _parent_dirs():
        if time.time() > deadline:
            break
        if _looks_like_hint(parent.name):
            take(parent)
        try:
            children = [child for child in parent.iterdir() if child.is_dir()]
        except OSError:
            continue
        for child in children:
            if time.time() > deadline:
                break
            if _looks_like_hint(child.name):
                take(child)
                continue
            # When the parent name looks like stable diffusion, inspect the next level below it.
            if _looks_like_hint(parent.name):
                try:
                    for grand in child.iterdir():
                        if time.time() > deadline:
                            break
                        if grand.is_dir() and _looks_like_hint(grand.name):
                            take(grand)
                except OSError:
                    continue
    return found


def find_all(budget: float = 2.0) -> list:
    """List all detected backends ordered by preference for use."""
    found: list = []
    for info in find_running():                 # Running state is the most trustworthy.
        found.append(info)
    found.extend(scan(budget=budget))

    unique: dict = {}
    for info in found:
        key = str(Path(info["root"])).lower()
        current = unique.get(key)
        if current is None:
            unique[key] = info
            continue
        # When both paths find the same directory, keep the more complete entry and mark its source as running.
        if info.get("source") == "running":
            info["python"] = info.get("python") or current.get("python", "")
            info["ckpt_dir"] = info.get("ckpt_dir") or current.get("ckpt_dir", "")
            unique[key] = info

    def score(info: dict) -> int:
        points = 0
        points += 100 if info.get("source") == "running" else 0
        points += 30 if info.get("api") == API_A1111 else 0      # The client currently drives only this one.
        points += 10 if info.get("python") else 0
        points += 10 if info.get("ckpt_dir") else 0
        points += 5 if info.get("lora_dir") else 0
        return points

    return sorted(unique.values(), key=score, reverse=True)


# Settings and cache.

def _read_json(path):
    if not path:
        return {}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def read_settings(settings_path) -> dict:
    return _read_json(settings_path)


def _manual(settings_path) -> tuple:
    """Returns a directory, Python, port, and arguments tuple with manual settings taking priority and any single field optional."""
    data = read_settings(settings_path)
    for key in ("webui_dir", "webui_python", "webui_port", "webui_args"):
        if data.get(key):
            continue
        env = {"webui_dir": "SD_WEBUI_DIR", "webui_python": "SD_WEBUI_PYTHON"}.get(key)
        if env and os.environ.get(env):
            data[key] = os.environ[env]
    root = str(data.get("webui_dir") or "").strip()
    python = str(data.get("webui_python") or "").strip()
    port = data.get("webui_port")
    args = data.get("webui_args")
    if not isinstance(args, list) or not args:
        args = None
    return root, python, port, args


def _note_for(api: str) -> str:
    if api == API_COMFY:
        return "（ComfyUI 通过统一出图台适配层运行，切换后需重启客户端）"
    return ""


def resolve(settings_path=None, cache_path=None, budget: float = 2.0) -> dict:
    """Choose which backend to use from settings, then cache, then live probing."""
    root, python, port, args = _manual(settings_path)
    if root or python:
        info = inspect(root) if root else None
        if info is None and python:
            info = _root_from_exe(python)
        if info is None:
            return {"root": "", "python": "", "kind": "", "api": "", "source": "manual",
                    "note": f"settings.json 里填的 webui_dir 不是有效的 SD 环境：{root or python}"}
        info = dict(info)
        info["source"] = "manual"
        if python:
            info["python"] = python
            info["pythonw"] = info.get("pythonw") or ""
        if port:
            try:
                info["port"] = int(port)
            except (TypeError, ValueError):
                pass
        info["webui_args"] = args
        info["note"] = _note_for(info.get("api", ""))
        return info

    cached = _read_json(cache_path).get("best") or {}
    if cached.get("root"):
        fresh = inspect(cached["root"])
        if fresh and (fresh.get("python") or not cached.get("python")):
            for key in ("port", "webui_args"):
                if cached.get(key):
                    fresh[key] = cached[key]
            fresh["source"] = "cache"
            fresh["note"] = _note_for(fresh.get("api", ""))
            return fresh

    found = find_all(budget=budget)
    best = found[0] if found else {}
    if best:
        best = dict(best)
        best["note"] = _note_for(best.get("api", ""))
    _write_cache(cache_path, best, found)
    return best


def _write_cache(cache_path, best: dict, found: list) -> None:
    if not cache_path:
        return
    payload = {"at": time.time(), "best": best, "all": found}
    try:
        path = Path(cache_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass


def cached(cache_path) -> dict:
    """Read cached scan results without rescanning disks for showing what was found last time in the UI."""
    data = _read_json(cache_path)
    return {"at": float(data.get("at") or 0.0),
            "best": data.get("best") or {},
            "all": data.get("all") or []}


def redetect(settings_path=None, cache_path=None, budget: float = 4.0) -> dict:
    """Rescan backends after dropping the cache and write it back; running client processes keep paths fixed at import time, so switching backends requires a client restart as indicated by restart_required."""
    root, python, _port, _args = _manual(settings_path)
    if root or python:
        best = resolve(settings_path, None, budget)
        return {"best": best, "all": [], "manual": True}
    found = find_all(budget=budget)
    best = dict(found[0]) if found else {}
    if best:
        best["note"] = _note_for(best.get("api", ""))
    _write_cache(cache_path, best, found)
    return {"best": best, "all": found, "manual": False}


def report(settings_path=None, cache_path=None) -> str:
    """Prints what was detected on this machine for command-line self-check."""
    lines = []
    found = find_all(budget=4.0)
    if not found:
        lines.append("没找到任何 SD 后端（A1111 / Forge / ComfyUI）")
    for index, info in enumerate(found, 1):
        lines.append(f"{index}. {brief(info)}")
        lines.append(f"   launch={info.get('launch')}  source={info.get('source')}  "
                     f"evidence={info.get('evidence')}")
        lines.append(f"   底模={info.get('ckpt_dir') or '-'}  LoRA={info.get('lora_dir') or '-'}")
    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(report())
