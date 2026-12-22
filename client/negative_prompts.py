"""Base-model negative prompts, legacy preset migration, and sampling safeguards with no file, config, or backend dependency."""

import re

# Only exact factory presets migrate. Empty and customized negatives remain editable.
TEXT_ARTIFACTS = (
    "(text:1.3), (speech bubble:1.35), dialogue, sound effects, thought bubble, comic panel, "
    "english text, japanese text, (watermark:1.25), signature, artist name, username, logo, subtitles"
)
NEGATIVE_SDXL_ANIME = TEXT_ARTIFACTS + ", worst quality, low quality, lowres, bad anatomy, bad hands, extra digits, jpeg artifacts"
NEGATIVE_PONY = TEXT_ARTIFACTS + ", worst quality, low quality, blurry"
NEGATIVE_ANIMA = "comic, manga, " + TEXT_ARTIFACTS + ", worst quality, low quality, lowres, bad anatomy, blurry"
NEGATIVE_MOSS = TEXT_ARTIFACTS + ", worst quality, bad anatomy, jpeg artifacts"
NEGATIVE_SD15 = TEXT_ARTIFACTS + ", worst quality, low quality, lowres, bad anatomy, bad hands, blurry, jpeg artifacts"
NEGATIVE_GENERIC = TEXT_ARTIFACTS + ", worst quality, low quality, blurry"
STOCK_NEGATIVE_UPGRADES = {
    "worst quality, low quality, lowres, bad anatomy, bad hands, extra digits, jpeg artifacts, watermark, signature, text": NEGATIVE_SDXL_ANIME,
    "worst quality, low quality, blurry, watermark, text": NEGATIVE_PONY,
    "worst quality, low quality, lowres, bad anatomy, blurry, watermark": NEGATIVE_ANIMA,
    "worst quality, bad anatomy, watermark, jpeg artifacts": NEGATIVE_MOSS,
    "worst quality, low quality, lowres, bad anatomy, bad hands, blurry, jpeg artifacts, watermark, signature, text": NEGATIVE_SD15,
    "worst quality, low quality, blurry, watermark": NEGATIVE_GENERIC,
}
NOOBAI_NEGATIVE = NEGATIVE_SDXL_ANIME
LEGACY_AUTO_NEGATIVES = frozenset({
    "worst quality, low quality, lowres, bad anatomy, bad hands, extra arms, "
    "extra legs, extra digits, fused fingers, text, speech bubble, sound effects, "
    "watermark, signature, censored, multiple views",
})


def default_negative_for_model(
    name: str = "", *, family: str = "", base_model: str = "", title: str = ""
) -> str:
    """Auto-select concise default negative prompts by base model family and variant."""
    fam = str(family or "").strip().casefold()
    text = " ".join(str(part or "") for part in (base_model, name, title)).casefold()
    if fam == "moss_image" or re.search(r"(?:^|[^a-z])moss(?:[-_ ]?image|quid)", text):
        return NEGATIVE_MOSS
    if fam == "anima" or re.search(r"(?:^|[^a-z])anima", text):
        return NEGATIVE_ANIMA
    if re.search(r"pony", text):
        return NEGATIVE_PONY
    if fam == "sdxl" or re.search(r"illustrious|noob|sdxl|(?:^|[^a-z])xl(?:$|[^a-z])", text):
        return NEGATIVE_SDXL_ANIME
    if fam in ("sd15", "sd2"):
        return NEGATIVE_SD15
    return NEGATIVE_GENERIC


MODEL_DEFAULTS = {
    "Illustrious-XL-v2.0.safetensors": NEGATIVE_SDXL_ANIME,
    "illustriousXL_v01.safetensors": NEGATIVE_SDXL_ANIME,
    "NoobAI-XL-v1.1.safetensors": NEGATIVE_SDXL_ANIME,
    "WAI-Nsfw-Illustrious-17.safetensors": NEGATIVE_SDXL_ANIME,
    "PornMaster-Anime-IL-V5-VAE.safetensors": NEGATIVE_SDXL_ANIME,
    "ChenkinNoob-XL-V0.5.safetensors": NEGATIVE_SDXL_ANIME,
    "ponyDiffusionV6XL_v6StartWithThisOne.safetensors": NEGATIVE_PONY,
    "anima-base-v1.0.safetensors": NEGATIVE_ANIMA,
    "anima-turbo-v1.1.safetensors": NEGATIVE_ANIMA,
    "moss_image_sft_int8_convrot.safetensors": NEGATIVE_MOSS,
}


def upgrade_negative(value, model=""):
    """Migrate only content exactly matching old presets while preserving user edits."""
    if not isinstance(value, str):
        return value
    key = value.strip()
    if key in LEGACY_AUTO_NEGATIVES:
        return default_negative_for_model(model)
    return STOCK_NEGATIVE_UPGRADES.get(key, value)


_NOOBAI_SIGNS = "(sign:1.3), storefront, banner, typography, letters, numbers"
_TEXT_INTENT = re.compile(
    r"\b(?:text|lettering|speech bubbles?|subtitles?|watermarks?|logos?|signatures?|typography)\b"
    r"|文字|对白框|对话框|字幕|水印|签名", re.I,
)
_EXTRA_NEGATIVES = ("text", "speech bubble", "watermark", "signature", "logo")


def requests_text(prompt):
    clean_prompt = re.sub(r"<lora:[^>]*>", "", str(prompt or ""), flags=re.I)
    clean_prompt = re.sub(
        r"\b(?:no|without)\s+(?:text|watermarks?|logos?|lettering)\b|(?:无|不要|禁止)(?:文字|水印|字幕)",
        "", clean_prompt, flags=re.I,
    )
    return bool(_TEXT_INTENT.search(clean_prompt.replace("_", " ")))


def generation_conditioning(prompt, negative, model, cfg, *, family=""):
    """Return effective negative and CFG, without editing the saved preset."""
    negative = str(negative or "").strip()
    negative = upgrade_negative(negative, model)
    if not requests_text(prompt):
        if not negative:
            negative = MODEL_DEFAULTS.get(model) or default_negative_for_model(
                model, family=family)
        elif TEXT_ARTIFACTS not in negative:
            terms = re.sub(r"[\[\]()]", "", negative.lower().replace("_", " "))
            present = {term.split(":", 1)[0].strip() for term in terms.split(",")}
            missing = [term for term in _EXTRA_NEGATIVES if term not in present]
            negative = ", ".join([negative, *missing])
        # NoobAI can turn storefronts into pseudo-lettering even with text suppressed.
        if "noobai" in str(model).casefold() and _NOOBAI_SIGNS not in negative.casefold():
            negative += ", " + _NOOBAI_SIGNS
    # At 1 the unconditional branch is skipped. Below 1 it has positive weight.
    cfg = float(cfg)
    if negative and 0 <= cfg <= 1.000001:
        cfg = 1.5
    return negative, cfg
