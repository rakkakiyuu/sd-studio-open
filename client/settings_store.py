"""双端共享的设置存取：归一化、线程内事务和原子替换集中在这里。

不导入 paths 或 HTTP 模块，调用方显式传入路径和默认值。锁按规范路径
共享，保证同一服务内不同入口的读改写不会丢失更新；不缓存文件内容。
"""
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
    # 不对目标文件调用 resolve：Windows 查询重解析点会短暂持有句柄，
    # 可能与另一线程正在做的原子替换冲突。路径归一化不访问目标文件。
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
    """返回独立快照；损坏或非对象设置降级到默认值，不改写原文件。"""
    path = Path(path)
    with _lock_for(path):
        return _read(path, defaults)


def update(path: Path, defaults: dict, change: Callable[[dict], dict]) -> dict:
    """在同一把锁中读取、计算补丁并落盘；失败时保留原设置。"""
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
    """只允许更新默认值声明的设置键，保留磁盘上已有的扩展字段。"""
    return update(path, defaults, lambda _: {} if patch is None else patch)
