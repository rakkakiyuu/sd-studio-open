"""Immutable per-request snapshot, stale LoRA cleanup, and auditable summary via pure data transformations without settings, network, or Pillow, deep-copying task parameters at enqueue time, stripping legacy lora tags and re-adding only enabled LoRAs from current parameters, and logging only hashes, lengths, LoRA names and weights, and infotext match results rather than full user prompts."""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from typing import Any

VERSION = 1

_LORA_TAG_RE = re.compile(r"<lora:([^>]*)>", re.IGNORECASE)
_LORA_NAME_RE = re.compile(r"<lora:([^:>]+):([-+]?(?:\d+(?:\.\d*)?|\.\d+))>",
                           re.IGNORECASE)
_REDACT_KEYS = {
    "image", "images", "init_images", "mask", "mask_image", "input_image",
    "base64", "data_url", "image_data",
}


def direct_finish(mode: str | None, prompt: str, negative: str) -> tuple[str, str, str]:
    """Add a few style words to txt2img only when realistic or illustration is explicitly selected."""

    def has(text: str, term: str) -> bool:
        pattern = re.escape(term).replace(r"\ ", r"[\s_]+")
        return bool(re.search(r"(?<!\w)" + pattern + r"(?!\w)", text, re.IGNORECASE))

    def prepend(text: str, terms: tuple[str, ...]) -> str:
        parts = [term for term in terms if not has(text, term)]
        if text:
            parts.append(text)
        return ", ".join(parts)

    if mode == "photo":
        subject = re.search(r"\b(?:\d+(?:girls?|boys?)|women|woman|man|men|person|people|portrait|skin)\b", prompt, re.I)
        intentional_gloss = any(has(prompt, term) for term in
                                ("oily skin", "shiny skin", "glossy skin", "wet skin", "sweat", "sweaty"))
        if subject and not intentional_gloss:
            prompt = prepend(prompt, ("natural skin texture", "soft skin highlights"))
            negative = prepend(negative, ("oily skin", "waxy skin", "plastic skin"))
    elif mode == "anime":
        if not any(has(prompt, term) for term in ("low quality", "worst quality")):
            prompt = prepend(prompt, ("masterpiece", "best quality"))
    elif mode in (None, "", "off", "auto"):
        mode = "off"
    else:
        tags = tuple(dict.fromkeys(
            part.strip() for part in re.split(r"[,，\n]+", str(mode).strip()[:200])
            if part.strip()))
        if tags:
            prompt = prepend(prompt, tags)
            mode = ", ".join(tags)
        else:
            mode = "off"
    return prompt, negative, mode


def _tidy_comma_gaps(text: str) -> str:
    """Removes only empty comma segments left by deleted tags while preserving line breaks and text inside words."""
    text = str(text or "")
    text = re.sub(r",[ \t]*,+", ",", text)
    text = re.sub(r"(?m)^[ \t]*,[ \t]*$", "", text)
    text = re.sub(r"(?m)^[ \t]*,[ \t]*", "", text)
    text = re.sub(r"(?m)[ \t]*,[ \t]*$", "", text)
    return text.strip()


def strip_lora_tokens(prompt: Any) -> str:
    """Remove all LoRA tags from a prompt for explicit migration only, never during generation."""
    return _tidy_comma_gaps(_LORA_TAG_RE.sub("", str(prompt or "")))


def prompt_lora_tags(prompt: Any) -> list[dict]:
    """Parse LoRA tags in prompt order while preserving manually written unknown tags."""
    result = []
    for token in _LORA_TAG_RE.findall(str(prompt or "")):
        parts = token.split(":")
        if len(parts) < 2 or not parts[0].strip():
            continue
        try:
            positional = [part for part in parts[1:] if "=" not in part]
            item = {"name": parts[0], "weight": float(positional[0]) if positional else 1.0}
            for part in parts[1:]:
                if "=" in part:
                    key, value = part.split("=", 1)
                    if key in ("te", "unet"):
                        item[key + "_weight"] = float(value)
            if len(positional) > 1 and "unet_weight" not in item:
                item["unet_weight"] = float(positional[1])
            effective_lora_weights(item)
            result.append(item)
        except (ValueError, TypeError):
            continue
    return result


def effective_lora_weights(item: dict) -> tuple[float, float]:
    """Treat independent values as absolute weights while unspecified halves follow the total weight to preserve legacy task semantics."""
    base = float(item.get("weight", 1.0))
    te = base if item.get("te_weight") is None else float(item["te_weight"])
    unet = base if item.get("unet_weight") is None else float(item["unet_weight"])
    if not all(math.isfinite(value) for value in (base, te, unet)):
        raise ValueError("LoRA 权重必须是有限数值")
    return te, unet


def strip_managed_lora_tokens(prompt: Any, loras: Any = None) -> str:
    """Removes only tags with the same name in this structured LoRA list, preserving manual LoRA tags because compose_prompt re-appends structured ones and other tags cannot be safely deleted."""
    managed = {str(item.get("name") or "").casefold()
               for item in (loras or []) if isinstance(item, dict) and item.get("name")}

    def replace(match: re.Match) -> str:
        name = str(match.group(1)).split(":", 1)[0].casefold()
        return "" if name in managed else match.group(0)

    return _tidy_comma_gaps(_LORA_TAG_RE.sub(replace, str(prompt or "")))


def compose_prompt(prompt: Any, loras: Any = None) -> str:
    """Remove old tags for managed LoRAs in this request then append each structured list entry once, preserving manual tags outside the list and appending duplicates individually."""
    text = strip_managed_lora_tokens(prompt, loras)
    for item in loras or []:
        if not isinstance(item, dict) or not item.get("name"):
            continue
        tag = f"<lora:{item['name']}:{float(item.get('weight', 1.0)):g}>"
        te, unet = effective_lora_weights(item)
        if item.get("te_weight") is not None or item.get("unet_weight") is not None:
            tag = f"<lora:{item['name']}:te={te:g}:unet={unet:g}>"
        text = f"{text}, {tag}" if text else tag
    return text


def deep_copy(value: Any) -> Any:
    """Full deep copy, sufficient because task parameters only allow JSON values."""
    return copy.deepcopy(value)


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value: Any) -> str:
    data = value if isinstance(value, str) else canonical_json(value)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def digest_text(text: Any) -> str:
    return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()


def _redacted(value: Any) -> Any:
    """Produce an audit copy that replaces binary and base64 fields with placeholders to limit memory and log spread."""
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if str(key).lower() in _REDACT_KEYS:
                out[key] = "<redacted>"
            else:
                out[key] = _redacted(item)
        return out
    if isinstance(value, list):
        return [_redacted(item) for item in value]
    if isinstance(value, tuple):
        return [_redacted(item) for item in value]
    return value


def normalized_loras(loras: Any) -> list[dict]:
    out: list[dict] = []
    for item in loras or []:
        if not isinstance(item, dict) or not item.get("name"):
            continue
        entry: dict[str, Any] = {
            "name": str(item.get("name")),
            "weight": float(item.get("weight", 1.0)),
        }
        if item.get("group"):
            entry["group"] = str(item.get("group"))
        effective_lora_weights(item)
        for key in ("te_weight", "unet_weight"):
            if item.get(key) is not None:
                entry[key] = float(item[key])
        out.append(entry)
    return out


def request_audit(kind: str, payload: dict, *, request_id: str = "",
                  loras: Any = None) -> dict:
    """Builds a request summary without full prompts, using manual_loras for tags in the final prompt outside the structured list to prove manual LoRA tags were not silently removed while normal logs keep only hashes, lengths, and names."""
    prompt = str(payload.get("prompt") or "")
    negative = str(payload.get("negative_prompt") or "")
    alwayson = payload.get("alwayson_scripts") or {}
    override = payload.get("override_settings") or {}
    model = str(override.get("sd_model_checkpoint") or "")
    active = normalized_loras(loras)
    active_names = {item["name"].casefold() for item in active}
    tags = prompt_lora_tags(prompt)
    manual = [tag for tag in tags if tag["name"].casefold() not in active_names]
    return {
        "version": VERSION,
        "kind": str(kind),
        "request_id": str(request_id or ""),
        "request_sha256": digest(_redacted(payload)),
        "prompt_sha256": digest_text(prompt),
        "prompt_length": len(prompt),
        "negative_sha256": digest_text(negative),
        "negative_length": len(negative),
        "model": model,
        "loras": active,
        "manual_loras": manual,
        "prompt_lora_count": len(tags),
        "cache_isolation": {
            key: override.get(key) for key in (
                "sd_checkpoint_cache", "sd_checkpoints_limit",
                "sd_vae_checkpoint_cache", "lora_in_memory_limit",
                "control_net_model_cache_size",
                "persistent_cond_cache", "CLIP_stop_at_last_layers",
            ) if key in override
        },
        "width": payload.get("width"),
        "height": payload.get("height"),
        "steps": payload.get("steps"),
        "cfg": payload.get("cfg_scale"),
        "sampler": payload.get("sampler_name"),
        "scheduler": payload.get("scheduler"),
        "seed": payload.get("seed"),
        "alwayson_scripts": sorted(str(k) for k in alwayson.keys())
        if isinstance(alwayson, dict) else [],
        "alwayson_sha256": digest(_redacted(alwayson)),
    }


def _split_infotext(text: str) -> tuple[str, str, str]:
    """Return prompt, negative prompt, and parameter lines matching the A1111 PNG Info format."""
    lines = text.split("\n")
    param_idx = None
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].startswith("Steps:"):
            param_idx = i
            break
    head = lines if param_idx is None else lines[:param_idx]
    prompt_lines: list[str] = []
    negative_lines: list[str] = []
    in_negative = False
    for line in head:
        if not in_negative and line.startswith("Negative prompt:"):
            in_negative = True
            negative_lines.append(line[len("Negative prompt:"):].strip())
        elif in_negative:
            negative_lines.append(line)
        else:
            prompt_lines.append(line)
    params = "\n".join(lines[param_idx:]) if param_idx is not None else ""
    return "\n".join(prompt_lines).strip(), "\n".join(negative_lines).strip(), params


def _parameter(text: str, name: str) -> str:
    match = re.search(rf"(?:^|,\s*){re.escape(name)}:\s*([^,]*)(?:,|$)",
                      text, re.IGNORECASE)
    return match.group(1).strip() if match else ""


def _model_matches(expected: str, returned: str) -> bool:
    if not expected or not returned:
        return False
    def key(value: str) -> str:
        text = value.replace("\\", "/").rsplit("/", 1)[-1].strip().casefold()
        text = re.sub(r"\s*\[[0-9a-f]+\]\s*$", "", text)   # A1111 sometimes appends a short hash.
        for suffix in (".safetensors", ".ckpt", ".pth", ".pt", ".bin"):
            if text.endswith(suffix):
                text = text[:-len(suffix)]
                break
        return text

    left, right = key(expected), key(returned)
    return left == right


def _manual_loras_preserved(expected: list[dict], prompt: str) -> bool:
    """Manually written tags must remain in the returned prompt with unchanged names and weights, though order may change."""
    got = prompt_lora_tags(prompt)
    for item in expected or []:
        name = str(item.get("name") or "")
        if not any(tag["name"].casefold() == name.casefold()
                   and all(abs(a - b) <= 1e-6 for a, b in zip(effective_lora_weights(tag), effective_lora_weights(item)))
                   for tag in got):
            return False
    return True


def _lora_matches(expected: list[dict], prompt: str,
                  manual: list[dict] | None = None) -> bool:
    """Require returned labels to exactly match the managed plus manual expectations, rejecting extra or missing entries."""
    got = prompt_lora_tags(prompt)
    want = normalized_loras(expected) + normalized_loras(manual or [])
    if len(got) != len(want):
        return False
    for left, right in zip(sorted(got, key=lambda x: (x["name"].casefold(), effective_lora_weights(x))),
                           sorted(want, key=lambda x: (x["name"].casefold(), effective_lora_weights(x)))):
        if left["name"].casefold() != right["name"].casefold():
            return False
        if any(abs(a - b) > 1e-6 for a, b in zip(effective_lora_weights(left), effective_lora_weights(right))):
            return False
    return True


def with_response(audit: dict, response: dict | None, *,
                  expected_model: str = "", expected_loras: Any = None) -> dict:
    """Compares A1111 infotext with the request summary and keeps only hashes and booleans, handling response info as either a JSON string or dict and explicitly reporting available=false when infotext is missing instead of faking a match."""
    out = dict(audit)
    info = (response or {}).get("info")
    if isinstance(info, str):
        try:
            info = json.loads(info or "{}")
        except json.JSONDecodeError:
            info = {}
    if not isinstance(info, dict):
        info = {}
    instances = (info.get("extra_generation_params") or {}).get("SD LoRA instances")
    if isinstance(instances, str):
        try:
            instances = json.loads(instances)
        except json.JSONDecodeError:
            instances = None
    if isinstance(instances, dict):
        out["lora_instances"] = instances
    texts = info.get("infotexts") or []
    if isinstance(texts, str):
        texts = [texts]
    text = next((str(item) for item in texts if item), "")
    if not text:
        out["infotext"] = {"available": False}
        return out

    prompt, negative, params = _split_infotext(text)
    returned_model = _parameter(params, "Model")
    want_loras = expected_loras if expected_loras is not None else audit.get("loras") or []
    out["infotext"] = {
        "available": True,
        "sha256": digest_text(text),
        "prompt_sha256": digest_text(prompt),
        "prompt_length": len(prompt),
        "negative_sha256": digest_text(negative),
        "negative_length": len(negative),
        "matches_request_prompt": digest_text(prompt) == audit.get("prompt_sha256"),
        "matches_request_negative": digest_text(negative) == audit.get("negative_sha256"),
        "model_matches": _model_matches(expected_model, returned_model),
        "loras_match": _lora_matches(want_loras, prompt, audit.get("manual_loras")),
        "manual_loras_preserved": _manual_loras_preserved(
            audit.get("manual_loras") or [], prompt),
    }
    return out
