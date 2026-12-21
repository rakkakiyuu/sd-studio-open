"""无窗口启动器：双击启动用的 .vbs 之后，真正干活的就是这个文件。

由 pythonw.exe 调起，所以全程不弹控制台窗口。它负责四件事：

  1. 挑一个**能 import PIL 的解释器**。ComfyUI 模式优先使用
     `comfyui\runtime\aux-python`，再回退到探测到的后端 Python、客户端自带 venv
     和系统 Python。系统 Python 常常没装 Pillow，所以排最后。
  2. 判断旧客户端该不该关：正在出图就绝不动它；没任务在跑、而且后台跑的
     是**改过代码之后的旧版本**，才关掉重开。
  3. 启动 HTTP 服务（`run.py --no-browser`），日志写 data\\logs\\client.log。
  4. 开界面：已经有「SD Studio」窗口就把它拉到前面，没有才新开一个 —— 避免
     双击几次就堆出好几个窗口。

命令行（给自己调试用，正常双击不用管）：

    --dry-run     只看它打算怎么做，什么都不改
    --no-window   只重启服务，不开界面
    --restart     不管代码旧不旧，强制重启（没有任务在跑才生效）
    --keep-size   不动界面窗口尺寸（不想让它纠正浏览器记住的大小时用）
"""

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
    """按「最可能能用」排序的解释器候选。

    换台电脑时这里不用改：探测到的 SD 后端自带 python，路径已经算好了。
    """
    out: list = []
    if BACKEND.get("api") == detect.API_COMFY:
        # ComfyUI 辅助环境与主运行时分离，避免复用或扫描旧 A1111 安装。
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
    # 去重但保持顺序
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
    """按系统默认浏览器优先级排列可用 Chromium 浏览器（Chrome / Edge）。"""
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
DETACHED = 0x00000008          # DETACHED_PROCESS：子进程不带控制台窗口
CREATE_NO_WINDOW = 0x08000000


# ------------------------------------------------------------------ 小工具

def log(message: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        with open(LOG, "a", encoding="utf-8") as handle:
            handle.write(f"{stamp}  {message}\n")
    except OSError:
        pass


def resolve_ui_language() -> str:
    """与 portable.py / tray.ps1 一致：优先读 web-ui-language.txt，否则按系统 UI 语言回退。"""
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
    """pythonw 没有控制台，出问题只能靠弹窗。"""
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
    """正在生成/排队的任务。有的话就不重启，免得打断出图。"""
    try:
        return [j for j in http_json("/api/jobs").get("jobs", [])
                if j.get("status") in ("running", "queued")]
    except Exception:                              # noqa: BLE001
        return []


def running_server() -> dict:
    """老版本后端没有 server 字段 —— 那就当成「旧代码」处理。"""
    try:
        info = http_json("/api/status", timeout=8).get("server") or {}
        return info if isinstance(info, dict) else {}
    except Exception:                              # noqa: BLE001
        return {}


def newest_code_mtime() -> float:
    """本目录里最新的 .py 修改时间（启动器自己不算：它不参与服务端逻辑）。"""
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
    """等待本安装的服务释放端口。"""
    if pid not in listening_pids(port):
        return not port_open(port)
    log(f"关掉旧客户端 pid={pid}")
    subprocess.run(["taskkill", "/PID", pid, "/F"], capture_output=True, check=False,
                   creationflags=CREATE_NO_WINDOW)
    deadline = time.time() + wait_seconds
    while time.time() < deadline:
        if not port_open(port):
            return True
        time.sleep(0.5)
    return not port_open(port)


# ------------------------------------------------------------------ 解释器

_interpreter_cache: Path | None = None


def pick_interpreter() -> Path | None:
    """第一个既能跑、又能 import PIL 的解释器。"""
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
            log(f"{candidate.name} 探测失败：{exc}")
            continue
        if probe.returncode == 0:
            _interpreter_cache = candidate
            return candidate
        log(f"{candidate} 能跑但缺 Pillow，跳过")
    return None


# ------------------------------------------------------------------ 界面窗口

_window_icon_handles: tuple[int, int] | None = None


def app_window_icon_handles() -> tuple[int, int] | None:
    """加载任务栏用的大/小图标。

    `--app` 打开的窗口属于 Edge/Chrome，任务栏默认取浏览器自己的图标
    或浏览器缓存里的 favicon。仅替换网页 favicon 不能让已缓存的任务栏
    立即刷新，所以启动器还需要把图标直接设到窗口上。
    """
    global _window_icon_handles
    if _window_icon_handles is not None:
        return _window_icon_handles
    icon_path = HERE / "assets" / "tray.ico"
    if not icon_path.is_file():
        log(f"任务栏图标不存在：{icon_path}")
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
        log(f"加载任务栏图标失败：{exc}")
        return None
    if not big_icon or not small_icon:
        log("加载任务栏图标失败：LoadImageW 返回空")
        return None
    _window_icon_handles = (big_icon, small_icon)
    return _window_icon_handles


def apply_window_icon(hwnd: int) -> bool:
    """把新图标设到 Edge/Chrome 的应用窗口，刷新任务栏与 Alt+Tab 图标。"""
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
        log(f"设置任务栏图标失败：{exc}")
        return False
    return True


def find_app_windows() -> list[int]:
    """只查找当前客户端端口对应的窗口。"""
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
        log(f"枚举窗口失败：{exc}")
    return found


def focus_existing_window() -> bool:
    """把已经开着的界面窗口拉到最前面，成功返回 True。"""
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
            user32.FlashWindow(hwnd, True)         # 前台权限被抢时不硬来，闪任务栏
    except Exception as exc:                       # noqa: BLE001
        log(f"激活窗口失败：{exc}")
        return False
    log(f"界面窗口已存在（hwnd={hwnd}，前台={bool(front)}），不再新开")
    return True


def work_area() -> tuple[int, int, int, int] | None:
    """屏幕可用区域（去掉任务栏），拿不到就返回 None。"""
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
    """界面窗口的目标位置与大小：**刚好放得下 UI**，居中，不铺满屏幕。

    UI 需要的最小宽度：主区 270(左栏) + 330(右栏) + 中间 ≥ 520，加上内边距 ≈ 1180；
    高度：顶栏 + 主体 + 提示词区 ≈ 860。用户要求「刚好能把 UI 展示完全，别太大」
    （2026-09-29）。
    """
    area = work_area()
    if area is None:
        return None
    left, top, right, bottom = area
    width = min(1200, max(900, right - left - 80))      # 默认 1200，小屏再缩
    height = min(880, max(700, bottom - top - 80))
    x = left + max(0, (right - left - width) // 2)
    y = top + max(0, (bottom - top - height) // 2)
    return x, y, width, height


def fit_window(hwnd: int, box: tuple[int, int, int, int]) -> None:
    """窗口明显偏小时才摆到目标尺寸。

    只在比目标小 15% 以上时动手 —— 用户自己调过的尺寸不去顶回去
    （2026-09-28 用户反馈：窗口开出来太小；之前一版是开完就 MoveWindow，
    看起来像被拽了一把，所以这里加了「只在偏小时动一次」的闸）。
    """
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
    log(f"界面窗口偏小（{current_w}×{current_h}）→ 拉到 {width}×{height}")


def watch_window(box: tuple[int, int, int, int], seconds: float = 8.0) -> None:
    """后台守护：开窗初期页面加载完成时若窗口被浏览器缩回旧尺寸，拉回目标尺寸后退出。"""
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
    """为独立应用窗口准备可写的专用配置目录，避免系统默认浏览器配置损坏或锁死安装目录。"""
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
            log(f"浏览器专用目录不可写（{folder}）：{exc}")
    return None


def wait_for_app_window(proc: subprocess.Popen, box: tuple[int, int, int, int] | None,
                        timeout: float = 8.0) -> bool:
    """等待独立应用窗口出现并完成图标与尺寸设置；若进程提前退出且无窗口则立即返回失败以便回退。"""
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
            log(f"启动浏览器失败（{browser.name}）：{exc}")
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
                    log(f"起窗口守护失败：{exc}")
            return f"独立窗口（{browser.stem}）"
        log(f"{browser.name} 未能在超时内打开独立窗口（exit={proc.poll()}），尝试下一个浏览器")
    try:
        os.startfile(url)
        return "系统默认浏览器标签页"
    except OSError:
        import webbrowser
        webbrowser.open(url)
        return "默认浏览器标签页"


def ensure_tray() -> None:
    """顺手把托盘拉起来 —— 已经在跑的那一次会自己退出（tray.ps1 里有单实例锁）。

    为什么放在这里：以前是两个入口，用户得知道「开客户端点这个、要托盘点那个」。
    现在双击任何一个入口都走到这个文件，托盘由它保证，「一个入口」才真的成立。
    托盘是独立的后台进程，客户端重启不会把它带下去，这点和以前一样。
    """
    script = HERE / "tools" / "tray.ps1"
    if not script.is_file():
        return
    try:
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-WindowStyle", "Hidden", "-File", str(script)],
            # 只能用 CREATE_NO_WINDOW，**不能**再加 DETACHED_PROCESS：
            # PowerShell 是控制台程序，拿掉控制台它会启动后立刻退出（实测退出码 0、
            # 脚本一行都不执行、也不报错，很难查）。pythonw 那种 GUI 程序才适合 DETACHED。
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=0x08000000,
            close_fds=True,
        )
        log("已确保托盘在跑")
    except OSError as exc:
        log(f"拉起托盘失败（不影响客户端）：{exc}")


# ------------------------------------------------------------------ 主流程

def start_client(python: Path) -> bool:
    logs = LOG.parent
    logs.mkdir(parents=True, exist_ok=True)
    with (logs / "client.log").open("ab") as out, (logs / "client.err.log").open("ab") as err:
        subprocess.Popen([str(python), str(HERE / "run.py"), "--no-browser"],
                         cwd=str(HERE), stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                         creationflags=CREATE_NO_WINDOW, close_fds=True)
    log(f"已启动服务：{python.name} run.py --no-browser")
    for _ in range(80):                            # 最多等 40 秒
        if port_open(CLIENT_PORT) and owned_listener(running_server()):
            log(f"端口 {CLIENT_PORT} 已就绪")
            return True
        time.sleep(0.5)
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="SD Studio · 无窗口启动器")
    parser.add_argument("--dry-run", action="store_true", help="只报告打算做什么")
    parser.add_argument("--no-window", action="store_true", help="不开界面，只保证服务在跑")
    parser.add_argument("--new-window", action="store_true", help="直接打开本安装的界面")
    parser.add_argument("--restart", action="store_true", help="强制重启（没任务在跑才生效）")
    parser.add_argument("--tray", action="store_true",
                        help="只拉起托盘就退出（开机自启用：不碰客户端、不开窗口）")
    parser.add_argument("--keep-size", action="store_true",
                        help="不动界面窗口尺寸（保持浏览器记住的大小）")
    parser.add_argument("--watch-window", nargs=4, type=int, metavar=("X", "Y", "W", "H"),
                        help="内部用：后台守护窗口尺寸")
    args = parser.parse_args()

    if args.watch_window:
        x, y, width, height = args.watch_window
        watch_window((x, y, width, height))
        return 0

    if args.tray:
        # 开机自启走这条：pythonw（本身没有控制台）→ ensure_tray() 用 CREATE_NO_WINDOW
        # 起 powershell —— 全程没有任何控制台窗口。
        # 别改成「快捷方式直接跑 powershell.exe -WindowStyle Hidden -File tray.ps1」：
        # Windows 11 拿 Windows Terminal 当默认终端时那个隐藏参数不管用，开机会弹黑窗口
        # （2026-09-28 用户报的就是这个）。
        log(f"--- 仅托盘启动 pid={os.getpid()}")
        ensure_tray()
        return 0

    url = f"http://127.0.0.1:{CLIENT_PORT}"
    log(f"--- 启动器启动 dry_run={args.dry_run} no_window={args.no_window} "
        f"restart={args.restart} pid={os.getpid()}")
    python = pick_interpreter()
    if python is None:
        log("找不到能用的解释器：全都没装 Pillow 或不存在")
        tried = "\n".join(f"  · {item}" for item in interpreter_candidates()[:4])
        message_box(launcher_text("no_python", tried=tried, log=LOG))
        return 2
    log(f"解释器：{python}")

    running = port_open(CLIENT_PORT)
    need_restart = False
    reason = ""

    if running:
        info = running_server()
        owned_pid = owned_listener(info)
        if not owned_pid:
            log(f"端口 {CLIENT_PORT} 由其他程序或另一套出图台占用")
            if not args.no_window:
                message_box(launcher_text("port_in_use", port=CLIENT_PORT, log=LOG))
            return 5
        jobs = active_jobs()
        started = info.get("started_at")
        newest = newest_code_mtime()
        if jobs:
            reason = f"有 {len(jobs)} 个任务在跑，不动它"
        elif args.restart:
            need_restart = True
            reason = "强制重启"
        elif not started:
            need_restart = True
            reason = "跑的是没有 server 信息的旧版本"
        elif newest > started + 2:
            need_restart = True
            reason = (f"代码比进程新（{time.strftime('%H:%M:%S', time.localtime(newest))} > "
                      f"{time.strftime('%H:%M:%S', time.localtime(started))}）")
        else:
            reason = "已经是最新的"
    else:
        reason = "端口没人监听"

    log(f"判断：{'重启' if need_restart else '沿用'} —— {reason}")

    if args.dry_run:
        if not args.no_window:
            log(f"[dry-run] 之后会开界面：{url}（已有窗口就只拉到前面）")
        return 0

    if need_restart:
        if not stop_old(CLIENT_PORT, owned_pid):
            log("旧进程没关掉（端口还占着），改成只开界面")
            if not args.no_window and owned_listener(running_server()):
                if not focus_existing_window():
                    log("开界面：" + open_window(url, resize=not args.keep_size))
            return 4

    if not port_open(CLIENT_PORT):
        if not start_client(python):
            log("启动超时：端口一直没起来")
            message_box(launcher_text("startup_failed", log=LOG,
                                      err_log=HERE / "data" / "logs" / "client.err.log"))
            return 3

    if args.no_window:
        log("按要求不开界面")
        return 0

    ensure_tray()
    if args.new_window or not focus_existing_window():
        log("开界面：" + open_window(url, resize=not args.keep_size))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:                              # noqa: BLE001
        log("启动器异常：\n" + traceback.format_exc())
        message_box(launcher_text("launcher_error", log=LOG))
        raise SystemExit(9) from None
