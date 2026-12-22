"""Centralize shared settings access with normalization, in-lock transactions, and atomic replacement; do not import paths or HTTP modules, take explicit paths and defaults, share locks by canonical path, and avoid caching file contents."""
from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import threading
from typing import Callable

_locks: dict[str, threading.RLock] = {}
_locks_lock = threading.Lock()


def _lock_for(path: Path):
    # Do not call resolve on the target file: Windows briefly holds a handle when querying reparse points, which can conflict with an atomic replace on another thread, and path normalization does not touch the target file.
    key = os.path.normcase(os.path.abspath(path))
    with _locks_lock:
        return _locks.setdefault(key, threading.RLock())


def _read(path: Path, defaults: dict) -> dict:
    data = deepcopy(defaults)
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(saved, dict):
            data.update(saved)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        pass
    data.pop("fixed_negative", None)
    saved_prompts = data.get("model_negative_prompts")
    if "model_negative_prompts" in defaults or isinstance(saved_prompts, dict):
        data["model_negative_prompts"] = {
            **deepcopy(defaults.get("model_negative_prompts", {})),
            **(saved_prompts if isinstance(saved_prompts, dict) else {}),
        }
    return data


def load(path: Path, defaults: dict) -> dict:
    """Return an independent snapshot with corrupt or non-object settings falling back to defaults without modifying the original file."""
    path = Path(path)
    with _lock_for(path):
        return _read(path, defaults)


def update(path: Path, defaults: dict, change: Callable[[dict], dict]) -> dict:
    """Read, compute the patch and persist under the same lock while preserving the original settings on failure."""
    path = Path(path)
    with _lock_for(path):
        data = _read(path, defaults)
        patch = change(deepcopy(data))
        if not isinstance(patch, dict):
            raise ValueError("设置补丁必须是对象")
        for key, value in patch.items():
            if key in defaults:
                data[key] = deepcopy(value)
        encoded = json.dumps(data, ensure_ascii=False, indent=2)
        path.parent.mkdir(parents=True, exist_ok=True)
        staged = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                             dir=path.parent, prefix=path.name + ".",
                                             suffix=".tmp", delete=False) as handle:
                staged = Path(handle.name)
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
            staged.replace(path)
        finally:
            if staged is not None:
                staged.unlink(missing_ok=True)
        return data


def save(path: Path, defaults: dict, patch: dict | None) -> dict:
    """Updates only setting keys declared by defaults and preserves existing extension fields on disk."""
    return update(path, defaults, lambda _: {} if patch is None else patch)
