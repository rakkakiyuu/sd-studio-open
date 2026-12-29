"""Build standalone SD Studio Setup.exe with online ComfyUI download.

Compiles the native .NET wizard (Bootstrap.cs) and CoreStub.exe, packages only
SD Studio's own application files (no bundled ComfyUI runtime; Setup downloads
the official pinned ComfyUI Windows Portable archive online during install),
and writes Setup.exe with the SDSTUD01 footer and SHA-256 checksum file.

Usage:
  python installer/pack/build_setup.py --sevenzip <sdk>/bin/x64/7zr.exe --out "<output>/SD-Studio-1.0.10-Setup.exe"
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PACK_DIR = Path(__file__).resolve().parent
INSTALLER_DIR = PACK_DIR.parent
REPO_ROOT = INSTALLER_DIR.parent
REVISION = 45

sys.path.insert(0, str(REPO_ROOT / "client"))
import release_files
import client_version

ZIP_LICENSES = ("LZMA-SDK.txt", "tagdb-MIT.txt", "ASSETS.md", "assets.sha256", "THIRD-PARTY.md")

LICENSE_FILES = (
    *ZIP_LICENSES,
    "anima-model-card.txt",
    "anima-model-license.txt",
    "codeformer-model-license.txt",
    "ComfyUI-LICENSE",
    "ill-model-card.txt",
    "Microsoft-VC-License.en.rtf",
    "Microsoft-VC-License.ja.rtf",
    "Microsoft-VC-License.zh.rtf",
    "Microsoft-VC-runtime-files.json",
    "noob-model-card.txt",
    "python_embeded-LICENSE.txt",
)

ROOT_FILES = (
    "LICENSE",
    "Launch SD Studio.vbs",
    "portable.py",
    "installed-product.txt",
    "release-identity.json",
    "Release-Notice.en.txt",
    "Release-Notice.zh.txt",
    "Release-Notice.ja.txt",
)

ZIP_README_FILES = (
    "README.txt",
    "README.zh-CN.txt",
    "README.ja-JP.txt",
)

INSTALLER_FILES = (
    "Agreement-Sources.txt",
    "comfyui-runtime.json",
    "data-modules.json",
    "finish_setup.ps1",
    "StudioShortcut.cs",
    "installer_support.py",
    "model-catalog.json",
    "Release-Notice.en.txt",
    "Release-Notice.ja.txt",
    "Release-Notice.zh.txt",
    "runtime-assets.json",
    "runtime_fetch.py",
    "uninstall-engine-version.txt",
    "uninstall_cleanup.ps1",
)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def compile_wizard(sevenzip: Path, output: Path) -> None:
    framework = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319"
    csc = framework / "csc.exe"
    if not csc.is_file():
        raise SystemExit(f"Missing C# compiler: {csc}")
    assets = REPO_ROOT / "client/assets"
    resources = {
        "SDStudioIcon": assets / "app-icon-512.png",
        "UninstallCleanup": INSTALLER_DIR / "uninstall_cleanup.ps1",
        "DataModules": INSTALLER_DIR / "data-modules.json",
        "RuntimeAssets": INSTALLER_DIR / "runtime-assets.json",
        "ComfyUIRuntime": INSTALLER_DIR / "comfyui-runtime.json",
        "7zr.exe": sevenzip,
        **{f"Notice.{lang}": INSTALLER_DIR / f"Release-Notice.{lang}.txt" for lang in ("en", "zh", "ja")},
    }
    r = subprocess.run(
        [
            str(csc),
            "/nologo",
            "/target:winexe",
            "/platform:x64",
            "/optimize+",
            f"/win32manifest:{INSTALLER_DIR / 'bootstrap.manifest'}",
            f"/win32icon:{assets / 'tray.ico'}",
            f"/out:{output}",
            *(f"/resource:{path},{name}" for name, path in resources.items()),
            *(f"/reference:{framework / (name + '.dll')}" for name in
              ("System.Drawing", "System.Web.Extensions", "System.Windows.Forms")),
            str(INSTALLER_DIR / "Bootstrap.cs"),
            str(INSTALLER_DIR / "InstallerFolderPicker.cs"),
            str(INSTALLER_DIR / "StudioShortcut.cs"),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if r.returncode != 0:
        print(r.stdout)
        raise SystemExit(f"Wizard csc.exe failed with code {r.returncode}")


def compile_core_stub(sevenzip: Path, out_stub: Path) -> None:
    framework = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319"
    csc = framework / "csc.exe"
    version_file = out_stub.parent / "Version.cs"
    version_file.write_text(
        'using System.Reflection; [assembly: AssemblyProduct("SD Studio")] '
        f'[assembly: AssemblyFileVersion("{client_version.PUBLIC_VERSION}.0")] '
        f'[assembly: AssemblyInformationalVersion("{client_version.PUBLIC_VERSION}.0")]',
        encoding="utf-8",
    )
    r = subprocess.run(
        [
            str(csc),
            "/nologo",
            "/target:winexe",
            "/platform:x64",
            "/optimize+",
            f"/out:{out_stub}",
            "/r:System.Web.Extensions.dll",
            f"/resource:{sevenzip},7zr.exe",
            str(PACK_DIR / "CoreStub.cs"),
            str(version_file),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if r.returncode != 0:
        print(r.stdout)
        raise SystemExit(f"CoreStub csc.exe failed with code {r.returncode}")


def write_package(destination: Path, wizard: Path, core: Path | None, metadata: dict) -> str:
    tmp = destination.with_suffix(".exe.tmp")
    core_digest = hashlib.sha256()
    full_digest = hashlib.sha256()
    with tmp.open("wb") as out:
        with wizard.open("rb") as src:
            for block in iter(lambda: src.read(4 << 20), b""):
                out.write(block)
                full_digest.update(block)
        core_offset = out.tell()
        if core is None:
            out.write(b"\0")
            core_digest.update(b"\0")
            full_digest.update(b"\0")
        else:
            with core.open("rb") as src:
                for block in iter(lambda: src.read(4 << 20), b""):
                    out.write(block)
                    core_digest.update(block)
                    full_digest.update(block)
        footer_offset = out.tell()
        package = {
            **metadata,
            "maintenance": core is None,
            "core_offset": core_offset,
            "core_length": footer_offset - core_offset,
            "core_sha256": core_digest.hexdigest(),
        }
        descriptor = json.dumps(package, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        # Keep the footer adjacent to a future aligned Authenticode table.
        descriptor += b" " * (-(footer_offset + len(descriptor)) % 8)
        footer = struct.pack("<8sqi60x", b"SDSTUD01", footer_offset, len(descriptor))
        out.write(descriptor)
        full_digest.update(descriptor)
        out.write(footer)
        full_digest.update(footer)
    tmp.replace(destination)
    return full_digest.hexdigest()


def stage_app_files(stage: Path, apk: Path, uninstall_exe: Path, identity: dict) -> list[dict]:
    staged: dict[str, Path] = {}

    for name in ROOT_FILES:
        staged[name] = REPO_ROOT / name
    for name in INSTALLER_FILES:
        staged[f"installer/{name}"] = INSTALLER_DIR / name
    for name in LICENSE_FILES:
        staged[f"Licenses/{name}"] = REPO_ROOT / "Licenses" / name
    client = REPO_ROOT / "client"
    for rel in release_files.included_files(client, strict=True):
        staged[f"client/{rel.as_posix()}"] = client / rel
    if staged.get(f"client/dist/android/{apk.name}") != apk:
        raise ValueError("APK missing from release files")
    staged["Uninstall.exe"] = uninstall_exe

    # Write installed-build.txt matching identity build_version
    build_txt = stage / "installed-build.txt"
    build_txt.parent.mkdir(parents=True, exist_ok=True)
    build_txt.write_text(str(identity["build_version"]) + "\n", encoding="utf-8")

    entries = [{"path": "installed-build.txt", "size": build_txt.stat().st_size, "sha256": sha256_file(build_txt)}]
    for rel, src in sorted(staged.items()):
        dst = stage / Path(rel)
        copy_file(src, dst)
        entries.append({"path": rel, "size": dst.stat().st_size, "sha256": sha256_file(dst)})

    core_json = stage / "installer" / "core-files.json"
    core_json.parent.mkdir(parents=True, exist_ok=True)
    core_json.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
    return entries


def main() -> int:
    parser = argparse.ArgumentParser(description="Build SD Studio online-ComfyUI Setup.exe")
    parser.add_argument("--out", required=True, help="Output Setup.exe path")
    parser.add_argument("--zip-out", default="", help="Optional release ZIP path (bundles Setup.exe + APK + READMEs)")
    parser.add_argument("--sevenzip", required=True, help="Path to LZMA SDK 26.02 bin/x64/7zr.exe")
    parser.add_argument("--work", default=str(REPO_ROOT / ".mx-work" / "setup-build"), help="Temporary build directory")
    parser.add_argument("--mx", default="5", help="7z compression level (1-9)")
    args = parser.parse_args()

    t0 = time.monotonic()
    out_setup = Path(args.out).resolve()
    sevenzip = Path(args.sevenzip).resolve()
    base = Path(args.work).resolve()
    base.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="setup-", dir=base))
    stage = work / "stage"

    if not sevenzip.is_file():
        raise SystemExit(f"Missing 7zr.exe: {sevenzip}")

    if sha256_file(sevenzip) != "89645457d40b0e6731014a61ee6ebedd22c01a92fc38618480d385461c4347bb":
        raise SystemExit("Expected official LZMA SDK 26.02 x64 7zr.exe")

    stage.mkdir(parents=True, exist_ok=True)
    out_setup.parent.mkdir(parents=True, exist_ok=True)

    identity = read_json(REPO_ROOT / "release-identity.json")
    if (identity["public_version"], identity["build_version"], identity["channel"], identity["api"]) != (
        client_version.PUBLIC_VERSION, client_version.CLIENT_VERSION, client_version.RELEASE_CHANNEL, client_version.API_VERSION
    ):
        raise SystemExit("Desktop release identity mismatch")
    apk_dir = REPO_ROOT / "client/dist/android"
    apk_info = read_json(apk_dir / "latest.json")
    apk = apk_dir / f"sd-shell-{identity['android_version_code']}.apk"
    if not apk.is_file():
        raise SystemExit(f"Missing APK: {apk}")
    if (apk_info["file"], apk_info["version"], apk_info["versionName"], apk_info["size"]) != (
        apk.name, identity["android_version_code"], identity["public_version"], apk.stat().st_size
    ):
        raise SystemExit("Android release identity does not match latest.json / APK")

    models = read_json(INSTALLER_DIR / "model-catalog.json")["models"]
    metadata = {
        **identity,
        "installer_revision": REVISION,
        "components": [
            {key: item[key] for key in ("id", "name", "path", "size", "required", "embedded", "selected_with", "files") if key in item}
            for item in models
        ],
    }

    wizard = work / "Wizard.exe"
    compile_wizard(sevenzip, wizard)

    uninstall_exe = work / "Uninstall.exe"
    write_package(uninstall_exe, wizard, None, metadata)

    entries = stage_app_files(stage, apk, uninstall_exe, identity)
    print(f"STAGED: {len(entries)} files, {sum(e['size'] for e in entries)} bytes (no bundled ComfyUI)", flush=True)

    core_stub = work / "CoreStub.exe"
    compile_core_stub(sevenzip, core_stub)

    payload_7z = work / "payload.7z"
    r7 = subprocess.run(
        [str(sevenzip), "a", "-t7z", "-m0=lzma2", f"-mx={args.mx}", "-mmt=on", str(payload_7z), "*"],
        cwd=str(stage),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if r7.returncode != 0:
        print(r7.stdout[-2000:])
        raise SystemExit(f"7z failed with code {r7.returncode}")

    core_exe = work / "Core.exe"
    with core_exe.open("wb") as dst:
        dst.write(core_stub.read_bytes())
        with payload_7z.open("rb") as src:
            shutil.copyfileobj(src, dst, length=8 << 20)

    # Test the newly compiled extractor with its appended archive before shipping it.
    check_dir = work / "déploiement test"
    subprocess.run([str(core_exe), f"/DIR={check_dir}"], check=True, timeout=120)
    for source in stage.rglob("*"):
        if source.is_file() and sha256_file(source) != sha256_file(check_dir / source.relative_to(stage)):
            raise SystemExit(f"Extraction mismatch: {source.relative_to(stage)}")
    if not (check_dir / "installer/unins000.exe").is_file():
        raise SystemExit("Missing uninstall stub after core extraction")
    print("PASS embedded extraction and file hashes")
    out_sha = write_package(out_setup, wizard, core_exe, metadata)
    out_setup.with_suffix(".exe.sha256.txt").write_text(f"{out_sha}  {out_setup.name}\n", encoding="utf-8")
    if args.zip_out:
        import zipfile
        zip_path = Path(args.zip_out).resolve()
        zip_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_zip = zip_path.with_suffix(".zip.tmp")
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_STORED) as zf:
            zf.write(out_setup, out_setup.name)
            for name in ZIP_LICENSES:
                zf.write(REPO_ROOT / "Licenses" / name, "Licenses/" + name)
            zf.write(apk, f"SD-Studio-Android-{identity['public_version']}.apk")
            for readme_name in ZIP_README_FILES:
                readme_path = REPO_ROOT / readme_name
                zf.write(readme_path, readme_name)
        tmp_zip.replace(zip_path)
        zip_sha = sha256_file(zip_path)
        print(f"PACKED ZIP -> {zip_path} ({zip_path.stat().st_size} bytes, sha256={zip_sha})", flush=True)
    shutil.rmtree(work, ignore_errors=True)
    print(f"BUILT OK in {time.monotonic() - t0:.1f}s -> {out_setup} ({out_setup.stat().st_size} bytes, sha256={out_sha})", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
