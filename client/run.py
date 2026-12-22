"""Serve as the SD client entry point where run.py starts the service and browser, - -check runs environment checks only, - -import imports historical generations and exits, and - -no-browser starts without opening a browser."""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

# This machine console code page is cp932, and printing Chinese without forcing UTF-8 raises UnicodeEncodeError.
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

# Launch in - -app mode as a standalone window without address bar or tabs and with its own taskbar entry; check the first four system-wide browser paths and the last two per-user paths.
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
    """Opens the client UI in a standalone window when possible and falls back to the default browser when no browser is available."""
    if app_window:
        exe = find_browser()
        if exe:
            try:
                subprocess.Popen(
                    [exe, f"--app={url}", "--window-size=1500,950"],
                    creationflags=0x00000008 | 0x00000200,   # Detach from the current console.
                    close_fds=True,
                )
                return f"Standalone window ({Path(exe).stem})"
            except OSError:
                pass
    webbrowser.open(url)
    return "Default browser tab"


def selfcheck() -> int:
    """Run GPU-independent self-checks covering interpreter, Pillow, directories, ports, GPU, and training usage."""
    ok = True
    print(f"Client version  : {CLIENT_VERSION}(API {API_VERSION}）")
    print(f"python      : {sys.version.split()[0]}  ({sys.executable})")
    try:
        import PIL
        print(f"Pillow      : {PIL.__version__}")
    except ImportError:
        ok = False
        print("Pillow      : missing - thumbnails and saving to disk will be unavailable")
    print(f"SD backend     : {detect.brief(BACKEND)}")
    print(f"Backend source    : {BACKEND_SOURCE or 'not found'}"
          + (" (set webui_dir in settings.json to override)" if not BACKEND.get("root") else ""))
    print(f"Frontend directory    : {WEB_DIR}  exists={WEB_DIR.exists()}")
    print(f"Database      : {DB_PATH}")
    print(f"WebUI python: {A1111_PY}  exists={A1111_PY.exists()}")
    if not A1111_PY.exists():
        ok = False
    print(f"Backend {engine.WEBUI_PORT} : port_open={engine.port_open()} api_alive={a1111.is_alive(2.0)}")
    print(f"Client port   : {CLIENT_PORT} occupied={port_in_use(CLIENT_PORT)}")
    gpu = engine.gpu_status()
    if gpu.get("available"):
        print(f"GPU         : {gpu['name']} VRAM {gpu['vram_used_mb']}/{gpu['vram_total_mb']} MB "
              f"({gpu['vram_percent']}%) used {gpu['util_percent']}% {gpu['temp_c']}°C")
    else:
        print("GPU         : nvidia-smi unavailable")
    training = engine.training_jobs()
    print(f"Training      : {training if training else 'None'}")
    res = resources.snapshot(force=True)
    print(f"Base model        : {len(res['checkpoints'])} total")
    for ckpt in res["checkpoints"]:
        print(f"              - {ckpt['name']}  {ckpt['size_gb']} GB")
    print(f"LoRA        : {len(res['loras'])} total")
    for lora in res["loras"]:
        print(f"              - {lora['name']}  {lora['size_mb']} MB")
    print(f"Upscale algorithm    : {', '.join(res['upscalers'][:6])}")
    print(f"Gallery        : {json.dumps(gallery.stats(), ensure_ascii=False)}")
    return 0 if ok else 1


def banner() -> None:
    """Print Chinese prompts from Python because .cmd files must remain ASCII per the entry file comments."""
    line = "=" * 68
    print(line)
    print(f" SD Studio  v{CLIENT_VERSION}")
    print(f"   Application : {CLIENT_DIR}")
    print(f"   Data/Gallery: {DATA_DIR}")
    print(f"   UI address : http://127.0.0.1:{CLIENT_PORT}")
    print(f"   SD backend  : {detect.brief(BACKEND)}")
    print()
    print(" Do not close this console window - closing it exits the client.")
    print(" The SD backend will remain in the background, so the next launch will not need to wait for a cold start.")
    print()
    print(f" If the standalone window does not pop up automatically, open http://127.0.0.1:{CLIENT_PORT} in the browser.")
    print(" Alternatively, use the --tab option for a regular browser tab.")
    print(line)
    print()


def main() -> int:
    parser = argparse.ArgumentParser(description="Local Stable Diffusion client")
    parser.add_argument("--port", type=int, default=CLIENT_PORT)
    parser.add_argument("--check", action="store_true", help="Check the environment and exit")
    parser.add_argument("--import", dest="import_only", action="store_true",
                        help="Import previous images and exit")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--tab", action="store_true", help="Open a regular browser tab")
    parser.add_argument("--pause", action="store_true",
                        help="Wait for Enter after checking the environment")
    args = parser.parse_args()

    ensure_dirs()
    gallery.init_db()

    if args.check:
        code = selfcheck()
        if args.pause:
            try:
                input("\nPress Enter to close...")
            except (EOFError, KeyboardInterrupt):
                pass
        return code

    if args.import_only:
        def show(message: str, i: int, total: int) -> None:
            print(f"\r{message} ({i}/{total})", end="", flush=True)
        stats = gallery.import_history(on_progress=show)
        print(f"\nImport complete: {json.dumps(stats, ensure_ascii=False)}")
        return 0

    if port_in_use(args.port):
        url = f"http://127.0.0.1:{args.port}"
        print(f"Port {args.port} already has a client running; not starting another instance.")
        print(f"Opening UI directly: {open_client(url, not args.tab)}")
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
