"""Maintain the image library with a SQLite index, lazy thumbnails, and history import; keep original images read-only, write client-generated images to data/images, and treat A1111 parameters text as the authoritative metadata on import."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import struct
import threading
import zlib
from contextlib import contextmanager, nullcontext
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

import a1111
from paths import COMFY_WORKSPACE_DIR, DB_PATH, IMAGES_DIR, OUT_DIR, THUMBS_DIR, ensure_dirs
from file_delete import permanent_delete

# The client is pythonw.exe without a console, so child processes must create no window to avoid flashing Windows Terminal.
_CREATE_NO_WINDOW = 0x08000000

THUMB_SIZE = 384
_sync_hashes: dict[str, tuple] = {}
_sync_hash_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS images (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    path        TEXT UNIQUE NOT NULL,
    thumb       TEXT,
    prompt      TEXT DEFAULT '',
    negative    TEXT DEFAULT '',
    model       TEXT DEFAULT '',
    loras       TEXT DEFAULT '',
    generation_settings TEXT DEFAULT '',
    sampler     TEXT DEFAULT '',
    scheduler   TEXT DEFAULT '',
    steps       INTEGER,
    cfg         REAL,
    seed        TEXT DEFAULT '',
    width       INTEGER,
    height      INTEGER,
    upscaler    TEXT DEFAULT '',
    hires       TEXT DEFAULT '',
    seconds     REAL,
    created_at  TEXT,
    favorite    INTEGER DEFAULT 0,
    tags        TEXT DEFAULT '',
    source      TEXT DEFAULT 'generate',
    batch       TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_images_created  ON images(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_images_model    ON images(model);
CREATE INDEX IF NOT EXISTS idx_images_favorite ON images(favorite);
CREATE TABLE IF NOT EXISTS comfy_workspace_imports (
    path TEXT NOT NULL, stamp INTEGER NOT NULL, size INTEGER NOT NULL,
    PRIMARY KEY(path, stamp, size)
);
"""

_LORA_RE = re.compile(r"<lora:([^:>]+):([0-9.]+)>")


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    ensure_dirs()
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        # Acquire the write lock before migration to avoid multiple startup requests judging the same missing column at once.
        conn.execute("BEGIN IMMEDIATE")
        columns = {row[1] for row in conn.execute("PRAGMA table_info(images)")}
        extra = {name: "TEXT DEFAULT ''" for name in (
            "prompt_original", "prompt_editor", "controlnets", "generation_settings",
            "group_id", "adetailer", "controlnet",
        )}
        extra.update(group_size="INTEGER DEFAULT 1", group_index="INTEGER DEFAULT 0")
        for name, declaration in extra.items():
            if name not in columns:
                conn.execute(f"ALTER TABLE images ADD COLUMN {name} {declaration}")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_images_group ON images(group_id,group_index)")


def _loras_from_prompt(prompt: str) -> str:
    found = [{"name": n, "weight": float(w)} for n, w in _LORA_RE.findall(prompt or "")]
    return json.dumps(found, ensure_ascii=False) if found else ""


# Writes.

def add_image(record: dict, *, connection=None) -> int | None:
    """Insert deduplicated by path and return the id, or None if it already exists without overwriting manually edited fields."""
    path = str(Path(record["path"]).resolve())
    if not record.get("prompt_original") and Path(path).is_file():
        try:
            from PIL import Image
            with Image.open(path) as image:
                editor = json.loads(image.info.get("sd_client_editor", "{}"))
                controls = json.loads(image.info.get("sd_client_controls", "[]"))
                generation = json.loads(image.info.get("sd_client_generation", "{}"))
                group = json.loads(image.info.get("sd_client_group", "{}"))
            if isinstance(editor, dict):
                record = {**record, "prompt_original": editor.get("prompt_original", ""),
                          "prompt_editor": editor.get("prompt_editor", {}),
                          "controlnets": record.get("controlnets") or controls}
            if isinstance(generation, dict):
                record = {**record, "generation_settings":
                          record.get("generation_settings") or generation}
            if isinstance(group, dict) and group.get("group_id"):
                record = {**record, **{key: group[key] for key in
                          ("group_id", "group_size", "group_index") if key in group}}
        except (OSError, ValueError, TypeError):
            pass
    fields = {
        "path": path,
        "prompt_original": record.get("prompt_original", "") or "",
        "prompt_editor": (record.get("prompt_editor") if isinstance(record.get("prompt_editor"), str)
                          else json.dumps(record.get("prompt_editor") or {}, ensure_ascii=False)),
        "prompt": record.get("prompt", "") or "",
        "negative": record.get("negative", "") or "",
        "model": record.get("model", "") or "",
        "loras": record.get("loras", "") or _loras_from_prompt(record.get("prompt", "")),
        "generation_settings": (
            record.get("generation_settings")
            if isinstance(record.get("generation_settings"), str)
            else json.dumps(record.get("generation_settings") or {}, ensure_ascii=False)
        ),
        "sampler": record.get("sampler", "") or "",
        "scheduler": record.get("scheduler", "") or "",
        "steps": record.get("steps"),
        "cfg": record.get("cfg"),
        "seed": "" if record.get("seed") is None else str(record["seed"]),
        "width": record.get("width"),
        "height": record.get("height"),
        "upscaler": record.get("upscaler", "") or "",
        "adetailer": record.get("adetailer", "") or "",
        "controlnet": record.get("controlnet", "") or "",
        "controlnets": (record.get("controlnets") if isinstance(record.get("controlnets"), str)
                        else json.dumps(record.get("controlnets") or [], ensure_ascii=False)),
        "hires": record.get("hires", "") or "",
        "seconds": record.get("seconds"),
        "created_at": record.get("created_at") or datetime.now().isoformat(timespec="seconds"),
        "source": record.get("source", "generate"),
        "batch": record.get("batch", "") or "",
        "group_id": record.get("group_id", "") or "",
        "group_size": int(record.get("group_size") or 1),
        "group_index": int(record.get("group_index") or 0),
    }
    cols = ", ".join(fields)
    marks = ", ".join("?" for _ in fields)
    with (connect() if connection is None else nullcontext(connection)) as conn:
        cur = conn.execute(f"INSERT OR IGNORE INTO images ({cols}) VALUES ({marks})", list(fields.values()))
        return cur.lastrowid if cur.rowcount else None


_comfy_import_lock = threading.Lock()


def import_comfy_workspace() -> None:
    """Import only full PNGs from standalone workspaces, preserving native workflow metadata and deduplication records."""
    from io import BytesIO
    from PIL import Image

    root = (COMFY_WORKSPACE_DIR / "output").resolve()
    if not root.is_dir() or not _comfy_import_lock.acquire(blocking=False):
        return
    try:
        with connect() as conn:
            known = {tuple(row) for row in conn.execute("SELECT path,stamp,size FROM comfy_workspace_imports")}
            for candidate in root.rglob("*.png"):
                try:
                    path = candidate.resolve(strict=True)
                    name = path.relative_to(root).as_posix()
                    info = path.stat()
                    key = (name, info.st_mtime_ns, info.st_size)
                    if key in known or not path.is_file() or info.st_size > 64 * 1024**2:
                        continue
                    data = path.read_bytes()
                    after = path.stat()
                    if (after.st_mtime_ns, after.st_size) != key[1:] or len(data) != info.st_size:
                        continue
                    with Image.open(BytesIO(data)) as image:
                        if image.format != "PNG":
                            continue
                        width, height = image.size
                        image.verify()
                except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
                    continue
                known.add(key)
                stamp = datetime.fromtimestamp(info.st_mtime)
                stem = hashlib.blake2s(repr(key).encode("utf-8"), digest_size=12).hexdigest()
                target = IMAGES_DIR / f"{stamp:%Y-%m}" / f"comfy-{stem}.png"
                target.parent.mkdir(parents=True, exist_ok=True)
                temporary = target.with_suffix(".part")
                temporary.write_bytes(data)
                os.replace(temporary, target)
                add_image({"path": str(target), "source": "comfyui", "width": width, "height": height,
                           "created_at": stamp.isoformat(timespec="seconds")}, connection=conn)
                conn.execute("INSERT OR IGNORE INTO comfy_workspace_imports VALUES(?,?,?)", key)
    finally:
        _comfy_import_lock.release()


def _png_with_gallery_metadata(data: bytes, image, meta) -> bytes | None:
    """Reuses compressed pixels directly for ordinary RGB/RGBA PNGs and delegates complex formats to Pillow."""
    if image.format != "PNG" or image.mode not in ("RGB", "RGBA") or data[24] != 8:
        return None
    header = struct.Struct(">I4s")
    parts = [data[:8]]
    offset = 8
    while offset + 12 <= len(data):
        length, kind = header.unpack_from(data, offset)
        end = offset + length + 12
        if end > len(data):
            return None
        if kind in (b"IHDR", b"IDAT", b"IEND"):
            parts.append(memoryview(data)[offset:end])
        elif kind not in (b"tEXt", b"zTXt", b"iTXt"):
            # Palette, color space, transparency, and animation follow existing save rules.
            return None
        if kind == b"IHDR":
            for chunk in meta.chunks:
                name, payload = chunk[:2]
                parts.extend((header.pack(len(payload), name), payload,
                              struct.pack(">I", zlib.crc32(payload, zlib.crc32(name)))))
        if kind == b"IEND" and end == len(data):
            image.verify()
            return b"".join(parts)
        offset = end
    return None


def save_generated(data: bytes, *, stem: str, param_text: str, record: dict) -> int | None:
    """Save generation results as PNG with A1111-compatible parameter blocks and add them to the index."""
    from PIL import Image, PngImagePlugin

    today = datetime.now()
    folder = IMAGES_DIR / f"{today:%Y-%m}"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{stem}.png"
    n = 1
    while path.exists():
        path = folder / f"{stem}_{n}.png"
        n += 1

    from io import BytesIO
    with Image.open(BytesIO(data)) as im:
        meta = PngImagePlugin.PngInfo()
        meta.add_text("parameters", param_text)
        meta.add_text("sd_client_editor", json.dumps({
            "prompt_original": record.get("prompt_original", ""),
            "prompt_editor": record.get("prompt_editor") or {},
        }, ensure_ascii=False))
        controls = record.get("controlnets") or []
        meta.add_text("sd_client_controls", controls if isinstance(controls, str)
                      else json.dumps(controls, ensure_ascii=False))
        generation_settings = record.get("generation_settings") or {}
        meta.add_text("sd_client_generation", generation_settings
                      if isinstance(generation_settings, str)
                      else json.dumps(generation_settings, ensure_ascii=False))
        meta.add_text("sd_client_group", json.dumps({key: record.get(key) for key in
                      ("group_id", "group_size", "group_index")}))
        encoded = _png_with_gallery_metadata(data, im, meta)
        if encoded is None:
            im.save(path, "PNG", pnginfo=meta)
        else:
            path.write_bytes(encoded)

    rec = dict(record)
    rec["path"] = str(path)
    rec["source"] = record.get("source", "generate")
    rec["created_at"] = today.isoformat(timespec="seconds")
    return add_image(rec)


def attach_thumbnail(image_id: int, thumb_name: str) -> None:
    with connect() as conn:
        conn.execute("UPDATE images SET thumb = ? WHERE id = ?", (thumb_name, image_id))


# Reading

def get_image(image_id: int) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM images WHERE id = ?", (image_id,)).fetchone()
    return dict(row) if row else None


def _grouped_page(conn, groups):
    # Use the existing group and primary-key indexes, preserving page order.
    by_key = {row[0]: [] for row in groups}
    queries, params = [], []
    for prefix, column in (("g:", "group_id"), ("i:", "id")):
        values = [key[2:] for key in by_key if key.startswith(prefix)]
        if not values:
            continue
        marks = ",".join("?" for _ in values)
        condition = "group_size > 1 AND " if prefix == "g:" else ""
        queries.append(f"SELECT '{prefix}' || {column} AS page_key, * FROM images "
                       f"WHERE {condition}{column} IN ({marks})")
        params.extend(values)
    if queries:
        sql = " UNION ALL ".join(queries) + " ORDER BY group_index, id"
        for row in conn.execute(sql, params):
            member = dict(row)
            by_key[member.pop("page_key")].append(member)

    items = []
    for key, members in by_key.items():
        item = dict(members[0])
        if key.startswith("g:"):
            item["members"] = members
        items.append(item)
    return items


def list_images(*, query: str = "", favorite: bool = False, model: str = "",
                source: str = "", limit: int = 60, offset: int = 0,
                grouped: bool = False) -> dict:
    where: list[str] = []
    params: list[Any] = []
    if query:
        where.append("(prompt LIKE ? OR prompt_original LIKE ? OR negative LIKE ? OR seed LIKE ? OR tags LIKE ?)")
        like = f"%{query}%"
        params += [like, like, like, like, like]
    if favorite:
        where.append("favorite = 1")
    if model:
        where.append("model = ?")
        params.append(model)
    if source:
        where.append("source = ?")
        params.append(source)
    clause = f"WHERE {' AND '.join(where)}" if where else ""

    with connect() as conn:
        conn.execute("BEGIN")  # Count, pagination, and members come from the same snapshot.
        if grouped:
            # Paginate by group and then take whole groups; if a filter matches any member, keep all images in that group.
            key = "CASE WHEN group_size > 1 AND group_id != '' THEN 'g:' || group_id ELSE 'i:' || id END"
            total = conn.execute(f"SELECT COUNT(DISTINCT {key}) FROM images {clause}", params).fetchone()[0]
            groups = conn.execute(
                f"SELECT {key} AS group_key FROM images {clause} GROUP BY group_key "
                "ORDER BY MAX(id) DESC LIMIT ? OFFSET ?", [*params, max(1, min(100, limit)), max(0, offset)]).fetchall()
            return {"total": total, "items": _grouped_page(conn, groups)}
        total = conn.execute(f"SELECT COUNT(*) FROM images {clause}", params).fetchone()[0]
        rows = conn.execute(
            f"SELECT id, path, prompt, negative, model, seed, steps, cfg, width, height, "
            f"favorite, source, created_at, hires, loras, seconds, sampler, adetailer, controlnet, "
            f"group_id, group_size, group_index "
            f"FROM images {clause} ORDER BY datetime(created_at) DESC, id DESC LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()
    return {"total": total, "items": [dict(r) for r in rows]}


def group_images(group_id: str) -> list[dict]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM images WHERE group_id=? ORDER BY group_index,id",
                            (group_id,)).fetchall()
    return [dict(row) for row in rows]


def mobile_manifest(*, after: int = 0, ceiling: int = 0, limit: int = 100) -> dict:
    """Sync full parameters up to a fixed id bound, caching original image hashes per file version without modifying originals."""
    after = max(0, int(after))
    limit = max(1, min(100, int(limit)))
    with connect() as conn:
        conn.execute("BEGIN")
        maximum = conn.execute("SELECT COALESCE(MAX(id),0) FROM images").fetchone()[0]
        ceiling = min(int(ceiling), maximum) if ceiling > 0 else maximum
        total = conn.execute("SELECT COUNT(*) FROM images WHERE id <= ?", (ceiling,)).fetchone()[0]
        rows = conn.execute("SELECT * FROM images WHERE id > ? AND id <= ? ORDER BY id LIMIT ?",
                            (after, ceiling, limit)).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        path = Path(item["path"])
        try:
            stat = path.stat()
            key = str(path)
            stamp = (stat.st_mtime_ns, stat.st_size)
            with _sync_hash_lock:
                cached = _sync_hashes.get(key)
            if cached and cached[:2] == stamp:
                digest = cached[2]
            else:
                hasher = hashlib.sha256()
                with path.open("rb") as source:
                    for chunk in iter(lambda: source.read(1024 * 1024), b""):
                        hasher.update(chunk)
                digest = hasher.hexdigest()
                with _sync_hash_lock:
                    if len(_sync_hashes) >= 2048:
                        _sync_hashes.pop(next(iter(_sync_hashes)))
                    _sync_hashes[key] = (*stamp, digest)
            item.update(image_sha256=digest, image_bytes=stat.st_size)
            # The phone only needs images and parameters and never receives absolute PC paths.
            item.pop("path", None)
            item.pop("thumb", None)
            items.append(item)
        except OSError:
            continue
    cursor = rows[-1]["id"] if rows else after
    return {"ok": True, "items": items, "ceiling": ceiling, "after": cursor,
            "total": total, "done": not rows or cursor >= ceiling}


def stats() -> dict:
    with connect() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS total, SUM(favorite) AS fav, "
            "SUM(CASE WHEN source = 'generate' THEN 1 ELSE 0 END) AS generated FROM images"
        ).fetchone()
    return {"total": row["total"] or 0, "favorite": row["fav"] or 0,
            "generated": row["generated"] or 0}


def toggle_favorite(image_id: int) -> bool:
    with connect() as conn:
        # UPDATE acquires the write lock first and reads back the switch result before commit for older SQLite compatibility.
        conn.execute("UPDATE images SET favorite = CASE WHEN favorite THEN 0 ELSE 1 END WHERE id = ?", (image_id,))
        row = conn.execute("SELECT favorite FROM images WHERE id = ?", (image_id,)).fetchone()
        return bool(row and row[0])


def set_favorite(image_id: int, value: bool) -> None:
    with connect() as conn:
        conn.execute("UPDATE images SET favorite = ? WHERE id = ?",
                     (1 if value else 0, image_id))


def _existing_image_ids(conn, ids: list[int], *, require_file: bool = False) -> set[int]:
    present = set()
    ids = list(set(ids))
    for start in range(0, len(ids), 900):
        chunk = ids[start:start + 900]
        marks = ",".join("?" for _ in chunk)
        present.update(row[0] for row in conn.execute(
            f"SELECT id, path FROM images WHERE id IN ({marks})", chunk)
            if not require_file or Path(row[1]).is_file())
    return present


def existing_image_ids(ids: list[int], *, require_file: bool = False) -> set[int]:
    if not ids:
        return set()
    with connect() as conn:
        return _existing_image_ids(conn, ids, require_file=require_file)


def _remove_task_image_refs(conn, ids: list[int]) -> None:
    if not ids or not conn.execute("SELECT 1 FROM sqlite_master WHERE name='generation_tasks'").fetchone():
        return
    removed = set(ids)
    for row in conn.execute("SELECT id,state FROM generation_tasks").fetchall():
        try:
            state = json.loads(row["state"])
        except (ValueError, TypeError):
            continue
        images = state.get("images") if isinstance(state, dict) else None
        if not isinstance(images, list):
            continue
        kept = [i for i in images if not isinstance(i, int) or i not in removed]
        if kept != images:
            state["images"] = kept
            conn.execute("UPDATE generation_tasks SET state=? WHERE id=?",
                         (json.dumps(state, ensure_ascii=False), row["id"]))


def delete_images(ids: list[int], *, progress=None, cancelled=None) -> dict:
    """Permanently delete the original image and thumbnail, keeping the index for retry when file deletion fails."""
    deleted_ids, failed, missing_ids = [], [], []
    freed_bytes = 0
    ids = list(dict.fromkeys(ids))
    rows = {}
    with connect() as conn:
        for start in range(0, len(ids), 400):
            chunk = ids[start:start + 400]
            for row in conn.execute("SELECT * FROM images WHERE id IN (" + ",".join("?" for _ in chunk) + ")", chunk):
                rows[row["id"]] = dict(row)
    # File operations do not hold the SQLite write lock and commit index plus task references once, avoiding a full task-table scan for thousands of deletions.
    processed = 0
    for image_id in ids:
        if cancelled and cancelled():
            break
        processed += 1
        row = rows.get(image_id)
        if not row:
            missing_ids.append(image_id)
            if progress: progress(processed)
            continue
        try:
            path = Path(row["path"])
            size = path.stat().st_size if path.exists() else 0
            permanent_delete(path)
            freed_bytes += size
            if row["thumb"]:
                thumb = THUMBS_DIR / row["thumb"]
                size = thumb.stat().st_size if thumb.exists() else 0
                permanent_delete(thumb)
                freed_bytes += size
        except OSError as exc:
            failed.append({"id": image_id, "error": str(exc)})
            if progress: progress(processed)
            continue
        deleted_ids.append(image_id)
        if progress: progress(processed)
    if deleted_ids:
        with connect() as conn:
            conn.executemany("DELETE FROM images WHERE id = ?", [(image_id,) for image_id in deleted_ids])
            _remove_task_image_refs(conn, deleted_ids)
    return {"ok": True, "deleted": len(deleted_ids), "deleted_ids": deleted_ids,
            "missing_ids": missing_ids, "failed": failed, "freed_bytes": freed_bytes, "permanent": True,
            "processed": processed}


def delete_image(image_id: int, to_recycle: bool = False) -> dict:
    """Permanently deletes a single image; the legacy to_recycle parameter is kept for call compatibility only and always performs actual deletion."""
    if not get_image(image_id):
        return {"ok": False, "reason": "图不存在"}
    result = delete_images([image_id])
    result["ok"] = image_id in result["deleted_ids"]
    result["moved"] = "deleted" if result["ok"] else None
    if not result["ok"]:
        result["reason"] = result["failed"][0]["error"]
    return result


def prune_missing() -> int:
    """Remove records whose source files no longer exist, including thumbnail cache entries, to avoid broken images after external file deletion."""
    with connect() as conn:
        rows = conn.execute("SELECT id, path, thumb FROM images").fetchall()
    missing = []
    for row in rows:
        try:
            Path(row["path"]).stat()
        except FileNotFoundError:
            missing.append(row)
        except OSError:
            continue  # Permission or transient I/O failures must not be treated as deleted.
    if not missing:
        return 0
    # Disk scans and thumbnail cleanup do not hold the SQLite write lock.
    with connect() as conn:
        removed = [row for row in missing if conn.execute(
            "DELETE FROM images WHERE id=? AND path=?", (row["id"], row["path"])
        ).rowcount]
        _remove_task_image_refs(conn, [row["id"] for row in removed])
    for row in removed:
        if row["thumb"]:
            try:
                (THUMBS_DIR / row["thumb"]).unlink(missing_ok=True)
            except OSError:
                pass
    return len(removed)


_thumbnail_locks = [threading.Lock() for _ in range(32)]


def ensure_thumbnail(image_id: int) -> Path | None:
    with _thumbnail_locks[image_id % len(_thumbnail_locks)]:
        return _ensure_thumbnail(image_id)


def _ensure_thumbnail(image_id: int) -> Path | None:
    """Generate a thumbnail on demand and return its file path."""
    row = get_image(image_id)
    if not row:
        return None
    src = Path(row["path"])
    if not src.exists():
        return None

    name = row["thumb"] or (hashlib.sha1(str(src).encode("utf-8")).hexdigest()[:20] + ".jpg")
    dst = THUMBS_DIR / name
    if dst.exists() and dst.stat().st_mtime >= src.stat().st_mtime:
        if not row["thumb"]:
            attach_thumbnail(image_id, name)
        return dst

    try:
        from PIL import Image
        THUMBS_DIR.mkdir(parents=True, exist_ok=True)
        with Image.open(src) as im:
            w, h = im.size
            factor = max(1, max(w, h) // 1024)
            if factor > 1:
                im = im.reduce(factor)          # Fast downsampling, much faster than direct resize.
            im.thumbnail((THUMB_SIZE, THUMB_SIZE))
            if im.mode != "RGB":
                im = im.convert("RGB")
            im.save(dst, "JPEG", quality=82, optimize=True)
    except Exception:                            # Lint suppression BLE001 keeps a failed thumbnail from breaking the gallery.
        return None

    if not row["thumb"]:
        attach_thumbnail(image_id, name)
    return dst


def read_png_parameters(path: Path) -> str:
    """Read the PNG parameters tEXt chunk without decoding pixels since Pillow parses tEXt during open()."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            text = im.text if hasattr(im, "text") else {}
            return text.get("parameters", "") or text.get("Description", "") or ""
    except Exception:                            # noqa: BLE001
        return ""


# History import.

def _size_to_wh(size: str | None) -> tuple[int | None, int | None]:
    if not size or "x" not in size:
        return None, None
    w, _, h = size.partition("x")
    try:
        return int(w), int(h)
    except ValueError:
        return None, None


def import_history(on_progress=None, include_png: bool = True) -> dict:
    """Imports historical images listed in sd/out from manifest.json first with the most complete info and fills remaining PNGs from their embedded parameters block."""
    stats_ = {"manifest_images": 0, "png_images": 0, "skipped": 0, "errors": 0}
    init_db()

    manifest_dirs: set[Path] = set()
    manifests = sorted(OUT_DIR.rglob("manifest.json")) if OUT_DIR.exists() else []
    for i, mf in enumerate(manifests, 1):
        if on_progress:
            on_progress(f"解析任务单 {mf.parent.name}", i, len(manifests))
        try:
            entries = json.loads(mf.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            stats_["errors"] += 1
            continue
        if not isinstance(entries, list):
            continue
        manifest_dirs.add(mf.parent)
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            png = mf.parent / f"{entry.get('name', '')}.png"
            if not png.exists():
                hits = list(mf.parent.glob(f"{entry.get('name', '')}*.png"))
                if not hits:
                    stats_["skipped"] += 1
                    continue
                png = hits[0]
            width, height = _size_to_wh(entry.get("size"))
            hires = entry.get("hires")
            record = {
                "prompt": entry.get("prompt", ""),
                "negative": entry.get("negative", ""),
                "model": entry.get("model", ""),
                "sampler": entry.get("sampler", ""),
                "scheduler": entry.get("scheduler", ""),
                "steps": entry.get("steps"),
                "cfg": entry.get("cfg_scale"),
                "seed": entry.get("seed"),
                "width": width,
                "height": height,
                "hires": json.dumps(hires, ensure_ascii=False) if hires else "",
                "upscaler": (hires or {}).get("upscaler", "") if hires else "",
                "seconds": entry.get("seconds"),
                "created_at": datetime.fromtimestamp(png.stat().st_mtime).isoformat(timespec="seconds"),
                "source": "import_manifest",
                "batch": mf.parent.name,
                "path": str(png),
            }
            if add_image(record):
                stats_["manifest_images"] += 1

    if include_png and OUT_DIR.exists():
        pngs = [p for p in OUT_DIR.rglob("*.png") if p.stat().st_size > 4096]
        with connect() as conn:
            known = {r[0] for r in conn.execute("SELECT path FROM images").fetchall()}
        for i, png in enumerate(pngs, 1):
            if on_progress and i % 25 == 1:
                on_progress("补扫 PNG", i, len(pngs))
            if str(png.resolve()) in known:
                continue
            text = read_png_parameters(png)
            if not text:
                continue
            parsed = a1111.parse_parameters(text)
            record = {
                "prompt": parsed.get("prompt", ""),
                "negative": parsed.get("negative", ""),
                "model": parsed.get("model", ""),
                "sampler": parsed.get("sampler", ""),
                "scheduler": parsed.get("scheduler", ""),
                "steps": int(parsed["steps"]) if str(parsed.get("steps", "")).isdigit() else None,
                "cfg": float(parsed["cfg"]) if parsed.get("cfg", "").replace(".", "", 1).isdigit() else None,
                "seed": parsed.get("seed", ""),
                "width": parsed.get("width"),
                "height": parsed.get("height"),
                "loras": json.dumps(parsed.get("loras", []), ensure_ascii=False),
                "created_at": datetime.fromtimestamp(png.stat().st_mtime).isoformat(timespec="seconds"),
                "source": "import_png",
                "batch": png.parent.name,
                "path": str(png),
            }
            if add_image(record):
                stats_["png_images"] += 1

    stats_["total"] = stats()["total"]
    return stats_
