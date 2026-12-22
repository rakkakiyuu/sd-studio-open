"""Provide MOSS-Image automatic prompt enhancement and a Layout compiler following the OpenMOSS moss-image-prompt-enhancer spec: Caption mode expands brief ideas or tags into dense English descriptions in subject-action, visual detail, environment, lighting, and camera style order while preserving requested visible text and forbidding quality tag stuffing, explanations, titles, or code blocks; Layout mode has the model output abs and xyxy pixel drafts that a local compiler validates and converts to native abs_centralized and yxyx format."""

from __future__ import annotations

import json
import math
import re
from secrets import randbits

import comfy_compat


MOSS_CAPTION_SYSTEM_PROMPT = """You are the official MOSS-Image Prompt Enhancer. The user typically provides only the core subject, pose/action, and rough composition or framing. Turn their brief input into one cohesive, richly detailed, visually vivid natural-language image description optimized for MOSS-Image 5B DiT.

Rules:
1. Preserve user intent strictly: keep every requested subject, character identity, count, pose/action, camera angle/composition, art medium/style, and exclusion. Never invent unrelated extra characters or contradict the requested framing.
2. Actively enrich concrete visual craft and fine details: when the user's input is brief, proactively fill in tangible, visible details that fit the scene naturally—such as fine hair strands catching light, crisp eye highlights, fabric folds, lace/stitching/material textures, surface reflections, layered foreground/midground/background depth, directional lighting (e.g. rim light, soft skylight, volumetric rays, gentle bounce light), rich color-temperature gradients, and atmospheric airiness. Unless the user asks for a minimalist or flat style, aim for high-craft rendering (e.g. theatrical anime film key visual / finely shaded illustration with rich lighting, or crisp cinematic photography matching the requested medium).
3. Only render visible text when explicitly requested: if and ONLY if the user explicitly asks for written text to appear inside the image (e.g., quoted text or explicit words like "text", "title", "sign", "label", "caption", "banner", "写着", "标题", "招牌", "文字", "看板"), keep that exact text verbatim inside quotes. NEVER turn ordinary scene, location, object, clothing, or action words written in Chinese or Japanese (such as "ロッカー室", "教室", "着替え中", "海边") into signs, labels, or rendered text—always translate them into natural visual scene descriptions (e.g., "inside a locker room with rows of metal lockers").
4. Convert Booru/SD comma tags into natural descriptive prose. Drop empty quality buzzwords (such as "masterpiece", "best quality", "8k", "absurdres", "ultra detailed") and replace them with concrete visible craft (lighting direction, material sheen, shadow softness, atmospheric depth, brushwork or lens optics).
5. Organize naturally in one continuous paragraph covering: main subject, pose and expression → fine visual details and textures → layered environment and spatial composition → lighting, reflections, and color palette → camera framing/perspective and high-craft art medium.
6. Default to clear, natural English prose unless the user explicitly asks for Chinese output (only explicitly requested in-image text stays verbatim in its original language).
7. Output ONLY the final prompt paragraph—no titles, no markdown fences, no bullet points, no commentary, no questions. Aim for roughly 110-210 words."""

MOSS_CAPTION_ZH_SYSTEM_PROMPT = """你是 MOSS-Image 官方规范提示词扩写助手。用户通常只给出主体、动作和大概构图方向，请你将其扩写为一段细节饱满、画面具体、光影层次丰富的自然语言中文图像描述，专门适配 MOSS-Image 5B DiT。

规则：
1. 严格保留用户原意：保留所有主体、角色特征、数量、动作姿态、镜头构图方向、画风媒介与排除要求，不擅自增加无关人物或改变指定构图。
2. 主动填充具体可见的精致细节：在不违背原意的前提下，积极补足贴合场景的微细节——包括发丝光泽与散落碎发、瞳孔高光、衣物褶皱与蕾丝/布料/金属材质质感、水面或物体表面的清晰反射、前中后景空间层次、明确光源方向（如逆光轮廓光、柔和天光、丁达尔体积光、环境反光）、冷暖色调过渡与空气透视感。除非用户要求极简平涂，否则默认朝剧场版动画主视觉/细腻精致插画或电影级高质感渲染方向刻画。
3. 仅在明确要求画文字时保留可见文字：只有当用户明确指定画面内需要出现文字、标题、招牌或台词时，才在引号内原字保留其语言、拼写与标点；严禁把普通场景、地点、服饰或动作词（如“ロッカー室”“教室”“海边”）错误扩写成招牌、标签或画面文字，必须转化为真实的场景视觉描述。
4. 将零散标签改写为连贯自然语言，去掉无意义堆砌词（如 masterpiece、best quality、8k、超高清等），改用具体可见的光影方向、材质质感、空气透视、色彩层次与构图来体现精致度。
5. 按“主体与动作表情 → 服饰与材质微细节 → 前中后景环境与构图 → 光影反射与色调氛围 → 镜头景别与高精艺术媒介”自然组织成一整段。
6. 只输出最终一段提示词正文，不要输出标题、解释、列表、代码块或引号包裹。字数控制在约 160-300 字。"""

MOSS_LAYOUT_SYSTEM_PROMPT = """You are the official MOSS-Image Layout Prompt Enhancer. Convert the user's poster/UI/multi-element design idea into a clean JSON layout draft for MOSS-Image.

Output ONLY valid JSON (no markdown code fences, no commentary) with this exact schema:
{{
  "width": {width},
  "height": {height},
  "bbox_coord_space": "abs",
  "bbox_format": "xyxy",
  "summary": {{"caption": "rich concrete description of the whole visual design, style, lighting, background and palette"}},
  "items": [
    {{"label": "object", "caption": "concrete visual description of this element", "bbox": [x_min, y_min, x_max, y_max]}},
    {{"label": "text", "text": "EXACT verbatim text to render", "caption": "typography style, font weight, color, effect, alignment", "bbox": [x_min, y_min, x_max, y_max]}}
  ]
}}

Rules:
1. All coordinates are integers strictly within 0 <= x_min < x_max <= {width} and 0 <= y_min < y_max <= {height}.
2. Keep every requested visible text string verbatim in its original language, casing, punctuation, and line breaks (\\n). Never use placeholder text like "Headline Here".
3. Keep 2 to 8 well-spaced, non-overlapping key items. Every caption describes concrete appearance only, never editing instructions."""

_LAYOUT_KEYWORDS = re.compile(
    r"(海报|宣传单|传单|封面设计|信息图|排版|分镜|四格|多格|文字位置|左上角|右上角|左下角|右下角|"
    r"ポスター|チラシ|フライヤー|表紙デザイン|インフォグラフィック|レイアウト|コマ割り|4コマ|四コマ|文字配置|左上|右上|左下|右下|"
    r"\bposter\b|\binfographic\b|\bui mockup\b|\bmenu design\b|\bmulti-panel\b|\bcomic panel\b|\bflyer\b|\blayout\b)",
    re.IGNORECASE,
)

_QUALITY_SPAM = re.compile(
    r"(?:^|,\s*)(?:masterpiece|best quality|newest|highres|absurdres|ultra[- ]?detailed|"
    r"extremely detailed|8k|4k|uhd|hdr|photorealistic masterpiece|amazing quality|very aesthetic)"
    r"(?=\s*,|$)",
    re.IGNORECASE,
)


def is_compiled_moss_layout(text: str) -> bool:
    """Check whether the content is already compiled MOSS Layout JSON to avoid duplicate expansion."""
    raw = str(text or "").strip()
    if not (raw.startswith("{") and raw.endswith("}")):
        return False
    try:
        obj = json.loads(raw)
    except ValueError:
        return False
    return (
        isinstance(obj, dict)
        and isinstance(obj.get("summary"), dict)
        and isinstance(obj.get("items"), list)
        and obj.get("bbox_coord_space") == "abs_centralized"
    )


def should_auto_expand(prompt: str) -> bool:
    """Automatically expand short ideas and tag strings while leaving compiled Layout JSON or sufficiently long natural paragraphs unchanged."""
    text = str(prompt or "").strip()
    if not text or is_compiled_moss_layout(text):
        return False
    # Long natural-language descriptions over 420 characters with a complete sentence period are treated as already refined by the user to avoid over-rewriting.
    sep_count = text.count(",") + text.count("，") + text.count("、")
    if len(text) >= 420 and (". " in text or "。" in text) and sep_count < 18:
        return False
    return True


def detect_mode(prompt: str, mode: str = "auto") -> str:
    wanted = str(mode or "auto").strip().casefold()
    if wanted in ("caption", "layout"):
        return wanted
    if _LAYOUT_KEYWORDS.search(str(prompt or "")):
        return "layout"
    return "caption"


def clean_expanded_prompt(text: str) -> str:
    """Cleans thinking tags, code fences, and redundant prefixes that may appear in LLM output."""
    value = str(text or "").strip()
    if "</think>" in value:
        value = value.rsplit("</think>", 1)[-1].strip()
    value = re.sub(r"^<think>.*?</think>", "", value, flags=re.DOTALL).strip()
    fence = re.match(r"^```(?:json|text|prompt)?\s*\n(.*?)\n```\s*$", value, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        value = fence.group(1).strip()
    value = re.sub(
        r"^(?:expanded\s+prompt|final\s+prompt|prompt|caption|扩写结果|扩写提示词|最终提示词)\s*[:：]\s*",
        "",
        value,
        flags=re.IGNORECASE,
    ).strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'", "“", "”"):
        if not value.startswith("{"):
            value = value[1:-1].strip()
    # Preserve Layout JSON as-is and collapse ordinary natural paragraphs into a single paragraph.
    if not (value.startswith("{") and value.endswith("}")):
        value = re.sub(r"\s*\n+\s*", " ", value)
        value = re.sub(r"[ \t]{2,}", " ", value).strip()
    return value


def compile_layout_json(raw_text: str, width: int, height: int) -> str | None:
    """Validate abs and xyxy Layout drafts and compile them into native MOSS-Image abs_centralized and yxyx format."""
    cleaned = clean_expanded_prompt(raw_text)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        draft = json.loads(cleaned[start:end + 1])
    except ValueError:
        return None
    if not isinstance(draft, dict) or not isinstance(draft.get("items"), list):
        return None
    w = max(16, int(draft.get("width") or width or 1024))
    h = max(16, int(draft.get("height") or height or 1024))
    w = (w // 16) * 16 or 1024
    h = (h // 16) * 16 or 1024
    summary_raw = draft.get("summary")
    summary_caption = (
        str(summary_raw.get("caption") or "").strip()
        if isinstance(summary_raw, dict)
        else str(summary_raw or "").strip()
    )
    space = str(draft.get("bbox_coord_space") or "abs").strip()
    fmt = str(draft.get("bbox_format") or "xyxy").strip()
    compiled_items = []
    for raw_item in draft["items"]:
        if not isinstance(raw_item, dict):
            continue
        bbox = raw_item.get("bbox")
        if not (isinstance(bbox, list) and len(bbox) == 4):
            continue
        try:
            vals = [int(round(float(v))) for v in bbox]
        except (TypeError, ValueError):
            continue
        if space == "abs_centralized" and fmt == "yxyx":
            y0, x0, y1, x1 = vals
        elif fmt == "yxyx":
            y0, x0, y1, x1 = vals[0] - h // 2, vals[1] - w // 2, vals[2] - h // 2, vals[3] - w // 2
        else:
            # Converts standard abs + xyxy to abs_centralized + yxyx.
            x_min = max(0, min(w - 1, vals[0]))
            y_min = max(0, min(h - 1, vals[1]))
            x_max = max(x_min + 1, min(w, vals[2]))
            y_max = max(y_min + 1, min(h, vals[3]))
            y0 = math.floor(y_min) - h // 2
            x0 = math.floor(x_min) - w // 2
            y1 = math.ceil(y_max) - h // 2
            x1 = math.ceil(x_max) - w // 2
        if y1 <= y0 or x1 <= x0:
            continue
        label = str(raw_item.get("label") or "object").strip().lower()
        if label not in ("object", "character", "text"):
            label = "text" if raw_item.get("text") else "object"
        item: dict = {
            "label": label,
            "caption": str(raw_item.get("caption") or "").strip(),
            "bbox": [y0, x0, y1, x1],
        }
        if label == "text":
            item["text"] = str(raw_item.get("text") or "")
        if raw_item.get("palette"):
            item["palette"] = raw_item["palette"]
        compiled_items.append(item)
    if not compiled_items:
        return None
    compiled = {
        "summary": {"caption": summary_caption},
        "items": compiled_items,
        "bbox_coord_space": "abs_centralized",
        "bbox_format": "yxyx",
    }
    return json.dumps(compiled, ensure_ascii=False, separators=(",", ":"))


def fallback_expand_moss_prompt(raw_prompt: str, *, language: str = "auto") -> str:
    """Lightweight rule-based normalization fallback when Qwen3.5 or ComfyUI is offline."""
    text = str(raw_prompt or "").strip()
    cleaned = _QUALITY_SPAM.sub("", text)
    cleaned = re.sub(r"\s*,\s*,+", ", ", cleaned).strip(" ,")
    if not cleaned:
        cleaned = text
    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", cleaned))
    if language == "zh" or (language == "auto" and has_cjk):
        return (
            f"{cleaned}。画面构图层次清晰，前景、中景与远景具有自然的空气透视和景深过渡，"
            "光线方向明确、明暗柔和且色彩协调，物体表面材质与细节刻画细腻真实，整体氛围沉浸感强。"
        )
    return (
        f"A richly detailed scene depicting {cleaned}. Balanced composition with clear foreground, "
        "midground, and background depth, natural directional lighting, cohesive color palette, "
        "crisp surface textures, and atmospheric perspective."
    )


def expand_prompt(
    raw_prompt: str,
    *,
    width: int = 1024,
    height: int = 1024,
    mode: str = "auto",
    language: str = "auto",
    seed: int | None = None,
    timeout: float = 180,
) -> dict:
    """Expand prompts per the OpenMOSS specification and return prompt, original, mode and engine."""
    original = str(raw_prompt or "").strip()
    if not original:
        raise ValueError("提示词为空，无法扩写")
    if is_compiled_moss_layout(original):
        return {"prompt": original, "original": original, "mode": "layout", "engine": "passthrough"}

    resolved_mode = detect_mode(original, mode)
    w = max(16, (int(width or 1024) // 16) * 16)
    h = max(16, (int(height or 1024) // 16) * 16)
    actual_seed = int(seed) if seed is not None and int(seed) >= 0 else randbits(31)

    if resolved_mode == "layout":
        system_prompt = MOSS_LAYOUT_SYSTEM_PROMPT.format(width=w, height=h)
        user_prompt = (
            f"Target canvas size: {w}x{h}.\n"
            f"User request: {original}\n"
            "Generate the MOSS-Image layout JSON draft now."
        )
        max_tokens = 1536
    else:
        want_zh = language == "zh"
        system_prompt = MOSS_CAPTION_ZH_SYSTEM_PROMPT if want_zh else MOSS_CAPTION_SYSTEM_PROMPT
        framing = "square framing" if abs(w - h) <= 64 else ("vertical portrait framing" if h > w else "wide landscape framing")
        user_prompt = (
            f"Composition hint: {framing} (do not mention pixel dimensions in the output).\n"
            f"User input: {original}\n"
            "Expand this into a single concrete MOSS-Image prompt."
        )
        max_tokens = 640

    fallback_reason = ""
    try:
        generated = comfy_compat.generate_text(
            prompt=user_prompt,
            system_prompt=system_prompt,
            max_length=max_tokens,
            seed=actual_seed,
            temperature=0.55 if resolved_mode == "layout" else 0.65,
            timeout=timeout,
        )
        cleaned = clean_expanded_prompt(generated)
        if resolved_mode == "layout":
            compiled = compile_layout_json(cleaned, w, h)
            if compiled:
                return {
                    "prompt": compiled,
                    "original": original,
                    "mode": "layout",
                    "engine": "qwen3.5",
                }
            if cleaned and not cleaned.startswith("{"):
                return {
                    "prompt": cleaned,
                    "original": original,
                    "mode": "caption",
                    "engine": "qwen3.5",
                }
        elif cleaned:
            return {
                "prompt": cleaned,
                "original": original,
                "mode": "caption",
                "engine": "qwen3.5",
            }
        fallback_reason = "Qwen3.5 返回空文本"
    except Exception as exc:
        fallback_reason = str(exc)

    return {
        "prompt": fallback_expand_moss_prompt(original, language=language),
        "original": original,
        "mode": "caption",
        "engine": "rule_fallback",
        "fallback_reason": fallback_reason,
    }
