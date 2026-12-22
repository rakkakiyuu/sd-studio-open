"""Handles client self-update by checking, downloading, verifying against the manifest sha256 before writing anything, backing up the whole client excluding data for automatic rollback, installing only on explicit user action, preserving data, and restarting through the launcher, with manifests from local paths or http(s) URLs."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

import client_version
import release_files

MANIFEST_NAME = "manifest.json"
CHECK_TTL = 300.0            # Do not repeat requests from the same source within 5 minutes.
MAX_MANIFEST_BYTES = 1024 * 1024
LEGACY_PRODUCT = "sd-studio"  # Version 1.7.51 manifests lacked product, so identify by this product.
LEGACY_CHANNEL = "stable"
_check_cache: dict = {}


class UpdateError(Exception):
    """Raise an error with a Chinese message that can be shown directly to users."""


# Version comparison.

def parse_version(text) -> tuple:
    """Split a version like 1.2.3 into (1, 2, 3), treating unparseable parts as 0 without raising."""
    parts = []
    for chunk in str(text or "").strip().lstrip("vV").split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def is_newer(remote, local) -> bool:
    return parse_version(remote) > parse_version(local)


# Manifest identity verification

def _client_product() -> str:
    return str(getattr(client_version, "PRODUCT_ID", "") or LEGACY_PRODUCT)


def _client_api() -> int:
    """Report the API version supported by this client, remaining incompatible when the manifest api version exceeds it."""
    try:
        return int(getattr(client_version, "API_VERSION", 1) or 1)
    except (TypeError, ValueError):
        return 1


def local_public_version(current: str = "") -> str:
    """Returns the public version shown externally and falls back to the internal number when undefined."""
    return str(getattr(client_version, "PUBLIC_VERSION", "") or current or "")


def manifest_meta(manifest: dict) -> dict:
    """Normalize old and new manifest generations, treating missing fields as the 1.7.51 format, and keep version internal while public_version is display-only without overwriting each other."""
    data = manifest if isinstance(manifest, dict) else {}
    version = str(data.get("version") or "").strip()
    build = str(data.get("build_version") or "").strip()
    public = str(data.get("public_version") or "").strip()
    channel = str(data.get("channel") or "").strip()
    product = str(data.get("product") or "").strip()
    legacy = not any(str(data.get(key) or "").strip()
                     for key in ("public_version", "channel", "product", "build_version"))
    return {"version": version,
            "build_version": build or version,
            "public_version": public or version,
            "channel": channel or LEGACY_CHANNEL,
            "product": product or LEGACY_PRODUCT,
            "legacy": legacy}


def validate_manifest(manifest: dict) -> dict:
    """Validate manifest identity and return normalized fields or raise UpdateError for wrong product, kind, conflicting build_version and version, or incompatible API while allowing legacy manifests missing optional fields."""
    if not isinstance(manifest, dict):
        raise UpdateError("manifest 不是 JSON 对象")
    meta = manifest_meta(manifest)
    if not meta["version"]:
        raise UpdateError("manifest 里没有 version 字段，这是个给客户端用的发布清单吗？")
    kind = str(manifest.get("kind") or "").strip()
    if kind and kind != "sd-client":
        raise UpdateError(f"这个 manifest 是给 {kind} 用的，不是客户端")
    if not meta["legacy"]:
        if kind != 'sd-client' or not manifest.get('product'):
            raise UpdateError('新版发布清单必须明确标识 sd-client 和产品身份')
        if not all(re.fullmatch(r'\d+\.\d+\.\d+', meta[key]) for key in ['version','build_version']):
            raise UpdateError('version/build_version 必须是内部构建号；公开 Beta 名称不能用于升级比较')
        if meta['channel'] not in ['stable','beta']:
            raise UpdateError('此发布通道不是公开 stable/beta，拒绝混入内部更新')
    package_name = urllib.parse.urlsplit(str(manifest.get('file') or '')).path.lower()
    if package_name.endswith(('.exe','.apk')):
        raise UpdateError('客户端更新器只接受 ZIP；EXE 安装器需要直接运行，APK 由安卓端安装')
    if meta["product"] != _client_product():
        raise UpdateError(
            f"这个更新包属于 {meta['product']}，不是 {_client_product()}，拒绝安装")
    if parse_version(meta["build_version"]) != parse_version(meta["version"]):
        raise UpdateError(
            f"manifest 的 build_version（{meta['build_version']}）"
            f"和 version（{meta['version']}）对不上，拒绝使用")
    api_text = manifest.get("api")
    if api_text not in (None, ""):
        try:
            remote_api = int(api_text)
        except (TypeError, ValueError) as exc:
            raise UpdateError(f"manifest 的 api 不是整数：{api_text}") from exc
        if remote_api > _client_api():
            raise UpdateError(
                f"这个更新需要接口 v{remote_api}，当前客户端只支持 v{_client_api()}，拒绝安装")
    return meta


# Fetch manifest.

def is_url(source: str) -> bool:
    return str(source or "").strip().lower().startswith(("http://", "https://"))


def _http_get(url: str, timeout: float = 20.0) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "sd-studio-updater"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        try: declared = int(response.headers.get('Content-Length') or 0)
        except ValueError: declared = 0
        if declared > MAX_MANIFEST_BYTES:
            raise UpdateError('更新清单超过 1 MiB，请选择 manifest.json 而不是安装包')
        raw = response.read(MAX_MANIFEST_BYTES + 1)
        if len(raw) > MAX_MANIFEST_BYTES:
            raise UpdateError('更新清单超过 1 MiB，请选择 manifest.json 而不是安装包')
        return raw


def _manifest_url(source: str) -> str:
    text = str(source or "").strip()
    if not text:
        raise UpdateError("没有填更新地址")
    source_path = urllib.parse.urlsplit(text).path.lower()
    if source_path.endswith(('.exe','.zip','.apk')):
        raise UpdateError('更新地址应为 manifest.json；请直接运行 EXE 安装器或在安卓端安装 APK')
    if source_path.endswith(".json"):
        return text
    if not text.endswith("/"):
        text += "/"
    return text + MANIFEST_NAME


def fetch_manifest(source: str, timeout: float = 20.0) -> tuple:
    """Read the manifest and return it with the base address used to resolve relative zip paths."""
    text = str(source or "").strip()
    if not text:
        raise UpdateError("没有填更新地址")
    if is_url(text):
        url = _manifest_url(text)
        try:
            raw = _http_get(url, timeout)
        except urllib.error.HTTPError as exc:
            raise UpdateError(f"更新地址打不开（HTTP {exc.code}）：{url}") from exc
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            raise UpdateError(f"更新地址连不上：{exc}") from exc
        try:
            data = json.loads(raw.decode("utf-8-sig"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise UpdateError(f"manifest 不是合法的 JSON：{exc}") from exc
        base = url.rsplit("/", 1)[0] + "/"
    else:
        path = Path(text)
        if path.is_dir():
            path = path / MANIFEST_NAME
        if not path.is_file():
            raise UpdateError(f"找不到 manifest：{path}")
        try:
            if path.stat().st_size > MAX_MANIFEST_BYTES:
                raise UpdateError('更新清单超过 1 MiB，请选择 manifest.json 而不是安装包')
            with path.open('rb') as handle: raw = handle.read(MAX_MANIFEST_BYTES + 1)
            if len(raw) > MAX_MANIFEST_BYTES or raw.startswith((b'MZ', b'PK')):
                raise UpdateError('这里需要 manifest.json，不能把 EXE/ZIP 安装包当成更新清单')
            data = json.loads(raw.decode('utf-8-sig'))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise UpdateError(f"manifest 读不出来：{exc}") from exc
        base = str(path.parent)
    if not isinstance(data, dict) or not data.get("version"):
        raise UpdateError("manifest 里没有 version 字段，这是个给客户端用的发布清单吗？")
    validate_manifest(data)
    return data, base


def resolve_file(base: str, name: str):
    """Resolves manifest filenames relative to the manifest location while using absolute URLs as-is."""
    name = str(name or "")
    if is_url(name):
        return name
    if is_url(base):
        return urllib.parse.urljoin(base, name)
    return str(Path(base) / name)


# Checks.

def check(source: str, current: str, force: bool = False) -> dict:
    """Check for a new version, returning not configured when source is empty, and compare upgrades only by internal version so higher public labels like 1.0.0-beta.1 are not treated as downgrades."""
    current_public = local_public_version(current)
    if not str(source or "").strip():
        return {"configured": False, "available": False, "current": current,
                "current_public": current_public,
                "error": "", "hint": "还没填更新地址（目录与后端设置里可以填）"}
    key = f"{source}|{current}"
    cached = _check_cache.get(key)
    if cached and not force and time.time() - cached.get("at", 0) < CHECK_TTL:
        return cached["data"]
    try:
        manifest, _base = fetch_manifest(source)
    except UpdateError as exc:
        data = {"configured": True, "available": False, "current": current,
                "current_public": current_public, "error": str(exc)}
    else:
        meta = manifest_meta(manifest)
        remote = meta["version"]
        data = {"configured": True, "available": is_newer(remote, current),
                "current": current, "current_public": current_public,
                "remote": remote,
                "public_version": meta["public_version"],
                "channel": meta["channel"],
                "product": meta["product"],
                "build_version": meta["build_version"],
                "notes": manifest.get("notes") or "",
                "size": manifest.get("size") or 0,
                "created_at": manifest.get("created_at") or "",
                "file": manifest.get("file") or "",
                "sha256": manifest.get("sha256") or "",
                "apk": manifest.get("apk") or {},
                "error": ""}
    _check_cache[key] = {"at": time.time(), "data": data}
    return data


def invalidate_cache() -> None:
    _check_cache.clear()


# Installation.

def _sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _download(target_url: str, dest: Path, timeout: float = 120.0) -> None:
    """Download to a local file using streaming HTTP or direct copy for local paths."""
    if is_url(target_url):
        request = urllib.request.Request(target_url, headers={"User-Agent": "sd-studio-updater"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response, dest.open("wb") as out:
                prefix=response.read(4)
                _require_zip_header(prefix)
                out.write(prefix)
                shutil.copyfileobj(response, out, 1 << 20)
        except urllib.error.HTTPError as exc:
            raise UpdateError(f"下载失败（HTTP {exc.code}）：{target_url}") from exc
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            raise UpdateError(f"下载失败：{exc}") from exc
    else:
        source = Path(target_url)
        if not source.is_file():
            raise UpdateError(f"发布包不在：{source}")
        with source.open('rb') as handle:_require_zip_header(handle.read(4))
        shutil.copyfile(source, dest)

def _require_zip_header(prefix: bytes) -> None:
    if prefix.startswith(b'MZ'):
        raise UpdateError('下载到的不是 ZIP 更新包：文件是 EXE（MZ 头），已拒绝安装')
    if not prefix.startswith(b'PK'):
        raise UpdateError('下载到的不是有效的 ZIP 更新包，已拒绝安装')


def backup_current(client_dir, backup_dir, version: str, keep: int = 3) -> Path:
    """Back up the whole current client excluding data and return the backup file path."""
    client_dir = Path(client_dir)
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = backup_dir / f"client-{version}-{stamp}.zip"
    tmp = target.with_suffix(".zip.tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
        for rel in release_files.included_files(client_dir):
            bundle.write(client_dir / rel, rel.as_posix())
    tmp.replace(target)
    # Keep only the most recent backups so they do not fill the disk.
    old = sorted(backup_dir.glob("client-*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
    for stale in old[max(1, keep):]:
        try:
            stale.unlink()
        except OSError:
            pass
    return target


def _safe_members(bundle: zipfile.ZipFile) -> list:
    """Accepts only normal relative paths and skips absolute paths, parent traversal, and data directories."""
    out = []
    for info in bundle.infolist():
        if info.is_dir():
            continue
        name = info.filename.replace("\\", "/")
        if name.startswith("/") or ":" in name.split("/")[0]:
            continue
        parts = [part for part in name.split("/") if part not in ("", ".")]
        if any(part == ".." for part in parts):
            continue
        if parts and parts[0] == "data":       # Never overwrite the user gallery and certificates.
            continue
        out.append((info, Path(*parts)))
    return out


def install(source: str, manifest: dict, client_dir, data_dir) -> dict:
    """Install a new version from the manifest, returning what was installed and where the backup is, rolling back on error, and blocking downgrades before writing any bytes when the manifest version is lower."""
    client_dir = Path(client_dir)
    data_dir = Path(data_dir)
    meta = validate_manifest(manifest)
    version = meta["version"]
    name = str(manifest.get("file") or "")
    want_sha = str(manifest.get("sha256") or "")
    if not (version and name and want_sha):
        raise UpdateError("manifest 里缺 version / file / sha256，不敢装")
    local_version = _local_version(client_dir)
    if parse_version(version) < parse_version(local_version):
        raise UpdateError(f"拒绝降级安装：清单版本 {version} 低于当前 {local_version}")

    _manifest, base = fetch_manifest(source)
    target = resolve_file(base, name)

    # Place temporary files next to the client directory on the same drive so the final rename is atomic; a system temp directory could fail mid-move across drives.
    package_name = urllib.parse.unquote(urllib.parse.urlsplit(name).path).replace('\\','/').rsplit('/',1)[-1]
    if not package_name or package_name in ['.','..']:
        raise UpdateError('更新包文件名无效')
    tmp_dir = Path(tempfile.mkdtemp(prefix=".update-", dir=str(client_dir.parent)))
    package = tmp_dir / package_name
    try:
        _download(target, package)
        with package.open("rb") as handle:
            header = handle.read(4)
        if header[:2] == b"MZ":
            raise UpdateError("下载到的不是 ZIP 更新包：文件是 EXE（MZ 头），已拒绝安装")
        if not header.startswith(b"PK"):
            raise UpdateError("下载到的不是有效的 ZIP 更新包，已拒绝安装")
        got_sha = _sha256_of(package)
        if got_sha.lower() != want_sha.lower():
            raise UpdateError(f"校验不过：包里是 {got_sha[:16]}…，manifest 写的是 {want_sha[:16]}…")
        want_size = int(manifest.get("size") or 0)
        if want_size and package.stat().st_size != want_size:
            raise UpdateError(f"包大小不对：{package.stat().st_size} ≠ {want_size}")

        try:
            bundle = zipfile.ZipFile(package)
        except (zipfile.BadZipFile, OSError) as exc:
            raise UpdateError(f"更新包不是有效的 ZIP：{exc}") from exc
        with bundle:
            members = _safe_members(bundle)
            if not members:
                raise UpdateError("包里一个文件都没有")
            backup = backup_current(client_dir, data_dir / "backup", _local_version(client_dir))
            try:
                for info, rel in members:
                    dest = client_dir / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with bundle.open(info) as src, dest.open("wb") as out:
                        shutil.copyfileobj(src, out, 1 << 20)
            except (OSError, zipfile.BadZipFile) as exc:
                # If overwrite fails midway, restore the backup just made.
                restore(backup, client_dir)
                raise UpdateError(f"覆盖失败，已经回滚：{exc}") from exc
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    return {"ok": True, "installed": version, "files": len(members),
            "backup": str(backup), "restart_required": True}


def restore(backup_path, client_dir) -> int:
    """Restore a backup into the client directory for rollback and return the number of restored files."""
    client_dir = Path(client_dir)
    count = 0
    with zipfile.ZipFile(Path(backup_path)) as bundle:
        for info, rel in _safe_members(bundle):
            dest = client_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(info) as src, dest.open("wb") as out:
                shutil.copyfileobj(src, out, 1 << 20)
            count += 1
    return count


def _local_version(client_dir) -> str:
    """Read the current version number without importing so the updater is not affected by code it is replacing."""
    try:
        text = (Path(client_dir) / "client_version.py").read_text(encoding="utf-8")
    except OSError:
        return "unknown"
    for line in text.splitlines():
        if line.startswith("CLIENT_VERSION"):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return "unknown"
