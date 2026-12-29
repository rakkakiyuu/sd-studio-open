// Shared desktop and offline Android negative prompt defaults and per-model drafts.
function splitNegativeTerms(text) {
  const terms = [];
  let current = "";
  const stack = [];
  let escaped = false;
  const source = String(text || "");
  for (let index = 0; index < source.length; index++) {
    const char = source[index];
    if (escaped) { current += char; escaped = false; continue; }
    if (char === "\\") { current += char; escaped = true; continue; }
    // Treat angle brackets as containers only for truly complete extra network tags and keep < literal in emoticons so later commas are not swallowed into one giant tag.
    const angleTag = char === "<" && /^<(?:lora|lyco|hypernet|embedding):[^>]*>/i.test(source.slice(index));
    if (char === "(" || char === "[" || angleTag) {
      stack.push({"(": ")", "[": "]", "<": ">"}[char]);
    } else if (char === stack[stack.length - 1]) stack.pop();
    if (char === "," && stack.length === 0) {
      const term = current.trim().replace(/\s+/g, " ");
      if (term) terms.push(term);
      current = "";
    } else {
      current += char;
    }
  }
  const term = current.trim().replace(/\s+/g, " ");
  if (term) terms.push(term);
  return terms;
}

const CURRENT_NEGATIVE_TERMS = [
  "worst quality", "low quality", "lowres",
  "bad anatomy", "bad hands", "extra digits",
  "jpeg artifacts", "watermark", "signature", "text",
];
const LEGACY_NEGATIVE_PRESETS = [
  "worst quality, low quality, lowres, bad anatomy, bad hands, extra arms, extra legs, extra digits, fused fingers, text, speech bubble, sound effects, watermark, signature, censored, multiple views",
  "worst quality, low quality, lowres, bad anatomy, bad hands, extra digits, text focus, speech bubble, watermark, signature, censored, multiple views",
  "bad anatomy, bad hands, extra digits, text focus, speech bubble, watermark, signature, censored, multiple views",
  "(censored:1.4), mosaic censoring, bar censor, worst quality, low quality, text, speech bubble, watermark, signature, bad anatomy, bad hands, mutated hands, extra fingers, fused fingers, multiple views, duplicate",
  "(text focus:1.3), (speech bubble:1.2), sound effects, watermark, signature, artist name, logo, (censored:1.4), mosaic censoring, bar censor, worst quality, low quality, bad anatomy, bad hands, mutated hands, extra digits, multiple views",
  "worst quality, low quality, bad anatomy, text, watermark, censored",
  "worst quality, low quality, bad anatomy, bad hands, mutated hands, extra digits, text focus, speech bubble, sound effects, watermark, signature, artist name, logo, censored, mosaic censoring, bar censor, multiple views",
  "worst quality, low quality, bad anatomy, mutated hands, extra digits, text, speech bubble, watermark, censored, multiple views",
  "worst quality, low quality, bad anatomy, mutated hands, extra digits, text, speech bubble, watermark, signature, censored, multiple views",
];

const MODEL_NEGATIVE_FIELDS = {negative: "prompt", i2iNegative: "i2iPrompt"};
const modelNegativeDrafts = new Map();
let negativeModel = "";
let appliedModelNegative = "";

const TEXT_ARTIFACTS = "watermark, signature, text";
const LEGACY_TEXT_ARTIFACTS = "(text:1.3), (speech bubble:1.35), dialogue, sound effects, thought bubble, comic panel, english text, japanese text, (watermark:1.25), signature, artist name, username, logo, subtitles";
const NEGATIVE_DEFAULTS = {
  sdxl: "worst quality, low quality, lowres, bad anatomy, bad hands, extra digits, jpeg artifacts, watermark, signature, text",
  pony: "worst quality, low quality, blurry, watermark, text",
  anima: "worst quality, low quality, lowres, bad anatomy, blurry, watermark, text",
  moss: "worst quality, bad anatomy, watermark, jpeg artifacts, text",
  sd15: "worst quality, low quality, lowres, bad anatomy, bad hands, blurry, jpeg artifacts, watermark, signature, text",
  generic: "worst quality, low quality, blurry, watermark, text",
};
const STOCK_NEGATIVE_UPGRADES = new Map([
  [LEGACY_TEXT_ARTIFACTS + ", worst quality, low quality, lowres, bad anatomy, bad hands, extra digits, jpeg artifacts", NEGATIVE_DEFAULTS.sdxl],
  [LEGACY_TEXT_ARTIFACTS + ", worst quality, low quality, lowres, bad anatomy, bad hands, extra digits, jpeg artifacts, (sign:1.3), storefront, banner, typography, letters, numbers", NEGATIVE_DEFAULTS.sdxl],
  [LEGACY_TEXT_ARTIFACTS + ", worst quality, low quality, blurry", NEGATIVE_DEFAULTS.pony],
  ["comic, manga, " + LEGACY_TEXT_ARTIFACTS + ", worst quality, low quality, lowres, bad anatomy, blurry", NEGATIVE_DEFAULTS.anima],
  [LEGACY_TEXT_ARTIFACTS + ", worst quality, bad anatomy, jpeg artifacts", NEGATIVE_DEFAULTS.moss],
  [LEGACY_TEXT_ARTIFACTS + ", worst quality, low quality, lowres, bad anatomy, bad hands, blurry, jpeg artifacts", NEGATIVE_DEFAULTS.sd15],
  ["worst quality, low quality, lowres, bad anatomy, blurry, watermark", NEGATIVE_DEFAULTS.anima],
  ["worst quality, bad anatomy, watermark, jpeg artifacts", NEGATIVE_DEFAULTS.moss],
  ["worst quality, low quality, blurry, watermark", NEGATIVE_DEFAULTS.generic],
]);
function upgradeStockNegative(value) {
  return STOCK_NEGATIVE_UPGRADES.get(String(value || "").trim()) ?? value;
}

function ruleNegativeForModel(model) {
  const record = modelRecord(model);
  if (typeof record?.default_negative_prompt === "string") return upgradeStockNegative(record.default_negative_prompt);
  const family = String(record?.family || lineageOf(model) || "").toLowerCase();
  const text = [record?.base_model, model, record?.title].filter(Boolean).join(" ").toLowerCase();
  if (family === "moss_image" || /(?:^|[^a-z])moss(?:[-_ ]?image|quid)/.test(text)) {
    return NEGATIVE_DEFAULTS.moss;
  }
  if (family === "anima" || /(?:^|[^a-z])anima/.test(text)) {
    return NEGATIVE_DEFAULTS.anima;
  }
  if (/pony/.test(text)) {
    return NEGATIVE_DEFAULTS.pony;
  }
  if (family === "sdxl" || /illustrious|noob|sdxl|(?:^|[^a-z])xl(?:$|[^a-z])/.test(text)) {
    return NEGATIVE_DEFAULTS.sdxl;
  }
  if (family === "sd15" || family === "sd2") {
    return NEGATIVE_DEFAULTS.sd15;
  }
  return NEGATIVE_DEFAULTS.generic;
}

function modelNegativeDefault(model) {
  if (!model) return "";
  const map = S.settings.model_negative_prompts;
  if (map && typeof map === "object" && Object.hasOwn(map, model) && typeof map[model] === "string") {
    return upgradeStockNegative(map[model]);
  }
  return ruleNegativeForModel(model);
}

function applyModelNegativeDefaults() {
  const model = $("model")?.value || "";
  const next = modelNegativeDefault(model);
  const changed = model !== negativeModel;
  const priorDraft = modelNegativeDrafts.get(negativeModel) || {};
  const nextDraft = modelNegativeDrafts.get(model) || {};
  for (const [id, key] of Object.entries(MODEL_NEGATIVE_FIELDS)) {
    const box = $(id);
    if (!box) continue;
    if (changed) {
      if (box.value !== appliedModelNegative) priorDraft[id] = box.value;
      else delete priorDraft[id];
      box.value = nextDraft[id] ?? next;
    } else if (box.value === appliedModelNegative) {
      box.value = next;
    }
    renderPromptProvenance(key);
  }
  if (changed) modelNegativeDrafts.set(negativeModel, priorDraft);
  negativeModel = model;
  appliedModelNegative = next;
}

function upgradeLegacyNegativePreset(value) {
  const terms = splitNegativeTerms(value);
  const comparable = term => String(term || "").trim().toLowerCase().replace(/\s+/g, " ");
  for (const preset of [CURRENT_NEGATIVE_TERMS, ...LEGACY_NEGATIVE_PRESETS.map(splitNegativeTerms)]) {
    if (preset.every((term, i) => comparable(term) === comparable(terms[i]))) {
      return [...splitNegativeTerms(modelNegativeDefault($("model")?.value)),
        ...terms.slice(preset.length)].join(", ");
    }
  }
  return value;
}

function refreshNegativeDefaults(settings) {
  if (!settings.model_negative_prompts || typeof settings.model_negative_prompts !== "object") return;
  S.settings.model_negative_prompts = settings.model_negative_prompts;
  applyModelNegativeDefaults();
}
