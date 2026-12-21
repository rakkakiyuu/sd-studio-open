"""Serialize gallery maintenance without blocking list and status requests."""
from datetime import datetime
from pathlib import Path
import threading
import time
import traceback
import uuid
import zipfile


class GalleryMaintenance:
    def __init__(self, gallery):
        self.gallery = gallery
        self._scan = threading.Lock()
        self._lock = threading.Lock()
        self._status = dict(running=False, done=False, message="", result=None)
        self._imported = self._pruned = float("-inf")

    def status(self):
        with self._lock:
            return self._status.copy()

    def start_import(self):
        with self._lock:
            if self._status["running"]:
                return {"ok": False, "reason": "正在导入"}
            self._status = dict(running=True, done=False, message="准备中", result=None)
            try:
                threading.Thread(target=self._run, daemon=True, name="gallery-import").start()
            except Exception:
                self._status.update(running=False, done=True, message="导入失败")
                raise
        return {"ok": True}

    def _run(self):
        def progress(message, index, total):
            with self._lock:
                self._status["message"] = f"{message} ({index}/{total})"

        result = None
        try:
            with self._scan:
                result = self.gallery.import_history(on_progress=progress)
            message = "导入完成"
        except Exception as exc:
            message = f"导入失败：{exc}"
        with self._lock:
            self._status.update(running=False, done=True, message=message, result=result)

    def scan(self):
        if not self._scan.acquire(blocking=False):
            return
        try:
            now = time.monotonic()
            if now - self._imported > 2:
                self.gallery.import_comfy_workspace()
                self._imported = now
            if now - self._pruned > 30:
                self._pruned = now
                try:
                    self.gallery.prune_missing()
                except Exception:
                    traceback.print_exc()
        finally:
            self._scan.release()


def export_images(ids, get_image, directory):
    rows = [row for image_id in ids if (row := get_image(image_id)) and Path(row["path"]).is_file()]
    if not rows:
        return {"ok": False, "error": "选中的图都不在了" if ids else "没有选中任何图片"}
    directory.mkdir(parents=True, exist_ok=True)
    cutoff = time.time() - 86400
    for old in directory.glob("sd-gallery-*.zip"):
        try:
            if old.stat().st_mtime < cutoff:
                old.unlink()
        except OSError:
            continue
    name = f"sd-gallery-{datetime.now():%Y%m%d_%H%M%S}-{uuid.uuid4().hex}.zip"
    target = directory / name
    used = set()
    with target.open("xb") as stream:
        try:
            with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as bundle:
                for row in rows:
                    source = Path(row["path"])
                    arc = source.name
                    counter = 1
                    while arc.casefold() in used:
                        arc = f"{source.stem}_{row['id']}_{counter}{source.suffix}"
                        counter += 1
                    used.add(arc.casefold())
                    bundle.write(source, arcname=arc)
        except Exception:
            stream.close()
            target.unlink(missing_ok=True)
            raise
    return {"ok": True, "file": name, "count": len(rows),
            "size_mb": round(target.stat().st_size / 1024 ** 2, 1)}
