"""Define which files belong in a release package and are shared by packaging, self-update and pre-upgrade backup so the rules stay consistent."""

from __future__ import annotations

import json
from pathlib import Path

# Never ship these directories: data holds the user gallery, pairing certificates, and settings; android-sdk is about 2 GB of build tools; __pycache__, .git, and release are intermediates.
EXCLUDE_DIRS = {"data", "android-sdk", "__pycache__", ".git", "release",
                "_tmp", ".mx-work", ".task-work", ".pytest_cache"}
# Signing keys and certificates are excluded from the package: android/debug.keystore only signs the shell APK locally, the client does not need it at runtime, and the build script android/tools/build.ps1 regenerates it when missing, while pairing private keys under data are already excluded with the whole directory.
EXCLUDE_SUFFIX = (".pyc", ".pyo", ".keystore", ".jks", ".p12", ".pfx", ".pem", ".key")
EXCLUDE_NAMES = {"cookies.txt", "cookie.txt", "cookies.json", "cookie.json"}
EXCLUDE_MARK = (".bak-", ".bak.")          # Repository files matching *.bak-20260927-xxx.


def keep(rel: Path) -> bool:
    parts = rel.parts
    if not parts:
        return False
    if parts[0] in EXCLUDE_DIRS:
        return False
    # Automated tests create these UID temporary directories in the project root; they are not runtime files.
    if parts[0].startswith(("sd-update-test-", "sd-cover-test-")):
        return False
    if any(part in EXCLUDE_DIRS for part in parts[:-1]):
        return False
    name = rel.name
    if name.lower().endswith(EXCLUDE_SUFFIX) or any(mark in name for mark in EXCLUDE_MARK):
        return False
    if name.lower() in EXCLUDE_NAMES:          # Cookie files are excluded from the package.
        return False
    # android/build is build output; release APKs live in dist/android.
    if len(parts) > 1 and parts[0] == "android" and parts[1] == "build":
        return False
    # Historical lexicon correction drafts do not run at runtime, so do not ship old JSON or maintenance intermediates.
    if len(parts) > 1 and parts[0] == "docs":
        return False
    return True


# Android, the desktop installer, and update packages share the same explicit manifest.
MANIFEST = "runtime-files.json"
RUNTIME_FILES = (MANIFEST, *json.loads(Path(__file__).with_name(MANIFEST).read_text("utf-8")))
if len(set(RUNTIME_FILES)) != len(RUNTIME_FILES) or any(
    Path(name).anchor or ".." in Path(name).parts or not keep(Path(name)) for name in RUNTIME_FILES
):
    raise ValueError("Invalid client runtime manifest")


def included_files(root, *, strict=False) -> list[Path]:
    """Fails packaging when required files are missing and selects only existing files for legacy upgrade backups."""
    root = Path(root).resolve()
    paths = [Path(name) for name in RUNTIME_FILES]
    latest = Path("dist/android/latest.json")
    try:
        data = json.loads((root / latest).read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or not {"version", "file"} <= data.keys():
            raise ValueError("Missing Android release metadata")
        code = data["version"]
        name = f"sd-shell-{code}.apk"
        if type(code) is not int or code <= 0 or data["file"] != name:
            raise ValueError("Invalid Android release metadata")
        paths.extend([latest, latest.with_name(name)])
    except (OSError, KeyError, TypeError, ValueError):
        if strict:
            raise
    out = []
    for rel in sorted(paths):
        src = root / rel
        if src.is_file() and keep(rel) and src.resolve() == src:
            out.append(rel)
        elif strict:
            raise ValueError(f"Missing or unsafe release file: {rel}")
    return out
