"""每次生成请求的不可变快照、旧 LoRA 清理与可审计摘要。

这个模块只做纯数据变换，不读设置、不联网、不碰 Pillow。它解决三件事：

1. 任务参数在入队时完整深拷贝，之后前端/调用方再改嵌套 dict 不会污染排队任务。
2. 提示词里历史遗留的 ``<lora:...>`` 标签一律先摘掉，当前启用的 LoRA 只由
   ``a1111.build_txt2img/img2img`` 按本次参数重新追加。这样 A-B-A 请求里
   B（无 LoRA）不可能继承 A 的标签，A 再次提交也不会叠加两份。
3. 任务审计只记录哈希、长度、LoRA 名/权重和返回 infotext 的匹配结果，不把
   完整用户提示词写进普通日志。
"""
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
    """只在明确选择写实或插画时，为文生图补少量风格词。"""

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
    """只收拾被删标签留下的空逗号段，保留换行与词内文字。"""
    text = str(text or "")
    text = re.sub(r",[ \t]*,+", ",", text)
    text = re.sub(r"(?m)^[ \t]*,[ \t]*$", "", text)
    text = re.sub(r"(?m)^[ \t]*,[ \t]*", "", text)
    text = re.sub(r"(?m)[ \t]*,[ \t]*$", "", text)
    return text.strip()


def strip_lora_tokens(prompt: Any) -> str:
    """移除提示词里所有 LoRA 标签（只用于显式迁移，不在出图链路调用）。"""
    return _tidy_comma_gaps(_LORA_TAG_RE.sub("", str(prompt or "")))


def prompt_lora_tags(prompt: Any) -> list[dict]:
    """按出现顺序解析提示词里的 LoRA 标签，保留手工写下的未知标签。"""
    result = []
    for token in _LORA_TAG_RE.findall(str(prompt or "")):
        parts = token.split(":")
        if len(parts) < 2 or not parts[0].strip():
            continue
        try:
            positional = [part for part in parts[1:] if "=" not in part]
            item = {"name": parts[0], "weight": float(positional[0]) if positional else 1.0}
            positional = []
            for part in parts[1:]:
                if "=" in part:
                    key, value = part.split("=", 1)
                    if key in ("te", "unet"):
                        item[key + "_weight"] = float(value)
                else:
                    positional.append(part)
            if len(positional) > 1 and "unet_weight" not in item:
                item["unet_weight"] = float(positional[1])
            if item.get("te_weight") is not None and item.get("unet_weight") is None and len(positional) < 2:
                item["unet_weight"] = item["te_weight"]
            effective_lora_weights(item)
            result.append(item)
        except (ValueError, TypeError):
            continue
    return result


def effective_lora_weights(item: dict) -> tuple[float, float]:
    """独立值是绝对权重；未指定的一半跟随总权重，保留旧任务语义。"""
    base = float(item.get("weight", 1.0))
    te = base if item.get("te_weight") is None else float(item["te_weight"])
    unet = base if item.get("unet_weight") is None else float(item["unet_weight"])
    if not all(math.isfinite(value) for value in (base, te, unet)):
        raise ValueError("LoRA 权重必须是有限数值")
    return te, unet


def strip_managed_lora_tokens(prompt: Any, loras: Any = None) -> str:
    """只移除本次结构化 LoRA 列表里同名标签，手工 LoRA 标签原样保留。

    结构化 loras 是界面本次明确勾选的来源，标签会由 compose_prompt 重新追加；
    其它标签无法判断是不是用户手写，不能静默删除。
    """
    managed = {str(item.get("name") or "").casefold()
               for item in (loras or []) if isinstance(item, dict) and item.get("name")}

    def replace(match: re.Match) -> str:
        name = str(match.group(1)).split(":", 1)[0].casefold()
        return "" if name in managed else match.group(0)

    return _tidy_comma_gaps(_LORA_TAG_RE.sub(replace, str(prompt or "")))


def compose_prompt(prompt: Any, loras: Any = None) -> str:
    """移除本次受管 LoRA 的旧标签，再按结构化列表各追加一次。

    ``<lora:manual:0.7>`` 这种不在本次 loras 列表里的手工标签会保留；
    结构化列表中的重复项逐份追加，历史提示词里的旧受管标签先移除。
    """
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
    """完整深拷贝；任务参数只允许 JSON 值，copy.deepcopy 足够。"""
    return copy.deepcopy(value)


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value: Any) -> str:
    data = value if isinstance(value, str) else canonical_json(value)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def digest_text(text: Any) -> str:
    return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()


def _redacted(value: Any) -> Any:
    """审计用副本：二进制/base64 字段只留占位，不参与内存与日志扩散。"""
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
    """构造不包含完整提示词的请求摘要。

    ``manual_loras`` 是最终 prompt 里不属于本次结构化列表的标签，用来证明
    手工 LoRA 没有被静默删掉；普通日志仍然只有哈希、长度和名称。
    """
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
    """返回 (prompt, negative, 参数行)。与 A1111 PNG Info 的格式一致。"""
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
        text = re.sub(r"\s*\[[0-9a-f]+\]\s*$", "", text)   # A1111 有时追加短哈希
        for suffix in (".safetensors", ".ckpt", ".pth", ".pt", ".bin"):
            if text.endswith(suffix):
                text = text[:-len(suffix)]
                break
        return text

    left, right = key(expected), key(returned)
    return left == right


def _manual_loras_preserved(expected: list[dict], prompt: str) -> bool:
    """手工标签必须仍在返回 prompt 里，且名称/权重原样（允许顺序变化）。"""
    got = prompt_lora_tags(prompt)
    for item in expected or []:
        name = str(item.get("name") or "")
        weight = float(item.get("weight", 1.0))
        if not any(tag["name"].casefold() == name.casefold()
                   and all(abs(a - b) <= 1e-6 for a, b in zip(effective_lora_weights(tag), effective_lora_weights(item)))
                   for tag in got):
            return False
    return True


def _lora_matches(expected: list[dict], prompt: str,
                  manual: list[dict] | None = None) -> bool:
    """返回的标签必须与「受管 + 手工」两类期望完全一致，不接受凭空多/少。"""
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
    """把 A1111 返回的 infotext 与请求摘要对照；只保留哈希和布尔结果。

    ``response["info"]`` 在 v1.10.1 里是 JSON 字符串；有的后端会直接给 dict。
    取不到 infotext 时明确写 ``available: false``，不伪造“匹配成功”。
    """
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
