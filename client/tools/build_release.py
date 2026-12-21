"""把客户端打成一个带版本号和校验和的发布包。

    python tools\\build_release.py                  # 用 client_version.py 里的版本号
    python tools\\build_release.py --bump patch     # 先把 1.0.0 改成 1.0.1 再打包
    python tools\\build_release.py --notes "修了..."  # 写进 manifest 的更新说明

产出（都在 dist\\release\\ 下）：

    sd-client-<版本>.zip    客户端本身（不含 data\\、android-sdk\\、*.bak）
    manifest.json           版本 / 文件名 / sha256 / 大小 / 文件数 / 时间 / 壳 APK 版本

manifest.json 就是「最新版是什么」的答案。把它和 zip 一起放到任何
http(s) 或文件路径能访问的地方（自己的服务器 / 局域网共享 / 网盘直链），
在客户端里填上 manifest 的地址，就能检查更新了（见 update.py）。

为什么用 zip 而不是安装器：客户端是纯 Python + 静态前端，没有要编译的东西，
解压覆盖就是最直白的升级方式；zip 还能直接被 sha256 校验，做回滚也简单
（升级前会把当前版本整包备份到 data\\backup\\）。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
import time
import zipfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLIENT_DIR = HERE.parent
RELEASE_DIR = CLIENT_DIR / "dist" / "release"

sys.path.insert(0, str(CLIENT_DIR))
import client_version                                  # noqa: E402
import release_files                                   # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

def included_files() -> list:
    """要打进包的文件。规则在 release_files.py —— 自更新备份用的是同一份。"""
    return release_files.included_files(CLIENT_DIR, strict=True)


def bump_version(kind: str) -> str:
    """把 client_version.py 里的版本号 +1，返回新版本。"""
    source = CLIENT_DIR / "client_version.py"
    text = source.read_text(encoding="utf-8")
    match = re.search(r'^CLIENT_VERSION = "(\d+)\.(\d+)\.(\d+)"', text, re.MULTILINE)
    if not match:
        raise SystemExit("client_version.py 里找不到 CLIENT_VERSION = \"x.y.z\"")
    major, minor, patch = (int(part) for part in match.groups())
    if kind == "major":
        major, minor, patch = major + 1, 0, 0
    elif kind == "minor":
        minor, patch = minor + 1, 0
    else:
        patch += 1
    fresh = f"{major}.{minor}.{patch}"
    text = text[:match.start()] + f'CLIENT_VERSION = "{fresh}"' + text[match.end():]
    source.write_text(text, encoding="utf-8")
    drop_stale_pyc(source)
    print(f"版本号已更新：{'.'.join(str(p) for p in match.groups())} → {fresh}")
    return fresh


def drop_stale_pyc(source: Path) -> None:
    """改完 client_version.py 要把它那份 .pyc 删掉。

    坑在哪：这个脚本开头就 import 过 client_version（顺手写下 .pyc），而 .pyc 的
    有效性只看「源文件 mtime 的**秒**数 + 字节数」。--bump 只把 "1.1.0" 改成
    "1.1.1" —— 字节数一样、又和上一步落在同一秒里，于是 Python 认为缓存仍然有效，
    重启后的客户端对外报的还是**旧**版本号（2026-10-07 实测：源码写着 1.1.1，
    /api/version 回 1.1.0，删掉 .pyc 才对）。"""
    try:
        cached = Path(importlib.util.cache_from_source(str(source)))
        cached.unlink(missing_ok=True)
    except Exception:                     # noqa: BLE001 - 删不掉也不该挡住打包
        pass


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_const(root: Path, name: str):
    """从指定客户端目录的 client_version.py 里读一个常量（不 import，不受模块缓存影响）。"""
    try:
        text = (root / "client_version.py").read_text(encoding="utf-8")
    except OSError:
        return None
    match = re.search(rf'^{name}\s*=\s*"?([\w.\-]+)"?', text, re.MULTILINE)
    return match.group(1) if match else None


def apk_info() -> dict:
    """壳 APK 的最新版本（dist\\android\\latest.json，由 android\\tools\\build.ps1 写）。"""
    path = CLIENT_DIR / "dist" / "android" / "latest.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def main() -> int:
    parser = argparse.ArgumentParser(description="打一个带版本号的客户端发布包")
    parser.add_argument("--bump", choices=("major", "minor", "patch"),
                        help="先把 client_version.py 的版本号 +1")
    parser.add_argument("--notes", default="", help="这次更新了什么，写进 manifest")
    parser.add_argument("--out", default="", help="输出目录（默认 dist\\release）")
    parser.add_argument("--client", default="",
                        help="客户端目录（默认就是本脚本的上一级；测试时用来指向一个假目录）")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    global CLIENT_DIR
    if args.client:
        CLIENT_DIR = Path(args.client).resolve()

    if args.bump:
        bump_version(args.bump)

    version = read_const(CLIENT_DIR, "CLIENT_VERSION") or client_version.CLIENT_VERSION
    api = int(read_const(CLIENT_DIR, "API_VERSION") or client_version.API_VERSION)
    shell_min = int(read_const(CLIENT_DIR, "SHELL_MIN_VERSION") or client_version.SHELL_MIN_VERSION)
    # 公开版本 / 通道 / 产品是给人看和做身份校验的；version 仍写内部号，
    # 自更新只比 version。旧客户端目录没有这些常量时退回内部号 / stable / sd-studio。
    public_version = read_const(CLIENT_DIR, "PUBLIC_VERSION") or version
    channel = read_const(CLIENT_DIR, "RELEASE_CHANNEL") or "stable"
    product = read_const(CLIENT_DIR, "PRODUCT_ID") or "sd-studio"
    out_dir = Path(args.out) if args.out else (CLIENT_DIR / "dist" / "release")
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / f"sd-client-{version}.zip"

    files = included_files()
    if not files:
        raise SystemExit("一个文件都没收集到，检查 CLIENT_DIR 是不是对的")

    # 先写临时文件再改名：中途失败不会留下一个「看起来正常但其实是半截」的包
    tmp_zip = zip_path.with_suffix(".zip.tmp")
    with zipfile.ZipFile(tmp_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
        for rel in files:
            bundle.write(CLIENT_DIR / rel, rel.as_posix())
    tmp_zip.replace(zip_path)

    digest = sha256_of(zip_path)
    manifest = {
        "kind": "sd-client",
        "product": product,
        "version": version,
        "public_version": public_version,
        "channel": channel,
        "build_version": version,
        "api": api,
        "shell_min": shell_min,
        "file": zip_path.name,
        "sha256": digest,
        "size": zip_path.stat().st_size,
        "files": len(files),
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "notes": args.notes,
        "apk": apk_info(),
    }
    manifest_path = out_dir / "manifest.json"
    tmp_manifest = manifest_path.with_suffix(".json.tmp")
    tmp_manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_manifest.replace(manifest_path)

    if not args.quiet:
        print(f"发布包：{zip_path}")
        print(f"  公开版本 {public_version}（{channel}）/ 内部版本 {version}"
              f" / {len(files)} 个文件 / {manifest['size'] / 1024 / 1024:.1f} MB")
        print(f"  sha256 {digest[:16]}…")
        print(f"清单：{manifest_path}")
        if manifest["apk"].get("versionName"):
            print(f"  配套壳 APK：{manifest['apk'].get('versionName')}"
                  f"（{manifest['apk'].get('file')}）")
        print()
        print("下一步：把 zip 和 manifest.json 一起放到能访问的地方，")
        print("然后在客户端「目录与后端设置」里填 manifest 的地址。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
