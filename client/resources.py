"""Scan base models, LoRAs, upscalers, and samplers; since A1111 v1.10.1 lacks /sdapi/v1/loras, scan LoRAs and base models from the filesystem and supplement samplers, upscalers, and titles from the API when online."""

from __future__ import annotations

import hashlib
import html as html_lib
import json
import os
import re
import shutil
import struct
import threading
import time
from collections import Counter
from datetime import datetime
from pathlib import Path, PurePosixPath

import a1111
import comfy_compat
from comfy_workflow import (
    ANIMA_ENCODER, ANIMA_VAE, LATENT_RESIZERS, MOSS_ENCODERS, MOSS_VAES,
    SPLIT_MODEL_FAMILIES, is_anima_model, is_moss_model, workflow_capabilities,
)
import model_generation_presets
import settings_store
from file_delete import permanent_delete, model_companions
from paths import (A1111_CKPT_DIR, A1111_DIR, A1111_MODELS, COVERS_DIR, DEFAULT_SETTINGS,
                   LORA_FAVORITES_PATH, LORA_TRIGGERS_PATH, MODEL_FAMILIES_PATH,
                   SETTINGS_PATH)
from negative_prompts import default_negative_for_model

CKPT_DIR = A1111_CKPT_DIR
DIFFUSION_MODELS_DIR = A1111_MODELS / "diffusion_models"
ESRGAN_DIR = A1111_MODELS / "ESRGAN"

WEIGHT_EXT = {".safetensors", ".ckpt", ".pt"}
COMFY_MODEL_LOADERS = {
    "checkpoint": ("CheckpointLoaderSimple", "ckpt_name", "checkpoints"),
    "unet": ("UNETLoader", "unet_name", "diffusion_models"),
    "lora": ("LoraLoader", "lora_name", "loras"),
    "controlnet": ("ControlNetLoader", "control_net_name", "controlnet"),
    "vae": ("VAELoader", "vae_name", "vae"),
    "upscale": ("UpscaleModelLoader", "model_name", "upscale_models"),
}

# Base model / LoRA generation: A1111 applies LoRA by key names and shapes, so mismatched generations apply only partially (the text-encoder half is dropped) and log only a debug line, making it look loaded but ineffective; the UI must clearly show each LoRA generation.
FAMILY_LABELS = {
    "sd15": "SD 1.5 系",
    "sd2": "SD 2.x 系",
    "sdxl": "SDXL 系",
    "anima": "Anima",
    "moss_image": "MOSS-Image",
    "other": "其它架构",
}

# Training target identifies whether a LoRA covers the main model UNet or DiT or the text encoder using kohya key prefixes lora_unet and lora_te, with stable internal keys unet and both mapped to display names by base family.
TRAIN_TARGET_LABELS = {
    "unet": "UNet",
    "te": "TE",
    "both": "UNet+TE",
    "dit": "DiT",
    "dit_both": "DiT+TE",
    "other": "未识别",
}


def train_target_label(target: str, family: str = "") -> str:
    """Show LoRA training components by base model family."""
    key = str(target or "").casefold()
    if str(family or "").casefold() in SPLIT_MODEL_FAMILIES:
        key = {"unet": "dit", "both": "dit_both"}.get(key, key)
    return TRAIN_TARGET_LABELS.get(key, "未识别")

# The cross-attention context dimension is the real generation fingerprint: SD1.5 is 768, SD2.x is 1024, and SDXL is 2048; do not use the maximum tensor dimension because the vocabulary matrix has 49408 rows and ff.proj has 10240 columns in both SD1.5 and SDXL, which misclassifies SD1.5 as SDXL.
_CROSS_DIM_SDXL = 1536
_CROSS_DIM_SD2 = 900
_CROSS_DIM_SD15 = 512

# Maps Civitai baseModel names such as Illustrious and SD 1.5 to generation codes; order matters and the first match wins, with Illustrious, Pony V6 XL, and NoobAI using the SDXL architecture.
_DECLARED_FAMILY_KEYS = (
    ("moss-image", "moss_image"), ("moss image", "moss_image"), ("moss_image", "moss_image"),
    ("auraflow", "other"),
    ("flux", "other"), ("sd 3", "other"), ("sd3", "other"),
    ("anima", "anima"),
    ("sdxl", "sdxl"), ("illustrious", "sdxl"), ("noob", "sdxl"), ("pony", "sdxl"),
    ("sd 2", "sd2"), ("sd2", "sd2"),
    ("sd 1", "sd15"), ("sd1", "sd15"),
)
_PONY_V7 = re.compile(r"\bpony[\s_-]*(?:diffusion[\s_-]*)?(?:v(?:ersion)?[\s_-]*)?7(?!\d)", re.I)

_cache: dict = {"at": 0.0, "data": None}
_cache_lock = threading.Lock()
_cache_revision = time.time_ns() // 1000
_TTL = 30.0
# The resource list relies mainly on local scanning with A1111 only supplementing names, so give A1111 a very short timeout to keep a 56-second cold start or a stopped backend from delaying the whole list, which once took 89 seconds for base models and LoRAs when mobile opened during cold start.
LIST_TIMEOUT = 2.5
_refresh_lock = threading.Lock()
_refreshing = {"on": False}
_header_cache: dict = {}

# Cache for family detection keyed by file path with value (mtime, family); base models are 7GB, so avoid rereading headers on every resource refresh and reuse the last result when the file is unchanged.
_family_cache: dict[str, tuple[float, str]] = {}

# When a self-imported base model lacks Civitai or training metadata, let users specify SDXL or Anima on the model page; key by hash of the absolute file path to avoid mismatch when ComfyUI returns a relative name with subdirectories, and require reselection after the file is moved or renamed.
_family_overrides_lock = threading.RLock()
_family_overrides_cache: dict = {"at": None, "data": {}}
_MANUAL_FAMILIES = {"sdxl", *SPLIT_MODEL_FAMILIES}

# Cache training target detection like generation detection, avoiding rescanning thousands of keys across hundreds of epoch snapshots.
_target_cache: dict[str, tuple[float, str]] = {}

# Map LoRA name to cover file refreshed on every list_loras call for /api/lora/cover, which receives only a name and relies on this map to locate the file on disk.
_cover_targets: dict[str, str] = {}

# Manually edited triggers in data/lora_triggers.json are stored by LoRA group name and take effect immediately; the cache expires by file mtime and is updated on write to avoid an extra read.
_triggers_lock = threading.Lock()
_triggers_cache: dict = {"at": None, "data": {}}

# LoRA favorites are stored by group and base in a file independent of the model scan cache, so epoch changes or restarts do not lose them.
_favorites_lock = threading.Lock()
_favorites_cache: dict = {"at": None, "data": set()}

# Fallback sampler list when the backend is offline, aligned with common A1111 1.10 options.
FALLBACK_SAMPLERS = [
    "Euler a", "Euler", "LMS", "Heun", "DPM2", "DPM2 a", "DPM++ 2S a",
    "DPM++ 2M", "DPM++ SDE", "DPM++ 2M SDE", "DPM++ 3M SDE",
    "Restart", "DDIM", "UniPC", "ER SDE",
]
FALLBACK_SCHEDULERS = ["Automatic", "Karras", "Exponential", "SGM Uniform", "Normal", "Simple"]
FALLBACK_UPSCALERS = ["4x-UltraSharp", "4x_NMKD-Superscale-SP_178000_G", "R-ESRGAN 4x+ Anime6B",
                      "R-ESRGAN 4x+", "ESRGAN_4x", "Lanczos", "Nearest",
          "Latent (nearest-exact)", "None"]


def load_settings() -> dict:
    """Use the same normalization rules and file lock as the HTTP write entry points."""
    return settings_store.load(SETTINGS_PATH, DEFAULT_SETTINGS)


def _dedupe(items) -> list:
    """Deduplicates while preserving order when backend and local fallback lists overlap."""
    seen: set = set()
    out = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _iter_weights(folder: Path):
    if not folder.exists():
        return
    for path in sorted(folder.rglob("*")):
        # Skip kohya *-state directories: they also contain model.safetensors but hold optimizer and training state, not usable LoRA.
        if any(part.endswith("-state") for part in path.parts):
            continue
        if path.is_file() and path.suffix.lower() in WEIGHT_EXT:
            try:
                stat = path.stat()
            except OSError:
                continue
            yield path, stat


# LoRA trigger tags.

def family_from_base(base: str) -> str:
    """Map author-declared base model text to generations as found in downloaded .civitai.info files."""
    text = (base or "").strip().lower()
    if not text:
        return ""
    if _PONY_V7.search(text):
        return "other"
    for key, family in _DECLARED_FAMILY_KEYS:
        if key in text:
            return family
    return "other"


def _checkpoint_family_key(path: Path | None) -> str:
    if not path:
        return ""
    try:
        identity = str(path.resolve()).casefold()
    except OSError:
        identity = str(path.absolute()).casefold()
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def _read_checkpoint_family_items() -> dict[str, str]:
    try:
        data = json.loads(MODEL_FAMILIES_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, dict):
        return {}
    return {
        str(key).casefold(): str(value).casefold()
        for key, value in items.items()
        if str(key) and str(value).casefold() in _MANUAL_FAMILIES
    }


def load_checkpoint_family_overrides() -> dict[str, str]:
    try:
        mtime = MODEL_FAMILIES_PATH.stat().st_mtime_ns
    except OSError:
        _family_overrides_cache.update({"at": None, "data": {}})
        return {}
    if _family_overrides_cache.get("at") == mtime:
        return dict(_family_overrides_cache.get("data") or {})
    data = _read_checkpoint_family_items()
    _family_overrides_cache.update({"at": mtime, "data": data})
    return dict(data)


def _write_checkpoint_family_items(items: dict[str, str]) -> None:
    MODEL_FAMILIES_PATH.parent.mkdir(parents=True, exist_ok=True)
    temp = MODEL_FAMILIES_PATH.with_suffix(MODEL_FAMILIES_PATH.suffix + ".tmp")
    payload = {"version": 1, "items": dict(sorted(items.items()))}
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temp, MODEL_FAMILIES_PATH)
    _family_overrides_cache.update({
        "at": MODEL_FAMILIES_PATH.stat().st_mtime_ns,
        "data": dict(items),
    })


def _drop_checkpoint_family_override(path: Path | None) -> None:
    key = _checkpoint_family_key(path)
    if not key:
        return
    with _family_overrides_lock:
        items = _read_checkpoint_family_items()
        if key not in items:
            return
        items.pop(key, None)
        _write_checkpoint_family_items(items)


def _safetensors_header(path: Path) -> dict:
    """Read only the safetensors JSON header without loading weights, staying millisecond-fast even for a 7 GB base model."""
    # A full LoRA set with every epoch snapshot has hundreds of files whose headers would all be read on rescan, so cache by path, mtime, and size to skip unchanged files.
    try:
        stat = path.stat()
        key = (str(path), stat.st_mtime_ns, stat.st_size)
    except OSError:
        return {}
    if key in _header_cache:
        return _header_cache[key]
    try:
        with open(path, "rb") as fh:
            raw_len = fh.read(8)
            if len(raw_len) != 8:
                return {}
            (length,) = struct.unpack("<Q", raw_len)
            if not 0 < length < 200_000_000:
                return {}
            header = json.loads(fh.read(length).decode("utf-8"))
    except (OSError, struct.error, json.JSONDecodeError, UnicodeDecodeError):
        return {}
    header = header if isinstance(header, dict) else {}
    if len(_header_cache) > 3000:       # Simple anti-bloat rule: clear and rebuild when directory changes are too frequent.
        _header_cache.clear()
    _header_cache[key] = header
    return header


def weight_package_layout(path: Path) -> str:
    """Classify a safetensors header as a full checkpoint, standalone diffusion weights or a LoRA."""
    if path.suffix.casefold() != ".safetensors":
        return "unknown"
    keys = [str(key).casefold() for key in _safetensors_header(path)
            if key != "__metadata__"]
    has_diffusion = any(
        "diffusion_model" in key
        or key.startswith(("unet.", "model.unet.", "lora_unet", "lora_transformer",
                           "transformer_blocks.", "joint_blocks.",
                           "double_blocks.", "single_blocks."))
        or (key.startswith("net.") and ".blocks." in key)
        for key in keys
    )
    has_text = any(
        key.startswith(("cond_stage_model.", "conditioner.", "text_encoder", "text_encoders",
                        "clip_l.", "clip_g.", "t5.", "t5xxl.", "lora_te", "lora_text_encoder"))
        or "_te1_" in key or "_te2_" in key
        for key in keys
    )
    has_vae = any(
        key.startswith(("first_stage_model.", "vae.", "vae_model."))
        for key in keys
    )
    has_lora = any(key.startswith(("lora_unet", "lora_te", "lora_transformer"))
                   or ".lora_" in key for key in keys)
    if has_lora:
        return "lora"
    if has_diffusion and (has_text or has_vae):
        return "checkpoint"
    if has_diffusion:
        return "diffusion_model"
    return "unknown"


def comfy_model_dir(kind: str, *, name: str = "", base_model: str = "",
                    package_layout: str = "") -> Path:
    """Returns ComfyUI model root subdirectories matching the Civitai type and actual packaged format."""
    kind_key = str(kind or "").casefold()
    if kind_key in {"lora", "locon", "lycoris"}:
        return A1111_MODELS / COMFY_MODEL_LOADERS["lora"][2]
    if "controlnet" in kind_key:
        return A1111_MODELS / COMFY_MODEL_LOADERS["controlnet"][2]
    if kind_key == "vae":
        return A1111_MODELS / COMFY_MODEL_LOADERS["vae"][2]
    if "upscal" in kind_key:
        return A1111_MODELS / COMFY_MODEL_LOADERS["upscale"][2]
    if kind_key == "checkpoint":
        family = family_from_base(base_model)
        diffusion_only = package_layout == "diffusion_model"
        if diffusion_only or family in SPLIT_MODEL_FAMILIES or is_anima_model(name) or is_moss_model(name):
            return DIFFUSION_MODELS_DIR
        return A1111_MODELS / COMFY_MODEL_LOADERS["checkpoint"][2]
    raise ValueError(f"不支持的 ComfyUI 模型类型：{kind or '未知'}")


def _apply_comfy_visibility(records: dict[str, dict],
                            options_by_loader: dict[str, list[str]]) -> None:
    """Verify local records against actual ComfyUI loader results to prevent entries listed but unavailable to nodes."""
    for record in records.values():
        if not record.get("supported"):
            continue
        loader = record["loader"]
        options = options_by_loader.get(loader)
        if options is None:
            continue
        matched = comfy_compat.match_model_option(str(record.get("name") or ""), options)
        if matched:
            record["name"] = matched
            record["loader"] = loader
            record["available"] = True
            continue
        record["available"] = False
        record["supported"] = False
        expected = COMFY_MODEL_LOADERS[loader]
        record["unsupported_reason"] = (
            f"ComfyUI 的 {expected[0]} 看不到此文件或名字不唯一；"
            f"应检查 {expected[2]} 目录"
        )


def read_lora_metadata(path: Path) -> dict:
    """Extract LoRA or base model training metadata such as kohya __metadata__ entries."""
    header = _safetensors_header(path)
    meta = header.get("__metadata__")
    return meta if isinstance(meta, dict) else {}


def guess_family(path: Path) -> str:
    """Identify the model generation as sd15, sd2 or sdxl or an empty string when unknown, mainly from cross-attention context dimension (768, 1024, 2048) with key-name fallback for partial LoRAs and mtime caching."""
    try:
        stat = path.stat()
    except OSError:
        return ""
    key = str(path)
    cached = _family_cache.get(key)
    if cached is not None and cached[0] == stat.st_mtime:
        return cached[1]

    header = _safetensors_header(path)
    keys = [k for k in header if k != "__metadata__"]
    metadata = header.get("__metadata__")
    signatures = ("shared_block_modulation.weight", "layers.0.proj.ffn_up_gate.weight")
    if all(any(name.endswith(signature) for name in keys) for signature in signatures):
        _family_cache[key] = (stat.st_mtime, "moss_image")
        return "moss_image"
    if isinstance(metadata, dict):
        declared = " ".join(str(metadata.get(key) or "") for key in (
            "modelspec.architecture",
            "ss_base_model_version",
            "ss_sd_model_name",
            "ss_network_module",
        )).casefold()
        family = family_from_base(declared)
        if family in SPLIT_MODEL_FAMILIES:
            _family_cache[key] = (stat.st_mtime, family)
            return family

    cross = 0
    for name in keys:
        info = header.get(name)
        if not isinstance(info, dict):
            continue
        low = name.lower()
        if "attn2" not in low or "to_k" not in low:
            continue
        shape = [int(x) for x in (info.get("shape") or []) if isinstance(x, int)]
        if shape:
            cross = max(cross, shape[-1])

    if cross >= _CROSS_DIM_SDXL:
        family = "sdxl"
    elif cross >= _CROSS_DIM_SD2:
        family = "sd2"
    elif cross >= _CROSS_DIM_SD15:
        family = "sd15"
    else:
        joined = " ".join(keys).lower()
        if any(s in joined for s in ("_te2_", "te1_text_model", "text_model_2",
                                     "embedders.1", "input_blocks", "attentions_1",
                                     "attentions_2")):
            family = "sdxl"
        elif any(s in joined for s in ("_te_text_model", "down_blocks", "up_blocks",
                                       "mid_block", "attentions_0")):
            family = "sd15"
        else:
            family = ""
    _family_cache[key] = (stat.st_mtime, family)
    return family


def guess_train_target(path: Path) -> str:
    """Determines whether a LoRA trains unet, te, or both halves from keys only, returning an empty string when unknown and caching by mtime; both is the default when both halves are present."""
    try:
        stat = path.stat()
    except OSError:
        return ""
    key = str(path)
    cached = _target_cache.get(key)
    if cached is not None and cached[0] == stat.st_mtime:
        return cached[1]

    target = train_target_from_header(_safetensors_header(path))
    _target_cache[key] = (stat.st_mtime, target)
    return target


def train_target_from_header(header: dict) -> str:
    has_unet = has_te = False
    for name in header:
        if name == "__metadata__":
            continue
        low = name.lower()
        if low.startswith(("lora_unet", "unet", "model.diffusion_model")) or "diffusion_model" in low:
            has_unet = True
        elif (low.startswith(("lora_te", "lora_text_encoder", "te1", "te2",
                              "text_encoder", "text_encoders"))
              or "_te1_" in low or "_te2_" in low):
            # Check the TE prefix after UNet because lora_unet_..._attn2_to_q contains no te1, te2, or text_encoder, and lora_te1_... is not caught by the UNet rule.
            has_te = True
        if has_unet and has_te:
            break

    if has_unet and has_te:
        target = "both"
    elif has_unet:
        target = "unet"
    elif has_te:
        target = "te"
    else:
        target = ""
    return target


def _split_trigger_groups(entries) -> list[dict]:
    """Preserve raw trigger lines for display and cleanup without using line count or first words for outfit grouping."""
    rows: list[list[str]] = []
    for item in entries or []:
        parts = [p.strip() for p in str(item).split(",") if p.strip()]
        if parts:
            rows.append(parts)
    if not rows:
        return []
    if not any(len(row) > 1 for row in rows):
        merged: list[str] = []
        for row in rows:
            for tag in row:
                if tag not in merged:
                    merged.append(tag)
        return [{"token": merged[0] if merged else "", "tags": merged,
                 "prompt": ", ".join(merged)}]
    return [{"token": row[0], "tags": row, "prompt": ", ".join(row)} for row in rows]


def _key_words(text: str) -> list[str]:
    """Split camelCase in English filename or tag words before matching so names like cocoaHoto_XL match author-written hoto cocoa."""
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", str(text or ""))
    return [w.lower() for w in re.findall(r"[A-Za-z0-9]+", spaced) if w]


# Outfit grouping
#
# 2026-10-17 (T-20261017-02) parsing fix: a character-only first line becomes base triggers with no default outfit, a name-only first line plus appearance second line merges into base triggers, mismatched structures stay ungrouped with original words, and per-line same-prefix tokens remain separate; author description titles win, then trainedWords author lines, otherwise ungrouped, and schema <= 2 guessed groupings are invalidated and reparsed; 1.8.17 also recognizes author prompts in Label: prompt, [Label], or HTML headings.
# Invalidate old schema 3 sidecars and reparse with the new parser; numbered outfits may use trilingual titles without generic length limits and character in an English intro is not a base tag.
GROUP_SCHEMA = 8
GROUP_PARSER = "2026-11-19-base-and-appearance"
GROUP_SIDECAR_SUFFIX = ".lora_groups.json"

_APPEARANCE_RE = re.compile(
    r"(?i)(?<![a-z])(hair|bangs?|eyes?|eyebrows?|sidelocks?|twintails?|braids?|buns?|ahoge|"
    r"skin|breasts?|mature|freckles|mole|make-?up|cosmetics|horns?|tails?|wings?|ears?|fangs?|teeth|"
    r"complexion|heterochromia|loli|shota)(?![a-z])"
    r"|发|头发|发色|瞳|眼|肤色|刘海|呆毛|角|尾巴|翅膀")
_CLOTHING_RE = re.compile(
    r"(?i)(?<![a-z])(uniform|dress|skirt|shirt|blouse|sweater|cardigan|jacket|coat|"
    r"hoodie|pants|shorts|thighhighs?|socks?|stockings?|pantyhose|bikini|swimsuit|"
    r"pajamas?|lingerie|boots?|shoes?|loafers|sandals|heels?|bowtie|necktie|ribbon|"
    r"belt|gloves?|hat|cap|scarf|armor|cape|robe|kimono|yukata|qipao|hanfu|apron|"
    r"vest|trousers|jeans|leggings|slippers|thigh strap|zettai ryouiki|"
    r"bra|panties|underwear|corset|bodysuit|leotard|"
    r"detached sleeves|barefoot|bare legs|off shoulder|sleeveless|long sleeves|"
    r"short sleeves|collared|pleated|frilled|layered|double-breasted)(?![a-z])"
    r"|衣|裙|裤|袜|鞋|帽|外套|毛衣|衬衫|校服|制服|睡衣|泳装|比基尼|礼服|旗袍|汉服")

_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s*(.+?)\s*#*\s*$")
_BOLD_HEADING_RE = re.compile(r"^\s*(?:\*\*|__)(.+?)(?:\*\*|__)\s*$")
_PROMPT_PREFIX_RE = re.compile(
    r"^\s*(?:prompt|positive|tags?|trigger words?|触发词|提示词|正向)\s*[:：]\s*(.+)$",
    re.I)
_BASE_TITLE_RE = re.compile(
    r"(?i)(base|character|appearance|body|face|本体|基础|外貌|素体|角色)")
_OUTFIT_TITLE_RE = re.compile(
    r"(?i)(outfit|clothes|clothing|dress|uniform|wear|衣装|服装|服饰|穿搭)")
_AUTHOR_OUTFIT_TITLE_RE = re.compile(
    r"(?i)(outfit|clothes|clothing|dress|uniform|casual|pajamas?|swim|bikini|sweater|"
    r"衣装|服装|校服|制服|私服|睡衣|泳装|毛衣|家居)")
_GENERIC_CHARACTER_TOKENS = {
    "1girl", "1boy", "2girls", "2boys", "solo", "solo focus", "multiple girls",
    "multiple boys", "male focus", "female focus", "official art", "anime style",
    "realistic", "style", "character", "appearance", "base",
}
_GENERIC_TITLE_STOP_RE = re.compile(
    r"(?i)(tip|example|recommend|strength|weight|how\s+to|usage|note|"
    r"说明|提示|示例|推荐|权重|用法|注意|教程)")
_NUMBERED_OUTFIT_TITLE_RE = re.compile(r"^\s*\d{1,2}(?:[.)、:：-]|\s)\s*\S")


def _token_key(tag: str) -> str:
    """Normalize labels for comparison by removing weights, brackets and extra whitespace and lowercasing."""
    text = re.sub(r":\s*[0-9]*\.?[0-9]+", "", str(tag or ""))
    text = re.sub(r"[()\[\]{}]", " ", text)
    return re.sub(r"\s+", " ", text.lower()).strip()


def _looks_like_clothing(tag: str) -> bool:
    text = str(tag or "")
    if "hair" in text.lower():          # hair bow and hair flower are hair accessories, not clothes.
        return False
    return bool(_CLOTHING_RE.search(text))


def _looks_like_body_accessory(tag: str) -> bool:
    """Common pure hair accessories in appearance rows that must not invalidate the base terms just because the row matches clothing."""
    return bool(re.fullmatch(
        r"(?i)(?:(?:light|dark|red|pink|blue|green|yellow|purple|black|white|orange|"
        r"brown|grey|gray|golden)\s+)?(?:ribbon|bow|hairband|hair clip|hairpin)",
        str(tag or "").strip(),
    ))


def _row_is_body(tags) -> bool:
    """Decide whether a line describes a character body or appearance rather than an outfit; since authors may use hair ornaments like black bow without clothing words, require no explicit clothing and at least one appearance feature rather than matching every word."""
    tags = [str(t).strip() for t in (tags or []) if str(t).strip()]
    if not tags:
        return False
    if any(_looks_like_clothing(t) and not _looks_like_body_accessory(t) for t in tags):
        return False
    return any(_APPEARANCE_RE.search(t) for t in tags)


def _unique_label(label: str, used: set) -> str:
    label = str(label or "").strip()
    if not label:
        return ""
    if label not in used:
        used.add(label)
        return label
    index = 2
    while f"{label} #{index}" in used:
        index += 1
    label = f"{label} #{index}"
    used.add(label)
    return label


def _dedupe_id(token: str, used: dict) -> str:
    """Preserve separate groups when one token has multiple lines, as with Lacrimosa cosb, and add deduplication suffixes."""
    token = str(token or "").strip()
    used[token] = used.get(token, 0) + 1
    return token if used[token] == 1 else f"{token} #{used[token]}"


def _distinct_self_tokens(rows) -> bool:
    """Detect Lacrimosa-style triggers where every line starts with an independent trigger under the same prefix, so no single line is chosen as a shared base word."""
    if len(rows) < 2 or "_" not in rows[0][0]:
        return False
    prefix = rows[0][0].split("_", 1)[0].lower()
    first_low = rows[0][0].lower()
    return all("_" in row[0] and row[0].lower().startswith(prefix + "_")
               and row[0].lower() != first_low for row in rows[1:])


def _distinct_self_structure(rows) -> bool:
    """Treats Lacrimosa-style complete independent lines as separate outfits only when each has the same token prefix and full appearance plus clothing content, otherwise leaving them ungrouped to avoid splitting ordinary lists."""
    if not _distinct_self_tokens(rows):
        return False
    for row in rows:
        if not any(_APPEARANCE_RE.search(t) for t in row):
            return False
        if not any(_looks_like_clothing(t) for t in row):
            return False
    return True


def _shared_base_variants(rows, lora_name: str) -> dict | None:
    """Detect duplicate character base lines with same-prefix version tokens that share character, hair, and eye terms but distinguish outfits via tokens like hotoriA and hotoriB, enabling the split only when the version token clearly follows the LoRA name prefix."""
    if len(rows) < 2:
        return None
    anchor = _token_key(rows[0][0])
    if not anchor or any(_token_key(row[0]) != anchor for row in rows):
        return None
    name_parts = [
        re.sub(r"[^a-z0-9]+", "", word.lower())
        for word in _key_words(lora_name)
    ]
    prefixes = [part for part in name_parts if len(part) >= 4]
    if not prefixes:
        return None
    common_keys = {
        _token_key(tag)
        for tag in rows[0]
    }
    for row in rows[1:]:
        common_keys &= {_token_key(tag) for tag in row}
    variant_tokens: list[str] = []
    for row in rows:
        candidates = []
        for tag in row[1:]:
            key = _token_key(tag)
            compact = re.sub(r"[^a-z0-9]+", "", key)
            if (not key or key in common_keys or not any(compact.startswith(prefix)
                                                         for prefix in prefixes)
                    or _looks_like_clothing(tag) or _APPEARANCE_RE.search(tag)):
                continue
            candidates.append(tag)
        if not candidates:
            return None
        variant_tokens.append(sorted(candidates, key=lambda tag: (len(tag), tag))[0])
    if len({_token_key(tag) for tag in variant_tokens}) != len(variant_tokens):
        return None
    base = [
        tag for tag in rows[0]
        if _token_key(tag) in common_keys
        and tag not in variant_tokens
        and not _looks_like_clothing(tag)
        and (_APPEARANCE_RE.search(tag)
             or _token_key(tag) in _GENERIC_CHARACTER_TOKENS
             or _looks_like_base_tag(tag, lora_name))
    ]
    if not base or not any(_looks_like_clothing(tag) for row in rows for tag in row):
        return None
    return {"base": base, "variant_tokens": variant_tokens}


def _author_row_structure(rows, lora_name: str) -> dict | None:
    """Recognize only explicit trainedWords line layouts where the first line holds character anchor plus appearance or the first two lines hold character name and appearance, with each later line defining an outfit and otherwise staying ungrouped."""
    if len(rows) < 2:
        return None
    first = rows[0]
    if not first:
        return None
    anchor = _looks_like_base_tag(first[0], lora_name)
    if not anchor:
        compact = re.sub(r"[^a-z0-9]+", "", first[0].lower())
        anchor = (
            compact
            and len(compact) >= 6
            and first[0].casefold() not in _GENERIC_CHARACTER_TOKENS
            and not _APPEARANCE_RE.search(first[0])
            and not _looks_like_clothing(first[0])
        )
    if not anchor:
        return None
    if _looks_like_clothing(first[0]):
        return None
    if len(first) == 1:
        if len(rows) < 3 or not _row_is_body(rows[1]):
            return None
        base = [first[0], *rows[1]]
        base_rows = {0, 1}
        base_source = "name+appearance(2行)"
    else:
        if not _row_is_body(first[1:]):
            return None
        base = list(first)
        base_rows = {0}
        base_source = "name+appearance"
    outfit_rows: list[int] = []
    ignored_rows: list[int] = []
    saw_clothing = False
    for index in range(len(rows)):
        if index in base_rows:
            continue
        if any(_looks_like_clothing(t) for t in rows[index]):
            outfit_rows.append(index)
            saw_clothing = True
        elif not saw_clothing:
            return None
        else:
            # Authors sometimes append prop or action lines; keep them in raw triggers but do not treat them as an outfit, since outfit groups include only lines with clothing tags.
            ignored_rows.append(index)
    if not outfit_rows:
        return None
    return {"base": base, "base_rows": base_rows,
            "outfit_rows": outfit_rows, "ignored_rows": ignored_rows,
            "base_source": base_source}


def _prefix_len(left: str, right: str) -> int:
    size = 0
    for a, b in zip(str(left or ""), str(right or "")):
        if a != b:
            break
        size += 1
    return size


def _author_prefixed_outfits(rows, lora_name: str) -> dict | None:
    """Enable Flare-style multi-line outfits only when at least two clothing tokens share a sufficiently long prefix with the LoRA noun root or the first-line character token, avoiding splitting ordinary multi-line prompts."""
    if len(rows) < 3 or not _row_is_body(rows[0]):
        return None
    identity = re.sub(r"[^a-z0-9]+", "", rows[0][0].lower())
    roots = [
        value for value in (
            re.sub(r"[^a-z0-9]+", "", str(lora_name or "").lower()),
            identity,
        ) if len(value) >= 4
    ]
    if not roots:
        return None
    outfit_rows: list[int] = []
    ignored_rows: list[int] = []
    tokens: list[str] = []
    for index, row in enumerate(rows[1:], start=1):
        token = str(row[0] if row else "")
        compact = re.sub(r"[^a-z0-9]+", "", token.lower())
        shared = max((_prefix_len(compact, root) for root in roots), default=0)
        if (shared >= 4 and len(compact) >= shared + 2
                and any(_looks_like_clothing(tag) for tag in row[1:])):
            outfit_rows.append(index)
            tokens.append(token)
        else:
            ignored_rows.append(index)
    if len(outfit_rows) < 2 or len({_token_key(token) for token in tokens}) != len(tokens):
        return None
    return {
        "base": list(rows[0]),
        "base_rows": {0},
        "outfit_rows": outfit_rows,
        "ignored_rows": ignored_rows,
        "base_source": "author_body_row",
        "prefixed_tokens": tokens,
    }


def _description_text(description: str) -> str:
    """Converts Civitai HTML or Markdown descriptions into line-parsable plain text."""
    text = str(description or "")
    if not text:
        return ""
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", "", text)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</(p|div|li|tr|h[1-6]|pre|blockquote)>", "\n", text)
    text = re.sub(r"(?i)<h([1-6])[^>]*>", lambda m: "\n" + "#" * int(m.group(1)) + " ", text)
    text = re.sub(r"(?i)</?pre[^>]*>", "\n", text)
    text = re.sub(r"(?i)</?code[^>]*>", "`", text)
    text = re.sub(r"<[^>]+>", "", text)
    return html_lib.unescape(text)


def _description_sections(description: str) -> list[dict]:
    """Split HTML into title blocks returning objects with title and lines."""
    lines = _description_text(description).splitlines()
    sections: list[dict] = []
    current = {"title": "", "lines": []}
    in_fence = False
    for raw in lines:
        line = raw.strip()
        if line.startswith("```"):
            in_fence = not in_fence
            continue
        heading = ""
        if not in_fence:
            match = _HEADING_RE.match(line) or _BOLD_HEADING_RE.match(line)
            if match:
                candidate = match.group(1).strip(" *_")
                if 0 < len(candidate) <= 80:
                    heading = candidate
        if heading:
            if current["title"] or any(x.strip() for x in current["lines"]):
                sections.append(current)
            current = {"title": heading, "lines": []}
        else:
            current["lines"].append(line)
    if current["title"] or any(x.strip() for x in current["lines"]):
        sections.append(current)
    return sections


def _description_label_line(line: str) -> tuple[str, str] | None:
    """Identify three author tag styles in body text and return the tag and trailing prompt or None, covering Markdown or HTML headings, standalone [Casual Outfit] lines, and lines such as Vanilla: or Base appearance:."""
    text = str(line or "").strip()
    if not text:
        return None
    # Authors also write outfit1 or outfit 2 on a separate line followed by the image and prompt.
    if re.fullmatch(r"(?:outfit|outifit|costume|衣装|衣服|服装)\s*#?\s*\d+(?:\s*[-–.]\s*\d+)*", text, re.IGNORECASE):
        return text, ""
    match = _HEADING_RE.match(text) or _BOLD_HEADING_RE.match(text)
    if match:
        title = match.group(1).strip(" *_:：")
        return (title, "") if 0 < len(title) <= 100 else None
    match = re.fullmatch(r"\[([^\[\]]{1,100})\]", text)
    if match:
        title = match.group(1).strip(" :：")
        return (title, "") if title else None
    if text.endswith((":", "：")) and "," not in text and len(text) <= 100:
        title = text[:-1].strip(" *_")
        if title and not title.lower().startswith(("http://", "https://")):
            return title, ""
    match = re.match(r"^([^,:：\[\]]{1,80}?)\s*[:：]\s+(.+)$", text)
    if match:
        title = match.group(1).strip(" *_")
        prompt = match.group(2).strip()
        if title and prompt and not title.lower().startswith(("http://", "https://")):
            return title, prompt
    return None


def _description_labelled_blocks(description: str) -> list[dict]:
    """Normalize titles, bracket tags and Label prompt lines into tag blocks."""
    blocks: list[dict] = []
    current: dict | None = None

    def flush() -> None:
        nonlocal current
        if current is not None and (
                current["title"] or any(str(line).strip() for line in current["lines"])):
            blocks.append(current)
        current = None

    for raw in _description_text(description).splitlines():
        line = str(raw or "").strip()
        prompt_match = _PROMPT_PREFIX_RE.match(line)
        if prompt_match and current is not None and current["title"]:
            title = str(current["title"])
            if _description_title_is_base(title) or _description_title_is_outfit(title):
                current["lines"].append(prompt_match.group(1).strip())
                continue
        labelled = _description_label_line(line)
        if labelled:
            flush()
            title, same_line = labelled
            current = {"title": title, "lines": [same_line] if same_line else []}
        elif _description_standalone_heading(line):
            flush()
            current = {"title": line, "lines": []}
        elif current is not None:
            current["lines"].append(line)
    flush()
    return blocks


def _description_title_is_base(title: str) -> bool:
    text = str(title or "").strip()
    low = text.casefold()
    if "base outfit" in low or "基础服装" in low or "基础衣装" in low:
        return False
    if low == "base":
        return True
    normalized = re.sub(r"\s*&\s*", " and ", low)
    if re.match(
        r"(?i)^(base\s+(?:and\s+)?appearance|character|identity|appearance|body|face)(?:\b|/)",
        normalized,
    ):
        return True
    if _AUTHOR_OUTFIT_TITLE_RE.search(low):
        return False
    # Chinese titles must clearly begin with short labels like body, character, or appearance; the old implementation treated any title containing character as a base keyword and wrongly accepted lines like This is a character LoRA.
    return bool(len(text) <= 20 and _BASE_TITLE_RE.search(low)
                and re.match(r"^(本体|角色|人物|基础|外貌|素体)", low))


def _description_title_is_outfit(title: str) -> bool:
    """Counts generic author tags such as Vanilla or Kung Fu as an outfit group only when the prompt actually contains clothing."""
    return bool(_AUTHOR_OUTFIT_TITLE_RE.search(str(title or "")))


def _description_standalone_heading(line: str) -> bool:
    """Recognize titles in standalone p elements since authors often avoid h1 through h6."""
    text = str(line or "").strip()
    if not text or len(text) > 80 or "," in text or ":" in text or "：" in text:
        return False
    return _description_title_is_base(text) or _description_title_is_outfit(text)


def _description_generic_title_allowed(title: str) -> bool:
    """Allow short headings as outfit names but reject tutorial, weight, and example headings."""
    text = str(title or "").strip()
    if not text or _GENERIC_TITLE_STOP_RE.search(text):
        return False
    # Authors often use numbered lines with multilingual titles and a token; multilingual titles easily exceed the 8-space split threshold, but the numeric prefix is clear structure and callers still require the prompt to contain outfits.
    if _NUMBERED_OUTFIT_TITLE_RE.match(text):
        return True
    return bool(
        len(text) <= 60
        and len(text.split()) <= 8
    )


def _prompt_candidates(lines, min_tags: int = 2, require_hint: bool = True) -> list[str]:
    """Extract lines that look like training tags from a block of text."""
    out: list[str] = []
    for raw in lines:
        text = str(raw or "").strip()
        if not text:
            continue
        match = _PROMPT_PREFIX_RE.match(text)
        if match:
            text = match.group(1).strip()
        # An instruction line containing inline code is a comment, while a complete code-tag line remains a prompt.
        if "`" in text and not re.fullmatch(r"(?:[-*+]\s+)?`[^`]+`", text):
            continue
        text = re.sub(r"^(?:[-*+]\s+)", "", text).strip("`\"' ").strip()
        tags = [part.strip() for part in text.split(",") if part.strip()]
        if len(tags) < min_tags:
            continue
        # Long author notes also contain commas, so keep only tag-like entries and later verify overlap with the original trainedWords line, ignoring entries with no overlap.
        if require_hint and len(tags) < 4 and not any(
                _looks_like_clothing(t) or _APPEARANCE_RE.search(t) for t in tags):
            continue
        out.append(text)
    return out


def _numbered_prompt_blocks(texts, ids=None) -> list[dict]:
    """Numbers the original author prompt lines in appearance order without judging base or clothing semantics."""
    blocks: list[dict] = []
    ids = list(ids or [])
    for source_index, text in enumerate(texts or []):
        prompt = re.sub(r"<lora:[^>]+>\s*,?", "", str(text or ""), flags=re.IGNORECASE).strip()
        tags = [part.strip() for part in prompt.split(",") if part.strip()]
        if not tags:
            continue
        index = len(blocks) + 1
        ident = str(ids[source_index]).strip() if source_index < len(ids) else ""
        blocks.append({
            "id": ident or f"block-{index}",
            "token": tags[0],
            "label": f"分块 {index}",
            "tags": tags,
            "prompt": prompt,
            "source": "author",
        })
    return blocks


def _description_prompt_blocks(description: str, reference_texts) -> list[str]:
    """Extract prompt blocks from author HTML, using only clearly relevant blocks when API reference words exist."""
    text = str(description or "")
    if not text:
        return []
    code_candidates = []
    for raw in re.findall(r"(?is)<code\b[^>]*>(.*?)</code>", text):
        value = re.sub(r"(?is)<[^>]+>", "", raw)
        value = re.sub(r"\s+", " ", html_lib.unescape(value)).strip()
        if len([part for part in value.split(",") if part.strip()]) >= 2:
            code_candidates.append(value)
    reference_tokens = {
        _token_key(tag)
        for source in reference_texts or []
        for tag in str(source or "").split(",")
        if _token_key(tag)
    }
    lines: list[str] = []
    for raw in _description_text(text).splitlines():
        line = re.sub(r"^(?:[-*+]\s+|>\s*)", "", str(raw or "").strip())
        prefix = _PROMPT_PREFIX_RE.match(line)
        if prefix:
            line = prefix.group(1).strip()
        line = line.strip("`\"' ").strip()
        if line:
            lines.append(line)
    candidates = code_candidates + _prompt_candidates(lines, min_tags=2, require_hint=False)
    single_references = {
        _token_key(source.rstrip(","))
        for source in reference_texts or []
        if "," not in str(source or "")
    }
    for line in lines:
        if "," in line:
            continue
        if _token_key(line) in single_references:
            candidates.append(line)
    result: list[str] = []
    seen: set[str] = set()
    for prompt in candidates:
        tags = [part.strip() for part in prompt.split(",") if part.strip()]
        tokens = {_token_key(tag) for tag in tags}
        if reference_tokens and len(tokens & reference_tokens) < 2:
            if not any(_token_key(part) in reference_tokens for part in prompt.split(",")):
                continue
        if not reference_tokens and not any(
                _looks_like_clothing(tag) or _APPEARANCE_RE.search(tag) for tag in tags):
            continue
        key = ", ".join(_token_key(tag) for tag in tags)
        if key and key not in seen:
            seen.add(key)
            result.append(prompt)
    return result


def _raw_author_blocks(entries, description: str = "", model_description: str = "") -> list[dict]:
    """Use non-empty trainedWords as the sole grouping source with body text only as fallback."""
    texts = [str(item).strip() for item in (entries or []) if str(item).strip()]
    if texts:
        return _numbered_prompt_blocks(texts)
    combined = "\n".join(part for part in (description, model_description) if part)
    described = _description_prompt_blocks(combined, texts)
    if described:
        return _numbered_prompt_blocks(described)
    return []


def _match_prompt_to_row(prompt: str, rows) -> tuple[int | None, float]:
    """Match the prompt in the author description back to one line of trainedWords."""
    prompt_keys = {_token_key(t) for t in str(prompt).split(",") if _token_key(t)}
    if not prompt_keys:
        return None, 0.0
    best, best_score, second = None, 0.0, 0.0
    for index, row in enumerate(rows):
        row_keys = {_token_key(t) for t in row}
        score = len(prompt_keys & row_keys) / len(prompt_keys)
        if score > best_score:
            second, best_score, best = best_score, score, index
        elif score > second:
            second = score
    # Must clearly match one line; when two lines score closely, skip grouping to avoid assigning outfit A title to outfit B.
    if best is not None and best_score >= 0.6 and (best_score - second >= 0.15
                                                   or best_score >= 0.9):
        return best, best_score
    return None, best_score


def _description_overrides(rows, description: str) -> dict | None:
    """Parses the author description into base terms and outfit title or prompt blocks, returning base_rows and outfits mappings or None when parsing fails."""
    sections = _description_labelled_blocks(description)
    if not sections:
        return None
    base_rows: set[int] = set()
    outfits: dict[int, str] = {}
    for section in sections:
        title = section["title"].strip()
        is_base = bool(title and _description_title_is_base(title))
        prompts = _prompt_candidates(section["lines"], min_tags=1,
                                     require_hint=False)
        is_outfit = bool(title and (
            _description_title_is_outfit(title)
            or (_description_generic_title_allowed(title)
                and any(any(_looks_like_clothing(t) for t in prompt.split(","))
                        for prompt in prompts))))
        if not is_base and not is_outfit:
            continue
        if not prompts:
            continue
        for prompt in prompts:
            index, _score = _match_prompt_to_row(prompt, rows)
            if index is None:
                continue
            if is_base:
                base_rows.add(index)
            else:
                outfits.setdefault(index, title or "")
    if not base_rows and not outfits:
        return None
    return {"base_rows": base_rows, "outfits": outfits}


def _looks_like_base_tag(tag: str, lora_name: str) -> bool:
    """Decide whether the first word of the first line is a character base word using only evidenced patterns: matching LoRA filename, explicit underscore base words like fubuki_base, or a multi-capitalized proper name, returning False when uncertain to keep it as an outfit set."""
    text = str(tag or "").strip()
    if not text or "," in text:
        return False
    if _looks_like_clothing(text):
        return False
    words = _key_words(text)
    if not words:
        return False
    name_words = set(_key_words(lora_name))
    matched = sum(1 for w in words if w in name_words)
    if matched >= min(2, len(words)) and matched:
        return True
    if len(words) == 1 and words[0] in name_words and ("_" in text or len(words[0]) >= 6):
        return True
    raw_words = text.split()
    if len(raw_words) >= 2 and all(w[:1].isupper() for w in raw_words if w[:1].isalpha()):
        # Izumi Hiyori and Tokiwa Kano show authors using proper names as character anchors.
        return True
    return False


def _row_groups(rows) -> list[dict]:
    """Group raw lines for display or cleanup only without implying outfit boundaries."""
    return [{"token": row[0] if row else "", "tags": list(row),
             "prompt": ", ".join(row)} for row in rows]


def _flatten_rows(rows, indexes) -> list[str]:
    out: list[str] = []
    for index in sorted(indexes):
        for tag in rows[index]:
            if tag not in out:
                out.append(tag)
    return out


def _named_outfit_rows(rows: list[list[str]]) -> dict | None:
    """Detect duplicate character base words and same-name outfit prefixes while keeping every author outfit variant."""
    if not rows:
        return None
    anchor = rows[0][0]
    name_parts = re.findall(r"[A-Z][a-z]+", anchor)
    if len(name_parts) < 2 or "".join(name_parts) != anchor:
        return None
    base_indexes = [
        i for i, row in enumerate(rows)
        if row[0] == anchor and len(row) > 1
        and any(_APPEARANCE_RE.search(tag) for tag in row[1:])
        and not any(_CLOTHING_RE.search(tag) for tag in row[1:])
    ]
    if not base_indexes or base_indexes[0] != 0:
        return None
    token_pattern = re.compile(re.escape(name_parts[-1]) + r"(?:[A-Z][a-z]+)+")
    variants = list(dict.fromkeys(
        tuple(row) for row in rows
        if token_pattern.fullmatch(row[0]) and any(_looks_like_clothing(tag) for tag in row[1:])
    ))
    if len({row[0] for row in variants}) < 2:
        return None
    used_ids: dict[str, int] = {}
    used_labels: set[str] = set()
    outfits = [
        {"id": _dedupe_id(row[0], used_ids), "token": row[0],
         "label": _unique_label(row[0], used_labels), "tags": list(row),
         "prompt": ", ".join(row), "source": "author_token", "confidence": "medium"}
        for row in variants
    ]
    return {"base": _flatten_rows(rows, base_indexes), "outfits": outfits,
            "groups": _row_groups(rows), "status": "author_structure",
            "label_source": "author_token", "base_source": "author_rows",
            "warnings": (["其余作者原始行保留在原始触发词中，未自动归入衣装"]
                         if len(base_indexes) + len(variants) < len(rows) else [])}


def _infer_trigger_model(entries, lora_name: str = "", description: str = "",
                        meta: dict | None = None) -> dict:
    """Splits raw trigger lines into fixed base terms and mutually exclusive outfits using evidence in order of author description headings, explicit trainedWords line breaks, and per-line same-prefix complete appearance plus clothing lines, falling back to ungrouped with original triggers and using only neutral numbered outfit group names or original tokens without guessing clothing names from tags or splitting flat tag lists."""
    rows: list[list[str]] = []
    for item in entries or []:
        parts = [p.strip() for p in str(item).split(",") if p.strip()]
        if parts:
            rows.append(parts)
    description_text = str(description or "").strip()
    version_id = str((meta or {}).get("versionId") or "")
    common = {"version_id": version_id,
              "description_present": bool(description_text)}
    if not rows:
        return {"base": [], "outfits": [], "groups": [], "status": "empty",
                "label_source": "", "base_source": "", "warnings": [],
                "description_used": False, **common}

    parsed = _description_overrides(rows, description) if description_text else None
    structure = _author_row_structure(rows, lora_name) or _author_prefixed_outfits(rows, lora_name)
    distinct = _distinct_self_structure(rows)
    shared_base = _shared_base_variants(rows, lora_name)

    # 1. Explicit title from the author description, highest priority.
    if parsed and parsed["outfits"]:
        titled_rows = set(parsed["outfits"])
        if structure:
            base_rows = set(structure["base_rows"]) | set(parsed["base_rows"])
            candidate_rows = [index for index in structure["outfit_rows"]
                              if index not in base_rows]
        else:
            base_rows = set(parsed["base_rows"])
            candidate_rows = sorted(titled_rows)
        base = _flatten_rows(rows, base_rows)
        outfits: list[dict] = []
        used_ids: dict[str, int] = {}
        used_labels: set[str] = set()
        saw_title = False
        for seq, index in enumerate(candidate_rows, start=1):
            tags = list(rows[index])
            if not any(_looks_like_clothing(t) for t in tags):
                continue
            title = str(parsed["outfits"].get(index) or "").strip()
            if title:
                saw_title = True
                label = _unique_label(title, used_labels)
            else:
                label = _unique_label(f"衣装{seq}", used_labels)
            token = tags[0] if tags else ""
            outfits.append({
                "id": _dedupe_id(token, used_ids), "token": token, "label": label,
                "tags": tags, "prompt": ", ".join(tags),
                "source": "author_description" if title else "author_rows",
                "confidence": "high" if title else "medium",
            })
        if outfits:
            return {"base": base, "outfits": outfits, "groups": _row_groups(rows),
                    "status": "author_parsed" if saw_title else "author_structure",
                    "label_source": "author_description" if saw_title else "author_rows",
                    "base_source": "author_description" if parsed["base_rows"]
                                   else (structure or {}).get("base_source", ""),
                    "warnings": [], "description_used": True, **common}

    # 2a. Full appearance where each line carries the same-prefix independent token (Lacrimosa).
    if distinct:
        outfits = []
        used_ids: dict[str, int] = {}
        used_labels: set[str] = set()
        for row in rows:
            token = row[0] if row else ""
            outfits.append({
                "id": _dedupe_id(token, used_ids), "token": token,
                "label": _unique_label(token, used_labels), "tags": list(row),
                "prompt": ", ".join(row), "source": "author_token",
                "confidence": "high",
            })
        return {"base": [], "outfits": outfits, "groups": _row_groups(rows),
                "status": "self_contained", "label_source": "author_token",
                "base_source": "",
                "warnings": ["每行自带独立 token：整行作为一套，不抽公共基础词"],
                "description_used": bool(parsed), **common}

    # Section 2b handles duplicate character base lines and inline independent outfit tokens such as hotori.
    if shared_base:
        base = list(shared_base["base"])
        outfits = []
        used_ids: dict[str, int] = {}
        used_labels: set[str] = set()
        for row in rows:
            token = next(
                tag for tag in row
                if tag in shared_base["variant_tokens"]
            )
            tags = [tag for tag in row if tag not in base]
            outfits.append({
                "id": _dedupe_id(token, used_ids), "token": token,
                "label": _unique_label(token, used_labels), "tags": tags,
                "prompt": ", ".join(tags), "source": "author_token",
                "confidence": "high",
            })
        return {"base": base, "outfits": outfits, "groups": _row_groups(rows),
                "status": "self_contained", "label_source": "author_token",
                "base_source": "shared_character_rows",
                "warnings": ["重复角色基础行：抽取公共基础词，行内独立 token 作为衣装版本"],
                "description_used": bool(parsed), **common}

    # Section 3: trainedWords grouped by explicit author lines such as hiyori and kano.
    if structure:
        base_rows = set(structure["base_rows"])
        if parsed:
            base_rows |= set(parsed["base_rows"])
        base = _flatten_rows(rows, base_rows)
        titles = (parsed or {}).get("outfits") or {}
        outfits = []
        used_ids: dict[str, int] = {}
        used_labels: set[str] = set()
        saw_title = False
        prefixed_tokens = set(structure.get("prefixed_tokens") or [])
        for seq, index in enumerate(structure["outfit_rows"], start=1):
            if index in base_rows:
                continue
            tags = list(rows[index])
            if not any(_looks_like_clothing(t) for t in tags):
                continue
            title = str(titles.get(index) or "").strip()
            if title:
                saw_title = True
                label = _unique_label(title, used_labels)
            elif tags and tags[0] in prefixed_tokens:
                label = _unique_label(tags[0], used_labels)
            else:
                label = _unique_label(f"衣装{seq}", used_labels)
            token = tags[0] if tags else ""
            outfits.append({
                "id": _dedupe_id(token, used_ids), "token": token, "label": label,
                "tags": tags, "prompt": ", ".join(tags),
                "source": "author_description" if title else "author_rows",
                "confidence": "high" if title else "medium",
            })
        if outfits:
            warnings = [] if saw_title or prefixed_tokens else [
                "未提供作者衣装标题：组名使用中性「衣装N」，不猜衣装名称"]
            return {"base": base, "outfits": outfits, "groups": _row_groups(rows),
                    "status": "author_parsed" if saw_title else "author_structure",
                    "label_source": ("author_description" if saw_title
                                     else "author_token" if prefixed_tokens else "author_rows"),
                    "base_source": ("author_description" if parsed and parsed["base_rows"]
                                    else structure["base_source"]),
                    "warnings": warnings, "description_used": bool(parsed), **common}

    named_outfits = _named_outfit_rows(rows)
    if named_outfits:
        return {**named_outfits, "description_used": bool(parsed), **common}

    # 4. No author structure: do not group and keep raw triggers.
    return {"base": [], "outfits": [], "groups": _row_groups(rows),
            "status": "ungrouped", "label_source": "", "base_source": "",
            "warnings": ["未找到作者明确分行结构，保留原始触发词"],
            "description_used": bool(parsed), **common}


def _author_description_model(rows, description, lora_name):
    """Build outfit set zero and mutually exclusive outfit groups from author character base and outfit prompts across HTML titles, bracket labels, Label: prompt lines, and code blocks, keeping full author text when prompt and trainedWords differ and accepting only groups with explicit clothing content."""
    base, variants = [], []
    for section in _description_labelled_blocks(description):
        title = str(section["title"] or "").strip()
        if not title:
            continue
        is_base = _description_title_is_base(title)
        prompts = _prompt_candidates(
            section["lines"], min_tags=1, require_hint=False)
        for prompt in prompts:
            tags = list(dict.fromkeys(t.strip() for t in prompt.split(",") if t.strip()))
            if is_base:
                base.extend(t for t in tags if t not in base)
            elif (any(_looks_like_clothing(t) for t in tags)
                  and _description_generic_title_allowed(title)
                  and (_description_title_is_outfit(title) or len(tags) >= 2
                       or any(_APPEARANCE_RE.search(t) for t in tags))):
                variants.append((title, tags))
        # Some authors specify variants with explicit replacement instructions instead of repeating the whole tag set.
        if variants and variants[-1][0] == title:
            parent_tags = variants[-1][1]
            for line in section["lines"]:
                match = re.fullmatch(
                    r"For ([^,`]{1,40}),\s*use `([^`]+)` instead of `([^`]+)`"
                    r"(?:,?\s*and add `([^`]+)`)?\.?", line, re.IGNORECASE)
                if match and match[3] in parent_tags:
                    tags = [match[2] if tag == match[3] else tag for tag in parent_tags]
                    tags.extend(t.strip() for t in (match[4] or "").split(",") if t.strip())
                    variants.append((f"{title} ({match[1]})", list(dict.fromkeys(tags))))
    # The same tag block may repeat the same prompt; keep order but remove exact duplicates.
    deduped_variants = []
    seen_variants = set()
    for title, tags in variants:
        key = tuple(_token_key(tag) for tag in tags)
        if not key or key in seen_variants:
            continue
        seen_variants.add(key)
        deduped_variants.append((title, tags))
    variants = deduped_variants
    if not variants or (len(variants) < 2 and not base):
        return None
    if not base:
        # Self-contained outfit prompts often repeat character appearance; extract pure appearance tags present in most variants so single-variant differences such as wolf ears or cat ears are not written into fixed base triggers.
        counts: dict[str, int] = {}
        for _title, tags in variants:
            for key in {_token_key(t) for t in tags if t}:
                counts[key] = counts.get(key, 0) + 1
        threshold = max(2, (len(variants) * 3 + 3) // 4)
        base = [t for t in variants[0][1]
                if counts.get(_token_key(t), 0) >= threshold
                and (_APPEARANCE_RE.search(t) or _looks_like_base_tag(t, lora_name))
                and not _looks_like_clothing(t)]
        if (rows and _looks_like_base_tag(rows[0][0], lora_name)
                and not any(_looks_like_clothing(t) for t in rows[0][1:])
                and not _distinct_self_structure(rows)):
            base = list(dict.fromkeys(rows[0] + base))
    outfits, labels, used_ids = [], set(), {}
    for _index, (title, tags) in enumerate(variants):
        selected = [t for t in tags if t not in base]
        if selected:
            token = selected[0]
            outfits.append({"id": _dedupe_id(token, used_ids), "token": token,
                            "label": _unique_label(title, labels), "tags": selected,
                            "prompt": ", ".join(selected), "source": "author_description",
                            "confidence": "high"})
    if not outfits:
        return None
    all_rows = list(rows)
    for tags in [base] + [tags for _title, tags in variants]:
        if tags and tags not in all_rows:
            all_rows.append(tags)
    return {"base": base, "outfits": outfits,
            "groups": [{"token": row[0], "tags": row, "prompt": ", ".join(row)} for row in all_rows],
            "status": "author_parsed", "label_source": "author_description",
            "base_source": "author_description", "warnings": [], "description_used": True}


def split_trigger_model(entries, lora_name: str = "", description: str = "",
                        meta: dict | None = None) -> dict:
    """Prefer explicit author headings, then explicit trainedWords lines, and otherwise use ungrouped."""
    entries = [str(w).strip() for w in (entries or []) if str(w).strip()]
    rows = [[t.strip() for t in entry.split(",") if t.strip()] for entry in entries]
    rows = [row for row in rows if row]
    meta = meta or {}
    model_description = str(meta.get("modelDescription") or "")
    # Version notes take priority; authors may put outfits in the model description while version notes contain only changelogs.
    for author_text in dict.fromkeys((description, model_description)):
        if not author_text:
            continue
        direct = _author_description_model(rows, author_text, lora_name)
        if direct:
            return {**direct, "version_id": str(meta.get("versionId") or ""),
                    "description_present": True}
    model = _infer_trigger_model(entries, lora_name, description or model_description, meta)
    if not model.get("groups"):
        model["groups"] = _split_trigger_groups(entries)
    return model


def _flatten_groups(groups) -> list[str]:
    """Return deduplicated single tags from groups for UI trigger cleanup and search comparison."""
    flat: list[str] = []
    for group in groups or []:
        for tag in group.get("tags") or []:
            if tag not in flat:
                flat.append(tag)
    return flat


def group_sidecar_path(path: Path) -> Path:
    """Saves a canonical grouping sidecar named weight.lora_groups.json at download time."""
    return path.with_suffix(path.suffix + GROUP_SIDECAR_SUFFIX)


def build_group_sidecar(entries, description: str, lora_name: str,
                        meta: dict | None = None) -> dict:
    """Persist raw trainedWords plus author description as a consumable grouping sidecar written once by the download worker and read by resources, never using the UI trigger preview."""
    meta = meta or {}
    model = split_trigger_model(entries, lora_name, description=description, meta=meta)
    version_id = str(meta.get("versionId") or "")
    page = str(meta.get("page") or "")
    if not page and meta.get("modelId"):
        page = f"https://civitai.com/models/{meta.get('modelId')}"
        if version_id:
            page += f"?modelVersionId={version_id}"
    return {
        "schema": GROUP_SCHEMA,
        "parser": GROUP_PARSER,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source": "civitai" if (version_id or entries) else "trained",
        "source_url": page,
        "versionId": version_id,
        "modelId": str(meta.get("modelId") or ""),
        "versionName": str(meta.get("versionName") or ""),
        "baseModel": str(meta.get("baseModel") or ""),
        "trainedWords": [str(w).strip() for w in (entries or []) if str(w).strip()],
        "description": str(description or ""),
        "modelDescription": str(meta.get("modelDescription") or ""),
        "description_present": model["description_present"],
        "metadata_fetched": bool(meta.get("metadata_fetched")),
        "base_triggers": model["base"],
        "outfits": model["outfits"],
        "groups": model["groups"],
        "blocks": _raw_author_blocks(
            [str(item).strip() for item in (entries or []) if str(item).strip()],
            description=str(description or ""),
            model_description=str(meta.get("modelDescription") or ""),
        ),
        "status": model["status"],
        "label_source": model["label_source"],
        "base_source": model.get("base_source", ""),
        "warnings": model.get("warnings") or [],
    }


def save_group_sidecar(path: Path, payload: dict) -> Path:
    target = group_sidecar_path(path)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    return target


def write_download_groups(path: Path, meta: dict) -> dict:
    """Save the canonical grouping sidecar after download for the T-20261017-02 automatic routing entry point."""
    meta = meta or {}
    payload = build_group_sidecar(meta.get("trainedWords") or [],
                                  meta.get("description") or "",
                                  path.stem, meta)
    # Record which weight file owns the sidecar so load_group_sidecar refuses to load it after rename or copy next to another model, preventing trigger words from different versions mixing.
    payload["file"] = path.name
    save_group_sidecar(path, payload)
    return payload


def reparse_download_groups(path: Path) -> None:
    """Rebuild grouping from raw author metadata without reusing previously generated outfit results."""
    for source in (path.with_suffix(path.suffix + ".civitai.info"),
                   path.with_suffix(".civitai.info")):
        try:
            meta = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(meta, dict):
            write_download_groups(path, meta)
            return
    meta = load_group_sidecar(path)
    if meta:
        write_download_groups(path, meta)


def load_group_sidecar(path: Path) -> dict | None:
    """Reads the sidecar and returns None on missing files, version mismatch, or bad structure so legacy logic can fall back."""
    target = group_sidecar_path(path)
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or data.get("schema") != GROUP_SCHEMA:
        return None
    owner = str(data.get("file") or "")
    if owner and owner != path.name:
        return None
    if (not data.get("outfits") and not data.get("base_triggers")
            and data.get("status") != "ungrouped"):
        return None
    if data.get("status") != "manual" and data.get("parser") != GROUP_PARSER:
        model = split_trigger_model(
            data.get("trainedWords") or [],
            path.stem,
            description=str(data.get("description") or ""),
            meta={
                "versionId": data.get("versionId"),
                "modelDescription": data.get("modelDescription") or "",
            },
        )
        if model["outfits"] or model["base"]:
            return {
                **data,
                "parser": GROUP_PARSER,
                "base_triggers": model["base"],
                **{key: model[key] for key in
                   ("outfits", "groups", "status", "label_source", "base_source", "warnings")},
            }
        return {**data, "parser": GROUP_PARSER}
    return data


def _tag_payload_from_sidecar(data: dict) -> dict:
    model = {
        "base": data.get("base_triggers") or [],
        "outfits": data.get("outfits") or [],
        "groups": data.get("groups") or [],
    }
    flat = _flatten_groups(model["groups"])
    words = [str(item).strip() for item in (data.get("trainedWords") or [])
             if str(item).strip()]
    blocks = data.get("blocks") or _raw_author_blocks(
        words,
        description=str(data.get("description") or ""),
        model_description=str(data.get("modelDescription") or ""),
    )
    return {"triggers": flat, "groups": model["groups"],
            "outfits": model["outfits"], "base_triggers": model["base"],
            "fixed_triggers": [], "blocks": blocks,
            "top_tags": flat[:8], "source": "civitai",
            "base_model": str(data.get("baseModel") or ""),
            "declared_family": family_from_base(str(data.get("baseModel") or "")),
            "group_status": str(data.get("status") or ""),
            "group_source": "sidecar",
            "group_warnings": data.get("warnings") or [],
            "version_id": str(data.get("versionId") or ""),
            "source_url": str(data.get("source_url") or ""),
            "description_present": bool(data.get("description_present"))}


def _lora_source_page(info: dict) -> str:
    page = str(info.get("page") or info.get("source_url") or "")
    model_id = info.get("modelId") or (info.get("model") or {}).get("id")
    if not page and model_id:
        host = info.get("source_host")
        host = host if host in ("civitai.com", "civitai.red") else "civitai.com"
        page = f"https://{host}/models/{model_id}"
    return page


def lora_tags(path: Path, name: str, limit: int = 2) -> dict:
    """Select trigger words from training metadata by requiring tags to contain words from the LoRA filename, returning empty when unrecognized; provide deduplicated triggers, original groups, base_triggers and outfits split, top_tags for hints, base_model from Civitai, and prefer the worker-saved lora_groups.json sidecar since 2026-10-17."""
    sidecar = load_group_sidecar(path)
    if sidecar:
        payload = _tag_payload_from_sidecar(sidecar)
        if not payload["source_url"]:
            for sibling in (path.with_suffix(path.suffix + ".civitai.info"),
                            path.with_suffix(".civitai.info")):
                try:
                    info = json.loads(sibling.read_text(encoding="utf-8"))
                    payload["source_url"] = _lora_source_page(info)
                    payload["version_id"] = str(info.get("versionId") or info.get("id")
                                                 or payload["version_id"])
                    if payload["source_url"]:
                        break
                except (OSError, ValueError, TypeError):
                    continue
        return payload

    # Prefer Civitai metadata from the saved .civitai.info file over guessing from training tags, falling back to ss_tag_frequency when the file is absent.
    for sibling in (path.with_suffix(path.suffix + ".civitai.info"),
                    path.with_suffix(".civitai.info")):
        if not sibling.exists():
            continue
        try:
            info = json.loads(sibling.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        base_model = str(info.get("baseModel") or "").strip()
        words = [str(w).strip() for w in (info.get("trainedWords") or []) if str(w).strip()]
        description = str(info.get("description") or "")
        if words or description or info.get("modelDescription"):
            model = split_trigger_model(words, name, description=description, meta=info)
            flat = _flatten_groups(model["groups"])
            return {"triggers": flat, "groups": model["groups"],
                    "outfits": model["outfits"], "base_triggers": model["base"],
                    "fixed_triggers": [], "blocks": _raw_author_blocks(
                        words, description, str(info.get("modelDescription") or "")),
                    "top_tags": flat[:8],
                    "source": "civitai", "base_model": base_model,
                    "declared_family": family_from_base(base_model),
                    "group_status": model["status"],
                    "group_source": model["label_source"],
                    "group_warnings": model["warnings"],
                    "version_id": str(info.get("versionId") or info.get("id") or ""),
                    "source_url": _lora_source_page(info),
                    "description_present": model["description_present"]}
        if base_model or _lora_source_page(info):
            return {"triggers": [], "groups": [], "outfits": [], "base_triggers": [],
                    "fixed_triggers": [], "blocks": [],
                    "top_tags": [], "source": "civitai",
                    "base_model": base_model,
                    "declared_family": family_from_base(base_model),
                    "group_status": "empty", "group_source": "", "group_warnings": [],
                    "version_id": str(info.get("versionId") or info.get("id") or ""),
                    "source_url": _lora_source_page(info),
                    "description_present": False}

    meta = read_lora_metadata(path)
    raw = meta.get("ss_tag_frequency")
    if not raw:
        return {"triggers": [], "groups": [], "outfits": [], "base_triggers": [],
                "fixed_triggers": [], "blocks": [],
                "top_tags": [], "source": "", "base_model": "", "declared_family": ""}
    try:
        freq = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return {"triggers": [], "groups": [], "outfits": [], "base_triggers": [],
                "fixed_triggers": [], "blocks": [],
                "top_tags": [], "source": "", "base_model": "", "declared_family": ""}
    buckets = [b for b in freq.values() if isinstance(b, dict)] if isinstance(freq, dict) else []
    buckets = [b for b in buckets if b]
    if not buckets:
        return {"triggers": [], "groups": [], "outfits": [], "base_triggers": [],
                "fixed_triggers": [], "blocks": [],
                "top_tags": [], "source": "", "base_model": "", "declared_family": ""}

    counter: Counter = Counter()
    for bucket in buckets:
        counter.update(bucket)

    # Take only the first filename word such as tenma, sironora, or shalltear and require a whole-word match, because substring matching over all words falsely matches style in hairstyle and body in upper body.
    parts = [w for w in re.split(r"[^a-z0-9]+", name.lower()) if len(w) >= 4]
    key = parts[0] if parts else ""
    pattern = re.compile(rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9])") if key else None
    triggers = [tag for tag, _ in sorted(counter.items(), key=lambda kv: -kv[1])
                if pattern and pattern.search(tag.lower())][:limit]
    top = [tag.strip() for tag, _ in counter.most_common(8)]
    model = split_trigger_model(triggers, name)
    return {"triggers": triggers, "groups": model["groups"],
            "outfits": model["outfits"], "base_triggers": model["base"],
            "fixed_triggers": [], "blocks": _raw_author_blocks(triggers),
            "top_tags": top, "source": "trained", "base_model": "",
            "declared_family": "", "group_status": model["status"],
            "group_source": model["label_source"],
            "group_warnings": model["warnings"], "version_id": "",
            "source_url": "", "description_present": False}


def _checkpoint_record(path: Path | None, *, name: str, stat=None, loader: str,
                       family_overrides: dict[str, str] | None = None) -> dict:
    stem = PurePosixPath(name.replace("\\", "/")).stem
    info = _weight_source_info(path) if path else {}
    declared_label = str(info.get("baseModel") or "")
    declared_family = family_from_base(declared_label)
    probed_family = guess_family(path) if path else ""
    pony_v7 = bool(_PONY_V7.search(stem))
    named_family = ""
    if pony_v7:
        named_family, declared_label = "other", "Pony V7 (AuraFlow)"
    elif is_anima_model(name):
        named_family = "anima"
    elif is_moss_model(name):
        named_family = "moss_image"
    if probed_family == "moss_image":
        detected_family = probed_family
    elif pony_v7:
        detected_family = named_family
    else:
        detected_family = declared_family or named_family or probed_family
    family_key = _checkpoint_family_key(path)
    overrides = (family_overrides if family_overrides is not None
                 else load_checkpoint_family_overrides())
    stored_override = str(overrides.get(family_key) or "").casefold()
    manual_family = "" if detected_family else stored_override
    family = detected_family or manual_family
    family_editable = bool(path and not info and not detected_family)
    capability = workflow_capabilities(family, declared_label)
    if capability["workflow"] in SPLIT_MODEL_FAMILIES:
        loader = "unet"
    elif capability["workflow"] == "sdxl":
        loader = "checkpoint"
    cover, cover_source = cover_path(stem, path) if path else (None, "")
    cover_ver = 0
    if cover is not None:
        try:
            cover_ver = cover.stat().st_mtime_ns
        except OSError:
            cover = None
            cover_source = ""
    previews = info.get("preview_urls")
    preview = next((url for url in previews if isinstance(url, str) and url), "") if isinstance(previews, list) else ""
    record = {
        "name": name,
        "title": stem,
        "size_gb": round(stat.st_size / 1024 ** 3, 2) if stat else 0.0,
        "mtime": int(stat.st_mtime) if stat else 0,
        "package_layout": weight_package_layout(path) if path else "unknown",
        "available": True,
        "family": family,
        "family_label": FAMILY_LABELS.get(family, "未识别"),
        "family_source": (
            "user" if manual_family else
            "declared" if declared_family else
            named_family if named_family else
            "probe" if probed_family else ""
        ),
        "family_editable": family_editable,
        "family_override": stored_override,
        "family_key": family_key,
        "loader": loader,
        "civitai_type": str(info.get("type") or info.get("kind") or ""),
        **capability,
        "base_model": str(info.get("baseModel") or ""),
        "version_id": str(info.get("versionId") or info.get("id") or ""),
        "version_name": str(info.get("versionName") or info.get("name") or ""),
        "file_id": str(info.get("fileId") or ""),
        "file_name": str(info.get("fileName") or (path.name if path else name)),
        "file_sha256": str(info.get("fileSha256") or "").casefold(),
        "metadata_fetched": info.get("metadata_fetched"),
        "source_url": _lora_source_page(info),
        "description": _description_text(str(
            info.get("description") or info.get("modelDescription") or ""))[:4000],
        "thumb": preview or str(info.get("thumb") or ""),
        "cover": cover is not None,
        "cover_source": cover_source,
        "cover_ver": cover_ver,
        "default_negative_prompt": default_negative_for_model(
            name, family=family, base_model=str(info.get("baseModel") or ""), title=stem,
        ),
    }
    record.update(model_generation_presets.resolve(record, path))
    return record


def checkpoint_capabilities(name: str, snap: dict | None = None) -> dict:
    """Return workflow capabilities for the requested base model by Civitai category, treating unknown categories as unsupported."""
    wanted = str(name or "").strip()
    if not wanted:
        return workflow_capabilities("")
    data = snap if snap is not None else snapshot()
    wanted_key = wanted.casefold()
    record = next((
        item for item in data.get("checkpoints") or []
        if wanted_key in {
            str(item.get("name") or "").casefold(),
            str(item.get("title") or "").casefold(),
        }
    ), None)
    if record is None:
        return workflow_capabilities("")
    if record.get("supported") is not None:
        return {
            "workflow": str(record.get("workflow") or "unsupported"),
            "workflow_label": str(record.get("workflow_label") or "未知架构"),
            "supported": bool(record.get("supported")),
            "controlnet": bool(record.get("controlnet")),
            "unsupported_reason": str(record.get("unsupported_reason") or ""),
        }
    return workflow_capabilities(str(record.get("family") or ""))


def _checkpoint_roots() -> list[Path]:
    folders = [CKPT_DIR]
    if comfy_compat.enabled():
        settings = load_settings()
        folders.extend((A1111_MODELS / "checkpoints", DIFFUSION_MODELS_DIR))
        shared_ckpt = str(settings.get("webui_ckpt_dir") or "").strip()
        if shared_ckpt:
            folders.append(Path(shared_ckpt))
    out = []
    seen = set()
    for folder in folders:
        if not folder:
            continue
        path = Path(folder)
        marker = str(path).casefold()
        if marker not in seen and path.is_dir():
            seen.add(marker)
            out.append(path)
    return out


def list_checkpoints(*, use_api: bool | None = None) -> list[dict]:
    """List regular checkpoints and standalone diffusion models."""
    records: dict[str, dict] = {}
    paths_by_name: dict[str, Path] = {}
    seen: set[str] = set()
    family_overrides = load_checkpoint_family_overrides()
    for folder in _checkpoint_roots():
        for path, stat in _iter_weights(Path(folder)):
            key = str(path.resolve()).casefold()
            if key in seen:
                continue
            seen.add(key)
            loader = "unet" if Path(folder).name.casefold() == "diffusion_models" else "checkpoint"
            record = _checkpoint_record(
                path, name=path.name, stat=stat, loader=loader,
                family_overrides=family_overrides,
            )
            records[path.name.casefold()] = record
            paths_by_name[path.name.casefold()] = path

    options_by_loader: dict[str, list[str]] = {}
    if use_api is None:
        use_api = comfy_compat.enabled() and a1111.is_alive(0.5)
    if use_api and comfy_compat.enabled():
        # The API returns relative names ComfyUI can actually load; keep local scan results when the backend is offline.
        for loader, node, field in (
            ("checkpoint", "CheckpointLoaderSimple", "ckpt_name"),
            ("unet", "UNETLoader", "unet_name"),
        ):
            try:
                options = comfy_compat.model_options(node, field)
            except Exception:
                continue
            options_by_loader[loader] = list(options)
            for name in options:
                key = str(name).casefold()
                if key in records:
                    continue
                basename = PurePosixPath(str(name).replace("\\", "/")).name
                path = paths_by_name.get(basename.casefold())
                try:
                    stat = path.stat() if path else None
                except OSError:
                    stat = None
                records[key] = _checkpoint_record(
                    path, name=name, stat=stat, loader=loader,
                    family_overrides=family_overrides,
                )

    out = list(records.values())
    if options_by_loader:
        _apply_comfy_visibility(records, options_by_loader)
    split_dependencies = {
        "anima": ((ANIMA_ENCODER,), (ANIMA_VAE,)),
        "moss_image": (MOSS_ENCODERS, MOSS_VAES),
    }
    dependency_options = {}
    for family, (encoders, vaes) in split_dependencies.items():
        affected = [record for record in out if record.get("workflow") == family and record.get("supported")]
        if not affected or not comfy_compat.enabled():
            continue
        missing = []
        for node, field, folders, names in (
            ("CLIPLoader", "clip_name", ("text_encoders", "clip"), encoders),
            ("VAELoader", "vae_name", ("vae",), vaes),
        ):
            if node not in dependency_options:
                if use_api:
                    try:
                        dependency_options[node] = comfy_compat.model_options(node, field)
                    except a1111.ComfyError:
                        pass
                if node not in dependency_options:
                    dependency_options[node] = [path.name for folder in folders
                                                for path, _ in _iter_weights(A1111_MODELS / folder)]
            if not any(comfy_compat.match_model_option(name, dependency_options[node]) for name in names):
                missing.append(" / ".join(names))
        if missing:
            for record in affected:
                record.update(supported=False, missing_assets=missing,
                              unsupported_reason=record["workflow_label"] + " 缺少 " + "、".join(missing))
    out.sort(key=lambda x: x["name"].lower())
    return out


def remove_checkpoint(name: str, *, delete=permanent_delete) -> dict | None:
    """Permanently deletes the weight and leaves the model index unchanged if deletion fails."""
    roots = _checkpoint_roots()
    matches = [(path, root) for root in roots for path, _ in _iter_weights(root)
               if path.name == name]
    if len(matches) != 1:
        raise ValueError("找不到唯一的本地底模文件")
    path, root = matches[0]
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("底模文件不在允许的后端模型目录")
    try:
        stat = path.stat()
    except OSError:
        stat = None
    record = _checkpoint_record(path, name=path.name, stat=stat, loader="checkpoint")
    companions = model_companions(path)
    delete(path)
    for companion in companions:
        delete(companion)
    model_generation_presets.reset_manual(record, path)
    _drop_checkpoint_family_override(path)
    return invalidate(removed_checkpoint=name)


def set_checkpoint_family(name: str, family: str) -> dict:
    """Save the user-specified SDXL or Anima type for unrecognized self-imported base models."""
    wanted_family = str(family or "").strip().casefold()
    if wanted_family not in _MANUAL_FAMILIES:
        raise ValueError("模型类型只能是 SDXL 或 Anima")
    wanted_name = str(name or "")
    target = next((
        item for item in list_checkpoints()
        if str(item.get("name") or "") == wanted_name
    ), None)
    if target is None:
        raise ValueError("本机未找到此模型")
    if not target.get("family_editable"):
        raise ValueError("只能为类型未识别的自导入模型选择类型")
    key = str(target.get("family_key") or "")
    if not key:
        raise ValueError("无法确定模型文件身份")
    with _family_overrides_lock:
        items = _read_checkpoint_family_items()
        items[key] = wanted_family
        _write_checkpoint_family_items(items)
    invalidate()
    return snapshot(force=True)


def _weight_source_info(path: Path) -> dict:
    """Read weight sidecar information and return an empty object when download source metadata is absent."""
    for sibling in (path.with_suffix(path.suffix + ".civitai.info"),
                    path.with_suffix(".civitai.info")):
        try:
            data = json.loads(sibling.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict):
            return data
    return {}


def checkpoint_cover_file(name: str) -> Path | None:
    """Locate a local cover by base model name, supporting prompt sidecars and preview files next to the model."""
    wanted = str(name or "").strip()
    if not wanted:
        return None
    for root in _checkpoint_roots():
        for path, _ in _iter_weights(root):
            if wanted in (path.name, path.stem):
                cover, _ = cover_path(path.stem, path)
                return cover
    return None


_VARIANT_RE = re.compile(r"[-_](?:ep|epoch)?0*(\d+)(?:[-_]?final)?$", re.IGNORECASE)


def _cover_filename(name: str) -> str:
    """Maps a LoRA name to a cover filename without extension by replacing path separator characters and colons with underscores."""
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", (name or "").strip())
    safe = re.sub(r"\s+", " ", safe).strip(" .")
    return safe[:120]


def cover_path(name: str, model_path: Path | None = None) -> tuple[Path | None, str]:
    """Return the LoRA cover as file and source of user, preview, or empty; only user-selected data/covers images and static model.preview.png files are recognized, and unset covers stay empty rather than following the latest generated image."""
    safe = _cover_filename(name)
    if safe:
        for ext in (".jpg", ".png", ".webp"):
            candidate = COVERS_DIR / (safe + ext)
            if candidate.exists():
                return candidate, "user"
    if model_path is not None:
        for candidate in (model_path.with_suffix(".preview.png"),
                          model_path.with_suffix(".preview.jpg")):
            if candidate.exists():
                return candidate, "preview"
    return None, ""


def save_cover(name: str, source_image: Path) -> Path:
    """Resize the cover long edge to 512 and save it as JPEG while keeping an independent original for zooming so deleting the gallery image does not break the cover."""

    return save_cover_bytes(name, source_image.read_bytes())


def save_cover_bytes(name: str, data: bytes) -> Path:
    """Do the same as above using in-memory bytes for downloaded preview images."""
    from io import BytesIO

    from PIL import Image

    safe = _cover_filename(name)
    if not safe:
        raise ValueError("LoRA 名字是空的")
    COVERS_DIR.mkdir(parents=True, exist_ok=True)
    target = COVERS_DIR / (safe + ".jpg")
    with Image.open(BytesIO(data)) as img:
        extension = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp", "GIF": ".gif", "BMP": ".bmp", "TIFF": ".tif"}.get(img.format)
        if not extension:
            raise ValueError("不支持的封面图片格式")
        img.load()
        originals = COVERS_DIR / "originals"
        originals.mkdir(exist_ok=True)
        original = originals / (safe + extension)
        partial = original.with_name(original.name + ".part")
        partial.write_bytes(data)
        partial.replace(original)
        for suffix in (".png", ".jpg", ".webp", ".gif", ".bmp", ".tif"):
            if suffix != extension:
                (originals / (safe + suffix)).unlink(missing_ok=True)
        img = img.convert("RGB")
        img.thumbnail((512, 512), Image.LANCZOS)
        img.save(target, "JPEG", quality=88, optimize=True)
    # Keep only one cover per LoRA: delete old other-format files (png or webp) so cover_path does not pick up stale files.
    for ext in (".png", ".webp"):
        (COVERS_DIR / (safe + ext)).unlink(missing_ok=True)
    return target


def clear_cover(name: str) -> int:
    """Removes the manually set cover and returns the number of files deleted without touching an adjacent .preview.png."""
    safe = _cover_filename(name)
    removed = 0
    if safe:
        for ext in (".png", ".jpg", ".webp", ".gif", ".bmp", ".tif"):
            (COVERS_DIR / "originals" / (safe + ext)).unlink(missing_ok=True)
        for ext in (".jpg", ".png", ".webp"):
            path = COVERS_DIR / (safe + ext)
            if path.exists():
                try:
                    path.unlink()
                    removed += 1
                except OSError:
                    pass
    return removed


def cover_original_file(name: str) -> Path | None:
    safe = _cover_filename(name)
    if not safe:
        return None
    for ext in (".png", ".jpg", ".webp", ".gif", ".bmp", ".tif"):
        candidate = COVERS_DIR / "originals" / (safe + ext)
        if candidate.is_file():
            return candidate
    target = cover_file(name)
    # The preview beside the model is the source file, while legacy user covers are downscaled to 512 and must not masquerade as originals.
    if target is not None and target.parent != COVERS_DIR:
        return target
    return None


def cover_file(name: str) -> Path | None:
    """Locate the cover file by LoRA name, first via the list_loras table and then falling back to data/covers."""
    hit = _cover_targets.get(name)
    if hit:
        path = Path(hit)
        if path.exists():
            return path
    path, _ = cover_path(name)
    return path


def _split_override_words(value) -> list[str]:
    """Convert trigger or prompt text into deduplicated tags while preserving the author original words and order."""
    if isinstance(value, str):
        parts = re.split(r"[,\n;；，]+", value)
    elif isinstance(value, list):
        parts = []
        for item in value:
            if not isinstance(item, str):
                raise ValueError("标签必须是字符串")
            parts.extend(re.split(r"[,\n;；，]+", item))
    elif value is None:
        parts = []
    else:
        raise ValueError("标签得是字符串或字符串数组")
    out: list[str] = []
    for part in parts:
        word = str(part).strip()
        if word and word not in out:
            out.append(word)
    return out


def _split_raw_rows(value) -> list[str]:
    """Preserve raw trigger words line by line in ungrouped mode without splitting commas into multiple lines."""
    if isinstance(value, str):
        parts = re.split(r"[\n;；]+", value)
    elif isinstance(value, list):
        for item in value:
            if not isinstance(item, str):
                raise ValueError("原始触发词数组里必须都是字符串")
        parts = list(value)
    elif value is None:
        parts = []
    else:
        raise ValueError("原始触发词得是字符串或字符串数组")
    out: list[str] = []
    for part in parts:
        row = str(part).strip()
        if row and row not in out:
            out.append(row)
    return out


def _normalize_override_group(group, index: int) -> dict:
    """Validates one chunk with the name used only for display, leaving duplicate-name policy to the caller."""
    if not isinstance(group, dict):
        raise ValueError(f"第 {index} 组得是对象")
    name = group.get("name")
    if not isinstance(name, str):
        raise ValueError(f"第 {index} 组的组名必须是字符串")
    name = name.strip()
    if not name:
        raise ValueError(f"第 {index} 组缺少组名")
    prompt = group.get("prompt")
    if prompt is not None and not isinstance(prompt, (str, list)):
        raise ValueError(f"组「{name}」的提示词得是字符串或数组")
    tags = _split_override_words(prompt)
    if not tags:
        raise ValueError(f"组「{name}」没有提示词")
    return {"name": name, "prompt": ", ".join(tags), "tags": tags}


def normalize_manual_override(base, groups) -> dict:
    """Validate and normalize manual groups, raising ValueError on any invalid item so callers do not write; base is an optional shared string or list and groups require unique non-empty names and non-empty prompts with strict type checks."""
    if not isinstance(base, (str, list)) and base is not None:
        raise ValueError("公共基础词得是字符串或数组")
    base_words = _split_override_words(base)
    if not isinstance(groups, list):
        raise ValueError("groups 得是数组")
    if not groups:
        raise ValueError("至少保留一个手工组")
    normalized: list[dict] = []
    seen: set[str] = set()
    for index, group in enumerate(groups, start=1):
        item = _normalize_override_group(group, index)
        name = item["name"]
        key = name.casefold()
        if key in seen:
            raise ValueError(f"组名重复：{name}")
        seen.add(key)
        normalized.append(item)
    return {"mode": "manual", "base": base_words, "groups": normalized}


def normalize_structured_override(base, groups) -> dict:
    """Preserve original IDs during per-group editing because display names may repeat while stable IDs guarantee identity."""
    if not isinstance(base, (str, list)):
        raise ValueError("缺少第0套基础提示词")
    if not isinstance(groups, list):
        raise ValueError("groups 得是数组")
    normalized_groups = []
    seen = set()
    for index, original in enumerate(groups, start=1):
        group = _normalize_override_group(original, index)
        ident = original.get("id")
        if not isinstance(ident, str):
            raise ValueError("衣装组标识缺失或重复，请重新打开编辑窗口")
        ident = ident.strip()
        if not ident or ident == "__base__" or ident in seen:
            raise ValueError("衣装组标识缺失或重复，请重新打开编辑窗口")
        seen.add(ident)
        group["id"] = ident
        normalized_groups.append(group)
    return {
        "mode": "structured",
        "base": _split_override_words(base),
        "groups": normalized_groups,
    }


def _normalize_override(value) -> dict | None:
    """Read legacy files as bare arrays or objects with triggers while also accepting the new manual grouping format."""
    if isinstance(value, list):
        try:
            return {"mode": "raw", "triggers": _split_raw_rows(value)}
        except ValueError:
            return None
    if not isinstance(value, dict):
        return None
    if value.get("mode") == "structured":
        try:
            return normalize_structured_override(value.get("base"), value.get("groups"))
        except ValueError:
            return None
    if value.get("mode") == "manual" or value.get("groups") is not None:
        try:
            normalized = normalize_manual_override(value.get("base"), value.get("groups"))
        except ValueError:
            return None
        return normalized
    try:
        return {"mode": "raw", "triggers": _split_raw_rows(value.get("triggers"))}
    except ValueError:
        return None


def _read_lora_favorites_raw() -> set[str]:
    """Accepts both list and items-wrapped formats and preserves LoRA name whitespace without stripping trailing spaces."""
    try:
        payload = json.loads(LORA_FAVORITES_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    values = payload.get("items") if isinstance(payload, dict) else payload
    if not isinstance(values, list):
        return set()
    return {str(name) for name in values if str(name)}


def load_lora_favorites() -> set[str]:
    try:
        mtime = LORA_FAVORITES_PATH.stat().st_mtime
    except OSError:
        _favorites_cache.update({"at": None, "data": set()})
        return set()
    if _favorites_cache.get("at") == mtime:
        return set(_favorites_cache.get("data") or ())
    data = _read_lora_favorites_raw()
    _favorites_cache.update({"at": mtime, "data": data})
    return set(data)


def set_lora_favorite(name: str, favorite: bool) -> set[str]:
    """Persist favorite state using exact scanned group names without case or whitespace normalization."""
    name = str(name or "")
    if not name:
        raise ValueError("LoRA 名称不能为空")
    with _favorites_lock:
        data = load_lora_favorites()
        if favorite:
            data.add(name)
        else:
            data.discard(name)
        LORA_FAVORITES_PATH.parent.mkdir(parents=True, exist_ok=True)
        temp = LORA_FAVORITES_PATH.with_suffix(LORA_FAVORITES_PATH.suffix + ".tmp")
        payload = {"version": 1, "items": sorted(data)}
        temp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(temp, LORA_FAVORITES_PATH)
        _favorites_cache.update({"at": LORA_FAVORITES_PATH.stat().st_mtime, "data": set(data)})
        return set(data)


def _read_trigger_file_raw() -> dict:
    """Read from disk verbatim so writing another model preserves all existing entries and unrecognized fields."""
    try:
        raw = json.loads(LORA_TRIGGERS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def load_trigger_overrides() -> dict[str, dict]:
    """Read prompt overrides accepting raw, manual and structured formats that preserve outfit IDs."""
    try:
        mtime = LORA_TRIGGERS_PATH.stat().st_mtime
    except OSError:
        _triggers_cache.update({"at": None, "data": {}})
        return {}
    if _triggers_cache.get("at") == mtime and _triggers_cache.get("data") is not None:
        return _triggers_cache["data"]
    data: dict[str, dict] = {}
    for key, value in _read_trigger_file_raw().items():
        normalized = _normalize_override(value)
        if normalized is not None:
            data[str(key)] = normalized
    _triggers_cache.update({"at": mtime, "data": data})
    return data


def save_trigger_override(name: str, payload: dict | list | None) -> dict[str, dict]:
    """Writes or deletes a LoRA override where payload=None restores auto-detection, validating fully before writing so failures raise ValueError without changing the old file and only replacing the target entry while preserving other model manual group objects."""
    with _triggers_lock:
        raw = _read_trigger_file_raw()
        if payload is None:
            raw.pop(name, None)
        else:
            if isinstance(payload, dict) and payload.get("mode") == "structured":
                normalized = normalize_structured_override(
                    payload.get("base", payload.get("base_triggers")), payload.get("groups"))
            elif isinstance(payload, dict) and (payload.get("mode") == "manual"
                                              or "groups" in payload):
                # Manual grouping keeps specific validation errors for empty name, empty group, duplicate name, and type.
                normalized = normalize_manual_override(
                    payload.get("base", payload.get("base_triggers")),
                    payload.get("groups"))
            else:
                normalized = _normalize_override(payload)
                if normalized is None:
                    raise ValueError("触发词覆盖格式不合法")
            if normalized["mode"] in ("manual", "structured"):
                raw[name] = {
                    "mode": normalized["mode"],
                    "base": normalized["base"],
                    "groups": normalized["groups"],
                }
            else:
                raw[name] = {"mode": "raw", "triggers": normalized["triggers"]}
        LORA_TRIGGERS_PATH.parent.mkdir(parents=True, exist_ok=True)
        LORA_TRIGGERS_PATH.write_text(
            json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")
        _triggers_cache.update({"at": None, "data": None})
    return load_trigger_overrides()


def parse_variant(stem: str) -> tuple[str, int, bool]:
    """Parse epoch snapshot filenames into base name, epoch, and final flag, treating unsuffixed names as final and ignoring _v1 as an epoch since v is not numeric."""
    match = _VARIANT_RE.search(stem)
    if not match:
        return stem, 0, True
    base = stem[:match.start()]
    if not base:
        return stem, 0, True
    is_final = match.group(0).lower().endswith("final")
    try:
        epoch = int(match.group(1))
    except ValueError:
        epoch = 0
    return base, epoch, is_final


def _with_base_outfit(base, outfits, status):
    """Keep the base set 0 free of outfits and include shared author outfit words only in sets from 1 onward."""
    base = list(base or [])
    outfits = list(outfits or [])
    if status == "structured":
        return base, [{"id": "__base__", "label": "第0套 · 角色基础", "tags": [],
                       "prompt": "", "is_base": True}] + outfits
    if not base or status in ("raw", "ungrouped", "empty"):
        return base, outfits
    clothing = [
        tag for tag in base
        if _looks_like_clothing(tag) and not _looks_like_body_accessory(tag)
    ]
    identity = [
        tag for tag in base
        if not (_looks_like_clothing(tag) and not _looks_like_body_accessory(tag))
    ]
    if not identity:
        return base, outfits
    choices = [{"id": "__base__", "label": "第0套 · 角色基础", "tags": [], "prompt": "",
                "token": "", "source": "base_only", "confidence": "high", "is_base": True}]
    for outfit in outfits:
        if outfit.get("is_base") or outfit.get("id") == "__base__":
            continue
        tags = list(dict.fromkeys(clothing + list(outfit.get("tags") or [])))
        choices.append({**outfit, "tags": tags, "prompt": ", ".join(tags)})
    return identity, choices


def list_loras(*, only_base: str | None = None) -> list[dict]:
    """Scan the LoRA library and group epoch snapshots by base name, marking files outside the A1111 webui_lora_dir as not imported."""
    settings = load_settings()
    favorites = load_lora_favorites()
    folders = [Path(p) for p in settings.get("lora_dirs") or []]
    webui_dir = Path(settings.get("webui_lora_dir") or "")
    loadable_dirs = [webui_dir] if str(webui_dir) else []
    if comfy_compat.enabled():
        comfy_loras = A1111_MODELS / "loras"
        if not any(str(folder).casefold() == str(comfy_loras).casefold() for folder in folders):
            folders.append(comfy_loras)
        if not any(str(folder).casefold() == str(comfy_loras).casefold()
                   for folder in loadable_dirs):
            loadable_dirs.append(comfy_loras)

    # Maps base to filename-to-entry; the same LoRA may exist in training output and A1111 directories, so deduplicate by filename and prefer the directly loadable A1111 copy.
    groups: dict[str, dict[str, dict]] = {}
    seen_paths: set[str] = set()
    for folder in folders:
        for path, stat in _iter_weights(folder):
            key = str(path.resolve()).lower()
            if key in seen_paths:
                continue
            seen_paths.add(key)
            name = path.stem                            # The lora tag syntax uses this.
            base, epoch, final = parse_variant(name)
            if only_base is not None and base != only_base:
                continue
            inside_webui = False
            for loadable in loadable_dirs:
                try:
                    if path.resolve().is_relative_to(loadable.resolve()):
                        inside_webui = True
                        break
                except (OSError, ValueError):
                    continue
            tags = lora_tags(path, name)
            declared_family = str(tags.get("declared_family") or "").casefold()
            family = (
                declared_family
                or guess_family(path)
                or family_from_base(str(tags.get("base_model") or ""))
                or ("anima" if is_anima_model(name) else "")
            )
            target = guess_train_target(path)
            slot = groups.setdefault(base, {})
            previous = slot.get(name)
            if previous is not None and previous["in_webui"] and not inside_webui:
                continue                                     # Already present in the A1111 side.
            slot[name] = {
                "name": name,
                "base": base,
                "epoch": epoch,
                "final": final,
                "path": str(path),
                "dir": str(folder),
                "size_mb": round(stat.st_size / 1024 ** 2, 1),
                "mtime": int(stat.st_mtime),
                "in_webui": inside_webui,
                "triggers": tags["triggers"],
                "groups": tags.get("groups") or [],
                "outfits": tags.get("outfits") or [],
                "base_triggers": tags.get("base_triggers") or [],
                "fixed_triggers": tags.get("fixed_triggers") or [],
                "blocks": tags.get("blocks") or [],
                "triggers_source": tags.get("source", ""),   # Source: civitai / trained / empty.
                "group_status": tags.get("group_status", ""),  # author_structure / author_parsed / self_contained / ungrouped
                "group_source": tags.get("group_source", ""),  # author_rows / author_description / author_token / sidecar
                "group_warnings": tags.get("group_warnings") or [],
                "version_id": tags.get("version_id", ""),
                "source_url": tags.get("source_url", ""),
                "description_present": bool(tags.get("description_present")),
                "top_tags": tags["top_tags"],
                "base_model": tags.get("base_model", ""),   # Author-declared base model from Civitai.
                "family": family,                           # Detected generation.
                "declared_family": tags.get("declared_family", ""),
                "train_target": target,                     # unet, te, both, or empty.
            }

    out = []
    _cover_targets.clear()
    overrides = load_trigger_overrides()          # Manually edited trigger words keyed by group name.
    for base, slot in groups.items():
        variants = list(slot.values())
        # The version without a suffix, such as the final checkpoint saved by kohya, has no step number, so rank it as max step plus one.
        max_epoch = max((v["epoch"] for v in variants), default=0)
        for v in variants:
            if v["epoch"] == 0 and v["final"]:
                v["epoch"] = max_epoch + 1
        # Choose the primary variant by A1111-loadability first, then final, then higher epoch.
        ordered = sorted(variants, key=lambda v: (v["in_webui"], v["final"], v["epoch"], v["mtime"]),
                         reverse=True)
        primary = ordered[0]
        # Key covers by group name plus base so they follow the group across epoch snapshots instead of disappearing.
        primary_path = Path(primary["path"])
        cover, cover_source = cover_path(base, primary_path)
        if cover:
            _cover_targets[base] = str(cover)
        # Cover file version parameter; browsers keep using the decoded cached image for the same URL, so changing the cover without this parameter still shows the old image.
        try:
            cover_ver = int(cover.stat().st_mtime_ns) if cover else 0
        except OSError:
            cover_ver = 0
        override = overrides.get(base)
        # If edited, use the saved version: raw writes all raw triggers ungrouped, while manual combines common base terms with manually named groups, both independent of auto-detection.
        groups_auto = primary.get("groups") or []
        outfits_auto = primary.get("outfits") or []
        base_auto = primary.get("base_triggers") or []
        blocks_auto = primary.get("blocks") or []
        trigger_mode = "auto"
        if override is not None and override.get("mode") in ("manual", "structured"):
            trigger_mode = override["mode"]
            base_triggers = list(override.get("base") or [])
            outfits = []
            groups = []
            for index, group in enumerate(override.get("groups") or [], start=1):
                tags = [str(t).strip() for t in (group.get("tags") or []) if str(t).strip()]
                if not tags:
                    continue
                name = str(group.get("name") or f"组{index}")
                prompt = str(group.get("prompt") or ", ".join(tags))
                token = tags[0]
                outfits.append({"id": group.get("id", f"manual-{index}"), "token": token, "label": name,
                                "tags": tags, "prompt": prompt,
                                "source": "manual", "confidence": "high"})
                groups.append({"token": token, "tags": tags, "prompt": prompt})
            fixed_triggers = list(base_triggers)
            blocks = _numbered_prompt_blocks(
                [group.get("prompt") or "" for group in override.get("groups") or []],
                [group.get("id") or "" for group in override.get("groups") or []],
            )
            triggers = base_triggers + [t for t in _flatten_groups(groups)
                                        if t not in base_triggers]
            group_status, group_source, group_warnings = trigger_mode, "user", []
        elif override is not None:
            trigger_mode = "raw"
            words = [str(w).strip() for w in (override.get("triggers") or []) if str(w).strip()]
            groups = _split_trigger_groups(words)
            outfits = []
            base_triggers = []
            fixed_triggers = []
            blocks = _numbered_prompt_blocks(words)
            triggers = _flatten_groups(groups)
            group_status, group_source, group_warnings = "raw", "user", []
        else:
            groups = groups_auto
            outfits = outfits_auto
            base_triggers = base_auto
            fixed_triggers = []
            blocks = blocks_auto or _numbered_prompt_blocks(
                [group.get("prompt") or "" for group in groups_auto])
            triggers = primary["triggers"]
            group_status = primary.get("group_status", "")
            group_source = primary.get("group_source", "")
            group_warnings = primary.get("group_warnings") or []
        triggers_source = "user" if override is not None else primary["triggers_source"]
        base_triggers, outfits = _with_base_outfit(base_triggers, outfits, group_status)
        out.append({
            "name": primary["name"],
            "base": base,
            "favorite": base in favorites,
            "cover": bool(cover),                     # No cover means False and the card shows only the first letter.
            "cover_source": cover_source,             # user is the one you picked, and preview is the static image beside the model.
            "cover_ver": cover_ver,
            "source_cover": str(_weight_source_info(primary_path).get("thumb") or "") if not cover else "",
            "size_mb": primary["size_mb"],
            "path": primary["path"],
            "in_webui": primary["in_webui"],
            "triggers": triggers,
            "groups": groups,
            "outfits": outfits,
            "base_triggers": base_triggers,
            "fixed_triggers": fixed_triggers,
            "blocks": blocks,
            "groups_auto": groups_auto,
            "outfits_auto": outfits_auto,
            "base_triggers_auto": base_auto,
            "blocks_auto": blocks_auto,
            "triggers_auto": _flatten_groups(groups_auto),
            "triggers_source": triggers_source,
            "trigger_mode": trigger_mode,
            "group_status": group_status,
            "group_source": group_source,
            "group_warnings": group_warnings,
            "version_id": primary.get("version_id", ""),
            "source_url": primary.get("source_url", ""),
            "description_present": bool(primary.get("description_present")),
            "top_tags": primary["top_tags"],
            "base_model": primary["base_model"],
            "family": primary["family"],
            "family_label": FAMILY_LABELS.get(primary["family"], "未识别"),
            "declared_family": primary["declared_family"],
            "train_target": primary["train_target"],
            "train_target_label": train_target_label(primary["train_target"], primary["family"]),
            "variants": [{
                "source_title": str(_weight_source_info(Path(v["path"])).get("name") or ""),
                "name": v["name"], "epoch": v["epoch"], "final": v["final"],
                "in_webui": v["in_webui"], "size_mb": v["size_mb"], "path": v["path"],
                "family": v["family"], "train_target": v["train_target"],
                "train_target_label": train_target_label(v["train_target"], v["family"]),
                "source_url": v.get("source_url", ""), "version_id": v.get("version_id", ""),
            } for v in sorted(variants, key=lambda v: (-v["epoch"], v["name"]))],
        })
    # Sort the library alphabetically by group name (directly A1111-loadable entries still first) for easy lookup; epoch order stays only in each record already-sorted variants list and does not affect global sorting.
    out.sort(key=lambda x: (not x["in_webui"], x["base"].lower()))
    return out


def list_upscalers(use_api: bool = True) -> list[str]:
    if use_api:
        try:
            items = a1111.upscalers(timeout=LIST_TIMEOUT)
            names = [i.get("name") for i in items if i.get("name")]
            if names:
                return _dedupe(names)
        except a1111.ApiError:
            pass
    if comfy_compat.enabled():
        return []
    found = [p.stem for p in ESRGAN_DIR.glob("*.pth")] if ESRGAN_DIR.exists() else []
    return _dedupe([*found, *FALLBACK_UPSCALERS])


def list_samplers(use_api: bool = True) -> tuple[list[str], list[str]]:
    if use_api and comfy_compat.enabled():
        from comfy_backend import ComfyError

        try:
            samplers = comfy_compat.model_options("KSampler", "sampler_name")
            schedulers = comfy_compat.model_options("KSampler", "scheduler")
        except ComfyError:
            return FALLBACK_SAMPLERS, FALLBACK_SCHEDULERS
        return (
            [label for label in FALLBACK_SAMPLERS if comfy_compat.sampler_name(label) in samplers],
            [label for label in FALLBACK_SCHEDULERS if comfy_compat.scheduler_name(label) in schedulers],
        )
    if use_api:
        try:
            samplers = [s.get("name") for s in a1111.samplers(timeout=LIST_TIMEOUT) if s.get("name")]
            schedulers = [s.get("name") for s in a1111.schedulers(timeout=LIST_TIMEOUT) if s.get("name")]
            if samplers:
                return samplers, (schedulers or FALLBACK_SCHEDULERS)
        except a1111.ApiError:
            pass
    return FALLBACK_SAMPLERS, FALLBACK_SCHEDULERS


# ---------------------------------------------------------------- ADetailer

# Detection models may live in these locations because ADetailer versions and installs differ.
ADETAILER_DIRS = ("models/adetailer", "models/ultralytics/bbox", "models/ultralytics/segm")
ADETAILER_EXT = "sd-webui-adetailer"


def adetailer_info() -> dict:
    """Reports whether ADetailer is usable and available detection models, distinguishing an uninstalled extension as unavailable, an installed extension with no models as usable through on-demand download, and available models with fallback to the first listed default."""
    if comfy_compat.enabled():
        models = comfy_compat.detail_models()
        return {"installed": bool(models), "models": models, "ext_dir": "", "dirs": [],
                "note": "" if models else "自动细化检测环境尚未配置"}
    ext = A1111_DIR / "extensions" / ADETAILER_EXT
    installed = ext.is_dir()
    models: list[str] = []
    dirs: list[str] = []
    for rel in ADETAILER_DIRS:
        folder = A1111_DIR / rel
        if not folder.is_dir():
            continue
        dirs.append(str(folder))
        try:
            for path in sorted(folder.glob("*.pt")):
                if path.name not in models:
                    models.append(path.name)
        except OSError:
            continue
    if not installed:
        note = "没装 ADetailer 扩展，面部/手部修复不可用"
    elif not models:
        note = "已安装 ADetailer；检测模型可来自缓存，缺失时会自动下载"
    else:
        note = ""
    return {"installed": installed, "ext_dir": str(ext), "dirs": dirs,
            "models": models, "note": note}


def effective_defaults(settings: dict, snap: dict | None = None) -> dict:
    """Check configured defaults against actual local assets and substitute usable ones where missing, recording substitutions in machine-readable form and Chinese missing explanations so users do not think the client is broken."""
    settings = settings or {}
    snap = snap if snap is not None else snapshot()
    out: dict = {"missing": [], "substituted": []}

    def resolve(field: str, label: str, wanted, options: list) -> str:
        wanted = str(wanted or "").strip()
        options = [str(item) for item in (options or []) if str(item or "").strip()]
        # Match case-insensitively because A1111 /sdapi/v1/schedulers returns lowercase automatic while settings store Automatic, and keep the spelling returned by the API when matched instead of replacing it, avoiding the false missing default scheduler warning seen on 2026-09-28.
        by_lower = {item.lower(): item for item in options}
        if wanted and wanted.lower() in by_lower:
            return by_lower[wanted.lower()]
        if not options:
            # If nothing is selectable, keep the original value and let the backend report an error instead of inventing a nonexistent name.
            if wanted:
                out["missing"].append(f"{label}「{wanted}」本机没有，而且一个可用的都没有")
            return wanted
        pick = options[0]
        if wanted and wanted != pick:
            out["missing"].append(f"{label}「{wanted}」本机没有，已改用「{pick}」")
            out["substituted"].append({"field": field, "was": wanted, "now": pick})
        elif not wanted:
            out["missing"].append(f"没设{label}，已用「{pick}」")
        return pick

    checkpoints = [
        item.get("name") for item in (snap.get("checkpoints") or [])
        if item.get("name") and (not comfy_compat.enabled() or item.get("supported") is not False)
    ]
    out["default_model"] = resolve("default_model", "默认底模",
                                   settings.get("default_model"), checkpoints)
    upscale_options = snap.get("upscalers") or []
    wanted_upscaler = settings.get("default_upscaler")
    if comfy_compat.enabled():
        # There is no resource manifest when the backend is not running, so built-in scaling and optional weights must be judged separately.
        upscale_options = [*snap.get("model_upscalers", []), *upscale_options]
        if not upscale_options:
            wanted_upscaler = ""
    out["default_upscaler"] = resolve("default_upscaler", "默认放大算法",
                                      wanted_upscaler, upscale_options)
    out["default_sampler"] = resolve("default_sampler", "默认采样器",
                                     settings.get("default_sampler"), snap.get("samplers") or [])
    out["default_scheduler"] = resolve("default_scheduler", "默认调度器",
                                       settings.get("default_scheduler"), snap.get("schedulers") or [])

    ad = snap.get("adetailer") or {}
    out["adetailer_available"] = bool(ad.get("installed"))
    out["adetailer_models"] = list(ad.get("models") or [])
    out["adetailer_note"] = ad.get("note") or ""
    if not ad.get("installed"):
        out["adetailer_key"] = ""
        out["face_model"] = ""
        out["hand_model"] = ""
        out["missing"].append("ADetailer 扩展没装：面部/手部修复这一块用不了")
    else:
        out["adetailer_key"] = str(settings.get("adetailer_key") or "ADetailer")
        available = out["adetailer_models"]
        for field, label in (("face_model", "面部检测模型"), ("hand_model", "手部检测模型")):
            wanted = str(settings.get(field) or "").strip()
            if comfy_compat.enabled():
                candidates = [name for name in available if field.split("_")[0] in name.casefold()]
                out[field] = wanted if wanted in candidates else next(iter(candidates), "")
                continue
            # Keep the original name when no models exist because ADetailer downloads it itself.
            if available and wanted and wanted not in available:
                pick = available[0]
                out[field] = pick
                out["missing"].append(f"{label}「{wanted}」本机没有，已改用「{pick}」")
                out["substituted"].append({"field": field, "was": wanted, "now": pick})
            else:
                out[field] = wanted
    out["face_available"] = out["adetailer_available"] and (bool(out["face_model"]) or not comfy_compat.enabled())
    out["hand_available"] = out["adetailer_available"] and (bool(out["hand_model"]) or not comfy_compat.enabled())
    return out


def validate_selection(body: dict, *, model: str = "", snap: dict | None = None) -> None:
    """Verify explicit resources before submission and block only selections that definitely do not exist or have known architecture conflicts."""
    forced = snap is not None
    if snap is None:
        snap = snapshot(force=False)
    checkpoints = snap.get("checkpoints") or []
    selected = None
    if model:
        selected = next((x for x in checkpoints if str(model).casefold() in
                         {str(x.get("name", "")).casefold(), str(x.get("title", "")).casefold()}), None)
        if selected is None and not forced:
            snap = snapshot(force=True)
            forced = True
            checkpoints = snap.get("checkpoints") or []
            selected = next((x for x in checkpoints if str(model).casefold() in
                             {str(x.get("name", "")).casefold(), str(x.get("title", "")).casefold()}), None)
        if selected is None:
            raise ValueError(f"底模「{model}」当前不存在，请刷新资源后重新选择")
        if comfy_compat.enabled():
            capability = checkpoint_capabilities(model, snap)
            if not capability["supported"]:
                raise ValueError(capability["unsupported_reason"])
            if not capability["controlnet"]:
                raw_controls = body.get("controlnets") or []
                active = isinstance(raw_controls, list) and any(
                    isinstance(item, dict)
                    and comfy_compat.active_control_unit(item)
                    and (item.get("image_id") or item.get("image"))
                    for item in raw_controls
                )
                if active:
                    raise ValueError(
                        f"{capability['workflow_label']} 工作流不支持 ControlNet；"
                        "请关闭参考图控制或切换到 SDXL 模型"
                    )
    family = (selected or {}).get("family")
    loras = body.get("loras") or []
    if not isinstance(loras, list) or any(not isinstance(x, dict) for x in loras):
        raise ValueError("LoRA 必须是对象列表")
    available = []
    for group in snap.get("loras") or []:
        available.append(group)
        available.extend(group.get("variants") or [])
    for item in loras:
        name = str(item.get("name") or "")
        if not name.strip():
            continue
        match = next((x for x in available if str(x.get("name", "")).casefold() == name.casefold()), None)
        if match is None and not forced:
            snap = snapshot(force=True)
            forced = True
            available = []
            for group in snap.get("loras") or []:
                available.append(group)
                available.extend(group.get("variants") or [])
            match = next((x for x in available if str(x.get("name", "")).casefold() == name.casefold()), None)
        if match is None:
            raise ValueError(f"LoRA「{name}」不在当前本地资源列表，请刷新资源后重新选择")
        if match.get("in_webui") is False:
            raise ValueError(f"LoRA「{name}」尚未导入后端目录，请先同步资源")
        other = match.get("family") or match.get("declared_family")
        strict_families = ("sd15", "sd2", "sdxl", "anima", "moss_image")
        if family in strict_families and other in strict_families and family != other:
            other_label = FAMILY_LABELS.get(other, other)
            family_label = FAMILY_LABELS.get(family, family)
            raise ValueError(f"LoRA「{name}」为 {other_label}，与底模 {family_label} 不兼容")
    # The offline snapshot includes a fallback sampler list and must not be used to deny extended algorithms the backend may provide.
    fields = [("upscaler", "upscalers", "放大算法"), ("sampler", "samplers", "采样器"),
              ("scheduler", "schedulers", "调度器")]
    for key, options_key, label in fields:
        values = [body.get(key)]
        if key == "upscaler" and isinstance(body.get("hires"), dict):
            hires_upscaler = body["hires"].get(key)
            if not (comfy_compat.enabled() and str(hires_upscaler) in LATENT_RESIZERS):
                values.append(hires_upscaler)
        options = {str(x).casefold() for x in snap.get(options_key) or []}
        if snap.get("webui_online") and options:
            for value in values:
                if value and str(value).casefold() not in options:
                    raise ValueError(f"{label}「{value}」后端未提供，请刷新资源")


def select_controlnet_model(cn: dict, info: dict) -> str:
    """Pick a model by explicit selection or a unique match rather than assigning the first list item to every control type."""
    models = info.get("models") or []
    wanted = str(cn.get("model") or "").strip()
    if wanted:
        if wanted not in models:
            raise ValueError(f"ControlNet 模型「{wanted}」后端未提供")
        return wanted
    key = str(cn.get("type") or "").lower()
    kind = next((x for x in info.get("types") or [] if x.get("key") == key), {})
    hints = kind.get("model_hints") or {"pose": ("openpose", "pose", "union"), "openpose": ("openpose", "pose", "union"),
             "depth": ("depth", "union"), "canny": ("canny", "union"),
             "lineart": ("lineart", "mistoline", "union"), "tile": ("tile", "union"),
             "scribble": ("scribble", "union")}.get(key, (key,) if key else ())
    candidates = [m for m in models if hints and any(h in m.lower() for h in hints)]
    if len(candidates) == 1:
        return candidates[0]
    raise ValueError("无法唯一确定适合此控制类型的 ControlNet 模型，请明确选择模型")


def snapshot(force: bool = False) -> dict:
    """Returns the frontend resource manifest with a 30-second cache that serves the stale list immediately and rescans in the background after expiry."""
    now = time.time()
    with _cache_lock:
        cached, stamp = _cache["data"], _cache["at"]
    if not force and cached is not None:
        if now - stamp >= _TTL:
            _refresh_in_background()
        return cached
    return _build_snapshot()


_scan_lock = threading.Lock()


def _build_snapshot() -> dict:
    # Concurrent refreshes share one scan and invalidate with at=0 so stale lists are not reused.
    with _cache_lock:
        previous = _cache["data"]
    with _scan_lock:
        with _cache_lock:
            if _cache["at"] and _cache["data"] is not previous:
                return _cache["data"]
        return _scan_and_publish()


def _scan_and_publish() -> dict:
    # Deletion can run in parallel with background scanning, and a scan started before invalidation must not republish the old list.
    while True:
        with _cache_lock:
            revision = _cache_revision
        data = _scan_snapshot()
        data["revision"] = revision
        with _cache_lock:
            if revision != _cache_revision:
                continue
            _cache.update({"at": time.time(), "data": data})
            return data


def _scan_snapshot() -> dict:
    # Unified liveness probe; use local files only when offline. Without the backend, three list endpoints each take 1.9 seconds to fail, so one probe avoids four wasted seconds.
    alive = a1111.is_alive(0.5 if comfy_compat.enabled() else 1.5)
    samplers, schedulers = list_samplers(use_api=alive)
    upscalers = list_upscalers(use_api=alive)
    comfy = comfy_compat.enabled()
    data = {
        "checkpoints": list_checkpoints(use_api=alive),
        "loras": list_loras(),
        "upscalers": upscalers,
        "model_upscalers": [name for name in upscalers if name not in ("Lanczos", "Nearest")] if comfy else upscalers,
        "face_restoration": comfy_compat.face_restoration_available() if comfy else True,
        "pose_preprocessor": comfy_compat.pose_available() if comfy else True,
        "samplers": samplers,
        "schedulers": schedulers,
        "adetailer": adetailer_info(),
        "webui_online": alive,
    }
    return data


def _refresh_in_background() -> None:
    """Trigger one background rescan only if no scan thread is already running to avoid piling up work."""
    with _refresh_lock:
        if _refreshing["on"]:
            return
        _refreshing["on"] = True

    def work() -> None:
        try:
            _build_snapshot()
        except Exception:                     # noqa: BLE001 - background refresh failures must not affect any request.
            pass
        finally:
            with _refresh_lock:
                _refreshing["on"] = False

    try:
        threading.Thread(target=work, daemon=True, name="resources-refresh").start()
    except RuntimeError:
        with _refresh_lock:
            _refreshing["on"] = False


def invalidate(*, removed_checkpoint: str | None = None, removed_lora: str | None = None) -> dict | None:
    global _cache_revision
    with _cache_lock:
        _cache_revision = max(_cache_revision + 1, time.time_ns() // 1000)
        cached = _cache["data"]
        if removed_checkpoint is not None and cached is not None:
            cached = {**cached, "revision": _cache_revision, "checkpoints": [
                model for model in cached.get("checkpoints", []) if model["name"] != removed_checkpoint
            ]}
        elif removed_lora is not None and cached is not None:
            cached = {**cached, "revision": _cache_revision, "loras": [
                lora for lora in cached.get("loras", [])
                if (lora.get("base") or lora.get("name")) != removed_lora
            ]}
        else:
            cached = None
        _cache.update({"at": 0.0, "data": cached})
        return cached


# LoRA auto-sync

def sync_loras_to_webui() -> dict:
    """Link LoRAs found in lora_dirs but absent from the A1111 directory, preferring same-volume hard links for speed and no extra disk use and falling back to copying across volumes or unsupported filesystems."""
    settings = load_settings()
    if not settings.get("auto_sync_loras", True):
        return {"enabled": False, "linked": [], "copied": [], "failed": []}
    webui_raw = (str(A1111_MODELS / "loras") if comfy_compat.enabled()
                 else settings.get("webui_lora_dir") or "")
    if not webui_raw:
        return {"enabled": True, "linked": [], "copied": [], "failed": ["没有配置 webui_lora_dir"]}
    webui = Path(webui_raw)
    webui.mkdir(parents=True, exist_ok=True)
    try:
        webui_res = webui.resolve()
    except OSError as exc:
        return {"enabled": True, "linked": [], "copied": [], "failed": [str(exc)]}

    linked: list[str] = []
    copied: list[str] = []
    failed: list[str] = []
    for folder_raw in settings.get("lora_dirs") or []:
        folder = Path(folder_raw)
        for path, _ in _iter_weights(folder):
            try:
                if path.resolve().is_relative_to(webui_res):
                    continue
            except OSError:
                continue
            dst = webui / path.name
            if dst.exists():
                continue
            try:
                os.link(path, dst)          # Hard links: same disk, instant, zero extra space.
                linked.append(path.name)
                continue
            except OSError:
                pass
            try:
                shutil.copy2(path, dst)     # Fallback for cross-drive operation.
                copied.append(path.name)
            except OSError as exc:
                failed.append(f"{path.name}: {exc}")
    if linked or copied:
        invalidate()
    return {"enabled": True, "linked": linked, "copied": copied, "failed": failed}
