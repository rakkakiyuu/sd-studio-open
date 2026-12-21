"""扫描底模 / LoRA / 放大算法 / 采样器。

A1111 v1.10.1 没有 /sdapi/v1/loras，所以 LoRA 与底模一律扫文件系统；
后端在线时再用 API 补齐采样器、放大器和更准确的标题。
"""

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

# 底模 / LoRA 的「代次」。A1111 套 LoRA 是按键名 + 形状匹配的：代次不同就只套得上一部分
# （文本编码器那半边直接丢掉），而且只在 debug 日志里记一行，出图看着就是「加载了但没效果」。
# 所以界面上必须写清楚每个 LoRA 是哪一代的。
FAMILY_LABELS = {
    "sd15": "SD 1.5 系",
    "sd2": "SD 2.x 系",
    "sdxl": "SDXL 系",
    "anima": "Anima",
    "moss_image": "MOSS-Image",
    "other": "其它架构",
}

# 训练目标：这个 LoRA 训的是哪一半。kohya 的键前缀是实打实的证据 ——
# lora_unet_* 是主生成模型（SDXL 的 UNet、Anima 的 DiT），lora_te1_* /
# lora_te2_* / lora_te_* 是文本编码器（提示词理解那半）。只训主模型的 LoRA，
# 触发词识别不出来也照样出效果；
# 只训 TE 的几乎不动画面、改的是提示词权重，两者的用法完全不一样，得能分开挑。
# "unet" / "both" 是稳定内部键，展示名再按底模家族映射为 UNet 或 DiT。
TRAIN_TARGET_LABELS = {
    "unet": "UNet",
    "te": "TE",
    "both": "UNet+TE",
    "dit": "DiT",
    "dit_both": "DiT+TE",
    "other": "未识别",
}


def train_target_label(target: str, family: str = "") -> str:
    """按底模家族展示 LoRA 的训练组件。"""
    key = str(target or "").casefold()
    if str(family or "").casefold() in SPLIT_MODEL_FAMILIES:
        key = {"unet": "dit", "both": "dit_both"}.get(key, key)
    return TRAIN_TARGET_LABELS.get(key, "未识别")

# cross-attention 的上下文维度才是真正的代次指纹：SD1.5 = 768、SD2.x = 1024、SDXL = 2048。
# 不能用"最大张量维度"来判 —— 词表矩阵有 49408 行，ff.proj 在 SD1.5 和 SDXL 里都是 10240 列，
# 拿最大值当依据会把 SD1.5 认成 SDXL（实测踩过）。
_CROSS_DIM_SDXL = 1536
_CROSS_DIM_SD2 = 900
_CROSS_DIM_SD15 = 512

# Civitai 写的 baseModel（"Illustrious"、"SD 1.5"…）-> 代次代码。顺序有关系，先匹配到的算数：
# Illustrious、Pony V6 XL 和 NoobAI 使用 SDXL 架构。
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
# 资源列表以本地扫描为主，A1111 只是「补充名字」。给它一个很短的超时 ——
# 后端冷启动（56 秒）或者根本没起的时候，不能让整个列表陪着一起等：
# 实测过 A1111 冷启动期间点开手机端，底模和 LoRA 要 89 秒才出来，就是卡在这里。
LIST_TIMEOUT = 2.5
_refresh_lock = threading.Lock()
_refreshing = {"on": False}
_header_cache: dict = {}

# 代次判定的缓存：key 是文件路径，值是 (mtime, family)。底模有 7GB，
# 每次刷新资源都去读一遍头文件没必要，文件没动就直接用上次的结果。
_family_cache: dict[str, tuple[float, str]] = {}

# 自导入底模没有 Civitai/训练元数据时，允许用户在模型页指定 SDXL / Anima。
# 键用文件绝对路径的哈希，避免 ComfyUI 返回带子目录的相对名后失配；
# 文件实际移动或改名后路径变化，需要重新选择一次。
_family_overrides_lock = threading.RLock()
_family_overrides_cache: dict = {"at": None, "data": {}}
_MANUAL_FAMILIES = {"sdxl", *SPLIT_MODEL_FAMILIES}

# 训练目标判定的缓存，和代次同一套做法（一个 LoRA 有几百个 epoch 快照，
# 每次都把几千个键名过一遍没必要）。
_target_cache: dict[str, tuple[float, str]] = {}

# LoRA 名 -> 封面文件（每次 list_loras 刷新）。给 /api/lora/cover 用：
# 那个接口只拿到一个名字，靠这张表定位到磁盘上的文件。
_cover_targets: dict[str, str] = {}

# 手工改过的触发词（data\lora_triggers.json）。按 LoRA 组名存，改动立即生效：
# 缓存按文件 mtime 失效，写的时候顺手更新缓存，省掉一次读盘。
_triggers_lock = threading.Lock()
_triggers_cache: dict = {"at": None, "data": {}}

# LoRA 收藏按「组名 / base」存。文件独立于模型扫描缓存，换 epoch 或重启都不会丢。
_favorites_lock = threading.Lock()
_favorites_cache: dict = {"at": None, "data": set()}

# 后端不在线时的兜底采样器列表（对齐 A1111 1.10 的常用项）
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
    """与 HTTP 写入入口使用相同的归一化规则及文件锁。"""
    return settings_store.load(SETTINGS_PATH, DEFAULT_SETTINGS)


def _dedupe(items) -> list:
    """去重但保留顺序（后端返回的列表会和本地兜底列表重叠）。"""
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
        # 跳过 kohya 的 *-state 目录：里面也有 model.safetensors，
        # 但那是优化器/训练状态，不是能用的 LoRA。
        if any(part.endswith("-state") for part in path.parts):
            continue
        if path.is_file() and path.suffix.lower() in WEIGHT_EXT:
            try:
                stat = path.stat()
            except OSError:
                continue
            yield path, stat


# ---------------------------------------------------------------- LoRA 触发词

def family_from_base(base: str) -> str:
    """把作者声明的适用底模文本归到代次上（下载来的 .civitai.info 里就有）。"""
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
    """只读 safetensors 开头那段 JSON 头，不读权重 —— 7GB 的底模也是毫秒级。"""
    # 一整套 LoRA（含每个 epoch 快照）有几百个文件，重扫时全都要读一遍头。
    # 按「路径 + mtime + 大小」缓存，没动过的文件就不再读盘。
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
    if len(_header_cache) > 3000:       # 简单防膨胀：目录变动很频繁时直接清空重来
        _header_cache.clear()
    _header_cache[key] = header
    return header


def weight_package_layout(path: Path) -> str:
    """按 safetensors 头判断是完整 checkpoint、独立 diffusion 权重还是 LoRA。"""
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
    """返回 ComfyUI 模型根目录内与 Civitai 类型、实际打包格式匹配的子目录。"""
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
    """用 ComfyUI 加载器实际返回值校验本地记录，阻止“列表有、节点看不到”。"""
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
    """LoRA / 底模自带的训练元数据（kohya 写在 __metadata__ 里）。"""
    header = _safetensors_header(path)
    meta = header.get("__metadata__")
    return meta if isinstance(meta, dict) else {}


def guess_family(path: Path) -> str:
    """判这个文件是哪一代的：sd15 / sd2 / sdxl，判不出来返回空串。

    主判据是 cross-attention 的上下文维度（attn2.to_k 的输入维）：SD1.5 = 768、
    SD2.x = 1024、SDXL = 2048。这条对底模、LoRA（lora_down 的输入维）都成立，
    而且和文件叫什么名字、谁标的 baseModel 都无关。
    少数 LoRA 只训了一部分层、没有 attn2，就退回键名特征判断
    （SDXL 才有 te2 / input_blocks / 每层第二个 attention）。

    结果按 mtime 缓存 —— 7GB 的底模没必要每次刷新资源都重读头文件。
    """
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
    """判这个 LoRA 训的是哪一半：unet / te / both，认不出来返回空串。

    只看键名，不猜训练参数 —— 这是文件里**实际带着**哪半边权重，比训练脚本开了
    什么开关准：kohya 写出来是 lora_unet_* / lora_te1_* / lora_te2_* / lora_te_*，
    diffusers / 别家训练器写 unet.* / text_encoder.* / diffusion_model.*。
    两半都有就是 both（默认不开 --network_train_unet_only 训出来的都是这种）。

    结果按 mtime 缓存，和 guess_family 一样。
    """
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
            # TE 的前缀必须在 UNet 之后判：「lora_unet_..._attn2_to_q」里没有
            # te1/te2/text_encoder，反过来「lora_te1_...」也不会被 UNet 那条吃掉。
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
    """保留原始触发词行用于展示和清理；行数、首词均不作为衣装分组依据。"""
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
    """文件名 / 标签的英文词，先把 camelCase 拆开。

    `cocoaHoto_XL-...` 必须能匹配作者写的 `hoto cocoa`；直接 lower() 会变成
    一个 `cocoahoto`，两个字都对不上，角色基础词就会漏掉。
    """
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", str(text or ""))
    return [w.lower() for w in re.findall(r"[A-Za-z0-9]+", spaced) if w]


# ---------------------------------------------------------------- 衣装分组
#
# 2026-10-17（T-20261017-02）：旧实现把「首行第一个词」当基础词，把首行剩下的
# 发色 / 眼色当成一套叫「默认」的衣装。于是基础词只剩角色名，切衣装时发色眼色
# 反而被当成衣装摘掉；cocoa / hakari 更严重，整行角色外貌都被塞进「默认」。
# 现在的边界：
#   * 作者首行确实是角色本体（名字 + 纯外貌）-> 整行都是基础词，不再造默认衣装；
#   * 首行只有名字、第二行才是外貌 -> 前两行合并成基础词；
#   * 首行混衣装 / 后续行没有明确衣装 -> 不满足结构，ungrouped 保原词；
#   * 每行都有同前缀独立触发 token（Lacrimosa）-> 不抽公共基础词，各行互斥。
# 作者 description 里的明确标题优先；其次认 trainedWords 的明确作者分行
# （人物锚点 + 纯外貌首行，其后每行一套衣装）；两者都没有就 ungrouped 保留原词。
# 解析版本写进旁车 schema：旧版推测分组（schema <= 2）一律失效重解析。
# 1.8.17：作者提示词可能写在 `Label: prompt`、`[Label]` 或 HTML 标题里，
# 旧 schema 3 会把这些合法结构误判成 ungrouped（部分样本还会触发已移除的
# _outfit_label），因此让旧旁车失效并按新解析器重算。
# 1.8.18：编号衣装标题常同时带中日英三语，不能再用“60 字 / 8 个词”的通用标题
# 上限拒掉；英文介绍句也不能因为出现 character 就误当基础词。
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
    """标签比对用的规范形：去权重、括号、多余空白，统一小写。"""
    text = re.sub(r":\s*[0-9]*\.?[0-9]+", "", str(tag or ""))
    text = re.sub(r"[()\[\]{}]", " ", text)
    return re.sub(r"\s+", " ", text.lower()).strip()


def _looks_like_clothing(tag: str) -> bool:
    text = str(tag or "")
    if "hair" in text.lower():          # hair bow / hair flower 是发型配件，不是衣服
        return False
    return bool(_CLOTHING_RE.search(text))


def _looks_like_body_accessory(tag: str) -> bool:
    """外貌行里常见的纯发饰；不能因为它命中 clothing 就否定整行基础词。"""
    return bool(re.fullmatch(
        r"(?i)(?:(?:light|dark|red|pink|blue|green|yellow|purple|black|white|orange|"
        r"brown|grey|gray|golden)\s+)?(?:ribbon|bow|hairband|hair clip|hairpin)",
        str(tag or "").strip(),
    ))


def _row_is_body(tags) -> bool:
    """这一行是不是「角色本体 / 外貌」而不是衣装。

    作者常把发饰写成 `black bow` / `star hair ornament`（不含 clothing 词），
    所以只要求「没有明确衣装 + 至少一个外貌特征」，不要求每个词都命中外貌表。
    """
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
    """同一 token 有多行（Lacrimosa 的 cosb 两个原装）时保留独立组并加去重号。"""
    token = str(token or "").strip()
    used[token] = used.get(token, 0) + 1
    return token if used[token] == 1 else f"{token} #{used[token]}"


def _distinct_self_tokens(rows) -> bool:
    """Lacrimosa 式：每行第一个标签都是同一个前缀下的独立触发词。

    `lacrimosa_nte` / `lacrimosa_cosa` / ... 任何一行都能单独触发对应外观，
    抽一个当公共基础词会把 A 套装到 B 套上。
    """
    if len(rows) < 2 or "_" not in rows[0][0]:
        return False
    prefix = rows[0][0].split("_", 1)[0].lower()
    first_low = rows[0][0].lower()
    return all("_" in row[0] and row[0].lower().startswith(prefix + "_")
               and row[0].lower() != first_low for row in rows[1:])


def _distinct_self_structure(rows) -> bool:
    """Lacrimosa 式完整独立行：同前缀不同 token + 每行都有外貌和衣装。

    只有 token 前缀相同还不够 —— 每行必须是作者写全的「人物外貌 + 衣装」，
    才把整行当一套独立外观；否则仍然 ungrouped，避免把普通列表拆成多组。
    """
    if not _distinct_self_tokens(rows):
        return False
    for row in rows:
        if not any(_APPEARANCE_RE.search(t) for t in row):
            return False
        if not any(_looks_like_clothing(t) for t in row):
            return False
    return True


def _shared_base_variants(rows, lora_name: str) -> dict | None:
    """识别重复角色基础行 + 同前缀独立版本 token。

    `hotori_nte` 两条作者行共用角色、发色、眼色等基础词，只在
    行内用 `hotoriA` / `hotoriB` 区分服装。这里只在版本 token 明显
    沿用 LoRA 名前缀时启用，避免把普通同角色提示词硬拆。
    """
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
    """trainedWords 的明确作者分行：人物锚点 + 纯外貌首行，其后每行一套衣装。

    只认两种写法（不要求 description 标题）：

      * 首行 = 角色名 + 外貌（整行都是基础词）；
      * 首行 = 角色名，第二行 = 外貌（前两行合并为基础词）。

    其余每行必须有明确衣装内容；首行混衣装、后续行只有外貌、或只有一行，
    都不算结构，宁可 ungrouped 也不猜衣装边界。
    """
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
            # 作者后面偶尔会补道具 / 动作行。它可以继续留在原始触发词里，
            # 但不能冒充一套衣装；衣装分组只收确实含服装标签的行。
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
    """首行完整角色外貌，后续行用同词根的独立 token 表示衣装。

    Flare 的作者写法：
      freia,long hair,pink hair,...
      flaredress,white cape,...
      freiadress,blue jacket,...
      flarepet,brown micro bra,...

    只有至少两行服装 token 分别与 LoRA 名词根或首行角色 token
    共享足够长的前缀时才启用，避免把普通分行的完整提示词强拆。
    """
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
    """把 Civitai 的 HTML / Markdown description 转成可逐行解析的纯文本。"""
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
    """按标题切块；返回 [{"title": 标题, "lines": [正文行...]}]。"""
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
    """识别作者在正文里常用的三种标签写法。

    返回 (标签, 同一行后面的 prompt)；没有标签返回 None。支持：

      * Markdown / HTML 标题；
      * 单独一行 `[Casual Outfit]`；
      * `Vanilla: long hair, red hair, ...` 与 `Base appearance:` 这类行。
    """
    text = str(line or "").strip()
    if not text:
        return None
    # 作者也会把 outfit1 或 衣装 2 单独写一行，再接图片和提示词。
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
    """把标题、方括号标签和 `Label: prompt` 统一成标签区块。"""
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
    # 中文标题要明确以“本体 / 角色 / 外貌”这类短标签开头。旧实现只要标题中
    # 出现 character 就判基础词，会把 “This is a character LoRA…” 误收进去。
    return bool(len(text) <= 20 and _BASE_TITLE_RE.search(low)
                and re.match(r"^(本体|角色|人物|基础|外貌|素体)", low))


def _description_title_is_outfit(title: str) -> bool:
    """通用作者标签（Vanilla / Kung Fu）只有在 prompt 真含衣装时才算衣装组。"""
    return bool(_AUTHOR_OUTFIT_TITLE_RE.search(str(title or "")))


def _description_standalone_heading(line: str) -> bool:
    """作者常把标题放在独立 <p> 中，而不是 h1–h6。"""
    text = str(line or "").strip()
    if not text or len(text) > 80 or "," in text or ":" in text or "：" in text:
        return False
    return _description_title_is_base(text) or _description_title_is_outfit(text)


def _description_generic_title_allowed(title: str) -> bool:
    """短标题可以作为衣装名；教程 / 权重 / 示例标题不能。"""
    text = str(title or "").strip()
    if not text or _GENERIC_TITLE_STOP_RE.search(text):
        return False
    # 作者常用 `01 中文 | English | 日本語 | TOKEN`。多语言标题很容易超过
    # 8 个空格分词，但编号前缀已经是明确结构；调用方仍会要求 prompt 含衣装。
    if _NUMBERED_OUTFIT_TITLE_RE.match(text):
        return True
    return bool(
        len(text) <= 60
        and len(text.split()) <= 8
    )


def _prompt_candidates(lines, min_tags: int = 2, require_hint: bool = True) -> list[str]:
    """从一段正文里挑出「像训练标签」的行。"""
    out: list[str] = []
    for raw in lines:
        text = str(raw or "").strip()
        if not text:
            continue
        match = _PROMPT_PREFIX_RE.match(text)
        if match:
            text = match.group(1).strip()
        # 行内代码嵌在操作说明里时，整行是注释；完整代码标签行仍可作为提示词。
        if "`" in text and not re.fullmatch(r"(?:[-*+]\s+)?`[^`]+`", text):
            continue
        text = re.sub(r"^(?:[-*+]\s+)", "", text).strip("`\"' ").strip()
        tags = [part.strip() for part in text.split(",") if part.strip()]
        if len(tags) < min_tags:
            continue
        # 作者说明里的长句也有逗号：只收「标签味」足够的，后面还要和
        # trainedWords 原始行做重合度校验，重合不上就当没看见。
        if require_hint and len(tags) < 4 and not any(
                _looks_like_clothing(t) or _APPEARANCE_RE.search(t) for t in tags):
            continue
        out.append(text)
    return out


def _numbered_prompt_blocks(texts, ids=None) -> list[dict]:
    """把作者 prompt 原文按出现顺序编号；不判断基础/衣装语义。"""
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
    """从作者 HTML 中提取 prompt 块；有 API 参照词时只用明显相关的块。"""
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
    """Trigger Words 的 trainedWords 非空时是唯一分块源；正文只兜底。"""
    texts = [str(item).strip() for item in (entries or []) if str(item).strip()]
    if texts:
        return _numbered_prompt_blocks(texts)
    combined = "\n".join(part for part in (description, model_description) if part)
    described = _description_prompt_blocks(combined, texts)
    if described:
        return _numbered_prompt_blocks(described)
    return []


def _match_prompt_to_row(prompt: str, rows) -> tuple[int | None, float]:
    """把作者 description 里的 prompt 对回 trainedWords 的某一行。"""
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
    # 必须明显命中一行；两行分数接近时宁可不用，避免把 A 套标题贴到 B 套。
    if best is not None and best_score >= 0.6 and (best_score - second >= 0.15
                                                   or best_score >= 0.9):
        return best, best_score
    return None, best_score


def _description_overrides(rows, description: str) -> dict | None:
    """解析作者 description：基础词区块 + 衣装标题 / prompt 区块。

    返回 {"base_rows": set[int], "outfits": {row_index: title}}；解析不到返回 None。
    """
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
    """判断首行第一个词是不是「角色本体词」。

    只认有证据的写法，避免把 `school uniform` 这种普通衣装当成基础词：

    * 角色名和 LoRA 文件名对得上（Izumi Hiyori / Izumi_Hiyori_2a_nai）；
    * 或作者用 `fubuki_base` 这类带下划线的显式本体词；
    * 或首行是 `Izumi Hiyori` 这种多个首字母大写的专名。

    识别不出就返回 False：宁可把首行也当成一套衣装，也不凭空丢词。
    """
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
        # `Izumi Hiyori` / `Tokiwa Kano`：作者用专名当角色锚点
        return True
    return False


def _row_groups(rows) -> list[dict]:
    """原始行分组：只用于展示 / 清理，不代表已获得衣装边界。"""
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
    """识别重复的角色基础词与同名衣装前缀，保留作者每一条衣装变体。"""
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
    """把原始触发词行拆成「固定基础词 + 互斥衣装」。

    解析优先级（证据从强到弱）：

      1. 作者 description 里的明确标题 / prompt 区块（能对上 trainedWords 行）；
      2. trainedWords 的明确作者分行：
           人物锚点 + 纯外貌首行（或名字单独一行 + 外貌行），
           其后每行都有明确衣装内容；
      3. 每行自带同前缀独立 token、且整行是「完整外貌 + 衣装」（Lacrimosa）；
      4. 以上都不成立 -> ungrouped，保留原始触发词，不猜衣装边界 / 名称.

    没有作者标题时只用中性组名「衣装N」或原始 token（重复 token 加 #2），
    绝不按标签猜中文衣装名，也不把单个扁平标签列表拆成多组。
    """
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

    # ---- 1. 作者 description 明确标题（最高优先级）----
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

    # ---- 2a. 每行自带同前缀独立 token 的完整外观（Lacrimosa）----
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

    # ---- 2b. 重复角色基础行 + 行内独立服装 token（hotori）----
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

    # ---- 3. trainedWords 明确作者分行（hiyori / kano）----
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

    # ---- 4. 没有作者结构：不分组，保留原词 ----
    return {"base": [], "outfits": [], "groups": _row_groups(rows),
            "status": "ungrouped", "label_source": "", "base_source": "",
            "warnings": ["未找到作者明确分行结构，保留原始触发词"],
            "description_used": bool(parsed), **common}


def _author_description_model(rows, description, lora_name):
    """按作者提供的角色基础与衣装 prompt 建立第0套和互斥衣装组。

    覆盖 HTML 标题、方括号标签、`Label: prompt` 和代码块。prompt 与
    trainedWords 对不上时也保留作者正文里的完整词；只收明确带服装内容的组，
    不把道具、动作或普通说明硬塞进衣装。
    """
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
        # 有些作者用明确的替换指令给出变体，而没有重复贴整套标签。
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
    # 同一标签区块可能重复写同一份 prompt；保持顺序但去掉完全重复项。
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
        # 自包含衣装 prompt 大多重复角色外貌。取出现于多数版本的纯外貌标签，
        # 这样狼耳 / 猫耳这类单版本差异不会被误写进固定基础词。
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
    """作者明确标题优先；其次 trainedWords 明确分行；都没有则 ungrouped。"""
    entries = [str(w).strip() for w in (entries or []) if str(w).strip()]
    rows = [[t.strip() for t in entry.split(",") if t.strip()] for entry in entries]
    rows = [row for row in rows if row]
    meta = meta or {}
    model_description = str(meta.get("modelDescription") or "")
    # 版本说明优先。作者也可能把衣装写在模型正文，版本说明只写更新日志。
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
    """分组 -> 去重后的单标签列表。界面摘旧触发词、检索都按这份比对。"""
    flat: list[str] = []
    for group in groups or []:
        for tag in group.get("tags") or []:
            if tag not in flat:
                flat.append(tag)
    return flat


def group_sidecar_path(path: Path) -> Path:
    """下载时保存规范分组的旁车：`<权重>.lora_groups.json`。"""
    return path.with_suffix(path.suffix + GROUP_SIDECAR_SUFFIX)


def build_group_sidecar(entries, description: str, lora_name: str,
                        meta: dict | None = None) -> dict:
    """把「原始 trainedWords + 作者 description」固化成可消费的分组旁车。

    这是持久化源：下载 worker 只在这里写一次，之后 resources 直接读；
    界面上的触发词预览（曾截断到 8 个）永远不参与持久化。
    """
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
    """下载完成后保存规范分组旁车（T-20261017-02 的自动分流入口）。"""
    meta = meta or {}
    payload = build_group_sidecar(meta.get("trainedWords") or [],
                                  meta.get("description") or "",
                                  path.stem, meta)
    # 记住旁车属于哪个权重文件：换名/复制到别的模型旁边时，load_group_sidecar
    # 会拒绝加载，避免不同版本的触发词互串。
    payload["file"] = path.name
    save_group_sidecar(path, payload)
    return payload


def reparse_download_groups(path: Path) -> None:
    """从原始作者元数据重跑分组，不沿用之前生成的衣装结果。"""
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
    """读旁车；缺失 / 版本不符 / 结构不对都返回 None，由旧逻辑兜底。"""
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
    """从训练元数据里挑触发词。

    只认「标签里含 LoRA 文件名中的词」这一条：tenma_style_v1 -> tenma_style。
    试过再加一条「数据子集里都出现」的判据，但那样会把 1girl / rating:safe /
    official alternate hairstyle 这类全数据集通用的标签也算进来，反而污染提示词。
    识别不出来就返回空，由用户自己补 —— 宁可不注入。

    triggers 是去重后的单标签总表（检索、清理提示词用）；groups 是作者原始分组，
    base_triggers / outfits 是拆分后的「角色基础词 + 互斥衣装」——
    界面只把基础词和当前选中的那一套装进提示词，切换时先摘掉旧组。

    另外把最高频的标签放进 top_tags，界面可以拿来做提示；Civitai 下载的还会带上
    作者声明的底模（base_model），界面用它和当前底模对代次。

    2026-10-17 起优先读下载 worker 保存的 `<文件>.lora_groups.json`：那份是
    「完整 trainedWords + 作者 description」的持久化分组结果，不再受界面预览词
    截断影响；没有旁车时才现解析 .civitai.info / 训练标注。
    """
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

    # 优先用 Civitai 的元数据（下载时一并存下来的 <文件>.civitai.info）。
    # 那边写的是作者声明的触发词，比从训练标注里猜准得多；
    # 自家训练的 LoRA 没这个文件，就回落到 ss_tag_frequency。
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

    # 只取文件名里的第一个词（tenma / sironora / shalltear），并且要求整词匹配：
    # 用全部词去子串匹配会误伤 —— hairstyle 里含 style、upper body 里含 body。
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
    """按 Civitai 类别返回指定底模的工作流能力；找不到时按不支持处理。"""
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
    """列出普通 checkpoint 与独立扩散模型。"""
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
        # API 返回的是 ComfyUI 实际可加载的相对名。后端离线时保留本地扫描结果。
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
    """永久删除权重；删除失败时不更新模型索引。"""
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
    """为无法识别的自导入底模保存用户指定的 SDXL / Anima 类型。"""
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
    """读取权重旁车信息；没有下载来源元数据时返回空对象。"""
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
    """按底模名定位本地封面，兼容提示词旁车和模型旁边的 preview 文件。"""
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
    """LoRA 名 -> 封面文件名（不含扩展名）。名字里可能有 / \\ : 这类字符，统一换成下划线。"""
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", (name or "").strip())
    safe = re.sub(r"\s+", " ", safe).strip(" .")
    return safe[:120]


def cover_path(name: str, model_path: Path | None = None) -> tuple[Path | None, str]:
    """LoRA 封面：返回 (文件, 来源)，来源是 user / preview / 空串。

    只认两种来源，而且都不会自己变：
      1. `user` —— 你在界面里挑的图，存成 `data\\covers\\<LoRA 名>.jpg`，随时能换、能清；
      2. `preview` —— 放在模型旁边的 `<模型名>.preview.png`（A1111 的老约定，静态文件）。

    以前这里是「拿最近一张用过它的图当封面」，于是每出一张新图封面就跟着变，
    现在已经去掉：**不指定就一直空着**，卡片上只显示首字母占位。
    """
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
    """封面长边缩到512存JPEG，同时独立保留输入原图供放大查看。

    存副本而不是记「图库 id」——这样以后把那张原图删了，封面也不会变成破图。
    """
    from PIL import Image

    return save_cover_bytes(name, source_image.read_bytes())


def save_cover_bytes(name: str, data: bytes) -> Path:
    """同上，但源数据是内存里的字节（下载来的预览图走这条）。"""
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
    # 同一个 LoRA 只留一张：旧的其他格式（png/webp）删掉，免得 cover_path 取到老文件
    for ext in (".png", ".webp"):
        (COVERS_DIR / (safe + ext)).unlink(missing_ok=True)
    return target


def clear_cover(name: str) -> int:
    """删掉手工设的封面，返回删了几个文件（旁边的 .preview.png 不动）。"""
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
    # 模型旁的 preview 是来源文件；旧的 user 封面已经缩到512，不能冒充原图。
    if target is not None and target.parent != COVERS_DIR:
        return target
    return None


def cover_file(name: str) -> Path | None:
    """按 LoRA 名找封面文件（先查 list_loras 建的表，再兜底查 data\\covers）。"""
    hit = _cover_targets.get(name)
    if hit:
        path = Path(hit)
        if path.exists():
            return path
    path, _ = cover_path(name)
    return path


def _split_override_words(value) -> list[str]:
    """触发词 / 提示词文本 -> 去重标签，保留作者原词和顺序。"""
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
    """原始触发词按行保留（不分组模式）：不把一行里的逗号拆成多行。"""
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
    """校验单个分块；名称只用于展示，是否允许重名由调用方决定。"""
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
    """校验并规范化手工分组；任何一项不合法都抛 ValueError（调用方不得写盘）。

    base    : 公共基础词（字符串 / 字符串数组，可为空）
    groups  : [{"name": 组名, "prompt": 该组提示词}]，组名和提示词都不能为空，
              组名不能重复，类型不对直接拒绝。
    """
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
    """逐组编辑保留原始 ID；展示名可重复，同一性由稳定 ID 保证。"""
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
    """读旧文件：兼容旧的裸数组 / {"triggers": [...]}，也接受新的手工分组对象。"""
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
    """兼容列表和 {items: [...]} 两种格式，LoRA 名称不做 strip，保留尾空格。"""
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
    """写入收藏状态；名称按扫描时的精确组名保存，不做大小写或空格归一。"""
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
    """原样读盘：写别的模型时保留所有既有条目（包括未识别字段）。"""
    try:
        raw = json.loads(LORA_TRIGGERS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def load_trigger_overrides() -> dict[str, dict]:
    """读提示词覆盖，兼容 raw、manual 与保留衣装ID的 structured。"""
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
    """写入 / 删除某个 LoRA 的覆盖；payload=None 表示恢复自动识别。

    先完整校验再落盘：校验失败抛 ValueError，旧文件一个字节都不动。
    写盘只替换目标条目，其它模型的手工组对象原样保留。
    """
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
                # 手工分组保留具体校验错误（空名 / 空组 / 重名 / 类型）。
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
    """把 epoch 快照的文件名拆成 (基础名, 轮次, 是否最终版)。

    tenma_style_v1_ep8_final -> ("tenma_style_v1", 8, True)
    tenma_style_v1_ep6       -> ("tenma_style_v1", 6, False)
    tenma_style_v1-000007    -> ("tenma_style_v1", 7, False)    kohya 的存档命名
    tenma_style_v1           -> ("tenma_style_v1", 0, True)     无后缀 = 最终版
    sironora_style_noob_v1   -> 同上（_v1 不会被当成轮次，因为 v 不是数字）
    """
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
    """基础第0套不含衣装；作者公共衣装词只随第1套以后的衣装写入。"""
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
    """扫 LoRA 库，按「基础名」把 epoch 快照归成一组。

    A1111 只认 webui_lora_dir 里的文件，其它目录（训练产出）标成未导入。
    """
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

    # base -> {文件名: 条目}。同一个 LoRA 可能同时躺在训练产出目录和 A1111 目录里，
    # 按文件名去重，优先保留 A1111 目录里那份（那份才是能直接加载的）。
    groups: dict[str, dict[str, dict]] = {}
    seen_paths: set[str] = set()
    for folder in folders:
        for path, stat in _iter_weights(folder):
            key = str(path.resolve()).lower()
            if key in seen_paths:
                continue
            seen_paths.add(key)
            name = path.stem                            # <lora: 名 :权重> 用的就是它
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
                continue                                     # 已经有 A1111 里那份了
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
                "triggers_source": tags.get("source", ""),   # civitai / trained / 空
                "group_status": tags.get("group_status", ""),  # author_structure / author_parsed / self_contained / ungrouped
                "group_source": tags.get("group_source", ""),  # author_rows / author_description / author_token / sidecar
                "group_warnings": tags.get("group_warnings") or [],
                "version_id": tags.get("version_id", ""),
                "source_url": tags.get("source_url", ""),
                "description_present": bool(tags.get("description_present")),
                "top_tags": tags["top_tags"],
                "base_model": tags.get("base_model", ""),   # 作者声明的适用底模（Civitai）
                "family": family,                           # 自己嗅探的代次
                "declared_family": tags.get("declared_family", ""),
                "train_target": target,                     # unet / te / both / 空
            }

    out = []
    _cover_targets.clear()
    overrides = load_trigger_overrides()          # 手工改过的触发词（按组名）
    for base, slot in groups.items():
        variants = list(slot.values())
        # 无后缀的那份（kohya 训练结束存的 final）拿不到轮次号，按最大轮次 +1 排
        max_epoch = max((v["epoch"] for v in variants), default=0)
        for v in variants:
            if v["epoch"] == 0 and v["final"]:
                v["epoch"] = max_epoch + 1
        # 选主用哪一份：先要能直接被 A1111 加载的，再优先 final，再比轮次
        ordered = sorted(variants, key=lambda v: (v["in_webui"], v["final"], v["epoch"], v["mtime"]),
                         reverse=True)
        primary = ordered[0]
        # 封面按「组名（base）」记：换 epoch 快照时封面跟着这一组走，不会忽然变空
        primary_path = Path(primary["path"])
        cover, cover_source = cover_path(base, primary_path)
        if cover:
            _cover_targets[base] = str(cover)
        # 封面文件的版本号：浏览器对同一个 URL 会一直用缓存里那张解码好的图，
        # 换了封面不带上这个参数就还是显示旧图（实测踩过）。
        try:
            cover_ver = int(cover.stat().st_mtime_ns) if cover else 0
        except OSError:
            cover_ver = 0
        override = overrides.get(base)
        # 改过就用你保存的那份：raw = 原始触发词整份写入（不分组），
        # manual = 公共基础词 + 手工命名组。两者都完全独立于自动识别结果。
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
            "cover": bool(cover),                     # 没设封面就是 False，卡片只显示首字母
            "cover_source": cover_source,             # user = 你挑的，preview = 模型旁边的静态图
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
    # 整库按组名字母序排（能直接被 A1111 加载的那批仍排前面），方便按首字母查。
    # 轮次顺序只放在每条记录的 variants 列表里（那里已按轮次排好），不拿来混排整库。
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

# 检测模型可能躺在这几个地方（ADetailer 各版本 / 各种装法不一样）
ADETAILER_DIRS = ("models/adetailer", "models/ultralytics/bbox", "models/ultralytics/segm")
ADETAILER_EXT = "sd-webui-adetailer"


def adetailer_info() -> dict:
    """细节修复（ADetailer）在这台机器上能不能用、有哪些检测模型。

    三种情况必须分开，不能一概而论：

      * 扩展没装            → 功能整个不可用，界面上要禁掉
      * 装了但一个模型都没有 → **能用**：第一次使用时 ADetailer 自己联网下载
                              （本机就是这样，`models\\adetailer` 是空的）
      * 有模型              → 默认模型不在清单里就换成清单里的第一个
    """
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
    """把设置里的「默认值」对着本机实际有的东西核一遍。

    自用那台机器上这些默认值都真实存在，所以以前没有这一层。分发给别人之后，
    `default_model` / `default_upscaler` / ADetailer 的模型名都是**本机资产**，
    别人机器上大概率没有 —— 这里统一换成能用的那一个，并把「换过什么」记下来，
    界面上照实说，免得用户以为客户端坏了。

    返回的 `missing` 是给人看的中文说明；`substituted` 是机器可读的替换记录。
    """
    settings = settings or {}
    snap = snap if snap is not None else snapshot()
    out: dict = {"missing": [], "substituted": []}

    def resolve(field: str, label: str, wanted, options: list) -> str:
        wanted = str(wanted or "").strip()
        options = [str(item) for item in (options or []) if str(item or "").strip()]
        # 大小写不敏感地找：A1111 的 /sdapi/v1/schedulers 返回的是小写（automatic），
        # 而设置里存的是界面写法（Automatic）。按严格相等比对会把它们当成两回事，
        # 界面上就弹一句「默认调度器「Automatic」本机没有，已改用「automatic」」——
        # 2026-09-28 踩过。匹配上了就用**接口返回的那个写法**，别再自作聪明替换。
        by_lower = {item.lower(): item for item in options}
        if wanted and wanted.lower() in by_lower:
            return by_lower[wanted.lower()]
        if not options:
            # 一个可选的都没有：保留原值，让后端自己去报错，别在这里编一个不存在的名字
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
        # 后端未启动时没有资源清单。内置缩放和可选权重应分别判断。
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
            # 一个模型都没有时保留原名：ADetailer 会自己下载它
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
    """提交前核对显式资源；只阻断确定不存在或已知架构冲突的选择。"""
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
    # 离线快照含兜底采样器清单，不能据此否定后端可能提供的扩展算法。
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
    """按明确选择或唯一匹配挑模型，避免把列表第一项误配给所有控制类型。"""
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
    """给前端的资源清单，带 30 秒缓存（模型文件夹变动不频繁）。

    缓存过期时**先把旧的给前端**，再在后台重新扫 —— 手机端点一下就能看到列表，
    不用干等（后端冷启动那阵子尤其明显）。
    """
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
    # 同时到达的刷新共享一次扫描，失效时 at=0，不能误用旧列表。
    with _cache_lock:
        previous = _cache["data"]
    with _scan_lock:
        with _cache_lock:
            if _cache["at"] and _cache["data"] is not previous:
                return _cache["data"]
        return _scan_and_publish()


def _scan_and_publish() -> dict:
    # 删除可能与后台扫描并行；失效前开始的扫描不能重新发布旧列表。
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
    # 统一探活，离线时仅使用本地文件。后端没起的时候，三个列表接口各要 1.9 秒才发现连不上，
    # 白白多等 4 秒；探一次就知道该不该问它。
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
    """后台重扫一次。已经有线程在跑就直接返回，别堆一堆。"""
    with _refresh_lock:
        if _refreshing["on"]:
            return
        _refreshing["on"] = True

    def work() -> None:
        try:
            _build_snapshot()
        except Exception:                     # noqa: BLE001 - 后台刷新失败不该影响任何请求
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


# ---------------------------------------------------------------- LoRA 自动同步

def sync_loras_to_webui() -> dict:
    """把 lora_dirs 里、但不在 A1111 目录里的 LoRA 自动链接过去。

    A1111 的 lora_dir 是单值参数，读不到训练产出目录，所以必须有一份「在它眼里」
    的文件。同盘优先用硬链接（os.link）：秒级、不占额外磁盘、原文件不动；
    跨盘或文件系统不支持时退回复制。
    """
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
                os.link(path, dst)          # 硬链接：同盘、瞬时、零额外空间
                linked.append(path.name)
                continue
            except OSError:
                pass
            try:
                shutil.copy2(path, dst)     # 跨盘时的退路
                copied.append(path.name)
            except OSError as exc:
                failed.append(f"{path.name}: {exc}")
    if linked or copied:
        invalidate()
    return {"enabled": True, "linked": linked, "copied": copied, "failed": failed}
