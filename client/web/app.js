/* SD generation dashboard frontend with no framework and no build step. */

if (["127.0.0.1", "localhost"].includes(location.hostname) && location.port) {
  document.title = `SD Studio · ${location.port}`;
}

const $ = (id) => document.getElementById(id);

const S = {
  resources: null,
  settings: {},
  jobs: [],
  queue: { paused: false, reason: "" },
  results: [],
  historyMode: "txt2img",   // The current create or tool page accepts only this mode result.
  historyJobs: new Map(),
  historyResults: new Map(),
  gallery: { items: [], total: 0, offset: 0, limit: 60 },
  detail: null,
  loras: [],
  lorasScanned: false,     // LoRA list is empty before the first scan; category buttons appear with zero counts.
  qualityTags: [],         // User-created quality tags sync on both ends through /api/settings.
  favOnly: false,
  pollProgress: null,
  progressJobId: null,
  seenDone: new Set(),
  visibleFailures: new Set(),
  jobsRevision: 0,
  seenImages: new Set(),
  index: new Map(),        // id maps to gallery entries, which the result area uses to get dimensions.
  library: null,           // Prompt lexicon (lazy-loaded).
  custom: [],              // Custom prompts.
  customEditId: "",        // ID of the custom entry currently being edited.
  libPage: 0,              // Lexicon page: character, clothing, scenario, and misc.
  // Each page remembers its selected category, where empty string means all across pages, __page means all for this page, __custom means custom, and any other value is a specific category name.
  libSel: ["", "", "", ""],
  mods: null,              // Three modifier groups for color, pattern, and material, loaded from prompt_modifiers.json.
  modIndex: null,          // Map English modifiers to jp and group.
  modPick: [],             // Currently selected modifiers in click order.
  modBase: "",             // Selected only by the combine button next to the entry, not by normal word selection.
  modTarget: "",           // Prompt box bound to the current combination.
  modsOpen: false,         // Whether the modifier panel is expanded, defaulting to collapsed on each refresh.
  comboTags: new Map(),    // Assembles a tag like white hoodie into mods and base so selected entries can display their meaning.
  // Source record for custom multi-tag combinations; prompts are still sorted item by item, and this only handles grouped display and removal in the selected-entries area without changing final prompt tag order.
  customGroups: { prompt: [], i2iPrompt: [], rpPrompt: [] },
  libQuery: "",
  libIndex: null,          // Index mapping English terms to jp and cat, built on first use.
  libDuplicateStats: null, // Japanese duplicate-name disambiguation stats that affect display only, not the English prompt.
  attention: { prompt: null, i2iPrompt: null, rpPrompt: null },
  attentionSeq: { prompt: 0, i2iPrompt: 0, rpPrompt: 0 },
  attentionTimer: { prompt: null, i2iPrompt: null, rpPrompt: null },
  picked: new Set(),       // Gallery multi-select.
  detailSeq: null,         // Order used for left and right paging in the modal.
  group: null,
  onlineItems: [],         // Online search results.
  onlineQuery: "",         // Last searched term, used to redraw when checkbox state changes.
  onlineCursor: "",        // Civitai pagination cursor for auto-loading when scrolling to the bottom.
  onlineSource: "civitai.com",
  onlineToken: 0,          // Accept only requests from the current online mode so stale responses cannot overwrite the local list.
  onlineFilters: null,
  onlineRequest: null,
  onlineLoadingMore: false,
  onlineAutoFillFrame: 0,
  onlineAutoPaused: false,
  downloads: [],           // Online download tasks.
  coverTarget: null,       // Index of the LoRA currently being assigned a cover.
  delTarget: null,         // LoRA group name being deleted.
  trigTarget: null,        // Index of the LoRA whose trigger tags are being edited.
  trigTargetKey: null,     // After resource refresh during the dialog, locate the target LoRA again by stable group name.
  trigExpanded: new Set(),  // LoRAs whose triggers are expanded on cards, remembered by group name across redraws.
  loraClass: "",           // Training category filter in the LoRA library, where empty string means all and otherwise unet, te, both, or none.
  loraExpandAll: false,    // Whether the phone expands the entire LoRA list on the generation page, which lists only active ones by default.
  dlTimer: null,
  bootId: null,            // Backend process ID: when the backend restarts, the page refreshes itself.
  restart: null,           // Backend A1111 restart progress from the restart field of /api/status.
  restartRunning: false,   // Whether it was restarting at the last poll, used to notify once when it finishes.
  controlnets: [],                // Reference image and ControlNet slots, up to three, allowing depth and pose simultaneously.
  cnPickTarget: null,             // Which slot is choosing an image for Import reference image, since there is only one input type=file on the page.
  posePickTarget: null,           // Target slot for Use saved pose.
  libraryTarget: "prompt",        // Which input the lexicon writes to: generation page prompt or img2img i2iPrompt.
  // Track system-inserted LoRA trigger tags per prompt box so only recorded tags are removed and user-written tags are not mass-deleted.
  autoTriggers: { prompt: [], i2iPrompt: [], rpPrompt: [] },
  loraApplyToken: 0,
  modelLineage: "",
  modelName: "",
  modelPresetDirty: false,
  modelPresetTimer: null,
};

const COMMON_SIZE_PRESETS = [[832, 1216], [896, 1152], [1024, 1024], [1152, 896], [1216, 832]];
const SIZE_PRESETS = {
  anima: COMMON_SIZE_PRESETS,
  moss_image: COMMON_SIZE_PRESETS,
  sdxl: COMMON_SIZE_PRESETS,
  sd15: [[512, 768], [512, 512], [768, 512]],
};

const MODEL_VARIANT_LABELS = {
  sdxl: "SDXL",
  "anima-turbo": "Anima Turbo",
  "anima-2.9b": "Anima 2.9B",
  "anima-2b": "Anima 2B",
  anima: "Anima",
  moss_image: "MOSS-Image",
  sd15: "SD 1.5",
  other: "其它架构",
};

// The new backend sends generation_preset directly, but keep the same-value fallback for older backends.
const LOCAL_MODEL_RULE_PRESETS = {
  sdxl: {steps: 28, cfg: 5, sampler: "Euler a", scheduler: "Automatic"},
  "anima-turbo": {steps: 12, cfg: 1.5, sampler: "Euler a", scheduler: "Simple"},
  "anima-2.9b": {steps: 30, cfg: 4.5, sampler: "Euler a", scheduler: "SGM Uniform"},
  "anima-2b": {steps: 30, cfg: 4, sampler: "Euler a", scheduler: "Simple"},
  anima: {steps: 30, cfg: 4, sampler: "Euler a", scheduler: "Simple"},
  moss_image: {steps: 50, cfg: 3, sampler: "Euler", scheduler: "SGM Uniform"},
  sd15: {steps: 28, cfg: 7, sampler: "DPM++ 2M", scheduler: "Automatic"},
  other: {steps: 28, cfg: 5.5, sampler: "Euler a", scheduler: "Automatic"},
};

/* Tools. */

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  let data = {};
  try { data = await res.json(); } catch { /* Empty response. */ }
  if (!res.ok) {
    const err = new Error(data.error || `请求失败 ${res.status}`);
    if (data.error_code) err.code = data.error_code;
    if (data.error_params) err.params = data.error_params;
    throw err;
  }
  return data;
}

function onlineCatalogAvailable() {
  return navigator.onLine !== false && window.SDLocal?.connected !== false;
}

// First page and appended pages share deduplication; keep the original card object and the version picked by the user.
function mergeCatalogItems(previous, incoming) {
  const key = item => JSON.stringify([item.source_host || item.source || "", String(item.id)]);
  const seen = new Set(previous.map(key));
  const items = previous.slice();
  for (const item of incoming) {
    const id = key(item);
    if (seen.has(id)) continue;
    seen.add(id);
    items.push(item);
  }
  return items;
}

function nextCatalogCursor(seen, current, next) {
  if (current) seen.add(String(current));
  const value = String(next ?? "");
  return seen.has(value) ? "" : value;
}

async function fetchOnlineCatalog(filters, signal) {
  try {
    if (!onlineCatalogAvailable()) throw new Error("在线目录未连接");
    const response = await api(`/api/online/models?${new URLSearchParams(filters)}`, {signal});
    if (!response.ok && response.retry_after) {
      throw Object.assign(new Error(uiText("请求过于频繁，请在 {seconds} 秒后重试", {seconds: response.retry_after})), {retryAfter: response.retry_after});
    }
    if (!response.ok || !Array.isArray(response.items)) throw new Error(response.error);
    return response;
  } catch (error) {
    if (error.name === "AbortError") throw error;
    if (error.retryAfter) throw error;
    const message = error.message || "";
    if (!filters.query && message.includes("搜索词不能空")) {
      throw new Error("请更新电脑版以加载推荐");
    }
    if (/电脑未连接|电脑暂未连接|配对授权/.test(message)) throw new Error("请检查与电脑的连接");
    if (message.includes("目录") || /(?:HTTP|超时|fetch)/i.test(message)) {
      console.warn("Online catalog:", message);
      throw new Error("无法连接在线目录，请重试");
    }
    const translated = uiText(message);
    throw new Error(message && (translated !== message || document.documentElement.lang === "zh-CN")
      ? message : "无法加载在线目录，请重试");
  }
}

function uiText(message, fields = {}) {
  const label = window.SDLanguage?.t(message) ?? message;
  return typeof label === "string"
    ? label.replace(/\{(\w+)\}/g, (token, key) => Object.hasOwn(fields, key) ? String(fields[key]) : token)
    : label;
}

function uiError(message, code, params) {
  return window.SDLanguage?.error?.(message, code, params) || String(message?.error || message?.reason || message?.message || message || "未知错误");
}

const QUALITY_TAG_LIMIT = 10;
const QUALITY_TAG_CONTENT_LIMIT = 20000;

function normalizeQualityTags(value) {
  const out = [];
  const seen = new Set();
  for (const item of Array.isArray(value) ? value : []) {
    const object = item && typeof item === "object" ? item : null;
    const tags = String(
      object
        ? (object.tags ?? object.tag ?? object.prompt ?? object.value ?? "")
        : (item ?? ""),
    ).trim().slice(0, QUALITY_TAG_CONTENT_LIMIT);
    const name = String(
      object ? (object.name ?? object.label ?? "") : (item ?? ""),
    ).trim().replace(/\s+/g, " ").slice(0, 120) || tags.slice(0, 40);
    const key = name.toLocaleLowerCase();
    if (!name || !tags || seen.has(key)) continue;
    seen.add(key);
    out.push({name, tags});
    if (out.length >= QUALITY_TAG_LIMIT) break;
  }
  return out;
}

function renderQualityTagOptions(preferred = null) {
  const before = preferred !== null ? preferred : $("directFinish")?.value;
  const beforeTags = qualityTagPrompt(before);
  S.qualityTags = normalizeQualityTags(S.settings?.quality_tags);
  const select = $("directFinish");
  if (!select) return;
  select.innerHTML = [
    `<option value="off">${escapeHtml(uiText("不加"))}</option>`,
    ...S.qualityTags.map((entry) =>
      `<option value="${escapeHtml(entry.name)}" data-tags="${escapeHtml(entry.tags)}">${escapeHtml(entry.name)}</option>`),
  ].join("");
  const match = [...select.options].find((option) =>
    option.value === before || option.dataset.tags === before || option.dataset.tags === beforeTags);
  select.value = match?.value || "off";
}

function qualityTagPrompt(value, entries = S.qualityTags) {
  const key = String(value || "");
  if (!key || key === "off") return "off";
  const match = normalizeQualityTags(entries).find((entry) => entry.name === key);
  return match?.tags || key;
}

function selectQualityTag(value) {
  const select = $("directFinish");
  if (!select) return "off";
  const match = [...select.options].find((option) =>
    option.value === value || option.dataset.tags === value);
  select.value = match?.value || "off";
  return select.value;
}

function readQualityTagRows() {
  return [...$("qualityTagRows").querySelectorAll(".quality-tag-row")].map((row) => ({
    name: row.querySelector("[data-quality-name]").value.trim(),
    tags: row.querySelector("[data-quality-tag]").value.trim(),
    draft: row.hasAttribute("data-quality-draft"),
  }));
}

function editorAutosave(write, report) {
  let pending, timer, saved;
  let sequence = 0;
  let queue = Promise.resolve();
  const flush = () => {
    clearTimeout(timer);
    if (!pending) return queue;
    const {payload, key, revision} = pending;
    pending = null;
    queue = queue.then(async () => {
      if (key !== saved) {
        await write(payload);
        saved = key;
      }
      if (revision === sequence) report("已保存");
    }).catch(error => {
      if (revision === sequence) report("自动保存失败：{reason}", error);
      else toast(uiText("自动保存失败：{reason}", {reason: uiError(error)}), "err");
    });
    return queue;
  };
  return {
    schedule(payload, delay = 450) {
      pending = {payload, key: JSON.stringify(payload), revision: ++sequence};
      report("正在保存…");
      clearTimeout(timer);
      if (delay) timer = setTimeout(flush, delay);
      else return flush();
    },
    flush,
    reset(payload) {
      clearTimeout(timer);
      pending = null;
      ++sequence;
      queue = queue.then(() => { saved = JSON.stringify(payload); });
    },
  };
}

function reportEditorSave(id, message, error) {
  const label = $(id);
  label.textContent = error ? uiText(message, {reason: uiError(error)}) : message;
  if (error && label.closest(".modal").hidden) toast(label.textContent, "err");
}

const qualityAutosave = editorAutosave(saveQualityTags,
  (message, error) => reportEditorSave("qualityTagSaveStatus", message, error));

function scheduleQualityTags(delay) {
  const rows = readQualityTagRows();
  if (rows.some(row => !row.draft && (!row.name || !row.tags))) {
    reportEditorSave("qualityTagSaveStatus", "请填写名称和标签内容");
    return;
  }
  const complete = rows.filter(row => row.name && row.tags);
  const tags = normalizeQualityTags(complete);
  if (tags.length !== complete.length) {
    reportEditorSave("qualityTagSaveStatus", "品质标签名称不能重复");
    return;
  }
  $("qualityTagRows").querySelectorAll("[data-quality-draft]").forEach(row => {
    if (row.querySelector("[data-quality-name]").value.trim() && row.querySelector("[data-quality-tag]").value.trim()) {
      row.removeAttribute("data-quality-draft");
    }
  });
  return qualityAutosave.schedule(tags, delay);
}

function renderQualityTagRows(values = S.qualityTags) {
  S.qualityEditTags = (Array.isArray(values) ? values : [])
    .slice(0, QUALITY_TAG_LIMIT)
    .map((entry) => typeof entry === "string"
      ? {name: entry, tags: entry}
      : {
          name: String(entry?.name || entry?.label || ""),
          tags: String(entry?.tags ?? entry?.tag ?? entry?.value ?? ""),
          draft: !!entry?.draft,
        });
  const host = $("qualityTagRows");
  if (!host) return;
  host.innerHTML = S.qualityEditTags.map((entry, index) => `
    <article class="quality-tag-row"${entry.draft ? " data-quality-draft" : ""}>
      <label>${escapeHtml(uiText("名称"))}
        <input type="text" maxlength="120" data-quality-name="${index}"
               aria-label="${escapeHtml(uiText("品質タグ {number} 名称", {number: index + 1}))}"
               value="${escapeHtml(entry.name)}">
      </label>
      <button class="ghost small danger" type="button" data-quality-remove="${index}">删除</button>
      <label>${escapeHtml(uiText("标签内容"))}
        <textarea rows="2" maxlength="${QUALITY_TAG_CONTENT_LIMIT}" data-quality-tag="${index}"
                  aria-label="${escapeHtml(uiText("品質タグ {number} 内容", {number: index + 1}))}">${escapeHtml(entry.tags)}</textarea>
      </label>
    </article>`).join("") || '<p class="quality-tag-empty">暂无品质标签</p>';
  $("btnQualityTagAdd").disabled = S.qualityEditTags.length >= QUALITY_TAG_LIMIT;
  $("qualityTagStatus").textContent = uiText("{count} / {limit}", {
    count: S.qualityEditTags.length,
    limit: QUALITY_TAG_LIMIT,
  });
}

async function openQualityTagEditor() {
  const modal = $("qualityTagModal");
  if (!modal.hidden) return;
  window.SDStudio?.closePreferenceDropdown?.(false);
  await qualityAutosave.flush();
  renderQualityTagRows(S.qualityTags);
  qualityAutosave.reset(S.qualityTags);
  reportEditorSave("qualityTagSaveStatus", "自动保存");
  modal.hidden = false;
  modal.querySelector(".quality-tag-body").focus({preventScroll: true});
  armModalHistory();
}

function closeQualityTagEditor() {
  qualityAutosave.flush();
  $("qualityTagModal").hidden = true;
  $("btnEditQualityTags").focus({preventScroll: true});
  disarmModalHistory();
}

async function removeQualityTag(index) {
  const rows = [...$("qualityTagRows").querySelectorAll(".quality-tag-row")];
  const entry = rows[index] && {
    name: rows[index].querySelector("[data-quality-name]")?.value || "",
    tags: rows[index].querySelector("[data-quality-tag]")?.value || "",
  };
  if (!entry) return;
  const name = entry.name.trim() || uiText("品质标签 {number}", {number: index + 1});
  const confirmed = await uiConfirm(
    "删除品质标签“{name}”？",
    "确认删除品质标签",
    {name},
    "删除后会自动保存到共享设置。",
    {},
    "删除",
  );
  if (!confirmed) return;
  const tags = readQualityTagRows();
  tags.splice(index, 1);
  renderQualityTagRows(tags);
  await scheduleQualityTags(0);
}

async function saveQualityTags(tags) {
  const response = await api("/api/settings", {
    method: "POST",
    body: JSON.stringify({quality_tags: tags}),
  });
  S.settings = {...(S.settings || {}), ...(response.settings || {}), quality_tags: tags};
  renderQualityTagOptions();
}

function toast(message, kind = "") {
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.textContent = message;
  $("toasts").appendChild(el);
  setTimeout(() => el.remove(), kind === "err" ? 7000 : 3200);
}

function backendLabel() {
  const kind = S.status?.backend?.kind || "";
  return { a1111: "A1111", forge: "Forge", comfyui: "ComfyUI" }[kind] || uiText("后端");
}

function escapeHtml(text) {
  return String(text ?? "").replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
}

const FAMILY_NAMES = {
  sd15: "SD 1.5 系", sd2: "SD 2.x 系", sdxl: "SDXL 系",
  anima: "Anima", moss_image: "MOSS-Image", other: "其它架构",
};

// Base model generation: prefer backend sniffing (tensor dimensions in safetensors headers, more reliable than filenames); fall back to filename guessing only when unscanned, since old guessing recognized only 1.5 and misclassified Counterfeit-V3 as SDXL.
function modelRecord(name) {
  const key = String(name || "").toLowerCase();
  return (S.resources?.checkpoints || []).find((model) =>
    String(model.name || "").toLowerCase() === key
    || String(model.title || "").toLowerCase() === key) || null;
}

function selectableModelRecords() {
  return (S.resources?.checkpoints || [])
    .filter((model) => model.supported !== false)
    .slice()
    .sort((a, b) => String(a.name || "").localeCompare(
      String(b.name || ""), undefined, {sensitivity: "base", numeric: true}));
}

function topSelectableModel() {
  return selectableModelRecords()[0]?.name || "";
}

function selectTopSelectableModel({force = false} = {}) {
  const select = $("model");
  if (!select) return "";
  const top = topSelectableModel();
  if (!top) return "";
  const current = select.value;
  const currentSupported = selectableModelRecords().some((model) => model.name === current);
  if (force || !currentSupported) select.value = top;
  return select.value;
}

function modelCapabilities(name) {
  const model = modelRecord(name);
  if (!model) return {workflow: "unsupported", supported: false, controlnet: false,
    workflow_label: uiText("未知架构"),
    unsupported_reason: uiText("缺少可确认的 Civitai 底模类别")};
  if (model.supported != null) {
    const workflowLabel = model.workflow_label || FAMILY_NAMES[model.family] || model.family
      || uiText("未知架构");
    const supported = model.supported !== false;
    const unsupportedReason = model.missing_assets?.length
      ? uiText("{model} 缺少 {files}", {model: workflowLabel, files: model.missing_assets.join(", ")})
      : uiText("当前 ComfyUI 工作流不支持 {model} 模型", {model: workflowLabel});
    return {
      workflow: model.workflow || (model.supported ? "sdxl" : "unsupported"),
      workflow_label: workflowLabel,
      supported,
      controlnet: model.controlnet !== false,
      unsupported_reason: supported ? "" : unsupportedReason,
    };
  }
  const family = model.family || "sdxl";
  const supported = ["anima", "sdxl", "moss_image"].includes(family);
  return {
    workflow: supported ? family : "unsupported",
    workflow_label: FAMILY_NAMES[family] || family,
    supported,
    controlnet: supported && family === "sdxl",
    unsupported_reason: supported ? "" : uiText(
      "当前 ComfyUI 工作流不支持 {model} 模型",
      {model: FAMILY_NAMES[family] || family}),
  };
}

function modelSupportsControlNet(name = $("model")?.value || "") {
  return !!modelCapabilities(name).controlnet;
}

function lineageOf(model) {
  const hit = (S.resources?.checkpoints || []).find((c) => c.name === model);
  if (hit && hit.family) return hit.family;
  return /v1-5|sd15|sd-1\.5|1\.5/i.test(model || "") ? "sd15" : "sdxl";
}

// Badge shows the author-declared name such as Illustrious because it is more specific than our generation label.
function familyText(family, declared) {
  return declared || FAMILY_NAMES[family] || "未标注";
}

// The type tag only shows the base-model family already recognized for the LoRA and is always green; updateLoraBar text still warns when it differs from the current base so the tag is not mistaken for current compatibility.
function familyMark(family) {
  return family ? "ok" : "";
}

function activeLoras() {
  // Include the current outfit ID so the server stores it in the gallery and reuse parameters can restore the same outfit instead of mixing all outfits.
  return S.loras.filter((l) => l.active).flatMap((l) => {
    const entries = [l, ...(S.settings.experimental_lora_stack === true ? l.stack || [] : [])];
    return entries.map((entry) => ["unet", "dit"].includes(loraTrainClass(l))
      ? {name: l.name, weight: entry.unet_weight ?? entry.weight, group: l.group || ""}
      : {name: l.name, weight: entry.weight, group: l.group || "",
        unet_weight: entry.unet_weight ?? entry.weight, te_weight: entry.te_weight ?? entry.weight});
  });
}

function loraWeightSummary(lora) {
  const main = loraMainComponent(lora);
  if (lora.unet_weight != null || lora.te_weight != null) {
    return `${lora.name} · ${main} ${lora.unet_weight ?? lora.weight} · TE ${lora.te_weight ?? lora.weight}`;
  }
  return localizedText("{name} · 总权重 {weight}（未记录主模型/TE 独立值）", {
    name: lora.name,
    weight: lora.weight,
  });
}

// Task params are an immutable snapshot at Generate time, so nested objects must be copied instead of passing references from S.loras or S.controlnets that UI events can mutate after fetch.
function deepSnapshot(value) {
  if (value === undefined) return undefined;
  try {
    return structuredClone(value);
  } catch {
    return JSON.parse(JSON.stringify(value));
  }
}

function newRequestId() {
  try {
    if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID();
  } catch { /* Fall back for old browsers or insecure contexts. */ }
  return `req-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

// History <lora:...> tags in the prompt box are no longer a source of truth; the server appends current LoRA once from this request loras array, so disabled LoRA tags do not linger and A-B-A does not duplicate.
function cleanPromptForRequest(prompt, loras = []) {
  // Remove only same-name LoRA tags from the current structured list because the server re-adds them, preserving user-written LoRA tags untouched.
  const active = new Set((loras || [])
    .filter((l) => l && l.name)
    .map((l) => String(l.name).toLowerCase()));
  return String(prompt || "")
    .replace(/<lora:([^:>]+):[^>]+>/gi, (whole, name) =>
      active.has(String(name).toLowerCase()) ? "" : whole)
    .replace(/,[ \t]*,+/g, ",")
    .replace(/^[ \t]*,[ \t]*/gm, "")
    .replace(/[ \t]*,[ \t]*$/gm, "")
    .trim();
}

function disabledExtensions({ face = false, hand = false, controlnets = [], soft = false } = {}) {
  const out = [];
  if (!face && !hand) out.push("ADetailer");
  if (!controlnets.length) out.push("ControlNet");
  if (!soft) out.push("Soft Inpainting");
  return out;
}

function generationSnapshot() {
  const face = !$("faceFix").disabled && $("faceFix").checked;
  const hand = !$("handFix").disabled && $("handFix").checked;
  const controlnets = deepSnapshot(currentControlNets());
  const loras = deepSnapshot(activeLoras());
  const reference = globalThis.SDI2I?.snapshot?.();
  const hires = !reference && $("generationHires").checked && !$("generationHires").disabled
    ? {scale: Number($("generationHiresScale").value), upscaler: $("generationHiresModel").value,
       denoise: 0.3}
    : null;
  return {
    snapshot_version: 3,
    captured_at: new Date().toISOString(),
    client_request_id: newRequestId(),
    prompt: cleanPromptForRequest($("prompt").value.trim(), loras),
    prompt_editor: promptEditorState("prompt"),
    attention_preserve: attentionPreserveEnabled(),
    direct_finish: qualityTagPrompt($("directFinish")?.value || "off"),
    experimental_lora_stack: S.settings?.experimental_lora_stack === true,
    negative: $("negative").value,
    model: $("model").value,
    loras,
    width: Number($("width").value),
    height: Number($("height").value),
    steps: Number($("steps").value),
    cfg: Number($("cfg").value),
    sampler: $("sampler").value,
    scheduler: $("scheduler").value,
    seed: Number($("seed").value),
    batch_count: Number($("batchCount").value),
    face_fix: face,
    hand_fix: hand,
    hand_mode: $("handMode")?.value || "both",
    ad_prompt: $("facePrompt")?.value || "",
    ad_negative_prompt: $("faceNegative")?.value || "",
    hand_prompt: $("handPrompt")?.value || "",
    hand_negative_prompt: $("handNegative")?.value || "",
    controlnets,
    ...(hires ? {hires} : {}),
    ...(reference ? {reference_image: reference} : {}),
    ...(lineageOf($("model").value) === "moss_image" ? {
      moss_auto_expand: $("mossAutoExpand") ? !!$("mossAutoExpand").checked : true,
    } : {}),
    disabled_extensions: disabledExtensions({ face, hand, controlnets }),
  };
}

/* Status. */

// Button state for start, stop, and restart backend entries on desktop toolbar and directory dialog; show progress and disable all during restart.
function updateBackendButtons(alive, restart) {
  const busy = !!(restart && restart.running);
  const set = (id, label) => {
    const el = $(id);
    if (!el) return;
    el.textContent = busy ? "重启中…" : label;
    el.disabled = busy
      || (id === "btnStartBackend" && !!alive)
      || (id === "btnStopBackend" && !alive);
  };
  set("btnStartBackend", "启动后端");
  set("btnStopBackend", "关闭后端");
  set("btnRestartBackend", "重启后端");
  set("btnRestartBackend2", "重启后端");
}

async function refreshStatus() {
  try {
    const st = await api("/api/status");
    S.status = st;
    const comfyButton = $("btnOpenComfyUI");
    const showComfy = !!st.comfy_ui && !document.documentElement.classList.contains("mobile");
    comfyButton.hidden = !showComfy;
    try { sessionStorage.setItem("sd_comfy_ui", showComfy ? "1" : "0"); } catch (_) {}
    window.SDLocal?.updateComputerStatus?.(st);
    // The backend switched processes after a code-restart or after Exit and relaunch while this page still runs the old frontend and connection, so refreshing is simplest.
    const boot = st.server && st.server.boot;
    if (boot) {
      if (S.bootId && S.bootId !== boot) {
        location.reload();
        return;
      }
      S.bootId = boot;
    }
    const alive = st.webui?.api_alive;
    if (S.webuiAlive !== undefined && S.webuiAlive !== alive) {
      // When the backend just started or stopped, ControlNet availability changes because it is queried from the backend, so recheck it to avoid hiding reference image features from users who open the client before the backend.
      loadControlNet(true).catch(() => {});
      loadResources(true).catch(() => {});
    }
    S.webuiAlive = alive;
    // Backend restart takes one to two minutes (stop old process plus cold start); the status line and buttons must update throughout or clicking Restart Backend appears unresponsive.
    const restart = st.restart || {};
    S.restart = restart;
    if (restart.running) {
      $("dotBackend").className = "dot warn";
      $("txtBackend").textContent = restart.message || "后端重启中…";
    } else {
      $("dotBackend").className = `dot ${alive ? "on" : ""}`;
      $("txtBackend").textContent = alive
        ? `后端就绪 :${st.webui.port}`
        : (st.webui?.port_open ? "后端启动中…" : "后端未启动");
    }
    updateBackendButtons(alive, restart);
    if (S.restartRunning && !restart.running) {
      // Notify when a restart finishes whether success or failure, otherwise only the status line changes quietly.
      toast(restart.message || (restart.ok ? "后端已就绪" : "重启没成功"),
            restart.ok ? "ok" : "err");
    }
    S.restartRunning = !!restart.running;

    const gpu = st.gpu || {};
    $("txtGpu").textContent = gpu.available
      ? `${gpu.name.replace("NVIDIA GeForce ", "")} · VRAM ${gpu.vram_used_mb}/${gpu.vram_total_mb}MB · ${gpu.util_percent}% · ${gpu.temp_c}°C`
      : "显卡读不到";
    $("txtGpu").title = gpu.available ? `可用 ${gpu.vram_free_mb} MB` : "";

    const training = st.training || [];
    const stale = st.training_stale || [];
    if (training.length) {
      $("txtTrain").textContent = `⚠ 训练中：${training.map((t) => t.name).join(", ")}`;
      $("txtTrain").title = "kohya 训练正在占显卡，现在出图会明显变慢";
      $("txtTrain").style.color = "var(--warn)";
    } else if (stale.length) {
      $("txtTrain").textContent = `（已忽略 ${stale.length} 条过期训练记录）`;
      $("txtTrain").title = `${stale.join("\n")}\n\n这些 pid 文件对应的训练早就结束了，可以删掉 out 里的 train_*.pid`;
      $("txtTrain").style.color = "var(--muted)";
    } else if (st.guard?.blocked || st.guard?.warning) {
      // Generation safety guard (guard.py) explains power, memory, VRAM, and temperature problems clearly before tasks fail without a reason.
      const g = st.guard;
      const p = (g.problems || [])[0];
      $("txtTrain").textContent = `${g.blocked ? "⛔" : "🛡"} ${p?.text || "跑图安全阀已介入"}`;
      $("txtTrain").title = `由 guard.py 的跑图安全阀判断；细节见 data\\logs\\guard.log\n可以点「目录…」弹窗里的接口查看：/api/guard`;
      $("txtTrain").style.color = "var(--warn)";
    } else if (gpu.available && gpu.tight) {
      $("txtTrain").textContent = `⚠ 显存只剩 ${gpu.vram_free_mb}MB，建议先关掉占显卡的程序`;
      $("txtTrain").style.color = "var(--warn)";
    } else {
      $("txtTrain").textContent = "";
    }

    refreshModelControls();

    // Background thread checks for updates every six hours when an update URL is set, notifies once without interrupting current work.
    const up = st.update || {};
    if (up.available && !S.updateNotified) {
      S.updateNotified = true;
      toast(uiText("有新版本 v{remote}（当前 v{current}）—— 打开「目录…」可以更新", {
        ...up,
        remote: up.public_version || up.remote,
        current: up.current_public || up.current,
      }), "ok");
    }

    if (st.import?.running) {
      $("galleryHint").textContent = `导入中：${st.import.message}`;
    } else if (st.import?.done && st.import.result) {
      const r = st.import.result;
      $("galleryHint").textContent =
        `导入完成：任务单 ${r.manifest_images} 张 / 补扫 ${r.png_images} 张 / 共 ${r.total} 张`;
    }
  } catch (err) {
    $("dotBackend").className = "dot";
    $("txtBackend").textContent = "客户端服务异常";
  }
}

/* Resources. */

// Defaults must be checked against what actually exists locally before filling: on another computer, default_model, upscaler, and ADetailer model names may refer to the previous machine, so the server already replaces them with local values in res.defaults and this side fills them in and explains what changed.
function refreshModelControls() {
  const alive = !!S.status?.webui?.api_alive;
  const model = $("model").value;
  const ready = alive && !S.status?.restart?.running
    && !!model && modelCapabilities(model).supported;
  $("btnGenerate").disabled = !ready;
  window.SDRepaint?.refreshAvailability?.(ready);
  const hasUpscaler = !!$("hiresUpscaler").value;
  const hires = $("generationHires");
  const reference = !!globalThis.SDI2I?.snapshot?.();
  hires.disabled = !ready || !hasUpscaler || reference;
  $("generationHiresOptions").hidden = hires.disabled || !hires.checked;
  const hiresHint = $("generationHiresHint");
  hiresHint.textContent = !hasUpscaler
    ? uiText("需要安装放大模型")
    : (reference ? uiText("高清放大适用于纯文生图") : "");
  hiresHint.hidden = !hiresHint.textContent;
  $("btnHires").disabled = !alive || !hasUpscaler;
  const hiresActionHint = $("hiresActionHint");
  hiresActionHint.textContent = !hasUpscaler ? uiText("需要安装放大模型")
    : !alive ? uiText("请先启动后端") : "";
  hiresActionHint.hidden = !hiresActionHint.textContent;
  $("hiresFace").disabled = !alive;
  $("hiresFaceHint").textContent = uiText("0% 关闭，20%–35% 推荐。");
  document.dispatchEvent(new Event("sd-gallery-upscale-options"));
  $("poseDetect").disabled = !alive || S.resources?.pose_preprocessor === false;
  const defaults = S.resources?.defaults || {};
  for (const id of ["faceFix", "handFix", "rpFaceFix", "rpHandFix"]) {
    const box = $(id);
    if (!box) continue;
    const field = id.toLowerCase().includes("face") ? "face_available" : "hand_available";
    box.disabled = !alive || defaults.adetailer_available === false || defaults[field] === false;
    box.title = box.disabled ? uiText("需要安装对应的检测模型") : "";
  }
}

function applyDefaults(res) {
  const d = res.defaults || {};
  const settings = S.settings || {};
  const pick = (id, want, options) => {
    if (!want || !(options || []).includes(want)) return;
    const el = $(id);
    if (el) el.value = want;
  };
  pick("hiresUpscaler", d.default_upscaler || settings.default_upscaler, res.upscalers);
  if (!$("generationHiresModel").value) {
    pick("generationHiresModel", d.default_upscaler || settings.default_upscaler, res.upscalers);
  }
  pick("sampler", d.default_sampler || settings.default_sampler, res.samplers);
  pick("scheduler", d.default_scheduler || settings.default_scheduler, res.schedulers);

  // ADetailer install instructions reuse server resource information.
  const available = d.adetailer_available !== false;
  const hint = $("adetailerHint");
  if (hint) {
    hint.textContent = d.adetailer_note
      || (available ? "人物在画面里偏小时勾上，只重绘检测到的区域，代价很小"
                    : "本机没有 ADetailer 扩展，这一块用不了");
    hint.className = available ? "hint" : "hint err";
  }

  // Show the what-changed notice only once instead of on every refresh.
  const missing = (d.missing || []).map(message => {
    const replaced = /^(.+?)「(.+?)」本机没有，已改用「(.+)」$/.exec(message);
    if (replaced) {
      const [, label, wanted, now] = replaced;
      const template = label === "默认放大算法" && ["Lanczos", "Nearest"].includes(now)
        ? "未找到放大模型「{wanted}」，已选用内置缩放「{now}」"
        : "{label}「{wanted}」本机没有，已改用「{now}」";
      return uiText(template, {label: uiText(label), wanted, now});
    }
    const unavailable = /^(.+?)「(.+?)」本机没有，而且一个可用的都没有$/.exec(message);
    if (unavailable) {
      return uiText("{label}「{wanted}」本机没有，而且一个可用的都没有",
        {label: uiText(unavailable[1]), wanted: unavailable[2]});
    }
    const unset = /^没设(.+?)，已用「(.+)」$/.exec(message);
    return unset ? uiText("没设{label}，已用「{now}」", {label: uiText(unset[1]), now: unset[2]}) : uiText(message);
  });
  if (missing.length && !S.defaultsHinted) {
    S.defaultsHinted = true;
    toast(missing.slice(0, 2).join(uiText("；")) + (missing.length > 2
      ? uiText("，共 {count} 项", {count: missing.length}) : ""), "warn");
  }
}

/* Reference images (ControlNet). */

/* Reference image and ControlNet slot group since 2026-10-06, up to three slots matching extension units; all slots live in S.controlnets and the DOM rebuilds from it; Android has no pose canvas but still supports ControlNet via the bottom Control tab for importing reference images or saved skeletons. */

const CN_MAX_SLOTS = 3;

// Prefer the dedicated model matching each control type such as openpose for pose and misto or lineart for lineart, and keep the first when no name matches such as when only a union model is installed, preventing mismatches where pose is requested but a lineart model is actually used.
const CONTROLNET_MODEL_HINTS = {
  openpose: ["openpose", "dwpose", "pose"],
  depth: ["depth", "midas", "zoe"],
  softedge: ["misto", "softedge", "anyline", "hed", "pidi"],
  hardedge: ["lineart", "misto", "canny", "mlsd", "scribble"],
  normal: ["normal"],
  segmentation: ["seg"],
  tile: ["tile"],
  inpaint: ["inpaint"],
};

function currentControlNetInfo() {
  return modelCapabilities($("model")?.value).workflow === "anima" ? S.controlnet?.anima : S.controlnet;
}
function controlNetLimit() {
  return modelCapabilities($("model")?.value).workflow === "anima" ? 1 : CN_MAX_SLOTS;
}
function controlNetTypes() { return currentControlNetInfo()?.types || []; }
function controlNetModels() { return currentControlNetInfo()?.models || []; }

function controlNetModelFor(typeKey) {
  const names = controlNetModels();
  const hints = controlNetTypes().find(type => type.key === typeKey)?.model_hints || CONTROLNET_MODEL_HINTS[typeKey] || [];
  return names.find((name) => hints.some((h) => name.toLowerCase().includes(h)))
    || names[0] || "";
}

function reconcileControlNetSlot(slot) {
  if (!slot || typeof slot !== "object") return slot;
  const types = controlNetTypes().filter(type => type.available !== false);
  const models = controlNetModels();
  if (types.length && (!slot.type || !types.some(type => type.key === slot.type))) {
    slot.type = types[0].key;
  }
  if (models.length && (!slot.model || !models.includes(slot.model))) {
    slot.model = controlNetModelFor(slot.type);
  }
  return slot;
}

function newControlNetSlot(typeKey) {
  const key = typeKey || controlNetTypes()[0]?.key || "";
  return { on: true, image: null, type: key, model: controlNetModelFor(key),
           weight: 0.8, guidance_start: 0, guidance_end: 1, preprocessed: false, name: "" };
}

/* Store one slot locally in the browser because the page is often reloaded by the WebView on phones and a chosen reference image should not be lost each time; store the filename under data/uploads, not the image itself. */
const CN_STORE_KEY = "controlnets";

function saveControlNets() {
  try {
    localStorage.setItem(CN_STORE_KEY, JSON.stringify(S.controlnets));
  } catch (err) { /* If storage fails (private mode or full quota), keep working. */ }
}

function restoreControlNets() {
  try {
    const raw = localStorage.getItem(CN_STORE_KEY);
    if (!raw) return;
    const list = JSON.parse(raw);
    if (!Array.isArray(list)) return;
    S.controlnets = list
      .filter((slot) => slot && typeof slot === "object")
      .slice(0, CN_MAX_SLOTS)
      .map((slot) => ({
        on: slot.on !== false,
        image: slot.image && slot.image.id
          ? { id: String(slot.image.id), url: String(slot.image.url || "") } : null,
        type: String(slot.type || ""),
        model: String(slot.model || ""),
        weight: Number.isFinite(Number(slot.weight)) ? Number(slot.weight) : 0.8,
        guidance_start: Math.max(0, Math.min(1, Number(slot.guidance_start) || 0)),
        guidance_end: Math.max(Number(slot.guidance_start) || 0,
          Math.min(1, Number.isFinite(Number(slot.guidance_end)) ? Number(slot.guidance_end) : 1)),
        preprocessed: !!slot.preprocessed,
        name: String(slot.name || ""),
      }));
  } catch (err) {
    S.controlnets = [];
  }
}

// Add Control picks an unused control type in order depth to pose to any, so two clicks attach both depth and pose.
function defaultControlNetType() {
  const types = controlNetTypes().filter(type => type.available !== false);
  const used = new Set(S.controlnets.map((slot) => slot.type));
  for (const key of ["depth", "openpose"]) {
    if (!used.has(key) && types.some((t) => t.key === key)) return key;
  }
  const spare = types.find((t) => !used.has(t.key));
  return (spare || types[0] || {}).key || "";
}

function cnNode(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

// Whether ControlNet is installed locally and which control types exist, cached on the server for 60 seconds.
//
// ControlNet info comes from the A1111 extension API and is unavailable when the backend is down; keep the section visible, disable controls with a reason, and re-query automatically once the backend starts.
async function loadControlNet(force = false) {
  const section = $("cnSection");
  if (!section) return;
  try {
    const info = await api(`/api/controlnet${force ? "?force=1" : ""}`);
    S.controlnet = info;
    section.hidden = false;
    renderControlNet();
  } catch (err) {
    section.hidden = false;
    if ($("cnHint")) $("cnHint").textContent = uiText("参考图功能暂时读不到：{error}", {
      error: uiError(err),
    });
  }
}

function controlNetUnavailableReason() {
  const selected = $("model")?.value || "";
  const capability = modelCapabilities(selected);
  if (selected && !capability.supported) {
    return capability.unsupported_reason || uiText("当前 ComfyUI 工作流不支持所选模型");
  }
  if (selected && !capability.controlnet) {
    return uiText("{model} 工作流不支持 ControlNet；切换到 SDXL 模型后可用", {
      model: capability.workflow_label || uiText("当前模型"),
    });
  }
  const info = currentControlNetInfo();
  if (info?.available) return "";
  const backendDown = !S.status?.webui?.api_alive;
  return backendDown
    ? uiText("{backend} 后端没在运行 —— 点右上角「启动后端」，起来之后这里自动就能用",
      {backend: backendLabel()})
    : (info?.error ? uiError(info) : uiText("这台机器的 ControlNet 不可用"));
}

function renderControlNet() {
  const box = $("cnSlots");
  if (!box) return;
  const usable = !!currentControlNetInfo()?.available && modelSupportsControlNet();
  if ($("cnHint")) {
    $("cnHint").textContent = usable
      ? uiText("最多同时挂 {max} 个（本机 {count} 个控制模型）", {
        max: controlNetLimit(), count: controlNetModels().length,
      })
      : controlNetUnavailableReason();
  }
  const add = $("cnAdd");
  if (add) add.hidden = !usable || S.controlnets.length >= controlNetLimit();
  if ($("cnPose")) $("cnPose").disabled = !usable;
  box.innerHTML = "";
  if (!S.controlnets.length) {
    box.appendChild(cnNode("p", "hint",
      usable ? uiText("未添加控制") : uiText("ControlNet 不可用")));
    saveControlNets();
    return;
  }
  S.controlnets.forEach((slot, index) => {
    reconcileControlNetSlot(slot);
    box.appendChild(buildControlNetSlot(slot, index, usable));
  });
  saveControlNets();
  document.dispatchEvent(new Event("sd-controlnet-updated"));
}

function buildControlNetSlot(slot, index, usable, context = {}) {
  const slots = context.slots || S.controlnets;
  const refresh = context.render || renderControlNet;
  const persist = context.persist || saveControlNets;
  const wrap = cnNode("div", "cn-slot");

  const head = cnNode("div", "cn-slot-head");
  const onLabel = cnNode("label", "check small");
  const onBox = document.createElement("input");
  onBox.type = "checkbox";
  onBox.checked = slot.on !== false;
  onBox.disabled = !usable;
  onBox.addEventListener("change", () => { slot.on = onBox.checked; refresh(); });
  onLabel.appendChild(onBox);
  onLabel.appendChild(document.createTextNode(" 启用"));
  head.appendChild(onLabel);
  head.appendChild(cnNode("span", "cn-slot-title", `控制 ${index + 1}`));
  if (slot.name) head.appendChild(cnNode("span", "hint", slot.name));
  head.appendChild(cnNode("span", "spacer"));
  const remove = cnNode("button", "ghost small danger", "移除");
  remove.addEventListener("click", () => {
    slots.splice(index, 1);
    refresh();
  });
  head.appendChild(remove);
  wrap.appendChild(head);

  const row = cnNode("div", "cn-row");
  const preview = document.createElement("img");
  preview.className = "cn-preview";
  preview.alt = "";
  if (slot.image?.url) preview.src = slot.image.url;
  else preview.hidden = true;
  row.appendChild(preview);

  const actions = cnNode("div", "cn-actions");
  const pick = cnNode("button", "ghost small", slot.image ? "换参考图…" : "导入参考图…");
  pick.disabled = !usable;
  // Remember which slot is requesting an image because there is only one input type=file on the whole page and the selection must return here.
  pick.addEventListener("click", () => {
    if (context.pick) context.pick(index);
    else { S.cnPickTarget = index; $("cnFile").click(); }
  });
  actions.appendChild(pick);

  const usePose = cnNode("button", "ghost small", "用保存的姿势…");
  usePose.disabled = !usable;
  usePose.title = "从姿势库挑一个存好的骨架当参考图（预处理器自动关掉）";
  usePose.addEventListener("click", () => openPosePicker(index));
  if (!context.hidePose) actions.appendChild(usePose);
  row.appendChild(actions);
  wrap.appendChild(row);

  const typeField = cnNode("div", "field");
  const typeLabel = cnNode("label", null, "控制类型 ");
  typeLabel.appendChild(cnNode("span", "en", "type"));
  const typeSelect = document.createElement("select");
  typeSelect.innerHTML = controlNetTypes()
    .map((t) => `<option value="${escapeHtml(t.key)}" ${t.available === false ? "disabled" : ""}>${escapeHtml(t.label)}</option>`)
    .join("");
  if (slot.type) typeSelect.value = slot.type;
  typeSelect.disabled = !usable;
  // Changing the control type selects a matching model, which is essential after installing several dedicated models.
  typeSelect.addEventListener("change", () => {
    slot.type = typeSelect.value;
    slot.model = controlNetModelFor(slot.type);
    refresh();
  });
  typeField.appendChild(typeLabel);
  typeField.appendChild(typeSelect);
  wrap.appendChild(typeField);

  const modelField = cnNode("div", "field");
  const modelLabel = cnNode("label", null, "控制模型 ");
  modelLabel.appendChild(cnNode("span", "en", "model"));
  const modelSelect = document.createElement("select");
  modelSelect.innerHTML = controlNetModels()
    .map((name) => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`)
    .join("");
  if (slot.model) modelSelect.value = slot.model;
  modelSelect.disabled = !usable;
  modelSelect.addEventListener("change", () => { slot.model = modelSelect.value; persist(); });
  modelField.appendChild(modelLabel);
  modelField.appendChild(modelSelect);
  wrap.appendChild(modelField);

  const weightField = cnNode("div", "field");
  const weightLabel = cnNode("label", null, "强度 ");
  weightLabel.appendChild(cnNode("span", "en", "weight"));
  const weightValue = cnNode("span", null, Number(slot.weight ?? 0.8).toFixed(2));
  weightLabel.appendChild(document.createTextNode(" "));
  weightLabel.appendChild(weightValue);
  const weightRange = document.createElement("input");
  weightRange.type = "range";
  weightRange.min = "0";
  weightRange.max = "2";
  weightRange.step = "0.05";
  weightRange.value = String(slot.weight ?? 0.8);
  weightRange.disabled = !usable;
  weightRange.addEventListener("input", () => {
    slot.weight = Number(weightRange.value);
    weightValue.textContent = slot.weight.toFixed(2);
    persist();
  });
  weightField.appendChild(weightLabel);
  weightField.appendChild(weightRange);
  wrap.appendChild(weightField);

  const timing = cnNode("div", "cn-timing");
  const timingHint = cnNode("p", "hint");
  const ranges = {};
  const values = {};
  const updateTiming = () => {
    const start = Number(slot.guidance_start ?? 0);
    const end = Number(slot.guidance_end ?? 1);
    const steps = Math.max(1, Number($("steps")?.value) || 28);
    values.guidance_start.textContent = `${Math.round(start * 100)}%`;
    values.guidance_end.textContent = `${Math.round(end * 100)}%`;
    timingHint.textContent = `控制作用于生成进度 ${Math.round(start * 100)}%～${Math.round(end * 100)}%（按 ${steps} 步估算约 ${Math.round(start * steps)}～${Math.round(end * steps)} 步）；结束后继续生成。`;
  };
  [["guidance_start", "开始介入", 0], ["guidance_end", "结束介入", 1]].forEach(([key, title, fallback]) => {
    const field = cnNode("div", "field");
    const label = cnNode("label", null, `${title} `);
    const value = cnNode("span");
    values[key] = value;
    label.appendChild(value);
    const range = document.createElement("input");
    range.type = "range";
    range.min = "0"; range.max = "1"; range.step = "0.01";
    range.value = String(slot[key] ?? fallback);
    range.setAttribute("aria-label", `${title} 控制 ${index + 1}`);
    range.disabled = !usable;
    ranges[key] = range;
    label.appendChild(range);
    range.addEventListener("input", () => {
      slot[key] = Number(range.value);
      if (key === "guidance_start" && slot.guidance_start > Number(slot.guidance_end ?? 1)) {
        slot.guidance_end = slot.guidance_start;
        ranges.guidance_end.value = String(slot.guidance_end);
      }
      if (key === "guidance_end" && slot.guidance_end < Number(slot.guidance_start ?? 0)) {
        slot.guidance_start = slot.guidance_end;
        ranges.guidance_start.value = String(slot.guidance_start);
      }
      updateTiming(); persist();
    });
    field.appendChild(label); timing.appendChild(field);
  });
  updateTiming();
  timing.appendChild(timingHint); wrap.appendChild(timing);

  const kind = controlNetTypes().find((t) => t.key === slot.type) || {};
  [
    slot.preprocessed ? "姿势骨架图：预处理器已关闭（module=none）" : "",
    kind.hint,
    slot.preprocessed ? "" : (kind.module ? `预处理器 ${kind.module}` : ""),
    slot.model ? `模型 ${slot.model}` : "",
  ].filter(Boolean).forEach(text => wrap.appendChild(cnNode("p", "hint", text)));

  return wrap;
}

// Parameters passed to the server for generation: send the whole group of slots at once (the server places them in one ControlNet block); omit empty or unchecked slots; return an empty array if none, which the server treats as no ControlNet.
function currentControlNets(slots = S.controlnets) {
  if (!modelSupportsControlNet() || !currentControlNetInfo()?.available) return [];
  return slots
    .map((slot) => reconcileControlNetSlot(slot))
    .filter((slot) => slot.on !== false && slot.image?.id
      && (!slot.type || controlNetTypes().some(type => type.key === slot.type && type.available !== false))
      && (!slot.model || controlNetModels().includes(slot.model)))
    .slice(0, controlNetLimit())
    .map((slot) => ({
      enabled: true,
      image_id: slot.image.id,
      type: slot.type || "",
      model: slot.model || "",
      weight: Number(slot.weight ?? 0.8),
      guidance_start: Number(slot.guidance_start ?? 0),
      guidance_end: Number(slot.guidance_end ?? 1),
      resize_mode: slot.resize_mode || "Crop and Resize",
      pixel_perfect: slot.pixel_perfect !== false,
      control_mode: slot.control_mode || "Balanced",
      // Pose editor images are already skeletons, so pass preprocessor none to let the extension use the image directly as a structure map.
      module: slot.preprocessed ? "none" : "",
    }));
}

function firstEmptyControlNetSlot() {
  const index = S.controlnets.findIndex((slot) => !slot.image?.id);
  return index >= 0 ? index : 0;
}

function applyControlNetPose(index, image, name) {
  if (!modelSupportsControlNet()) return -1;
  if (!S.controlnets.length) S.controlnets.push(newControlNetSlot());
  const at = Number.isInteger(index) && index >= 0 && index < S.controlnets.length
    ? index : 0;
  const slot = S.controlnets[at];
  slot.on = true;
  slot.image = { id: image.id, url: image.url };
  slot.preprocessed = true;      // Skeleton image: ask the server to set the preprocessor to none.
  slot.name = name || "";
  if (controlNetTypes().some((t) => t.key === "openpose" && t.available !== false)) {
    slot.type = "openpose";
    slot.model = controlNetModelFor("openpose");
  }
  renderControlNet();
  return at;
}

// Pose editor send-to-studio target: overwrite an existing skeleton slot, otherwise find an empty slot, or open a new one if under the limit.
function sendPoseToControlNet(image, name) {
  let index = S.controlnets.findIndex((slot) => slot.preprocessed);
  if (index < 0) index = S.controlnets.findIndex((slot) => !slot.image?.id);
  if (index < 0 && S.controlnets.length < CN_MAX_SLOTS) {
    S.controlnets.push(newControlNetSlot());
    index = S.controlnets.length - 1;
  }
  if (index < 0) index = 0;
  return applyControlNetPose(index, image, name);
}

// Mobile gallery images may lack MIME and have odd filenames so fall back by extension, and the server validates again with PIL so a wrong guess here cannot let non-images in.
function guessImageType(file) {
  if ((file.type || "").startsWith("image/")) return file.type;
  const name = (file.name || "").toLowerCase();
  if (name.endsWith(".png")) return "image/png";
  if (name.endsWith(".webp")) return "image/webp";
  if (name.endsWith(".bmp")) return "image/bmp";
  if (name.endsWith(".gif")) return "image/gif";
  if (/\.(jpe?g|jfif)$/.test(name)) return "image/jpeg";
  if (/\.(heic|heif)$/.test(name)) return "image/heic";
  return "";
}

async function pickControlNetFile(file, index, slots = S.controlnets, refresh = renderControlNet) {
  if (!file) return;
  const type = guessImageType(file);
  if (!type) return toast("要选图片文件", "err");
  // HEIC is the default high-efficiency format on iPhone and some Android devices, and Pillow on this machine cannot decode it.
  if (type === "image/heic" || type === "image/heif") {
    return toast("这张是 HEIC 格式，先在相册里转成 JPG 再选", "err");
  }
  if (file.size > 12 * 1024 * 1024) return toast("参考图太大了（上限 12 MB）", "err");
  const data = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error("读文件失败"));
    reader.readAsDataURL(file);
  });
  // Browsers may label unknown files as application/octet-stream, but the server only accepts data:image/*.
  const payload = String(data).startsWith("data:image/")
    ? data
    : String(data).replace(/^data:[^,]*,/, `data:${type};base64,`);
  const res = await api("/api/upload", { method: "POST", body: JSON.stringify({ data: payload }) });
  if (!res.ok) return toast(uiError(res.error ? res : "参考图上传失败"), "err");
  if (!slots.length) slots.push(newControlNetSlot());
  const at = Number.isInteger(index) && index >= 0 && index < slots.length
    ? index : Math.max(0, slots.findIndex((slot) => !slot.image?.id));
  const slot = slots[at];
  slot.on = true;
  slot.image = { id: res.id, url: res.url };
  slot.preprocessed = false;      // Regular reference images run the preprocessor as usual.
  slot.name = "";
  reconcileControlNetSlot(slot);
  refresh();
  toast(uiText("参考图已就绪（{size}）", {size: res.width + "×" + res.height}), "ok");
}

/* Use saved pose to pick a stored skeleton as a reference; the Android shell has no pose canvas but still needs this control module, pose rendering stays in pose.js, and this part only lists, selects, and uploads. */

function closePosePicker() {
  const modal = $("posePickModal");
  if (modal) modal.hidden = true;
  S.posePickTarget = null;
}

async function openPosePicker(index) {
  const modal = $("posePickModal");
  if (!modal) return;
  const list = $("posePickList");
  const hint = $("posePickHint");
  S.posePickTarget = Number.isInteger(index) && index >= 0 ? index : 0;
  list.innerHTML = "";
  hint.textContent = "正在读姿势库…";
  modal.hidden = false;
  try {
    const { poses } = await api("/api/poses");
    if (!poses || !poses.length) {
      hint.textContent = "姿势库里还没有存过姿势 —— 在电脑端「姿势」编辑器里摆好，点「存进姿势库」。";
      return;
    }
    hint.textContent = `${poses.length} 个姿势 · 挑一个就当参考图（预处理器自动关掉）`;
    poses.forEach((item) => list.appendChild(buildPosePickRow(item)));
  } catch (err) {
    hint.textContent = `姿势库读不出来：${err.message}`;
  }
}

function buildPosePickRow(item) {
  const row = cnNode("div", "pose-item");
  const thumb = document.createElement("canvas");
  thumb.className = "pose-pick-thumb";
  row.appendChild(thumb);
  try {
    if (window.SDPose?.drawPoseThumb) window.SDPose.drawPoseThumb(thumb, item);
    else thumb.hidden = true;
  } catch (err) {
    thumb.hidden = true;
  }
  const text = cnNode("div", "pose-pick-text");
  text.appendChild(cnNode("div", "pose-item-name", item.name || "（没名字）"));
  text.appendChild(cnNode("div", "pose-item-meta",
    `${(item.people || []).length} 人 · ${item.width}×${item.height}`));
  row.appendChild(text);
  row.appendChild(cnNode("span", "spacer"));
  const use = cnNode("button", "accent small", "用这个");
  use.addEventListener("click", () => { usePoseAsControlNet(item); });
  row.appendChild(use);
  return row;
}

async function usePoseAsControlNet(item) {
  const render = window.SDPose?.renderPosePng;
  if (typeof render !== "function") return toast("姿势模块没加载好，刷新页面再试", "err");
  try {
    const data = render(item);
    const res = await api("/api/upload", { method: "POST", body: JSON.stringify({ data }) });
    if (!res.ok) return toast(uiError(res.error ? res : "姿势图上传失败"), "err");
    applyControlNetPose(S.posePickTarget, { id: res.id, url: res.url }, item.name || "");
    closePosePicker();
    toast(`已挂上姿势「${item.name || "未命名"}」（预处理器已关闭）`, "ok");
  } catch (err) {
    toast(`${uiText("挂姿势失败")}：${uiError(err)}`, "err");
  }
}

// Hook for pose.js to send poses to the generation studio.
window.SDControl = {
  sendPose: sendPoseToControlNet,
  current: currentControlNets,
  render: renderControlNet,
};

async function loadResources(force = false) {
  const res = await api(`/api/resources${force ? "?force=1" : ""}`);
  if (!acceptResources(res)) return;
  $("sampler").innerHTML = res.samplers.map((s) => `<option>${escapeHtml(s)}</option>`).join("");
  $("scheduler").innerHTML = res.schedulers.map((s) => `<option>${escapeHtml(s)}</option>`).join("");
  applyDefaults(res);

  renderLoras(res.loras);
  syncAllPromptTriggers();
  window.SDLoraCache?.prefetch(res.loras);
  // Resources scan asynchronously, so if the LoRA library is already open it must redraw from the new list or it stays on the empty render from before scanning finished.
  if (!$("loraModal").hidden && !S.loraMode) renderLoraGrid();
  renderSizeChips();
  onModelChange();
  window.SDModelPicker?.render?.();
  document.dispatchEvent(new CustomEvent("sd-model-selection-updated"));
}

function acceptResources(resources) {
  if (!resources) return false;
  // The new list after deletion or download must not be overwritten by a stale scan response that arrives later.
  if (Number(resources.revision || 0) < Number(S.resources?.revision || 0)) return false;
  S.resources = resources;
  if (Array.isArray(resources.upscalers)) {
    const upscalers = resources.model_upscalers || resources.upscalers;
    for (const id of ["hiresUpscaler", "generationHiresModel"]) {
      const select = $(id);
      const wanted = select.value || resources.defaults?.default_upscaler;
      select.innerHTML = upscalers.map((name) => `<option>${escapeHtml(name)}</option>`).join("");
      if (upscalers.includes(wanted)) select.value = wanted;
    }
  }
  if (Array.isArray(resources.checkpoints)) {
    const select = $("model");
    const current = select.value;
    select.innerHTML = resources.checkpoints.map((model) => {
      const unsupported = model.supported === false;
      const suffix = unsupported ? ` · ${uiText("当前工作流不支持")}` : "";
      return `<option value="${escapeHtml(model.name)}" ${unsupported ? "disabled" : ""}>${escapeHtml(model.title || model.name)} · ${model.size_gb}GB${suffix}</option>`;
    }).join("") || `<option value="">没有找到底模</option>`;
    const usable = selectableModelRecords();
    const pick = usable.find((model) => model.name === current)?.name || usable[0]?.name;
    if (pick) select.value = pick;
    else if (usable.length) select.value = usable[0].name;
    else select.selectedIndex = -1;
  }
  refreshModelControls();
  document.dispatchEvent(new CustomEvent("sd-resources-updated", {detail: {resources}}));
  return true;
}

function loraSourceUrl(lora) {
  if (!lora?.source_url) return "";
  try {
    const url = new URL(lora.source_url);
    if (!["https:", "http:"].includes(url.protocol)) return "";
    if (lora.version_id && /(^|\.)civitai\.(com|red)$/i.test(url.hostname)) {
      url.searchParams.set("modelVersionId", lora.version_id);
    }
    return url.href;
  } catch { return ""; }
}

function loraSourceLink(lora) {
  const url = loraSourceUrl(lora);
  return url ? `<a class="ghost small lora-source-link" href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">查看原页</a>` : "";
}

function renderLoras(loras) {
  S.lorasScanned = true;
  // Keep state by base (name without epoch suffix), so selections, weights, and selected appearance groups survive version changes.
  const prev = new Map((S.loras || []).map((l) => [l.base || l.name, l]));
  const weights = savedLoraWeights();
  const splitWeights = savedLoraSplitWeights();
  S.loras = (loras || []).map((l) => {
    const base = l.base || l.name;
    const old = prev.get(base);
    const variants = l.variants || [];
    const keep = old && variants.some((v) => v.name === old.name) ? old.name : l.name;
    const variant = variants.find((v) => v.name === keep) || {};
    // Prefer blocks for UI and trigger sync, validating block IDs the same way during rebuild, otherwise block-N would be wrongly invalidated and reset to __base__.
    const outfits = loraOutfits(l);
    const keepGroup = old?.group && outfits.some((o) => o.id === old.group)
      ? old.group : (outfits[0]?.id || "");
    const inWebui = variant.in_webui ?? l.in_webui;
    return {
      ...l,
      name: keep,
      in_webui: inWebui,
      size_mb: variant.size_mb ?? l.size_mb,
      source_url: variant.source_url ?? l.source_url,
      version_id: variant.version_id ?? l.version_id,
      selected: old?.selected ?? false,
      active: document.documentElement.classList.contains("mobile")
        ? !!(old?.selected && inWebui) : old?.active ?? false,
      group: keepGroup,
      weight: old?.weight ?? weights[base] ?? 0.8,
      te_weight: old ? old.te_weight : (splitWeights[base]?.te_weight ?? null),
      unet_weight: old ? old.unet_weight : (splitWeights[base]?.unet_weight ?? null),
      stack: deepSnapshot(old?.stack || []),
    };
  });
  drawLoras();
}

function loraThumbnailUrl(lora) {
  if (lora.cover) {
    const name = encodeURIComponent(lora.base || lora.name);
    return '/api/lora/cover?name=' + name + '&v=' + (lora.cover_ver || 0);
  }
  return lora.source_cover ? '/api/online/cover?url=' + encodeURIComponent(lora.source_cover) : "";
}

function renderSelectedLoraStrip() {
  const strip = $("selectedLoraStrip");
  if (!strip) return;
  const selected = S.loras.map((lora, i) => ({lora, i}))
    .filter(({lora}) => lora.selected || lora.active);
  $("selectedLoraPanel").hidden = !selected.length;
  $("selectedLoraCount").textContent = "(" + selected.length + ")";
  strip.innerHTML = selected.map(({lora, i}) => {
    const name = lora.base || lora.name;
    const src = loraThumbnailUrl(lora);
    return '<button type="button" class="selected-lora" data-selected-lora="' + i + '">' +
      '<span class="cover-fallback" aria-hidden="true">' + escapeHtml(name.slice(0, 1)) + '</span>' +
      (src ? '<img src="' + escapeHtml(src) + '" alt="" onerror="this.remove()">' : '') +
      '<span class="lc-name">' + escapeHtml(name) + '</span></button>';
  }).join("");
  strip.querySelectorAll("[data-selected-lora]").forEach(button => {
    button.onclick = () => openLoraInfo(Number(button.dataset.selectedLora));
  });
}

let mobileLoraSync;
async function syncMobileLoras() {
  if (mobileLoraSync) return mobileLoraSync;
  const applyToken = S.loraApplyToken;
  mobileLoraSync = api("/api/loras/sync", {method: "POST"})
    .then(result => {
      if (applyToken !== S.loraApplyToken) return;
      if (!result.ok) throw new Error(result.error);
      if (acceptResources(result.resources)) renderLoras(result.resources.loras || []);
      for (const item of S.loras) item.active = item.selected && item.in_webui;
      syncAllPromptTriggers();
      drawLoras();
      if (!$("loraModal").hidden && !S.loraMode) renderLoraGrid();
      if (S.loras.some(item => item.selected && !item.active)) toast(uiText("所选 LoRA 尚未装载"), "err");
    })
    .catch(error => toast(uiText("LoRA 装载失败：{reason}", {reason: uiError(error)}), "err"))
    .finally(() => { mobileLoraSync = null; });
  return mobileLoraSync;
}

function mobileLorasReady() {
  if (!document.documentElement.classList.contains("mobile")) return true;
  if (!S.loras.some(item => item.selected && !item.active)) return true;
  toast(uiText(mobileLoraSync ? "正在装载 LoRA，请稍候" : "所选 LoRA 尚未装载"), "err");
  return false;
}

function setLoraSelected(lora, selected) {
  ++S.loraApplyToken;
  lora.selected = selected;
  const mobile = document.documentElement.classList.contains("mobile");
  if (mobile || !selected) {
    lora.active = selected && !!lora.in_webui;
    syncAllPromptTriggers();
  }
  drawLoras();
  if (mobile && selected && !lora.in_webui) syncMobileLoras();
}

function drawLoras() {
  renderSelectedLoraStrip();
  // Put recently installed entries first while keeping the original order of others, since these are watched most during generation; only display order changes while data-i stays the real index in S.loras so event binding stays correct.
  const order = S.loras.map((l, i) => ({ l, i }))
    .sort((a, b) => (b.l.active ? 1 : 0) - (a.l.active ? 1 : 0));
  // On phones list only checked or in-use LoRAs by default to avoid a long name list pushing parameters off-screen; use the full-screen Choose LoRA dialog or Show all to see everything.
  const mobile = document.documentElement.classList.contains("mobile");
  const rows = mobile && !S.loraExpandAll
    ? order.filter(({ l }) => l.selected || l.active)
    : order;
  const empty = S.loras.length && mobile && !S.loraExpandAll
    ? `<p class="hint">尚未选择 LoRA。</p>`
    : `<p class="hint">未找到 LoRA</p>`;
  $("loraList").innerHTML = rows.length
    ? rows.map(({ l, i }) => {
      const variants = l.variants || [];
      const picker = variants.length > 1
        ? `<select data-act="v" class="lora-variant">${variants.map((v) => `
            <option value="${escapeHtml(v.name)}" ${v.name === l.name ? "selected" : ""}>${
              v.epoch ? "ep" + v.epoch : "原始"}${v.final ? " · final" : ""}${
              v.in_webui ? "" : " · 未导入"}</option>`).join("")}</select>`
        : "";
      const outfits = loraOutfits(l);
      const outfitPicker = outfits.length > 1
        ? `<select data-act="g" class="lora-group lora-outfit" title="切换作者分块会先清掉上一块，只写基础固定输入 + 当前分块">${ 
            outfits.map((o) => `<option value="${escapeHtml(o.id)}" ${
              o.id === l.group ? "selected" : ""}>${escapeHtml(o.label)}</option>`).join("")}</select>`
        : "";
      const state = l.active ? "使用中" : (l.in_webui ? "已导入" : "需同步到 A1111");
      const fam = l.family || l.declared_family || "";
      const badge = fam
        ? ` <span class="badge-fam ${familyMark(fam)}">${
          escapeHtml(familyText(fam, l.base_model))}</span>`
        : "";
      return `
      <div class="lora ${l.selected ? "sel" : ""} ${l.active ? "on" : ""}" data-i="${i}">
        <input type="checkbox" ${l.selected ? "checked" : ""} data-act="sel">
        <div>
          <div class="lora-name">${escapeHtml(l.base || l.name)}${badge}</div>
          <div class="lora-size">${l.size_mb} MB · ${state}</div>
          ${loraWeightInputs(l)}
          ${outfitPicker}
          ${picker}
        </div>
      </div>`;
    }).join("")
    : empty;

  $("loraList").querySelectorAll(".lora").forEach((row) => {
    const i = Number(row.dataset.i);
    const box = row.querySelector('[data-act="sel"]');
    if (box) {
      box.addEventListener("change", (e) => {
        setLoraSelected(S.loras[i], e.target.checked);
        if (!$("loraModal").hidden && !S.loraMode) renderLoraGrid();
      });
    }
    bindLoraWeightInputs(row, i);
    const picker = row.querySelector('[data-act="v"]');
    if (picker) {
      picker.addEventListener("change", (e) => setLoraVariant(i, e.target.value));
    }
    const outfit = row.querySelector('[data-act="g"]');
    if (outfit) {
      outfit.addEventListener("change", (e) => setLoraOutfit(i, e.target.value));
    }
  });
  updateLoraBar();
}

/* Trigger words. */

// The server splits character LoRA trigger words into base_triggers such as Izumi Hiyori, which every outfit needs, and outfits with id, token, label, tags, and prompt, where ids are unique within the group; old backends without these fields fall back to groups for compatibility.
function loraGroups(l) {
  return (l && l.groups) || [];
}

function loraBaseTags(l) {
  if (Array.isArray(l?.fixed_triggers)) {
    return l.fixed_triggers.map(cleanTriggerTag).filter(Boolean);
  }
  return ((l && l.base_triggers) || []).map(cleanTriggerTag).filter(Boolean);
}

function localizedText(message, fields = {}) {
  const translator = globalThis.SDLanguage?.t;
  const template = translator ? translator(message) : String(message || "");
  return String(template).replace(/\{(\w+)\}/g, (match, key) =>
    Object.hasOwn(fields, key) ? String(fields[key]) : match);
}

function blockLabel(number) {
  return localizedText("分块 {number}", {number});
}

function loraOutfits(l) {
  // The new backend generates blocks from author text with numbering fixed from 1; no outfit semantics are inferred here.
  const keepUserLabel = l?.group_source === "user"
    || l?.trigger_mode === "manual"
    || l?.trigger_mode === "structured";
  if (Array.isArray(l?.blocks)) {
    const savedLabels = new Map(
      (Array.isArray(l?.outfits) ? l.outfits : [])
        .filter((outfit) => !outfit.is_base && outfit.id !== "__base__")
        .map((outfit) => [outfit.id, String(outfit.label || "").trim()]),
    );
    return l.blocks.map((block, index) => ({
      ...block,
      label: keepUserLabel && savedLabels.get(block.id)
        ? savedLabels.get(block.id)
        : blockLabel(index + 1),
      order: index + 1,
    }));
  }
  // Keep reading legacy outfits for older backends and fall back to selectedTriggerTags when absent.
  let version = 0;
  return (Array.isArray(l?.outfits) ? l.outfits : []).map((outfit) => {
    const isBase = outfit.is_base || outfit.id === "__base__";
    if (!isBase) version += 1;
    return {
      ...outfit,
      label: isBase
        ? "version 0 · 角色基础"
        : keepUserLabel && String(outfit.label || "").trim()
          ? String(outfit.label).trim()
          : `version ${version}`,
    };
  });
}

// Manual group text format has a group name on its own line followed by the group prompt lines separated by commas; only parse the format, while the backend validates empty names, empty groups, and duplicates before overwriting old data.
function parseManualGroupsText(text) {
  const groups = [];
  let cur = null;
  String(text || "").split(/\r?\n/).forEach((raw) => {
    const line = raw.trim();
    if (!line) return;
    const head = line.match(/^\[(.+?)\]$/);
    if (head) {
      cur = { name: head[1].trim(), prompt: "" };
      groups.push(cur);
      return;
    }
    if (!cur) throw new Error("每组前先写一行 [组名]");
    cur.prompt = cur.prompt ? `${cur.prompt}, ${line}` : line;
  });
  const seen = new Set();
  groups.forEach((g) => {
    if (!g.name) throw new Error("组名不能为空");
    const key = g.name.toLowerCase();
    if (seen.has(key)) throw new Error(`组名重复：${g.name}`);
    seen.add(key);
    if (!g.prompt.trim()) throw new Error(`组「${g.name}」没有提示词`);
  });
  if (!groups.length) throw new Error("至少写一组手工分组");
  return groups.map((g) => ({ name: g.name, prompt: g.prompt }));
}

function manualGroupsText(l) {
  return loraOutfits(l).filter((o) => !o.is_base).map((o) => `[${o.label}]\n${(o.tags || []).join(", ")}`).join("\n\n");
}


// Currently selected outfit, defaulting to index 0 for new choices while preserving stored outfit IDs; write the ID back to S so activeLoras and reuse parameters see the same value.
function selectedOutfit(l) {
  const outfits = loraOutfits(l);
  let hit = outfits.find((o) => o.id === l.group);
  if (!hit) {
    hit = outfits[0];
    if (hit) l.group = hit.id;
  }
  return hit;
}

// Prompt trigger words equal character base words plus the current outfit only, never the whole l.triggers collection, which was the root cause of hiyori and kano outfit bleed.
function cleanTriggerTag(tag) {
  return String(tag || "").replace(/\s+/g, " ").trim();
}

function selectedTriggerTags(l) {
  if (Array.isArray(l?.blocks)) {
    const fixed = loraBaseTags(l);
    const block = selectedOutfit(l);
    const tags = [...fixed, ...((block && block.tags) || [])];
    return [...new Set(tags.map(cleanTriggerTag).filter(Boolean))];
  }
  // Write raw ungrouped trigger words and the old ungrouped list as a whole, and never force them into groups.
  if (l?.group_status === "ungrouped" || l?.group_status === "raw") {
    return [...new Set((l.triggers || []).map(cleanTriggerTag).filter(Boolean))];
  }
  const base = loraBaseTags(l);
  const outfits = loraOutfits(l);
  // Old backend (no base_triggers or outfits) keeps the 1.1.6 whole-write behavior so character words are not lost to only the first group; after restarting to 1.1.7 it automatically uses the new split.
  if (!Array.isArray(l?.outfits) && !l?.base_triggers) {
    return (l.triggers || []).map(cleanTriggerTag).filter(Boolean);
  }
  const outfit = selectedOutfit(l);
  const tags = [...base, ...((outfit && outfit.tags) || [])];
  return [...new Set(tags.map(cleanTriggerTag).filter(Boolean))];
}

// Track grouping source and confidence so inferred tags are not called author-named and pending raw lines stay visible.
function loraGroupNote(l) {
  if (Array.isArray(l?.blocks)) {
    const current = selectedOutfit(l);
    return localizedText(
      "作者原始分块：基础固定输入 + {count} 个单选分块（当前：{current}）",
      {count: l.blocks.length, current: current?.label || ""},
    );
  }
  const status = (l && l.group_status) || "";
  if (status === "ungrouped") {
    return "未找到作者明确分行结构，使用原始触发词（不分组）";
  }
  if (status === "raw") {
    return "原始触发词（不分组）：整份写入，不做衣装切换";
  }
  if (status === "manual" || status === "structured") {
    return "按衣装分组：角色基础词 + 当前所选衣装";
  }
  if (status === "author_structure") {
    return "按作者 trainedWords 明确分行：首行人物基础，其余每行一套衣装";
  }
  if (status === "author_parsed") {
    return "按作者 description 的明确标题 / 分行分组";
  }
  if (status === "self_contained") {
    return "每行自带独立 token，整行作为一套，互斥不叠加";
  }
  const warnings = (l && l.group_warnings) || [];
  return warnings.length ? String(warnings[0]) : "";
}

// Card and list summary shows base words plus N outfits instead of expanding dozens of outfit words.
function loraTriggerSummary(l) {
  if (Array.isArray(l?.blocks)) {
    const fixed = loraBaseTags(l);
    const current = selectedOutfit(l);
    return localizedText(
      "固定输入：{fixed}；分块 {count} 个（当前 {current}）",
      {
        fixed: fixed.length ? fixed.join(", ") : localizedText("未设置"),
        count: l.blocks.length,
        current: current?.order || "",
      },
    );
  }
  const base = loraBaseTags(l);
  const outfits = loraOutfits(l);
  if (!base.length && !outfits.length) return (l.triggers || []).join(", ");
  const current = selectedOutfit(l);
  const parts = [];
  if (base.length) parts.push(`基础：${base.join(", ")}`);
  if (outfits.length) {
    const count = outfits.filter((o) => !o.is_base).length;
    parts.push(`衣装 ${count} 套${current ? `（当前：${current.label}）` : ""}`);
  }
  return parts.join("；");
}

// All tags across LoRAs: remove these from the prompt before writing the selected outfit, splitting by comma because one trigger line may itself be a comma-separated sentence and whole-string comparisons would fail and cause repeated buildup.
function managedTriggerTags() {
  const managed = new Set();
  S.loras.forEach((l) => {
    // Base words plus current outfits must count as managed, otherwise when the server gives only outfits with empty groups, switching outfits cannot remove old words; groups and triggers remain fallback for old backends.
    loraBaseTags(l).forEach((t) => managed.add(String(t).trim()));
    ((l && l.base_triggers_auto) || []).forEach((t) => managed.add(String(t).trim()));
    loraOutfits(l).forEach((g) => (g.tags || []).forEach((t) => managed.add(String(t).trim())));
    ((l && l.outfits_auto) || []).forEach(
      (g) => (g.tags || []).forEach((t) => managed.add(String(t).trim())));
    loraGroups(l).forEach((g) => (g.tags || []).forEach((t) => managed.add(String(t).trim())));
    ((l && l.groups_auto) || []).forEach(
      (g) => (g.tags || []).forEach((t) => managed.add(String(t).trim())));
    (l.triggers || []).forEach((t) => String(t).split(",").forEach((x) => {
      const tag = x.trim();
      if (tag) managed.add(tag);
    }));
  });
  return managed;
}


// Custom preset weight remembers the last value per LoRA for the next time, including page reopen and version switch, and defaults to 0.8 when unset.
function savedLoraWeights() {
  try {
    return JSON.parse(localStorage.getItem("loraWeights") || "{}") || {};
  } catch {
    return {};
  }
}

function rememberLoraWeight(base, weight) {
  if (!base) return;
  const map = savedLoraWeights();
  map[base] = weight;
  try {
    localStorage.setItem("loraWeights", JSON.stringify(map));
  } catch { /* If saving fails, do not affect current use. */ }
}

// Persist the LoRA library training category filter in localStorage so the last choice remains on reopen.
function loraWeightValue(lora, key) {
  return key === "weight" ? (lora.unet_weight ?? lora.weight) : (lora[key] ?? lora.weight);
}

function loraWeightInputs(lora, detail = false) {
  const main = loraMainComponent(lora);
  const fields = ["unet", "dit"].includes(loraTrainClass(lora))
    ? [["weight", "总权重"]]
    : [["unet_weight", main], ["te_weight", "TE"]];
  const ids = {weight: "loraInfoWeight", unet_weight: "loraInfoUNet", te_weight: "loraInfoTE"};
  return `<div class="lora-inline-weights">${fields.map(([key, label]) =>
    `<label>${label}<input type="number" ${detail ? `id="${ids[key]}"` : ""} data-weight-key="${key}" value="${loraWeightValue(lora, key)}" min="0" max="2" step="0.05" title="${key === "weight" ? `只训练 ${main}，使用单个权重` : `${label} 独立权重`}">${detail ? `<input type="range" data-weight-key="${key}" value="${loraWeightValue(lora, key)}" min="0" max="2" step="0.05" aria-label="${label}">` : ""}</label>`).join("")}</div>${loraStackInputs(lora, fields)}`;
}

function loraStackInputs(lora, fields) {
  if (S.settings.experimental_lora_stack !== true) return "";
  return `<div class="lora-stack">${(lora.stack || []).map((entry, at) =>
    `<div class="lora-stack-row"><span>${escapeHtml(lora.base || lora.name)}</span>${fields.map(([key, label]) =>
      `<label>${label}<input type="number" data-stack-at="${at}" data-stack-key="${key}" value="${loraWeightValue(entry, key)}" min="0" max="2" step="0.05"></label>`).join("")}<button type="button" class="ghost small" data-stack-remove="${at}" aria-label="移除 ${escapeHtml(lora.base || lora.name)}">×</button></div>`).join("")}<button type="button" class="ghost small" data-stack-add>＋ 添加同名 LoRA</button></div>`;
}

function redrawLoraWeights() {
  drawLoras();
  if (!$("loraModal").hidden) renderLoraGrid();
  const detail = $("loraInfoWeights");
  if (detail && !$("loraInfoModal").hidden) {
    const index = Number(detail.dataset.i);
    detail.innerHTML = loraWeightInputs(S.loras[index], true);
    bindLoraWeightInputs(detail, index);
  }
  ["prompt", "i2iPrompt", "rpPrompt"].forEach((key) => renderPromptProvenance(key));
}

function syncLoraWeightInputs(index) {
  const lora = S.loras[index];
  document.querySelectorAll("#loraList .lora, #loraGrid .lora-card, #loraInfoWeights").forEach((row) => {
    if (Number(row.dataset.i) !== index) return;
    row.querySelectorAll("[data-weight-key]").forEach((input) => {
      input.value = loraWeightValue(lora, input.dataset.weightKey);
    });
  });
}

function bindLoraWeightInputs(row, index) {
  row.querySelectorAll("[data-stack-add]").forEach((button) => { button.onclick = () => {
    const lora = S.loras[index];
    (lora.stack ||= []).push({weight: lora.weight, unet_weight: lora.unet_weight, te_weight: lora.te_weight});
    redrawLoraWeights();
  }; });
  row.querySelectorAll("[data-stack-remove]").forEach((button) => { button.onclick = () => {
    S.loras[index].stack.splice(Number(button.dataset.stackRemove), 1);
    redrawLoraWeights();
  }; });
  row.querySelectorAll("[data-stack-key]").forEach((input) => { input.onchange = () => {
    const value = Number(input.value), key = input.dataset.stackKey;
    const entry = S.loras[index].stack[Number(input.dataset.stackAt)];
    if (input.value.trim() && Number.isFinite(value) && value >= 0 && value <= 2) {
      entry[key] = value;
      if (key === "weight") entry.unet_weight = entry.te_weight = null;
    }
    redrawLoraWeights();
  }; });
  row.querySelectorAll("[data-weight-key]").forEach((input) => {
    if (input.type === "range") {
      const number = input.closest("label")?.querySelector('input[type="number"]');
      input.oninput = () => {
        if (number) number.value = input.value;
        const lora = S.loras[index], key = input.dataset.weightKey;
        const value = Number(input.value);
        if (lora && Number.isFinite(value) && value >= 0 && value <= 2) {
          lora[key] = value;
          if (key === "weight") lora.unet_weight = lora.te_weight = null;
          syncLoraWeightInputs(index);
        }
      };
    }
    input.onchange = () => {
      const lora = S.loras[index], key = input.dataset.weightKey;
      const text = input.value.trim(), value = Number(text);
      if (text === "" || !Number.isFinite(value) || value < 0 || value > 2) {
        input.value = loraWeightValue(lora, key);
        return;
      }
      lora[key] = value;
      if (key === "weight") {
        lora.unet_weight = lora.te_weight = null;
        rememberLoraWeight(lora.base || lora.name, value);
      }
      rememberLoraSplitWeights(lora);
      syncLoraWeightInputs(index);
    };
  });
}

function savedLoraSplitWeights() {
  try { return JSON.parse(localStorage.getItem("loraSplitWeights") || "{}") || {}; }
  catch { return {}; }
}

function rememberLoraSplitWeights(lora) {
  const map = savedLoraSplitWeights();
  map[lora.base || lora.name] = {te_weight: lora.te_weight ?? null, unet_weight: lora.unet_weight ?? null};
  try { localStorage.setItem("loraSplitWeights", JSON.stringify(map)); } catch { /* Still active for this run. */ }
}

function savedLoraClass() {
  try {
    const v = localStorage.getItem("loraClass") || "";
    return Object.prototype.hasOwnProperty.call(LORA_TRAIN_LABELS, v) || v === "" || v === "favorite"
      ? v : "";
  } catch {
    return "";
  }
}

function rememberLoraClass(value) {
  try {
    localStorage.setItem("loraClass", value || "");
  } catch { /* Failure to save does not affect this use. */ }
}

// Recompute prompt triggers from installed LoRAs so each LoRA writes only its currently selected group and do not call it during checking, then sync installed LoRA triggers into the prompt box where an omitted target means the generation page box and i2iPrompt means the img2img box, since img2img LoRA selection should carry triggers too.
function splitPromptParts(text) {
  return splitNegativeTerms(text);
}

function promptTermKey(text) {
  return promptTermBase(text).toLowerCase();
}

// Strip only complete emphasis wrappers; escaped parentheses and parentheses inside a tag remain part of the original word.
function promptTermGroup(text) {
  const value = String(text || "").trim(), stack = [];
  const open = value[0], close = open === "(" ? ")" : open === "[" ? "]" : "";
  if (!close || !value.endsWith(close)) return null;
  for (let i = 0; i < value.length; i++) {
    const c = value[i];
    if (c === "\\") { i++; continue; }
    if (c === "(" || c === "[") stack.push(c === "(" ? ")" : "]");
    else if (c === ")" || c === "]") {
      if (stack.pop() !== c || (!stack.length && i !== value.length - 1)) return null;
    }
  }
  if (stack.length) return null;
  let body = value.slice(1, -1), suffix = "";
  if (open === "(") {
    const weight = body.match(/(:\s*[+-]?(?:\d+(?:\.\d*)?|\.\d+)\s*)$/);
    if (weight) { suffix = weight[1]; body = body.slice(0, -suffix.length); }
  }
  // [a:b:0.5] and [a|b] are scheduling or alternation syntax, not splittable emphasis groups.
  let depth = 0;
  for (let i = 0; i < body.length; i++) {
    const c = body[i];
    if (c === "\\") { i++; continue; }
    if (c === "(" || c === "[") depth++;
    else if (c === ")" || c === "]") depth--;
    else if (!depth && (c === ":" || c === "|")) return null;
  }
  return { open, close, body, suffix };
}

function promptTermBase(text) {
  let value = String(text || "").trim(), group;
  while ((group = promptTermGroup(value))) value = group.body.trim();
  return value;
}

// Escaping changes for literal parentheses affect only trigger matching while preserving original prompt text.
function promptTriggerKey(text) {
  return promptTermKey(text).replace(/\\([()])/g, "$1");
}

function promptTriggerLeaves(text) {
  return splitPromptParts(text).flatMap((term) => {
    const group = promptTermGroup(term);
    return group ? promptTriggerLeaves(group.body) : [term];
  });
}

// Withdraw leaf tags by ownership count, rebuild original emphasis groups that still have content, and keep group weights.
function removePromptTriggerParts(text, counts) {
  return splitPromptParts(text).flatMap((term) => {
    const group = promptTermGroup(term);
    if (group) {
      const rest = removePromptTriggerParts(group.body, counts);
      if (!rest.length) return [];
      if (rest.join(", ") === splitPromptParts(group.body).join(", ")) return [term];
      return [`${group.open}${rest.join(", ")}${group.suffix}${group.close}`];
    }
    const key = promptTriggerKey(term), left = counts.get(key) || 0;
    if (left) { counts.set(key, left - 1); return []; }
    return [term];
  });
}

function promptEditorState(key = "prompt") {
  const text = $(key)?.value || "";
  const present = new Set([...splitPromptParts(text), ...promptTriggerLeaves(text)].map(promptTermKey));
  const triggersPresent = new Set(promptTriggerLeaves(text).map(promptTriggerKey));
  const groups = customGroupsFor(key, present).map((group) => ({
    ...group,
    components: group.components.filter((part) => present.has(part)),
    owned: group.owned.filter((part) => present.has(part)),
  })).filter((group) => group.owned.length);
  return { version: 3,
    auto_triggers: (S.autoTriggers[key] || []).flatMap(promptTriggerLeaves).filter((term) => triggersPresent.has(promptTriggerKey(term))),
    sentences: [...(S.sentenceTerms?.[key] || [])].filter((term) => present.has(term)),
    combos: [...S.comboTags.entries()].filter(([term]) => present.has(term)),
    custom_groups: groups,
  };
}
function restorePromptEditor(row, key = "prompt") {
  const saved = typeof row.prompt_editor === "string" ? safeJson(row.prompt_editor) : row.prompt_editor;
  S.sentenceTerms ||= {};
  S.sentenceTerms[key] = new Set(Array.isArray(saved?.sentences) ? saved.sentences.map(promptTermKey) : []);
  S.comboTags = new Map(Array.isArray(saved?.combos) ? saved.combos : []);
  S.customGroups ||= { prompt: [], i2iPrompt: [], rpPrompt: [] };
  S.customGroups[key] = Array.isArray(saved?.custom_groups)
    ? saved.custom_groups.map(customGroupRecord).filter(Boolean)
    : [];
}
function markSentence(text, isSentence = true) {
  const key = S.libraryTarget || "prompt";
  S.sentenceTerms ||= {};
  S.sentenceTerms[key] ||= new Set();
  splitPromptParts(text).forEach((term) => {
    if (isSentence) S.sentenceTerms[key].add(promptTermKey(term));
    else S.sentenceTerms[key].delete(promptTermKey(term));
  });
}

// Register existing system triggers in history images as auto so outfit switches remove only those, leaving user-written terms untouched.
function adoptAutoTriggers(target, prompt, editor) {
  const key = target === "i2iPrompt" ? "i2iPrompt"
    : target === "rpPrompt" ? "rpPrompt" : "prompt";
  const wanted = new Set();
  const present = new Set(promptTriggerLeaves(prompt).map(promptTriggerKey));
  const saved = typeof editor === "string" ? safeJson(editor) : editor;
  if (Array.isArray(saved?.auto_triggers)) {
    S.autoTriggers[key] = saved.auto_triggers.flatMap(promptTriggerLeaves).filter((term) => present.has(promptTriggerKey(term)));
    return;
  }
  S.loras.filter((l) => l.active).forEach((l) => {
    selectedTriggerTags(l).flatMap(promptTriggerLeaves).forEach((t) => wanted.add(promptTriggerKey(t)));
    // Old records may have a new outfit ID while still carrying previous outfit words, so accept only a fully matching set or one containing a dedicated trigger token and never guess user-written content from scattered clothing words.
    loraOutfits(l).filter((o) => !o.is_base).forEach((o) => {
      const tags = (o.tags || []).flatMap(promptTriggerLeaves);
      const token = String(o.token || "");
      const anchored = /[_A-Z0-9]/.test(token) && present.has(promptTriggerKey(token));
      if (anchored || (tags.length > 1 && tags.every((t) => present.has(promptTriggerKey(t))))) {
        tags.forEach((t) => wanted.add(promptTriggerKey(t)));
      }
    });
  });
  S.autoTriggers[key] = promptTriggerLeaves(prompt).filter((p) => wanted.has(promptTriggerKey(p)));
}

function syncPromptTriggers(target) {
  const key = target === "i2iPrompt" ? "i2iPrompt"
    : target === "rpPrompt" ? "rpPrompt" : "prompt";
  const box = key === "i2iPrompt" ? $("i2iPrompt")
    : key === "rpPrompt" ? $("rpPrompt") : $("prompt");
  if (!box) return;                    // Do not hard-error when an old page meets a new script.

  // Remove only words actually written by this function last time (by count), preserving user-typed words in place.
  const previous = new Map();
  (S.autoTriggers[key] || []).flatMap(promptTriggerLeaves).forEach((term) => {
    const norm = promptTriggerKey(term);
    if (norm) previous.set(norm, (previous.get(norm) || 0) + 1);
  });
  const rest = removePromptTriggerParts(box.value, previous);

  const wanted = [];
  S.loras.filter((l) => l.active).forEach((l) => {
    selectedTriggerTags(l).forEach((t) => {
      const term = String(t).trim();
      if (term && !wanted.some((x) => promptTriggerKey(x) === promptTriggerKey(term))) wanted.push(term);
    });
  });
  const existing = new Set(rest.flatMap(promptTriggerLeaves).map(promptTriggerKey));
  const inserted = [];
  wanted.forEach((term) => {
    // Keep same-form terms already in the user box as user content without duplicating or registering them as auto.
    const missing = removePromptTriggerParts(term, new Map([...existing].map((key) => [key, 1])));
    inserted.push(...missing);
    missing.flatMap(promptTriggerLeaves).forEach((part) => existing.add(promptTriggerKey(part)));
  });
  box.value = [...rest, ...inserted].join(", ");
  // Trigger-word source data may split one bracket group into several comma fragments, so re-parse sources by the final contiguous prompt text to avoid deleting a whole span with a half key and duplicating a layer on each click.
  S.autoTriggers[key] = promptTriggerLeaves(inserted.join(", "));
  // Append triggers to the end then apply unified ordering of trigger, custom, and lexicon terms while leaving manually written terms such as quality prefixes in place; see sortPromptTerms().
  sortPromptTerms(box);
  renderPromptProvenance(key);
}

function syncAllPromptTriggers() {
  ["prompt", "i2iPrompt", "rpPrompt"].forEach(syncPromptTriggers);
}

function updateLoraBar() {
  const sel = S.loras.filter((l) => l.selected).length;
  const act = S.loras.filter((l) => l.active).length;
  const need = S.loras.filter((l) => l.selected && !l.in_webui).length;
  // Warn before Generate when LoRAs have different generations because A1111 does not error and only applies half the weights.
  const cur = $("model").value ? lineageOf($("model").value) : "";
  const clash = cur
    ? S.loras.filter((l) => l.active
      && (l.family || l.declared_family)
      && (l.family || l.declared_family) !== cur)
    : [];
  $("btnClearLoras").hidden = sel === 0 && act === 0;
  $("btnApplyLoras").disabled = sel === 0;
  $("btnApplyLoras").textContent = sel ? `确认使用 ${sel} 个` : "确认使用";
  const parts = [];
  if (act) parts.push(`使用中 ${act} 个`);
  const extra = activeLoras().length - act;
  if (extra > 0) parts.push(`另有 ${extra} 份叠加`);
  if (need) parts.push(`待导入 ${need} 个`);
  if (clash.length) parts.push(`⚠ ${clash.length} 个与当前底模不同代`);
  $("loraStatus").textContent = parts.join(" · ");
  $("loraStatus").title = clash.length
    ? `${clash.map((l) => l.base || l.name).join("\n")}\n\n`
      + `当前底模 ${$("model").value} 和它们不是同一代：A1111 只会套上一部分权重，`
      + `触发词也会失效（控制台不报错）。换成同代的底模或 LoRA。`
    : "";
  // Mobile Expand All and Collapse: omit the row when there is no LoRA to expand.
  const toggle = $("btnLoraToggle");
  if (toggle) {
    toggle.hidden = !document.documentElement.classList.contains("mobile") || !S.loras.length;
    toggle.textContent = S.loraExpandAll ? "收起列表" : `展开全部（${S.loras.length} 个）`;
  }
  // Refresh the img2img panel which-LoRA-will-be-attached line too since both share S.loras; the same applies to the inpaint panel added 2026-10-03.
  if (window.SDRepaint && SDRepaint.refreshLoras) SDRepaint.refreshLoras();
  // Sync trigger tags to the img2img prompt box too so both boxes update when LoRA state changes.
  syncPromptTriggers("i2iPrompt");
  syncPromptTriggers("rpPrompt");
}

/* LoRA library with card previews. */

/* Training category is inferred by the backend from safetensors keys: lora_unet_* means the main generator, lora_te1_* or lora_te_* means text encoder, both means main plus TE, and unrecognized formats or missing train_target fall into Unknown. */
const LORA_TRAIN_LABELS = {
  unet: "UNet", dit: "DiT", both: "UNet+TE", dit_both: "DiT+TE", none: "未识别"
};
// Typing unet or te in the search box must find them because category names are English abbreviations and Chinese labels do not participate in matching.
const LORA_TRAIN_WORDS = {
  unet: "unet sdxl", dit: "dit anima",
  both: "unet te both sdxl", dit_both: "dit te both anima", none: ""
};
const LORA_TRAIN_TIPS = {
  unet: "只训了 UNet（画风 / 画面那半）：触发词认不出来也照样出画面效果",
  dit: "只训了 Anima 的 DiT（画风 / 画面那半）：触发词认不出来也照样出画面效果",
  both: "UNet 和文本编码器都训了",
  dit_both: "Anima 的 DiT 和文本编码器都训了",
  none: "从权重键名认不出训的是哪一半（LyCORIS / 老格式等）",
};

function loraMainComponent(l) {
  const family = String(l?.family || l?.declared_family || "").toLowerCase();
  const baseModel = String(l?.base_model || "").toLowerCase();
  if (family === "moss_image") return "DiT";
  if (baseModel) return /anima|moss[-_ ]image/.test(baseModel) ? "DiT" : "UNet";
  return family === "anima" ? "DiT" : "UNet";
}

function loraTrainClass(l) {
  const t = String(l?.train_target || "").toLowerCase();
  const anima = loraMainComponent(l) === "DiT";
  if (t === "te") return "none";
  if (t === "unet") return anima ? "dit" : "unet";
  if (t === "both") return anima ? "dit_both" : "both";
  return "none";
}

// A card matches when it meets the current search term and category; favorites are an independent cross-training-layer category, search recognizes names, trigger words, and training category abbreviations such as unet or te, query is already lowercase, and download titles, actual filenames, and same-group snapshots are searchable while exact substring matching on triggers is preserved.
function matchesLoraTitle(l, query) {
  const compact = s => String(s || "").normalize("NFKC").toLowerCase().replace(/[\s_().-]+/g, "");
  const key = compact(query);
  return !!key && [l.base, l.name, ...(l.variants || []).flatMap(v => [v.name, v.source_title])]
    .some(title => compact(title).includes(key));
}

function loraMatchesFilter(l, query, cls) {
  if (cls === "favorite" && !l.favorite) return false;
  if (cls && cls !== "favorite" && loraTrainClass(l) !== cls) return false;
  if (!query) return true;
  const haystack = `${l.base || ""} ${l.name || ""} ${(l.triggers || []).join(" ")} ${
    loraBaseTags(l).join(" ")} ${
    loraOutfits(l).map((g) => `${g.label} ${g.prompt || (g.tags || []).join(" ")}`).join(" ")} ${
    loraGroups(l).map((g) => g.token).join(" ")} ${LORA_TRAIN_WORDS[loraTrainClass(l)] || ""}`;
  return haystack.toLowerCase().includes(query) || matchesLoraTitle(l, query);
}

// Category button counts and highlight redraw whenever the list changes, since LoRA is scanned asynchronously.
function renderLoraFilters() {
  const counts = {
    "": S.loras.length, favorite: 0, unet: 0, dit: 0,
    both: 0, dit_both: 0, none: 0,
  };
  S.loras.forEach((l) => {
    if (l.favorite) counts.favorite += 1;
    counts[loraTrainClass(l)] += 1;
  });
  $("loraFilters").querySelectorAll("[data-loraclass]").forEach((btn) => {
    const key = btn.dataset.loraclass || "";
    const n = counts[key] || 0;
    btn.classList.toggle("active", key === (S.loraClass || ""));
    if (key) btn.hidden = false;
    const num = btn.querySelector(".n");
    if (num) num.textContent = n;
  });
}

function resetLoraScroll() {
  const grid = $("loraGrid");
  if (grid) grid.scrollTop = 0;
  const modal = $("loraModal");
  const body = modal?.querySelector(".lora-body");
  if (body) body.scrollTop = 0;
  if (modal?.classList.contains("lora-create-tab-mode") && $("createDrawerContent")) {
    $("createDrawerContent").scrollTop = 0;
  }
  if (modal?.classList.contains("lora-page-mode")) window.scrollTo(0, 0);
}

function openLoraLibraryPage() {
  closeLoraCreateTab();
  const modal = $("loraModal");
  modal.hidden = false;
  modal.classList.add("lora-page-mode");
  $("btnOnlineToggle").hidden = false;
  if (!S.loraMode) toggleOnlineBar();
  else updateOnlineHint();
  resetLoraScroll();
  requestAnimationFrame(resetLoraScroll);
}

function closeLoraLibraryPage() {
  const modal = $("loraModal");
  if (!modal.classList.contains("lora-page-mode")) return;
  resetOnlineSearch();
  resetLoraScroll();
  // After the home page has slid out, submit hidden state under a transition-disabled page mode before removing the mode class so WebView does not replay the modal exit.
  modal.hidden = true;
  void modal.offsetWidth;
  modal.classList.remove("lora-page-mode");
  $("btnOnlineToggle").hidden = true;
  setLoraMode(false);
}

function resetOnlineSearch() {
  S.onlineRequest?.abort();
  S.onlineToken += 1;
  S.onlineRequest = null;
  S.onlineFilters = null;
  S.onlineItems = [];
  S.onlineLoaded = false;
  S.onlineFailed = false;
  S.onlineQuery = "";
  S.onlineCursor = "";
  S.onlineLoadingMore = false;
  cancelAnimationFrame(S.onlineAutoFillFrame);
  $("onlineQuery").value = "";
  $("btnOnlineGo").disabled = false;
  $("btnOnlineGo").textContent = "搜索";
  updateOnlineLoraWatermark();
}

const loraModalHome = document.createComment("loraModal");

function openLoraCreateTab() {
  closeLoraLibraryPage();
  const modal = $("loraModal");
  if (modal.classList.contains("lora-create-tab-mode")) return;
  modal.hidden = false;
  modal.classList.remove("lora-page-mode");
  modal.classList.add("lora-create-tab-mode");
  modal.before(loraModalHome);
  $("createDrawerContent").append(modal);
  $("btnOnlineToggle").hidden = true;
  $("loraOnlineBar").hidden = true;
  setLoraMode(false);
  S.loraClass = savedLoraClass();
  renderLoraGrid(true);
  requestAnimationFrame(resetLoraScroll);
}

function closeLoraCreateTab() {
  const modal = $("loraModal");
  if (!modal?.classList.contains("lora-create-tab-mode")) return;
  resetLoraScroll();
  modal.hidden = true;
  modal.classList.remove("lora-create-tab-mode");
  loraModalHome.replaceWith(modal);
  $("btnOnlineToggle").hidden = true;
  setLoraMode(false);
}

window.SDLoraLibraryPage = {
  enter: openLoraLibraryPage,
  leave: closeLoraLibraryPage,
  enterCreateTab: openLoraCreateTab,
  leaveCreateTab: closeLoraCreateTab,
};

function openLoraGallery() {
  if (window.SDStudio?.isCreateOpen?.() && !document.documentElement.dataset.editor) {
    window.SDStudio.showCreateSection("lora");
    return;
  }
  closeLoraLibraryPage();
  closeLoraCreateTab();
  $("loraModal").hidden = false;
  $("loraModal").classList.remove("lora-page-mode");
  $("btnOnlineToggle").hidden = true;
  armModalHistory();
  // Always return to local mode on open because online search is now entered only from the external LoRA page and the generator selector handles local installed LoRAs; the previous online search bar stays closed.
  $("loraOnlineBar").hidden = true;
  setLoraMode(false);
  S.loraClass = savedLoraClass();
  renderLoraGrid(true);
  requestAnimationFrame(resetLoraScroll);
  $("loraSearch").focus();
}

// Local and online modes swap action buttons; Confirm Use has no meaning online because it installs a local LoRA.
function setLoraMode(online) {
  closeLoraInfo();
  if (!online && S.loraMode) resetOnlineSearch();
  if (!online) window.SDOnlineCovers?.clear($("loraGrid"));
  window.SDLoraCache?.setOnlineMode(online);
  const changed = S.loraMode !== !!online;
  S.loraMode = !!online;
  $("btnLoraApply").hidden = online;
  $("btnOnlineToggle").textContent = online ? "返回本地" : "在线搜索";
  $("loraModal").classList.toggle("online-mode", online);
  $("loraSearch").hidden = online;
  if ($("loraFilterDetails")) $("loraFilterDetails").hidden = online;
  $("loraFilters").hidden = online;          // Category filters the local library while online results lack this field.
  $("loraGrid").dataset.mode = online ? "online" : "local";
  if (changed) resetLoraScroll();
  $("loraGridCount").textContent = "";
  $("loraFootHint").textContent = online
    ? "点单张卡上的「下载」加入任务列表。"
    : document.documentElement.classList.contains("mobile")
      ? "选择 LoRA 后自动装载，可在详情调整权重和衣装。"
      : "点卡片勾选，选好后点「确认使用」。可在详情调整权重和衣装。";
  updateOnlineLoraWatermark();
}

function afterOverlayExit(modal, cleanup) {
  const motion = modal.getAnimations?.().find(animation => animation.transitionProperty === "display");
  if (!motion) {
    cleanup();
    return;
  }
  motion.finished.then(cleanup, cleanup);
}

function hideModalWithCleanup(modal, cleanup) {
  modal.hidden = true;
  afterOverlayExit(modal, () => { if (modal.hidden) cleanup(); });
}

function closeLoraCoverImage() {
  const image = $("loraImage");
  image.onload = null;
  image.onerror = null;
  hideModalWithCleanup($("loraImageModal"), () => image.removeAttribute("src"));
}

function openLoraCoverImage(lora) {
  const image = $("loraImage"), frame = $("loraImageFrame"), modal = $("loraImageModal");
  let scale = 1;
  const resize = (value) => {
    if (!image.naturalWidth) return;
    scale = Math.max(0.05, Math.min(8, value));
    image.style.width = `${image.naturalWidth * scale}px`;
    image.style.height = `${image.naturalHeight * scale}px`;
    $("loraImageStatus").textContent = `${image.naturalWidth} × ${image.naturalHeight} · ${Math.round(scale * 100)}%`;
  };
  const fit = () => resize(Math.min(1, frame.clientWidth / image.naturalWidth, frame.clientHeight / image.naturalHeight));
  modal.hidden = false;
  $("loraImageStatus").textContent = "原图加载中…";
  image.style.width = ""; image.style.height = "";
  image.onload = fit;
  image.onerror = () => {
    image.onerror = null;
    image.onload = () => {
      fit();
      $("loraImageStatus").textContent += " · 当前为缩略图，原图未保存或尚未缓存";
    };
    image.src = `/api/lora/cover?name=${encodeURIComponent(lora.base || lora.name)}&v=${lora.cover_ver || 0}`;
  };
  $("loraImageIn").onclick = () => resize(scale * 1.5);
  $("loraImageOut").onclick = () => resize(scale / 1.5);
  $("loraImageFit").onclick = fit;
  image.ondblclick = () => scale < 0.99 ? resize(1) : fit();
  modal.querySelectorAll("[data-lora-image-close]").forEach((el) => { el.onclick = closeLoraCoverImage; });
  image.src = `/api/lora/cover?name=${encodeURIComponent(lora.base || lora.name)}&original=1&v=${lora.cover_ver || 0}`;
}

function closeLoraInfo() {
  hideModalWithCleanup($("loraInfoModal"), () => {
    $("loraInfoContent").after($("loraInfoWeights"));
    $("loraInfoContent").replaceChildren();
  });
}

function openLoraInfo(index) {
  const lora = S.loras[index];
  if (!lora) return closeLoraInfo();
  const modal = $("loraInfoModal");
  const nextKey = lora.base || lora.name;
  const resetScroll = modal.hidden || modal.dataset.key !== nextKey;
  modal.dataset.i = index;
  modal.dataset.key = nextKey;
  const mobile = document.documentElement.classList.contains("mobile");
  modal.classList.toggle("detail-subdrawer", mobile);
  $("loraInfoTitle").textContent = mobile ? "LoRA" : (lora.base || lora.name);
  const template = document.createElement("template");
  template.innerHTML = localLoraCardHtml(lora, index).trim();
  const card = template.content.firstElementChild;
  card.querySelectorAll(".lora-inline-weights, .lora-stack").forEach((node) => node.remove());
  card.querySelectorAll("details").forEach((el) => { el.open = true; });
  const triggerLine = card.querySelector(".lc-trig");
  const tags = selectedTriggerTags(lora);
  if (triggerLine && tags.length) triggerLine.textContent = `当前触发词：${tags.join(", ")}`;
  const outfit = card.querySelector('select[data-act="g"]');
  if (outfit) {
    const choices = document.createElement("details");
    choices.className = "outfit-choices";
    const summary = document.createElement("summary");
    summary.textContent = outfit.selectedOptions[0]?.textContent || "选择分块";
    const list = document.createElement("div");
    list.className = "outfit-choice-list";
    for (const option of outfit.options) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = option.textContent;
      button.setAttribute("aria-pressed", String(option.selected));
      button.onclick = () => setLoraOutfit(index, option.value);
      list.append(button);
    }
    choices.append(summary, list);
    outfit.replaceWith(choices);
  }
  const weights = $("loraInfoWeights");
  if (mobile) {
    const hero = document.createElement("div");
    hero.className = "lora-info-hero";
    const meta = document.createElement("div");
    meta.className = "lora-info-meta";
    meta.append(card.querySelector(".lc-name"), card.querySelector(".lc-meta"), weights);
    hero.append(card.querySelector(".thumb"), meta);
    const body = card.querySelector(".lc-body");
    const triggerTitle = document.createElement("strong");
    triggerTitle.textContent = "触发词";
    const triggers = document.createElement("section");
    triggers.className = "lora-info-triggers";
    triggers.append(triggerTitle, triggerLine);
    if (tags.length) triggerLine.textContent = tags.join(", ");
    body.prepend(triggers);
    card.prepend(hero);
    card.querySelector(".lc-details").open = false;
  }
  $("loraInfoContent").replaceChildren(card);
  $("loraInfoPick").textContent = lora.selected ? "取消选择" : "选择此 LoRA";
  $("loraInfoPick").onclick = () => {
    const current = S.loras.find(item => (item.base || item.name) === (lora.base || lora.name));
    if (!current) return closeLoraInfo();
    setLoraSelected(current, !current.selected);
    if ($("loraModal").classList.contains("lora-create-tab-mode")) closeLoraInfo();
    else $("loraInfoPick").textContent = current.selected ? "取消选择" : "选择此 LoRA";
    renderLoraGrid();
  };
  $("loraInfoFav").textContent = lora.favorite ? "取消收藏" : "收藏";
  $("loraInfoFav").setAttribute("aria-pressed", String(!!lora.favorite));
  $("loraInfoFav").onclick = () => toggleLoraFavorite(index, $("loraInfoFav"));
  $("loraInfoWeights").dataset.i = index;
  $("loraInfoWeights").innerHTML = loraWeightInputs(lora, true);
  bindLoraWeightInputs($("loraInfoWeights"), index);
  bindLocalLoraCards($("loraInfoContent"));
  const cover = card.querySelector(".thumb img");
  if (cover && lora.cover) {
    cover.title = "点击放大原图";
    cover.onclick = () => openLoraCoverImage(lora);
  }
  modal.querySelectorAll("[data-lora-info-close]").forEach((el) => { el.onclick = closeLoraInfo; });
  modal.hidden = false;
  if (resetScroll) {
    const infoBody = modal.querySelector(".lora-info-body");
    if (infoBody) infoBody.scrollTop = 0;
    if ($("loraInfoContent")) $("loraInfoContent").scrollTop = 0;
    requestAnimationFrame(() => {
      if (infoBody) infoBody.scrollTop = 0;
      if ($("loraInfoContent")) $("loraInfoContent").scrollTop = 0;
    });
  }
}

function localLoraCardHtml(l, i) {
  const variants = l.variants || [];
  const picker = variants.length > 1
    ? `<select data-act="v">${variants.map((v) => `
        <option value="${escapeHtml(v.name)}" ${v.name === l.name ? "selected" : ""}>${
          v.epoch ? "ep" + v.epoch : "原始"}${v.final ? " · final" : ""}${
          v.in_webui ? "" : " · 未导入"}</option>`).join("")}</select>`
    : "";
  const outfits = loraOutfits(l);
  const outfitPicker = outfits.length > 1
    ? `<select data-act="g" class="lora-group lora-outfit" title="切换分块会先清掉上一块，只写基础固定输入 + 当前分块">${ 
        outfits.map((o) => `<option value="${escapeHtml(o.id)}" ${
          o.id === l.group ? "selected" : ""}>${escapeHtml(o.label)}</option>`).join("")}</select>`
    : "";
  const state = l.active ? "使用中" : (l.in_webui ? "已导入" : "需同步");
  // Put letters underneath and the image on top so the item remains identifiable when the image fails to load or is removed after failure.
  const letter = escapeHtml((l.base || l.name || "?").slice(0, 1).toUpperCase());
  const coverUrl = loraThumbnailUrl(l);
  const thumb = `${letter}${coverUrl
    ? `<img src="${coverUrl}" loading="lazy" alt="" onerror="this.remove()">` : ""}`;
  const fam = l.family || l.declared_family || "";
  const badge = fam
    ? ` <span class="badge-fam ${familyMark(fam)}">${
      escapeHtml(familyText(fam, l.base_model))}</span>`
    : "";
  // Training category badges: omit unknown categories so the page is not full of unidentified items.
  const trainCls = loraTrainClass(l);
  const trainBadge = trainCls === "none"
    ? ""
    : ` <span class="badge-train ${trainCls}" title="${LORA_TRAIN_TIPS[trainCls]}">${
      LORA_TRAIN_LABELS[trainCls]}</span>`;
  const coverRow = `<div class="lc-cover-row">
      <button class="ghost small" data-cover="${i}">${l.cover_source === "user" ? "换封面" : "选封面"}</button>
      ${l.cover_source === "user" ? `<button class="ghost small" data-coverclear="${i}">清除封面</button>` : ""}
      <button class="ghost small" data-trig="${i}" title="${escapeHtml(localizedText("编辑基础固定输入与作者触发词"))}">${escapeHtml(localizedText("触发词"))}</button>
      ${loraSourceLink(l)}
      <button class="ghost small danger" data-loradel="${i}" title="删掉这个 LoRA 的文件（要二次确认）">删除</button>
    </div>`;
  // Summary shows only fixed base inputs and the author block count.
  const trigText = loraTriggerSummary(l);
  const expanded = S.trigExpanded.has(l.base || l.name);
  const trigLine = trigText
    ? `<div class="lc-trig">触发词${
        l.triggers_source === "user" ? "（你改过）" : ""}：${escapeHtml(trigText)}</div>`
    : `<div class="lc-trig" style="color:var(--muted)">未识别出触发词（可以自己填）</div>`;
  const groupNote = loraGroupNote(l);
  return `
    <div class="lora-card ${l.selected ? "sel" : ""} ${expanded ? "expanded" : ""}" data-i="${i}">
      <div class="thumb">${thumb}</div>
      <div class="lc-body">
        <div class="lc-name">${escapeHtml(l.base || l.name)}${badge}${trainBadge}</div>
        <div class="lc-meta">${l.size_mb} MB · ${state}</div>
        ${loraWeightInputs(l)}
        ${outfitPicker}
        ${picker}
        <details class="lc-details"><summary>管理</summary>
          ${trigLine}
          ${groupNote ? `<div class="lc-trig" style="color:var(--muted)">${escapeHtml(groupNote)}</div>` : ""}
          ${coverRow}
        </details>
      </div>
      <button type="button" class="pick" data-lora-pick aria-label="选择 ${escapeHtml(l.base || l.name)}" aria-pressed="${!!l.selected}"></button>
    </div>`;
}

function searchEmptyHtml() {
  return `<div class="search-empty online-empty" role="status"><svg viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="1.4" aria-hidden="true"><circle cx="13" cy="13" r="8"/><path d="m19 19 8 8M10 13h6"/></svg><span>${escapeHtml(uiText("没有结果"))}</span></div>`;
}

function renderLoraGrid(resetScroll = false) {
  // Resource scans and completed downloads also trigger a redraw, while the online grid is owned only by online search.
  if (S.loraMode) return;
  const host = loraScrollHost();
  const scroll = resetScroll ? 0 : (host?.scrollTop || 0);
  // Category button counts and highlights follow the list after deletions and trigger redraws so they never show stale numbers.
  renderLoraFilters();
  const q = $("loraSearch").value.trim().toLowerCase();
  const cls = S.loraClass || "";
  const pairs = S.loras
    .map((l, i) => ({ l, i }))
    .filter(({ l }) => loraMatchesFilter(l, q, cls));
  // Keep user filters and expand categories when matched items are hidden so switching back to all is easy.
  if (q && cls && !pairs.length && S.loras.some(l => loraMatchesFilter(l, q, ""))) {
    $("loraFilterDetails").open = true;
  }
  $("loraGridCount").textContent = (q || cls)
    ? `${pairs.length} / ${S.loras.length} 个`
    : `共 ${S.loras.length} 个`;
  $("loraGrid").innerHTML = pairs.length
    ? pairs.map(({ l, i }) => localLoraCardHtml(l, i)).join("")
    : searchEmptyHtml();

  bindLocalLoraCards($("loraGrid"));
  if (resetScroll) resetLoraScroll();
  else if (host) host.scrollTop = scroll;
  if (!$("loraInfoModal").hidden && $("loraInfoModal").dataset.key) {
    openLoraInfo(S.loras.findIndex((lora) => (lora.base || lora.name) === $("loraInfoModal").dataset.key));
  }
}

async function toggleLoraFavorite(index, button) {
  const lora = S.loras[index];
  if (!lora) return;
  const favorite = !lora.favorite;
  if (button) button.disabled = true;
  try {
    const res = await api("/api/loras/favorite", {
      method: "POST",
      body: JSON.stringify({ name: lora.base || lora.name, favorite }),
    });
    if (!res.ok) throw new Error(res.error || "收藏状态没有保存");
    lora.favorite = !!res.favorite;
    renderLoraGrid();
    toast(favorite ? "已收藏 LoRA" : "已取消收藏", "ok");
  } catch (err) {
    toast(`${uiText("收藏失败")}：${uiError(err)}`, "err");
  } finally {
    if (button) button.disabled = false;
  }
}

function bindLocalLoraCards(root) {
  root.querySelectorAll(".lora-card").forEach((card) => {
    const i = Number(card.dataset.i);
    bindLoraWeightInputs(card, i);
    const pick = card.querySelector("[data-lora-pick]");
    if (pick) pick.onclick = (event) => {
      event.stopPropagation();
      const lora = S.loras[i];
      setLoraSelected(lora, !lora.selected);
      card.classList.toggle("sel", lora.selected);
      pick.setAttribute("aria-pressed", String(lora.selected));
    };
    card.addEventListener("click", (e) => {
      // Clicking dropdowns and buttons does not count as checking.
      if (e.target.closest("input, label, select, button, a, details")) return;
      if (root.id === "loraInfoContent") return;
      if (document.documentElement.classList.contains("mobile")) return openLoraInfo(i);
      const lora = S.loras[i];
      setLoraSelected(lora, !lora.selected);
      card.classList.toggle("sel", lora.selected);
      pick?.setAttribute("aria-pressed", String(lora.selected));
    });
    const picker = card.querySelector('[data-act="v"]');
    if (picker) {
      picker.addEventListener("change", (e) => {
        setLoraVariant(i, e.target.value);
        renderLoraGrid();
      });
    }
    const outfit = card.querySelector('[data-act="g"]');
    if (outfit) {
      outfit.addEventListener("change", (e) => setLoraOutfit(i, e.target.value));
    }
  });
  root.querySelectorAll("[data-cover]").forEach((btn) => {
    btn.addEventListener("click", () => openCoverPicker(Number(btn.dataset.cover)));
  });
  root.querySelectorAll("[data-coverclear]").forEach((btn) => {
    btn.addEventListener("click", () => clearCover(Number(btn.dataset.coverclear)));
  });
  root.querySelectorAll("[data-loradel]").forEach((btn) => {
    btn.addEventListener("click", () => openDeleteLora(Number(btn.dataset.loradel)));
  });
  root.querySelectorAll("[data-trig]").forEach((btn) => {
    btn.addEventListener("click", () => openTrigEdit(Number(btn.dataset.trig)));
  });
  root.querySelectorAll("[data-trigtoggle]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const lora = S.loras[Number(btn.dataset.trigtoggle)];
      const key = lora?.base || lora?.name;
      if (!key) return;
      if (S.trigExpanded.has(key)) S.trigExpanded.delete(key);
      else S.trigExpanded.add(key);
      renderLoraGrid();          // Only redraw the card grid; expanded state lives in S.
    });
  });
  // Show Expand All only when text is actually clamped, since cards under four lines show no change when expanded.
  root.querySelectorAll(".lora-card:not(.expanded) [data-trigtoggle]").forEach((btn) => {
    const trig = btn.closest(".lora-card")?.querySelector(".lc-trig");
    if (trig && trig.scrollHeight <= trig.clientHeight + 1) btn.remove();
  });
}

/* Trigger-word editing. */

let trigGroupSerial = 0;
let trigSaving = false;

function triggerPayload() {
  const groups = captureTrigGroupValues()
    .map(group => ({...group, name: group.name.trim(), prompt: group.prompt.trim()}))
    .filter(group => !group.draft || group.prompt);
  const incomplete = groups.findIndex(group => !group.name || !group.prompt);
  if (incomplete >= 0) throw new Error(groups[incomplete].name
    ? `分块 ${incomplete + 1} 缺少提示词` : `分块 ${incomplete + 1} 缺少名称`);
  return {
    base: S.trigTargetKey,
    mode: "structured",
    base_triggers: $("trigBaseInput").value.trim(),
    groups: groups.map(({id, name, prompt}) => ({id, name, prompt})),
  };
}

async function saveTriggerEditor() {
  if (!S.trigTargetKey || trigSaving) return;
  let payload;
  try {
    payload = triggerPayload();
  } catch (error) {
    const message = uiError(error);
    if ($("trigSaveStatus")) $("trigSaveStatus").textContent = message;
    toast(message, "err");
    return;
  }
  const saveBtn = $("btnTrigSave");
  const resetBtn = $("btnTrigReset");
  trigSaving = true;
  if (saveBtn) saveBtn.disabled = true;
  if (resetBtn) resetBtn.disabled = true;
  if ($("trigSaveStatus")) $("trigSaveStatus").textContent = uiText("保存中…");
  try {
    const included = new Set(payload.groups.map(group => group.id));
    S.trigGroups.forEach(group => { if (included.has(group.id)) group.draft = false; });
    await saveTriggers(payload, {backgroundRefresh: true});
    closeTriggerEditor();
    toast(uiText("提示词保存成功"), "ok");
  } catch (error) {
    const message = uiText("保存触发词失败：{reason}", {reason: uiError(error)});
    if ($("trigSaveStatus")) $("trigSaveStatus").textContent = message;
    toast(message, "err");
  } finally {
    trigSaving = false;
    if (saveBtn) saveBtn.disabled = false;
    if (resetBtn) resetBtn.disabled = false;
  }
}

function nextTrigGroupId() {
  trigGroupSerial += 1;
  return `manual-${Date.now().toString(36)}-${trigGroupSerial}`;
}

function captureTrigGroupValues() {
  const previous = S.trigGroups || [];
  const rows = [...$("trigOutfits").querySelectorAll(".trig-group")];
  const modalOpen = !$("trigModal")?.hidden;
  if (rows.length || !previous.length || modalOpen) {
    S.trigGroups = rows.map((row, index) => {
      const old = previous.find((group) => group.id === row.dataset.trigGroupId)
        || previous[index] || {};
      return {
        ...old,
        id: row.dataset.trigGroupId || old.id || nextTrigGroupId(),
        name: row.querySelector('[data-trig-field="name"]')?.value ?? old.name ?? "",
        prompt: row.querySelector('[data-trig-field="prompt"]')?.value ?? old.prompt ?? "",
      };
    });
  }
  return S.trigGroups;
}

function renderTrigGroups() {
  S.trigGroups = (S.trigGroups || []).map((group) => ({
    ...group,
    id: group.id || nextTrigGroupId(),
  }));
  const groups = S.trigGroups;
  $("trigOutfits").innerHTML = groups.map((group, index) => `
    <div class="field trig-group" data-trig-group="${index}" data-trig-group-id="${escapeHtml(group.id)}">
      <div class="trig-group-head">
        <strong>${escapeHtml(blockLabel(index + 1))}</strong>
        <span>
          <button class="ghost small" type="button" data-trig-to-base="${index}">${escapeHtml(localizedText("加入基础"))}</button>
          <button class="ghost small" type="button" data-trig-remove="${index}">删除</button>
        </span>
      </div>
      <input id="trigName${index}" type="text" data-trig-field="name"
             aria-label="${escapeHtml(localizedText("分块名称"))}"
             value="${escapeHtml(group.name || blockLabel(index + 1))}">
      <label for="trigPrompt${index}">本块提示词</label>
      <textarea id="trigPrompt${index}" rows="4" autocomplete="off" autocorrect="off"
                autocapitalize="off" spellcheck="false" writingsuggestions="false"
                data-trig-field="prompt">${escapeHtml(group.prompt || "")}</textarea>
    </div>`).join("");
  const count = groups.length;
  $("trigAutoHint").textContent = count
    ? localizedText(
      "基础固定输入始终追加；作者原始分块共 {count} 个，使用时单选其中一块。",
      {count},
    )
    : localizedText("当前没有作者分块；基础固定输入仍会作为这份 LoRA 的固定提示词。");
}

async function openTrigEdit(index) {
  const lora = S.loras[index];
  if (!lora) return;
  const key = lora.base || lora.name;
  const current = S.loras.find(item => (item.base || item.name) === key) || lora;
  S.trigTarget = index;
  S.trigTargetKey = key;
  $("trigLoraName").textContent = key;
  const outfits = loraOutfits(current).filter((g) => !g.is_base && g.id !== "__base__");
  S.trigGroups = outfits.map((g) => ({
    id: g.id,
    name: g.label || blockLabel(g.order || ""),
    prompt: (g.tags || []).join(", "),
  }));
  const baseTags = loraBaseTags(current);
  $("trigBaseInput").value = (baseTags.length || outfits.length
    ? baseTags : (current.triggers || [])).join(", ");
  renderTrigGroups();
  $("trigModal").hidden = false;
  if ($("trigSaveStatus")) $("trigSaveStatus").textContent = "";
  armModalHistory();
}

function addTrigGroup() {
  captureTrigGroupValues();
  const usedNames = new Set(S.trigGroups.map((group) =>
    String(group.name || "").trim().toLocaleLowerCase()));
  let number = 1;
  while (usedNames.has(blockLabel(number).toLocaleLowerCase())) number += 1;
  S.trigGroups.push({
    id: nextTrigGroupId(),
    name: blockLabel(number),
    prompt: "",
    draft: true,
  });
  renderTrigGroups();
  $("trigName" + (S.trigGroups.length - 1))?.focus();
}

function removeTrigGroup(index) {
  captureTrigGroupValues();
  if (index < 0 || index >= S.trigGroups.length) return;
  S.trigGroups.splice(index, 1);
  renderTrigGroups();
}

async function confirmRemoveTrigGroup(index) {
  captureTrigGroupValues();
  const group = (S.trigGroups || [])[index];
  if (!group) return;
  const name = String(group.name || "").trim() || blockLabel(index + 1);
  const confirmed = await uiConfirm(
    "删除分块“{name}”？",
    "确认删除分块",
    {name},
    "只会从当前编辑中移除；点击“保存”后才会写入 LoRA。",
    {},
    "删除",
  );
  if (confirmed) {
    removeTrigGroup(index);
    if ($("trigSaveStatus")) $("trigSaveStatus").textContent = "";
  }
}

async function confirmAppendToBase(index) {
  captureTrigGroupValues();
  const group = (S.trigGroups || [])[index];
  const prompt = String(group?.prompt || "").trim();
  if (!prompt) return;
  const name = String(group.name || "").trim() || blockLabel(index + 1);
  const confirmed = await uiConfirm(
    "将分块“{name}”的提示词追加到基础？",
    "确认追加到基础",
    {name},
    "当前基础提示词会保留，新内容追加在末尾。",
    {},
    "追加",
  );
  if (!confirmed) return;
  const current = $("trigBaseInput").value.trim();
  $("trigBaseInput").value = current ? `${current}, ${prompt}` : prompt;
  if ($("trigSaveStatus")) $("trigSaveStatus").textContent = "";
}

async function saveTriggers(payload, {backgroundRefresh = false} = {}) {
  const res = await api("/api/loras/triggers", { method: "POST", body: JSON.stringify(payload) });
  if (!res.ok) {
    const err = new Error(res.error || "保存失败");
    if (res.error_code) err.code = res.error_code;
    if (res.error_params) err.params = res.error_params;
    throw err;
  }
  const refresh = async () => {
    try {
      const fresh = await api("/api/resources?force=1");
      if (acceptResources(fresh)) {
        renderLoras(fresh.loras || []);
        // Replace only automatically added prompt terms and preserve manually written terms with the same name.
        syncAllPromptTriggers();
        renderLoraGrid();
      }
    } catch (error) {
      console.warn("Trigger words saved but LoRA refresh failed:", error);
    }
  };
  if (backgroundRefresh) {
    refresh();
  } else {
    await refresh();
  }
}

function closeTriggerEditor() {
  $("trigModal").hidden = true;
  S.trigTarget = null;
  S.trigTargetKey = null;
  disarmModalHistory();
}

async function resetTriggerEditor() {
  const base = S.trigTargetKey;
  if (!base || trigSaving) return;
  if (!await uiConfirm("恢复作者原始触发词？")) return;
  const modal = $("trigModal");
  modal.inert = true;
  try {
    await saveTriggers({base, reset: true, reparse: true});
    closeTriggerEditor();
    toast(uiText("已恢复作者原始触发词"), "ok");
  } catch (error) {
    const message = uiText("保存触发词失败：{reason}", {reason: uiError(error)});
    if ($("trigSaveStatus")) $("trigSaveStatus").textContent = message;
    toast(message, "err");
  } finally {
    modal.inert = false;
  }
}

/* Deleting installed LoRAs. */

// Two steps: first have the server list exactly which files will be deleted, including epoch snapshots and the copy in the A1111 directory, then delete only after the user checks and confirms, because this irreversible operation deserves an extra step.
async function openDeleteLora(index) {
  const lora = S.loras[index];
  if (!lora) return;
  const base = lora.base || lora.name;
  try {
    const res = await api("/api/loras/delete", {
      method: "POST", signal: AbortSignal.timeout?.(15000), body: JSON.stringify({ base, dry_run: true }),
    });
    if (!res.ok) {
      if (res.already_deleted && Array.isArray(res.resources?.loras) && acceptResources(res.resources)) {
        renderLoras(res.resources.loras);
        renderLoraGrid();
      }
      return toast(uiError(res), "err");
    }
    S.delTarget = base;
    $("delLoraName").textContent = base;
    const rows = (res.files || []).map((f) => `<div class="del-file">
        <span class="del-path">${escapeHtml(f.path)}</span>
        <span class="del-size">${f.size_mb} MB</span></div>`).join("");
    const skipped = (res.skipped || []).length
      ? '<p class="hint">' + escapeHtml(uiText("已跳过 LoRA 目录之外的文件：{files}", {files: res.skipped.join("、")})) + '</p>' : "";
    $("delLoraFiles").innerHTML = rows + skipped;
    $("delLoraConfirmLabel").textContent = uiText("确认删除 {name} 的 {count} 个文件", {name: base, count: res.count});
    $("delLoraConfirm").checked = false;
    $("btnDelLoraGo").disabled = true;
    $("delLoraModal").hidden = false;
    armModalHistory();
  } catch (err) {
    toast(uiError(err), "err");
  }
}

async function confirmDeleteLora() {
  const base = S.delTarget;
  if (!base) return;
  const btn = $("btnDelLoraGo");
  btn.disabled = true;
  btn.textContent = "删除中…";
  const applyAfterDelete = (fresh, removedBase = "") => {
    if (fresh && acceptResources(fresh)) {
      const nextLoras = removedBase
        ? (fresh.loras || []).filter((l) => (l.base || l.name) !== removedBase)
        : (fresh.loras || []);
      renderLoras(nextLoras);
    } else if (removedBase) {
      renderLoras((S.loras || []).filter((l) => (l.base || l.name) !== removedBase));
    }
    if (removedBase && !$("loraInfoModal").hidden && $("loraInfoModal").dataset.key === removedBase) {
      closeLoraInfo();
    }
    ["prompt", "i2iPrompt", "rpPrompt"].forEach(syncPromptTriggers);
    renderLoraGrid();
    window.SDRepaint?.refreshLoras?.();
  };
  try {
    const res = await api("/api/loras/delete", { method: "POST", signal: AbortSignal.timeout?.(20000), body: JSON.stringify({ base }) });
    if (!res.ok) {
      toast(uiError(res), "err");
      if (res.already_deleted || res.resources) {
        $("delLoraModal").hidden = true;
        disarmModalHistory();
        S.delTarget = null;
        applyAfterDelete(res.resources || null, res.already_deleted ? base : "");
      }
      return;
    }
    const parts = [uiText("已处理 {count} 个文件", {count: res.count})];
    if ((res.deleted || []).length) parts.push(uiText("已永久删除 {count} 个文件", {count: res.deleted.length}));
    if ((res.failed || []).length) {
      parts.push(uiText("{count} 个删除失败：{details}", {
        count: res.failed.length,
        details: res.failed.join("；"),
      }));
    }
    const cleanDelete = !(res.failed || []).length;
    toast(parts.join(" · "), cleanDelete ? "ok" : "err");
    $("delLoraModal").hidden = true;
    disarmModalHistory();
    S.delTarget = null;
    const fresh = res.resources || await api("/api/resources?force=1");
    applyAfterDelete(fresh, cleanDelete ? base : "");
  } catch (err) {
    // On network jitter or timeout, the server may already have completed deletion; force a resource refresh to reconcile state and avoid stale deleted entries in the UI.
    try {
      const fresh = await api("/api/resources?force=1", {signal: AbortSignal.timeout?.(12000)});
      if (!Array.isArray(fresh?.loras)) throw err;
      const stillExists = fresh.loras.some((l) => (l.base || l.name) === base);
      if (!stillExists) {
        $("delLoraModal").hidden = true;
        disarmModalHistory();
        S.delTarget = null;
        applyAfterDelete(fresh, base);
        toast(uiText("已删除 {name}", { name: base }), "ok");
        return;
      }
    } catch { /* Continue surfacing the original error. */ }
    toast(uiError(err), "err");
  } finally {
    btn.disabled = !$("delLoraConfirm")?.checked;
    btn.textContent = "删除";
  }
}

/* LoRA covers with custom image selection. */

// Cover is one-time: choosing an image makes the server save a 512-pixel copy, and otherwise it stays empty even as new images are generated.
function openCoverPicker(index) {
  const lora = S.loras[index];
  if (!lora) return;
  S.coverTarget = index;
  $("coverLoraName").textContent = lora.base || lora.name;
  $("btnCoverClear").hidden = lora.cover_source !== "user";
  $("coverModal").hidden = false;
  armModalHistory();
  $("coverSearch").value = "";
  loadCoverChoices();
}

const coverChoices = { token: 0, offset: 0, total: 0, loading: false };
async function loadCoverChoices(more = false) {
  more = more === true;
  if (more && coverChoices.loading) return;
  const token = ++coverChoices.token;
  coverChoices.loading = true;
  if (!more) coverChoices.offset = 0;
  const grid = $("coverGrid");
  const lora = S.loras[S.coverTarget];
  if (!lora) return;
  if (!more) {
    grid.innerHTML = `<p class="hint" style="padding:12px">读取图库…</p>`;
    grid.scrollTop = 0;
  }
  $("btnCoverMore").disabled = true;
  try {
    const q = $("coverSearch").value.trim();
    const res = await api(`/api/gallery?limit=60&offset=${coverChoices.offset}${q ? `&query=${encodeURIComponent(q)}` : ""}`);
    if (token !== coverChoices.token || S.loras[S.coverTarget] !== lora || $("coverModal").hidden) return;
    const items = res.items || [];
    coverChoices.offset += items.length;
    coverChoices.total = res.total ?? coverChoices.offset;
    // Put images that used this LoRA first because those are likely the ones to pick.
    const needle = `${lora.base || ""} ${lora.name || ""}`.trim().toLowerCase();
    const used = (item) => (needle && `${item.loras || ""} ${item.prompt || ""}`
      .toLowerCase().includes(lora.base || lora.name)) ? 1 : 0;
    items.sort((a, b) => used(b) - used(a));
    $("coverCount").textContent = `已载入 ${coverChoices.offset} / ${coverChoices.total} 张`;
    const html = items.length
      ? items.map((it) => `<button class="cover-item" data-id="${it.id}" title="#${it.id}">
            <img src="/api/thumb/${it.id}" loading="lazy" alt="" onerror="this.remove()"></button>`).join("")
      : `<p class="hint" style="padding:12px">图库里没有匹配的图</p>`;
    if (more) grid.insertAdjacentHTML("beforeend", html);
    else grid.innerHTML = html;
    $("btnCoverMore").hidden = coverChoices.offset >= coverChoices.total || !items.length;
    grid.querySelectorAll(".cover-item:not([data-bound])").forEach((btn) => {
      btn.dataset.bound = "1";
      btn.addEventListener("click", () => setCover(Number(btn.dataset.id)));
    });
  } catch (err) {
    if (token !== coverChoices.token) return;
    grid.innerHTML = `<p class="hint" style="padding:12px">读取失败：${escapeHtml(err.message)}</p>`;
  } finally {
    if (token === coverChoices.token) { coverChoices.loading = false; $("btnCoverMore").disabled = false; }
  }
}

async function setCover(imageId) {
  const lora = S.loras[S.coverTarget];
  if (!lora) return;
  const name = lora.base || lora.name;
  try {
    const res = await api("/api/lora/cover", {
      method: "POST", body: JSON.stringify({ name, image_id: imageId }),
    });
    if (!res.ok) return toast(uiError(res), "err");
    lora.cover = true;
    lora.cover_source = "user";
    lora.cover_ver = res.mtime || Date.now();   // Change the URL whenever the image changes, otherwise the browser keeps showing the old cover.
    renderLoraGrid();
    toast(uiText("封面已设为图库 {id}", {id: "#" + imageId}), "ok");
  } catch (err) {
    toast(uiError(err), "err");
  }
}

async function clearCover(index) {
  const lora = S.loras[index];
  if (!lora) return;
  const name = lora.base || lora.name;
  try {
    const res = await api("/api/lora/cover", {
      method: "POST", body: JSON.stringify({ name, clear: true }),
    });
    if (!res.ok) return toast(uiError(res), "err");
    // .preview.png is someone else file on disk and neither can nor should be removed, so it may remain after cleanup.
    const keepPreview = lora.cover_source === "preview";
    lora.cover = keepPreview;
    lora.cover_source = keepPreview ? "preview" : "";
    lora.cover_ver = keepPreview ? Date.now() : 0;
    $("btnCoverClear").hidden = true;
    renderLoraGrid();
    toast(keepPreview ? "已清掉你设的封面（模型旁边的 .preview.png 还在）" : "封面已清除");
  } catch (err) {
    toast(uiError(err), "err");
  }
}

// Switching outfits keeps one set per LoRA by removing all managed old tags via syncPromptTriggers before writing the character base plus new outfit.
function setLoraOutfit(index, id) {
  const lora = S.loras[index];
  if (!lora) return;
  const outfits = loraOutfits(lora);
  if (!outfits.some((o) => o.id === id)) return;
  lora.group = id;
  if (lora.active) syncAllPromptTriggers();
  drawLoras();
  if (!$("loraModal").hidden) renderLoraGrid();
}

// Switch the epoch version; extracted so the left list and card grid share the same logic.
function setLoraVariant(index, name) {
  const lora = S.loras[index];
  if (!lora) return;
  const wasActive = lora.active;
  lora.name = name;
  const variant = (lora.variants || []).find((v) => v.name === name) || {};
  lora.in_webui = !!variant.in_webui;
  lora.size_mb = variant.size_mb ?? lora.size_mb;
  lora.source_url = variant.source_url ?? "";
  lora.version_id = variant.version_id ?? "";
  const mobile = document.documentElement.classList.contains("mobile");
  lora.active = (mobile ? lora.selected : wasActive) && lora.in_webui;
  if (mobile && lora.selected && !lora.in_webui) syncMobileLoras();
  syncAllPromptTriggers();
  drawLoras();
  updateLoraBar();
}

/* Online search (Civitai). */

function toggleOnlineBar() {
  const bar = $("loraOnlineBar");
  const online = !S.loraMode;
  S.onlineRequest?.abort();
  S.onlineToken += 1;
  $("btnOnlineGo").disabled = false;
  $("btnOnlineGo").textContent = "搜索";
  bar.hidden = !online;
  setLoraMode(online);
  if (online) {
    S.onlineItems = [];
    updateOnlineHint();
    $("loraGrid").replaceChildren();
    searchOnline();
  } else {
    S.onlineItems = [];
    S.onlineCursor = "";
    renderLoraGrid(true);
  }
}

// The search bar note must state source, current base model, and its generation so users know what the card badges compare against.
function updateOnlineHint() {
  const fields = [$("onlineSource")?.value || "civitai.com"];
  if ($("onlineBase")?.value) fields.push($("onlineBase").value);
  if ($("onlineHint")) $("onlineHint").textContent = fields.join(" · ");
}

function onlineFilters() {
  return {query: $("onlineQuery").value.trim(), type: $("onlineType").value,
    hide_paid: !!$("onlineHidePaid")?.checked, base: $("onlineBase").value, source: $("onlineSource")?.value || "civitai.com"};
}

function loraScrollHost() {
  const modal = $("loraModal"), grid = $("loraGrid");
  if (modal?.classList.contains("lora-create-tab-mode") && $("createDrawerContent")) {
    return $("createDrawerContent");
  }
  const body = modal?.querySelector(".lora-body");
  if (body && body.scrollHeight > body.clientHeight + 2) return body;
  return grid || body;
}

function onlineAtLoadThreshold() {
  const host = loraScrollHost();
  return !!host && host.scrollHeight - host.scrollTop - host.clientHeight <= 180;
}

function catalogRetry(node, retry, label = "重试") {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "ghost small";
  button.textContent = uiText(label);
  button.style.gridColumn = "1 / -1";
  button.dataset.catalogRetry = "";
  button.onclick = () => { button.remove(); retry(); };
  node.querySelector("[data-catalog-retry]")?.remove();
  node.append(button);
}

function scheduleOnlineAutoFill() {
  cancelAnimationFrame(S.onlineAutoFillFrame);
  S.onlineAutoFillFrame = requestAnimationFrame(() => {
    const grid = $("loraGrid"), host = loraScrollHost();
    if (!S.loraMode || S.onlineRetry || S.onlineAutoPaused || !S.onlineCursor || S.onlineLoadingMore || !grid || !host
        || $("loraModal").hidden || grid.offsetParent === null) return;
    // Keep loading when results fill less than one screen and load the next page automatically when the user scrolls near the bottom.
    if (host.scrollHeight <= host.clientHeight + 180 || onlineAtLoadThreshold()) {
      loadMoreOnline();
    }
  });
}

function updateOnlineLoraWatermark() {
  const mark = $("loraOnlineWatermark");
  if (!mark) return;
  const show = Boolean(S.loraMode) && !(S.onlineItems || []).length
    && (!onlineCatalogAvailable() || S.onlineFailed || (!S.onlineRequest && !S.onlineLoaded));
  mark.hidden = !show;
}

async function searchOnline() {
  if (!onlineCatalogAvailable()) {
    S.onlineLoaded = false;
    S.onlineFailed = false;
    S.onlineItems = [];
    $("loraGrid").replaceChildren();
    $("loraGridCount").textContent = "在线目录未连接";
    updateOnlineLoraWatermark();
    return;
  }
  const filters = onlineFilters();
  if (S.onlineRequest && !S.onlineLoadingMore && JSON.stringify(filters) === JSON.stringify(S.onlineFilters)) return;
  S.onlineRequest?.abort();
  const controller = new AbortController();
  S.onlineRequest = controller;
  const token = ++S.onlineToken;
  S.onlineFilters = filters;
  S.onlineRetry = false;
  S.onlineAutoPaused = false;
  S.onlineLoaded = false;
  S.onlineFailed = false;
  S.onlineSeen = new Set();
  onlineTargetQueue.length = 0;
  S.onlineLoadingMore = false;
  S.onlineCursor = "";
  S.onlineItems = [];
  const grid = $("loraGrid");
  window.SDOnlineCovers?.clear(grid);
  grid.replaceChildren();
  resetLoraScroll();
  const btn = $("btnOnlineGo");
  btn.disabled = true; btn.textContent = "搜索中…";
  $("loraGridCount").textContent = filters.query ? "搜索中…" : "正在加载推荐…";
  updateOnlineLoraWatermark();
  try {
    const res = await fetchOnlineCatalog(filters, controller.signal);
    if (token !== S.onlineToken || !S.loraMode) return;
    S.onlineLoaded = true;
    S.onlineFailed = false;
    renderOnlineResults(mergeCatalogItems([], res.items), filters.query, res.next_cursor, filters.source);
  } catch (err) {
    if (token === S.onlineToken && S.loraMode && err.name !== "AbortError") {
      S.onlineLoaded = false;
      S.onlineFailed = true;
      $("loraGrid").innerHTML = `<p class="hint online-empty">${escapeHtml(uiText(err.message))}</p>`;
      $("loraGridCount").textContent = "搜索未完成";
      updateOnlineLoraWatermark();
    }
  } finally {
    if (token === S.onlineToken) {
      btn.disabled = false; btn.textContent = "搜索";
      S.onlineRequest = null;
      updateOnlineLoraWatermark();
    }
  }
}

async function loadMoreOnline() {
  if (!S.onlineCursor || S.onlineLoadingMore) return;
  const token = S.onlineToken, cursor = S.onlineCursor;
  const filters = S.onlineFilters || {...onlineFilters(), query: S.onlineQuery, source: S.onlineSource};
  S.onlineLoadingMore = true;
  S.onlineRetry = false;
  const controller = new AbortController();
  S.onlineRequest = controller;
  $("loraGridCount").textContent = uiText("加载中…");
  try {
    const res = await fetchOnlineCatalog({...filters, cursor}, controller.signal);
    if (token !== S.onlineToken || !S.loraMode) return;
    const previous = S.onlineItems || [];
    const merged = mergeCatalogItems(previous, res.items);
    const next = nextCatalogCursor(S.onlineSeen, cursor, res.next_cursor);
    S.onlineAutoPaused = merged.length === previous.length && Boolean(next);
    renderOnlineResults(merged, filters.query, next, filters.source, {reset:false});
    if (S.onlineAutoPaused) catalogRetry($("loraGrid"), loadMoreOnline, "加载更多");
  } catch (err) {
    if (token === S.onlineToken && err.name !== "AbortError") {
      S.onlineRetry = true;
      $("loraGridCount").textContent = uiText("搜索未完成");
      catalogRetry($("loraGrid"), loadMoreOnline);
      toast(uiError(err), "err");
    }
  } finally {
    if (token === S.onlineToken) {
      S.onlineRequest = null;
      S.onlineLoadingMore = false;
    }
  }
}

function onlineVersion(item, wanted) {
  const versions = item.versions || [];
  const current = $("model").value ? lineageOf($("model").value) : "";
  const explicit = wanted ?? (item._versionChosen ? item.version_id : item.preferred_version_id);
  const version = versions.find((v) => String(v.id) === String(explicit || ""))
    || (explicit ? null : versions.find((v) => current && v.family === current)) || versions[0];
  if (!version) return item;
  return {...item, version_id:version.id, version:version.name, version_name:version.name,
    paid:!!version.paid, base:version.base, family:version.family, thumb:version.thumb || item._modelThumb || item.thumb,
    _modelThumb: item._modelThumb ?? item.thumb,
    _modelPreviews: item._modelPreviews ?? item.preview_urls,
    preview_urls:version.preview_urls?.length ? version.preview_urls : (item._modelPreviews ?? item.preview_urls),
    file_size:version.file_size || 0,
    trained_words:version.trained_words || [], version_description:version.description || "",
    page: item.page ? `${String(item.page).split("?")[0]}?modelVersionId=${version.id}` : "",
    _versionChosen: !!(item._versionChosen || wanted != null || item.preferred_version_id)};
}

function onlineSize(bytes) {
  if (!(bytes > 0)) return "大小未知";
  return bytes >= 1024 ** 3 ? `${(bytes / 1024 ** 3).toFixed(2)} GiB`
    : `${(bytes / 1024 ** 2).toFixed(1)} MiB`;
}

const ONLINE_TARGET_TEXT = {
  unet: "训练组件 · UNet",
  dit: "训练组件 · DiT",
  te: "训练组件 · TE",
  both: "训练组件 · UNet+TE",
  dit_both: "训练组件 · DiT+TE",
};
const onlineTargetCache = new Map();
const onlineTargetPending = new Map();
const onlineTargetQueue = [];
let onlineTargetRunning = 0;

function onlineTargetKey(item) {
  const version = String(item?.version_id || "");
  if (!version) return "";
  return `${item?.source_host || S.onlineSource || "civitai.com"}:${version}`;
}

function localOnlineTarget(item) {
  const wanted = String(item?.version_id || "");
  if (!wanted) return null;
  const lora = (S.loras || []).flatMap((row) => [row, ...(row.variants || [])]).find(
    (row) => String(row.version_id || "") === wanted && row.train_target);
  return lora ? {ok: true, target: lora.train_target, inspected: true, file_size: 0} : null;
}

function cachedOnlineTarget(item) {
  const key = onlineTargetKey(item);
  return key ? (onlineTargetCache.get(key) || localOnlineTarget(item)) : null;
}

function onlineTargetLabel(info, item = null) {
  const raw = String(info?.target || info?.train_target || "").toLowerCase();
  const anima = loraMainComponent(item) === "DiT";
  const targetKey = anima ? ({"unet": "dit", "both": "dit_both"}[raw] || raw) : raw;
  const target = ONLINE_TARGET_TEXT[targetKey];
  if (target) return uiText(target);
  if (info?.inspected || info?.header_inspected) return uiText("训练组件 · 未能识别");
  if (info?.ok === false) return uiText("训练组件 · 暂时无法读取");
  return uiText("训练组件 · 检查中");
}

function applyOnlineTargetResult(key, info, item = null) {
  document.querySelectorAll("#loraGrid [data-online-target-key]").forEach((label) => {
    if (label.dataset.onlineTargetKey !== key) return;
    label.textContent = onlineTargetLabel(info, item);
    const card = label.closest(".online-card");
    if (card && Number(info?.file_size || 0) > 0) {
      const size = card.querySelector("[data-online-size]");
      if (size) size.textContent = onlineSize(info.file_size);
    }
  });
}

function pumpOnlineTargetQueue() {
  // Pause background header probing while downloading models or LoRA to avoid consuming Civitai download rate-limit quota.
  if ((S.downloads || []).some((d) => ["running", "starting", "cancelling", "downloading", "queued"].includes(d.status))) return;
  while (onlineTargetRunning < 1 && onlineTargetQueue.length) {
    const {key, item} = onlineTargetQueue.shift();
    if (onlineTargetCache.has(key) || onlineTargetPending.has(key)) continue;
    onlineTargetRunning += 1;
    const params = new URLSearchParams({
      version: item.version_id, inspect: "1",
      source: item.source_host || S.onlineSource || "civitai.com",
    });
    const request = api(`/api/online/file-info?${params}`)
      .then((info) => info && typeof info === "object" ? info
        : {ok: false, target: "", inspected: false, file_size: 0})
      .catch(() => ({ok: false, target: "", inspected: false, file_size: 0}))
      .then((info) => {
        if (info.ok === false || info.error) {
          info.ok = false;
          onlineTargetCache.delete(key);
        } else {
          onlineTargetCache.set(key, info);
        }
        applyOnlineTargetResult(key, info, item);
      })
      .finally(() => {
        onlineTargetPending.delete(key);
        onlineTargetRunning = Math.max(0, onlineTargetRunning - 1);
        pumpOnlineTargetQueue();
      });
    onlineTargetPending.set(key, request);
  }
}

function ensureOnlineTarget(item) {
  const key = onlineTargetKey(item);
  if (!key || cachedOnlineTarget(item) || onlineTargetPending.has(key)) return;
  if (onlineTargetQueue.some((job) => job.key === key)) return;
  onlineTargetQueue.push({key, item});
  pumpOnlineTargetQueue();
}

function renderOnlineResults(items, query, nextCursor, source, options = {}) {
  const grid = $("loraGrid"), host = loraScrollHost(), reset = options.reset !== false;
  const scroll = host?.scrollTop || 0;
  S.onlineItems = items.map((item) => onlineVersion(item));
  S.onlineQuery = query || "";
  S.onlineCursor = String(nextCursor ?? "");
  S.onlineSource = source || S.onlineSource || $("onlineSource")?.value || "civitai.com";
  grid.dataset.mode = "online";
  const cur = $("model").value ? lineageOf($("model").value) : "";
  const pairs = S.onlineItems.map((m,i) => ({m,i}));
  $("loraGridCount").textContent = `已加载 ${items.length} 个${S.onlineCursor ? " · 还有更多" : ""}`;
  const cardHtml = ({m,i}) => {
    const versions = m.versions || [];
    const picker = versions.length > 1 ? `<select class="oc-version" data-online-version="${i}" aria-label="选择模型版本">${versions.map((v) =>
      `<option value="${escapeHtml(String(v.id))}" ${String(v.id) === String(m.version_id) ? "selected" : ""}>${escapeHtml(v.base || "未标注")} · ${escapeHtml(v.name)}${v.paid ? " · " + uiText("付费") : ""}</option>`).join("")}</select>` : '<span class="oc-version-placeholder" aria-hidden="true"></span>';
    const previews = (m.preview_urls?.length ? m.preview_urls : [m.thumb]).filter(Boolean)
      .map(url => `/api/online/cover?url=${encodeURIComponent(url)}`);
    const cover = previews.length ? `<img data-online-cover="${previews[0]}" data-online-previews="${escapeHtml(JSON.stringify(previews))}" decoding="async" alt="${escapeHtml(m.name || "模型封面")}" hidden><button class="cover-retry ghost small" hidden>重试封面</button>` : "";
    const host = m.source_host || S.onlineSource;
    const name = escapeHtml(m.name || "未命名模型");
    const same = cur && m.family === cur;
    const badge = m.base ? `<span class="badge-fam ${same ? "ok" : ""}">${escapeHtml(m.base)}</span>`
      : '<span aria-hidden="true"></span>';
    const words = (m.trained_words || []).join(", ");
    const targetKey = m.type !== "Checkpoint" ? onlineTargetKey(m) : "";
    const info = cachedOnlineTarget(m);
    const target = targetKey ? `<span class="oc-target" data-online-target-key="${escapeHtml(targetKey)}">${escapeHtml(info ? onlineTargetLabel(info, m) : uiText("展开详情查看训练组件"))}</span>` : "";
    return `<div class="lora-card online-card" data-i="${i}" data-vid="${escapeHtml(String(m.version_id || ""))}">
      <div class="thumb"><span class="cover-fallback">${escapeHtml((m.name || "?").slice(0,1))}</span>${cover}</div>
      <div class="lc-body"><div class="lc-name" title="${name}">${name}</div>
        <div class="oc-meta">${badge}${m.paid ? `<span class="paid-badge">${uiText("付费")}</span>` : ""}<span>${m.type === "Checkpoint" ? "底模" : m.type === "LoCon" ? "LoCon" : "LoRA"}</span><span data-online-size>${onlineSize(m.file_size)}</span>${target}</div>${picker}
        <button class="accent small oc-download" data-dl="${i}" ${m.version_id ? "" : "disabled"}>下载</button>
        <details class="oc-details"><summary>详情</summary>
          <div class="oc-meta"><span class="src-chip">${host === "civitai.red" ? "Civitai.red" : "Civitai"}</span> · ↓ ${Number(m.downloads || 0).toLocaleString()}</div>
          ${words ? `<div class="oc-words">${escapeHtml(words)}</div><button class="ghost small" data-copy="${escapeHtml(words)}">复制触发词</button>` : ""}
          <a href="${escapeHtml(m.page || "")}" target="_blank" rel="noopener">打开网页</a>
        </details><div class="oc-dl" data-dlstatus="${i}"></div>
      </div></div>`;
  };
  const rendered = new Set([...grid.querySelectorAll(".online-card")].map((card) => Number(card.dataset.i)));
  const replaceIndex = Number.isInteger(options.replaceIndex) ? options.replaceIndex : -1;
  const targets = replaceIndex >= 0 ? pairs.filter(({i}) => i === replaceIndex)
    : reset ? pairs : pairs.filter(({i}) => !rendered.has(i));
  let cardNodes = [];
  if (reset) {
    grid.innerHTML = pairs.length ? pairs.map(cardHtml).join("")
      : searchEmptyHtml();
    cardNodes = [...grid.querySelectorAll(".online-card")];
  } else if (targets.length) {
    grid.querySelector(".online-empty")?.remove();
    const template = document.createElement("template");
    template.innerHTML = targets.map(cardHtml).join("");
    cardNodes = [...template.content.children];
    if (replaceIndex >= 0) {
      const old = grid.querySelector(`.online-card[data-i="${replaceIndex}"]`);
      if (old) old.replaceWith(template.content);
      else grid.append(template.content);
    } else {
      grid.append(template.content);
    }
  }
  if (reset) resetLoraScroll();
  else if (host) host.scrollTop = scroll;
  if (window.SDOnlineCovers) {
    window.SDOnlineCovers.mount(grid, {append: !reset, elements: cardNodes});
  } else {
    cardNodes.forEach((card) => card.querySelectorAll("[data-online-cover]").forEach((img) => {
      img.hidden = false;
      img.src = img.dataset.onlineCover;
    }));
  }
  const eachNew = (selector, callback) => cardNodes.forEach((card) => {
    if (card.matches(selector)) callback(card);
    card.querySelectorAll(selector).forEach(callback);
  });
  // Header reads consume download quota. Only inspect an explicitly opened card.
  eachNew(".oc-details", (details) => details.addEventListener("toggle", () => {
    if (!details.open || !details.isConnected) return;
    const card = details.closest(".online-card");
    const label = card.querySelector("[data-online-target-key]");
    const item = S.onlineItems[Number(card.dataset.i)];
    if (!label || !item || label.dataset.onlineTargetKey !== onlineTargetKey(item)) return;
    const known = cachedOnlineTarget(item);
    label.textContent = onlineTargetLabel(known, item);
    if (!known) ensureOnlineTarget(item);
  }));
  eachNew("[data-dl]", (btn) => btn.addEventListener("click", () => startDownload(Number(btn.dataset.dl), btn)));
  eachNew("[data-online-version]", (select) => select.addEventListener("change", () => {
    const i = Number(select.dataset.onlineVersion);
    S.onlineItems[i] = onlineVersion(S.onlineItems[i], select.value);
    renderOnlineResults(S.onlineItems, S.onlineQuery, S.onlineCursor, S.onlineSource,
      {reset:false, replaceIndex:i});
  }));
  eachNew("[data-copy]", (btn) => btn.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(btn.dataset.copy); toast("触发词已复制","ok"); }
    catch { toast("复制失败","err"); }
  }));
  updateOnlineHint(); pollDownloads();
  updateOnlineLoraWatermark();
  scheduleOnlineAutoFill();
}

async function startDownload(index, btn) {
  const item = (S.onlineItems || [])[index];
  if (!item) return;
  btn.disabled = true;
  btn.textContent = "开始…";
  try {
    const res = await api("/api/online/download", {
      method: "POST",
      body: JSON.stringify({
        version_id: item.version_id,
        kind: item.type, name: item.name, base: item.base,
        trained_words: item.trained_words, page: item.page, query: S.onlineQuery,
        description: item.version_description || "",
        model_description: item.model_description || "",
        model_id: item.model_id, version_name: item.version_name,
        source_host: item.source_host || S.onlineSource,
        thumb: item.thumb, preview_urls: item.preview_urls,
      }),
    });
    if (!res.ok) {
      btn.disabled = false;
      btn.textContent = "下载";
      return toast(uiError(res), "err");
    }
    toast(uiText("开始下载：{name}", {name: item.name}), "ok");
    startDownloadPolling();
  } catch (err) {
    btn.disabled = false;
    btn.textContent = "下载";
    toast(uiError(err), "err");
  }
}

function startDownloadPolling() {
  if (S.dlTimer) return;
  S.dlTimer = setInterval(pollDownloads, 1500);
  pollDownloads();
}

function stopDownloadPolling() {
  if (S.dlTimer) clearInterval(S.dlTimer);
  S.dlTimer = null;
}

// Persistent download progress on the left panel remains visible even when the dialog is closed, showing whether download is active and how far it has gone; after installation it stays for 6 seconds to confirm and then disappears, or the user can click the close button immediately.
const DL_DONE_VISIBLE_S = 6;

function downloadErrorText(message) {
  const reason = String(message || "").trim();
  const direct = uiText(reason);
  if (direct !== reason || document.documentElement.lang === "zh-CN") return direct;
  const [base, ...hints] = reason.split(/；(?=Civitai 正在限流|已保留(?:损坏)?断点，点「重试」|没有可续传的断点)|(?=（这个模型需要登录 Civitai)/);
  const summary = uiText(base);
  const label = base.split("：", 1)[0];
  const localizedLabel = uiText(label);
  const error = summary !== base ? summary : localizedLabel !== label ? localizedLabel : uiError(base);
  return [error, ...hints.map(hint => uiText(hint.replace(/^（|）$/g, "")))].join(" · ");
}

function renderDownloadList(list, box = $("loraDownloads"), history = false) {
  const now = Date.now() / 1000;
  const show = history ? list : (list || []).filter((d) => !(d.status === "done" && d.finished_at
    && now - d.finished_at > DL_DONE_VISIBLE_S)).slice(0, 5);
  if (!show.length) {
    box.hidden = !history;
    box.innerHTML = history ? '<p class="hint">暂无下载任务</p>' : "";
    return;
  }
  box.hidden = false;
  box.innerHTML = show.map((d) => {
    const running = d.status === "running" || d.status === "starting" || d.status === "cancelling";
    const cls = d.status === "done" ? "done"
      : ((d.status === "failed" || d.status === "cancelled") ? "failed" : "");
    let meta = "";
    if (running) {
      meta = d.status === "cancelling" ? "取消中…" : d.status === "starting" ? "正在准备下载…"
        : `${d.percent || 0}% · ${d.speed_mb || 0} MB/s`;
    } else if (d.status === "done") {
      meta = d.output_status !== "available" ? "本地文件不可用"
        : d.cover ? "✓ 已安装（带来源预览图）" : "✓ 已安装";
    } else if (d.status === "cancelled") {
      meta = "已取消";
    } else {
      meta = "✗ 失败";
    }
    // Running tasks show Cancel and failed or canceled tasks show Retry; previously only online result cards offered retry and closing the dialog removed that entry point.
    const action = running
      ? `<button class="ghost small" data-dlcancel="${d.id}">取消</button>`
      : ((d.status === "failed" || d.status === "cancelled" || (d.status === "done" && d.output_status !== "available"))
        ? `<button class="ghost small" data-dlretry="${d.id}">重试</button>` : "");
    const reconnect = d.status === "running"
      ? `<button class="ghost small" data-dlreconnect="${d.id}" title="切换 Clash/网络节点后，让旧连接立即断开并走新线路">换线重连</button>`
      : "";
    const dismiss = running ? ""
      : `<button class="ghost small" data-dldismiss="${d.id}" title="从列表里去掉（文件不动）">✕</button>`;
    const error = d.error ? downloadErrorText(d.error) : "";
    const noteText = running ? uiText(d.note || "") : error;
    const note = noteText ? `<div class="dl-note">${escapeHtml(noteText)}</div>` : "";
    return `
      <div class="dl-item ${cls}" title="${escapeHtml(error || d.path || d.dir || "")}">
        <div class="dl-head">
          <span class="dl-name">${history ? `<span class="download-kind">${d.kind === "Checkpoint" ? "底模" : "LoRA"}</span>` : ""}<span data-ui-raw>${escapeHtml(d.name || d.id)}</span></span>
          <span class="dl-meta">${escapeHtml(uiText(meta))}${reconnect}${action}${dismiss}</span>
        </div>
        <div class="dl-bar"><div class="dl-fill" style="width:${d.status === "done" ? 100 : (d.percent || 0)}%"></div></div>
        ${note}
      </div>`;
  }).join("");
  box.querySelectorAll("[data-dlcancel]").forEach((btn) => {
    btn.addEventListener("click", () => cancelDownload(btn.dataset.dlcancel));
  });
  box.querySelectorAll("[data-dlreconnect]").forEach((btn) => {
    btn.addEventListener("click", () => reconnectDownload(btn.dataset.dlreconnect));
  });
  box.querySelectorAll("[data-dlretry]").forEach((btn) => {
    btn.addEventListener("click", () => retryDownload(btn.dataset.dlretry));
  });
  box.querySelectorAll("[data-dldismiss]").forEach((btn) => {
    btn.addEventListener("click", () => dismissDownload(btn.dataset.dldismiss));
  });
}

function openDownloadCenter() {
  const dialog = $("downloadCenter");
  if (dialog.open) return;
  renderDownloadList(S.downloads, $("downloadCenterList"), true);
  dialog.showModal();
  pollDownloads();
}

async function dismissDownload(id) {
  try {
    const res = await api("/api/online/download/dismiss", { method: "POST", body: JSON.stringify({ id }) });
    if (!res.ok) return toast(uiError(res), "err");
    pollDownloads();
  } catch (err) {
    toast(uiError(err), "err");
  }
}

async function cancelDownload(id) {
  try {
    const res = await api("/api/online/download/cancel", { method: "POST", body: JSON.stringify({ id }) });
    toast(res.ok ? uiText("已发送取消，正在收尾") : downloadErrorText(res.error), res.ok ? "" : "err");
    startDownloadPolling();          // After cancellation keep polling until the worker actually stops.
  } catch (err) {
    toast(uiError(err), "err");
  }
}

async function reconnectDownload(id) {
  try {
    const res = await api("/api/online/download/reconnect", {
      method: "POST", body: JSON.stringify({ id }),
    });
    toast(res.ok ? uiText("已请求换线重连，当前断点会保留") : downloadErrorText(res.error), res.ok ? "ok" : "err");
    startDownloadPolling();
  } catch (err) {
    toast(uiError(err), "err");
  }
}

async function retryDownload(id) {
  try {
    const res = await api("/api/online/download/retry", { method: "POST", body: JSON.stringify({ id }) });
    if (!res.ok) return toast(uiError(res), "err");
    toast("重新开始下载", "ok");
    startDownloadPolling();
  } catch (err) {
    toast(uiError(err), "err");
  }
}

function downloadMatchesItem(download, item) {
  const meta = download.request?.meta || {};
  const version = download.version_id ?? meta.versionId;
  const host = download.source_host || meta.source_host || "civitai.com";
  return version != null && String(version) === String(item.version_id)
    && host === (item.source_host || S.onlineSource || "civitai.com");
}

async function pollDownloads() {
  if (S.dlPolling) return;
  S.dlPolling = true;
  try {
    const res = await api("/api/online/downloads");
    const list = res.downloads || [];
    S.downloads = list;
    if (S.loraMode) pumpOnlineTargetQueue();
    renderDownloadList(list);
    const centerOpen = $("downloadCenter")?.open;
    if (centerOpen) renderDownloadList(list, $("downloadCenterList"), true);
    // Keep polling running and just-installed entries still within the 6-second display window, otherwise the installed item stays on the panel forever.
    const nowSec = Date.now() / 1000;
    const active = list.filter((d) => d.status === "running" || d.status === "starting"
      || d.status === "cancelling"
      || (d.status === "done" && d.finished_at && nowSec - d.finished_at <= DL_DONE_VISIBLE_S + 1));
    (S.onlineItems || []).forEach((item, idx) => {
      const matches = list.filter((download) => downloadMatchesItem(download, item));
      const d = matches.find((download) => ["running", "starting", "cancelling"].includes(download.status))
        || matches.find((download) => download.status === "done" && download.output_status === "available") || matches[0];
      const slot = $("loraGrid")?.querySelector(`[data-dlstatus="${idx}"]`);
      const btn = $("loraGrid")?.querySelector(`[data-dl="${idx}"]`);
      if (!d) {
        if (slot) { slot.textContent = ""; slot.title = ""; }
        if (btn) { btn.disabled = !item.version_id; btn.textContent = "下载"; }
        return;
      }
      if (slot) {
        if (d.status === "running" || d.status === "starting") {
          slot.textContent = (d.status === "starting" || d.note?.startsWith("下载源限流，")) && d.note
            ? uiText(d.note) : uiText(`下载中 ${d.percent || 0}% · ${d.speed_mb || 0} MB/s`);
          if (btn) { btn.disabled = true; btn.textContent = "下载中"; }
        } else if (d.status === "cancelling") {
          slot.textContent = "正在取消…";
        } else if (d.status === "cancelled") {
          slot.textContent = "已取消";
          if (btn) { btn.disabled = false; btn.textContent = "重试"; }
        } else if (d.status === "done") {
          const available = d.output_status === "available";
          slot.textContent = available ? uiText("✓ 已安装到 {path}", {path: d.dir})
            : d.output_status === "missing" ? "本地文件已删除，可重新下载"
            : d.output_status === "changed" ? "本地文件已变化，可重新下载" : "无法确认本地文件，可重新下载";
          if (btn) { btn.disabled = available; btn.textContent = available ? "已下载" : "重新下载"; }
        } else if (d.status === "failed") {
          slot.textContent = `✗ ${downloadErrorText(d.error)}`;
          if (btn) { btn.disabled = false; btn.textContent = "重试"; }
        }
        slot.title = slot.textContent;
      }
    });
    const onlineVisible = S.loraMode && !$("loraModal").hidden;
    if (active.length || centerOpen || onlineVisible) {
      if (!S.dlTimer) S.dlTimer = setInterval(pollDownloads, 1500);
    } else stopDownloadPolling();
    // Each LoRA is imported as soon as it downloads so batch downloads need not wait for other files.
    S.downloadRefreshed ??= new Set();
    const completed = list.filter((d) => d.status === "done" && d.output_status === "available"
      && !S.downloadRefreshed.has(`${d.id}:${d.finished_at}:${d.path}`));
    if (completed.length) {
      try {
        const fresh = await api("/api/resources/refresh", { method: "POST" });
        if (acceptResources(fresh.resources)) {
          renderLoras(fresh.resources.loras);
          if (!$("loraModal").hidden && !S.loraMode) renderLoraGrid();
        }
        for (const item of fresh.sync?.linked || []) toast(uiText("已自动链接") + " · " + item, "ok");
        completed.forEach((d) => S.downloadRefreshed.add(`${d.id}:${d.finished_at}:${d.path}`));
      } catch { /* Refresh failure does not affect use. */ }
    }
  } catch {
    if ($("downloadCenter")?.open && !S.downloads.length) {
      $("downloadCenterList").innerHTML = '<p class="hint">下载任务读取失败</p>';
    }
  }
  finally { S.dlPolling = false; }
}

// Confirm Use installs the checked LoRAs; LoRAs in the training output directory are not directly readable by A1111 because it has only one lora directory parameter, so sync a copy there as part of installation without a separate confirmation dialog.
async function applyLoras() {
  const chosen = S.loras.filter((l) => l.selected);
  if (!chosen.length) return toast("先勾选要用的 LoRA（上面的卡片点一下）");
  const token = ++S.loraApplyToken;
  const keys = new Set(chosen.map((l) => l.base || l.name));
  const commit = () => {
    S.loras.forEach((l) => {
      l.active = keys.has(l.base || l.name) && l.selected && l.in_webui;
    });
    syncAllPromptTriggers();
    drawLoras();
    if (!$("loraModal").hidden) renderLoraGrid();
  };
  // Training-output LoRA are unreadable by A1111, so hard-link all of them at once (instant).
  if (chosen.some((l) => !l.in_webui)) {
    try {
      const res = await api("/api/loras/sync", { method: "POST" });
      if (token !== S.loraApplyToken) return;
      if (acceptResources(res.resources)) renderLoras(res.resources.loras || []);
      const n = (res.sync?.linked?.length || 0) + (res.sync?.copied?.length || 0);
      if (n) toast(`已自动链接 ${n} 个 LoRA 给 A1111（没占额外磁盘）`, "ok");
      for (const item of res.sync?.failed || []) toast(`同步失败：${item}`, "err");
    } catch (err) {
      toast(`${uiText("同步失败")}：${uiError(err)}`, "err");
    }
  }

  if (token !== S.loraApplyToken) return;
  commit();

  try {
    const res = await api("/api/resources/refresh", { method: "POST" });
    if (token !== S.loraApplyToken) return;
    if (acceptResources(res.resources)) renderLoras(res.resources.loras);
    commit();
  } catch { /* Offline mode has completed a local directory sync. */ }
  if (token !== S.loraApplyToken) return;
  ++S.loraApplyToken;  // Mark asynchronous installation as submitted and reject replay of old drafts captured during that period.
  const n = S.loras.filter((l) => l.active).length;
  toast(`已实装 ${n} 个 LoRA`, "ok");
}

function clearLoras() {
  ++S.loraApplyToken;
  S.loras.forEach((l) => { l.selected = false; l.active = false; });
  syncAllPromptTriggers();
  drawLoras();
  toast("已取消 LoRA 选择");
}

function renderSizeChips() {
  const presets = SIZE_PRESETS[lineageOf($("model").value)] || SIZE_PRESETS.sdxl;
  $("sizeChips").innerHTML = presets
    .map(([w, h]) => `<button class="chip" data-w="${w}" data-h="${h}">${w}×${h}</button>`)
    .join("");
  $("sizeChips").querySelectorAll(".chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      $("width").value = chip.dataset.w;
      $("height").value = chip.dataset.h;
      markActiveSize();
    });
  });
  markActiveSize();
}

function markActiveSize() {
  const w = $("width").value, h = $("height").value;
  $("sizeChips").querySelectorAll(".chip").forEach((chip) => {
    const active = chip.dataset.w === w && chip.dataset.h === h;
    chip.classList.toggle("active", active);
    chip.setAttribute("aria-pressed", String(active));
  });
}

function modelVariantFor(record, model) {
  const family = record?.family || lineageOf(model);
  if (family !== "anima") return Object.hasOwn(LOCAL_MODEL_RULE_PRESETS, family) ? family : "other";
  const text = [
    model, record?.title, record?.version_name,
  ].filter(Boolean).join(" ").toLowerCase();
  if (/(?:^|[^a-z])(?:turbo|distill(?:ed|ation)?)(?:[^a-z]|$)/.test(text)) return "anima-turbo";
  if (/(?:2[._-]?9|29)\s*b/.test(text)) return "anima-2.9b";
  if (/(?:^|[^0-9])2\s*b(?:[^a-z]|$)/.test(text)) return "anima-2b";
  const sizeGb = Number(record?.size_gb || 0);
  if (sizeGb >= 4.6) return "anima-2.9b";
  if (sizeGb > 0) return "anima-2b";
  return "anima";
}

function ruleModelParameters(model) {
  const record = modelRecord(model);
  const variant = modelVariantFor(record, model);
  return {
    ...LOCAL_MODEL_RULE_PRESETS[variant],
    source: "rule",
    variant,
    label: MODEL_VARIANT_LABELS[variant] || variant,
  };
}

function modelRecommendedParameters(model) {
  const record = modelRecord(model);
  const preset = record?.generation_preset;
  if (preset && typeof preset === "object") {
    const variant = record.generation_variant || modelVariantFor(record, model);
    return {
      ...preset,
      source: record.generation_preset_source === "manual" ? "manual" : "rule",
      variant,
      label: MODEL_VARIANT_LABELS[variant] || variant,
    };
  }
  return ruleModelParameters(model);
}

function currentModelGenerationPreset() {
  return {
    steps: Number($("steps").value),
    cfg: Number($("cfg").value),
    sampler: $("sampler").value,
    scheduler: $("scheduler").value,
  };
}

function updateModelPresetUi(model = $("model")?.value || "") {
  const record = modelRecord(model);
  const source = $("modelPresetSource");
  const reset = $("btnModelPresetReset");
  if (!source || !reset) return;
  const supported = !!record && record.supported !== false;
  const manual = supported && record?.generation_preset_source === "manual";
  const variant = record?.generation_variant || modelVariantFor(record, model);
  const label = MODEL_VARIANT_LABELS[variant] || variant;
  source.hidden = !supported;
  reset.hidden = !manual;
  source.textContent = supported
    ? uiText(manual
      ? "参数来源：手动保存（{variant}）"
      : "参数来源：规则默认（{variant}）", {variant: label})
    : "";
}

function applyModelRecommendedParameters(model) {
  const preset = modelRecommendedParameters(model);
  let changed = false;
  const setValue = (id, value) => {
    const node = $(id);
    if (!node || value == null || value === "") return;
    if (node.tagName === "SELECT"
        && ![...node.options].some((option) => option.value === String(value))) return;
    const next = String(value);
    if (node.value !== next) {
      node.value = next;
      changed = true;
    }
  };
  for (const id of ["steps", "cfg", "sampler", "scheduler"]) {
    if (preset[id] != null && preset[id] !== "") setValue(id, preset[id]);
  }
  markActiveSize();
  return { preset, changed };
}

async function saveModelGenerationPreset(model, preset) {
  if (!model || !preset) return null;
  const res = await api("/api/models/generation-preset", {
    method: "POST",
    body: JSON.stringify({model, action: "save", preset}),
  });
  if (!res.ok) throw new Error(res.error || "无法保存模型参数");
  const record = modelRecord(model);
  if (record) {
    record.generation_preset = res.preset;
    record.generation_preset_source = res.preset_source || "manual";
    record.generation_preset_updated_at = res.saved?.updated_at || "";
    record.generation_variant = res.saved?.variant || record.generation_variant;
  }
  if ($("model").value === model) updateModelPresetUi(model);
  return res;
}

function scheduleModelGenerationPresetSave() {
  const model = $("model")?.value || "";
  if (!model || !modelRecord(model)) return;
  S.modelPresetDirty = true;
  clearTimeout(S.modelPresetTimer);
  S.modelPresetTimer = setTimeout(() => {
    if ($("model").value !== model || !S.modelPresetDirty) return;
    const preset = currentModelGenerationPreset();
    S.modelPresetDirty = false;
    saveModelGenerationPreset(model, preset).catch((error) => {
      if ($("model").value === model) S.modelPresetDirty = true;
      toast(uiError(error), "err");
    });
  }, 500);
}

async function flushModelGenerationPreset(model = S.modelName) {
  clearTimeout(S.modelPresetTimer);
  if (!model || !S.modelPresetDirty) return;
  const preset = currentModelGenerationPreset();
  S.modelPresetDirty = false;
  try {
    await saveModelGenerationPreset(model, preset);
  } catch (error) {
    if ($("model").value === model) S.modelPresetDirty = true;
    throw error;
  }
}

async function resetModelGenerationPreset() {
  const model = $("model").value;
  if (!model) return;
  const button = $("btnModelPresetReset");
  button.disabled = true;
  try {
    const res = await api("/api/models/generation-preset", {
      method: "POST",
      body: JSON.stringify({model, action: "reset"}),
    });
    if (!res.ok) throw new Error(res.error || "无法恢复规则默认参数");
    const record = modelRecord(model);
    if (record) {
      record.generation_preset = res.preset;
      record.generation_preset_source = "rule";
      record.generation_preset_updated_at = "";
    }
    S.modelPresetDirty = false;
    applyModelRecommendedParameters(model);
    updateModelPresetUi(model);
    toast(uiText("已恢复规则默认参数"), "ok");
  } catch (error) {
    toast(uiError(error), "err");
  } finally {
    button.disabled = false;
  }
}

function onModelChange(event) {
  applyModelNegativeDefaults();
  const model = $("model").value;
  const lineage = lineageOf(model);
  const capability = modelCapabilities(model);
  const previousModel = S.modelName;
  if (event?.type === "change" && previousModel && previousModel !== model) {
    flushModelGenerationPreset(previousModel).catch((error) =>
      toast(uiError(error), "err"));
  }
  if (capability.supported) {
    applyModelRecommendedParameters(model);
    if (lineage === "moss_image") {
      const w = Number($("width")?.value || 0);
      const h = Number($("height")?.value || 0);
      if (w > 0 && h > 0) {
        if (w <= 768 && h <= 768) {
          $("width").value = "1024";
          $("height").value = "1024";
        } else {
          const nw = Math.max(256, Math.round(w / 16) * 16);
          const nh = Math.max(256, Math.round(h / 16) * 16);
          if (nw !== w) $("width").value = String(nw);
          if (nh !== h) $("height").value = String(nh);
        }
      }
    }
  }
  S.modelPresetDirty = false;
  S.modelLineage = lineage;
  S.modelName = model;
  if (!capability.supported) {
    $("modelHint").textContent = uiText("{reason}。模型仍保留在本地列表，可查看详情或删除。", {
      reason: capability.unsupported_reason,
    });
  } else if (lineage === "anima") {
    $("modelHint").textContent = uiText("Anima · 推荐 896×1152。Turbo 用 8–12 步、CFG 1.5、ER SDE / Simple。");
  } else if (lineage === "moss_image") {
    $("modelHint").textContent = uiText("MOSS-Image · 推荐 1024×1024、50 步、CFG 3、Euler / SGM Uniform。尺寸须为 16 的倍数。");
  } else {
    $("modelHint").textContent = uiText("SDXL · 原生约 1024×1024，可使用 ControlNet。");
  }
  updateModelPresetUi(model);
  renderSizeChips();
  renderControlNet();
  refreshModelControls();
  updateLoraBar();       // Changing the base model recomputes which LoRAs belong to another generation.
  updateOnlineHint();
  if (S.loraMode && S.onlineItems.length) {
    renderOnlineResults(S.onlineItems,S.onlineQuery,S.onlineCursor,S.onlineSource,{reset:false});
  }
}

/* Generation. */

async function generate() {
  if (performance.now() < S.nextGenerationAt || S.generationSubmitting || $("btnGenerate").disabled) return;
  if (!mobileLorasReady()) return;
  const prompt = $("prompt").value.trim();
  if (!prompt) return toast("先写提示词", "err");
  if (!S.status?.webui?.api_alive) return toast("后端没在运行", "err");
  if (window.SDI2I?.uploading?.()) return toast("参考图正在上传…", "err");
  S.generationSubmitting = true;
  try {
    try {
      await flushModelGenerationPreset($("model").value);
    } catch (error) {
      toast(uiError(error), "err");
    }
    if ($("btnGenerate").disabled) return;
    // Freeze submit parameters so page state changes after the request do not affect this task.
    const body = generationSnapshot();
    if (!body.prompt) return toast("先写提示词", "err");
    if (body.hires && !$("generationHiresScale").reportValidity()) return;
    if (body.reference_image && S.status?.generation_reference === false) {
      return toast("电脑端需要更新后才能使用参考图出图", "err");
    }
    const res = await api("/api/generate", { method: "POST", body: JSON.stringify(body) });
    if (!res.ok) return toast(uiError(res), "err");
    S.nextGenerationAt = performance.now() + 650;
    trackGenerationJob(res.job?.mode || (body.reference_image ? "img2img" : "txt2img"), res.job?.id);
    toast(`已排队：${res.job.title}`, "ok");
    $("seed").value = -1;              // Reset the random seed after use to avoid regenerating the same image next time.
    refreshJobs();
  } catch (err) {
    toast(uiError(err), "err");
  } finally {
    S.generationSubmitting = false;
  }
}

function generationMode(job) {
  if (job?.mode) return job.mode;
  if (job?.kind === "txt2img") return "txt2img";
  if (job?.kind === "img2img") return String(job.title || "").startsWith("重绘：") ? "inpaint" : "img2img";
  return job?.kind || "";
}

function generationHistoryPool(mode) {
  return ["txt2img", "img2img", "inpaint"].includes(mode) ? "generation" : (mode || "generation");
}

function generationResultImages(job) {
  // Android initially returns an empty gallery_ready and fills IDs after local caching, so keep history visible and use remote images by task result meanwhile.
  const images = Array.isArray(job?.images) ? job.images : [];
  const ready = Array.isArray(job?.gallery_ready) ? job.gallery_ready : [];
  return images.length ? images : ready;
}

function beginGenerationHistory(mode) {
  S.historyMode = mode || "txt2img";
  S.results = (S.historyResults.get(generationHistoryPool(S.historyMode)) || [])
    .filter(id => !S.deletedImages?.has(Number(id)));
  renderResults();
  renderGenerationStatus();
}

function trackGenerationJob(mode, jobId) {
  const nextMode = mode || "txt2img";
  if (jobId) S.historyJobs.set(String(jobId), nextMode);
  beginGenerationHistory(nextMode);
}

window.SDGenerationHistory = {
  begin: beginGenerationHistory,
  track: trackGenerationJob,
  current: () => S.historyMode,
};

let jobsRefreshPending = false;

function clearOfflineGenerationHistory() {
  S.jobs = [];
  S.queue = { paused: false, reason: "" };
  S.historySession = "";
  S.historyJobs.clear();
  S.historyResults.clear();
  S.seenImages.clear();
  S.seenDone.clear();
  S.visibleFailures.clear();
  S.jobsLoaded = false;
  S.results = [];
  stopProgressPoll();
  renderJobs();
  renderResults();
  updateQueueInfo();
}

function syncGenerationHistory(jobs, session) {
  if (session && S.historySession && session !== S.historySession) {
    S.historyJobs.clear();
    S.historyResults.clear();
    S.seenImages.clear();
    S.seenDone.clear();
    S.visibleFailures.clear();
    S.jobsLoaded = false;
    S.results = [];
    renderResults();
  }
  if (session) S.historySession = session;
  for (const job of jobs) {
    // The computer session determines ownership, so tasks from phone or Web can recover while failed records from old processes stay excluded.
    if (job.history_current === false || (!session && job.history_current !== true)) continue;
    const mode = generationMode(job);
    if (!["txt2img", "img2img", "inpaint"].includes(mode)) continue;
    if (!S.jobsLoaded && !S.historyJobs.has(String(job.id)) && ["done", "failed", "canceled"].includes(job.status)) {
      S.seenDone.add(job.id);
    }
    S.historyJobs.set(String(job.id), mode);
    if (!S.jobsLoaded && job.status === "failed") S.visibleFailures.add(job.id);
  }
}

function syncGenerationResults(jobs) {
  const freshByPool = new Map();
  for (const job of jobs) {
    const mode = S.historyJobs.get(String(job.id));
    if (!mode || generationMode(job) !== mode) continue;
    const fresh = generationResultImages(job)
      .filter(id => !S.deletedImages?.has(Number(id)) && !S.seenImages.has(id));
    fresh.forEach(id => S.seenImages.add(id));
    const pool = generationHistoryPool(mode);
    if (fresh.length) {
      if (!freshByPool.has(pool)) freshByPool.set(pool, []);
      freshByPool.get(pool).push(...fresh);
    }
  }
  for (const [pool, ids] of freshByPool) addResults(ids, pool);
  return freshByPool.size;
}

async function refreshJobs() {
  if (jobsRefreshPending) return;
  jobsRefreshPending = true;
  try {
    const revision = S.jobsRevision;
    const { jobs, queue, offline, history_session } = await api("/api/jobs");
    if (revision !== S.jobsRevision) return;
    if (offline) {
      S.jobsOffline = true;
      clearOfflineGenerationHistory();
      renderGenerationStatus();
      return;
    }
    S.jobsOffline = false;
    syncGenerationHistory(jobs, history_session);
    // Android disconnects can also return an empty queue successfully; only the first online response establishes the PC history baseline, and errors or offline:true do not consume it so queued tasks completing later can still notify.
    if (!S.jobsLoaded && !offline) {
      jobs.filter((job) => ["done", "failed", "canceled"].includes(job.status) && !S.historyJobs.has(String(job.id)))
        .forEach((job) => S.seenDone.add(job.id));
      S.jobsLoaded = true;
    }
    jobs.forEach(job => { job.images = (job.images || []).filter(id => !S.deletedImages?.has(Number(id))); });
    S.jobs = jobs;
    S.queue = queue || { paused: false, reason: "" };
    renderJobs();
    if (syncGenerationResults(jobs) && !window.SDLocal?.active) reloadGallerySoon();
    const running = jobs.find((j) => j.status === "running");
    jobs.filter((j) => j.status === "done" && !S.seenDone.has(j.id)).forEach((job) => {
      S.seenDone.add(job.id);
      if (!job.images.length) {
        toast(uiText("任务已结束，但图库没有可用图片"), "err");
        return;
      }
      if (!window.SDLocal?.active) reloadGallerySoon();
      const label = generationResultLabel(job);
      toast(uiText(label), job.gallery_sync === "error" ? "err" : "ok");
    });
    jobs.filter((j) => !offline && j.status === "failed" && !S.seenDone.has(j.id)).forEach((job) => {
      S.seenDone.add(job.id);
      S.visibleFailures.add(job.id);
      toast(uiText("生成失败：{reason}", {reason: generationFailureReason(job)}), "err");
    });
    if (running) startProgressPoll(running.id); else stopProgressPoll();
    updateQueueInfo();
  } catch {
    S.jobsOffline = true;
    if (window.SDLocal?.active) clearOfflineGenerationHistory();
    renderGenerationStatus();
  } finally {
    jobsRefreshPending = false;
  }
}

let lastJobsMarkup;
function renderJobs() {
  const guard = $("queueGuard");
  if (guard) {
    guard.hidden = !S.queue?.paused;
    $("queueGuardReason").textContent = S.queue?.paused
      ? `${uiText("队列已暂停")}：${uiError(S.queue.reason || "电脑保护已暂停生成，请检查电脑状态后恢复队列")}` : "";
  }
  const label = { queued: "排队", running: "生成中", done: "完成", failed: "失败", canceled: "已取消" };
  const activeJobs = S.jobs
    .filter(job => job.status === "queued" || job.status === "running")
    .sort((a, b) => String(b.created_at || "").localeCompare(String(a.created_at || "")));
  const markup = activeJobs.map((j) => `
    <div class="job ${j.status}">
      <span class="tag">${escapeHtml(uiText(label[j.status] || j.status))}</span>
      <span class="title">${escapeHtml(j.title)}</span>
      <span class="job-count">${j.group_size > 1 ? `${j.images?.length || 0}/${j.group_size} 张` : ""}</span>
      <span class="time">${j.duration ? j.duration + "s" : ""}</span>
      ${["queued", "running"].includes(j.status)
        ? `<button class="ghost small" data-cancel="${j.id}">取消</button>` : ""}
    </div>`).join("");
  if (markup === lastJobsMarkup) return;
  $("jobs").innerHTML = markup;
  lastJobsMarkup = markup;
  $("jobs").querySelectorAll("[data-cancel]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const res = await api(`/api/jobs/${btn.dataset.cancel}/cancel`, { method: "POST" });
      toast(res.ok ? uiText(`已${res.action}`) : uiError(res), res.ok ? "" : "err");
      refreshJobs();
    });
  });

}

function updateQueueInfo() {
  const waiting = S.jobs.filter((j) => j.status === "queued").length;
  const running = S.jobs.some((j) => j.status === "running");
  const interrupt = $("btnInterrupt");
  if (interrupt) {
    interrupt.hidden = !running && !window.SDStudio?.isCreateOpen?.();
    interrupt.disabled = !running;
  }
  const queueText = S.queue?.paused ? uiText("队列已暂停")
    : running ? (waiting ? uiText("生成中，还有 {count} 个排队", {count: waiting}) : uiText("生成中…"))
    : (waiting ? uiText("{count} 个排队", {count: waiting}) : "");
  $("queueInfo").dataset.queueText = queueText;
  renderGenerationStatus();
}

function generationResultLabel(job) {
  if (!job.images?.length) return "任务已结束，但图库没有可用图片";
  if (job.gallery_sync === "off") return "电脑已生成，手机图库缓存已关闭";
  if (job.gallery_sync === "paused") return "电脑已生成，手机图库同步已暂停";
  if (job.gallery_sync === "error") return "电脑已生成，手机图库同步遇到错误";
  if (job.gallery_sync === "pending") return "电脑已生成，等待同步到手机图库";
  return "生成成功";
}

function generationFailureReason(job) {
  const reason = uiError(job);
  return job?.safety_interrupted || /保护|安全阀|电量|禁止出图|运行资源监测失败/.test(job?.error || "")
    ? uiText("电脑保护已停止生成：{reason}", {reason}) : reason;
}

function renderGenerationStatus() {
  const labels = {queued: "排队", running: "生成中", canceled: "已取消"};
  const failure = $("generationFailure");
  const stampOf = job => job?.finished_at || job?.created_at || "";
  const lastFailed = S.jobs.reduce((latest, item) =>
    item.status === "failed" && S.visibleFailures.has(item.id) && (!latest || stampOf(item) > stampOf(latest)) ? item : latest, null);
  if (failure) {
    failure.hidden = !lastFailed;
    const reason = $("generationFailureReason");
    if (reason) reason.textContent = lastFailed ? generationFailureReason(lastFailed) : "";
    const stamp = stampOf(lastFailed);
    const time = failure.querySelector("time");
    time.dateTime = stamp;
    time.textContent = stamp.replace("T", " ").slice(0, 16);
    const retry = $("btnRetryFailure");
    retry.hidden = !lastFailed?.can_retry;
    retry.dataset.jobId = lastFailed?.can_retry ? String(lastFailed.id) : "";
    $("btnClearFailures").hidden = !lastFailed;
  }
  const bottom = $("queueInfo");
  let bottomText = bottom?.dataset.queueText || "";
  document.querySelectorAll("[data-generation-status]").forEach(box => {
    const mode = box.dataset.generationStatus;
    const job = S.jobs.find(item => {
      const jobMode = S.historyJobs.get(String(item.id));
      return jobMode === mode || (mode === "txt2img" && jobMode === "img2img");
    });
    const active = job && ["queued", "running"].includes(job.status);
    const text = !job ? "" : S.jobsOffline && active ? uiText("连接中断，等待确认任务状态")
      : job.status === "done" ? uiText(generationResultLabel(job))
      : job.status === "failed" ? uiText("生成失败：{reason}", {reason: generationFailureReason(job)})
      : uiText(labels[job.status] || "");
    if (mode === "txt2img" && window.SDStudio?.isCreateOpen?.() && !document.documentElement.dataset.editor) {
      const progress = S.generationProgress;
      if (!S.jobsOffline && job?.status === "running" && progress) {
        bottomText = progress.seconds
          ? uiText("生成中 · {percent}% · 约 {seconds} 秒", {percent: progress.pct, seconds: progress.seconds})
          : uiText("生成中 · {percent}%", {percent: progress.pct});
      } else if (text) {
        bottomText = text;
      }
      box.hidden = true;
      return;
    }
    box.hidden = !text;
    box.dataset.status = job?.status || "";
    if (box.textContent !== text) box.textContent = text;
  });
  if (S.queue?.paused) bottomText = `${uiText("队列已暂停")}：${uiError(S.queue.reason)}`;
  if (bottom && bottom.textContent !== bottomText) bottom.textContent = bottomText;
}

async function retryLatestFailure(event) {
  const button = event.currentTarget;
  const jobId = button.dataset.jobId;
  if (!jobId || button.disabled) return;
  button.disabled = true;
  try {
    const response = await api("/api/jobs/" + encodeURIComponent(jobId) + "/retry", {method: "POST"});
    if (!response.ok) throw new Error(response.reason || response.error || "任务不能重试，或已提交过重试");
    const job = S.jobs.find(item => String(item.id) === jobId);
    if (job) job.can_retry = false;
    if (response.job?.id) S.historyJobs.set(String(response.job.id), generationMode(response.job));
    renderGenerationStatus();
    toast("已使用原种子排队，保留已完成图片", "ok");
    await refreshJobs();
  } catch (error) {
    toast(uiError(error), "err");
  } finally {
    button.disabled = false;
  }
}

async function clearFailedHistory(event) {
  const button = event.currentTarget;
  if (button.disabled) return;
  button.disabled = true;
  try {
    const response = await api("/api/jobs/clear-failed", {method: "POST"});
    if (!response.ok || !Array.isArray(response.removed)) {
      throw new Error(response.error || "无法清除失败历史");
    }
    S.jobsRevision++;
    const removed = new Set(response.removed);
    for (const id of removed) {
      S.visibleFailures.delete(id);
      S.seenDone.delete(id);
      S.historyJobs.delete(String(id));
    }
    S.jobs = S.jobs.filter(job => !removed.has(job.id));
    renderGenerationStatus();
    toast("已清除失败历史", "ok");
    await refreshJobs();
  } catch (error) {
    toast(uiError(error), "err");
  } finally {
    button.disabled = false;
  }
}

async function resumeQueue() {
  const button = $("btnResumeQueue");
  button.disabled = true;
  try {
    const res = await api("/api/jobs/resume", { method: "POST" });
    if (!res.ok) throw new Error(res.reason || res.error || "当前资源还不适合继续");
    toast("队列已恢复", "ok");
    await refreshJobs();
  } catch (err) {
    toast(err instanceof TypeError
      ? "无法连接 SD Studio 服务，队列尚未恢复；请重新打开 SD Studio 后再试"
      : err.message, "err");
  }
  finally { button.disabled = false; }
}

function resetProgressDisplay() {
  S.generationProgress = {pct: 0, seconds: 0};
  $("progressBar").style.width = "0%";
  $("progressPct").textContent = "0%";
  $("progressLabel").textContent = uiText("生成中");
  renderGenerationStatus();
}

function startProgressPoll(jobId = "") {
  const key = String(jobId || "");
  if (S.progressJobId !== key) {
    S.progressJobId = key;
    resetProgressDisplay();
  }
  if (S.pollProgress) return;
  S.pollProgress = setInterval(pollProgress, 800);
  pollProgress();
}

function stopProgressPoll() {
  if (S.pollProgress) clearInterval(S.pollProgress);
  S.pollProgress = null;
  S.progressJobId = null;
  S.generationProgress = null;
  $("progressCard").hidden = true;
}

async function pollProgress() {
  try {
    const p = await api("/api/progress?preview=1");
    if (p.offline) { $("progressCard").hidden = true; return; }
    $("progressCard").hidden = false;
    const pct = Math.round((p.progress || 0) * 100);
    $("progressBar").style.width = `${pct}%`;
    $("progressPct").textContent = `${pct}%`;
    const seconds = Math.max(0, Math.round(p.eta_relative || 0));
    S.generationProgress = {pct, seconds};
    renderGenerationStatus();
    $("progressLabel").textContent = seconds
      ? uiText("生成中 · 剩余约 {seconds} 秒", {seconds})
      : uiText("生成中");
    if (p.current_image) {
      $("preview").src = `data:image/png;base64,${p.current_image}`;
      $("preview").hidden = false;
    }
  } catch { /* Ignore transient errors. */ }
}

function addResults(ids, mode = S.historyMode) {
  const pool = generationHistoryPool(mode);
  const previous = S.historyResults.get(pool) || [];
  S.historyResults.set(pool, [...new Set([...ids, ...previous])]
    .filter(id => !S.deletedImages?.has(Number(id))).slice(0, 24));
  if (pool === generationHistoryPool(S.historyMode)) beginGenerationHistory(S.historyMode);
}

function renderResults() {
  $("resultsEmpty").hidden = S.results.length > 0;
  const seen = new Set();
  const items = [];
  for (const id of S.results) {
    const item = S.index.get(id) || { id };
    if (item.group_size > 1 && item.group_id) {
      if (seen.has(item.group_id)) continue;
      const group = S.gallery.items.find((row) => row.group_id === item.group_id);
      if (group?.members) { items.push(group); seen.add(item.group_id); continue; }
    }
    items.push(item);
  }
  $("results").innerHTML = items.map(cardHtml).join("");
  bindCards($("results"));
  $("resultHint").textContent = S.results.length ? `${S.results.length} 张 · 点开可一键高清` : "";
}

/* Gallery */

function remember(items) {
  (items || []).forEach((item) => {
    if (!item?.id) return;
    (item.members || []).forEach((member) => S.index.set(member.id, member));
    S.index.set(item.id, item);
  });
}

function cardIds(item) {
  return (item?.members || [item]).filter(Boolean).map((member) => Number(member.id));
}

// Deletion updates only affected cards, preserving loaded pages and scroll position.
function removeGalleryImages(ids) {
  ids = ids.map(Number);
  const removed = new Set(ids);
  S.deletedImages ||= new Set();
  ids.forEach(id => S.deletedImages.add(id));
  let jobsChanged = false;
  (S.jobs || []).forEach(job => {
    const images = job.images || [], kept = images.filter(id => !removed.has(Number(id)));
    if (kept.length !== images.length) { job.images = kept; jobsChanged = true; }
  });
  if (jobsChanged) renderJobs();
  for (const id of ids) { S.index.delete(id); detailView.cache.delete(id); S.picked.delete(id); }
  const oldResults = S.results.length;
  S.results = S.results.filter(id => !removed.has(id));
  S.detailSeq = (S.detailSeq || []).filter(id => !removed.has(id));
  const oldLength = S.gallery.items.length;
  const cards = new Map([...$("galleryGrid").querySelectorAll(".card")].map(card => [Number(card.dataset.id), card]));
  S.gallery.items = S.gallery.items.flatMap(item => {
    if (!item.members?.length) return removed.has(item.id) ? [] : [item];
    const members = item.members.filter(member => !removed.has(member.id));
    if (members.length === item.members.length) return [item];
    const card = cards.get(Number(item.id));
    if (!members.length) { card?.remove(); return []; }
    const updated = { ...item, id: members[0].id, members };
    S.index.set(updated.id, updated);
    if (card) card.outerHTML = cardHtml(updated);
    return [updated];
  });
  cards.forEach(card => {
    if (removed.has(Number(card.dataset.id))) card.remove();
  });
  const lost = oldLength - S.gallery.items.length;
  S.gallery.offset = Math.max(0, S.gallery.offset - lost);
  S.gallery.total = Math.max(0, S.gallery.total - lost);
  $("galleryCount").textContent = `(${S.gallery.total})`;
  $("galleryCountMini").textContent = S.gallery.total ? `(${S.gallery.total})` : "";
  if (S.group) {
    S.group.members = S.group.members.filter(member => !removed.has(member.id));
    if (S.group.members.length) openGalleryGroup(S.group);
    else closeGalleryGroup();
  }
  bindCards($("galleryGrid"));
  if (oldResults !== S.results.length) renderResults();
  updateBatchBar();
}

async function deleteCurrentImage() {
  if (!S.detail || detailView.deleting.has(S.detail.id)) return;
  if (!await uiConfirm("永久删除这张图片及原文件？删除后无法从回收站恢复。")) return;
  const dead = S.detail.id, token = detailView.token, native = detailView.nativeViewer;
  const seq = [...(S.detailSeq || [])], at = seq.indexOf(dead);
  const neighbor = at >= 0 ? (seq[at - 1] ?? seq[at + 1] ?? null) : null;
  detailView.deleting.add(dead);
  try {
    const res = await api(`/api/gallery/${dead}/delete`, { method: "POST" });
    if (!res.ok) return toast(uiError(res.reason || res.error ? res : "删除失败"), "err");
    removeGalleryImages([dead]);
    toast("已永久删除", "ok");
    // A request may return or navigate to another image meanwhile, so a stale delete result must not open a window.
    if (detailView.token !== token || detailView.id !== dead || $("modal").hidden) return;
    if (neighbor !== null && S.detailSeq.includes(neighbor)) await openDetail(neighbor, S.detailSeq, native);
    else closeModal(true);
  } catch (error) { toast(uiError(error), "err"); }
  finally { detailView.deleting.delete(dead); }
}

async function deleteGalleryGroup() {
  const group = S.group;
  if (!group || group.deleting) return;
  const ids = cardIds(group);
  if (!await uiConfirm(
    "永久删除整组 {n} 张图片及原文件？删除后无法从回收站恢复。",
    "确认操作", {n: ids.length},
  )) return;
  group.deleting = true;
  try {
    const res = await deleteGalleryChunk(ids);
    if (!res.ok) return toast(uiError(res.error ? res : "删除失败"), "err");
    const deleted = [...(res.deleted_ids || ((res.done ?? res.deleted) === ids.length ? ids : [])), ...(res.missing_ids || [])];
    removeGalleryImages(deleted);
    if (deleted.includes(detailView.id)) closeModal(true);
    if (deleted.length !== ids.length) { await loadGallery(true, true); return toast("部分图片未删除，请检查后重试", "err"); }
    toast(uiText("已永久删除整组 {count} 张", {count: ids.length}), "ok");
  } catch (error) { toast(uiError(error), "err"); }
  finally { group.deleting = false; }
}

function closeGalleryGroup() {
  $("galleryGroupModal").hidden = true;
  document.body.classList.remove("gallery-group-open");
  S.group = null;
  disarmModalHistory();
}

function openGalleryGroup(item) {
  S.group = item;
  document.body.classList.add("gallery-group-open");
  $("galleryGroupTitle").textContent = `${item.group_size} 张一组 · ${item.members.length} 张已保存`;
  $("galleryGroupGrid").innerHTML = Array.from({ length: item.group_size }, (_, index) => {
    const member = item.members.find((row) => Number(row.group_index) === index);
    return member ? cardHtml({ ...member, members: undefined })
      : `<div class="group-placeholder">第 ${index + 1} 张未完成</div>`;
  }).join("");
  bindCards($("galleryGroupGrid"));
  $("galleryGroupModal").hidden = false;
  armModalHistory();
}

// The gallery starts collapsed each time, and an expansion lasts only until the page refreshes.
function setGalleryCollapsed(collapsed) {
  document.body.classList.toggle("gallery-collapsed", collapsed);
  $("btnGalleryToggle")?.setAttribute("aria-expanded", collapsed ? "false" : "true");
  document.dispatchEvent(new Event("sd-gallery-toggle"));
  if (!collapsed) {
    if (!S.gallery.loaded) loadGallery(true).catch(error => toast(uiError(error), "err"));
    else queueGalleryAutoLoad();
  }
}

// Confirmation dialogs are in-app; Esc, back, and cancel perform no action.
function uiConfirm(
  message,
  title = "确认操作",
  fields = {},
  detail = "",
  detailFields = {},
  confirmLabel = "确认",
) {
  return new Promise(resolve => {
    const dialog = document.createElement("dialog");
    dialog.className = "studio-confirm";
    const heading = document.createElement("h2");
    const text = document.createElement("p");
    const actions = document.createElement("div"); actions.className = "studio-confirm-actions";
    const cancel = document.createElement("button");
    const accept = document.createElement("button");
    cancel.className = "ghost";
    accept.className = "accent";
    actions.append(cancel, accept); dialog.append(heading, text, actions); document.body.append(dialog);
    const render = () => {
      heading.textContent = uiText(title);
      const main = uiText(message, fields);
      const extra = detail ? uiText(detail, detailFields) : "";
      text.textContent = [main, extra].filter(Boolean).join("\n");
      cancel.textContent = uiText("取消");
      accept.textContent = uiText(confirmLabel);
    };
    render();
    document.addEventListener("sd-languagechange", render);
    const finish = ok => {
      document.removeEventListener("sd-languagechange", render);
      dialog.close();
      afterOverlayExit(dialog, () => dialog.remove());
      resolve(ok);
    };
    cancel.onclick = () => finish(false); accept.onclick = () => finish(true);
    dialog.addEventListener("cancel", event => { event.preventDefault(); finish(false); });
    dialog.addEventListener("click", event => { if (event.target === dialog) {
      const box = dialog.getBoundingClientRect();
      if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) finish(false);
    }});
    dialog.showModal(); cancel.focus();
  });
}

/* Gallery multi-select. */

function selectMode() {
  return document.body.classList.contains("gallery-select");
}

let galleryPickGeneration = 0;
let gallerySelectionMotion;
function setSelectMode(on) {
  if (!on && S.picked.size && (galleryBatchBusy || galleryDownloadBusy)) { cancelGalleryOperation(); return; }
  const wasOn = selectMode();
  document.body.classList.toggle("gallery-select", on);
  $("batchBar").hidden = !on;
  const sheet = $("gallerySelectionSheet");
  if (sheet) {
    sheet.hidden = !on;
    if (!on) gallerySelectionMotion?.cancel();
    else if (!wasOn && sheet.animate && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
      gallerySelectionMotion = sheet.animate([{transform: "translateY(36px)"}, {transform: "translateY(0)"}],
        {duration: 260, easing: "cubic-bezier(.22,.75,.22,1)"});
    }
  }
  $("btnPickMode").textContent = on ? "批量选择" : "多选";
  $("btnPickMode").setAttribute("aria-pressed", String(on));
  if (on) $("btnPickMode").setAttribute("title", "每次选择 20 个图片或图组");
  else $("btnPickMode").removeAttribute("title");
  if (!on) { galleryPickGeneration++; S.picked.clear(); }
  document.querySelectorAll("#galleryGrid .card, #galleryGroupGrid .card").forEach((card) => {
    const id = Number(card.dataset.id);
    card.classList.toggle("picked", cardIds(S.index.get(id)).every((member) => S.picked.has(member)));
  });
  updateBatchBar();
}

let galleryPickBatchBusy = false;
async function pickNextGalleryBatch(batchSize = 20) {
  if (!selectMode() || galleryBatchBusy || galleryDownloadBusy || galleryPickBatchBusy) return;
  const target = Math.max(1, Number(batchSize) || 20);
  const generation = galleryPickGeneration;
  galleryPickBatchBusy = true;
  updateBatchBar();
  try {
    let pickedUnits = 0;
    const groupModal = $("galleryGroupModal");
    if (groupModal && !groupModal.hidden && S.group?.members?.length) {
      for (const member of S.group.members) {
        const id = Number(member.id);
        if (!Number.isFinite(id) || S.picked.has(id)) continue;
        S.picked.add(id);
        pickedUnits += 1;
        if (pickedUnits >= target) break;
      }
    } else {
      const pickLoaded = () => {
        for (const item of S.gallery.items) {
          const ids = cardIds(item);
          if (!ids.length || ids.every((member) => S.picked.has(member))) continue;
          ids.forEach((member) => S.picked.add(member));
          pickedUnits += 1;
          if (pickedUnits >= target) break;
        }
      };
      pickLoaded();
      while (pickedUnits < target && S.gallery.offset < S.gallery.total
          && selectMode() && !galleryBatchBusy && !galleryDownloadBusy) {
        const prevOffset = S.gallery.offset;
        if (galleryLoading && galleryLoadPromise) {
          await galleryLoadPromise.catch(() => {});
        } else {
          await loadGallery(false).catch(() => {});
        }
        if (generation !== galleryPickGeneration || !selectMode() || galleryBatchBusy || galleryDownloadBusy) return;
        if (S.gallery.error || S.gallery.offset <= prevOffset) break;
        pickLoaded();
      }
    }
    document.querySelectorAll("#galleryGrid .card").forEach((card) => {
      const id = Number(card.dataset.id);
      card.classList.toggle("picked", cardIds(S.index.get(id) || {id}).every((member) => S.picked.has(member)));
    });
    document.querySelectorAll("#galleryGroupGrid .card").forEach((card) => {
      const id = Number(card.dataset.id);
      card.classList.toggle("picked", S.picked.has(id));
    });
  } finally {
    galleryPickBatchBusy = false;
    updateBatchBar();
  }
}

window.SDGallerySelect = function (id) {
  id = Number(id);
  if (!S.index.has(id)) return false;
  setSelectMode(true);
  cardIds(S.index.get(id)).forEach(member => S.picked.add(member));
  document.querySelectorAll(`.card[data-id="${id}"]`).forEach(card => card.classList.add("picked"));
  updateBatchBar();
  return true;
};

function updateBatchBar() {
  $("batchPickedCount").textContent = `已选 ${S.picked.size} 张`;
  if (!galleryBatchBusy && !galleryDownloadBusy) $("gallerySelectionCount").textContent = `已选 ${S.picked.size} 张`;
  $("gallerySelectionCancel").textContent = uiText(galleryBatchBusy || galleryDownloadBusy ? "停止处理" : "取消");
  $("gallerySelectionCancel").disabled = (galleryBatchBusy || galleryDownloadBusy) && galleryCancelRequested;
  if ($("btnPickMode")) $("btnPickMode").disabled = selectMode() && (galleryBatchBusy || galleryDownloadBusy || galleryPickBatchBusy);
  for (const id of ["gallerySelectionDownload", "gallerySelectionDelete"]) $(id).disabled = S.picked.size === 0 || galleryBatchBusy || galleryDownloadBusy;
  for (const id of ["btnBatchFav", "btnBatchExport", "btnBatchDelete"]) {
    $(id).disabled = S.picked.size === 0 || galleryBatchBusy || galleryDownloadBusy;
  }
}

let galleryBatchBusy = false;
let galleryCancelRequested = false, gallerySaveRequest = "", galleryOperationTimer;
const galleryDeleteOperations = new Map();
function cancelGalleryOperation() {
  if (!galleryBatchBusy && !galleryDownloadBusy) return setSelectMode(false);
  galleryCancelRequested = true;
  if (gallerySaveRequest) window.SDShell?.cancelGallerySave?.(gallerySaveRequest);
  updateBatchBar();
}
function galleryOperationState(active, total = 0) {
  clearInterval(galleryOperationTimer);
  window.SDShell?.galleryOperation?.(active);
  const progress = $("gallerySelectionProgress");
  progress.hidden = !active;
  if (active) {
    galleryCancelRequested = false;
    progress.max = total; progress.value = 0;
    $("gallerySelectionCount").textContent = uiText("已处理 {done}/{total} 张", {done: 0, total});
    galleryOperationTimer = setInterval(() => window.SDShell?.galleryOperation?.(true), 2000);
  }
}
function galleryOperationProgress(done, total, saved = false) {
  const text = uiText(saved ? "已保存 {done}/{total} 张" : "已处理 {done}/{total} 张", {done, total});
  if ($("gallerySelectionCount").textContent !== text) $("gallerySelectionCount").textContent = text;
  $("gallerySelectionProgress").max = total;
  $("gallerySelectionProgress").value = done;
}
async function deleteGalleryChunk(ids, progress) {
  const key = ids.join(",");
  let operation = galleryDeleteOperations.get(key);
  if (!operation) {
    operation = {request: `delete_${Date.now()}_${Math.random().toString(36).slice(2)}`};
    if (galleryDeleteOperations.size >= 64) galleryDeleteOperations.delete(galleryDeleteOperations.keys().next().value);
    galleryDeleteOperations.set(key, operation);
  }
  let cancelled = false, errors = 0;
  while (true) {
    try {
      let state;
      if (!operation.id) {
        state = await api("/api/gallery/batch", {method: "POST", body: JSON.stringify({ids, action: "delete", async: true, request_id: operation.request})});
        if (!state.operation_id) { galleryDeleteOperations.delete(key); return state; } // Compatibility with older computers.
        operation.id = state.operation_id;
      } else if (galleryCancelRequested && !cancelled) {
        state = await api("/api/gallery/batch/cancel", {method: "POST", body: JSON.stringify({id: operation.id})});
        cancelled = true;
      } else state = await api(`/api/gallery/batch/status?id=${encodeURIComponent(operation.id)}`);
      if (state.expired) { operation.id = ""; continue; }
      if (!state.ok) throw new Error(state.error || "操作失败");
      errors = 0; progress?.(state.processed || 0);
      if (state.done) { galleryDeleteOperations.delete(key); return {...state.result, cancelled: state.cancelled}; }
    } catch (error) {
      if (++errors >= 3) throw error; // Keep operation so retries query the same task and avoid duplicate submission.
    }
    await new Promise(resolve => setTimeout(resolve, 300));
  }
}
async function batchAction(action) {
  if (galleryBatchBusy || galleryDownloadBusy) return;
  const ids = [...S.picked];
  if (!ids.length) return toast("先选几张", "err");
  if (action === "delete") {
    // State clearly that source files are deleted: imported history images also permanently delete originals under sd/out.
    const imported = ids.filter((id) => !/\\data\\images\\/i.test(S.index.get(id)?.path || "")).length;
    if (!await uiConfirm(
      "永久删除选中的 {n} 张图片及原文件？删除后无法从回收站恢复。",
      "确认操作", {n: ids.length},
      imported ? "包含 {n} 张导入图，也会永久删除原文件。" : "",
      {n: imported},
    )) return;
  }
  galleryBatchBusy = true; galleryOperationState(true, ids.length); updateBatchBar();
  galleryLoadController?.abort(); ++galleryLoadToken; galleryLoading = false;
  let done = 0;
  try {
    // Bounded batches keep the phone gateway responsive; remove only confirmed IDs from the selection and allow retry after failures or disconnects.
    for (let offset = 0; offset < ids.length; offset += 100) {
      if (galleryCancelRequested) break;
      const chunk = ids.slice(offset, offset + 100);
      const res = action === "delete"
        ? await deleteGalleryChunk(chunk, processed => galleryOperationProgress(done + processed, ids.length))
        : await api("/api/gallery/batch", {method: "POST", body: JSON.stringify({ids: chunk, action})});
      if (!res.ok) throw new Error(res.error || "操作失败");
      const confirmed = action === "delete"
        ? [...(res.deleted_ids || []), ...(res.missing_ids || [])]
        : chunk.slice(0, res.done || 0);
      const confirmedSet = new Set(confirmed);
      const acknowledged = new Set(chunk.filter(id => confirmedSet.has(id)));
      if (action === "delete") removeGalleryImages([...acknowledged]);
      else for (const id of acknowledged) {
        const item = S.index.get(id); if (item) item.favorite = action === "favorite" ? 1 : 0;
      }
      acknowledged.forEach(id => S.picked.delete(id)); done += acknowledged.size;
      galleryOperationProgress(done, ids.length);
      await new Promise(resolve => setTimeout(resolve, 16));
      if (res.cancelled) break;
    }
    const failed = ids.length - done;
    toast(uiText("已处理 {done} 张，未完成 {failed} 张", {done, failed}), failed ? "err" : "ok");
    if (!S.picked.size) setSelectMode(false);
    if (action !== "delete") await loadGallery(true, true);
    refreshStatus();
  } catch (err) {
    toast(uiError(err), "err");
  } finally { galleryBatchBusy = false; galleryOperationState(false); updateBatchBar(); queueGalleryAutoLoad(); }
}

async function exportPicked() {
  const ids = [...S.picked];
  if (!ids.length) return toast("先选几张", "err");
  const btn = $("btnBatchExport");
  btn.disabled = true;
  btn.textContent = "打包中…";
  try {
    const res = await api("/api/gallery/export", {
      method: "POST", body: JSON.stringify({ ids }),
    });
    if (!res.ok) { toast(uiError(res), "err"); return false; }
    window.location.href = `/api/export/${encodeURIComponent(res.file)}`;
    toast(uiText("已打包 {count} 张（{size} MB），开始下载", {count: res.count, size: res.size_mb}), "ok");
    return true;
  } catch (err) {
    toast(uiError(err), "err");
    return false;
  } finally {
    btn.disabled = false;
    btn.textContent = "导出 ZIP";
  }
}

let galleryDownloadBusy = false;
async function downloadGalleryPicked() {
  if (galleryBatchBusy || galleryDownloadBusy || !S.picked.size) return;
  galleryDownloadBusy = true;
  $("gallerySelectionDownload").disabled = true;
  try {
    const ids = [...S.picked];
    galleryOperationState(true, ids.length); updateBatchBar();
    if (window.SDLocal?.active) {
      if (typeof window.SDShell?.saveGalleryImages !== "function") throw new Error("请先更新安卓应用再批量保存图片");
      let existing = {};
      try { existing = JSON.parse(window.SDShell.gallerySaveStatus?.("") || "{}"); } catch (_) {}
      const resume = existing.request && !existing.finished;
      const request = resume ? existing.request : `gallery_${Date.now()}`;
      gallerySaveRequest = request;
      await new Promise((resolve, reject) => {
        let timer, finished = false, lastState = Date.now();
        const finish = error => {
          if (finished) return; finished = true; clearInterval(timer);
          delete window.SDGallerySaveProgress;
          error ? reject(error) : resolve();
        };
        window.SDGallerySaveProgress = (id, result) => {
          if (id !== request) return;
          galleryOperationProgress(result.saved, result.total, true);
          (result.saved_ids || []).forEach(image => S.picked.delete(image));
          if (result.finished) {
            const failed = new Set(result.failed || []);
            if (!result.saved_ids && !result.cancelled) ids.forEach(image => { if (!failed.has(image)) S.picked.delete(image); });
            const remaining = result.total - result.saved;
            toast(uiText("已保存 {done} 张，未完成 {failed} 张", {done: result.saved, failed: remaining}), remaining ? "err" : "ok");
            finish();
          }
        };
        if (typeof window.SDShell.gallerySaveStatus !== "function") return finish(new Error("请先更新安卓应用再批量保存图片"));
        timer = setInterval(() => {
          try {
            const state = JSON.parse(window.SDShell.gallerySaveStatus(request) || "{}");
            if (state.request === request) { lastState = Date.now(); window.SDGallerySaveProgress?.(request, state); }
            else if (Date.now() - lastState > 30000) finish(new Error("保存任务无响应，未完成图片已保留，请重试"));
          } catch (_) { /* Continue when either push or query succeeds. */ }
        }, 350);
        if (resume) window.SDGallerySaveProgress(request, existing);
        else if (!window.SDShell.saveGalleryImages(request, JSON.stringify(ids))) {
          finish(new Error("保存任务正在进行，请稍后重试"));
        }
      });
      if (!S.picked.size) setSelectMode(false);
      return;
    }
    if (ids.length === 1) {
      window.location.href = `/api/download/${ids[0]}`;
      setSelectMode(false);
    } else if (await exportPicked()) setSelectMode(false);
  } catch (error) { toast(uiError(error), "err"); } finally {
    galleryDownloadBusy = false;
    gallerySaveRequest = ""; galleryOperationState(false);
    updateBatchBar();
  }
}

function cardHtml(itemOrId) {
  const id = typeof itemOrId === "number" ? itemOrId : itemOrId.id;
  const item = typeof itemOrId === "object" ? itemOrId : (S.index.get(id) || {});
  const badge = item.width ? `${item.width}×${item.height}` : "";
  if (item.members?.length) {
    return `<div class="card group-card" data-id="${id}"><div class="group-mosaic">${
      Array.from({ length: item.group_size }, (_, index) => {
        const member = item.members.find((row) => Number(row.group_index) === index);
        return member ? `<img src="/api/thumb/${member.id}" loading="lazy" decoding="async" alt="第 ${index + 1} 张">`
          : `<span class="group-tile-empty"></span>`;
      }).join("")}</div><span class="pick" aria-hidden="true"></span><span class="badge">${item.members.length}/${item.group_size} 张</span></div>`;
  }
  return `<div class="card" data-id="${id}">
    <img src="/api/thumb/${id}" loading="lazy" decoding="async" alt="" onerror="this.closest('.card').remove()">
    <span class="pick" aria-hidden="true"></span>
    ${badge ? `<span class="badge">${badge}</span>` : ""}
    ${item.favorite ? `<span class="fav">★</span>` : ""}
  </div>`;
}

function bindCards(root) {
  root.querySelectorAll(".card:not([data-card-bound])").forEach((card) => {
    card.dataset.cardBound = "1";
    const id = Number(card.dataset.id);
    if (root.id === "galleryGrid") card.dataset.signature = galleryRowSignature(S.index.get(id) || {id});
    if (S.picked.has(id)) card.classList.add("picked");
    let holdTimer, holdStart, held = false;
    const clearHold = () => { clearTimeout(holdTimer); holdTimer = null; };
    card.addEventListener("pointerdown", event => {
      if (event.button !== 0 || !document.documentElement.classList.contains("mobile")) return;
      held = false; holdStart = {x: event.clientX, y: event.clientY};
      clearHold();
      holdTimer = setTimeout(() => {
        held = true;
        if (!selectMode()) setSelectMode(true);
        cardIds(S.index.get(id) || {id}).forEach(member => S.picked.add(member));
        card.classList.add("picked"); updateBatchBar();
      }, 420);
    });
    card.addEventListener("pointermove", event => {
      if (holdStart && Math.hypot(event.clientX - holdStart.x, event.clientY - holdStart.y) > 10) clearHold();
    });
    ["pointerup", "pointercancel", "pointerleave"].forEach(type => card.addEventListener(type, clearHold));
    card.addEventListener("contextmenu", event => {
      if (document.documentElement.classList.contains("mobile")) event.preventDefault();
    });
    card.addEventListener("click", () => {
      if (held) { held = false; return; }
      const item = S.index.get(id);
      if (selectMode()) {                 // In multi-select, tap toggles selection and does not open the large image.
        const ids = root.id === "galleryGroupGrid" ? [id] : cardIds(item || { id });
        const selected = ids.every((member) => S.picked.has(member));
        ids.forEach((member) => selected ? S.picked.delete(member) : S.picked.add(member));
        card.classList.toggle("picked", !selected);
        updateBatchBar();
        return;
      }
      if (root.id !== "galleryGroupGrid" && item?.members?.length) return openGalleryGroup(item);
      const seq = root.id === "galleryGroupGrid" ? cardIds(S.group)
        : root.id === "results" ? [...S.results] : S.gallery.items.flatMap(cardIds);
      openDetail(id, seq);
    });
  });
}

let galleryLoadToken = 0;
let galleryLoadController = null;
let galleryLoading = false;
let galleryLoadPromise = null;
let galleryAutoFrame = 0;
function queueGalleryAutoLoad() {
  if (galleryAutoFrame) return;
  galleryAutoFrame = requestAnimationFrame(() => {
    galleryAutoFrame = 0;
    const panel = document.querySelector(".gallery-panel"), sentinel = $("gallerySentinel");
    if (!panel || !sentinel || !panel.getClientRects().length || galleryLoading || galleryBatchBusy || galleryDownloadBusy || S.gallery.error
        || !S.gallery.loaded || S.gallery.offset >= S.gallery.total) return;
    const near = panel.scrollHeight > panel.clientHeight + 4
      ? panel.scrollHeight - panel.scrollTop - panel.clientHeight < 600
      : sentinel.getBoundingClientRect().top < window.innerHeight + 600;
    if (near) loadGallery(false).catch(() => {});
  });
}

function renderGalleryRows(items) {
  const grid = $("galleryGrid"), existing = new Map([...grid.children].map(node => [Number(node.dataset.id), node]));
  const fragment = document.createDocumentFragment();
  for (const item of items) {
    const signature = galleryRowSignature(item);
    let card = existing.get(item.id);
    if (!card || card.dataset.signature !== signature) {
      const holder = document.createElement("div"); holder.innerHTML = cardHtml(item); card = holder.firstElementChild;
      card.dataset.signature = signature;
    }
    fragment.append(card);
  }
  grid.replaceChildren(fragment);
}
function galleryRowSignature(item) {
  return JSON.stringify([item.width, item.height, item.favorite, item.group_size, item.members?.map(m => [m.id, m.group_index])]);
}

async function loadGallery(reset = false, preserve = false) {
  if (reset) galleryPickGeneration++;
  if (galleryBatchBusy || galleryDownloadBusy) return;
  let scrollY = window.scrollY || 0;
  const panel = document.querySelector(".gallery-panel");
  let panelScroll = panel?.scrollTop || 0;
  if (galleryLoading && !reset) return galleryLoadPromise;
  galleryLoadController?.abort();
  const token = ++galleryLoadToken;
  galleryLoadController = new AbortController();
  galleryLoading = true;
  const run = (async () => {
    $("gallerySentinel").textContent = uiText("正在读取下一组图片…");
    S.gallery.error = false;
    const params = new URLSearchParams({
      limit: S.gallery.limit,
      offset: reset ? 0 : S.gallery.offset,
      query: $("galleryQuery").value.trim(),
      favorite: S.favOnly ? "1" : "0",
      grouped: "1",
    });
    try {
      const data = await api(`/api/gallery?${params}`, { signal: galleryLoadController.signal });
      if (token !== galleryLoadToken) return;
      if (preserve && reset) {
        const target = Math.min(S.gallery.offset, data.total);
        while (data.items.length < target) {
          params.set("offset", data.items.length);
          const page = await api(`/api/gallery?${params}`, { signal: galleryLoadController.signal });
          if (token !== galleryLoadToken) return;
          if (!page.items.length) break;
          data.items.push(...page.items);
          data.total = page.total;
        }
      }
      // Users can still scroll during network requests; anchor to DOM position before modification rather than pulling back to the position at request start.
      if (preserve) { scrollY = window.scrollY || 0; panelScroll = panel?.scrollTop || 0; }
      S.gallery.total = data.total;
      remember(data.items);
      const known = new Set(reset ? [] : S.gallery.items.map((item) => item.id));
      const incoming = data.items.map(item => item.members?.length
        ? {...item, members: item.members.filter(member => !S.deletedImages?.has(Number(member.id)))} : item).filter((item) => {
        if (S.deletedImages?.has(Number(item.id)) && !item.members?.length) return false;
        if (item.members && !item.members.length) return false;
        if (item.members?.length && S.deletedImages?.has(Number(item.id))) item.id = item.members[0].id;
        if (known.has(item.id)) return false;
        known.add(item.id); return true;
      });
      S.gallery.items = reset ? incoming : [...S.gallery.items, ...incoming];
      S.gallery.offset = (reset ? 0 : S.gallery.offset) + data.items.length;
      if (reset) {
        if (preserve) renderGalleryRows(incoming);
        else $("galleryGrid").innerHTML = incoming.map(cardHtml).join("");
        detailView.cache.clear();
      } else {
        // Preserve displayed nodes, decoded results, and scroll position; loading more only appends new cards.
        $("galleryGrid").insertAdjacentHTML("beforeend", incoming.map(cardHtml).join(""));
      }
      bindCards($("galleryGrid"));
      if (S.group) {
        const refreshed = S.gallery.items.find((item) => item.group_id === S.group.group_id);
        if (refreshed?.members) openGalleryGroup(refreshed);
      }
      $("galleryCount").textContent = `(${S.gallery.total})`;
      $("galleryCountMini").textContent = S.gallery.total ? `(${S.gallery.total})` : "";
      updateBatchBar();
      S.gallery.loaded = true;
      $("gallerySentinel").textContent = "";
      renderResults();   // Redraw the result area after gallery refresh so cards use the true aspect ratio of new images.
      if (preserve) { if (panel) panel.scrollTop = panelScroll; window.scrollTo?.(0, scrollY); }
      renderGalleryHint();
    } catch (error) {
      if (token !== galleryLoadToken || error.name === "AbortError") return;
      S.gallery.error = true;
      $("gallerySentinel").textContent = uiText("读取失败，滚动以重试");
      throw error;
    } finally {
      if (token === galleryLoadToken) {
        galleryLoading = false;
        galleryLoadPromise = null;
        queueGalleryAutoLoad();
      }
    }
  })();
  galleryLoadPromise = run;
  return run;
}

// When a batch of images finishes, refreshJobs asks to redraw the whole wall once per image and redecodes hundreds of thumbnails each time, making phones slower; merge requests within 1.2 seconds into one redraw.
const reloadGallerySoon = debounce(() => { if (!galleryBatchBusy) loadGallery(true, true).catch(() => {}); }, 1200);

/* Details. */

const detailView = { id: null, token: 0, controller: null, cache: new Map(), nativeViewer: false, deleting: new Set() };
let nativeDetailsExit;
let nativeCloseToken = 0;
let nativeCloseTimer = null;

function cancelPendingNativeClose() {
  ++nativeCloseToken;
  clearTimeout(nativeCloseTimer);
  nativeCloseTimer = null;
  window.SDNativeViewerResumed = null;
}

async function openNativeDetails(id, seq) {
  cancelPendingNativeClose();
  nativeDetailsExit?.cancel();
  nativeDetailsExit = null;
  window.SDNativeDetailsReady = null;
  detailView.nativeViewer = true;
  const modal = $("modal");
  modal.classList.remove("details-closing", "sheet-open");
  modal.classList.add("native-details");
  await openDetail(id, seq, true);
  if (detailView.nativeViewer && detailView.id === Number(id) && !modal.hidden) {
    const img = $("modalImg");
    if (img && img.src) {
      try {
        if (!img.complete) {
          await Promise.race([
            new Promise((resolve) => {
              img.addEventListener("load", resolve, { once: true });
              img.addEventListener("error", resolve, { once: true });
            }),
            new Promise((resolve) => setTimeout(resolve, 600)),
          ]);
        }
        if (img.decode) {
          await Promise.race([img.decode().catch(() => {}), new Promise((resolve) => setTimeout(resolve, 300))]);
        }
      } catch (_) {}
    }
    const openSheet = () => {
      if (!detailView.nativeViewer || detailView.id !== Number(id) || modal.hidden || modal.classList.contains("details-closing")) return;
      window.SDNativeDetailsReady = null;
      requestAnimationFrame(() => {
        if (!detailView.nativeViewer || detailView.id !== Number(id) || modal.hidden || modal.classList.contains("details-closing")) return;
        modal.classList.add("sheet-open");
        $("btnSheet").textContent = "收起详情";
      });
    };
    if (Number(window.SDShell?.version?.() || 0) >= 232) {
      window.SDNativeDetailsReady = openSheet;
    } else {
      openSheet();
    }
    return true;
  }
  return false;
}

function collapseDetails() {
  const modal = $("modal");
  if (detailView.nativeViewer) {
    if (nativeDetailsExit) return;
    const sheet = modal.querySelector(".modal-side");
    if (!sheet.animate || matchMedia("(prefers-reduced-motion: reduce)").matches) {
      closeModal();
      return;
    }
    modal.classList.add("details-closing");
    nativeDetailsExit = sheet.animate(
      [{transform: getComputedStyle(sheet).transform}, {transform: "translateY(100%)"}],
      {duration: 220, easing: "ease-in", fill: "forwards"});
    nativeDetailsExit.onfinish = () => closeModal();
    return;
  }
  modal.classList.remove("sheet-open");
  $("btnSheet").textContent = "详情";
}

function cancelDetailLoad() {
  ++detailView.token;
  detailView.controller?.abort();
  detailView.id = null;
}

function renderImageMetadata(row) {
  const loras = safeJson(row.loras) || [];
  const hires = safeJson(row.hires);
  const saved = safeJson(row.generation_settings) || {};
  const ref = saved.reference_image && typeof saved.reference_image === "object"
    ? saved.reference_image : null;
  let referenceText = "";
  if (ref && (ref.source_id != null || ref.upload_id)) {
    const target = ref.source_id != null ? `#${ref.source_id}` : uiText("已上传图片");
    const strength = ref.strength != null && Number.isFinite(Number(ref.strength))
      ? ` · ${uiText("强度")} ${Number(ref.strength).toFixed(2)}`
      : "";
    referenceText = `${target}${strength}`;
  } else if ((row.source === "img2img" || row.source === "inpaint") && String(row.batch || "").startsWith("job:")) {
    referenceText = `#${String(row.batch).slice(4)}`;
  } else if (row.source === "img2img") {
    referenceText = uiText("已上传图片");
  }
  const sources = {
    generate: "客户端出图", img2img: "图生图", inpaint: "局部重绘",
    upscale: "高清放大", import_manifest: "历史导入（任务单）", import_png: "历史导入（PNG）",
    comfyui: "ComfyUI 自建工作流",
  };
  const fields = [
    ["来源", sources[row.source] || row.source],
    ["尺寸", row.width ? `${row.width}×${row.height}` : ""],
    ["底模", row.model, true],
    ["LoRA", loras.map(loraWeightSummary).join("\n"), true],
    ["采样器", [row.sampler, row.scheduler].filter(Boolean).join(" / "), true],
    ["步数 / CFG", [row.steps, row.cfg].filter(v => v != null).join(" / ")],
    ["种子", row.seed],
    ["耗时", row.seconds ? `${row.seconds}s` : ""],
    ["图像放大", row.upscaler || (hires ? `${hires.upscaler} ×${hires.scale}` : ""), true],
    ["细节修复", row.adetailer ? `ADetailer ${row.adetailer}` : "未使用", !!row.adetailer],
    ["参考图", referenceText || "未使用", !!referenceText],
    ["结构控制", row.controlnet ? `ControlNet ${row.controlnet}` : "未使用", !!row.controlnet],
    ["文件", row.path, true],
    ["提示词", row.prompt_original || row.prompt, true],
    ["负面", row.negative, true],
  ].filter(([, value]) => value !== "" && value != null);
  $("modalMeta").innerHTML = fields.map(([label, value, raw]) =>
    `<div class="meta-row"><span>${label}</span><span${raw ? " data-ui-raw" : ""}>${escapeHtml(value)}</span></div>`).join("");
}

async function openDetail(id, seq, forceWeb = false) {
  if (!forceWeb && window.SDLocal?.openViewer(id, seq)) return;
  id = Number(id);
  detailView.controller?.abort();
  const token = ++detailView.token;
  detailView.controller = new AbortController();
  detailView.id = id;
  S.detail = null;
  if (seq && seq.length) S.detailSeq = seq;
  else if (!S.detailSeq || !S.detailSeq.includes(id)) S.detailSeq = [id];
  // Open the modal and start loading the image first, then fetch details so a tap on mobile responds immediately and a slow detail API does not look like an unresponsive tap.
  $("modalImg").src = `/api/image/${id}`;
  $("modal").hidden = false;
  $("modalTitle").textContent = `#${id}`;
  $("modalMeta").textContent = "读取中…";
  $("btnDownload").removeAttribute("href");
  if ($("openGalleryUpscale")) $("openGalleryUpscale").disabled = true;
  document.querySelectorAll("#modal .modal-actions button").forEach((button) => { button.disabled = true; });
  armModalHistory();
  resetZoom();
  updateNav();
  try {
    const row = detailView.cache.get(id) || await api(`/api/gallery/${id}`, { signal: detailView.controller.signal });
    if (token !== detailView.token || $("modal").hidden) return;
    detailView.cache.delete(id);
    detailView.cache.set(id, row);
    while (detailView.cache.size > 12) detailView.cache.delete(detailView.cache.keys().next().value);
    S.detail = row;
    if ($("openGalleryUpscale")) $("openGalleryUpscale").disabled = false;
    document.querySelectorAll("#modal .modal-actions button").forEach((button) => { button.disabled = false; });
    $("modalTitle").textContent = `#${id} · ${row.created_at?.replace("T", " ") || ""}`;
    renderImageMetadata(row);
    $("btnDownload").href = `/api/download/${id}`;
    $("btnFav").textContent = row.favorite ? "取消收藏" : "收藏";
    $("btnFav").setAttribute("aria-pressed", String(!!row.favorite));
    // Switching images left or right swaps the entire detail drawer contents, so scroll back to the top or it stays at the previous image position and looks unrefreshed.
    const side = document.querySelector("#modal .modal-side");
    if (side) side.scrollTop = 0;
    wakeModalUi();
    updateNav();
  } catch (err) {
    if (token !== detailView.token || err.name === "AbortError" || $("modal").hidden) return;
    toast(uiError(err), "err");
    closeModal();                       // If details cannot be fetched, do not leave an empty dialog.
  }
}

// Switch to adjacent images left and right in the order of the batch when opened.
function updateNav() {
  const seq = S.detailSeq || [];
  const i = seq.indexOf(detailView.id ?? S.detail?.id);
  const ok = i >= 0;
  $("btnPrevImg").disabled = !ok || i === 0;
  $("btnNextImg").disabled = !ok || i === seq.length - 1;
  $("modalPos").textContent = ok ? `${i + 1} / ${seq.length}` : "";
  if ($("modalPosMobile")) $("modalPosMobile").textContent = ok ? `${i + 1} / ${seq.length}` : "";
}

function gotoAdjacent(step) {
  const seq = S.detailSeq || [];
  const i = seq.indexOf(detailView.id ?? S.detail?.id);
  if (i < 0) return;
  const next = i + step;
  if (next < 0 || next >= seq.length) return;
  openDetail(seq[next], seq, detailView.nativeViewer);
}

function safeJson(text) {
  if (!text) return null;
  if (Array.isArray(text) || typeof text === "object") return text;
  try { return JSON.parse(text); } catch { return null; }
}

function closeModal(forceAll = false) {
  if ($("galleryUpscale")?.open) $("galleryUpscale").close();
  window.SDNativeDetailsReady = null;
  cancelPendingNativeClose();
  qualityAutosave.flush();
  if (!$("trigModal").hidden) closeTriggerEditor();
  const nativeViewer = detailView.nativeViewer;
  const nativeId = detailView.id;
  const detailModal = $("modal");
  const clearImage = () => $("modalImg").removeAttribute("src");
  detailView.nativeViewer = false;
  if (nativeViewer && forceAll !== true && typeof window.SDLocal?.resumeViewer === "function") {
    // Keep the closed drawer forwards end state, then silently hide the web layer and release animation only after the native viewer covers the screen, preventing drawer bounce or a gallery flash.
    cancelDetailLoad();
    detailModal.classList.add("details-closing");
    const closeToken = ++nativeCloseToken;
    const finishNativeClose = () => {
      if (closeToken !== nativeCloseToken) return;
      clearTimeout(nativeCloseTimer);
      nativeCloseTimer = null;
      window.SDNativeViewerResumed = null;
      detailModal.hidden = true;
      nativeDetailsExit?.cancel();
      nativeDetailsExit = null;
      clearImage();
      detailModal.classList.remove("sheet-open", "native-details", "details-closing");
      if ($("btnSheet")) $("btnSheet").textContent = "详情";
      sleepModalUi();
      resetZoom();
      if ($("galleryGroupModal") && !$("galleryGroupModal").hidden) armModalHistory();
      else disarmModalHistory();
    };
    window.SDNativeViewerResumed = finishNativeClose;
    nativeCloseTimer = setTimeout(finishNativeClose, 450);
    window.SDLocal.resumeViewer(nativeId);
    return;
  }
  nativeDetailsExit?.cancel();
  nativeDetailsExit = null;
  if (nativeViewer) {
    if (forceAll === true) window.SDLocal?.discardViewer?.();
    else window.SDLocal?.resumeViewer?.(nativeId);
  }
  const backToGroup = forceAll !== true && $("galleryGroupModal") && !$("galleryGroupModal").hidden && !$("modal").hidden;
  cancelDetailLoad();
  if (backToGroup) {
    hideModalWithCleanup(detailModal, clearImage);
    detailModal.classList.remove("sheet-open", "native-details", "details-closing");
    if ($("btnSheet")) $("btnSheet").textContent = "详情";
    sleepModalUi(); resetZoom();
    armModalHistory();
    return;
  }
  document.querySelectorAll(".modal").forEach((m) => {
    if (m === detailModal) hideModalWithCleanup(m, clearImage);
    else if (m.id === "libModal" && !m.hidden) fadeLibrary(false);
    else if (!m.matches(".lora-page-mode, .lora-create-tab-mode")) m.hidden = true;
  });
  document.body.classList.remove("gallery-group-open");
  S.group = null;
  resetLibraryDrafts();
  S.libraryTarget = "prompt";      // Lexicon target returns to the generation page and is reset next time img2img opens.
  detailModal.classList.remove("sheet-open", "native-details", "details-closing");
  if ($("btnSheet")) $("btnSheet").textContent = "详情";
  sleepModalUi();
  resetZoom();
  disarmModalHistory();
}

/* Modal and system back key. */

// Push one history record when opening the dialog so onBackPressed in the shell calls web.goBack and popstate closes the dialog; this lets even old shells without SDShellBack close dialogs with back instead of exiting the whole app, while new shells prefer SDShellBack.
let modalHistoryArmed = false;

function armModalHistory() {
  if (!document.documentElement.classList.contains("mobile")) return;
  if (window.SDLocal?.active) return;
  if (modalHistoryArmed) return;
  try {
    history.pushState({ sdModal: true }, "");
    modalHistoryArmed = true;
  } catch { /* Some WebViews disallow push, so ignore it. */ }
}

function disarmModalHistory() {
  if (!modalHistoryArmed) return;
  // Keep the record when another modal is still open, such as editing trigger tags over the LoRA library.
  if ([...document.querySelectorAll(".modal")].some((m) => !m.hidden)) return;
  modalHistoryArmed = false;
  try { history.back(); } catch { /* Ignore. */ }
}

window.addEventListener("popstate", () => {
  if (!modalHistoryArmed) return;          // If it is not the entry we inserted, do not close it blindly.
  modalHistoryArmed = false;
  delete document.documentElement.dataset.keyboardNavigation;
  closeTopOverlay();
  if (visibleModals().length) armModalHistory();
});

// Edge case: if the previous round refreshed or reopened the page inside a modal, history retains a marker pushed as state.sdModal, so clear the marker to avoid swallowing one Back.
if (history.state && history.state.sdModal) {
  try { history.replaceState(null, ""); } catch { /* Ignore */ }
}

/* Mobile: page-turn arrows fade out automatically. */

// Fade navigation arrows after 2.5 seconds without touch and restore them on tap; desktop is unaffected because the rule applies only to html.mobile.
let uiIdleTimer = null;

function wakeModalUi() {
  const modal = $("modal");
  if (!modal) return;
  modal.classList.remove("ui-idle");
  clearTimeout(uiIdleTimer);
  if (modal.hidden) return;
  uiIdleTimer = setTimeout(() => modal.classList.add("ui-idle"), 2500);
}

function sleepModalUi() {
  clearTimeout(uiIdleTimer);
  const modal = $("modal");
  if (modal) modal.classList.remove("ui-idle");
}

/* Android shell back button. */

// Android onBackPressed() asks here first: true means the page handled back; order is language picker, top dialog or detail drawer, full-screen creation page, current editor, then Features; false only at home so the shell can background the app without destroying the Activity.
function visibleModals() {
  return [...document.querySelectorAll(".modal")].filter(m =>
    !m.hidden && !m.inert && !m.matches(".lora-page-mode, .lora-create-tab-mode"));
}

function closeTopOverlay() {
  const confirmation = document.querySelector(".studio-confirm[open]");
  if (confirmation) { confirmation.dispatchEvent(new Event("cancel", {cancelable: true})); return true; }
  if ($("downloadCenter")?.open) {
    $("downloadCenter").close();
    return true;
  }
  if (window.SDStudio?.closePreferenceDropdown?.()) return true;
  if ($("galleryUpscale")?.open) {
    $("galleryUpscale").close();
    return true;
  }
  const open = visibleModals();
  const top = open[open.length - 1];
  const modal = $("modal");
  if (top && top !== modal) {
    if (top.id === "galleryGroupModal") { closeGalleryGroup(); return true; }
    if (top.id === "qualityTagModal") {
      if (document.activeElement?.matches("#qualityTagRows :is([data-quality-name], [data-quality-tag])")) {
        top.querySelector(".quality-tag-body").focus({preventScroll: true});
      } else closeQualityTagEditor();
      return true;
    }
    // Reuse the cancel button cleanup logic while keeping the window and edit state below.
    const cancel = top.querySelector("button[data-model-info-close], button[data-model-delete-close], [data-cover-close], [data-trig-close], [data-del-close], [data-lora-info-close], [data-lora-image-close], [data-reference-picker-close], #posePickClose");
    if (cancel) cancel.click();
    else {
      if (top.id === "libModal") {
        fadeLibrary(false);
        resetLibraryDrafts();
        S.libraryTarget = "prompt";
      } else top.hidden = true;
      disarmModalHistory();
    }
    return true;
  }
  if (top === modal && modal) {
    if (modal.classList.contains("sheet-open")) {
      collapseDetails();
      return true;
    }
    closeModal();
    return true;
  }
  return false;
}

window.SDShellBack = function () {
  delete document.documentElement.dataset.keyboardNavigation;
  if (closeTopOverlay()) return true;
  if (selectMode()) { setSelectMode(false); return true; }
  if (window.SDStudio?.isCreateOpen?.()) {
    if (window.SDStudio.backCreateDrawer?.()) return true;
    if (document.documentElement.dataset.editor) window.SDStudio.closeEditor?.();
    else window.SDStudio.closeCreatePage();
    return true;
  }
  for (const [name, api] of [["rp-open", window.SDRepaint], ["pose-open", window.SDPose]]) {
    if (document.documentElement.classList.contains(name) && api) {
      api.close();
      if (!window.SDStudio && document.documentElement.getAttribute("data-tab") !== "models" && S.showTab) S.showTab("models");
      return true;
    }
  }
  const tab = document.documentElement.getAttribute("data-tab");
  if (tab && tab !== "models" && S.showTab) {
    S.showTab("models");
    return true;
  }
  return false;
};

/* Large image zoom scales only the image itself; the old WebView whole-page zoom enlarged tabs and text too, so this handles touch on the image container with 1x to 8x pinch zoom, single-finger pan when zoomed, and double-tap toggling between 1x and 2.5x, while desktop mouse users still page with the side arrows. */
const zoom = {
  scale: 1, x: 0, y: 0,
  startScale: 1, startDist: 0,
  startX: 0, startY: 0, tx: 0, ty: 0,
  panning: false, lastTap: 0,
  gesture: "", multi: false,
};

function applyZoom() {
  const img = $("modalImg");
  if (img) img.style.transform = `translate(${zoom.x}px, ${zoom.y}px) scale(${zoom.scale})`;
}

function resetZoom() {
  zoom.scale = 1; zoom.x = 0; zoom.y = 0; zoom.panning = false; zoom.lastTap = 0;
  applyZoom();
}

function bindImageZoom() {
  const box = document.querySelector(".modal-img");
  if (!box) return;
  const gap = (a, b) => Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);

  box.addEventListener("touchstart", (event) => {
    if (event.target?.closest?.("button, a")) { zoom.gesture = ""; return; }
    const touches = event.touches;
    if (touches.length === 2) {
      zoom.gesture = "pinch";
      zoom.multi = true;
      zoom.startDist = gap(touches[0], touches[1]);
      zoom.startScale = zoom.scale;
      zoom.panning = false;
    } else if (touches.length === 1) {
      zoom.multi = false;
      zoom.panning = zoom.scale > 1.02;
      zoom.gesture = zoom.panning ? "pan" : "swipe";
      zoom.startX = touches[0].clientX;
      zoom.startY = touches[0].clientY;
      zoom.tx = zoom.x;
      zoom.ty = zoom.y;
    }
  }, { passive: true });

  box.addEventListener("touchmove", (event) => {
    const touches = event.touches;
    if (touches.length === 2) {
      event.preventDefault();
      const ratio = gap(touches[0], touches[1]) / (zoom.startDist || 1);
      zoom.scale = Math.min(8, Math.max(1, zoom.startScale * ratio));
      if (zoom.scale <= 1.02) { zoom.x = 0; zoom.y = 0; }
      applyZoom();
    } else if (touches.length === 1 && zoom.panning) {
      event.preventDefault();
      zoom.x = zoom.tx + (touches[0].clientX - zoom.startX);
      zoom.y = zoom.ty + (touches[0].clientY - zoom.startY);
      applyZoom();
    } else if (touches.length === 1 && zoom.gesture === "swipe") {
      const dx = touches[0].clientX - zoom.startX;
      const dy = touches[0].clientY - zoom.startY;
      if (Math.abs(dx) > 10 && Math.abs(dx) > Math.abs(dy) * 1.2) event.preventDefault();
    }
  }, { passive: false });

  box.addEventListener("touchend", (event) => {
    if (event.touches.length) return;
    const gesture = zoom.gesture;
    zoom.gesture = "";
    zoom.panning = false;
    if (!gesture || event.target?.closest?.("button, a")) return;
    if (zoom.multi || gesture === "pinch") {
      zoom.multi = false; zoom.lastTap = 0;
      if (zoom.scale <= 1.02) resetZoom();
      return;
    }
    const first = event.changedTouches && event.changedTouches[0];
    // Gallery style: when not zoomed, a left or right swipe turns to the previous or next image.
    if (first && gesture === "swipe" && zoom.scale <= 1.02) {
      const dx = first.clientX - zoom.startX;
      const dy = first.clientY - zoom.startY;
      if (Math.abs(dx) > 48 && Math.abs(dx) > Math.abs(dy) * 1.2) {
        zoom.lastTap = 0;
        gotoAdjacent(dx < 0 ? 1 : -1);
        return;
      }
    }
    if (!first || Math.abs(first.clientX - zoom.startX) > 10 || Math.abs(first.clientY - zoom.startY) > 10) {
      zoom.lastTap = 0; return;
    }
    const now = Date.now();
    if (now - zoom.lastTap < 320) {          // Double-tap toggles zoom and reset.
      if (zoom.scale > 1.2) resetZoom();
      else { zoom.scale = 2.5; applyZoom(); }
      zoom.lastTap = 0;
    } else {
      zoom.lastTap = now;
    }
  });
  box.addEventListener("touchcancel", () => {
    zoom.gesture = ""; zoom.multi = false; zoom.panning = false; zoom.lastTap = 0;
  }, { passive: true });
}

// Reuse parameters sets the seed to random by default, that is -1 for another draw with the same recipe; use rerun with same seed to reproduce exactly and fill the seed back.
function loraNameKey(name) {
  return String(name || "").normalize("NFKC").trim()
    .replace(/\.(safetensors|ckpt|pt)$/i, "")
    .replace(/\s+/g, " ")
    .toLocaleLowerCase();
}

function resolveHistoryOutfit(lora, saved, row) {
  const outfits = loraOutfits(lora);
  const recorded = outfits.find((o) => o.id === saved.group);
  if (!row) return { id: recorded?.id || outfits[0]?.id || "" };
  // prompt is what is actually sent to the backend; the legacy group field could diverge from the real prompt.
  const present = new Set(splitPromptParts(row.prompt || row.prompt_original || "").map(promptTermKey));
  const candidates = outfits.filter((o) => !o.is_base && o.id !== "__base__" && (o.tags || []).length);
  const tags = (o) => [...new Set((o.tags || []).map(promptTermKey))];
  const fullMatches = candidates.filter((o) => tags(o).length > 1
    && tags(o).every((tag) => present.has(tag)));
  // Character base appearance may also satisfy block-1 while the current outfit fully matches other blocks; group is the explicit selection recorded at generation time, so keep it while its whole tag set remains in the actual prompt and do not let a shared appearance block with more words override it.
  if (recorded && fullMatches.some((o) => o.id === recorded.id)) {
    return { id: recorded.id };
  }
  const distinctiveAnchor = (token) => /[_A-Z0-9]/.test(token)
    && !/^(?:\d+\s*(?:girls?|boys?|others?)|solo)$/i.test(promptTermKey(token));
  // The user may delete a few words from the current outfit, so the whole group may not match fully; keep the recorded selection as long as the recorded split token remains and no other block with an independent token competes.
  if (recorded) {
    const tokenKey = promptTermKey(recorded.token || recorded.tags?.[0] || "");
    const sameToken = candidates.filter((o) =>
      promptTermKey(o.token || o.tags?.[0] || "") === tokenKey);
    const competingAnchors = candidates.filter((o) =>
      o.id !== recorded.id
      && distinctiveAnchor(String(o.token || o.tags?.[0] || ""))
      && present.has(promptTermKey(o.token || o.tags?.[0] || "")));
    if (tokenKey && present.has(tokenKey) && sameToken.length === 1 && !competingAnchors.length) {
      return { id: recorded.id };
    }
  }
  let pool = candidates.filter((o) => {
    const token = String(o.token || o.tags?.[0] || "");
    return (distinctiveAnchor(token) && present.has(promptTermKey(token)))
      || fullMatches.includes(o);
  });
  if (!pool.length) pool = fullMatches;
  let actual;
  if (pool.length === 1) actual = pool[0];
  else if (pool.length > 1) {
    // Disambiguate two versions with the same token by unique details instead of matching MikoCasual and picking the first group.
    const scored = pool.map((outfit) => ({ outfit, score: tags(outfit).filter((tag) =>
      present.has(tag) && !pool.some((other) => other.id !== outfit.id && tags(other).includes(tag))).length,
    })).sort((a, b) => b.score - a.score);
    if (scored[0].score > 0 && scored[0].score > scored[1].score) actual = scored[0].outfit;
    else if (new Set(pool.map((o) => promptTermKey(o.token || o.tags[0]))).size > 1) {
      return { error: uiText("实际提示词含多个分流token，无法确定单个version，请手动选择") };
    }
    else if (recorded && pool.some((o) => o.id === recorded.id)) actual = recorded;
    else return { error: uiText("实际提示词无法区分 {versions}", {versions: pool.map((o) => o.label).join(" / ")}) };
  }
  if (actual) return { id: actual.id, corrected: actual.id !== saved.group,
    label: actual.label, previous: recorded?.label || saved.group || "未记录" };
  if (recorded) return { id: recorded.id };
  if (saved.group && outfits.length) return { error: uiText("原分流 {version} 已不存在，请手动选择版本", {version: saved.group}) };
  return { id: outfits[0]?.id || "" };
}

function restoreLoraSelection(loras, row) {
  const restored = new Set();
  const corrections = [], unresolved = [];
  S.loras.forEach(l => {
    const names = new Set([l.base, l.name, ...(l.variants || []).map(v => v.name)].map(loraNameKey));
    const hit = loras.find(x => names.has(loraNameKey(x.name)));
    l.stack = hit ? deepSnapshot(loras.filter(x => loraNameKey(x.name) === loraNameKey(hit.name)).slice(1)) : [];
    l.selected = l.active = !!hit;
    if (!hit) return;
    restored.add(loraNameKey(hit.name));
    l.weight = hit.weight ?? l.weight;
    l.te_weight = hit.te_weight ?? null;
    l.unet_weight = hit.unet_weight ?? null;
    const outfit = resolveHistoryOutfit(l, hit, row);
    if (outfit.error) {
      l.selected = l.active = false;
      l.group = loraOutfits(l).find((o) => o.is_base)?.id || "";
      unresolved.push(`${l.base || l.name}：${outfit.error}`);
    } else {
      l.group = outfit.id;
      if (outfit.corrected) corrections.push(`${l.base || l.name}：${outfit.previous} → ${outfit.label}`);
    }
    const variant = (l.variants || []).find(v => loraNameKey(v.name) === loraNameKey(hit.name));
    if (variant) {
      l.name = variant.name;
      l.in_webui = !!variant.in_webui;
      l.size_mb = variant.size_mb ?? l.size_mb;
      l.source_url = variant.source_url ?? "";
      l.version_id = variant.version_id ?? "";
    }
  });
  return { restored, missing: loras.filter(x => !restored.has(loraNameKey(x.name))), corrections, unresolved };
}

let historyReuseToken = 0;
function replaceHistoryPrompt(row, key = "prompt") {
  clearTimeout(S.attentionTimer[key]);
  ++S.attentionSeq[key]; S.attention[key] = null;
  S.autoTriggers[key] = [];
  S.sentenceTerms ||= {}; S.sentenceTerms[key] = new Set();
  S.customGroups[key] = [];
  resetLibraryDrafts();
  $(key).value = "";
  $(key).value = row.prompt_original || row.prompt || "";
  restorePromptEditor(row, key);
}

function restoreHistoryGenerationSettings(row, sameModel = true) {
  const structured = typeof row.generation_settings === "string"
    ? safeJson(row.generation_settings)
    : row.generation_settings;
  const saved = structured && typeof structured === "object" && !Array.isArray(structured)
    ? structured : {};
  const missing = [];
  const setValue = (id, value, label) => {
    if (value == null || value === "") return;
    const node = $(id);
    if (!node) return;
    if (node.tagName === "SELECT"
        && ![...node.options].some((option) => option.value === String(value))) {
      missing.push(label);
      return;
    }
    node.value = String(value);
  };
  const value = (key) => saved[key] != null && saved[key] !== "" ? saved[key] : row[key];
  const hires = saved.hires || (typeof row.hires === "string" ? safeJson(row.hires) : row.hires);
  $("generationHires").checked = false;
  if (hires?.upscaler && [...$("generationHiresModel").options].some(option => option.value === hires.upscaler)) {
    setValue("generationHiresModel", hires.upscaler, "放大算法");
    setValue("generationHiresScale", hires.scale, "放大倍率");
    $("generationHires").checked = true;
  }
  refreshModelControls();
  for (const [id, key, label] of [
    ["width", "width", "尺寸宽度"],
    ["height", "height", "尺寸高度"],
    ["steps", "steps", "步数"],
    ["cfg", "cfg", "CFG"],
    ["sampler", "sampler", "采样器"],
    ["scheduler", "scheduler", "调度器"],
  ]) {
    if (sameModel || id === "width" || id === "height") setValue(id, value(key), label);
  }

  const defaults = S.resources?.defaults || {};
  const adetailer = String(row.adetailer || "");
  const faceValue = saved.face_fix != null
    ? !!saved.face_fix
    : !!(defaults.face_model && adetailer.includes(defaults.face_model));
  const handValue = saved.hand_fix != null
    ? !!saved.hand_fix
    : !!(defaults.hand_model && adetailer.includes(defaults.hand_model));
  for (const [id, active, label] of [
    ["faceFix", faceValue, "面部修复"],
    ["handFix", handValue, "手部修复"],
  ]) {
    const node = $(id);
    if (!node) continue;
    if (active && node.disabled) {
      missing.push(label);
      node.checked = false;
    } else {
      node.checked = active;
    }
  }
  setValue("handMode", saved.hand_mode
    || (adetailer.includes("逐手") ? "each" : (handValue ? "both" : row.hand_mode)), "手部修复方式");
  for (const [id, key] of [
    ["facePrompt", "ad_prompt"],
    ["faceNegative", "ad_negative_prompt"],
    ["handPrompt", "hand_prompt"],
    ["handNegative", "hand_negative_prompt"],
  ]) {
    if ($(id)) $(id).value = saved[key] == null ? "" : String(saved[key]);
  }

  // Reusing history parameters must not change whether a reference image is attached, avoiding silent drops or hidden reattachment of old references.
  return missing;
}

async function reuseParams(keepSeed = false) {
  const row = S.detail;
  if (!row) return;
  const request = ++historyReuseToken;
  ++S.loraApplyToken;
  const loras = safeJson(row.loras) || [];
  let fresh = null;
  // Refresh resources only when the current local directory lacks a LoRA referenced by this image, avoiding blocking every click on /api/resources?force=1 when backend generation or model loading can stall for seconds.
  const knownKeys = new Set();
  for (const lora of S.loras || []) {
    if (lora.name) knownKeys.add(loraNameKey(lora.name));
    if (lora.base) knownKeys.add(loraNameKey(lora.base));
    for (const v of lora.variants || []) {
      if (v.name) knownKeys.add(loraNameKey(v.name));
    }
  }
  const needsRefresh = loras.length > 0 && (!knownKeys.size || loras.some((item) => {
    const k = loraNameKey(item?.name || "");
    return k && !knownKeys.has(k);
  }));
  if (needsRefresh) {
    const reuseBtns = [$("btnReuse"), $("btnReuseSeed")].filter(Boolean);
    reuseBtns.forEach((b) => { b.disabled = true; });
    const controller = typeof AbortController === "function" ? new AbortController() : null;
    const timer = controller ? setTimeout(() => controller.abort(), 2500) : null;
    try {
      fresh = await api("/api/resources", controller ? {signal: controller.signal} : {});
    } catch { /* On timeout or offline, continue with the existing local catalog and report missing items explicitly. */ }
    finally {
      if (timer) clearTimeout(timer);
      reuseBtns.forEach((b) => { b.disabled = false; });
    }
  }
  if (request !== historyReuseToken || S.detail !== row) return;
  // First undo old source and LoRA selection, then restore the target snapshot so sync change events and late apply callbacks cannot write old triggers back.
  S.loras.forEach(lora => { lora.selected = lora.active = false; lora.stack = []; });
  replaceHistoryPrompt(row);
  if (fresh && acceptResources(fresh)) renderLoras(fresh.loras || []);
  const savedEditor = typeof row.prompt_editor === "string" ? safeJson(row.prompt_editor) : row.prompt_editor;
  const finish = savedEditor?.direct_finish;
  if ($("directFinish")) {
    selectQualityTag(finish);
    $("directFinish").dispatchEvent(new Event("change"));
  }
  if (row.model) {
    const opt = [...$("model").options].find((o) => !o.disabled && o.value === row.model);
    if (opt) { $("model").value = row.model; onModelChange(); }
  }
  const sameModel = !row.model || row.model === $("model").value;
  if (sameModel) {
    $("negative").value = upgradeStockNegative(savedEditor?.direct_negative_original ?? row.negative ?? "");
  }
  const missingSettings = restoreHistoryGenerationSettings(row, sameModel);
  if (!sameModel) missingSettings.push(row.model);
  // Likewise keep the user current manually configured ControlNet slots instead of silently clearing or overwriting reference images when reusing text parameters.
  renderControlNet();
  const hasSeed = row.seed != null && row.seed !== "";
  $("seed").value = keepSeed && hasSeed ? row.seed : -1;
  if (keepSeed) {
    $("batchCount").value = "1";
    $("batchCount").dispatchEvent(new Event("change"));
  } // Active reuse applies only to the current single image.
  const reuse = restoreLoraSelection(loras, row);
  ++S.loraApplyToken;  // If reconnect captures a draft while waiting for resources, invalidate it after reuse completes.
  // Remove only the structured LoRA tags recorded for this image because this loras list re-adds them, while keeping any manually written LoRAs in the prompt.
  const managedNames = new Set(loras.filter(x => reuse.restored.has(loraNameKey(x.name)))
    .map((x) => String(x.name || "").toLowerCase()));
  $("prompt").value = splitPromptParts($("prompt").value).filter((part) => {
    const m = part.match(/^<lora:([^:>]+):[^>]+>$/i);
    return !(m && managedNames.has(m[1].toLowerCase()));
  }).join(", ");
  adoptAutoTriggers("prompt", $("prompt").value, row.prompt_editor);
  syncPromptTriggers();     // Triggers are reordered by the new rules because the original image order may differ.
  renderPromptProvenance("prompt");
  renderLoras(S.loras);
  markActiveSize();
  if (!$("libModal").hidden) renderPickedTerms();   // The whole prompt was replaced, so recompute selected entries accordingly.
  const notice = keepSeed && hasSeed
    ? uiText("参数已填回，种子锁定在 {seed}", {seed: row.seed})
    : uiText("参数已填回，种子设为随机");
  const message = reuse.missing.length
    ? uiText("已复用 {count}/{total} 个 LoRA，未找到：{names}", {
        count: loras.length - reuse.missing.length, total: loras.length, names: reuse.missing.map(x => x.name).join(", "),
      })
    : loras.length ? uiText("已复用 {count} 个 LoRA", {count: activeLoras().length}) : "";
  const pausedStack = S.settings.experimental_lora_stack !== true && S.loras.some(l => l.active && l.stack?.length);
  const notes = [...reuse.corrections.map((detail) => uiText("按实际提示词还原 {detail}", {detail})), ...reuse.unresolved,
    ...(missingSettings.length ? [uiText("本机没有历史设置：{names}", {names: missingSettings.join("、")})] : []),
    ...(pausedStack ? [uiText("历史叠加条目已保留，请在设置中开启 LoRA 多次叠加后使用")] : [])];
  toast([notice, message, ...notes].filter(Boolean).join("\n"), reuse.missing.length || reuse.unresolved.length ? "err" : "ok");
  closeModal(true);
}

async function doHires() {
  if (!S.detail || $("btnHires").disabled) return;
  const body = {
    source_id: S.detail.id,
    resize: Number($("hiresResize").value),
    upscaler: $("hiresUpscaler").value,
    detail_refine: $("hiresFace").disabled ? 0 : Number($("hiresFace").value),
    model: $("model")?.value || "",
    codeformer: 0,
  };
  const error = $("hiresError");
  if (error) error.hidden = true;
  try {
    const res = await api("/api/hires", { method: "POST", body: JSON.stringify(body) });
    if (!res.ok) {
      const err = new Error(res.error || "高清重绘失败");
      if (res.error_code) err.code = res.error_code;
      if (res.error_params) err.params = res.error_params;
      throw err;
    }
    toast("已加入高清队列（通常 3～8 秒）", "ok");
    closeModal();
    refreshJobs();
  } catch (err) {
    if ($("galleryUpscale")?.open && error) {
      error.hidden = false;
      error.textContent = uiError(err);
    } else {
      toast(uiError(err), "err");
    }
  }
}

/* Events */

/* Prompt lexicon. */

// Order lexicon categories by prompt-writing flow from subject appearance and expression through clothing, pose, action, scene, and camera composition, keep one category per page and one name per concept, and place new unassigned categories under Other on the last page.
const LIB_PAGES = [
  {
    name: "人物",
    categories: [
      "基础主体", "体型", "身体特征", "胸部・乳首", "阴部",
      "表情", "瞳", "发型", "发色", "耳・羽・角",
    ],
  },
  {
    name: "衣着",
    categories: [
      "上装", "下装", "连衣裙・连体服", "外套", "成套服饰・风格",
      "内衣", "泳装", "袜・鞋", "头部饰品", "身体配饰", "随身物品",
      "服装细节",
    ],
  },
  {
    name: "动作",
    categories: [
      "姿势", "穿着状态", "视线", "互动",
      "体位", "亲密行为", "多人", "SM", "情趣用品", "体液",
    ],
  },
  {
    name: "构图",
    categories: [
      "取景范围", "摄影技巧", "角度", "画面", "特殊效果", "情境",
      "背景",
    ],
  },
];

const CATEGORY_ORDER = LIB_PAGES.flatMap((p) => p.categories);

/* Modifiers such as color, pattern, and material come from web prompt_modifiers.json and are now a separate wordbook panel instead of being copied into every clothing category; clicking a modifier merges it with the current garment into one tag such as white hoodie rather than adding two separate tags, and hair color is intentionally excluded. */
const MOD_GROUPS = [["colors", "颜色"], ["patterns", "花纹"], ["materials", "材质"], ["decorations", "装饰"], ["cuts", "版型"]];

// Categories considered clothing: clicking a term there records it as the current subject and places modifiers before it.
const CLOTHING_CATS = new Set(LIB_PAGES.find((page) => page.name === "衣着").categories);

function sortCategories(categories) {
  const rank = (name) => {
    const i = CATEGORY_ORDER.indexOf(name);
    return i < 0 ? CATEGORY_ORDER.length : i;
  };
  return [...categories].sort((a, b) => rank(a.zh) - rank(b.zh));   // sort is stable, so unknown categories keep their original order.
}

// Load the two vocabulary files and the modifier list; this is needed even without opening the dialog because sorting needs category order, so prefetch once at startup and retry when the vocabulary opens if it fails.
async function loadLibraryData() {
  if (S.library) return S.library;
  // Two sources: the generic Promptn lexicon plus Notion composition and camera chapters; the latter is kept separate so rebuilding the former does not overwrite it.
  const load = async (name) => {
    const res = await fetch(`/static/${name}`);
    if (!res.ok) return { categories: [] };
    return res.json();
  };
  const [base, extra, mods, community] = await Promise.all([
    load("prompt_library.json"),
    load("prompt_library_extra.json"),
    load("prompt_modifiers.json"),        // Modifiers for color, pattern, and material use a separate panel outside categories.
    load("library_community_labels.json"),
  ]);
  // Both files may define categories with the same name such as expression; the generic extra wordbook comes before the supplement or adult base wordbook, entries are deduplicated, and CATEGORY_ORDER still controls the overall category order.
  const merged = new Map();
  [...(extra.categories || []), ...(base.categories || [])].forEach((cat) => {
    const hit = merged.get(cat.zh);
    if (!hit) {
      merged.set(cat.zh, { ...cat, items: [...(cat.items || [])] });
      return;
    }
    const seen = new Set(hit.items.map((i) => String(i.en).toLowerCase()));
    (cat.items || []).forEach((i) => {
      const key = String(i.en).toLowerCase();
      if (!seen.has(key)) {
        seen.add(key);
        hit.items.push(i);
      }
    });
  });
  const all = [...merged.values()];
  const labels = window.SDLibraryLabels
    ? window.SDLibraryLabels.decorate(all, community)
    : { categories: all, stats: null };
  S.library = {
    categories: sortCategories(labels.categories),
  };
  S.libDuplicateStats = labels.stats;
  // Modifiers: three word groups plus an English-to-meaning index used to compose tags and show meanings.
  S.mods = mods.clothes || {};
  S.modIndex = new Map();
  MOD_GROUPS.forEach(([key]) => {
    (S.mods[key] || []).forEach((m) => {
      if (m?.en) S.modIndex.set(String(m.en).toLowerCase(), { ...m, jp: m.jp || "", group: key });
    });
  });
  S.libIndex = null;                 // Lexicon changed, so rebuild the index.
  if (!S.library.categories.length) throw new Error("词库是空的");
  return S.library;
}

// Fetch custom entries again each time the vocabulary opens so edits are visible immediately.
async function refreshCustomLibrary() {
  try {
    S.custom = (await api("/api/library/custom")).items || [];
  } catch {
    S.custom = S.custom || [];
  }
  return S.custom;
}

// Which prompt box the lexicon currently writes to: generation, img2img (added 10-01), and inpaint (added 10-03) share one lexicon and write to whichever opened it; closing the dialog returns to the generation box.
function libraryBox() {
  return $({ i2iPrompt: "i2iPrompt", rpPrompt: "rpPrompt" }[S.libraryTarget] || "") || $("prompt");
}

function fadeLibrary(open) {
  if (!open) {
    libraryPageMotion?.();
    resetLibraryDrafts();
    renderMods();
  }
  $("libModal").hidden = !open;
}

async function openLibrary(target) {
  resetLibraryDrafts();
  S.libraryTarget = (target === "i2iPrompt" || target === "rpPrompt") ? target : "prompt";
  try {
    await loadLibraryData();
  } catch (err) {
    return toast(`${uiText("提示词库读取失败")}：${uiError(err)}`, "err");
  }
  await refreshCustomLibrary();
  S.customEditId = "";
  S.libPage = 0;
  S.libSel = LIB_PAGES.map(() => "");
  S.libQuery = "";
  $("libSearch").value = "";
  fadeLibrary(true);
  armModalHistory();
  sortPromptTerms();             // Sort existing entries when opening the lexicon to normalize old ordering.
  renderLibrary();
  renderPickedTerms();
  resetCategoryStripScroll();
  resetTermListScroll();
  if (!document.documentElement.classList.contains("mobile")) $("libSearch").focus({preventScroll: true});
}

// Switching between person and scene replaces the whole category bar, so reset its scroll position to the start or the new categories inherit the old offset, including horizontal scrolling on phones.
function resetCategoryStripScroll() {
  const cats = $("libCats");
  if (cats) {
    cats.scrollTop = 0;
    cats.scrollLeft = 0;
  }
}

// Desktop scrolls the term list and Android scrolls the outer panel; reset both offsets when switching top-level categories.
function resetTermListScroll() {
  const modal = $("libModal");
  for (const el of [$("libList"), modal?.querySelector(".lib-main"), modal?.querySelector(".lib-body")]) {
    if (el?.scrollTop) el.scrollTop = 0;
  }
}

/* Selected entries. */

// Flatten the nested category to entry vocabulary structure into an English-word to meaning index once.
function libraryIndex() {
  if (S.libIndex) return S.libIndex;
  const map = new Map();
  (S.library?.categories || []).forEach((cat, catIndex) => {
    (cat.items || []).forEach((it, itemIndex) => {
      const key = String(it.en || "").trim().toLowerCase();
      if (key && !map.has(key)) {
        // catIndex and itemIndex are for sorting: final items follow lexicon category order, not click order.
        map.set(key, {
          jp: it.jp_display || it.jp || "",
          jpRaw: it.jp || "",
          cat: cat.zh || "",
          catIndex,
          itemIndex,
        });
      }
    });
  });
  S.libIndex = map;
  return map;
}

function promptStateKey(key = S.libraryTarget) {
  return key === "i2iPrompt" ? "i2iPrompt" : key === "rpPrompt" ? "rpPrompt" : "prompt";
}

function customGroupRecord(raw) {
  if (!raw || !String(raw.text || "").trim()) return null;
  const components = [...new Set(
    (Array.isArray(raw.components) ? raw.components : splitPromptParts(raw.text)).map(promptTermKey)
      .filter(Boolean),
  )];
  const owned = [...new Set(
    (Array.isArray(raw.owned) ? raw.owned : components).map(promptTermKey).filter(Boolean),
  )];
  if (!components.length || !owned.length) return null;
  return {
    key: String(raw.key || raw.id || promptTermKey(raw.text)),
    id: String(raw.id || ""),
    name: String(raw.name || raw.text).trim(),
    text: String(raw.text).trim(),
    components,
    owned,
  };
}

function customGroupsFor(key = S.libraryTarget, present = null) {
  const target = promptStateKey(key);
  S.customGroups ||= { prompt: [], i2iPrompt: [], rpPrompt: [] };
  const groups = [];
  for (const raw of S.customGroups[target] || []) {
    const group = customGroupRecord(raw);
    if (!group) continue;
    if (present) {
      group.owned = group.owned.filter((part) => present.has(part));
      if (!group.owned.length) continue;
    }
    groups.push(group);
  }
  S.customGroups[target] = groups;
  return groups;
}

function rememberCustomGroup(item, addedParts) {
  const target = promptStateKey();
  const components = [...new Set(splitPromptParts(item.text).map(promptTermKey).filter(Boolean))];
  const owned = [...new Set((addedParts || []).map(promptTermKey).filter(Boolean))];
  if (components.length < 2 || !owned.length) return;
  const present = new Set(splitPromptParts(libraryBox().value).map(promptTermKey));
  const groups = customGroupsFor(target, present);
  const key = String(item.id || promptTermKey(item.text));
  let group = groups.find((entry) => entry.key === key);
  if (!group) {
    group = { key, id: String(item.id || ""), name: String(item.name || item.text),
      text: String(item.text), components: [], owned: [] };
    groups.push(group);
  }
  group.components = [...new Set([...group.components, ...components])];
  group.owned = [...new Set([...group.owned, ...owned.filter((part) => present.has(part))])];
  S.customGroups[target] = groups;
}

// Identify lexicon or custom-lexicon terms in the current prompt by splitting on commas and comparing each item.
function pickedTerms() {
  const index = libraryIndex();
  const custom = S.custom || [];
  const out = [];
  splitPromptParts(libraryBox().value).forEach((part) => {
    const key = promptTermKey(part);
    if (S.sentenceTerms?.[S.libraryTarget || "prompt"]?.has(key)) {
      out.push({ text: part, meaning: "", cat: "句子", sentence: true });
      return;
    }
    const hit = index.get(key);
    if (hit) {
      out.push({ text: part, meaning: hit.jp, cat: hit.cat });
      return;
    }
    // A modifier tag such as white hoodie means modifier Japanese plus subject Japanese.
    const combo = S.comboTags.get(key);
    if (combo) {
      const baseHit = index.get(String(combo.base).toLowerCase());
      const modJp = combo.mods
        .map((m) => S.modIndex?.get(String(m).toLowerCase())?.jp || m).join("・");
      out.push({
        text: part,
        meaning: [modJp, baseHit?.jp || combo.base].filter(Boolean).join(" + "),
        cat: baseHit?.cat || "修饰语",
      });
      return;
    }
    const own = custom.find((c) => String(c.text || "").split(",")
      .map(promptTermKey).includes(key));
    if (own) {
      out.push({ text: part, meaning: own.name || "自定义", cat: "自定义" });
      return;
    }
    // Content from unknown syntax, lexicon, modifier, or custom sources is conservatively treated as handwritten and listed so every segment can be removed with its control instead of editing the prompt manually.
    out.push({ text: part, meaning: "", cat: "手写", raw: true });
  });
  return out;
}

// Visual grouping for the selected-entry area, while the underlying prompt does no merging because each atom still sorts by original rules and only tags contributed by the same custom combination are grouped into one row here.
function pickedDisplayTerms(items) {
  const present = new Set(items.map((item) => promptTermKey(item.text)));
  const groups = customGroupsFor(S.libraryTarget, present);
  const rendered = new Set();
  const out = [];
  for (const item of items) {
    const key = promptTermKey(item.text);
    const group = groups.find((entry) =>
      !rendered.has(entry.key) && entry.components.includes(key) && present.has(key));
    if (group) {
      rendered.add(group.key);
      out.push({
        text: group.name,
        meaning: group.text,
        cat: `自定义组合 ${group.components.filter((part) => present.has(part)).length}/${group.components.length}`,
        customGroup: group,
        group: true,
      });
      continue;
    }
    if (groups.some((entry) => entry.components.includes(key))) continue;
    out.push(item);
  }
  return out;
}

// Number LoRA trigger words in the order of currently installed LoRAs for unified sorting.
function triggerOrder() {
  const map = new Map();
  let next = 0;
  S.loras.filter((l) => l.active).forEach((lora) => {
    selectedTriggerTags(lora).forEach((tag) => {
      String(tag).split(",").map((s) => s.trim()).filter(Boolean).forEach((part) => {
        const key = part.toLowerCase();
        if (!map.has(key)) map.set(key, next++);
      });
    });
  });
  // Managed triggers not written into this prompt are placed last in this tier.
  managedTriggerTags().forEach((tag) => {
    const key = String(tag).trim().toLowerCase();
    if (key && !map.has(key)) map.set(key, next++);
  });
  return map;
}

// Sort prompts as LoRA triggers then custom terms then lexicon terms, preserving each tier order and original positions of hand-written terms, with triggers that are lexicon terms ranked as lexicon terms.
function sortPromptTerms(box) {
  const target = box || libraryBox();
  const order = window.SDLibOrder;
  if (!target || !order) return false;            // Do not hard error for an old page with a new backend.
  const parts = splitPromptParts(target.value);
  const sorted = order.sortTerms(parts, libraryIndex(), S.comboTags, S.custom || [],
                                 triggerOrder());
  if (sorted.join("\u0000") === parts.join("\u0000")) return false;
  target.value = sorted.join(", ");
  return true;
}

function renderPickedTerms() {
  const box = $("libPickedList");
  if (!box) return;
  // A long or short selected panel changes the list height and causes the browser to lose scroll position, so remember and restore it explicitly to prevent jumps when picking terms.
  const list = $("libList");
  const keep = list ? list.scrollTop : 0;
  const items = pickedDisplayTerms(pickedTerms());
  $("libPickedCount").textContent = items.length ? `${items.length} 个` : "";
  box.innerHTML = items.length
    ? items.map((it) => `<div class="lib-picked-row${it.raw ? " raw" : ""}${it.group ? " custom-group" : ""}">
        <span class="lp-en">${escapeHtml(it.text)}</span>
        <span class="lp-jp">${it.meaning ? escapeHtml(it.meaning) : ""}</span>
        <span class="lp-cat">${escapeHtml(it.cat || "")}</span>
        <span class="lp-actions">
          ${it.group
            ? `<button class="ghost small" data-rmgroup="${escapeHtml(it.customGroup.key)}" title="取消这个自定义组合所贡献的全部 tag">✕</button>`
            : `<button class="ghost small" data-rmterm="${escapeHtml(it.text)}" title="从提示词里取消这个词">✕</button>`}
        </span>
      </div>`).join("")
    : `<p class="hint" style="margin:2px 0">提示词里还没有内容。点下面的条目就会加进提示词；自定义多 tag 组合会作为一组显示和撤回。</p>`;
  if (list && keep > 0) {
    list.scrollTop = keep;
  }
}

// Removing a word takes it only out of the prompt box without touching the lexicon itself.
function removeTerm(text) {
  const boxEl = libraryBox();
  const parts = splitPromptParts(boxEl.value);
  const keep = parts.filter((p) => p.toLowerCase() !== String(text).toLowerCase());
  if (keep.length === parts.length) {
    toast(`提示词里没有这个词：${text}`);
  } else {
    boxEl.value = keep.join(", ");
    toast(`已取消：${text}`, "ok");
  }
  const present = new Set(splitPromptParts(boxEl.value).map(promptTermKey));
  customGroupsFor(S.libraryTarget, present);
  sortPromptTerms();
  renderPickedTerms();
  if (typeof renderPromptProvenance === "function") {
    renderPromptProvenance(S.libraryTarget);
  }
  // Update selected marks in the list without redrawing the entire list to avoid jumping scroll position.
  const picked = new Set(pickedTerms().map((p) => promptTermKey(p.text)));
  $("libList").querySelectorAll(".lib-row").forEach((row) => {
    row.classList.toggle("picked", picked.has(String(row.dataset.en || "").toLowerCase()));
  });
}

function removeCustomGroup(key) {
  const target = promptStateKey();
  const boxEl = libraryBox();
  const present = new Set(splitPromptParts(boxEl.value).map(promptTermKey));
  const groups = customGroupsFor(target, present);
  const at = groups.findIndex((group) => group.key === String(key));
  if (at < 0) {
    toast("这个自定义组合已经不在提示词里");
    return;
  }
  const group = groups[at];
  const others = groups.filter((_, index) => index !== at);
  const remove = new Set();
  for (const part of group.owned) {
    if (!present.has(part)) continue;
    // If another existing custom combination still depends on this atom, transfer contribution ownership to it so deleting A first does not remove a shared tag still used by B.
    const keeper = others.find((entry) => entry.components.includes(part));
    if (keeper) {
      if (!keeper.owned.includes(part)) keeper.owned.push(part);
    } else {
      remove.add(part);
    }
  }
  groups.splice(at, 1);
  S.customGroups[target] = groups;
  if (remove.size) {
    boxEl.value = splitPromptParts(boxEl.value)
      .filter((part) => !remove.has(promptTermKey(part))).join(", ");
  }
  sortPromptTerms();
  renderPickedTerms();
  if (typeof renderPromptProvenance === "function") {
    renderPromptProvenance(S.libraryTarget);
  }
  const picked = new Set(pickedTerms().map((part) => promptTermKey(part.text)));
  $("libList").querySelectorAll(".lib-row").forEach((row) => {
    row.classList.toggle("picked", picked.has(String(row.dataset.en || "").toLowerCase()));
  });
  toast(`已取消自定义组合：${group.name}`, "ok");
}

function highlightPendingLibraryTarget(kind, value) {
  if (kind === "cat") {
    for (const root of [$("libCats"), $("libQuick")]) {
      root?.querySelectorAll(".lib-cat").forEach((btn) => {
        btn.classList.toggle("active", (btn.dataset.cat || "") === value);
      });
    }
  } else if (kind === "page") {
    $("libTabs")?.querySelectorAll(".lib-tab").forEach((btn) => {
      btn.classList.toggle("active", Number(btn.dataset.page) === value);
    });
  }
}

function selectLibraryCategory(category) {
  const next = String(category ?? "");
  const previous = S.libSel[S.libPage] ?? "";
  if (previous === next) return;
  const order = ["", "__custom", "__page", ...LIB_PAGES[S.libPage].categories];
  const direction = order.indexOf(next) < order.indexOf(previous) ? -1 : 1;
  highlightPendingLibraryTarget("cat", next);
  animateLibraryPage(direction, () => {
    S.libSel[S.libPage] = next;
    renderLibrary();
    resetTermListScroll();
  });
}

let libraryPageMotion;

function animateLibraryPage(direction, render) {
  const list = $("libList");
  const main = list?.closest(".lib-main");
  const drawer = list?.closest(".lib-body");
  if (!list || !drawer || !list.animate || matchMedia("(prefers-reduced-motion: reduce)").matches) {
    libraryPageMotion?.();
    render();
    return;
  }
  libraryPageMotion?.();

  let cancelled = false;
  let rafId = 0;
  let stage = null;
  let exitAnim = null;
  let enterAnim = null;

  const cleanup = () => {
    cancelled = true;
    if (rafId) {
      cancelAnimationFrame(rafId);
      rafId = 0;
    }
    stage?.remove();
    stage = null;
    exitAnim?.cancel();
    enterAnim?.cancel();
    exitAnim = null;
    enterAnim = null;
    if (libraryPageMotion === cleanup) libraryPageMotion = null;
  };
  libraryPageMotion = cleanup;

  const runSlide = () => {
    if (cancelled) return;
    const bounds = drawer.getBoundingClientRect();
    const mainBounds = main ? main.getBoundingClientRect() : bounds;
    const area = list.getBoundingClientRect();
    const left = Math.max(area.left, mainBounds.left, bounds.left);
    const right = Math.min(area.right, mainBounds.right, bounds.right);
    const top = Math.max(area.top, mainBounds.top, bounds.top);
    const bottom = Math.min(area.bottom, mainBounds.bottom, bounds.bottom);
    if (bottom <= top || right <= left) {
      render();
      cleanup();
      return;
    }
    stage = document.createElement("div");
    stage.className = "lib-page-stage";
    stage.setAttribute("aria-hidden", "true");
    Object.assign(stage.style, {
      left: `${left - bounds.left}px`,
      top: `${top - bounds.top}px`,
      width: `${right - left}px`,
      height: `${bottom - top}px`,
    });
    const outgoing = list.cloneNode(true);
    outgoing.querySelectorAll("[id]").forEach(node => node.removeAttribute("id"));
    outgoing.removeAttribute("id");
    outgoing.classList.add("lib-page-outgoing");
    outgoing.inert = true;
    outgoing.setAttribute("aria-hidden", "true");
    Object.assign(outgoing.style, {
      left: `${area.left - left}px`,
      top: "0px",
      width: `${area.width}px`,
      height: `${bottom - top}px`,
    });
    const scroll = list.scrollTop + top - area.top;
    stage.append(outgoing);
    drawer.append(stage);
    outgoing.scrollTop = scroll;
    render();
    const options = {duration: 240, easing: "cubic-bezier(.25,.7,.25,1)"};
    const slide = (node, from, to) => node.animate(
      [from, to].map(offset => ({transform: `translateX(${offset}%)`})), options);
    exitAnim = slide(outgoing, 0, -direction * 100);
    enterAnim = slide(list, direction * 100, 0);
    enterAnim.onfinish = cleanup;
  };

  // If the outer container such as mobile .lib-main has scrolled so the list fills the screen, smoothly reset to the top before horizontal paging.
  const scroller = (main && main.scrollTop > 1)
    ? main
    : (drawer.scrollTop > 1 ? drawer : null);
  if (!scroller) {
    runSlide();
    return;
  }
  const startTop = scroller.scrollTop;
  const resetDuration = Math.min(180, Math.max(90, Math.round(startTop * 0.35)));
  const startTime = performance.now();
  const step = (now) => {
    if (cancelled) return;
    const t = Math.min(1, (now - startTime) / resetDuration);
    const eased = 1 - Math.pow(1 - t, 3);
    scroller.scrollTop = Math.round(startTop * (1 - eased));
    if (t < 1 && scroller.scrollTop > 0) {
      rafId = requestAnimationFrame(step);
      return;
    }
    scroller.scrollTop = 0;
    rafId = 0;
    // Wait for the browser layout after applying scroll-to-top, then sample the lower list area and paginate.
    rafId = requestAnimationFrame(() => {
      rafId = 0;
      runSlide();
    });
  };
  rafId = requestAnimationFrame(step);
}

function selectLibraryPage(nextPage) {
  const next = Number(nextPage);
  if (!Number.isInteger(next) || next < 0 || next >= LIB_PAGES.length) return;
  const previous = S.libPage;
  const selected = S.libSel[next] ?? "";
  // Clicking the current page tab returns to all items on that page from Custom or cross-page All, while keeping a specific category selection unchanged to avoid losing context.
  if (next === previous && selected && selected !== "__custom") return;
  highlightPendingLibraryTarget("page", next);
  const render = () => {
    S.libPage = next;
    if (!selected || selected === "__custom") S.libSel[next] = "__page";
    renderLibrary();
    if (next !== previous) resetCategoryStripScroll();
    resetTermListScroll();
  };
  animateLibraryPage(next < previous ? -1 : 1, render);
}

function renderCustomLibrary() {
  $("libJpHint").textContent = "";
  const items = S.custom || [];
  const editing = items.find((item) => item.id === S.customEditId);
  $("libTitle").textContent = "自定义提示词";
  $("libCount").textContent = `${items.length} 条`;
  $("libList").innerHTML = `
    <div class="custom-new">
      <input id="customName" value="${escapeHtml(editing?.name || "")}" aria-label="名称">
      <textarea id="customText" autocomplete="off" autocorrect="off" autocapitalize="off"
                spellcheck="false" writingsuggestions="false"
                aria-label="标签（英文逗号分隔）">${escapeHtml(editing?.text || "")}</textarea>
      <div class="custom-actions">
        <button class="accent small" id="btnCustomAdd">${editing ? "保存修改" : "添加"}</button>
        ${editing ? '<button class="ghost small" id="btnCustomCancelEdit">取消修改</button>' : ""}
      </div>
    </div>` +
    (items.length
      ? items.map((it) => `
        <div class="lib-row" data-en="${escapeHtml(it.text)}">
          <span><span class="lib-en">${escapeHtml(it.name)}</span>　<span class="lib-jp">${escapeHtml(it.text)}</span></span>
          <span class="custom-actions">
            <button class="ghost small" data-edit="${escapeHtml(it.id)}">编辑</button>
            <button class="ghost small" data-del="${escapeHtml(it.id)}">删除</button>
          </span>
        </div>`).join("")
      : `<p class="hint" style="padding:12px">暂无自定义词条</p>`);

  $("btnCustomAdd").addEventListener("click", async () => {
    const name = $("customName").value.trim();
    const text = $("customText").value.trim();
    if (!text) return toast("提示词不能空", "err");
    try {
      const editingId = S.customEditId;
      const res = await api("/api/library/custom", {
        method: "POST",
        body: JSON.stringify(editingId
          ? { action: "update", id: editingId, name, text }
          : { action: "add", name, text }),
      });
      if (!res.ok) return toast(uiError(res), "err");
      S.custom = res.items || [];
      S.customEditId = "";
      renderLibrary();                  // Redraw together with the counts on categories.
      toast(`${editingId ? "已保存修改" : "已加入自定义"}：${name || text.slice(0, 16)}`, "ok");
    } catch (err) { toast(uiError(err), "err"); }
  });
  $("btnCustomCancelEdit")?.addEventListener("click", () => {
    S.customEditId = "";
    renderCustomLibrary();
  });
}

async function deleteCustomTerm(id) {
  if (!await uiConfirm("删除这条自定义提示词？")) return;
  try {
    const res = await api("/api/library/custom",
      { method: "POST", body: JSON.stringify({ action: "delete", id }) });
    if (!res.ok) throw new Error(res.error || "删除失败");
    S.custom = res.items || [];
    if (S.customEditId === id) S.customEditId = "";
    renderLibrary();
    toast("已删除");
  } catch (err) { toast(uiError(err), "err"); }
}

// The vocabulary only adds words to the positive prompt, and the target field is determined by S.libraryTarget.
function pickCustomTerm(item) {
  if (!item) return;
  return addTerm(item.text, { customItem: item });
}

function addTerm(text, options = {}) {
  const box = libraryBox();
  const parts = splitPromptParts(box.value);
  // Custom entries are whole comma-separated strings and must be compared item by item; otherwise the whole string never matches and two clicks insert twice.
  const incoming = splitPromptParts(text);
  const seen = new Set(parts.map(promptTermKey));
  const missing = incoming.filter((t) => {
    const key = promptTermKey(t);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
  if (!missing.length) {
    toast(`已经在提示词里了：${text}`);
    return;
  }
  box.value = [...parts, ...missing].join(", ");
  if (options.customItem) rememberCustomGroup(options.customItem, missing);
  sortPromptTerms();                   // Order triggers then custom then lexicon terms, regardless of click order.
  renderPickedTerms();                 // The selected-entries panel reflects changes immediately.
  if (typeof renderPromptProvenance === "function") {
    renderPromptProvenance(S.libraryTarget);
  }
  toast(uiText("已加入") + "：" + text, "ok");
}

/* Modifiers. */

// Current modifier plus subject combines into one tag, so white plus hoodie becomes white hoodie rather than two tags.
function comboText(base) {
  // Always join modifiers in color, pattern, material order regardless of click order, producing white lace hoodie.
  const order = window.SDLibOrder;
  const mods = order ? order.orderedMods(S.modPick, S.modIndex, MOD_GROUPS) : S.modPick;
  if (window.SDClothingMods) {
    return window.SDClothingMods.compose(base, mods, S.modIndex, MOD_GROUPS);
  }
  return [...mods, base].filter(Boolean).join(" ");
}

function rememberCombo(text, base) {
  if (S.modPick.length && text !== base) {
    S.comboTags.set(String(text).toLowerCase(), { mods: [...S.modPick], base });
  } else {
    S.comboTags.delete(String(text).toLowerCase());
  }
}

// Normal word selection always inserts only the original word and does not read combination drafts.
function pickTerm(text, cat) {
  return addTerm(text);
}

function resetComboDraft() {
  S.modPick = [];
  S.modBase = "";
  S.modTarget = "";
}

function resetLibraryDrafts() {
  resetComboDraft();
  S.modsOpen = false;
}

function startCombo(text) {
  resetComboDraft();
  S.modBase = text;
  S.modTarget = S.libraryTarget;
  S.modsOpen = true;
  renderMods();
  if ($("libModsBody")) $("libModsBody").scrollTop = 0;
  $("libMods").scrollIntoView({ block: "nearest" });
}

// Toggling updates only the draft and preview without finding or replacing terms already typed in the prompt.
function toggleMod(en) {
  if (!S.modBase) return toast("先点服装词旁的「组合」选择对象");
  const low = String(en).toLowerCase();
  const i = S.modPick.findIndex((m) => m.toLowerCase() === low);
  if (!S.modIndex?.has(low)) return;
  if (i >= 0) S.modPick.splice(i, 1); else S.modPick.push(en);
  renderMods();
}

function insertCombo() {
  if (!S.modBase || !S.modPick.length) return toast("先选择对象和修饰语");
  if (S.modTarget !== S.libraryTarget) {
    resetComboDraft();
    renderMods();
    return toast("输入位置已切换，请重新选择组合对象");
  }
  const text = comboText(S.modBase);
  rememberCombo(text, S.modBase);
  addTerm(text);
  resetComboDraft();
  S.modsOpen = false;
  renderMods();
}

/* Combination pre-input. */

// Draft only lasts for this open session and does not restore old selections or take over inserted terms; negative prompts and sources.

/* Prompt source and final send preview show only sources provable from the current state: autoTriggers records words actually written by this function and unrecorded identical words count as handwritten without guessing, LoRA base words and current outfit come from the structured selectedTriggerTags source, and negative shows only the final input text without splitting out hidden fixed words. */
function promptSourceIds(key) {
  if (key === "i2iPrompt") {
    return { box: "i2iPrompt", neg: "i2iNegative", auto: "i2iSrcAuto",
             lora: "i2iSrcLora", user: "i2iSrcUser", final: "i2iFinalPreview" };
  }
  if (key === "rpPrompt") {
    return { box: "rpPrompt", neg: "rpNegative", auto: "rpSrcAuto",
             lora: "rpSrcLora", user: "rpSrcUser", final: "rpFinalPreview" };
  }
  return { box: "prompt", neg: "negative", auto: "promptSrcAuto",
           lora: "promptSrcLora", user: "promptSrcUser", final: "promptFinalPreview" };
}

function activeLoraSourceLines() {
  const lines = [];
  S.loras.filter((l) => l.active).forEach((l) => {
    const name = l.base || l.name;
    const base = loraBaseTags(l);
    if (base.length) lines.push(`${name} · 基础固定输入：${base.join(", ")}`);
    const outfit = loraOutfits(l).length ? selectedOutfit(l) : null;
    if (outfit && !outfit.is_base) {
      lines.push(`${name} · 当前「${outfit.label}」：${(outfit.tags || []).join(", ")}`);
    }
    if (!base.length && !outfit) {
      lines.push(`${name} · 原始触发词：${(l.triggers || []).join(", ") || "（空）"}`);
    }
  });
  return lines;
}

function appendStructuredLoras(text, loras) {
  const active = (loras || []).filter((l) => l && l.name);
  let out = String(text || "");
  active.forEach((lora) => {
    const split = lora.unet_weight != null || lora.te_weight != null;
    const weights = split ? `te=${Number(lora.te_weight ?? lora.weight ?? 1)}:unet=${Number(lora.unet_weight ?? lora.weight ?? 1)}` : Number(lora.weight ?? 1);
    const token = `<lora:${lora.name}:${weights}>`;
    out = out ? `${out}, ${token}` : token;
  });
  return out;
}

function composePositivePreview(text, loras) {
  const active = (loras || []).filter((l) => l && l.name);
  return appendStructuredLoras(cleanPromptForRequest(text, active), active);
}

function attentionPromptIds(key) {
  if (key === "i2iPrompt") return { summary: "i2iAttention", details: "i2iAttentionDetail" };
  if (key === "rpPrompt") return { summary: "rpAttention", details: "rpAttentionDetail" };
  return { summary: "promptAttention", details: "promptAttentionDetail" };
}

function attentionPreserveEnabled() {
  const toggle = $("attnPreserve");
  if (toggle) return !!toggle.checked;
  return S.settings?.attention_preserve !== false;
}

function renderAttention(key, result) {
  const ids = attentionPromptIds(key);
  const summary = $(ids.summary);
  const details = $(ids.details);
  if (!summary) return;
  if (!result) {
    summary.textContent = "长提示词关注度：统计中…";
    if (details) details.textContent = "";
    return;
  }
  const approximate = result.estimated ? "约 " : "";
  const state = result.enabled ? "后段提权开" : "后段提权关";
  summary.textContent = result.token_count
    ? `${approximate}CLIP ${result.token_count} tokens · ${result.chunks} 块（每块 ${result.chunk_tokens}）`
      + ` · ${state}${result.late_count ? ` · ${result.late_count} 词已提权` : ""}`
    : "提示词为空";
  if (details) {
    const lines = [];
    if (result.warnings?.length) lines.push(...result.warnings);
    const late = (result.terms || []).filter((term) => term.added_weight);
    if (late.length) {
      lines.push("第二块起已温和提权的词：");
      late.forEach((term) => lines.push(
        `· 第 ${term.chunk_end + 1} 块 / ${term.added_weight}x / ${term.text}`));
    }
    if (result.explicit_weight_count) {
      lines.push(`已有显式权重的 ${result.explicit_weight_count} 个词保持原样。`);
    }
    if (!lines.length) lines.push("全部词都在第一块，未改动提示词。");
    details.textContent = lines.join("\n");
  }
}

function scheduleAttentionAnalysis(key) {
  const ids = promptSourceIds(key);
  const box = $(ids.box);
  if (!box || typeof api !== "function") return;
  clearTimeout(S.attentionTimer[key]);
  S.attentionTimer[key] = setTimeout(() => runAttentionAnalysis(key), 250);
}

function runAttentionAnalysis(key) {
  const ids = promptSourceIds(key);
  const box = $(ids.box);
  if (!box || typeof api !== "function") return;
  const loras = activeLoras();
  const raw = cleanPromptForRequest(box.value, loras);
  const seq = ++S.attentionSeq[key];
  if (!raw.trim()) {
    S.attention[key] = null;
    renderAttention(key, null);
    return;
  }
  api("/api/prompt/analyze", {
    method: "POST",
    body: JSON.stringify({
      prompt: raw,
      loras,
      attention_preserve: attentionPreserveEnabled(),
    }),
  }).then((result) => {
    if (seq !== S.attentionSeq[key]) return;
    const nowRaw = cleanPromptForRequest(box.value, activeLoras());
    if (nowRaw !== raw) return;
    S.attention[key] = result;
    renderAttention(key, result);
    renderPromptProvenance(key, { skipAnalysis: true });
  }).catch(() => {
    if (seq !== S.attentionSeq[key]) return;
    const summary = $(attentionPromptIds(key).summary);
    if (summary) summary.textContent = "长提示词关注度：统计服务暂不可用";
  });
}

function renderPromptProvenance(key, options = {}) {
  const ids = promptSourceIds(key);
  const box = $(ids.box);
  if (!box) return;
  const parts = splitPromptParts(box.value);
  const present = new Set(promptTriggerLeaves(box.value).map(promptTriggerKey));
  const autoTerms = (S.autoTriggers[key] || []).filter((term) => present.has(promptTriggerKey(term)));
  const counts = new Map();
  autoTerms.forEach((term) => counts.set(promptTriggerKey(term), (counts.get(promptTriggerKey(term)) || 0) + 1));
  const userTerms = removePromptTriggerParts(box.value, counts);
  const sentenceKeys = S.sentenceTerms?.[key] || new Set();
  const sentences = userTerms.filter((part) => sentenceKeys.has(promptTermKey(part)));
  const written = userTerms.filter((part) => !sentenceKeys.has(promptTermKey(part)));
  const loraLines = activeLoraSourceLines();
  const userNeg = $(ids.neg)?.value || "";

  if ($(ids.auto)) {
    $(ids.auto).textContent = autoTerms.length
      ? `系统写入 ${autoTerms.length} 个 LoRA 触发词：${autoTerms.join(", ")}`
      : "无额外模板或自动触发词";
  }
  if ($(ids.lora)) {
    $(ids.lora).textContent = loraLines.length ? loraLines.join("\n")
      : "未从模型列表启用 LoRA；手写标签仍按原文发送";
  }
  if ($(ids.user)) {
    $(ids.user).textContent = written.length ? written.join(", ") : "（空）";
  }
  const sentenceBox = $(ids.user + "Sentences");
  if (sentenceBox) sentenceBox.textContent = sentences.length ? sentences.join(", ") : "（空）";
  if ($(ids.final)) {
    const loras = activeLoras();
    const cleaned = cleanPromptForRequest(box.value, loras);
    const analyzed = S.attention[key];
    const base = analyzed && analyzed.raw === cleaned
      ? analyzed.effective : cleaned;
    const pos = appendStructuredLoras(base, loras);
    $(ids.final).textContent = [
      `正面：${pos || "（空）"}`,
      `负面：${userNeg.trim() || "（空）"}`,
    ].join("\n");
  }
  if (!options.skipAnalysis) scheduleAttentionAnalysis(key);
}

// Show backend probe results at the top of the Directory and Backend Settings dialog so users can see at a glance which backend the client is using after switching computers or a wrong auto-probe.
async function renderBackendInfo() {
  const el = $("backendInfo");
  if (!el) return;
  try {
    const info = await api("/api/backend");
    const cur = info.current || {};
    const name = { a1111: "A1111", forge: "Forge", comfyui: "ComfyUI" }[cur.kind] || cur.kind;
    const source = { manual: "手动指定", cache: "上次扫到的（缓存）", scan: "刚扫到的", running: "正在运行的后端" }[cur.source] || cur.source;
    el.innerHTML = cur.root
      ? [`<b>${escapeHtml(name || "已找到后端")}</b>：${escapeHtml(cur.root)}`,
         `Python：${escapeHtml(cur.python || "没找到")}`,
         `来源：${escapeHtml(source || "-")}${info.manual ? "（settings.json 里填的）" : ""}`,
         escapeHtml(cur.note || "")].filter(Boolean).join("<br>")
      : `<span class="err">没找到 SD 后端</span>${cur.note ? "<br>" + escapeHtml(cur.note) : ""}`;
    const choices = $("backendChoices");
    if (choices) {
      choices.innerHTML = "";
      const currentRoot = String(cur.root || "").toLowerCase();
      for (const item of info.candidates || []) {
        if (!item?.root || String(item.root).toLowerCase() === currentRoot) continue;
        const label = ({ a1111: "A1111", forge: "Forge", comfyui: "ComfyUI" }[item.kind]) || item.kind || "后端";
        const button = document.createElement("button");
        button.className = "ghost small";
        button.textContent = `切换到 ${label}`;
        button.title = item.root;
        button.addEventListener("click", async () => {
          if (!await uiConfirm(
            "切换到 {backend}？保存后需要重新启动 SD出图台。",
            "切换后端", {backend: label},
          )) return;
          button.disabled = true;
          try {
            const selected = await api("/api/backend/select", {
              method: "POST", body: JSON.stringify({ root: item.root }),
            });
            $("dirBackend").value = selected.selected?.root || item.root;
            toast(uiText(selected.message || "后端已保存，请重新启动客户端"), "ok");
            await renderBackendInfo();
          } catch (err) {
            toast(uiText("切换失败：{reason}", {reason: uiError(err)}), "err");
          } finally {
            button.disabled = false;
          }
        });
        choices.appendChild(button);
      }
    }
  } catch (err) {
    el.textContent = uiText("读取失败：{reason}", {reason: uiError(err)});
  }
}

// Version and self-update: checking only asks, and the user decides whether to install; before upgrading, the server backs up the whole current version to data/backup/, and the client must restart afterward to apply it.
async function renderUpdateInfo(force = false) {
  const el = $("updateInfo");
  if (!el) return null;
  el.className = "hint";
  el.textContent = "检查中…";
  try {
    const info = await api(`/api/update/check${force ? "?force=1" : ""}`);
    // Show only public versions in the UI, keep internal numbers in parentheses, and let the backend decide upgrades by internal number.
    const currentPublic = info.current_public || info.current || "?";
    const remotePublic = info.public_version || info.remote;
    const internalBuild = info.current && info.current !== currentPublic
      ? uiText("内部版本 {version}", {version: info.current}) : "";
    if ($("clientVersion")) {
      $("clientVersion").textContent = `v${currentPublic}${internalBuild ? ` · ${internalBuild}` : ""}`;
    }
    if (info.error) {
      el.className = "hint err";
      el.textContent = uiError(info);
      return info;
    }
    if (!info.configured) {
      el.textContent = uiText(info.hint || "还没填更新地址");
      return info;
    }
    if (info.available) {
      el.textContent = uiText("有新版本 v{remote}（当前 v{current}）", {
        remote: remotePublic, current: currentPublic,
      });
    } else {
      el.textContent = uiText("已经是最新版本（v{public}{internal}）", {
        public: currentPublic,
        internal: internalBuild ? ` · ${internalBuild}` : "",
      });
    }
    return info;
  } catch (err) {
    el.className = "hint err";
    el.textContent = uiText("检查失败：{reason}", {reason: uiError(err)});
    return null;
  }
}

function fillDirSettings() {
  const s = S.settings;
  $("dirBackend").value = s.webui_dir || "";
  $("dirUpdateUrl").value = s.update_url || "";
  $("dirList").value = (s.lora_dirs || []).join("\n");
  $("dirWebui").value = s.webui_lora_dir || "";
  $("dirAutoSync").checked = s.auto_sync_loras !== false;
  $("dirCivitaiToken").value = s.civitai_token || "";
  $("dirProxy").value = s.network_proxy || "";
  renderBackendInfo().catch(() => {});
  renderUpdateInfo().catch(() => {});
}

function openDirSettings() {
  if (document.documentElement.classList.contains("mobile")) return window.SDStudio?.show("settings");
  fillDirSettings();
  $("dirModal").hidden = false;
  armModalHistory();
}

async function saveDirSettings() {
  const dirs = $("dirList").value.split("\n").map((x) => x.trim()).filter(Boolean);
  const webui = $("dirWebui").value.trim();
  if (!dirs.length || !webui) return toast("目录不能空", "err");
  const backendBefore = (S.settings || {}).webui_dir || "";
  const backendNow = $("dirBackend").value.trim();
  try {
    const res = await api("/api/settings", {
      method: "POST",
      body: JSON.stringify({
        webui_dir: $("dirBackend").value.trim(),
        update_url: $("dirUpdateUrl").value.trim(),
        lora_dirs: dirs, webui_lora_dir: webui,
        auto_sync_loras: $("dirAutoSync").checked,
        civitai_token: $("dirCivitaiToken").value.trim(),
        network_proxy: $("dirProxy").value.trim(),
      }),
    });
    S.settings = res.settings;
    const fresh = await api("/api/resources/refresh", { method: "POST" });
    const accepted = acceptResources(fresh.resources);
    const n = (fresh.sync?.linked?.length || 0) + (fresh.sync?.copied?.length || 0);
    if (accepted) renderLoras(fresh.resources.loras);
    if (backendBefore !== backendNow) {
      // The path is computed once at startup, so only suggest a restart instead of making the button seem to do nothing.
      toast("后端目录已保存，重启客户端后生效", "ok");
    } else {
      toast(n ? `已保存，自动链接 ${n} 个 LoRA` : "已保存并刷新", "ok");
    }
    closeModal();
  } catch (err) {
    toast(uiError(err), "err");
  }
}

function renderGalleryHint() {
  $("galleryHint").textContent = S.gallery.loaded && !S.gallery.total
    ? uiText(window.SDLocal?.active
      ? "本地图库暂无图片，连接电脑后会自动同步原图。"
      : "图库暂无图片。")
    : "";
}

function bindEvents() {
  document.addEventListener("sd-languagechange", () => {
    renderGalleryHint();
    if (S.detail && !$("modal").hidden) renderImageMetadata(S.detail);
  });
  $("btnText2Img")?.addEventListener("click", () => {
    document.documentElement.classList.remove("rp-open", "pose-open");
    beginGenerationHistory("txt2img");
  });
  [["btnRepaint", "rp-open"], ["btnPose", "pose-open"]]
    .forEach(([id, active]) => $(id)?.addEventListener("click", () => {
      ["rp-open", "pose-open"].filter((name) => name !== active)
        .forEach((name) => document.documentElement.classList.remove(name));
    }));
  $("steps")?.addEventListener("input", () => {
    renderControlNet();
  });
  $("btnResumeQueue").addEventListener("click", resumeQueue);
  $("btnRetryFailure").addEventListener("click", retryLatestFailure);
  $("btnClearFailures").addEventListener("click", clearFailedHistory);
  $("btnGenerate").addEventListener("click", generate);
  $("generationHires").addEventListener("change", refreshModelControls);
  document.addEventListener("sd-generation-reference-updated", refreshModelControls);
  $("btnEditQualityTags").addEventListener("click", openQualityTagEditor);
  $("btnQualityTagAdd").addEventListener("click", () => {
    const tags = readQualityTagRows();
    if (tags.length >= QUALITY_TAG_LIMIT) return;
    tags.push({name: "", tags: "", draft: true});
    renderQualityTagRows(tags);
    const row = $("qualityTagRows").lastElementChild;
    if (document.documentElement.classList.contains("mobile")) row?.scrollIntoView({block: "nearest"});
    else row?.querySelector("[data-quality-name]")?.focus();
  });
  $("qualityTagRows").addEventListener("click", async (event) => {
    const button = event.target.closest("[data-quality-remove]");
    if (!button) return;
    await removeQualityTag(Number(button.dataset.qualityRemove));
  });
  $("qualityTagRows").addEventListener("input", event => {
    if (!event.isComposing) scheduleQualityTags();
  });
  $("qualityTagRows").addEventListener("compositionend", () => scheduleQualityTags());
  $("qualityTagModal").querySelectorAll("[data-quality-close]").forEach((el) => {
    el.addEventListener("click", closeQualityTagEditor);
  });
  $("btnModelPresetReset")?.addEventListener("click", resetModelGenerationPreset);
  // Reference image ControlNet: slots are built by renderControlNet, so only attach those global ones here.
  $("cnAdd").addEventListener("click", () => {
    S.controlnets.push(newControlNetSlot(defaultControlNetType()));
    renderControlNet();
  });
  $("cnFile").addEventListener("change", (e) => {
    pickControlNetFile(e.target.files?.[0], S.cnPickTarget)
      .catch((err) => toast(uiError(err), "err"));
    e.target.value = "";              // The same image can be selected again.
  });
  $("posePickClose").addEventListener("click", closePosePicker);
  $("posePickModal").querySelector(".modal-bg").addEventListener("click", closePosePicker);
  // Drop an image directly onto the window to use it as a reference, faster than two file-dialog clicks on desktop, and attach it to the first empty slot.
  document.addEventListener("dragover", (e) => { if (e.dataTransfer) e.preventDefault(); });
  document.addEventListener("drop", (e) => {
    const file = e.dataTransfer?.files?.[0];
    if (!file || !file.type.startsWith("image/")) return;
    e.preventDefault();
    pickControlNetFile(file, S.controlnets.length ? firstEmptyControlNetSlot() : -1)
      .catch((err) => toast(uiError(err), "err"));
  });
  const batch = $("batchCount");
  const choices = $("batchChoices");
  const syncBatchChoices = () => choices.querySelectorAll("[data-batch]").forEach(button => {
    button.setAttribute("aria-pressed", String(button.dataset.batch === batch.value));
  });
  batch.addEventListener("change", syncBatchChoices);
  choices.addEventListener("click", event => {
    const button = event.target.closest("[data-batch]");
    if (!button) return;
    batch.value = button.dataset.batch;
    batch.dispatchEvent(new Event("change", {bubbles: true}));
  });
  document.addEventListener("sd-create-open", syncBatchChoices);
  for (const event of ["sd-create-open", "sd-create-close", "sd-languagechange"]) {
    document.addEventListener(event, updateQueueInfo);
  }
  syncBatchChoices();
  $("btnInterrupt").addEventListener("click", async () => {
    try { await api("/api/interrupt", { method: "POST" }); toast("已发送中断"); }
    catch (err) { toast(uiError(err), "err"); }
  });
  // Start backend: the desktop top-bar button uses this path; mobile has no such button and uses the shell three-dot menu.
  async function startBackend(btn) {
    const label = btn.textContent;
    btn.disabled = true;
    btn.textContent = "启动中…";
    S.backendStarting = true;
    toast(uiText("正在拉起 {backend}，首次启动可能需要约 1 分钟，请稍等", {
      backend: backendLabel(),
    }));
    try {
      const res = await api("/api/engine/start", { method: "POST" });
      toast(res.ready ? uiText("后端已就绪") : (res.reason ? uiError(res) : uiText("已拉起，仍在加载，稍后自动就绪")), res.ready ? "ok" : "");
    } catch (err) {
      toast(uiError(err), "err");
    }
    S.backendStarting = false;
    btn.textContent = label;
    refreshStatus();
  }
  $("btnStartBackend").addEventListener("click", () => startBackend($("btnStartBackend")));
  // Close Backend stops only the current backend without exiting the client, and Start Backend is required before generating again.
  async function stopBackend() {
    if (S.restart?.running) return toast(uiText("后端正在重启，不能关闭"), "err");
    if (!await uiConfirm("关闭后端？正在生成的任务会中断。")) return;
    const btn = $("btnStopBackend");
    if (btn) {
      btn.disabled = true;
      btn.textContent = uiText("正在关闭后端…");
    }
    toast(uiText("正在关闭后端…"));
    try {
      const res = await api("/api/engine/stop", { method: "POST" });
      if (res.stopped) {
        toast(uiText("后端已关闭"), "ok");
      } else if (res.blocked) {
        toast(uiError(res.reason || "关闭后端失败"), "err");
      } else {
        toast(uiText(res.reason || "后端没在运行"));
      }
    } catch (err) {
      toast(uiError(err), "err");
    } finally {
      if (btn) btn.textContent = "关闭后端";
      refreshStatus();
    }
  }
  // Restart backend uses the same in-app confirmation dialog from the desktop top bar, directory dialog, and phone entry.
  async function restartBackend() {
    if (S.restart?.running) return toast("后端已经在重启中");
    if (!await uiConfirm("重启后端？正在生成的任务会中断。")) {
      return;
    }
    try {
      const res = await api("/api/engine/restart", { method: "POST" });
      toast(res.already ? "后端已经在重启中"
                        : "正在重启后端：先停旧的再拉新的，约 1 分钟", "ok");
      S.restartRunning = true;
      refreshStatus();
    } catch (err) {
      toast(uiError(err), "err");
    }
  }
  $("btnRestartBackend").addEventListener("click", restartBackend);
  $("btnRestartBackend2")?.addEventListener("click", restartBackend);
  $("btnStopBackend")?.addEventListener("click", stopBackend);
  bindImageZoom();
  // Tap to wake page arrows when viewing large images on phone and fade them after 2.5 seconds idle.
  ["pointerdown", "touchstart", "wheel"].forEach((evt) =>
    $("modal").addEventListener(evt, wakeModalUi, { passive: true }));

  // Collapse the width and height number inputs on mobile because preset chips cover common ratios, expanding only for exact sizes.
  if (document.documentElement.classList.contains("mobile")) {
    const sizeBtn = $("btnCustomSize");
    if (sizeBtn) {
      sizeBtn.addEventListener("click", () => {
        const custom = document.documentElement.getAttribute("data-size") === "custom";
        document.documentElement.setAttribute("data-size", custom ? "preset" : "custom");
        sizeBtn.textContent = custom ? "自定义尺寸…" : "收起自定义";
      });
    }
  }

  // Mobile version: bottom tab switching; on desktop, html lacks the .mobile class so this block does not exist.
  const tabBar = document.getElementById("mobileTabs");
  if (tabBar && document.documentElement.classList.contains("mobile")) {
    const showTab = (name) => {
      if (window.SDStudio) return window.SDStudio.show(name);
      document.documentElement.setAttribute("data-tab", name);
      for (const btn of tabBar.querySelectorAll("button")) {
        btn.classList.toggle("on", btn.dataset.tab === name);
      }
      window.scrollTo(0, 0);
      // Inpaint page (replaced the Pose tab from 2026-10-03): thumbnails and canvas size are computed on the fly.
      if (name === "rp" && window.SDRepaint && SDRepaint.refresh) SDRepaint.refresh();
      // The pose library is a page-load snapshot and refetches on returning to the pose page to avoid stale lists.
      if (name === "pose" && window.SDPose && SDPose.refresh) SDPose.refresh();
    };
    for (const btn of tabBar.querySelectorAll("button")) {
      btn.addEventListener("click", () => {
        if (btn.dataset.action === "create" && window.SDStudio?.openCreatePage) {
          return window.SDStudio.openCreatePage();
        }
        showTab(btn.dataset.tab);
      });
    }
    S.showTab = showTab;
    // Re-entering the app or whole page always lands on the model page, while the generator page opens separately from the center plus button.
    showTab("models");
  }

  // Phone pairing page contains channel toggle, pairing code, device list, and shell APK distribution.
  $("btnPair").addEventListener("click", () => {
    if(window.SDLocal?.active && typeof window.SDShell?.pair === "function")window.SDShell.pair();
    else location.href = "/pair";
  });
  try {
    if (sessionStorage.getItem("sd_comfy_ui") === "1" && !document.documentElement.classList.contains("mobile")) {
      $("btnOpenComfyUI").hidden = false;
    }
  } catch (_) {}
  $("btnOpenComfyUI").addEventListener("click", () => {
    window.open("/api/engine/comfy-ui", "_blank", "noopener,noreferrer");
    $("btnOpenComfyUI").closest("details").open = false;
  });
  $("btnQuit").addEventListener("click", async () => {
    const button = $("btnQuit");
    button.disabled = true;
    try {
      const result = await api("/api/quit", { method: "POST" });
      if (!result.ok) throw new Error(result.error || "出图台未能退出");
    } catch (error) {
      button.disabled = false;
      toast(uiError(error), "err");
      return;
    }
    // Also close the window: standalone window in - -app mode usually allows it while regular browser tabs refuse, so leave the hint text below for manual closing and keep the tray fallback.
    setTimeout(() => { try { window.close(); } catch (error) { /* If the browser disallows it, allow skipping it. */ } }, 600);
    document.body.innerHTML =
      `<div style="display:flex;align-items:center;justify-content:center;height:100vh;
        color:#8b93a7;font:14px system-ui;text-align:center;line-height:1.9">
        <div>
          <div>${escapeHtml(uiText("客户端已退出，可以关掉这个窗口了"))}</div>
          <div>${escapeHtml(uiText("再次双击 SD Studio 后，此页面会自动重新连接。"))}</div>
        </div>
      </div>`;
    // After exit the service is stopped and this page is useless; on next launcher start it reconnects and refreshes to the UI without stacking an extra window.
    const timer = setInterval(async () => {
      try {
        await api("/api/status");
        clearInterval(timer);
        location.reload();
      } catch { /* The service has not returned yet, keep waiting. */ }
    }, 1500);
  });
  $("btnRefreshRes").addEventListener("click", async () => {
    const res = await api("/api/resources/refresh", { method: "POST" });
    if (acceptResources(res.resources)) renderLoras(res.resources.loras);
    toast(uiText("资源已刷新：{models} 底模 / {loras} LoRA", {models: res.resources.checkpoints.length, loras: res.resources.loras.length}), "ok");
  });
  $("btnImport").addEventListener("click", async () => {
    const res = await api("/api/import", { method: "POST" });
    toast(res.ok ? uiText("开始导入历史出图") : uiError(res), res.ok ? "ok" : "err");
  });

  $("model").addEventListener("change", onModelChange);
  $("width").addEventListener("input", markActiveSize);
  $("height").addEventListener("input", markActiveSize);
  for (const id of ["steps", "cfg", "sampler", "scheduler"]) {
    $(id)?.addEventListener("change", scheduleModelGenerationPresetSave);
  }

  $("btnApplyLoras").addEventListener("click", applyLoras);
  $("btnClearLoras").addEventListener("click", clearLoras);
  // Selecting a LoRA on phone uses the full-screen dialog, and the generator list stays collapsed until Expand all is clicked.
  $("btnLoraPick")?.addEventListener("click", openLoraGallery);
  $("btnLoraToggle")?.addEventListener("click", () => {
    S.loraExpandAll = !S.loraExpandAll;
    drawLoras();
  });

  bindLibraryNavigation();
  $("btnLibrary").addEventListener("click", openLibrary);
  $("btnSortTerms").addEventListener("click", () => {
    if (sortPromptTerms()) {
      renderPickedTerms();
      toast("已按词库分类顺序重排", "ok");
    } else {
      toast("提示词已经是有序的");
    }
  });
  $("btnDirSettings")?.addEventListener("click", openDirSettings);
  document.addEventListener("sd-languagechange", () => {
    updateModelPresetUi();
    if (S.downloads.length) {
      renderDownloadList(S.downloads);
      if ($("downloadCenter").open) renderDownloadList(S.downloads, $("downloadCenterList"), true);
    }
    if ($("dirModal")?.hidden === false) {
      renderBackendInfo().catch(() => {});
      renderUpdateInfo().catch(() => {});
    }
  });
  $("btnTopSettings")?.addEventListener("click", () => {
    if ($("dirModal").hidden) openDirSettings();
    else {
      $("dirModal").hidden = true;
      disarmModalHistory();
    }
  });
  const exportLogs = $("btnExportLogs");
  exportLogs.hidden = document.documentElement.classList.contains("mobile");
  exportLogs.addEventListener("click", async () => {
    const btn = exportLogs;
    btn.disabled = true;
    btn.textContent = uiText("正在导出日志…");
    try {
      const response = await fetch("/api/diagnostics/export", {method: "POST"});
      if (!response.ok || !response.headers.get("Content-Type")?.startsWith("application/zip")) {
        throw new Error("Diagnostics export failed");
      }
      const url = URL.createObjectURL(await response.blob());
      const download = document.createElement("a");
      download.href = url;
      download.download = "SD-Studio-diagnostics.zip";
      document.body.append(download);
      download.click();
      download.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      toast(uiText("日志已导出，分享前请检查内容"), "ok");
    } catch {
      toast(uiText("日志导出失败"), "err");
    } finally {
      btn.disabled = false;
      btn.textContent = uiText("导出日志");
    }
  });
  $("btnLoraGallery")?.addEventListener("click", openLoraGallery);
  $("btnOnlineToggle").addEventListener("click", toggleOnlineBar);
  const paidFilters = [$("onlineHidePaid"), $("modelMarketHidePaid")].filter(Boolean);
  let hidePaid = false;
  try { hidePaid = localStorage.getItem("sd-hide-paid") === "true"; } catch (_) {}
  paidFilters.forEach(input => {
    input.checked = hidePaid;
    input.addEventListener("change", () => {
      paidFilters.forEach(other => { other.checked = input.checked; });
      try { localStorage.setItem("sd-hide-paid", String(input.checked)); } catch (_) {}
      if (S.loraMode) searchOnline();
      window.SDModelMarket?.refilter();
    });
  });
  ["onlineSource", "onlineType", "onlineBase"].forEach((id) => $(id)?.addEventListener("change", () => {
    updateOnlineHint();
    if (S.loraMode) searchOnline();
  }));
  $("btnOnlineGo").addEventListener("click", searchOnline);
  const onOnlineScroll = () => {
    if (onlineAtLoadThreshold()) scheduleOnlineAutoFill();
  };
  $("loraGrid").addEventListener("scroll", onOnlineScroll, {passive: true});
  $("loraModal")?.querySelector(".lora-body")?.addEventListener("scroll", onOnlineScroll, {passive: true});
  window.addEventListener("offline", () => {
    if (window.SDLocal?.active) {
      ++S.jobsRevision;
      S.jobsOffline = true;
      clearOfflineGenerationHistory();
      renderGenerationStatus();
    }
    if (!S.loraMode) return;
    S.onlineRequest?.abort();
    S.onlineRequest = null;
    S.onlineToken++;
    S.onlineItems = [];
    S.onlineLoaded = false;
    S.onlineFailed = false;
    S.onlineCursor = "";
    window.SDOnlineCovers?.clear($("loraGrid"));
    $("loraGrid").replaceChildren();
    $("loraGridCount").textContent = "在线目录未连接";
    $("btnOnlineGo").disabled = false;
    $("btnOnlineGo").textContent = "搜索";
    updateOnlineLoraWatermark();
  });
  window.addEventListener("online", () => {
    if (S.loraMode && !S.onlineRequest && !S.onlineItems.length) searchOnline();
  });
  $("onlineQuery").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.isComposing && !e.repeat) {
      e.preventDefault();
      searchOnline();
    }
  });
  document.querySelectorAll("[data-open-downloads]").forEach(button => {
    button.addEventListener("click", openDownloadCenter);
  });
  $("loraSearch").addEventListener("input", debounce(() => renderLoraGrid(true), 200));
  $("loraFilters").querySelectorAll("[data-loraclass]").forEach((btn) => {
    btn.addEventListener("click", () => {
      S.loraClass = btn.dataset.loraclass || "";
      rememberLoraClass(S.loraClass);
      renderLoraFilters();
      renderLoraGrid(true);
    });
  });
  $("coverSearch").addEventListener("input", debounce(() => loadCoverChoices(), 300));
  $("btnCoverMore").addEventListener("click", () => loadCoverChoices(true));
  $("btnCoverClear").addEventListener("click", () => {
    if (S.coverTarget !== null && S.coverTarget !== undefined) clearCover(S.coverTarget);
  });
  // The cover dialog overlays the LoRA library and closing it must not close the library.
  $("coverModal").querySelectorAll("[data-cover-close]").forEach((el) => {
    el.addEventListener("click", () => { $("coverModal").hidden = true; disarmModalHistory(); });
  });
  $("delLoraConfirm").addEventListener("change", (e) => {
    $("btnDelLoraGo").disabled = !e.target.checked;      // Deletion requires a manual check first.
  });
  $("btnDelLoraGo").addEventListener("click", confirmDeleteLora);
  $("delLoraModal").querySelectorAll("[data-del-close]").forEach((el) => {
    el.addEventListener("click", () => { $("delLoraModal").hidden = true; S.delTarget = null; disarmModalHistory(); });
  });
  $("btnTrigReset").addEventListener("click", resetTriggerEditor);
  $("btnTrigSave").addEventListener("click", saveTriggerEditor);
  $("btnTrigAdd").addEventListener("click", addTrigGroup);
  $("btnTrigClearBase").addEventListener("click", async () => {
    const input = $("trigBaseInput");
    if (!input.value.trim()) return;
    $("btnTrigClearBase").focus({preventScroll: true});
    if (!await uiConfirm("清空基础提示词？", "确认清空", {}, "", {}, "清空")) return;
    input.value = "";
    if ($("trigSaveStatus")) $("trigSaveStatus").textContent = "";
  });
  $("trigOutfits").addEventListener("click", async (event) => {
    const addToBase = event.target.closest("[data-trig-to-base]");
    if (addToBase) {
      await confirmAppendToBase(Number(addToBase.dataset.trigToBase));
      return;
    }
    const button = event.target.closest("[data-trig-remove]");
    if (!button) return;
    const index = Number(button.dataset.trigRemove);
    await confirmRemoveTrigGroup(index);
  });
  $("trigModal").addEventListener("input", () => {
    if ($("trigSaveStatus")) $("trigSaveStatus").textContent = "";
  });
  $("trigModal").querySelectorAll("[data-trig-close]").forEach((el) => {
    el.addEventListener("click", closeTriggerEditor);
  });
  $("btnLoraApply").addEventListener("click", async () => {
    const embedded = $("loraModal").classList.contains("lora-create-tab-mode");
    await applyLoras();
    if (embedded) {
      if ($("loraModal").classList.contains("lora-create-tab-mode")) renderLoraGrid();
    } else if (S.loras.some((l) => l.active)) closeModal();
    else renderLoraGrid();
  });
  $("btnSaveDirs").addEventListener("click", saveDirSettings);
  $("btnGalleryToggle").addEventListener("click", () => {
    setGalleryCollapsed(!document.body.classList.contains("gallery-collapsed"));
  });
  $("btnPickMode").addEventListener("click", () => {
    if (!selectMode()) setSelectMode(true);
    else pickNextGalleryBatch(20);
  });
  $("btnPickExit").addEventListener("click", () => setSelectMode(false));
  $("gallerySelectionCancel").addEventListener("click", cancelGalleryOperation);
  $("gallerySelectionDownload").addEventListener("click", downloadGalleryPicked);
  $("gallerySelectionDelete").addEventListener("click", () => batchAction("delete"));
  $("btnPickAll").addEventListener("click", () => {
    S.gallery.items.flatMap(cardIds).forEach((id) => S.picked.add(id));
    document.querySelectorAll("#galleryGrid .card").forEach((card) => card.classList.add("picked"));
    updateBatchBar();
  });
  $("btnPickNone").addEventListener("click", () => {
    galleryPickGeneration++;
    S.picked.clear();
    document.querySelectorAll("#galleryGrid .card").forEach((card) => card.classList.remove("picked"));
    updateBatchBar();
  });
  $("btnBatchFav").addEventListener("click", () => batchAction("favorite"));
  $("btnBatchUnfav").addEventListener("click", () => batchAction("unfavorite"));
  $("btnBatchDelete").addEventListener("click", () => batchAction("delete"));
  $("btnBatchExport").addEventListener("click", exportPicked);
  $("libSearch").addEventListener("input", debounce(() => {
    S.libQuery = $("libSearch").value;
    renderLibrary();
    if ($("libList")) $("libList").scrollTop = 0;
  }, 200));
  // Initial modifier panel state: collapsed by default on Android per the user request to enter the word list without swiping, expanded by default on desktop, and remembered after manual toggles; the modifier panel resets to collapsed on each refresh because expanded state is session-only and not written to localStorage.
  S.modsOpen = false;
  $("btnModsToggle").addEventListener("click", () => {
    const nextOpen = !S.modsOpen;
    resetComboDraft();
    S.modsOpen = nextOpen;
    renderMods();
    if (nextOpen && $("libModsBody")) $("libModsBody").scrollTop = 0;
  });
  $("btnComboInsert").addEventListener("click", insertCombo);
  $("btnComboCancel").addEventListener("click", () => {
    resetLibraryDrafts();
    renderMods();
  });
  // Editing the prompt manually or through other buttons updates selected entries and source preview too.
  $("prompt").addEventListener("input", debounce(() => {
    if (!$("libModal").hidden) renderPickedTerms();
    renderPromptProvenance("prompt");
  }, 300));
  $("negative").addEventListener("input", debounce(() => renderPromptProvenance("prompt"), 300));
  if ($("i2iPrompt")) {
    $("i2iPrompt").addEventListener("input", debounce(() => {
      if (!$("libModal").hidden && S.libraryTarget === "i2iPrompt") renderPickedTerms();
      renderPromptProvenance("i2iPrompt");
    }, 300));
  }
  if ($("i2iNegative")) {
    $("i2iNegative").addEventListener("input", debounce(() => renderPromptProvenance("i2iPrompt"), 300));
  }
  if ($("rpPrompt")) {
    $("rpPrompt").addEventListener("input", debounce(() => {
      if (!$("libModal").hidden && S.libraryTarget === "rpPrompt") renderPickedTerms();
      renderPromptProvenance("rpPrompt");
    }, 300));
  }
  if ($("rpNegative")) {
    $("rpNegative").addEventListener("input", debounce(() => renderPromptProvenance("rpPrompt"), 300));
  }

  $("galleryQuery").addEventListener("input", debounce(() => loadGallery(true), 350));
  $("galleryFav").addEventListener("change", (e) => { S.favOnly = e.target.checked; loadGallery(true); });
  const galleryScroll = () => { S.gallery.error = false; queueGalleryAutoLoad(); };
  document.querySelector(".gallery-panel").addEventListener("scroll", galleryScroll, {passive: true});
  window.addEventListener("scroll", galleryScroll, {passive: true});
  window.addEventListener("resize", queueGalleryAutoLoad);
  window.addEventListener("online", galleryScroll);
  if (window.IntersectionObserver) {
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) queueGalleryAutoLoad();
    }, {rootMargin: "600px"});
    observer.observe($("gallerySentinel"));
  }

  document.querySelectorAll("[data-close]").forEach((el) => el.addEventListener("click", closeModal));
  $("btnDeleteGroup").addEventListener("click", deleteGalleryGroup);
  document.querySelectorAll("[data-group-close]").forEach((el) => el.addEventListener("click", closeGalleryGroup));
  document.addEventListener("keydown", event => {
    if (event.key !== "Escape") return;
    if (closeTopOverlay()) {
      event.preventDefault();
      event.stopImmediatePropagation();
    } else if (document.documentElement.classList.contains("rp-open")) {
      event.preventDefault();
      window.SDRepaint?.close();
    }
  }, true);
  document.addEventListener("keydown", (e) => {
    if ($("modal").hidden || $("galleryUpscale")?.open) return;
    if (["INPUT", "SELECT", "TEXTAREA"].includes(e.target?.tagName)) return;   // Do not steal arrow keys from input fields.
    if (e.key === "ArrowLeft") { e.preventDefault(); gotoAdjacent(-1); }
    if (e.key === "ArrowRight") { e.preventDefault(); gotoAdjacent(1); }
  });

  $("openGalleryUpscale")?.addEventListener("click", () => {
    if (!S.detail || $("galleryUpscale").open) return;
    $("hiresError").hidden = true;
    $("galleryUpscale").showModal();
  });
  $("closeGalleryUpscale")?.addEventListener("click", () => $("galleryUpscale").close());
  $("btnHires").addEventListener("click", doHires);
  $("hiresFace").addEventListener("input", (event) => {
    const slider = event.currentTarget;
    const percentage = `${Math.round(Number(slider.value) * 100)}%`;
    $("hiresFaceValue").value = percentage;
    slider.setAttribute("aria-valuetext", percentage);
  });
  $("btnReuse").addEventListener("click", () => reuseParams());
  $("btnReuseSeed").addEventListener("click", () => reuseParams(true));
  $("btnReuseLastSeed")?.addEventListener("click", () => {
    const last = (S.results || []).find((item) => item && item.seed != null && item.seed !== "")
      || (S.gallery || []).find((item) => item && item.seed != null && item.seed !== "");
    if (!last) return toast(uiText("暂无可复用的上次种子"), "err");
    $("seed").value = last.seed;
    toast(uiText("已填入上次种子：{seed}", {seed: last.seed}), "ok");
  });
  $("btnPrevImg").addEventListener("click", () => gotoAdjacent(-1));
  $("btnNextImg").addEventListener("click", () => gotoAdjacent(1));
  // Album-style large image toggles the detail drawer from the bottom button row on phones.
  $("btnSheet").addEventListener("click", () => {
    if ($("modal").classList.contains("sheet-open")) { collapseDetails(); return; }
    const open = $("modal").classList.toggle("sheet-open");
    $("btnSheet").textContent = open ? "收起详情" : "详情";
  });
  $("btnReveal").addEventListener("click", async () => {
    if (!S.detail) return;
    try {
      const res = await api(`/api/reveal/${S.detail.id}`, { method: "POST" });
      if (!res.ok) return toast(uiError(res), "err");
      toast("已在资源管理器里选中该文件");
    } catch (err) {
      toast(uiError(err), "err");
    }
  });
  // Open the image storage directory data/images; desktop only and the endpoint accepts local requests only.
  if ($("btnOpenFolder")) {
    $("btnOpenFolder").addEventListener("click", async () => {
      try {
        const res = await api("/api/open-folder", {
          method: "POST",
          body: JSON.stringify({ which: "images" }),
        });
        if (!res.ok) return toast(uiError(res), "err");
        toast(`已打开图片目录：${res.path}`);
      } catch (err) {
        toast(uiError(err), "err");
      }
    });
  }
  $("btnFav").addEventListener("click", async () => {
    if (!S.detail) return;
    const res = await api(`/api/gallery/${S.detail.id}/favorite`, { method: "POST" });
    S.detail.favorite = res.favorite ? 1 : 0;
    $("btnFav").textContent = res.favorite ? "取消收藏" : "收藏";
    $("btnFav").setAttribute("aria-pressed", String(!!res.favorite));
    loadGallery(true, true);
  });
  $("btnDelete").addEventListener("click", deleteCurrentImage);

  $("prompt").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      if (!e.repeat && !e.isComposing) generate();
    }
  });
  [["i2iAttention", "i2iAttentionDetail"], ["rpAttention", "rpAttentionDetail"]]
    .forEach(([summaryId, detailId]) => {
      const summary = $(summaryId);
      const detail = $(detailId);
      if (!summary || !detail) return;
      summary.style.cursor = "pointer";
      summary.title = "点一下展开/收起后段词与提示";
      summary.addEventListener("click", () => { detail.hidden = !detail.hidden; });
    });
  if ($("attnPreserve")) {
    $("attnPreserve").addEventListener("change", async (event) => {
      const enabled = !!event.target.checked;
      S.settings.attention_preserve = enabled;
      try {
        await api("/api/settings", {
          method: "POST",
          body: JSON.stringify({ attention_preserve: enabled }),
        });
      } catch (err) {
        toast(`${uiText("关注度设置没保存")}：${uiError(err)}`, "err");
      }
      for (const key of Object.keys(S.attention)) {
        S.attention[key] = null;
        renderPromptProvenance(key);
      }
    });
  }
}

function debounce(fn, wait) {
  let timer = null;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), wait);
  };
}

/* Startup. */

const GENERATION_RESET_IDS = [
  "width", "height", "steps", "cfg", "seed", "batchCount", "directFinish",
  "mossAutoExpand", "faceFix", "handFix", "handMode", "facePrompt", "faceNegative",
  "handPrompt", "handNegative", "generationHires", "generationHiresScale", "generationHiresModel",
  "sampler", "scheduler", "referenceStrength", "hiresResize", "hiresUpscaler", "hiresFace",
  "rpShowMask", "rpSize", "rpOpacity", "rpBlur", "rpDenoise", "rpOnlyMasked", "rpPadding",
  "rpFaceFix", "rpHandFix", "rpHandMode", "rpFacePrompt", "rpFaceNegative",
  "rpHandPrompt", "rpHandNegative", "rpKeepAlpha",
];

function resetGenerationFormControls() {
  for (const id of GENERATION_RESET_IDS) {
    const node = $(id);
    if (!node) continue;
    if (node.type === "checkbox") {
      node.checked = node.defaultChecked;
      node.dispatchEvent(new Event("change", { bubbles: false }));
    } else if (node.tagName === "SELECT") {
      const idx = [...node.options].findIndex(o => o.defaultSelected);
      node.selectedIndex = idx >= 0 ? idx : (node.options.length ? 0 : -1);
      node.dispatchEvent(new Event("change", { bubbles: false }));
    } else {
      node.value = node.defaultValue;
      if (node.type === "range") node.dispatchEvent(new Event("input", { bubbles: false }));
    }
  }
  for (const id of ["referenceFile", "cnFile", "rpFile"]) {
    const input = $(id);
    if (input) input.value = "";
  }
  window.SDI2I?.resetForBackend?.();
  window.SDRepaint?.resetState?.("");
  S.controlnets = [];
  try { localStorage.removeItem(CN_STORE_KEY); } catch { /* Ignore storage errors. */ }
  renderControlNet();
}

async function resetGenerationDefaults() {
  ++historyReuseToken;
  resetPositivePrompts();
  resetGenerationFormControls();
  $("steps").value = S.settings.default_steps ?? 28;
  $("cfg").value = S.settings.default_cfg ?? 5;
  const model = topSelectableModel();
  if ([...$("model").options].some(o => o.value === model)) $("model").value = model;
  if (S.resources) applyDefaults(S.resources);
  if ($("attnPreserve")) $("attnPreserve").checked = S.settings.attention_preserve !== false;
  modelNegativeDrafts.clear();
  for (const id of Object.keys(MODEL_NEGATIVE_FIELDS)) if ($(id)) $(id).value = modelNegativeDefault($("model").value);
  onModelChange(); refreshModelControls(); markActiveSize();
  window.SDStudioSelect?.enhance?.(document);
  await window.SDLocal?.resetDraft?.();
}

function resetPositivePrompts() {
  ++S.loraApplyToken;
  for (const lora of S.loras || []) { lora.selected = false; lora.active = false; lora.stack = []; }
  drawLoras();
  S.autoTriggers ||= {};
  S.sentenceTerms ||= {};
  S.customGroups ||= { prompt: [], i2iPrompt: [], rpPrompt: [] };
  S.comboTags.clear();
  for (const target of ["prompt", "i2iPrompt", "rpPrompt"]) {
    const box = $(target);
    if (box) box.value = "";
    S.autoTriggers[target] = [];
    S.sentenceTerms[target] = new Set();
    S.customGroups[target] = [];
    renderPromptProvenance(target);
  }
}

async function init() {
  let startupUserInteracted = false;
  const markInteracted = () => { startupUserInteracted = true; };
  for (const ev of ["pointerdown", "keydown", "input", "change"]) {
    document.addEventListener(ev, markInteracted, { capture: true, once: true });
  }
  document.addEventListener("sd-generation-reference-updated", markInteracted, { once: true });

  resetPositivePrompts();
  resetGenerationFormControls();
  // Browsers may restore form values after script execution; reset once on pageshow only before user interaction and never overwrite a just-mounted reference image or parameters.
  window.addEventListener("pageshow", event => {
    if (!event.persisted && !startupUserInteracted) {
      resetPositivePrompts();
      resetGenerationFormControls();
      if (S.resources) applyDefaults(S.resources);
      onModelChange();
      refreshModelControls();
      markActiveSize();
    }
  });
  bindEvents();
  renderSizeChips();                 // Draw the default canvas first so the left pane does not stay empty during resource scanning.
  setGalleryCollapsed(true);   // Collapsed by default on each entry, and old expanded records do not override this default.

  // Emit fast-available data first: gallery reads SQLite fastest while status and queue load in the background.
  loadGallery(true).catch((err) => toast(`${uiText("图库读取失败")}：${uiError(err)}`, "err"));
  refreshStatus().catch(() => { /* The status bar fills this in on the next poll. */ });
  refreshJobs().catch(() => { /* Same as above. */ });
  // The page may open mid-download or after a refresh; check download status once before starting polling.
  pollDownloads().catch(() => { /* Ignore on older backend versions. */ });

  try {
    S.settings = await api("/api/settings");
    renderQualityTagOptions();
    $("steps").value = S.settings.default_steps ?? 28;
    $("cfg").value = S.settings.default_cfg ?? 5.5;
    if ($("attnPreserve")) {
      $("attnPreserve").checked = S.settings.attention_preserve !== false;
    }
  } catch { /* Use the page default. */ }

  try {
    await loadResources();
  } catch (err) {
    toast(`${uiText("资源扫描失败")}：${uiError(err)}`, "err");
  }

  // Each restart keeps clean defaults and does not restore old ControlNet slots or draft parameters.
  S.controlnets = [];
  try { localStorage.removeItem(CN_STORE_KEY); } catch { /* Ignore storage exceptions. */ }
  renderControlNet();
  await window.SDLocal?.restoreDraft();
  selectTopSelectableModel({force: true});
  onModelChange();
  refreshModelControls();
  markActiveSize();
  loadControlNet().catch(() => { /* Ignore this missing endpoint on older backend versions. */ });

  // Prefetch lexicon data in the background so sorting knows category order even before opening the lexicon.
  loadLibraryData().then(() => refreshCustomLibrary()).catch(() => {});

  setInterval(refreshStatus, 3000);
  setInterval(refreshJobs, 1500);
}

init();
