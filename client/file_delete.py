"""Permanently deletes a regular file, using native file deletion when Windows refuses unlink."""
from pathlib import Path
import os
import stat


def model_companions(path: Path) -> list[Path]:
    candidates = [path.with_suffix(path.suffix + ".civitai.info")]
    shared = any(other != path and other.is_file() for other in
                 (path.with_suffix(ext) for ext in (".safetensors", ".ckpt", ".pt")))
    if not shared:
        candidates += [path.with_suffix(".civitai.info")]
        candidates += [path.with_suffix(".preview" + ext) for ext in (".png", ".jpg", ".jpeg", ".webp")]
    return [p for p in candidates if p.is_file()]


def permanent_delete(path: Path) -> None:
    path = Path(path).absolute()
    if path.is_dir():
        raise IsADirectoryError(str(path))
    try:
        path.unlink(missing_ok=True)
    except PermissionError:
        if os.name != "nt":
            raise
        if path.is_symlink():
            raise
        # Clear Windows read-only attributes before unlink without launching one PowerShell per image, failing immediately for in-use or ACL-denied files instead of consuming a 30-second network timeout per image.
        try:
            mode = path.stat().st_mode
        except FileNotFoundError:
            return
        if mode & stat.S_IWRITE:
            raise
        path.chmod(mode | stat.S_IWRITE)
        try:
            path.unlink(missing_ok=True)
        except OSError:
            try:
                path.chmod(mode)
            except OSError:
                pass
            raise
