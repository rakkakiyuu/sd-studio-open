"""Windowless launcher run by pythonw after the startup vbs, choosing an interpreter that can import PIL, closing an old client only when no job is running and its code is outdated, starting the HTTP service with logs to data/logs/client.log, and reusing an existing SD Studio window; supports debug flags such as - -dry-run, - -no-window and - -restart."""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.request
import winreg
from ctypes import wintypes
from pathlib import Path

HERE = Path(__file__).resolve().parent

sys.path.insert(0, str(HERE))
import detect  # noqa: E402
from paths import BACKEND, CLIENT_PORT, LOGS_DIR  # noqa: E402

LOCALAPPDATA = Path(os.environ.get("LOCALAPPDATA", r"C:\Users\Default\AppData\Local"))


def interpreter_candidates() -> list:
    """Orders interpreter candidates by likelihood of working, requiring no edits on another machine because the detected SD backend bundled Python path is already computed."""
    out: list = []
    if BACKEND.get("api") == detect.API_COMFY:
        # Keep the ComfyUI helper environment separate from the main runtime to avoid reusing or scanning old A1111 installations.
        override = os.environ.get("SD_STUDIO_COMFY_AUX_PYTHON")
        if override:
            out.append(Path(override))
        aux_root = HERE.parent / "comfyui" / "runtime" / "aux-python" / "Scripts"
        out.extend((aux_root / "pythonw.exe", aux_root / "python.exe"))
    for key in ("pythonw", "python"):
        value = BACKEND.get(key)
        if value:
            out.append(Path(value))
    for rel in ("venv/Scripts/pythonw.exe", "venv/Scripts/python.exe",
                ".venv/Scripts/pythonw.exe", ".venv/Scripts/python.exe"):
        out.append(HERE / rel)
    for name in ("pythonw.exe", "python.exe"):
        out.append(LOCALAPPDATA / "Programs" / "Python" / "Python310" / name)
        out.append(LOCALAPPDATA / "Programs" / "Python" / "Python312" / name)
    # Deduplicate while preserving order.
    seen: set = set()
    unique: list = []
    for item in out:
        key = str(item).lower()
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique

EDGE_BROWSERS = [
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
]
CHROME_BROWSERS = [
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    LOCALAPPDATA / "Google" / "Chrome" / "Application" / "chrome.exe",
]


def ordered_browsers() -> list[Path]:
    """List available Chromium browsers Chrome and Edge in system default browser priority order."""
    prog_id = ""
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice",
        ) as key:
            prog_id = str(winreg.QueryValueEx(key, "ProgId")[0] or "").lower()
    except OSError:
        pass
    groups = (CHROME_BROWSERS, EDGE_BROWSERS) if "chrome" in prog_id else (EDGE_BROWSERS, CHROME_BROWSERS)
    seen: set[str] = set()
    result: list[Path] = []
    for group in groups:
        for candidate in group:
            norm = str(candidate).lower()
            if norm not in seen and candidate.is_file():
                seen.add(norm)
                result.append(candidate)
    return result

LOG = LOGS_DIR / "launcher.log"
WINDOW_TITLE = f"SD Studio · {CLIENT_PORT}"
DETACHED = 0x00000008          # DETACHED_PROCESS runs the child process without a console window.
CREATE_NO_WINDOW = 0x08000000


# Utilities.

def log(message: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        with open(LOG, "a", encoding="utf-8") as handle:
            handle.write(f"{stamp}  {message}\n")
    except OSError:
        pass


def resolve_ui_language() -> str:
    """Match portable.py and tray.ps1 by reading web-ui-language.txt first and falling back to the system UI language."""
    try:
        saved = (HERE / "data" / "web-ui-language.txt").read_text(encoding="utf-8").strip().lower()
    except (OSError, UnicodeError):
        saved = ""
    if saved in ("zh", "ja", "en"):
        return saved
    if os.name == "nt":
        try:
            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
            return {4: "zh", 17: "ja"}.get(lang_id, "en")
        except Exception:                          # noqa: BLE001
            pass
    return "en"


LAUNCHER_MESSAGES: dict[str, dict[str, str]] = {
    "no_python": {
        "zh": (
            "找不到能用的 Python 解释器。\n\n"
            "需要一个装了 Pillow 的 Python。最省事的办法是让它用 SD 后端\n"
            "自带的那一个 —— 客户端没探测到 SD 后端，或者那个后端里没有 python。\n\n"
            "已经找过：\n{tried}\n\n"
            "手动指定：在 data\\settings.json 里填 webui_dir（后端目录）后重启。\n"
            "详细日志：{log}"
        ),
        "ja": (
            "使用できる Python インタープリターが見つかりません。\n\n"
            "Pillow がインストールされた Python が必要です。通常は SD バックエンドに\n"
            "同梱されている Python を使用しますが、バックエンドを検出できないか Python が不足しています。\n\n"
            "検索した場所：\n{tried}\n\n"
            "手動で指定するには、data\\settings.json の webui_dir（バックエンドフォルダー）を設定して再起動してください。\n"
            "詳細ログ：{log}"
        ),
        "en": (
            "No usable Python interpreter was found.\n\n"
            "SD Studio requires a Python installation with Pillow. Normally it uses the Python\n"
            "bundled with the SD backend, but no backend was detected or its Python is missing.\n\n"
            "Checked:\n{tried}\n\n"
            "To set it manually, configure webui_dir in data\\settings.json and restart.\n"
            "Log file: {log}"
        ),
    },
    "port_in_use": {
        "zh": (
            "端口 {port} 已被其他程序或另一套出图台占用。\n"
            "请在本安装目录的 data\\settings.json 中为 client_port 指定另一个端口。\n"
            "详细日志：{log}"
        ),
        "ja": (
            "ポート {port} は別のプログラムまたは別の SD Studio で使用中です。\n"
            "このインストール先の data\\settings.json で client_port に別のポートを指定してください。\n"
            "詳細ログ：{log}"
        ),
        "en": (
            "Port {port} is already in use by another program or another SD Studio instance.\n"
            "Set a different client_port in data\\settings.json in this installation folder.\n"
            "Log file: {log}"
        ),
    },
    "startup_failed": {
        "zh": (
            "客户端没能启动起来。\n\n"
            "多半是依赖或路径问题，看这两个日志：\n{log}\n{err_log}"
        ),
        "ja": (
            "クライアントを起動できませんでした。\n\n"
            "依存関係またはパスの問題が考えられます。次の 2 つのログを確認してください：\n{log}\n{err_log}"
        ),
        "en": (
            "SD Studio client failed to start.\n\n"
            "This is usually caused by missing dependencies or a path issue. Check these two logs:\n{log}\n{err_log}"
        ),
    },
    "launcher_error": {
        "zh": "启动器出错，细节看日志：\n{log}",
        "ja": "ランチャーでエラーが発生しました。詳細はログを確認してください：\n{log}",
        "en": "Launcher error. Check the log for details:\n{log}",
    },
}


def launcher_text(key: str, **params: object) -> str:
    table = LAUNCHER_MESSAGES[key]
    lang = resolve_ui_language()
    return table.get(lang, table["en"]).format(**params)


def message_box(text: str, title: str = "SD Studio") -> None:
    """Show a popup on errors because pythonw has no console."""
    try:
        ctypes.windll.user32.MessageBoxW(None, text, title, 0x40000 | 0x10)  # MB_ICONERROR
    except Exception:                              # noqa: BLE001
        pass


def port_open(port: int, timeout: float = 0.4) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def http_json(path: str, timeout: float = 5.0) -> dict:
    url = f"http://127.0.0.1:{CLIENT_PORT}{path}"
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def active_jobs() -> list:
    """Reports tasks currently generating or queued so restarts are skipped and image generation is not interrupted."""
    try:
        return [j for j in http_json("/api/jobs").get("jobs", [])
                if j.get("status") in ("running", "queued")]
    except Exception:                              # noqa: BLE001
        return []


def running_server() -> dict:
    """Treat old backends without a server field as legacy code."""
    try:
        info = http_json("/api/status", timeout=8).get("server") or {}
        return info if isinstance(info, dict) else {}
    except Exception:                              # noqa: BLE001
        return {}


def newest_code_mtime() -> float:
    """Return the newest .py modification time in this directory, excluding the launcher itself which is not part of server logic."""
    newest = 0.0
    for path in HERE.glob("*.py"):
        if path.name == Path(__file__).name:
            continue
        try:
            newest = max(newest, path.stat().st_mtime)
        except OSError:
            pass
    return newest


def listening_pids(port: int) -> set[str]:
    try:
        out = subprocess.run(["netstat", "-ano"], capture_output=True, text=True,
                             timeout=20, encoding="utf-8", errors="replace",
                             creationflags=CREATE_NO_WINDOW).stdout
    except (OSError, subprocess.TimeoutExpired):
        return set()
    pids = set()
    for line in (out or "").splitlines():
        if f":{port} " in line and "LISTENING" in line:
            parts = line.split()
            if parts:
                pids.add(parts[-1])
    return pids


def owned_listener(info: dict) -> str:
    try:
        pid = (LOGS_DIR / "client.pid").read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return pid if pid.isdecimal() and pid == str(info.get("pid")) else ""


def stop_old(port: int, pid: str, wait_seconds: float = 20.0) -> bool:
    """Wait for the service of this installation to release its port."""
    if pid not in listening_pids(port):
        return not port_open(port)
    log(f"Shutting down old client pid={pid}")
    subprocess.run(["taskkill", "/PID", pid, "/F"], capture_output=True, check=False,
                   creationflags=CREATE_NO_WINDOW)
    deadline = time.time() + wait_seconds
    while time.time() < deadline:
        if not port_open(port):
            return True
        time.sleep(0.5)
    return not port_open(port)


# Interpreter.

_interpreter_cache: Path | None = None


def pick_interpreter() -> Path | None:
    """Returns the first interpreter that can run and import PIL."""
    global _interpreter_cache
    if _interpreter_cache is not None:
        return _interpreter_cache
    for candidate in interpreter_candidates():
        if not candidate.is_file():
            continue
        try:
            probe = subprocess.run([str(candidate), "-c", "import PIL"],
                                   capture_output=True, timeout=60,
                                   creationflags=CREATE_NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired) as exc:
            log(f"{candidate.name} probe failed: {exc}")
            continue
        if probe.returncode == 0:
            _interpreter_cache = candidate
            return candidate
        log(f"{candidate} runs but lacks Pillow; skipping")
    return None


# UI windows.

_window_icon_handles: tuple[int, int] | None = None


def app_window_icon_handles() -> tuple[int, int] | None:
    """Load large and small taskbar icons; for - -app windows owned by Edge or Chrome, set the icon directly on the window because cached taskbar icons do not refresh immediately from favicon changes alone."""
    global _window_icon_handles
    if _window_icon_handles is not None:
        return _window_icon_handles
    icon_path = HERE / "assets" / "tray.ico"
    if not icon_path.is_file():
        log(f"Taskbar icon does not exist: {icon_path}")
        return None
    user32 = ctypes.windll.user32
    IMAGE_ICON, LR_LOADFROMFILE = 1, 0x00000010
    SM_CXICON, SM_CXSMICON = 11, 49
    try:
        big = max(64, int(user32.GetSystemMetrics(SM_CXICON)))
        small = max(32, int(user32.GetSystemMetrics(SM_CXSMICON)))
        load = user32.LoadImageW
        if hasattr(load, "restype"):
            load.restype = ctypes.c_void_p
            load.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, wintypes.UINT,
                             ctypes.c_int, ctypes.c_int, wintypes.UINT]
        big_icon = int(load(None, str(icon_path), IMAGE_ICON, big, big,
                            LR_LOADFROMFILE) or 0)
        small_icon = int(load(None, str(icon_path), IMAGE_ICON, small, small,
                              LR_LOADFROMFILE) or 0)
    except Exception as exc:                       # noqa: BLE001
        log(f"Failed to load taskbar icon: {exc}")
        return None
    if not big_icon or not small_icon:
        log("Failed to load taskbar icon: LoadImageW returned empty")
        return None
    _window_icon_handles = (big_icon, small_icon)
    return _window_icon_handles


def apply_window_icon(hwnd: int) -> bool:
    """Set the new icon on Edge or Chrome app windows and refresh taskbar and Alt+Tab icons."""
    handles = app_window_icon_handles()
    if handles is None:
        return False
    user32 = ctypes.windll.user32
    WM_SETICON, ICON_BIG, ICON_SMALL = 0x0080, 1, 0
    try:
        send = user32.SendMessageW
        if hasattr(send, "argtypes"):
            send.argtypes = [wintypes.HWND, wintypes.UINT,
                             wintypes.WPARAM, wintypes.LPARAM]
            send.restype = wintypes.LPARAM
        send(hwnd, WM_SETICON, ICON_BIG, handles[0])
        send(hwnd, WM_SETICON, ICON_SMALL, handles[1])
    except Exception as exc:                       # noqa: BLE001
        log(f"Failed to set taskbar icon: {exc}")
        return False
    return True


def find_app_windows() -> list[int]:
    """Find only the window corresponding to the current client port."""
    user32 = ctypes.windll.user32
    found: list[int] = []
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length:
            buffer = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buffer, length + 1)
            if buffer.value == WINDOW_TITLE or buffer.value.startswith(WINDOW_TITLE + " - "):
                found.append(hwnd)
        return True

    try:
        user32.EnumWindows(enum_proc(callback), 0)
    except Exception as exc:                       # noqa: BLE001
        log(f"Failed to enumerate windows: {exc}")
    return found


def focus_existing_window() -> bool:
    """Brings an existing UI window to the foreground and returns True on success."""
    user32 = ctypes.windll.user32
    windows = find_app_windows()
    if not windows:
        return False
    hwnd = windows[0]
    try:
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)             # SW_RESTORE
        user32.ShowWindow(hwnd, 5)                 # SW_SHOW
        apply_window_icon(hwnd)
        user32.BringWindowToTop(hwnd)
        front = user32.SetForegroundWindow(hwnd)
        if not front:
            user32.FlashWindow(hwnd, True)         # When foreground permission is taken, do not force it and flash the taskbar instead.
    except Exception as exc:                       # noqa: BLE001
        log(f"Failed to activate window: {exc}")
        return False
    log(f"UI window already exists (hwnd={hwnd}, foreground={bool(front)}), not opening another")
    return True


def work_area() -> tuple[int, int, int, int] | None:
    """Return the usable screen area excluding the taskbar, or None if unavailable."""
    rect = wintypes.RECT()
    SPI_GETWORKAREA = 0x0030
    try:
        ok = ctypes.windll.user32.SystemParametersInfoW(SPI_GETWORKAREA, 0,
                                                        ctypes.byref(rect), 0)
    except Exception:                                  # noqa: BLE001
        return None
    if ok and rect.right > rect.left and rect.bottom > rect.top:
        return rect.left, rect.top, rect.right, rect.bottom
    return None


def target_window_box() -> tuple[int, int, int, int] | None:
    """Target position and size for the UI window, centered and fitted to the full UI at roughly 1180 by 860 minimum dimensions instead of filling the screen."""
    area = work_area()
    if area is None:
        return None
    left, top, right, bottom = area
    width = min(1200, max(900, right - left - 80))      # Default 1200 and shrink further on small screens.
    height = min(880, max(700, bottom - top - 80))
    x = left + max(0, (right - left - width) // 2)
    y = top + max(0, (bottom - top - height) // 2)
    return x, y, width, height


def fit_window(hwnd: int, box: tuple[int, int, int, int]) -> None:
    """Resize the window to the target size only when it is significantly too small, at least 15 percent smaller, so user-adjusted sizes are not overridden."""
    x, y, width, height = box
    rect = wintypes.RECT()
    user32 = ctypes.windll.user32
    apply_window_icon(hwnd)
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return
    current_w, current_h = rect.right - rect.left, rect.bottom - rect.top
    if current_w >= int(width * 0.85) and current_h >= int(height * 0.85):
        return
    SWP_NOZORDER, SWP_NOACTIVATE = 0x0004, 0x0010
    user32.SetWindowPos(hwnd, 0, x, y, width, height, SWP_NOZORDER | SWP_NOACTIVATE)
    log(f"UI window is too small ({current_w}×{current_h}) -> resizing to {width}×{height}")


def watch_window(box: tuple[int, int, int, int], seconds: float = 8.0) -> None:
    """Background guard that restores the target window size and exits once the initial page load is complete if the browser shrinks the window to an old size."""
    deadline = time.time() + seconds if seconds > 0 else None
    idle = 0
    while deadline is None or time.time() < deadline:
        windows = find_app_windows()
        if windows:
            fit_window(windows[0], box)
            idle = 0
        else:
            idle += 1
            if idle > 20:
                return
        time.sleep(0.4)


def app_window_profile_dir(browser: Path) -> Path | None:
    """Prepare a writable dedicated config directory for standalone app windows to avoid corrupting the default browser profile or locking the install directory."""
    leaf = f"{browser.stem.lower()}-{CLIENT_PORT}"
    candidates = [
        LOCALAPPDATA / "SD-Studio" / "AppWindow" / leaf,
        Path(tempfile.gettempdir()) / "SD-Studio-AppWindow" / leaf,
    ]
    for folder in candidates:
        try:
            folder.mkdir(parents=True, exist_ok=True)
            probe = folder / ".write-probe"
            probe.write_bytes(b"1")
            probe.unlink(missing_ok=True)
            return folder
        except OSError as exc:
            log(f"Browser-specific directory is not writable ({folder}）：{exc}")
    return None


def wait_for_app_window(proc: subprocess.Popen, box: tuple[int, int, int, int] | None,
                        timeout: float = 8.0) -> bool:
    """Wait for the standalone app window and finish icon and size setup, returning failure immediately for fallback if the process exits early without a window."""
    deadline = time.time() + timeout
    exited_at: float | None = None
    while time.time() < deadline:
        windows = find_app_windows()
        if windows:
            hwnd = windows[0]
            if box:
                fit_window(hwnd, box)
            else:
                apply_window_icon(hwnd)
            return True
        if proc.poll() is not None:
            if exited_at is None:
                exited_at = time.time()
            elif time.time() - exited_at >= 0.6:
                break
        time.sleep(0.15)
    return False


def open_window(url: str, resize: bool = True) -> str:
    box = target_window_box() if resize else None
    for browser in ordered_browsers():
        profile_dir = app_window_profile_dir(browser)
        if profile_dir is None:
            continue
        args = [
            str(browser),
            f"--user-data-dir={profile_dir}",
            "--no-first-run",
            "--no-default-browser-check",
            f"--app={url}",
        ]
        if box:
            args += [f"--window-size={box[2]},{box[3]}",
                     f"--window-position={box[0]},{box[1]}"]
        else:
            args.append("--window-size=1200,880")
        try:
            proc = subprocess.Popen(
                args,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=DETACHED,
                close_fds=True,
            )
        except OSError as exc:
            log(f"Failed to start browser ({browser.name}）：{exc}")
            continue
        if wait_for_app_window(proc, box, timeout=8.0):
            if box:
                try:
                    subprocess.Popen(
                        [sys.executable, str(Path(__file__)),
                         "--watch-window", *[str(v) for v in box]],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=DETACHED,
                        close_fds=True,
                    )
                except Exception as exc:                # noqa: BLE001
                    log(f"Failed to start window guardian: {exc}")
            return f"standalone window ({browser.stem})"
        log(f"{browser.name} failed to open standalone window within timeout (exit={proc.poll()}), trying next browser")
    try:
        os.startfile(url)
        return "system default browser tab"
    except OSError:
        import webbrowser
        webbrowser.open(url)
        return "default browser tab"


def ensure_tray() -> None:
    """Launch the tray alongside startup since it has a single-instance lock and exits if already running, making any entry point start both the client and tray as one independent background process."""
    script = HERE / "tools" / "tray.ps1"
    if not script.is_file():
        return
    try:
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-WindowStyle", "Hidden", "-File", str(script)],
            # Use only CREATE_NO_WINDOW and never add DETACHED_PROCESS; PowerShell is a console program and exits immediately without running the script or reporting an error when detached, a measured exit code 0 failure, so DETACHED suits GUI programs like pythonw only.
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=0x08000000,
            close_fds=True,
        )
        log("Tray confirmed running")
    except OSError as exc:
        log(f"Failed to launch tray (does not affect client): {exc}")


# Main flow.

def start_client(python: Path) -> bool:
    logs = LOG.parent
    logs.mkdir(parents=True, exist_ok=True)
    with (logs / "client.log").open("ab") as out, (logs / "client.err.log").open("ab") as err:
        subprocess.Popen([str(python), str(HERE / "run.py"), "--no-browser"],
                         cwd=str(HERE), stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                         creationflags=CREATE_NO_WINDOW, close_fds=True)
    log(f"Service started: {python.name} run.py --no-browser")
    for _ in range(80):                            # Wait up to 40 seconds.
        if port_open(CLIENT_PORT) and owned_listener(running_server()):
            log(f"Port {CLIENT_PORT} is ready")
            return True
        time.sleep(0.5)
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="SD Studio · background launcher")
    parser.add_argument("--dry-run", action="store_true", help="Report planned actions only")
    parser.add_argument("--no-window", action="store_true", help="Ensure the service is running without opening a window")
    parser.add_argument("--new-window", action="store_true", help="Open this installation in a new window")
    parser.add_argument("--restart", action="store_true", help="Force a restart when no jobs are active")
    parser.add_argument("--tray", action="store_true",
                        help="Start only the tray at login")
    parser.add_argument("--keep-size", action="store_true",
                        help="Keep the browser window size")
    parser.add_argument("--watch-window", nargs=4, type=int, metavar=("X", "Y", "W", "H"),
                        help="Internal window size monitor")
    args = parser.parse_args()

    if args.watch_window:
        x, y, width, height = args.watch_window
        watch_window((x, y, width, height))
        return 0

    if args.tray:
        # Autostart uses pythonw without a console and ensure_tray starts PowerShell with CREATE_NO_WINDOW so no console window appears; do not change it to a shortcut running powershell.exe with -WindowStyle Hidden -File tray.ps1 because Windows 11 with Windows Terminal ignores the hidden flag and shows a console at boot, as reported on 2026-09-28.
        log(f"--- Tray-only startup pid={os.getpid()}")
        ensure_tray()
        return 0

    url = f"http://127.0.0.1:{CLIENT_PORT}"
    log(f"--- Launcher starting dry_run={args.dry_run} no_window={args.no_window} "
        f"restart={args.restart} pid={os.getpid()}")
    python = pick_interpreter()
    if python is None:
        log("No usable interpreter found: none have Pillow installed or they do not exist")
        tried = "\n".join(f"  · {item}" for item in interpreter_candidates()[:4])
        message_box(launcher_text("no_python", tried=tried, log=LOG))
        return 2
    log(f"Interpreter: {python}")

    running = port_open(CLIENT_PORT)
    need_restart = False
    reason = ""

    if running:
        info = running_server()
        owned_pid = owned_listener(info)
        if not owned_pid:
            log(f"Port {CLIENT_PORT} is in use by another program or another image generation console")
            if not args.no_window:
                message_box(launcher_text("port_in_use", port=CLIENT_PORT, log=LOG))
            return 5
        jobs = active_jobs()
        started = info.get("started_at")
        newest = newest_code_mtime()
        if jobs:
            reason = f"{len(jobs)} active jobs, keeping the service running"
        elif args.restart:
            need_restart = True
            reason = "restart requested"
        elif not started:
            need_restart = True
            reason = "legacy service without server metadata"
        elif newest > started + 2:
            need_restart = True
            reason = (f"code is newer than the running service ({time.strftime('%H:%M:%S', time.localtime(newest))} > "
                      f"{time.strftime('%H:%M:%S', time.localtime(started))})")
        else:
            reason = "already current"
    else:
        reason = "no listener on the port"

    log(f"Decision: {'Restart' if need_restart else 'Reuse'} —— {reason}")

    if args.dry_run:
        if not args.no_window:
            log(f"[dry-run] will open UI afterward: {url}(if a window already exists, just bring it to the front)")
        return 0

    if need_restart:
        if not stop_old(CLIENT_PORT, owned_pid):
            log("Old process was not closed (port still occupied); opening UI only instead")
            if not args.no_window and owned_listener(running_server()):
                if not focus_existing_window():
                    log("Opening UI: " + open_window(url, resize=not args.keep_size))
            return 4

    if not port_open(CLIENT_PORT):
        if not start_client(python):
            log("Startup timed out: port never came up")
            message_box(launcher_text("startup_failed", log=LOG,
                                      err_log=HERE / "data" / "logs" / "client.err.log"))
            return 3

    if args.no_window:
        log("Not opening UI as requested")
        return 0

    ensure_tray()
    if args.new_window or not focus_existing_window():
        log("Opening UI: " + open_window(url, resize=not args.keep_size))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:                              # noqa: BLE001
        log("Launcher exception: \n" + traceback.format_exc())
        message_box(launcher_text("launcher_error", log=LOG))
        raise SystemExit(9) from None
