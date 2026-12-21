"""Collect optional post-install results before publishing a download snapshot."""
from datetime import datetime
import json

import resources
import settings_store
from negative_prompts import LEGACY_AUTO_NEGATIVES, default_negative_for_model, upgrade_negative
from paths import DEFAULT_SETTINGS, SETTINGS_PATH


def seed_prompt(data, name, default):
    prompts = dict(data.get("model_negative_prompts") or {})
    current = prompts.get(name)
    if name not in prompts or (isinstance(current, str) and current.strip() in LEGACY_AUTO_NEGATIVES):
        prompts[name] = default
    else:
        prompts[name] = upgrade_negative(current, name)
    return {"model_negative_prompts": prompts}


def record(path, meta, save_cover):
    extra = {}
    try:
        info = dict(meta, file=path.name, installed_at=datetime.now().isoformat(timespec="seconds"))
        path.with_suffix(path.suffix + ".civitai.info").write_text(
            json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    except (OSError, TypeError, ValueError) as exc:
        extra["meta_error"] = str(exc)
    kind = str(meta.get("kind") or "").casefold()
    try:
        if kind in {"lora", "locon", "lycoris"}:
            payload = resources.write_download_groups(path, meta)
            extra["groups"] = {
                "base_triggers": payload.get("base_triggers") or [],
                "outfit_count": len(payload.get("outfits") or []),
                "status": payload.get("status") or "",
                "label_source": payload.get("label_source") or "",
                "sidecar": str(resources.group_sidecar_path(path)),
            }
        elif kind == "checkpoint":
            base = str(meta.get("baseModel") or "")
            default = default_negative_for_model(path.name, family=resources.family_from_base(base),
                                                 base_model=base, title=str(meta.get("name") or ""))
            settings_store.update(SETTINGS_PATH, DEFAULT_SETTINGS,
                                  lambda data: seed_prompt(data, path.name, default))
    except Exception as exc:
        extra["preset_error" if kind == "checkpoint" else "group_error"] = type(exc).__name__
    finally:
        resources.invalidate()
    try:
        cover = save_cover(path, meta)
        if cover:
            extra["cover"] = cover
    except Exception as exc:
        extra["cover_error"] = type(exc).__name__
    return extra
