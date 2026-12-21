"""A1111 后端的生命周期管理：状态探测、启动、GPU 与训练占用检测。

启动方式照着 lora_pipeline\\start_webui.ps1 来：直接用 venv 里的 python.exe 调
launch.py。原因记在那份脚本里 —— 这台机器的 `py` 启动器在受限账户下找不到
Python，走 webui-user.bat 会直接失败。
"""

from __future__ import annotations

import json
import os
import shlex
import socket
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

import a1111
import comfy_compat
import detect
from paths import (A1111_DIR, A1111_MODELS, A1111_PY, BACKEND, BACKEND_API, BACKEND_KIND,
                   BACKEND_NOTE, SD_DIR,
                   BACKEND_SOURCE, COMFY_WORKSPACE_DIR, LOGS_DIR, OUT_DIR, TRAIN_LOG_DIR, WEBUI_ARGS,
                   WEBUI_HOST, WEBUI_PORT)

_CREATE_NEW_PROCESS_GROUP = 0x00000200

# 客户端跑在 pythonw.exe 下，自己本来就没有控制台；这时再调 nvidia-smi /
# powershell 这类控制台程序，Windows 会给子进程新分配一个控制台窗口。Win11 的
# 默认终端是 Windows Terminal，于是每轮轮询都闪出一个黑框。带上这个标志即可。
_CREATE_NO_WINDOW = 0x08000000

# 后端生命周期只允许一个线程同时操作。重启会先停再起，不能让两个请求交叉执行。
_backend_lifecycle_lock = threading.RLock()
_backend_process: subprocess.Popen | None = None
_workspace_process: subprocess.Popen | None = None
_client_exiting = False
_BACKEND_PORT_SPAN = 5

# 训练状态缓存（10 秒），避免前端 3 秒一次轮询时反复起 PowerShell
_train_cache: dict = {}


def port_open(port: int | None = None, host: str | None = None, timeout: float = 1.0) -> bool:
    """后端端口通不通。

    port / host 不写进参数默认值：默认值在 import 时就定死了，改了 WEBUI_PORT
    也不会生效（自检脚本把后端换到空闲端口时踩过这个）。
    """
    if port is None:
        port = comfy_compat.port() if comfy_compat.enabled() else WEBUI_PORT
    host = WEBUI_HOST if host is None else host
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        return sock.connect_ex((host, port)) == 0


def webui_alive(timeout: float = 2.0) -> bool:
    """端口开着并且 API 有响应。加载模型期间会短暂返回 False。"""
    return port_open() and a1111.is_alive(timeout)


def _log_paths() -> tuple:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    log = LOGS_DIR / "webui.log"
    err = LOGS_DIR / "webui.err.log"
    return log, err


def _backend_args() -> list[str]:
    """A1111 必须固定端口；否则 7860 被旧实例短暂占用时会自动落到 7861。"""
    args = list(WEBUI_ARGS)
    is_a1111_launch = any(Path(str(arg)).name.lower() == "launch.py" for arg in args)
    if not is_a1111_launch:
        return args
    cleaned: list[str] = []
    skip_port = False
    for arg in args:
        if skip_port:
            skip_port = False
            continue
        if arg == "--port":
            skip_port = True
            continue
        if str(arg).startswith("--port="):
            continue
        cleaned.append(arg)
    return [*cleaned, "--port", str(WEBUI_PORT)]


def _backend_listeners() -> dict[str, set[int]]:
    """当前占用本后端端口段的可疑监听者。

    主端口只接受 python；相邻端口只接受命令行明确带 launch.py 的 A1111，
    避免误动用户其它服务。
    """
    ports = [WEBUI_PORT + offset for offset in range(_BACKEND_PORT_SPAN)]
    found = detect.listening_pids(ports)
    out: dict[str, set[int]] = {}
    for port, pids in found.items():
        for raw_pid in pids:
            try:
                pid = int(raw_pid)
            except (TypeError, ValueError):
                continue
            if int(port) == WEBUI_PORT:
                if "python" not in process_name(pid).lower():
                    continue
            else:
                command = process_commandline(pid).lower()
                if "launch.py" not in command:
                    continue
            out.setdefault(str(port), set()).add(pid)
    return out


def start_webui() -> dict:
    with _backend_lifecycle_lock:
        return _start_webui()


def _start_webui() -> dict:
    """拉起 A1111。已经在跑就什么都不做。"""
    global _backend_process
    if _client_exiting:
        return {"started": False, "reason": "客户端正在退出"}
    if webui_alive():
        return {"started": False, "reason": "后端已经在运行"}
    # 端口出现之前仍属于同一次冷启动。进程句柄比缓存 PID 更可靠，
    # 不会因端口尚未监听或 PID 复用而重复拉起另一份 GPU 后端。
    if _backend_process is not None and _backend_process.poll() is None:
        return {"started": False, "starting": True, "pid": _backend_process.pid,
                "reason": "后端启动中…"}
    if comfy_compat.enabled():
        return _start_comfy()
    if BACKEND_API and BACKEND_API != "a1111":
        return {"started": False,
                "reason": f"探测到的是 {BACKEND_KIND or BACKEND_API}，本客户端只能自己拉起 "
                          f"A1111 / Forge。{BACKEND_NOTE}"}
    if not A1111_PY.is_file():
        how = ("在 data\\settings.json 里填 webui_dir / webui_python，"
               "或者设环境变量 SD_WEBUI_DIR，然后重启客户端")
        if not BACKEND.get("root"):
            return {"started": False, "reason": f"没找到 SD 后端。{how}。"}
        return {"started": False,
                "reason": f"找到了后端目录 {A1111_DIR}，但里面没有可用的 python"
                          f"（找的是 {A1111_PY}）。{how}。"}
    if port_open():
        return {"started": False, "reason": f"端口 {WEBUI_PORT} 被别的程序占着，没启动"}
    stale = {port: sorted(pids) for port, pids in _backend_listeners().items()
             if int(port) != WEBUI_PORT}
    if stale:
        return {"started": False,
                "reason": f"检测到残留后端实例 {stale}，先清理再启动"}

    log, err = _log_paths()
    # 后端继承的用户 TEMP 可能不存在或对当前启动身份不可写。
    # 独立工作目录先实际探写，再仅为本次子进程设置，避免导入依赖时才退出。
    temp_dir = LOGS_DIR / "backend-tmp"
    try:
        import tempfile
        temp_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=temp_dir):
            pass
    except OSError as exc:
        return {"started": False, "reason": f"后端临时目录不可写：{temp_dir}（{exc}）"}
    env = os.environ.copy()
    env["TEMP"] = str(temp_dir)
    env["TMP"] = str(temp_dir)
    # 后端安装目录可能只读，diskcache 会在导入时写 SQLite。
    # 使用客户端数据目录的新缓存，不搬动或修改安装目录中的旧数据库。
    cache_dir = LOGS_DIR / "backend-cache"
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(str(cache_dir / "startup-probe.sqlite"))) as probe, probe:
            probe.execute("CREATE TABLE IF NOT EXISTS startup_probe (ready INTEGER)")
            probe.execute("INSERT INTO startup_probe VALUES (1)")
            probe.execute("DELETE FROM startup_probe")
    except (OSError, sqlite3.Error) as exc:
        return {"started": False, "reason": f"后端缓存数据库不可写：{cache_dir}（{exc}）"}
    env["SD_WEBUI_CACHE_DIR"] = str(cache_dir)
    env["SD_WEBUI_CACHE_FILE"] = str(cache_dir / "legacy-cache.json")
    env["NO_PROXY"] = "*"
    env["no_proxy"] = "*"
    env["HF_ENDPOINT"] = "https://hf-mirror.com"

    with open(log, "ab") as out, open(err, "ab") as errf:
        out.write(f"\n===== {datetime.now():%Y-%m-%d %H:%M:%S} 客户端拉起后端 =====\n".encode("utf-8"))
        out.flush()
        args = _backend_args()
        # 参数已由客户端写入成品 PNG；无需向只读后端安装目录另写 params.txt。
        if "--no-prompt-history" not in args:
            args.append("--no-prompt-history")
        proc = subprocess.Popen(
            [str(A1111_PY), *args],
            cwd=str(A1111_DIR),
            stdout=out,
            stderr=errf,
            env=env,
            creationflags=_CREATE_NO_WINDOW | _CREATE_NEW_PROCESS_GROUP,
            close_fds=True,
        )
        _backend_process = proc
    (LOGS_DIR / "webui.pid").write_text(str(proc.pid), encoding="ascii")
    return {"started": True, "pid": proc.pid, "log": str(log)}


def _comfy_root() -> Path:
    override = os.environ.get("SD_STUDIO_COMFY_ROOT")
    if override:
        return Path(override)
    if BACKEND_API == detect.API_COMFY:
        return A1111_DIR
    return SD_DIR / "comfyui" / "ComfyUI_windows_portable"


def _comfy_model_paths() -> dict:
    """只暴露 ComfyUI 统一模型根目录；训练 LoRA 由启动时硬链接进来。"""
    models = A1111_MODELS
    values = {
        "checkpoints": [models / "checkpoints"],
        "diffusion_models": [models / "diffusion_models"],
        "loras": [models / "loras"],
        "vae": [models / "vae"],
        "vae_approx": [models / "vae_approx"],
        "embeddings": [models / "embeddings"],
        "text_encoders": [models / "text_encoders"],
        "controlnet": [models / "controlnet"],
        "model_patches": [models / "model_patches"],
        "upscale_models": [models / "upscale_models"],
    }
    legacy_models = os.environ.get("SD_STUDIO_LEGACY_MODELS")
    if legacy_models:
        legacy = Path(legacy_models)
        values["checkpoints"].append(legacy / "Stable-diffusion")
        values["loras"].append(legacy / "Lora")
    out = {}
    for key, paths in values.items():
        unique = []
        seen = set()
        for path in paths:
            marker = str(path).casefold()
            if marker in seen or not path.is_dir():
                continue
            seen.add(marker)
            unique.append(str(path))
        if unique:
            out[key] = "\n".join(unique)
    return out


def _start_comfy() -> dict:
    global _backend_process
    if comfy_compat.port() != WEBUI_PORT and port_open(WEBUI_PORT):
        return {"started": False, "reason": "A1111 仍在运行，关闭后再启动 ComfyUI"}
    if port_open():
        return {"started": False, "reason": "ComfyUI 监听端口已被占用"}
    log = LOGS_DIR / "comfyui.log"
    try:
        _backend_process = _launch_comfy(LOGS_DIR / "comfy-runtime", comfy_compat.port(), log)
    except ValueError as exc:
        return {"started": False, "reason": str(exc)}
    (LOGS_DIR / "webui.pid").write_text(str(_backend_process.pid), encoding="ascii")
    return {"started": True, "pid": _backend_process.pid, "log": str(log)}


def comfy_workspace_port() -> int:
    port = int(os.environ.get("SD_STUDIO_COMFY_WORKSPACE_PORT") or comfy_compat.port() + 1)
    if port == comfy_compat.port() or not 1 <= port <= 65535:
        raise ValueError("ComfyUI 工作区端口不能与出图后端相同")
    return port


def start_comfy_workspace() -> int:
    """用相同模型目录运行独立的 ComfyUI 编辑工作区。"""
    global _workspace_process
    from comfy_backend import ComfyBackend, ComfyError

    port = comfy_workspace_port()
    with _backend_lifecycle_lock:
        if _client_exiting:
            raise ValueError("客户端正在退出")
        tracked = _workspace_process is not None and _workspace_process.poll() is None
        if not tracked and not _owned_comfy_orphans(COMFY_WORKSPACE_DIR, port):
            if port_open(port, host="127.0.0.1"):
                raise ValueError(f"ComfyUI 工作区端口 {port} 已被占用")
            _workspace_process = _launch_comfy(COMFY_WORKSPACE_DIR, port, COMFY_WORKSPACE_DIR / "comfyui.log")
        backend = ComfyBackend(port)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                backend.status()
                return port
            except ComfyError:
                if _workspace_process is not None and _workspace_process.poll() is not None:
                    break
                time.sleep(0.3)
        raise ValueError("独立 ComfyUI 工作区未就绪，请查看工作区日志")


def _launch_comfy(scratch: Path, port: int, log: Path) -> subprocess.Popen:
    root = _comfy_root()
    app = root / "ComfyUI"
    python = root / "python_embeded" / "python.exe"
    if not python.is_file() or not (app / "main.py").is_file():
        raise ValueError(f"未找到 ComfyUI 便携版：{root}")
    for name in ("input", "output", "user", "temp"):
        (scratch / name).mkdir(parents=True, exist_ok=True)
    config = scratch / "model-paths.yaml"
    # JSON 可直接作为 YAML 读取，也能保留 Windows 路径中的空格。
    config.write_text(json.dumps({"sd_studio": _comfy_model_paths()},
                                 ensure_ascii=False), encoding="utf-8")
    args = [
        str(python), "-s", str(app / "main.py"), "--listen", "127.0.0.1",
        "--port", str(port), "--disable-auto-launch", "--offline",
        "--preview-method", "latent2rgb", "--preview-size", "384",
        "--disable-all-custom-nodes", "--extra-model-paths-config", str(config),
        "--input-directory", str(scratch / "input"), "--output-directory", str(scratch / "output"),
        "--user-directory", str(scratch / "user"), "--temp-directory", str(scratch / "temp"),
    ]
    with log.open("ab") as out:
        return subprocess.Popen(
            args, cwd=str(app), stdout=out, stderr=subprocess.STDOUT,
            creationflags=_CREATE_NO_WINDOW | _CREATE_NEW_PROCESS_GROUP, close_fds=True,
        )


def wait_ready(timeout: float = 300.0, interval: float = 2.0) -> bool:
    """等后端 API 起来。A1111 冷启动实测约 56 秒。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if a1111.is_alive(2.0):
            return True
        time.sleep(interval)
    return False


# ---------------------------------------------------------------- 停 / 重启
#
# 为什么要有这一段：A1111 跑久了会出各种「重启一下就好」的状态 —— 显存没释放、
# 装了新扩展、出图卡死。以前只能去任务管理器结束进程再点「启动后端」。
#
# 两条路：
#   1. 优雅：POST /sdapi/v1/server-restart，让 A1111 自己重启（需要启动参数里有
#      --api-server-stop，本机的启动参数一直带着它）。判定成功的标准是「端口真的
#      下去过」—— 老版本没这个接口时会一直开着，那时走第 2 条。另外，后端那个
#      python.exe 是 venv 转发壳时这条一定坏（见 python_is_redirector），直接跳过。
#   2. 硬停：netstat 找出监听端口的 pid，确认进程名是 python 再 taskkill /T /F，
#      然后按「启动后端」那套重新拉起来。端口被别的程序占着时只报错，绝不误杀。

# 重启是个慢动作（停 + 冷启动约 1 分钟），接口层不能把请求挂在那里等，
# 所以状态放这里：后台线程更新，界面轮询 /api/status 的 restart 字段。
_restart_lock = threading.Lock()
_restart_state: dict = {
    "running": False, "phase": "", "message": "", "ok": None,
    "started_at": 0.0, "finished_at": 0.0,
}


def restart_state() -> dict:
    """给界面看的重启进度。没在重启时也有值（running=False）。"""
    with _restart_lock:
        return dict(_restart_state)


def begin_restart() -> dict:
    """发起一次重启，立刻返回；真正的活儿在后台线程里。

    正在重启时重复点只认第一次，不会排队第二次。
    """
    with _restart_lock:
        if _restart_state["running"]:
            return {"restarting": True, "already": True,
                    "message": _restart_state.get("message") or "后端正在重启"}
        _restart_state.update({
            "running": True, "phase": "stopping", "message": "正在停旧的后端…",
            "ok": None, "started_at": time.time(), "finished_at": 0.0, "result": None,
        })
    threading.Thread(target=_restart_worker, name="backend-restart", daemon=True).start()
    return {"restarting": True, "already": False, "message": "正在停旧的后端…"}


def _restart_worker() -> None:
    def note(phase: str, message: str) -> None:
        with _restart_lock:
            _restart_state.update({"phase": phase, "message": message})

    try:
        result = restart_webui(note=note)
    except Exception as exc:                       # noqa: BLE001 - 线程不能悄悄死掉
        result = {"ok": False, "reason": f"重启时出错：{exc}"}
    ok = bool(result.get("ok"))
    with _restart_lock:
        _restart_state.update({
            "running": False, "ok": ok,
            "phase": "done" if ok else "failed",
            "message": "后端已就绪" if ok else (result.get("reason") or "重启没成功"),
            "finished_at": time.time(), "result": result,
        })


def backend_pids() -> list[int]:
    """当前握着后端端口的进程号。

    不用 data\\logs\\webui.pid 当主依据：A1111 自己会 spawn 子进程，真正监听的是
    子进程（README 记过这个坑），而且后端也可能是别的入口拉起来的。
    """
    if comfy_compat.enabled():
        owned = _backend_process
        return [owned.pid] if owned and owned.poll() is None else []
    found = _backend_listeners()
    return sorted({int(pid) for pids in found.values() for pid in pids})


def _kill_process_tree(pid: int) -> None:
    """先 taskkill 整棵树；沙箱/权限拒绝时再用 PowerShell 补一次。"""
    try:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                       capture_output=True, timeout=30, check=False,
                       creationflags=_CREATE_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        pass
    if process_alive(pid):
        _run(["powershell", "-NoProfile", "-Command",
              f"$p = Get-Process -Id {int(pid)} -ErrorAction SilentlyContinue; "
              f"if ($p) {{ $p | Stop-Process -Force }}"], timeout=15)


def _owned_comfy_orphans(scratch: Path, port: int, pid_file: Path | None = None) -> set[int]:
    """客户端重启后，用本实例生成的配置路径识别遗留的 ComfyUI。"""
    candidates = {int(pid) for pids in detect.listening_pids([port]).values() for pid in pids}
    if pid_file:
        try:
            candidates.add(int(pid_file.read_text(encoding="ascii").strip()))
        except (OSError, ValueError):
            pass
    config = scratch / "model-paths.yaml"
    main = _comfy_root() / "ComfyUI" / "main.py"
    owned = set()
    for pid in candidates:
        try:
            args = [arg.strip('"') for arg in shlex.split(process_commandline(pid), posix=False)]
            config_path = args[args.index("--extra-model-paths-config") + 1]
            if (Path(args[0]).name.casefold() in {"python.exe", "pythonw.exe"}
                    and args[args.index("--port") + 1] == str(port)
                    and Path(args[2]).resolve() == main.resolve()
                    and Path(config_path).resolve() == config.resolve()):
                owned.add(pid)
        except (IndexError, OSError, ValueError):
            continue
    return owned


def _stop_owned_process(owned, orphan_pids, timeout: float) -> dict:
    linked = owned is not None and owned.poll() is None
    targets = {owned.pid} if linked else orphan_pids()
    for pid in sorted(targets):
        _kill_process_tree(pid)
    try:
        if linked:
            owned.wait(timeout=timeout)
        else:
            deadline = time.monotonic() + timeout
            while targets and orphan_pids() & targets:
                if time.monotonic() >= deadline:
                    raise subprocess.TimeoutExpired("ComfyUI", timeout)
                time.sleep(0.2)
    except subprocess.TimeoutExpired:
        return {"stopped": False, "blocked": True, "pids": sorted(targets),
                "reason": "本实例的后端尚未退出，请稍后重试"}
    return {"stopped": True, "pids": sorted(targets)}


def _stop_owned_backend(timeout: float) -> dict:
    pid_file = LOGS_DIR / "webui.pid"
    def orphans():
        return (_owned_comfy_orphans(LOGS_DIR / "comfy-runtime", comfy_compat.port(), pid_file)
                if comfy_compat.enabled() else set())
    result = _stop_owned_process(_backend_process, orphans, timeout)
    if result["stopped"] and result["pids"]:
        pid_file.unlink(missing_ok=True)
    return result


def stop_backend_for_exit() -> dict:
    global _client_exiting
    if not _backend_lifecycle_lock.acquire(timeout=0.5):
        return {"stopped": False, "reason": "后端正在启动或重启，请稍后再退出"}
    try:
        _client_exiting = True
        result = _stop_owned_backend(8.0)
        if result["stopped"] and comfy_compat.enabled():
            workspace = _stop_owned_process(
                _workspace_process,
                lambda: _owned_comfy_orphans(COMFY_WORKSPACE_DIR, comfy_workspace_port()), 8.0)
            result = {**workspace, "pids": result["pids"] + workspace["pids"]}
        if not result["stopped"]:
            _client_exiting = False
        return result
    except Exception:
        _client_exiting = False
        raise
    finally:
        _backend_lifecycle_lock.release()


def stop_webui(timeout: float = 30.0) -> dict:
    with _backend_lifecycle_lock:
        return _stop_webui(timeout)


def _stop_webui(timeout: float = 30.0) -> dict:
    """停掉后端，连带它的子进程。找不到就当作已经停了。

    只动「进程名里带 python」的目标 —— 端口被别的程序占着时宁可报错，
    也不能顺手把它杀了。
    """
    if comfy_compat.enabled():
        result = _stop_owned_backend(timeout)
        if not result["pids"] and port_open():
            return {"stopped": False, "blocked": True, "pids": [], "reason": "监听端口的 ComfyUI 由外部启动"}
        return result
    listeners = _backend_listeners()
    pids = {int(pid) for values in listeners.values() for pid in values}
    pid_file = LOGS_DIR / "webui.pid"
    try:
        ours = int(pid_file.read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        ours = 0
    if ours and ours not in pids:
        pids.add(ours)
    if not pids:
        pid_file.unlink(missing_ok=True)
        return {"stopped": False, "reason": "后端没在运行", "pids": []}

    targets: list[int] = []
    refused: list[dict] = []
    for pid in sorted(pids):
        name = process_name(pid)
        if not name:
            continue                              # 进程早没了，只是 pid 文件还留着
        if "python" in name.lower():
            targets.append(pid)
        else:
            refused.append({"pid": pid, "name": name})
    if not targets:
        who = refused[0]["name"] if refused else "别的程序"
        return {"stopped": False, "blocked": True, "refused": refused,
                "reason": f"端口 {WEBUI_PORT} 被 {who} 占着，没敢动它"}

    for pid in targets:
        _kill_process_tree(pid)
    deadline = time.time() + max(1.0, timeout)
    target_ports = {int(port) for port, values in listeners.items()
                    if values and (targets or port == str(WEBUI_PORT))}
    while time.time() < deadline:
        if not any(port_open(port) for port in target_ports):
            pid_file.unlink(missing_ok=True)
            return {"stopped": True, "pids": targets, "refused": refused,
                    "ports": sorted(target_ports)}
        time.sleep(0.5)
    return {"stopped": False, "pids": targets, "refused": refused,
            "ports": sorted(target_ports),
            "reason": f"结束了 pid {targets}，但端口 {sorted(target_ports)} 还没释放"}


def _graceful_restart(note, wait_down: float = 40.0) -> bool:
    """让 A1111 自己重启。成功 = 端口真的下去过（老后端没这接口时会一直开着）。"""
    if not a1111.is_alive(2.0):
        return False
    note("stopping", "正在让后端自己重启…")
    try:
        a1111.server_restart()
    except a1111.ApiError:
        return False
    deadline = time.time() + wait_down
    while time.time() < deadline:
        if not port_open():
            return True
        time.sleep(0.5)
    return False


_redirector_cache: dict = {}


def python_is_redirector(py) -> bool:
    """这个 python.exe 是不是「转发壳」（venv 里常见：真解释器是它拉起的子进程）。

    为什么要问这个：A1111 自带的 server-restart 是用
    `os.execl(sys.executable, sys.executable, *sys.argv)` 重启的。转发壳上这条会坏 ——
    壳把 argv 原样转给真解释器，真解释器就把「壳自己的路径」当成脚本去开，
    报一句 `can't open file ...venv\\Scripts\\python.exe` 然后退出，后端再也起不来
    （2026-10-04 在这台机器上实测：本机 A1111 的 venv 就是转发壳）。
    所以这种环境不走优雅重启，直接硬停再拉起。

    判据就是直接试一次：起个一次性进程打印自己的 pid，和 Popen 给的 pid 不一样
    就是壳。结果按路径缓存 —— 一次重启只探一遍。
    """
    key = str(py)
    if key in _redirector_cache:
        return _redirector_cache[key]
    redirector = False
    try:
        proc = subprocess.Popen([key, "-c", "import os; print(os.getpid())"],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                creationflags=_CREATE_NO_WINDOW)
        out, _ = proc.communicate(timeout=30)
        redirector = int(out.decode("ascii", "replace").strip()) != proc.pid
    except (OSError, ValueError, subprocess.TimeoutExpired):
        redirector = False                          # 探不出来就当正常，还能靠兜底
    _redirector_cache[key] = redirector
    return redirector


def restart_webui(note=None, ready_timeout: float = 300.0) -> dict:
    with _backend_lifecycle_lock:
        return _restart_webui(note, ready_timeout)


def _restart_webui(note=None, ready_timeout: float = 300.0) -> dict:
    """重启后端。整个过程一两分钟，调用方要放在后台线程里跑。

    后端没在跑的时候重启 = 启动（点「重启」时后端是死的也很常见）。
    """
    if _client_exiting:
        return {"ok": False, "reason": "客户端正在退出"}
    note = note or (lambda phase, message: None)

    if not comfy_compat.enabled() and not python_is_redirector(A1111_PY) and _graceful_restart(note):
        note("loading", "后端已自己重启，正在等它加载完…")
        if wait_ready(timeout=min(ready_timeout, 180.0)):
            return {"ok": True, "mode": "graceful", "ready": True}
        # 它自己没回来（扩展报错、端口没抢回来…）：别把后端留在死状态，走兜底
        note("starting", "它自己没起来，正在按「停掉再拉起」兜底…")

    stop = stop_webui()
    if stop.get("blocked"):
        return {"ok": False, "mode": "stop", "stop": stop,
                "reason": stop.get("reason") or "旧的后端没能停下来"}
    if not stop.get("stopped") and port_open():
        return {"ok": False, "mode": "stop", "stop": stop,
                "reason": stop.get("reason") or "旧的后端没能停下来"}

    note("starting", "旧进程已停，正在拉起后端…")
    started = start_webui()
    if not started.get("started"):
        return {"ok": False, "mode": "hard", "stop": stop, "start": started,
                "reason": started.get("reason") or "后端没拉起来"}
    note("loading", "后端进程已起，正在等它加载完（冷启动约 1 分钟）…")
    if wait_ready(timeout=ready_timeout):
        return {"ok": True, "mode": "hard", "ready": True, "pid": started.get("pid"),
                "stopped": stop.get("pids") or []}
    return {"ok": False, "mode": "hard", "ready": False, "pid": started.get("pid"),
            "reason": "后端进程起来了但一直没就绪，看看 data\\logs\\webui.log"}


def _run(cmd: list[str], timeout: float = 10.0, encoding: str = "utf-8") -> str:
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout, check=False,
                              creationflags=_CREATE_NO_WINDOW)
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return ""
    return proc.stdout.decode(encoding, "replace").strip()


def gpu_status() -> dict:
    """读显卡状态。nvidia-smi 不在或失败时返回 available=False。"""
    raw = _run([
        "nvidia-smi",
        "--query-gpu=name,memory.used,memory.total,utilization.gpu,temperature.gpu",
        "--format=csv,noheader,nounits",
    ])
    if not raw:
        return {"available": False}
    first = raw.splitlines()[0]
    parts = [p.strip() for p in first.split(",")]
    if len(parts) < 5:
        return {"available": False}
    try:
        used, total = float(parts[1]), float(parts[2])
        free = total - used
        return {
            "available": True,
            "name": parts[0],
            "vram_used_mb": int(used),
            "vram_total_mb": int(total),
            "vram_free_mb": int(free),
            "vram_percent": round(used / total * 100) if total else 0,
            "util_percent": int(float(parts[3])),
            "temp_c": int(float(parts[4])),
            "tight": free < 2500,
        }
    except ValueError:
        return {"available": False}


def gpu_processes() -> list[dict]:
    """当前占用显卡的计算进程。"""
    raw = _run([
        "nvidia-smi",
        "--query-compute-apps=pid,process_name,used_memory",
        "--format=csv,noheader,nounits",
    ])
    out = []
    for line in raw.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 3:
            try:
                out.append({"pid": int(parts[0]), "name": parts[1].split("\\")[-1],
                            "vram_mb": int(float(parts[2]))})
            except ValueError:
                continue
    return out


def emergency_stop_memory() -> dict:
    """中断未释放提交量时只停本机已确认归属的 A1111；不启动替代进程。

    不等 GPU 互斥（生成请求可能正卡在其中），也不信任过期 pid 文件。
    端口与 pid 文件仅提供候选，命令行必须同时匹配本后端目录和 launch.py。
    """
    if WEBUI_HOST not in {"127.0.0.1", "localhost", "::1"}:
        return {"stopped": False, "reason": "远端后端不执行紧急停止"}
    if not _backend_lifecycle_lock.acquire(blocking=False):
        return {"stopped": False, "reason": "后端生命周期操作进行中"}
    try:
        if comfy_compat.enabled():
            return _stop_webui(10)
        found = detect.listening_pids([WEBUI_PORT])
        candidates = {int(pid) for pids in found.values() for pid in pids}
        try:
            candidates.add(int((LOGS_DIR / "webui.pid").read_text().strip()))
        except (OSError, ValueError):
            pass
        root = str(A1111_DIR).replace("/", "\\").lower().rstrip("\\") + "\\"
        stopped = []
        for pid in sorted(candidates):
            command = process_commandline(pid).replace("/", "\\").lower()
            if root not in command or "launch.py" not in command or "python" not in process_name(pid).lower():
                continue
            _kill_process_tree(pid)
            if not process_alive(pid):
                stopped.append(pid)
        return {"stopped": bool(stopped), "pids": stopped,
                "reason": "已停止内存保护触发的本机后端；队列保持暂停" if stopped
                          else "未确认可停止的本机后端进程"}
    finally:
        _backend_lifecycle_lock.release()


def process_alive(pid: int) -> bool:
    """判断进程是否还在。

    这台机器的受限账户下 `tasklist` 会返回「拒绝访问」，所以优先走 PowerShell
    的 Get-Process（实测可用），tasklist 只作为兜底。
    """
    if not pid:
        return False
    out = _run(["powershell", "-NoProfile", "-Command",
                f"if (Get-Process -Id {pid} -ErrorAction SilentlyContinue) {{ 'alive' }}"], timeout=15)
    if "alive" in out:
        return True
    if out:
        return False
    raw = _run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], encoding="gbk")
    return str(pid) in raw


def process_name(pid: int) -> str:
    """取进程名。取不到返回空串。"""
    if not pid:
        return ""
    out = _run(["powershell", "-NoProfile", "-Command",
                f"$p = Get-Process -Id {pid} -ErrorAction SilentlyContinue; if ($p) {{ $p.ProcessName }}"],
               timeout=15)
    return out.strip()


def process_commandline(pid: int) -> str:
    """取进程命令行；相邻端口清理只针对明确的 launch.py A1111。"""
    if not pid:
        return ""
    out = _run(["powershell", "-NoProfile", "-Command",
                f"$p = Get-CimInstance Win32_Process -Filter 'ProcessId = {int(pid)}' "
                f"-ErrorAction SilentlyContinue; if ($p) {{ $p.CommandLine }}"],
               timeout=15)
    return out.strip()


def training_status() -> dict:
    """训练状态 -> {"running": [...], "stale": [...]}。

    只看「PID 存在」会误报 —— 训练进程退出后 PID 会被系统回收给别的进程
    （实测遇到一个 pid 文件指向 msedge，界面就一直喊着「训练中」）。所以两道关：
      1. 训练日志还在更新（10 分钟内有写入）—— kohya 每步都写日志，最可靠；
      2. 进程名是 python —— 不是的话就是 PID 被复用了。
    先查日志（只读文件时间，几乎零成本），过了这关才去查进程（要起 PowerShell）。
    """
    cached = _train_cache.get("data")
    if cached is not None and time.time() - _train_cache.get("at", 0) < 10:
        return cached

    running: list[dict] = []
    stale: list[str] = []
    if OUT_DIR.exists():
        for pid_file in sorted(OUT_DIR.glob("*.pid")):
            try:
                pid = int(pid_file.read_text(encoding="ascii").strip())
            except (ValueError, OSError):
                continue
            # 日志：优先 kohya 的 output\logs\<名字>.log，其次 out\<名字>.out.log
            short = pid_file.stem[len("train_"):] if pid_file.stem.startswith("train_") else pid_file.stem
            log_age = None
            for candidate in (TRAIN_LOG_DIR / f"{short}.log", OUT_DIR / f"{pid_file.stem}.out.log"):
                try:
                    if candidate.exists():
                        log_age = time.time() - candidate.stat().st_mtime
                        break
                except OSError:
                    continue
            if log_age is not None and log_age > 600:
                stale.append(f"{pid_file.stem}（日志 {int(log_age / 60)} 分钟没更新）")
                continue

            name = process_name(pid)
            if "python" not in name.lower():
                stale.append(f"{pid_file.stem}（pid {pid} 现在是 {name or '空的'}，号被回收了）")
                continue
            running.append({"pid": pid, "name": pid_file.stem,
                            "log_age_s": int(log_age) if log_age is not None else None})

    result = {"running": running, "stale": stale}
    _train_cache.update({"at": time.time(), "data": result})
    return result


def training_jobs() -> list[dict]:
    """只返回真的在跑的训练（给自检脚本用）。"""
    return training_status()["running"]


def status(ready_timeout: float = 2.0) -> dict:
    """给界面用的整体状态快照。"""
    alive = port_open() and a1111.is_alive(ready_timeout)
    info: dict = {
        "webui": {
            "port_open": port_open(),
            "api_alive": alive,
            "port": comfy_compat.port() if comfy_compat.enabled() else WEBUI_PORT,
            "dir": str(A1111_DIR),
        },
        # 后端是怎么找到的、用的是哪套 API —— 换机器出问题时先看这里
        "backend": {
            "kind": BACKEND_KIND,
            "api": BACKEND_API,
            "source": BACKEND_SOURCE,
            "dir": str(A1111_DIR),
            "python": str(A1111_PY),
            "python_exists": A1111_PY.is_file(),
            "args": list(WEBUI_ARGS),
            "note": BACKEND_NOTE,
        },
        "gpu": gpu_status(),
        "gpu_processes": gpu_processes(),
        "training": training_status()["running"],
        "training_stale": training_status()["stale"],
        "busy": False,
    }
    if comfy_compat.enabled():
        root = _comfy_root()
        python = root / "python_embeded" / "python.exe"
        info["webui"]["dir"] = str(root)
        info["backend"].update(kind="comfyui", api="comfyui", source="migration-test",
                               dir=str(root), python=str(python), python_exists=python.is_file(), args=[])
    if alive:
        try:
            mem = a1111.memory()
            info["webui"]["ram"] = mem.get("ram", {})
            info["webui"]["torch_ram"] = mem.get("torch_ram", {})
        except a1111.ApiError:
            pass
        try:
            prog = a1111.progress(skip_current_image=True)
            state = prog.get("state") or {}
            info["busy"] = bool(state.get("job_count")) and float(prog.get("progress") or 0) < 1.0
            info["progress"] = prog.get("progress")
        except a1111.ApiError:
            pass
    return info
