"""Persists generation parameters per base model file with two read levels of manual record and rule default; rule defaults are never written to disk and manual records are created only after the user actually changes generation parameters."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import hashlib
import re
from pathlib import Path, PurePosixPath

import settings_store
from paths import MODEL_GENERATION_PRESETS_PATH

PRESET_FIELDS = ("steps", "cfg", "sampler", "scheduler")
_STORE_DEFAULTS = {"version": 1, "items": {}}

RULE_PRESETS = {
    "sdxl": {
        "steps": 28, "cfg": 5.0,
        "sampler": "Euler a", "scheduler": "Automatic", "label": "SDXL",
    },
    "moss_image": {
        "steps": 50, "cfg": 3.0,
        "sampler": "Euler", "scheduler": "SGM Uniform", "label": "MOSS-Image",
    },
    "anima-turbo": {
        "steps": 12, "cfg": 1.5,
        "sampler": "Euler a", "scheduler": "Simple", "label": "Anima Turbo",
    },
    "anima-2.9b": {
        "steps": 30, "cfg": 4.5,
        "sampler": "Euler a", "scheduler": "SGM Uniform", "label": "Anima 2.9B",
    },
    "anima-2b": {
        "steps": 30, "cfg": 4.0,
        "sampler": "Euler a", "scheduler": "Simple", "label": "Anima 2B",
    },
    "anima": {
        "steps": 30, "cfg": 4.0,
        "sampler": "Euler a", "scheduler": "Simple", "label": "Anima",
    },
    "sd15": {
        "steps": 28, "cfg": 7.0,
        "sampler": "DPM++ 2M", "scheduler": "Automatic", "label": "SD 1.5",
    },
    "other": {
        "steps": 28, "cfg": 5.5,
        "sampler": "Euler a", "scheduler": "Automatic", "label": "其它架构",
    },
}


def _as_positive_int(value, *, name: str, minimum: int, maximum: int, multiple: int = 1) -> int:
    try:
        number = int(float(str(value).strip()))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} 必须是整数") from exc
    if number < minimum or number > maximum or number % multiple:
        raise ValueError(f"{name} 必须是 {minimum}～{maximum} 之间、且能被 {multiple} 整除的整数")
    return number


def normalize_preset(payload: dict) -> dict:
    """Validate and normalize the four advanced generation parameters submitted by users."""
    if not isinstance(payload, dict):
        raise ValueError("模型参数必须是对象")
    steps = _as_positive_int(payload.get("steps"), name="步数", minimum=1, maximum=150)
    try:
        cfg = float(str(payload.get("cfg")).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError("CFG 必须是数字") from exc
    if not 0 <= cfg <= 30:
        raise ValueError("CFG 必须在 0～30 之间")
    result = {
        "steps": steps,
        "cfg": round(cfg, 4),
        "sampler": str(payload.get("sampler") or "").strip(),
        "scheduler": str(payload.get("scheduler") or "").strip(),
    }
    for field, label in (("sampler", "采样器"), ("scheduler", "调度器")):
        if not result[field] or len(result[field]) > 120:
            raise ValueError(f"{label}不能为空，且不能超过 120 个字符")
    return result


def model_variant(record: dict) -> str:
    """Classify base model types by generation behavior, ignoring quantization format."""
    family = str(record.get("family") or "").casefold()
    if family != "anima":
        return family if family in RULE_PRESETS else "other"
    text = " ".join(str(record.get(key) or "") for key in (
        "name", "title", "version_name",
    )).casefold()
    if re.search(r"(?:^|[^a-z])(?:turbo|distill(?:ed|ation)?)(?:[^a-z]|$)", text):
        return "anima-turbo"
    if re.search(r"(?:2[._-]?9|29)\s*b", text):
        return "anima-2.9b"
    if re.search(r"(?:^|[^0-9])2\s*b(?:[^a-z]|$)", text):
        return "anima-2b"
    try:
        size_gb = float(record.get("size_gb") or 0)
    except (TypeError, ValueError):
        size_gb = 0
    if size_gb >= 4.6:
        return "anima-2.9b"
    if size_gb > 0:
        return "anima-2b"
    return "anima"


def rule_preset(record: dict) -> dict:
    variant = model_variant(record)
    preset = deepcopy(RULE_PRESETS[variant])
    preset["variant"] = variant
    return preset


def preset_key(record: dict, path: Path | None = None) -> str:
    """Compute a stable file identity preferring content hash, then Civitai version or file, then local path."""
    digest = re.sub(r"[^0-9a-f]", "", str(record.get("file_sha256") or "").casefold())
    if len(digest) == 64:
        return f"sha256:{digest}"
    version_id = str(record.get("version_id") or "").strip()
    file_id = str(record.get("file_id") or "").strip()
    if version_id and file_id:
        return f"civitai:{version_id}:file:{file_id}"
    file_name = str(record.get("file_name") or "").strip()
    if not file_name and path is not None:
        file_name = path.name
    if version_id and file_name:
        return f"civitai:{version_id}:name:{PurePosixPath(file_name.replace(chr(92), '/')).name.casefold()}"
    path_key = str(record.get("family_key") or "").strip().casefold()
    if path_key:
        return f"path:{path_key}"
    identity = str(path.resolve() if path is not None else record.get("name") or "").casefold()
    return "name:" + hashlib.sha256(identity.encode("utf-8")).hexdigest()


def manual_item(key: str) -> dict | None:
    data = settings_store.load(MODEL_GENERATION_PRESETS_PATH, _STORE_DEFAULTS)
    items = data.get("items") if isinstance(data.get("items"), dict) else {}
    item = items.get(key)
    if not isinstance(item, dict):
        return None
    preset = item.get("preset")
    try:
        return {**item, "preset": normalize_preset(preset)}
    except ValueError:
        return None


def resolve(record: dict, path: Path | None = None) -> dict:
    """Returns the single effective parameter set and its source, returning the non-persisted rule default when no manual record exists."""
    key = preset_key(record, path)
    manual = manual_item(key)
    if manual:
        return {
            "generation_preset": manual["preset"],
            "generation_preset_source": "manual",
            "generation_preset_key": key,
            "generation_preset_updated_at": str(manual.get("updated_at") or ""),
            "generation_variant": str(manual.get("variant") or model_variant(record)),
        }
    preset = rule_preset(record)
    return {
        "generation_preset": {field: preset[field] for field in PRESET_FIELDS},
        "generation_preset_source": "rule",
        "generation_preset_key": key,
        "generation_preset_updated_at": "",
        "generation_variant": preset["variant"],
    }


def save_manual(record: dict, payload: dict, path: Path | None = None) -> dict:
    key = preset_key(record, path)
    preset = normalize_preset(payload)
    item = {
        "model_name": str(record.get("name") or ""),
        "title": str(record.get("title") or ""),
        "version_id": str(record.get("version_id") or ""),
        "file_id": str(record.get("file_id") or ""),
        "file_name": str(record.get("file_name") or ""),
        "file_sha256": str(record.get("file_sha256") or "").casefold(),
        "family": str(record.get("family") or ""),
        "variant": model_variant(record),
        "preset": preset,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }

    def change(data: dict) -> dict:
        items = data.get("items") if isinstance(data.get("items"), dict) else {}
        return {"items": {**items, key: item}}

    settings_store.update(MODEL_GENERATION_PRESETS_PATH, _STORE_DEFAULTS, change)
    return {"key": key, **item}


def reset_manual(record: dict, path: Path | None = None) -> dict:
    key = preset_key(record, path)

    def change(data: dict) -> dict:
        items = data.get("items") if isinstance(data.get("items"), dict) else {}
        next_items = dict(items)
        next_items.pop(key, None)
        return {"items": next_items}

    settings_store.update(MODEL_GENERATION_PRESETS_PATH, _STORE_DEFAULTS, change)
    return {"key": key, "removed": True}
