"""安装器使用的进程记录；正常退出只删除本进程仍持有的记录。"""
from contextlib import contextmanager
import os
from pathlib import Path
import tempfile


@contextmanager
def record_process(path: Path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pid = str(os.getpid())
    temporary = None
    published = False
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="ascii", dir=path.parent,
                                         prefix="." + path.name + "-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(pid + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        temporary = None
        published = True
        yield
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        try:
            if published and path.read_text(encoding="ascii").strip() == pid:
                path.unlink(missing_ok=True)
        except (OSError, UnicodeError):
            pass
