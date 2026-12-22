"""Package the client into a versioned release zip with checksum and manifest, supporting version bump and release notes flags, output under dist/release with manifest.json describing the latest release for update checks."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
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
    """Lists files to include in the package using rules from release_files.py, shared with self-update backups."""
    return release_files.included_files(CLIENT_DIR, strict=True)


def bump_version(kind: str) -> str:
    """Increment the version in client_version.py by one and return the new version."""
    source = CLIENT_DIR / "client_version.py"
    text = source.read_text(encoding="utf-8")
    match = re.search(r'^CLIENT_VERSION = "(\d+)\.(\d+)\.(\d+)"', text, re.MULTILINE)
    if not match:
        raise SystemExit("Missing CLIENT_VERSION in client_version.py")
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
    print(f"Version updated: {'.'.join(str(p) for p in match.groups())} → {fresh}")
    return fresh


def drop_stale_pyc(source: Path) -> None:
    """Delete the client_version .pyc after editing client_version.py because same-second and same-size edits can keep the stale cached version served."""
    try:
        cached = Path(importlib.util.cache_from_source(str(source)))
        cached.unlink(missing_ok=True)
    except Exception:                     # Catch-all is intentional because undeletable files must not block packaging.
        pass


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_const(root: Path, name: str):
    """Read one constant from client_version.py in the specified client directory without importing it so module caching has no effect."""
    try:
        text = (root / "client_version.py").read_text(encoding="utf-8")
    except OSError:
        return None
    match = re.search(rf'^{name}\s*=\s*"?([\w.\-]+)"?', text, re.MULTILINE)
    return match.group(1) if match else None


def apk_info() -> dict:
    """Returns the latest shell APK version from dist/android/latest.json written by the Android build script."""
    path = CLIENT_DIR / "dist" / "android" / "latest.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def main() -> int:
    parser = argparse.ArgumentParser(description="Package a versioned desktop release")
    parser.add_argument("--bump", choices=("major", "minor", "patch"),
                        help="Increment the version in client_version.py")
    parser.add_argument("--notes", default="", help="Release notes for the manifest")
    parser.add_argument("--out", default="", help="Output directory (default dist/release)")
    parser.add_argument("--client", default="",
                        help="Client directory override for tests")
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
    # Public version, channel, and product identify and validate releases for humans, while version stays internal for update comparisons; old client directories without these constants fall back to the internal number, stable, and sd-studio.
    public_version = read_const(CLIENT_DIR, "PUBLIC_VERSION") or version
    channel = read_const(CLIENT_DIR, "RELEASE_CHANNEL") or "stable"
    product = read_const(CLIENT_DIR, "PRODUCT_ID") or "sd-studio"
    out_dir = Path(args.out) if args.out else (CLIENT_DIR / "dist" / "release")
    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / f"sd-client-{version}.zip"

    files = included_files()
    if not files:
        raise SystemExit("No files collected. Check CLIENT_DIR.")

    # Write to a temporary file then rename so a failure never leaves a seemingly valid partial package.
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
        print(f"Release package: {zip_path}")
        print(f"  Public version {public_version}（{channel}) / Internal version {version}"
              f" / {len(files)} files / {manifest['size'] / 1024 / 1024:.1f} MB")
        print(f"  sha256 {digest[:16]}…")
        print(f"Manifest: {manifest_path}")
        if manifest["apk"].get("versionName"):
            print(f"  Companion wrapper APK: {manifest['apk'].get('versionName')}"
                  f"({manifest['apk'].get('file')})")
        print()
        print("Upload the ZIP and manifest.json together, ")
        print("then set the manifest URL in client settings.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
