"""SD 客户端入口。

    python run.py              启动服务并打开浏览器
    python run.py --check      只做环境自检，不启动服务
    python run.py --import     只导入历史出图，然后退出
    python run.py --no-browser 启动服务但不打开浏览器
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

# 这台机器的控制台代码页是 cp932，不强制 UTF-8 的话打印中文会直接抛 UnicodeEncodeError。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent))

import a1111          # noqa: E402
import detect         # noqa: E402
import engine         # noqa: E402
import gallery        # noqa: E402
import resources      # noqa: E402
from paths import (A1111_PY, API_VERSION, BACKEND, BACKEND_SOURCE, CLIENT_DIR, CLIENT_PORT,
                   CLIENT_VERSION, DATA_DIR, DB_PATH, WEB_DIR, ensure_dirs)  # noqa: E402

# 用 --app 模式开独立窗口（没有地址栏和标签页，任务栏里是单独一项）。
# 前四个是系统级安装的位置，后两个是「只给当前用户装」的浏览器 —— 两条都要看，
# 不然换台电脑就可能找不到浏览器而退回普通标签页。
_LOCALAPPDATA = os.environ.get("LOCALAPPDATA", "")
_BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]
if _LOCALAPPDATA:
    _BROWSERS += [
        os.path.join(_LOCALAPPDATA, "Microsoft", "Edge", "Application", "msedge.exe"),
        os.path.join(_LOCALAPPDATA, "Google", "Chrome", "Application", "chrome.exe"),
    ]


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.6)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def find_browser() -> str | None:
    for candidate in _BROWSERS:
        if Path(candidate).exists():
            return candidate
    return None


def open_client(url: str, app_window: bool = True) -> str:
    """打开客户端界面。优先独立窗口，找不到浏览器就退回默认浏览器。"""
    if app_window:
        exe = find_browser()
        if exe:
            try:
                subprocess.Popen(
                    [exe, f"--app={url}", "--window-size=1500,950"],
                    creationflags=0x00000008 | 0x00000200,   # 脱离当前控制台
                    close_fds=True,
                )
                return f"独立窗口（{Path(exe).stem}）"
            except OSError:
                pass
    webbrowser.open(url)
    return "默认浏览器标签页"


def selfcheck() -> int:
    """不依赖显卡的自检：解释器、Pillow、目录、端口、GPU、训练占用。"""
    ok = True
    print(f"客户端版本  : {CLIENT_VERSION}（接口 {API_VERSION}）")
    print(f"python      : {sys.version.split()[0]}  ({sys.executable})")
    try:
        import PIL
        print(f"Pillow      : {PIL.__version__}")
    except ImportError:
        ok = False
        print("Pillow      : 缺失 —— 缩略图和落盘会不可用")
    print(f"SD 后端     : {detect.brief(BACKEND)}")
    print(f"后端来源    : {BACKEND_SOURCE or '（没找到）'}"
          + ("（改 settings.json 里的 webui_dir 可手动指定）" if not BACKEND.get("root") else ""))
    print(f"前端目录    : {WEB_DIR}  存在={WEB_DIR.exists()}")
    print(f"数据库      : {DB_PATH}")
    print(f"WebUI python: {A1111_PY}  存在={A1111_PY.exists()}")
    if not A1111_PY.exists():
        ok = False
    print(f"后端 {engine.WEBUI_PORT} : port_open={engine.port_open()} api_alive={a1111.is_alive(2.0)}")
    print(f"客户端端口   : {CLIENT_PORT} 被占={port_in_use(CLIENT_PORT)}")
    gpu = engine.gpu_status()
    if gpu.get("available"):
        print(f"GPU         : {gpu['name']} 显存 {gpu['vram_used_mb']}/{gpu['vram_total_mb']} MB "
              f"({gpu['vram_percent']}%) 占用 {gpu['util_percent']}% {gpu['temp_c']}°C")
    else:
        print("GPU         : nvidia-smi 读不到")
    training = engine.training_jobs()
    print(f"训练中      : {training if training else '无'}")
    res = resources.snapshot(force=True)
    print(f"底模        : {len(res['checkpoints'])} 个")
    for ckpt in res["checkpoints"]:
        print(f"              - {ckpt['name']}  {ckpt['size_gb']} GB")
    print(f"LoRA        : {len(res['loras'])} 个")
    for lora in res["loras"]:
        print(f"              - {lora['name']}  {lora['size_mb']} MB")
    print(f"放大算法    : {', '.join(res['upscalers'][:6])}")
    print(f"图库        : {json.dumps(gallery.stats(), ensure_ascii=False)}")
    return 0 if ok else 1


def banner() -> None:
    """中文提示由 Python 打印：.cmd 里只能放 ASCII，见入口文件的注释。"""
    line = "=" * 68
    print(line)
    print(f" SD Studio  v{CLIENT_VERSION}")
    print(f"   程序本体 : {CLIENT_DIR}")
    print(f"   数据/图库: {DATA_DIR}")
    print(f"   界面地址 : http://127.0.0.1:{CLIENT_PORT}")
    print(f"   SD 后端  : {detect.brief(BACKEND)}")
    print()
    print(" 这个控制台窗口不要关 —— 关掉它等于退出客户端。")
    print(" SD 后端会继续留在后台，下次启动就不用再等冷启动。")
    print()
    print(f" 如果独立窗口没有自动弹出来，手动在浏览器打开 http://127.0.0.1:{CLIENT_PORT}")
    print(" 或者改用「启动SD客户端.cmd --tab」走普通浏览器标签页。")
    print(line)
    print()


def main() -> int:
    parser = argparse.ArgumentParser(description="Stable Diffusion 本地客户端")
    parser.add_argument("--port", type=int, default=CLIENT_PORT)
    parser.add_argument("--check", action="store_true", help="只做环境自检")
    parser.add_argument("--import", dest="import_only", action="store_true",
                        help="只导入历史出图后退出")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--tab", action="store_true", help="用普通浏览器标签页打开，而不是独立窗口")
    parser.add_argument("--pause", action="store_true",
                        help="自检结束后等一次回车（双击 .cmd 跑自检时用，免得窗口一闪就没了）")
    args = parser.parse_args()

    ensure_dirs()
    gallery.init_db()

    if args.check:
        code = selfcheck()
        if args.pause:
            try:
                input("\n按回车键关闭…")
            except (EOFError, KeyboardInterrupt):
                pass
        return code

    if args.import_only:
        def show(message: str, i: int, total: int) -> None:
            print(f"\r{message} ({i}/{total})", end="", flush=True)
        stats = gallery.import_history(on_progress=show)
        print(f"\n导入完成：{json.dumps(stats, ensure_ascii=False)}")
        return 0

    if port_in_use(args.port):
        url = f"http://127.0.0.1:{args.port}"
        print(f"端口 {args.port} 上已经有客户端在跑，不重复启动。")
        print(f"直接开界面：{open_client(url, not args.tab)}")
        return 0

    if not args.no_browser:
        url = f"http://127.0.0.1:{args.port}"
        threading.Timer(1.0, lambda: open_client(url, not args.tab)).start()

    banner()
    from server import serve
    from process_record import record_process
    with record_process(DATA_DIR / "logs" / "client.pid"):
        serve(args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
