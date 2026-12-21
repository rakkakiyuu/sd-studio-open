"""找本机的 SD 后端：装在哪、用哪个 Python、支持哪种 API。

为什么要有这个文件：客户端原来是自用版，`paths.py` 里直接写死
`D:\\stable diffusion\\stable-diffusion-webui`。分发给别人之后不能这么干 ——
别人的盘符、目录名、甚至用的是 Forge 还是 ComfyUI 都不一样。

探测顺序（先命中的先用）：

  1. `data\\settings.json` 里的 `webui_dir` / `webui_python`（人填的说了算）
  2. 环境变量 `SD_WEBUI_DIR` / `SD_WEBUI_PYTHON`（安装脚本、临时指定用）
  3. **正在监听 7860 / 7861 / 8188 的那个进程**所在目录 —— 它真的在跑，最可信
  4. 常见目录扫一遍（有预算上限，扫不完就返回已找到的）

结果缓存在 `data\\detected.json`：下次启动只做几次 stat 就够，不必重新扫盘。
缓存里那条记录每次都会用 `inspect()` 复核 —— WebUI 被删了、移动了，缓存立刻失效。

这个模块**不 import 客户端的任何东西**，所以可以单独跑、单独测：

    python -c "import detect; print(detect.report())"
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

# A1111 家族（A1111 / Forge / reForge）共用 /sdapi/v1；ComfyUI 走独立适配层。
API_A1111 = "a1111"
API_COMFY = "comfyui"

DEFAULT_PORTS = {"a1111": 7860, "forge": 7860, "comfyui": 8188}
PROBE_PORTS = (7860, 7861, 8188)

# 目录名里出现这些词，就值得进去看一眼
NAME_HINTS = ("stable-diffusion-webui", "stable diffusion webui", "sd-webui", "sdwebui",
              "webui-forge", "sd-webui-forge", "forge", "reforge", "comfyui")
# 常见的「上一级目录」：很多人把 AI 环境统一放在这类目录下面
PARENT_HINTS = ("", "ai", "sd", "stable diffusion", "stable-diffusion", "tools", "work",
                "programs", "apps", "app", "webui", "comfyui", "genai", "ai-tools")

PY_CANDIDATES = ("venv/Scripts/python.exe", ".venv/Scripts/python.exe",
                 "python_embeded/python.exe", "python/python.exe",
                 "venv/bin/python", ".venv/bin/python")
PYW_CANDIDATES = ("venv/Scripts/pythonw.exe", ".venv/Scripts/pythonw.exe")

_CREATE_NO_WINDOW = 0x08000000


# ---------------------------------------------------------------- 单个目录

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
    """这个目录是不是一个能用的 SD 环境？不是就返回 None。

    认的是「标志性文件」，不是目录名 —— 别人可能把文件夹改名成 `sd` 或 `绘图`。
    """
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
    base = root                      # 真正带 launch.py / main.py 的那一层

    if (root / "launch.py").is_file() and (root / "modules").is_dir():
        kind, api, launch = "a1111", API_A1111, str(root / "launch.py")
    elif (root / "main.py").is_file() and (root / "comfy").is_dir():
        kind, api, launch = "comfyui", API_COMFY, str(root / "main.py")
    elif (root / "ComfyUI" / "main.py").is_file():
        # 便携版布局：ComfyUI_windows_portable\{python_embeded,ComfyUI,update}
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
    """给人看的一行说明。"""
    if not info or not info.get("root"):
        return "没找到 SD 后端"
    name = {"a1111": "A1111", "forge": "Forge", "comfyui": "ComfyUI"}.get(info.get("kind"), info.get("kind") or "?")
    note = info.get("note") or ""
    return f"{name}：{info['root']}（Python：{info.get('python') or '没找到'}）{note}"


# ---------------------------------------------------------------- 正在跑的进程

def listening_pids(ports=PROBE_PORTS) -> dict:
    """{端口: {pid, ...}}。用 netstat，不依赖任何第三方库。"""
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
    """取进程的可执行文件路径。取不到就返回空串（权限不足是常态，不当错误）。"""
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
    """从 python.exe 的位置往上找那个带 launch.py / main.py 的目录。"""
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


# ---------------------------------------------------------------- 扫盘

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
    """按常见位置扫一遍。budget 是秒数预算，超了就带着已找到的返回。"""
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
            # 上一级名字像（比如 "stable diffusion"），再看它下面一层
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
    """所有能找到的后端，按「该用哪个」排序。"""
    found: list = []
    for info in find_running():                 # 正在跑的最可信
        found.append(info)
    found.extend(scan(budget=budget))

    unique: dict = {}
    for info in found:
        key = str(Path(info["root"])).lower()
        current = unique.get(key)
        if current is None:
            unique[key] = info
            continue
        # 同一目录被两条路都发现：保留信息更全的那份，来源标成 running
        if info.get("source") == "running":
            info["python"] = info.get("python") or current.get("python", "")
            info["ckpt_dir"] = info.get("ckpt_dir") or current.get("ckpt_dir", "")
            unique[key] = info

    def score(info: dict) -> int:
        points = 0
        points += 100 if info.get("source") == "running" else 0
        points += 30 if info.get("api") == API_A1111 else 0      # 客户端目前只驱动这条
        points += 10 if info.get("python") else 0
        points += 10 if info.get("ckpt_dir") else 0
        points += 5 if info.get("lora_dir") else 0
        return points

    return sorted(unique.values(), key=score, reverse=True)


# ---------------------------------------------------------------- settings / 缓存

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
    """(目录, python, 端口, 参数) —— 人填的优先，允许只填其中一项。"""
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
    """给出「该用哪个后端」。settings → 缓存 → 现场探测。"""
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
    """读缓存（不重新扫盘）。给界面显示「上次扫到了哪些」用。"""
    data = _read_json(cache_path)
    return {"at": float(data.get("at") or 0.0),
            "best": data.get("best") or {},
            "all": data.get("all") or []}


def redetect(settings_path=None, cache_path=None, budget: float = 4.0) -> dict:
    """丢掉缓存重新扫一遍，并写回缓存。

    注意：**正在跑的客户端进程仍然用启动时算好的路径** —— 路径是 import 时定下的。
    所以换后端之后要重启客户端才生效，返回值里的 restart_required 就是在说这件事。
    """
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
    """命令行自查用：这台机器上到底找到了什么。"""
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
