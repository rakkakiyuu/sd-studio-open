"""永久删除普通文件；Windows 拒绝直接 unlink 时使用原生文件删除。"""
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
        # Windows只读标记会阻止unlink。直接清标记再删，不能每张图启动一个PowerShell。
        # 真正被占用/ACL拒绝的文件立即报告失败；不会逐张耗掉30秒网络超时。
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
