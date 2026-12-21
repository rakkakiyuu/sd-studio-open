/* SD 出图台前端。无框架、无构建步骤。 */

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
  historyMode: "txt2img",   // 当前创作页/工具页只接收这一种模式的结果
  historyJobs: new Map(),
  historyResults: new Map(),
  gallery: { items: [], total: 0, offset: 0, limit: 60 },
  detail: null,
  loras: [],
  lorasScanned: false,     // LoRA 列表第一次扫完没有：之前分类按钮先全列着，数字都是 0
  qualityTags: [],         // 用户自建的品質タグ，随 /api/settings 双端同步
  favOnly: false,
  pollProgress: null,
  progressJobId: null,
  seenDone: new Set(),
  visibleFailures: new Set(),
  jobsRevision: 0,
  seenImages: new Set(),
  index: new Map(),        // id -> 图库条目，结果区靠它拿尺寸
  library: null,           // 提示词库（懒加载）
  custom: [],              // 自定义提示词
  customEditId: "",        // 当前正在编辑的自定义词条 id
  libPage: 0,              // 词库页：人物 / 衣着 / 情景 / 杂项
  // 每页各自记住选了哪个分类："" = 全部（跨页）、"__page" = 这一页全部、
  // "__custom" = 自定义、其它 = 具体分类名
  libSel: ["", "", "", ""],
  mods: null,              // 修饰语三组（颜色 / 花纹 / 材质），来自 prompt_modifiers.json
  modIndex: null,          // 英文修饰语 -> {jp, group}
  modPick: [],             // 当前选中的修饰语（按点的先后）
  modBase: "",             // 只由词条旁的「组合」按钮选择，不跟随普通选词
  modTarget: "",           // 本次组合绑定的提示词框
  modsOpen: false,         // 修饰语面板是否展开（每次刷新默认叠起）
  comboTags: new Map(),    // 拼出来的标签（white hoodie）-> {mods, base}，给「已选词条」显示含义用
  // 自定义多 tag 组合的来源记录。提示词本身仍逐项排序；这里只负责已选词条
  // 区的成组展示和成组撤回，不改变最终 prompt 的 tag 顺序。
  customGroups: { prompt: [], i2iPrompt: [], rpPrompt: [] },
  libQuery: "",
  libIndex: null,          // 英文词 -> {jp, cat} 的索引（第一次用到时建）
  libDuplicateStats: null, // 日文重名消歧统计（只影响展示，不改英文提示词）
  attention: { prompt: null, i2iPrompt: null, rpPrompt: null },
  attentionSeq: { prompt: 0, i2iPrompt: 0, rpPrompt: 0 },
  attentionTimer: { prompt: null, i2iPrompt: null, rpPrompt: null },
  picked: new Set(),       // 图库多选
  detailSeq: null,         // 弹窗里左右翻页用的顺序
  group: null,
  onlineItems: [],         // 在线搜索结果
  onlineQuery: "",         // 上次搜的词（勾选框变化时重画用）
  onlineCursor: "",        // Civitai 的翻页游标（滚动到底部时自动续载）
  onlineSource: "civitai.com",
  onlineToken: 0,          // 只接收当前在线模式发出的请求，旧响应不得覆盖本地列表
  onlineFilters: null,
  onlineRequest: null,
  onlineLoadingMore: false,
  onlineAutoFillFrame: 0,
  onlineTargetObserver: null,
  onlinePicked: new Set(), // 在线结果里勾选的版本 id
  downloads: [],           // 在线下载任务
  coverTarget: null,       // 正在设置封面的 LoRA 下标
  delTarget: null,         // 正在删除的 LoRA 组名
  trigTarget: null,        // 正在改触发词的 LoRA 下标
  trigTargetKey: null,     // 弹窗期间资源刷新后仍用稳定组名找回目标 LoRA
  trigExpanded: new Set(),  // 卡片上「展开」了触发词的 LoRA（按组名记，重画不丢）
  loraClass: "",           // LoRA 库的「训练分类」筛选："" = 全部，否则 unet / te / both / none
  loraExpandAll: false,    // 手机上是否把生成页那份 LoRA 列表整个展开（默认只列在用的）
  dlTimer: null,
  bootId: null,            // 后端进程的编号：后台一重启，页面就自己刷新
  restart: null,           // 后端（A1111）重启进度，来自 /api/status 的 restart
  restartRunning: false,   // 上一次轮询时它是不是在重启：用来在结束时提醒一声
  controlnets: [],                // 参考图 / ControlNet 槽位（最多 3 个，可以同时挂景深和姿势）
  cnPickTarget: null,             // 「导入参考图…」是哪个槽位在选图（<input type=file> 只有一个）
  posePickTarget: null,           // 「用保存的姿势…」要落到哪个槽位
  libraryTarget: "prompt",        // 词库往哪个框写词：生成页 prompt / 图生图 i2iPrompt
  // 每个提示词框里由系统自动写入的 LoRA 触发词（按框分别记）。只移除这里
  // 记录过的词，用户手写的同形词/其它词不会被 managedTriggerTags 全量误删。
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

// 后端新版本会直接下发 generation_preset；这里保留同值兜底，兼容旧后端。
const LOCAL_MODEL_RULE_PRESETS = {
  sdxl: {steps: 28, cfg: 5, sampler: "Euler a", scheduler: "Automatic"},
  "anima-turbo": {steps: 10, cfg: 1.5, sampler: "ER SDE", scheduler: "Simple"},
  "anima-2.9b": {steps: 30, cfg: 4.5, sampler: "Euler a", scheduler: "SGM Uniform"},
  "anima-2b": {steps: 30, cfg: 4, sampler: "Euler a", scheduler: "Simple"},
  anima: {steps: 30, cfg: 4, sampler: "Euler a", scheduler: "Simple"},
  moss_image: {steps: 50, cfg: 3, sampler: "Euler", scheduler: "SGM Uniform"},
  sd15: {steps: 28, cfg: 7, sampler: "DPM++ 2M", scheduler: "Automatic"},
  other: {steps: 28, cfg: 5.5, sampler: "Euler a", scheduler: "Automatic"},
};

/* ------------------------------------------------------------------ 工具 */

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  let data = {};
  try { data = await res.json(); } catch { /* 空响应 */ }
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

// 首屏与追加页共用去重逻辑；保留原卡片对象和用户挑选的版本。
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
    if (!response.ok || !Array.isArray(response.items)) throw new Error(response.error);
    return response;
  } catch (error) {
    if (error.name === "AbortError") throw error;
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

// 底模代次。优先用后端嗅探出来的（读 safetensors 头里的张量维度，比文件名可靠）；
// 后端还没扫到时退回文件名猜测 —— 老猜法只认名字里带 1.5 的，Counterfeit-V3 这种
// SD1.5 底模会被猜成 SDXL，所以只能当兜底。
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

// 徽标上写什么：作者声明的名字（"Illustrious"）比我们归的代次更具体
function familyText(family, declared) {
  return declared || FAMILY_NAMES[family] || "未标注";
}

// 类型标签只表示后端已经识别出 LoRA 的底模家族，始终用绿色。
// 与当前底模不同代的警告仍由 updateLoraBar() 的文字提示承担，
// 避免用户把“类型标签”误读成“当前底模匹配状态”。
function familyMark(family) {
  return family ? "ok" : "";
}

function activeLoras() {
  // 带上当前衣装 id：服务端存进图库，「复用参数」时能还原同一套，不会又混回全部衣装。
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

// 任务参数是“按下生成那一刻”的不可变快照。嵌套对象必须复制，不能把 S.loras /
// S.controlnets 里的对象引用直接交给 fetch 之后还可能被界面事件改到的逻辑。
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
  } catch { /* 老浏览器 / 非安全上下文走兜底 */ }
  return `req-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

// 提示词框里的历史 <lora:...> 不再作为真实来源；当前 LoRA 由服务端按本次
// loras 数组追加一次。这样关闭 LoRA 后旧标签不会残留，A-B-A 也不会叠两份。
function cleanPromptForRequest(prompt, loras = []) {
  // 只摘掉本次结构化列表里同名的 LoRA 标签（它们会由服务端重新追加）；
  // 用户手工写的其它 <lora:...> 原样保留，不能悄悄删掉。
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

/* ------------------------------------------------------------------ 状态 */

// 「启动后端 / 关闭后端 / 重启后端」几个入口（电脑顶栏一个、目录弹窗一个，
// 手机用的是同一份页面）的按钮状态。重启期间统一显示进度、一律禁掉。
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
    // 后台换了进程（改代码后重启、或者「退出」之后又开起来），这个页面上跑的
    // 还是旧版本的前端 + 旧连接，自己刷新一下最省事。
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
      // 后端刚起来 / 刚停：ControlNet 那一段的可用性跟着变（它是问后端才知道的），
      // 重新查一次，别让「先开客户端、后开后端」的人看不到参考图功能
      loadControlNet(true).catch(() => {});
      loadResources(true).catch(() => {});
    }
    S.webuiAlive = alive;
    // 后端重启要一两分钟（停旧进程 + 冷启动）。这段时间状态行和按钮都得跟着走，
    // 否则点了「重启后端」看起来像没反应。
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
      // 重启走完了（成功失败都算），提醒一声，不然只有状态行悄悄变回去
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
      // 跑图安全阀（guard.py）：供电/内存/显存/温度不合适时先说清楚，
      // 免得用户看着任务失败却不知道原因。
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

    // 后台线程每 6 小时查一次更新（填了更新地址才查）。发现了就提醒一次，
    // 更新提示不打断当前操作。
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

/* ------------------------------------------------------------------ 资源 */

// 默认值要对着本机实际有的东西核一遍再填。
// 换台电脑时 default_model / 放大算法 / ADetailer 的模型名都可能是上一台机器的资产，
// 服务端已经把它们换成本机可用的了（res.defaults），这里负责填进去、并说清换了什么。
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

  // ADetailer 的安装说明沿用服务端资源信息。
  const available = d.adetailer_available !== false;
  const hint = $("adetailerHint");
  if (hint) {
    hint.textContent = d.adetailer_note
      || (available ? "人物在画面里偏小时勾上，只重绘检测到的区域，代价很小"
                    : "本机没有 ADetailer 扩展，这一块用不了");
    hint.className = available ? "hint" : "hint err";
  }

  // 「换了什么」只提醒一次，别每次刷新都弹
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

/* ------------------------------------------------------------------ 参考图（ControlNet） */

/* ================= 参考图 / ControlNet（一组槽位） =================

   2026-10-06 起这里不是「一张参考图」，而是一组槽位（最多 3 个，扩展的 unit 上限）。
   出图时整组塞进同一个 ControlNet alwayson 块 —— 这就是「景深和姿势能同时控制」。
   槽位数据全在 S.controlnets 里，DOM 每次按它重建，省得索引和界面上的控件对不上。

   手机端（安卓壳）没有姿势画布，但**控制模块照样要有**：可以导入参考图，
   也能从姿势库里挑一个存好的骨架当参考图。入口是底部 tab「控制」。 */

const CN_MAX_SLOTS = 3;

// 每种控制类型优先挑「对得上」的专用模型：姿势找 openpose、线稿找 misto/lineart……
// 名字都不匹配（比如只装了一个 union 模型）就保持第一个。
// 装多套模型之后，这一段才不会出现「控制类型写的是姿势，实际却用线稿模型」这种错配。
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

/* 槽位存一份在浏览器本地：手机上页面被 WebView 重新加载是常事，
   挑好的参考图不该每次都从头来。存的是 data\uploads 里的文件名，不是图片本身。 */
const CN_STORE_KEY = "controlnets";

function saveControlNets() {
  try {
    localStorage.setItem(CN_STORE_KEY, JSON.stringify(S.controlnets));
  } catch (err) { /* 存不下（隐私模式 / 配额满）不影响用 */ }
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

// 「加一个控制」默认挑还没用上的控制类型：景深 → 姿势 → 随便一个。
// 想同时挂景深和姿势，连点两下就到位了。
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

// 本机装没装 ControlNet、有哪些控制类型（服务端缓存 60 秒）。
//
// 注意：ControlNet 的信息是**问 A1111 的扩展接口**要的，后端没起来就查不到。
// 以前这种情况会把整段藏起来，而且只在启动时问一次 —— 结果「先开客户端、后开后端」
// 的人看到的就是「ControlNet 莫名其妙没了」（2026-09-28 用户报的）。
// 现在：整段一直显示，不可用时把控件禁掉 + 写清楚原因；后端一起来就自动重查。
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
  // 记一下是哪个槽位要选图：<input type=file> 全页只有一个，选完要送回这里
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
  // 换控制类型 = 换一个「对得上」的模型（装多套专用模型之后全靠这一下）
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

// 出图时交给服务端的参数：一次给整组槽位（服务端把它们塞进同一个 ControlNet 块）。
// 没挂图 / 没勾的槽位不发。一个都没有就返回空数组，服务端当「不用 ControlNet」。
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
      // 姿势编辑器送来的图本来就是骨架，再让预处理器去「检测骨架」会检不出来；
      // 显式传 none，让扩展直接把这张图当结构图用。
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
  slot.preprocessed = true;      // 骨架图：让服务端把预处理器设成 none
  slot.name = name || "";
  if (controlNetTypes().some((t) => t.key === "openpose" && t.available !== false)) {
    slot.type = "openpose";
    slot.model = controlNetModelFor("openpose");
  }
  renderControlNet();
  return at;
}

// 姿势编辑器「发送到出图台」的落点：已经有骨架槽位就覆盖它，否则找空槽，
// 再不行就新开一个（还没到上限的话）。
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

// 手机相册给的图不一定带 MIME（有的文件名也很怪），按扩展名兜一下。
// 服务端还会用 PIL 再验一次，这里猜错也不会把非图片放进去。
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
  // HEIC 是 iPhone / 部分安卓「高效存储」的默认格式，这台机器的 Pillow 解不开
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
  // 浏览器没认出类型时会写成 application/octet-stream，而服务端只收 data:image/*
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
  slot.preprocessed = false;      // 普通参考图：预处理器照常跑
  slot.name = "";
  reconcileControlNetSlot(slot);
  refresh();
  toast(uiText("参考图已就绪（{size}）", {size: res.width + "×" + res.height}), "ok");
}

/* ---- 「用保存的姿势」：挑一个存好的骨架当参考图 --------------------------
   安卓壳里没有姿势画布，但控制模块要有这一块。骨架的画法还在 pose.js
   （SDPose.renderPosePng / drawPoseThumb），这里只负责列出来、挑一个、上传。 */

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

// 给 pose.js 用的口子（姿势编辑器「发送到出图台」）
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
  // 资源是异步扫的：如果 LoRA 库已经开着，得按新列表重画一次，
  // 否则会停在「还没扫完时」那次空渲染上（实测踩过）
  if (!$("loraModal").hidden && !S.loraMode) renderLoraGrid();
  renderSizeChips();
  onModelChange();
  window.SDModelPicker?.render?.();
  document.dispatchEvent(new CustomEvent("sd-model-selection-updated"));
}

function acceptResources(resources) {
  if (!resources) return false;
  // 删除/下载后的新列表不能被先发后到的旧扫描响应覆盖。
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
  // 用 base（去掉 epoch 后缀的基础名）保留状态：换版本时勾选、权重、选中的外观组都不丢
  const prev = new Map((S.loras || []).map((l) => [l.base || l.name, l]));
  const weights = savedLoraWeights();
  const splitWeights = savedLoraSplitWeights();
  S.loras = (loras || []).map((l) => {
    const base = l.base || l.name;
    const old = prev.get(base);
    const variants = l.variants || [];
    const keep = old && variants.some((v) => v.name === old.name) ? old.name : l.name;
    const variant = variants.find((v) => v.name === keep) || {};
    // 界面和触发词同步优先使用 blocks；重建列表时必须按同一套逻辑校验分块 ID。
    // 若这里只读旧 outfits，block-N 会被误判为已失效并重置成 __base__。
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
  // 正在实装的排到最前面（其它保持原顺序）——生成时最常看的就是这几个。
  // 只改显示顺序：data-i 仍然是 S.loras 里的真实下标，绑事件不会错位。
  const order = S.loras.map((l, i) => ({ l, i }))
    .sort((a, b) => (b.l.active ? 1 : 0) - (a.l.active ? 1 : 0));
  // 手机上默认只列「勾了 / 在用」的：LoRA 一多，整屏都是名字，下面的参数全被顶走。
  // 挑 LoRA 走「选择 LoRA…」那个全屏弹窗，想看整份列表再点「展开全部」。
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

/* ---------------------------------------------------------------- 触发词 */

// 服务端会把角色 LoRA 的触发词拆成：
//   base_triggers = ["Izumi Hiyori"]（每套都要带的角色基础词）
//   outfits       = [{id, token, label, tags, prompt}, ...]（互斥衣装，id 组内唯一）
// 旧后端没有这两个字段时退回 groups，行为保持兼容。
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
  // 新后端按作者原文生成 blocks，编号固定从 1 开始。这里不再推断衣装语义。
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
  // 旧后端兼容：继续读取原 outfits；没有时由 selectedTriggerTags 走旧兜底。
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

// 手工分组文本格式：[组名] 单独一行，下面接着写这组的提示词（可多行，逗号分隔）。
// 只做格式解析；空名 / 空组 / 重名交给后端再校验一次，失败就不覆盖旧数据。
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


// 当前选中的那套衣装。新选择默认第0套；旧图已记录的衣装 ID 保持；同时把 id 写回 S 里，
// 这样 activeLoras() 存进图库和「复用参数」都能拿到同一个值。
function selectedOutfit(l) {
  const outfits = loraOutfits(l);
  let hit = outfits.find((o) => o.id === l.group);
  if (!hit) {
    hit = outfits[0];
    if (hit) l.group = hit.id;
  }
  return hit;
}

// 写进提示词的触发词 = 角色基础词 + **当前这一套**衣装。
// 绝不再把 l.triggers 整份塞进去：那正是 hiyori / kano 多套衣装串味的根因。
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
  // 原始触发词（不分组）和旧的 ungrouped 都整份写入，绝不硬拆成组。
  if (l?.group_status === "ungrouped" || l?.group_status === "raw") {
    return [...new Set((l.triggers || []).map(cleanTriggerTag).filter(Boolean))];
  }
  const base = loraBaseTags(l);
  const outfits = loraOutfits(l);
  // 旧后端（还没有 base_triggers / outfits）：维持 1.1.6 的整份写入，
  // 至少不会只写第一组导致角色词丢失；重启到 1.1.7 后自动走新分流。
  if (!Array.isArray(l?.outfits) && !l?.base_triggers) {
    return (l.triggers || []).map(cleanTriggerTag).filter(Boolean);
  }
  const outfit = selectedOutfit(l);
  const tags = [...base, ...((outfit && outfit.tags) || [])];
  return [...new Set(tags.map(cleanTriggerTag).filter(Boolean))];
}

// 分组来源 / 置信状态：不把标签识别说成作者命名，也不把待确认的原始行藏起来。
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

// 卡片 / 列表上的摘要：不再把几十个衣装词全部铺开，改成「基础词 + N 套衣装」。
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

// 全部 LoRA 的所有标签：同步时先把这些从提示词里摘掉，再写当前选中的那套。
// 必须按逗号拆开算 —— 一条触发词本身可能是「fubuki_base, white blouse, ...」这样的整句，
// 拿整句去跟拆好的单个标签比对永远匹配不上，旧的摘不掉、只会一遍遍往下堆。
function managedTriggerTags() {
  const managed = new Set();
  S.loras.forEach((l) => {
    // 基础词 + 当前 outfits 必须算受管，否则服务器只给 outfits、groups 为空时
    // 切衣装会摘不掉旧词；groups / triggers 继续兜底旧后端。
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


// 自定义预设权重：每个 LoRA 记住你上次调的值，下次（含重开页面、换版本）直接用它。
// 没记过就还是 0.8。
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
  } catch { /* 存不上不影响本次使用 */ }
}

// LoRA 库的「训练分类」筛选也记在 localStorage 里：下次点开还是上次那一类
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
  try { localStorage.setItem("loraSplitWeights", JSON.stringify(map)); } catch { /* 本次仍生效 */ }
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
  } catch { /* 存不上不影响本次使用 */ }
}

// 按「已经实装」的 LoRA 重算提示词里的触发词：每个 LoRA 只写它当前选中的那一组。
// 勾选阶段不调用它。
// 把当前实装 LoRA 的触发词同步进提示词框。target 省略 = 生成页那个框；
// "i2iPrompt" = 图生图的框（2026-10-01：图生图里选 LoRA 也该带触发词）。
function splitPromptParts(text) {
  return splitNegativeTerms(text);
}

function promptTermKey(text) {
  return promptTermBase(text).toLowerCase();
}

// 只剥完整的强调外壳；转义括号与 tag 内部括号仍是原词的一部分。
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
  // [a:b:0.5] / [a|b] 是调度/交替语法，不当成可拆的强调组。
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

// 字面圆括号的转义变化只影响触发词匹配，保留提示词中的原始写法。
function promptTriggerKey(text) {
  return promptTermKey(text).replace(/\\([()])/g, "$1");
}

function promptTriggerLeaves(text) {
  return splitPromptParts(text).flatMap((term) => {
    const group = promptTermGroup(term);
    return group ? promptTriggerLeaves(group.body) : [term];
  });
}

// 按归属次数撤回叶子 tag，重建仍有内容的原强调组，保留组权重。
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

// 把历史图里已经存在的系统触发词登记成 auto，切衣装时只移除这些；
// 用户后来自己写进去的词不在登记表里，不会被顺手删掉。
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
    // 旧记录可能已换衣装ID却仍带上一套词。只采纳完整匹配的一套，
    // 或含专用触发token的一套；不按零散衣服词猜测用户手写内容。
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
  if (!box) return;                    // 老页面 + 新脚本时不硬报错

  // 只摘掉上一次确实由本函数写入的词（按次数移除），用户手写词保留原位。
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
    // 用户框里本来就有同形词：当成用户内容保留，不重复写，也不登记为 auto。
    const missing = removePromptTriggerParts(term, new Map([...existing].map((key) => [key, 1])));
    inserted.push(...missing);
    missing.flatMap(promptTriggerLeaves).forEach((part) => existing.add(promptTriggerKey(part)));
  });
  box.value = [...rest, ...inserted].join(", ");
  // 触发词源数据可能把一个括号组拆成多个逗号片段。必须按“最终写进提示词的
  // 连续文本”重新解析来源，否则下次会拿半截键去删整段，造成每点一次叠一份。
  S.autoTriggers[key] = promptTriggerLeaves(inserted.join(", "));
  // 触发词先追加到末尾，再交给统一排序：触发词 → 自定义 → 词库词；
  // 手写的词（比如质量前缀）留在原位不动。规则见 sortPromptTerms()。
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
  // 代次不同的 LoRA 在按生成之前就该提醒：A1111 不会报错，只会少套一半权重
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
  // 手机上的「展开全部 / 收起」：没 LoRA 可展开就别占那一行
  const toggle = $("btnLoraToggle");
  if (toggle) {
    toggle.hidden = !document.documentElement.classList.contains("mobile") || !S.loras.length;
    toggle.textContent = S.loraExpandAll ? "收起列表" : `展开全部（${S.loras.length} 个）`;
  }
  // 图生图面板里那行「会带上哪些 LoRA」跟着一起刷新（两边共用同一份 S.loras）
  // 局部重绘面板同理（2026-10-03 加的）
  if (window.SDRepaint && SDRepaint.refreshLoras) SDRepaint.refreshLoras();
  // 图生图那个提示词框也要同步触发词：LoRA 状态一变，两个框都更新
  syncPromptTriggers("i2iPrompt");
  syncPromptTriggers("rpPrompt");
}

/* ---------------------------------------------------------------- LoRA 库（卡片预览） */

/* 训练分类：后端读 safetensors 的键名判出来 —— lora_unet_* 是主生成模型
   （SDXL 的 UNet、Anima 的 DiT），lora_te1_* / lora_te_* 是文本编码器
   （提示词理解那半），两半都有就是“主模型+TE”。
   认不出来的（LyCORIS / 老格式）归「未识别」；老后端没有 train_target 字段时也走这一档，
   免得整个库看着像「全都没有分类」。 */
const LORA_TRAIN_LABELS = {
  unet: "UNet", dit: "DiT", both: "UNet+TE", dit_both: "DiT+TE", none: "未识别"
};
// 搜索框里输 unet / te 也要能搜到（分类名本身就是英文缩写，中文标签不参与匹配）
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

// 一张卡片命不命中当前的「搜索词 + 分类」。收藏是跨训练层的独立分类；
// 搜索同时认名字、触发词和训练分类缩写
//（输 unet / te 能把那一类挑出来），query 传进来时已经是小写。
// 下载标题、实际文件名和同组快照都可搜索，保留原有触发词精确子串匹配。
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

// 分类按钮上的数字 + 高亮：列表一变就重画一次（LoRA 是异步扫出来的）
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
  // 主页已经滑出。先在禁用弹窗过渡的页面模式下提交隐藏状态，
  // 再移除模式类，否则 WebView 会从屏幕原位再播放一次弹窗退出。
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
  S.onlineQuery = "";
  S.onlineCursor = "";
  S.onlineLoadingMore = false;
  S.onlinePicked.clear();
  cancelAnimationFrame(S.onlineAutoFillFrame);
  $("onlineQuery").value = "";
  $("btnOnlineGo").disabled = false;
  $("btnOnlineGo").textContent = "搜索";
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
  // 每次打开都回到本地模式：上次如果停在在线搜索，搜索条还开着，
  // 在线搜索现在只从外部 LoRA 页面进入；生成页里的选择器只负责本地实装。
  $("loraOnlineBar").hidden = true;
  setLoraMode(false);
  S.loraClass = savedLoraClass();
  renderLoraGrid(true);
  requestAnimationFrame(resetLoraScroll);
  $("loraSearch").focus();
}

// 本地模式和在线模式的操作按钮互换：在线时「确认使用」没有意义（那是实装本地 LoRA 的）
function setLoraMode(online) {
  closeLoraInfo();
  if (!online && S.loraMode) resetOnlineSearch();
  if (!online) window.SDOnlineCovers?.clear($("loraGrid"));
  window.SDLoraCache?.setOnlineMode(online);
  const changed = S.loraMode !== !!online;
  S.loraMode = !!online;
  $("btnLoraApply").hidden = online;
  $("btnDownloadPicked").hidden = !online;
  $("btnOnlineToggle").textContent = online ? "返回本地" : "在线搜索";
  $("loraModal").classList.toggle("online-mode", online);
  $("loraSearch").hidden = online;
  if ($("loraFilterDetails")) $("loraFilterDetails").hidden = online;
  $("loraFilters").hidden = online;          // 分类筛的是本地库，在线结果没有这个字段
  $("loraGrid").dataset.mode = online ? "online" : "local";
  if (changed) resetLoraScroll();
  $("loraGridCount").textContent = "";
  $("loraFootHint").textContent = online
    ? "点卡片 = 勾选；点「下载选中」批量下载，或点单张卡上的「下载」。"
    : document.documentElement.classList.contains("mobile")
      ? "选择 LoRA 后自动装载，可在详情调整权重和衣装。"
      : "点卡片勾选，选好后点「确认使用」。可在详情调整权重和衣装。";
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
  // 字母垫底 + 图片盖在上面：图没加载出来（或加载失败自动移除）时还能看出是哪个
  const letter = escapeHtml((l.base || l.name || "?").slice(0, 1).toUpperCase());
  const coverUrl = loraThumbnailUrl(l);
  const thumb = `${letter}${coverUrl
    ? `<img src="${coverUrl}" loading="lazy" alt="" onerror="this.remove()">` : ""}`;
  const fam = l.family || l.declared_family || "";
  const badge = fam
    ? ` <span class="badge-fam ${familyMark(fam)}">${
      escapeHtml(familyText(fam, l.base_model))}</span>`
    : "";
  // 训练分类徽标：认不出来的不写，免得整页都是「未识别」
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
  // 摘要只显示基础固定输入和作者分块数量。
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
  // 资源扫描或下载完成也会触发重画；在线模式的网格只能由在线搜索负责。
  if (S.loraMode) return;
  const scroll = resetScroll ? 0 : $("loraGrid").scrollTop;
  // 分类按钮上的数字和高亮跟着列表走：删完 LoRA、改完触发词重画时也不会停在旧数字上
  renderLoraFilters();
  const q = $("loraSearch").value.trim().toLowerCase();
  const cls = S.loraClass || "";
  const pairs = S.loras
    .map((l, i) => ({ l, i }))
    .filter(({ l }) => loraMatchesFilter(l, q, cls));
  // 保留用户筛选，命中项被隐藏时展开分类，方便切回全部。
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
  else $("loraGrid").scrollTop = scroll;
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
      // 点下拉、按钮不算勾选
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
      renderLoraGrid();          // 只重画卡片网格，展开状态在 S 里
    });
  });
  // 「展开全部」只在真被折掉时才留：文字本来没超过 4 行的卡，点了也看不出变化
  root.querySelectorAll(".lora-card:not(.expanded) [data-trigtoggle]").forEach((btn) => {
    const trig = btn.closest(".lora-card")?.querySelector(".lc-trig");
    if (trig && trig.scrollHeight <= trig.clientHeight + 1) btn.remove();
  });
}

/* ---------------------------------------------------------------- 触发词编辑 */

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
        // 仅替换自动添加的提示词，保留同名手写词。
        syncAllPromptTriggers();
        renderLoraGrid();
      }
    } catch (error) {
      console.warn("触发词已保存，但刷新 LoRA 资源失败：", error);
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

/* ---------------------------------------------------------------- 删除已装的 LoRA */

// 分两步：先让服务端列出「到底会删哪些文件」（含各 epoch 快照 + A1111 目录里的那份），
// 用户勾确认后才真删 —— 这是个不可逆操作，值得多一步。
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
    // 网络抖动或超时时，服务端可能已经完成删除；主动强刷一次资源核对状态，避免前端残留已删条目。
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
    } catch { /* 继续提示原始错误 */ }
    toast(uiError(err), "err");
  } finally {
    btn.disabled = !$("delLoraConfirm")?.checked;
    btn.textContent = "删除";
  }
}

/* ---------------------------------------------------------------- LoRA 封面（自己挑图） */

// 封面是「一次性指定」的：挑一张图 → 服务端缩成 512 存副本。
// 不指定就一直空着，出多少新图都不会自动换封面。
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
    // 用过这个 LoRA 的图排前面 —— 大概率你就想从这些里挑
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
    lora.cover_ver = res.mtime || Date.now();   // 换了图就换地址，否则浏览器还是显示旧封面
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
    // .preview.png 是磁盘上别人的文件，清不掉也不该清，所以清完可能还剩它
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

// 切衣装：同一个 LoRA 只保留一套。先让 syncPromptTriggers 把所有受管旧词摘掉，
// 再写入「角色基础词 + 新衣装」，所以上一套的 school uniform / bikini 不会残留。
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

// 换 epoch 版本。抽出来是因为左侧列表和卡片网格都要用同一套逻辑。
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

/* ---------------------------------------------------------------- 在线搜索（Civitai） */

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
    S.onlinePicked.clear();
    updateOnlineHint();
    $("loraGrid").replaceChildren();
    searchOnline();
  } else {
    S.onlineItems = [];
    S.onlineCursor = "";
    S.onlinePicked.clear();
    renderLoraGrid(true);
  }
}

// 搜索条上的说明：把来源、当前底模和它的代次写清楚，用户才知道卡片上的徽标是在跟谁比
function updateOnlineHint() {
  const fields = [$("onlineSource")?.value || "civitai.com"];
  if ($("onlineBase")?.value) fields.push($("onlineBase").value);
  if ($("onlineHint")) $("onlineHint").textContent = fields.join(" · ");
}

function onlineFilters() {
  return {query: $("onlineQuery").value.trim(), type: $("onlineType").value,
    hide_paid: !!$("onlineHidePaid")?.checked, base: $("onlineBase").value, source: $("onlineSource")?.value || "civitai.com"};
}

function onlineAtLoadThreshold() {
  const grid = $("loraGrid");
  return !!grid && grid.scrollHeight - grid.scrollTop - grid.clientHeight <= 180;
}

function catalogRetry(node, retry) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "ghost small";
  button.textContent = uiText("重试");
  button.style.gridColumn = "1 / -1";
  button.dataset.catalogRetry = "";
  button.onclick = () => { button.remove(); retry(); };
  node.querySelector("[data-catalog-retry]")?.remove();
  node.append(button);
}

function scheduleOnlineAutoFill() {
  cancelAnimationFrame(S.onlineAutoFillFrame);
  S.onlineAutoFillFrame = requestAnimationFrame(() => {
    const grid = $("loraGrid");
    if (!S.loraMode || S.onlineRetry || !S.onlineCursor || S.onlineLoadingMore || !grid
        || $("loraModal").hidden || grid.offsetParent === null) return;
    // 结果不足一屏时继续补；用户滑到接近底部时也自动接下一页。
    if (grid.scrollHeight <= grid.clientHeight + 180 || onlineAtLoadThreshold()) {
      loadMoreOnline();
    }
  });
}

async function searchOnline() {
  if (!onlineCatalogAvailable()) {
    $("loraGridCount").textContent = "在线目录未连接";
    return;
  }
  const filters = onlineFilters();
  S.onlineRequest?.abort();
  const controller = new AbortController();
  S.onlineRequest = controller;
  const token = ++S.onlineToken;
  S.onlineFilters = filters;
  S.onlineRetry = false;
  S.onlineSeen = new Set();
  onlineTargetQueue.length = 0;
  S.onlineLoadingMore = false;
  S.onlineCursor = "";
  S.onlineItems = [];
  const grid = $("loraGrid");
  window.SDOnlineCovers?.clear(grid);
  S.onlineTargetObserver?.disconnect();
  grid.replaceChildren();
  grid.scrollTop = 0;
  const btn = $("btnOnlineGo");
  btn.disabled = true; btn.textContent = "搜索中…";
  $("loraGridCount").textContent = filters.query ? "搜索中…" : "正在加载推荐…";
  try {
    const res = await fetchOnlineCatalog(filters, controller.signal);
    if (token !== S.onlineToken || !S.loraMode) return;
    renderOnlineResults(mergeCatalogItems([], res.items), filters.query, res.next_cursor, filters.source);
  } catch (err) {
    if (token === S.onlineToken && S.loraMode && err.name !== "AbortError") {
      $("loraGrid").innerHTML = `<p class="hint online-empty">${escapeHtml(uiText(err.message))}</p>`;
      $("loraGridCount").textContent = "搜索未完成";
    }
  } finally {
    if (token === S.onlineToken) {
      btn.disabled = false; btn.textContent = "搜索";
      S.onlineRequest = null;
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
    renderOnlineResults(mergeCatalogItems(S.onlineItems || [], res.items), filters.query,
      nextCatalogCursor(S.onlineSeen, cursor, res.next_cursor), filters.source, {reset:false});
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
  if (info?.inspected) return uiText("训练组件 · 未能识别");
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
  // 正在下载模型/LoRA 时暂停后台头探测，避免抢占 Civitai 下载限流配额。
  if ((S.downloads || []).some((d) => ["running", "starting", "cancelling", "downloading", "queued"].includes(d.status))) return;
  while (onlineTargetRunning < 1 && onlineTargetQueue.length) {
    const {key, item} = onlineTargetQueue.shift();
    if (onlineTargetCache.has(key) || onlineTargetPending.has(key)) continue;
    onlineTargetRunning += 1;
    const params = new URLSearchParams({
      version: item.version_id,
      source: item.source_host || S.onlineSource || "civitai.com",
    });
    const request = api(`/api/online/file-info?${params}`)
      .then((info) => info && typeof info === "object" ? info
        : {ok: false, target: "", inspected: false, file_size: 0})
      .catch(() => ({ok: false, target: "", inspected: false, file_size: 0}))
      .then((info) => {
        if (info.ok === false) {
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

function mountOnlineTargetChecks(grid, options = {}) {
  const append = options.append === true;
  if (!append) {
    S.onlineTargetObserver?.disconnect();
    S.onlineTargetObserver = null;
  }
  const cards = options.cards || [...grid.querySelectorAll(".online-card")];
  for (const card of cards) {
    const label = card.querySelector("[data-online-target-key]");
    if (!label) continue;
    const item = S.onlineItems[Number(card.dataset.i)];
    if (!item) continue;
    const known = cachedOnlineTarget(item);
    if (known) {
      label.textContent = onlineTargetLabel(known, item);
      continue;
    }
    label.textContent = uiText("训练组件 · 检查中");
  }
  // 首屏前两张通常立即可见；直接排队，避免部分 WebView 对嵌套滚动区
  // 的 IntersectionObserver 延迟到用户碰触后才触发。
  cards.slice(0, append ? 2 : 4).forEach((card) => {
    const item = S.onlineItems[Number(card.dataset.i)];
    if (item && card.querySelector("[data-online-target-key]")) ensureOnlineTarget(item);
  });
  if (!("IntersectionObserver" in window)) {
    cards.forEach((card) => {
      const item = S.onlineItems[Number(card.dataset.i)];
      if (item && card.querySelector("[data-online-target-key]")) ensureOnlineTarget(item);
    });
    return;
  }
  S.onlineTargetObserver ||= new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      S.onlineTargetObserver?.unobserve(entry.target);
      const item = S.onlineItems[Number(entry.target.dataset.i)];
      if (item) ensureOnlineTarget(item);
    }
  }, {root: grid, rootMargin: "180px 0px"});
  cards.forEach((card) => {
    if (card.querySelector("[data-online-target-key]") && !cachedOnlineTarget(
      S.onlineItems[Number(card.dataset.i)])) S.onlineTargetObserver.observe(card);
  });
}

function renderOnlineResults(items, query, nextCursor, source, options = {}) {
  const grid = $("loraGrid"), reset = options.reset !== false;
  const scroll = grid.scrollTop;
  S.onlineItems = items.map((item) => onlineVersion(item));
  S.onlineQuery = query || "";
  S.onlineCursor = String(nextCursor ?? "");
  S.onlineSource = source || S.onlineSource || $("onlineSource")?.value || "civitai.com";
  grid.dataset.mode = "online";
  if (reset) S.onlinePicked.clear();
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
    const target = targetKey ? `<span class="oc-target" data-online-target-key="${escapeHtml(targetKey)}">${escapeHtml(onlineTargetLabel(cachedOnlineTarget(m) || {ok:true, target:"", inspected:false}, m))}</span>` : "";
    return `<div class="lora-card online-card ${S.onlinePicked.has(i) ? "picked" : ""}" data-i="${i}" data-vid="${escapeHtml(String(m.version_id || ""))}">
      <div class="thumb"><span class="cover-fallback">${escapeHtml((m.name || "?").slice(0,1))}</span>${cover}<span class="pick" aria-hidden="true"></span></div>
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
  grid.scrollTop = reset ? 0 : scroll;
  if (window.SDOnlineCovers) {
    window.SDOnlineCovers.mount(grid, {append: !reset, elements: cardNodes});
  } else {
    cardNodes.forEach((card) => card.querySelectorAll("[data-online-cover]").forEach((img) => {
      img.hidden = false;
      img.src = img.dataset.onlineCover;
    }));
  }
  // 轻微延后头探测，让首屏封面优先抢占浏览器 HTTP/1.1 并发连接槽位。
  clearTimeout(S.onlineTargetTimer);
  S.onlineTargetTimer = setTimeout(() => {
    if (grid.dataset.mode === "online") mountOnlineTargetChecks(grid, {append: !reset, cards: cardNodes});
  }, reset ? 350 : 120);
  const eachNew = (selector, callback) => cardNodes.forEach((card) => {
    if (card.matches(selector)) callback(card);
    card.querySelectorAll(selector).forEach(callback);
  });
  eachNew("[data-dl]", (btn) => btn.addEventListener("click", () => startDownload(Number(btn.dataset.dl), btn)));
  eachNew("[data-online-version]", (select) => select.addEventListener("change", () => {
    const i = Number(select.dataset.onlineVersion);
    S.onlineItems[i] = onlineVersion(S.onlineItems[i], select.value);
    renderOnlineResults(S.onlineItems, S.onlineQuery, S.onlineCursor, S.onlineSource,
      {reset:false, replaceIndex:i});
  }));
  cardNodes.forEach((card) => card.addEventListener("click", (e) => {
    if (e.target.closest("button, a, select, details")) return;
    const i = Number(card.dataset.i);
    if (S.onlinePicked.has(i)) S.onlinePicked.delete(i); else S.onlinePicked.add(i);
    card.classList.toggle("picked",S.onlinePicked.has(i)); updateOnlinePicked();
  }));
  eachNew("[data-copy]", (btn) => btn.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(btn.dataset.copy); toast("触发词已复制","ok"); }
    catch { toast("复制失败","err"); }
  }));
  updateOnlineHint(); pollDownloads(); updateOnlinePicked();
  scheduleOnlineAutoFill();
}

function updateOnlinePicked() {
  const n = S.onlinePicked.size;
  const btn = $("btnDownloadPicked");
  if (!btn) return;
  btn.disabled = n === 0;
  btn.hidden = !S.loraMode || n === 0;
  btn.textContent = n ? `下载选中 ${n} 个` : "下载选中";
}

async function downloadPicked() {
  const picked = [...S.onlinePicked].map((i) => (S.onlineItems || [])[i]).filter(Boolean);
  if (!picked.length) return toast("先点卡片勾选", "err");
  if (picked.length > 5 && !await uiConfirm(
    "下载 {n} 个文件？可能占用数百 MB。", "确认操作", {n: picked.length},
  )) return;
  let ok = 0;
  for (const item of picked) {
    try {
      const res = await api("/api/online/download", {
        method: "POST",
        body: JSON.stringify({
          version_id: item.version_id,
          kind: item.type, name: item.name, base: item.base,
          trained_words: item.trained_words, page: item.page, query: S.onlineQuery,
          // 2026-10-17：预览列表不截断 trained_words，但真正的持久化源是
          // 服务端按 version_id 再取的完整版本元数据；这里把 description 也带上作兜底。
          description: item.version_description || "",
          model_description: item.model_description || "",
          model_id: item.model_id, version_name: item.version_name,
          source_host: item.source_host || S.onlineSource,
          thumb: item.thumb, preview_urls: item.preview_urls,
        }),
      });
      if (res.ok) ok += 1;
      else toast(uiText("失败") + " · " + item.name + " · " + uiError(res), "err");
    } catch (err) {
      toast(uiText("失败") + " · " + item.name + " · " + uiError(err), "err");
    }
    await new Promise((r) => setTimeout(r, 400));
  }
  // 别再说"已加入队列"了 —— 明明一个都没成的时候也这么说，看着像成功了
  if (ok) toast(`已开始下载 ${ok} 个`, "ok");
  S.onlinePicked.clear();
  $("loraGrid").querySelectorAll(".online-card.picked").forEach((c) => c.classList.remove("picked"));
  updateOnlinePicked();
  startDownloadPolling();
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

// 常驻在左侧面板的下载进度：关掉弹窗也看得见在不在下、下到哪了
// 装完之后不留着：给 6 秒确认时间，然后自己从面板上消失（也可以点 ✕ 立刻去掉）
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
    // 跑着的给「取消」，失败/取消的给「重试」——
    // 以前只有在线结果卡片上能重试，弹窗一关就没入口了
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
    startDownloadPolling();          // 取消后还要轮询到 worker 真正停下来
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
    // 还在跑的、加上刚装完（还在 6 秒展示窗口里）的，都要继续轮询 ——
    // 不然装完那条会一直挂在面板上没人把它撤下去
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
    // 每个 LoRA 下载完就入库，批量下载时不必等其他文件。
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
      } catch { /* 刷新失败不影响使用 */ }
    }
  } catch {
    if ($("downloadCenter")?.open && !S.downloads.length) {
      $("downloadCenterList").innerHTML = '<p class="hint">下载任务读取失败</p>';
    }
  }
  finally { S.dlPolling = false; }
}

// 「确认使用」：把勾选的 LoRA 实装。
// 训练产出目录里的 LoRA，A1111 直接读不到（它只有一个 lora 目录参数），
// 所以这里顺手同步一份过去 —— 同步是实装的一部分，不再单独弹框确认。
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
  // 训练产出目录里的 LoRA，A1111 读不到，这里一次性全部链过去（硬链接，秒级）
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
  } catch { /* 离线时已按本地目录完成一次同步。 */ }
  if (token !== S.loraApplyToken) return;
  ++S.loraApplyToken;  // 标记异步实装已提交，拒绝期间捕获的旧草稿回放。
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
  updateLoraBar();       // 换底模后，「哪些 LoRA 不同代」要跟着重算
  updateOnlineHint();
  if (S.loraMode && S.onlineItems.length) {
    renderOnlineResults(S.onlineItems,S.onlineQuery,S.onlineCursor,S.onlineSource,{reset:false});
  }
}

/* ------------------------------------------------------------------ 生成 */

async function generate() {
  if (S.generationSubmitting || $("btnGenerate").disabled) return;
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
    // 冻结提交参数，避免页面状态在请求发出后影响本次任务。
    const body = generationSnapshot();
    if (!body.prompt) return toast("先写提示词", "err");
    if (body.hires && !$("generationHiresScale").reportValidity()) return;
    if (body.reference_image && S.status?.generation_reference === false) {
      return toast("电脑端需要更新后才能使用参考图出图", "err");
    }
    const res = await api("/api/generate", { method: "POST", body: JSON.stringify(body) });
    if (!res.ok) return toast(uiError(res), "err");
    trackGenerationJob(res.job?.mode || (body.reference_image ? "img2img" : "txt2img"), res.job?.id);
    toast(`已排队：${res.job.title}`, "ok");
    $("seed").value = -1;              // 随机种子用完就复位，避免下次重复出同一张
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
  // Android 会先返回 gallery_ready: []，等本地缓存完成后才填入 ID。
  // 历史展示不能因此暂时消失；远端 images 仍在时先按任务结果显示。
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
    // 电脑会话决定归属：手机/Web发起的任务均可恢复，旧进程失败记录不混入。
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
    // 安卓断连也会成功返回空队列；只有首次在线响应才建立电脑历史基线。
    // 请求报错或 offline:true 均不消耗基线，排队任务之后完成仍可提示。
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
  $("jobs").innerHTML = activeJobs.map((j) => `
    <div class="job ${j.status}">
      <span class="tag">${escapeHtml(uiText(label[j.status] || j.status))}</span>
      <span class="title">${escapeHtml(j.title)}</span>
      <span class="job-count">${j.group_size > 1 ? `${j.images?.length || 0}/${j.group_size} 张` : ""}</span>
      <span class="time">${j.duration ? j.duration + "s" : ""}</span>
      ${["queued", "running"].includes(j.status)
        ? `<button class="ghost small" data-cancel="${j.id}">取消</button>` : ""}
    </div>`).join("");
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
  } catch { /* 忽略瞬时错误 */ }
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

/* ------------------------------------------------------------------ 图库 */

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

// 删除只更新受影响卡片，保留已加载页和滚动位置。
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
    // 请求期间可能已经返回或翻到别的图，旧删除结果不能再打开窗口。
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

// 图库每次进入默认收起；本次展开仅保持到页面刷新。
function setGalleryCollapsed(collapsed) {
  document.body.classList.toggle("gallery-collapsed", collapsed);
  $("btnGalleryToggle")?.setAttribute("aria-expanded", collapsed ? "false" : "true");
  document.dispatchEvent(new Event("sd-gallery-toggle"));
  if (!collapsed) {
    if (!S.gallery.loaded) loadGallery(true).catch(error => toast(uiError(error), "err"));
    else queueGalleryAutoLoad();
  }
}

// 确认操作统一使用应用内弹窗；Esc、返回键和取消均不执行操作。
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

/* ---------------------------------------------------------------- 图库多选 */

function selectMode() {
  return document.body.classList.contains("gallery-select");
}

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
  $("btnPickMode").textContent = on ? "多选中" : "多选";
  $("btnPickMode").setAttribute("aria-pressed", String(on));
  if (!on) S.picked.clear();
  document.querySelectorAll("#galleryGrid .card, #galleryGroupGrid .card").forEach((card) => {
    const id = Number(card.dataset.id);
    card.classList.toggle("picked", cardIds(S.index.get(id)).every((member) => S.picked.has(member)));
  });
  updateBatchBar();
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
        if (!state.operation_id) { galleryDeleteOperations.delete(key); return state; } // 旧电脑兼容。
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
      if (++errors >= 3) throw error; // 保留operation，重试时查询同一任务，避免重复提交。
    }
    await new Promise(resolve => setTimeout(resolve, 300));
  }
}
async function batchAction(action) {
  if (galleryBatchBusy || galleryDownloadBusy) return;
  const ids = [...S.picked];
  if (!ids.length) return toast("先选几张", "err");
  if (action === "delete") {
    // 讲清楚：会删源文件；导入的历史图连 sd\out 里的原图一起永久删除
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
    // 有界批次让手机网关持续可响应。仅确认成功的ID从选区移除，失败/断连后可继续重试。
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
          } catch (_) { /* 推送与查询任一成功都能继续。 */ }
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
      if (selectMode()) {                 // 多选态下点击 = 勾选/取消，不打开大图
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
  if (galleryBatchBusy || galleryDownloadBusy) return;
  let scrollY = window.scrollY || 0;
  const panel = document.querySelector(".gallery-panel");
  let panelScroll = panel?.scrollTop || 0;
  if (galleryLoading && !reset) return;
  galleryLoadController?.abort();
  const token = ++galleryLoadToken;
  galleryLoadController = new AbortController();
  galleryLoading = true;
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
    // 网络请求期间用户仍可滚动；以修改DOM前的位置为基准，不拉回请求开始时的位置。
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
      // 保留已显示节点、解码结果与滚动位置，加载更多只追加新卡片。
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
    renderResults();   // 图库刷新后重画结果区，卡片才能用上新图的真实长宽比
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
      queueGalleryAutoLoad();
    }
  }
}

// 一批图连着出完时，refreshJobs 会一张一次地要求重画整面墙 —— 几百张缩略图
// 每次都要重新解码，手机上就是「越用越卡」。这里合并成一次，1.2 秒内的多次请求只重画一遍。
const reloadGallerySoon = debounce(() => { if (!galleryBatchBusy) loadGallery(true, true).catch(() => {}); }, 1200);

/* ------------------------------------------------------------------ 详情 */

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
  // 先把弹窗开出来、让图片先开始加载，再去取详情 —— 手机上点一下立刻有反应，
  // 也不会因为详情接口慢而看着像「点不开」。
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
    // 左右翻页换图时，详情抽屉里的内容整体换了一份：滚回顶部，
    // 不然停在上一张的滚动位置，看起来就像「没刷新」
    const side = document.querySelector("#modal .modal-side");
    if (side) side.scrollTop = 0;
    wakeModalUi();
    updateNav();
  } catch (err) {
    if (token !== detailView.token || err.name === "AbortError" || $("modal").hidden) return;
    toast(uiError(err), "err");
    closeModal();                       // 取不到详情就别留一个空弹窗
  }
}

// 左右切换相邻图片（按打开时的那批顺序）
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
    // 保留关闭抽屉的 forwards 终态，等原生看图器盖回屏幕上后再静默隐藏网页层并释放动画，避免抽屉回弹或闪出图库。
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
  S.libraryTarget = "prompt";      // 词库目标回归生成页（下次从图生图打开会重新设）
  detailModal.classList.remove("sheet-open", "native-details", "details-closing");
  if ($("btnSheet")) $("btnSheet").textContent = "详情";
  sleepModalUi();
  resetZoom();
  disarmModalHistory();
}

/* ---------------- 弹窗 与 系统返回键 ---------------- */

// 打开弹窗时往历史里塞一条记录：壳里的 onBackPressed() 会走 web.goBack()，于是 popstate
// 触发、弹窗被关掉 —— **老壳**（没有问 SDShellBack 的那版）也能用返回键退出弹窗，
// 而不是一按就把整个应用退了（2026-09-28 用户报的）。装了新壳则优先走 SDShellBack。
let modalHistoryArmed = false;

function armModalHistory() {
  if (!document.documentElement.classList.contains("mobile")) return;
  if (window.SDLocal?.active) return;
  if (modalHistoryArmed) return;
  try {
    history.pushState({ sdModal: true }, "");
    modalHistoryArmed = true;
  } catch { /* 个别 WebView 不让 push，忽略 */ }
}

function disarmModalHistory() {
  if (!modalHistoryArmed) return;
  // 还有别的弹窗开着（比如 LoRA 库上又开了「改触发词」）就先留着那条记录
  if ([...document.querySelectorAll(".modal")].some((m) => !m.hidden)) return;
  modalHistoryArmed = false;
  try { history.back(); } catch { /* 忽略 */ }
}

window.addEventListener("popstate", () => {
  if (!modalHistoryArmed) return;          // 不是我们塞的那条，别乱关
  modalHistoryArmed = false;
  delete document.documentElement.dataset.keyboardNavigation;
  closeTopOverlay();
  if (visibleModals().length) armModalHistory();
});

// 极端情况：上一轮是在弹窗里刷新/重开页面的，历史里会留着一条我们塞过的记录
// （state.sdModal）。把标记清掉，免得它把一次「返回」白白吃掉。
if (history.state && history.state.sdModal) {
  try { history.replaceState(null, ""); } catch { /* 忽略 */ }
}

/* ---------------- 手机：翻页箭头自动淡出 ---------------- */

// 手指不动 2.5 秒就把左右箭头淡掉（它们老压在图上），碰一下屏幕又回来。
// 桌面端不受影响：CSS 里那条规则只在 html.mobile 下生效。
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

/* ---------------- 安卓壳的返回键 ---------------- */

// 壳里 onBackPressed() 会先问这里：返回 true = 页面自己处理了（别退应用）。
// 顺序：语言选择 → 最上层弹窗 / 详情抽屉 → 全屏创作页 → 当前编辑器 → 回到「功能」。
// false 只表示已经到首页，由壳退到后台，不能销毁 Activity。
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
    // 复用取消按钮的清理逻辑，保留下面的窗口及编辑状态。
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

/* ---------------- 大图缩放：只放大图片本身 ----------------
   以前图库放大是靠 WebView 的「整页缩放」，结果连底部 tab 和文字一起变大，很难用。
   这里自己在图片容器上处理触摸：双指捏合缩放（1×～8×）、放大后单指拖动、
   双击在 1× 和 2.5× 之间切换。桌面端用鼠标不受影响（点点两侧箭头翻页）。 */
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
    // 相册式：没放大时，左右滑就翻上一张 / 下一张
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
    if (now - zoom.lastTap < 320) {          // 双击：放大 ↔ 复位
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

// 复用参数：默认把种子设成随机（-1），也就是「同一套配方再抽一张」。
// 要一模一样复现就用「同种子重跑」，那边会把种子一起填回去。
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
  // prompt是实际送入后端的内容；旧group字段曾与实际提示词脱节。
  const present = new Set(splitPromptParts(row.prompt || row.prompt_original || "").map(promptTermKey));
  const candidates = outfits.filter((o) => !o.is_base && o.id !== "__base__" && (o.tags || []).length);
  const tags = (o) => [...new Set((o.tags || []).map(promptTermKey))];
  const fullMatches = candidates.filter((o) => tags(o).length > 1
    && tags(o).every((tag) => present.has(tag)));
  // 角色基础外观可能同时满足 block-1，而当前衣装又完整命中其它 block。
  // group 是生成时记录的明确选择；只要它自己的整组标签仍在实际提示词中，
  // 就应保留该选择，不能让词数更多的共享外观块把它覆盖掉。
  if (recorded && fullMatches.some((o) => o.id === recorded.id)) {
    return { id: recorded.id };
  }
  const distinctiveAnchor = (token) => /[_A-Z0-9]/.test(token)
    && !/^(?:\d+\s*(?:girls?|boys?|others?)|solo)$/i.test(promptTermKey(token));
  // 用户可能删掉当前衣装里的少量词，此时整组标签不会全命中；只要记录中的
  // 分流 token 仍在，且没有另一套带独立 token 的分块争用，仍应保留记录选择。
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
    // 同token的两个version按独有细节消歧，不能只匹配MikoCasual就选第一组。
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

  // 复用历史参数不擅自改动用户当前是否挂载参考图：挂载就用、移除就不用，避免复用静默掉图或暗中挂回旧参考图。
  return missing;
}

async function reuseParams(keepSeed = false) {
  const row = S.detail;
  if (!row) return;
  const request = ++historyReuseToken;
  ++S.loraApplyToken;
  const loras = safeJson(row.loras) || [];
  let fresh = null;
  // 只有在当前本地目录缺少该图引用到的 LoRA 时才刷新资源，避免每次点击都阻塞等待
  // /api/resources?force=1（后端出图或加载大模型时可能卡住数秒甚至十几秒）。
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
    } catch { /* 超时或离线时继续使用现有本地目录，并明确报告缺失项。 */ }
    finally {
      if (timer) clearTimeout(timer);
      reuseBtns.forEach((b) => { b.disabled = false; });
    }
  }
  if (request !== historyReuseToken || S.detail !== row) return;
  // 先撤销旧的来源和LoRA选择，再恢复目标快照。同步change事件和迟到的实装回调不能把旧触发词写回来。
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
  // 同样保留用户当前手动配置的 ControlNet 槽位，不因复用文字参数而暗中清空或覆写参考图。
  renderControlNet();
  const hasSeed = row.seed != null && row.seed !== "";
  $("seed").value = keepSeed && hasSeed ? row.seed : -1;
  if (keepSeed) {
    $("batchCount").value = "1";
    $("batchCount").dispatchEvent(new Event("change"));
  } // 主动复用只针对当前单张。
  const reuse = restoreLoraSelection(loras, row);
  ++S.loraApplyToken;  // 重连若在等待资源期间捕获草稿，完成复用后必须将它作废。
  // 只摘掉这张图记录的结构化 LoRA 标签（它们会由本次 loras 重新追加）；
  // 图里可能还有用户手工写的其它 LoRA，保留。
  const managedNames = new Set(loras.filter(x => reuse.restored.has(loraNameKey(x.name)))
    .map((x) => String(x.name || "").toLowerCase()));
  $("prompt").value = splitPromptParts($("prompt").value).filter((part) => {
    const m = part.match(/^<lora:([^:>]+):[^>]+>$/i);
    return !(m && managedNames.has(m[1].toLowerCase()));
  }).join(", ");
  adoptAutoTriggers("prompt", $("prompt").value, row.prompt_editor);
  syncPromptTriggers();     // 触发词按新规则重排（图里原来的顺序可能不是这样）
  renderPromptProvenance("prompt");
  renderLoras(S.loras);
  markActiveSize();
  if (!$("libModal").hidden) renderPickedTerms();   // 提示词被整份换掉了，已选词条跟着重算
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

/* ------------------------------------------------------------------ 事件 */

/* ------------------------------------------------------------------ 提示词库 */

// 词库左边分类的显示顺序，按「写提示词的先后」排：
//   主体外形 → 表情 → 服装 → 姿势动作 → 行为 → 场景 → 镜头构图
// 跟课程笔记里的清单一致（质量 → 主体 → 外观 → 表情 → 服装 → 姿势 → 场景 → 镜头）。
// 没列到的分类按原顺序排在后面。
// 人物保留身体特征；衣着收纳衣物、饰品、随身物品和服装细节。
// 仅衣着页提供修饰语组合；动作页承接姿势、互动和亲密行为，构图页收纳镜头、
// 画面、特殊效果、情境和背景。一个概念只保留一个分类名。
// 一个分类只出现在一页里；以后新增、还没归类的分类落在最后一页的「其它」，不会凭空消失。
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

/* 修饰语（颜色・花纹・材质，来自 web\prompt_modifiers.json）
   —— 不再复制进每个服装分类（那样每类都要翻一遍，太累），改成词库里单独一块面板：
   点修饰语 → 和当前那件衣服**合成一个标签**（hoodie + white → white hoodie），
   而不是往提示词里丢两个独立标签。发色用户明确不要，清单里没有。 */
const MOD_GROUPS = [["colors", "颜色"], ["patterns", "花纹"], ["materials", "材质"], ["decorations", "装饰"], ["cuts", "版型"]];

// 哪些分类算「衣服」：点这些分类里的词会被记成当前主语，修饰语拼在它前面
const CLOTHING_CATS = new Set(LIB_PAGES.find((page) => page.name === "衣着").categories);

function sortCategories(categories) {
  const rank = (name) => {
    const i = CATEGORY_ORDER.indexOf(name);
    return i < 0 ? CATEGORY_ORDER.length : i;
  };
  return [...categories].sort((a, b) => rank(a.zh) - rank(b.zh));   // sort 是稳定的，未知分类保持原序
}

// 把两份词库文件和修饰语清单读进来。不打开弹窗也要用 ——
// 排序要知道分类顺序，所以启动时会预取一次（失败就等打开词库时再试）。
async function loadLibraryData() {
  if (S.library) return S.library;
  // 两个来源：romptn 的通用词库 + Notion 的构图/机位章节（后者单独放，
  // 重建前者时不会把它冲掉）
  const load = async (name) => {
    const res = await fetch(`/static/${name}`);
    if (!res.ok) return { categories: [] };
    return res.json();
  };
  const [base, extra, mods, community] = await Promise.all([
    load("prompt_library.json"),
    load("prompt_library_extra.json"),
    load("prompt_modifiers.json"),        // 修饰语（颜色・花纹・材质）：单独一块面板，不占分类
    load("library_community_labels.json"),
  ]);
  // 两份文件可能出现同名分类（如「表情」）：通用词库（extra）排前、补充/成人词库（base）排后，
  // 条目去重且分类整体顺序仍由 CATEGORY_ORDER 统一控制。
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
  // 修饰语：三组词 + 一张「英文 -> 含义」索引，用来合成标签和显示含义
  S.mods = mods.clothes || {};
  S.modIndex = new Map();
  MOD_GROUPS.forEach(([key]) => {
    (S.mods[key] || []).forEach((m) => {
      if (m?.en) S.modIndex.set(String(m.en).toLowerCase(), { ...m, jp: m.jp || "", group: key });
    });
  });
  S.libIndex = null;                 // 词库换了，索引重建
  if (!S.library.categories.length) throw new Error("词库是空的");
  return S.library;
}

// 自定义词条每次打开词库都重新取一次，改完立刻能看见
async function refreshCustomLibrary() {
  try {
    S.custom = (await api("/api/library/custom")).items || [];
  } catch {
    S.custom = S.custom || [];
  }
  return S.custom;
}

// 词库当前往哪个提示词框写词。生成页 / 图生图（10-01 加）/ 局部重绘（10-03 加）
// 共用一个词库，谁打开的就写给谁；弹窗关掉后回到生成页那个框。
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
  sortPromptTerms();             // 打开词库时把已有词条也排一遍（旧顺序自动理顺）
  renderLibrary();
  renderPickedTerms();
  renderMods();                  // 修饰语面板（颜色・花纹・材质）
  resetCategoryStripScroll();
  resetTermListScroll();
  if (!document.documentElement.classList.contains("mobile")) $("libSearch").focus({preventScroll: true});
}

// 换大类（人物 ↔ 情景）时整条分类栏都换了一批按钮，滚动位置要回到开头，
// 否则新一批分类会继承上一批的偏移（手机上横向也一样）。
function resetCategoryStripScroll() {
  const cats = $("libCats");
  if (cats) {
    cats.scrollTop = 0;
    cats.scrollLeft = 0;
  }
}

// 桌面滚词条列表，安卓滚外层面板。切换大分类时清空两处偏移。
function resetTermListScroll() {
  const modal = $("libModal");
  for (const el of [$("libList"), modal?.querySelector(".lib-main"), modal?.querySelector(".lib-body")]) {
    if (el?.scrollTop) el.scrollTop = 0;
  }
}

/* ---------------------------------------------------------------- 已选词条 */

// 词库是「分类 -> 条目」的嵌套结构，摊平成 英文词 -> 含义 的索引（只建一次）
function libraryIndex() {
  if (S.libIndex) return S.libIndex;
  const map = new Map();
  (S.library?.categories || []).forEach((cat, catIndex) => {
    (cat.items || []).forEach((it, itemIndex) => {
      const key = String(it.en || "").trim().toLowerCase();
      if (key && !map.has(key)) {
        // catIndex / itemIndex 是给排序用的：词条最终按词库分类的先后排，不按点击先后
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

// 当前提示词里，哪些词是从词库（或自定义词库）来的 —— 按逗号切开逐项比对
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
    // 修饰语拼出来的标签（white hoodie）：含义 = 修饰语日文 + 主语日文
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
    // 未登记句式、词库、修饰语或自定义来源的内容，保守归为手写。
    // 也列出来，这样每一段都能用 ✕ 撤回（以前这类词在面板里看不见，插错了只能手改提示词框）。
    out.push({ text: part, meaning: "", cat: "手写", raw: true });
  });
  return out;
}

// 已选词条区的视觉分组。底层 prompt 不做任何合并：每个原子仍按原规则排序，
// 这里只把同一个自定义组合贡献的 tag 聚成一行。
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

// LoRA 触发词：按当前实装 LoRA 的顺序编号，供统一排序用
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
  // 受管、但这次没写进提示词的触发词：排在这一档的最后
  managedTriggerTags().forEach((tag) => {
    const key = String(tag).trim().toLowerCase();
    if (key && !map.has(key)) map.set(key, next++);
  });
  return map;
}

// 提示词统一排序：LoRA 触发词 → 自定义词条 → 词库词（档内各有各的顺序）；
// 触发词如果本身也是词库词，按词库词的位置算；手写的词留在原来的位置不动。
function sortPromptTerms(box) {
  const target = box || libraryBox();
  const order = window.SDLibOrder;
  if (!target || !order) return false;            // 老页面 + 新后端时不硬报错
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
  // 已选面板一长一短会改变下面列表的高度，浏览器会把列表的滚动位置冲掉（实测：点一次词就跳回顶部）。
  // 这里显式记住再放回去，选词时列表就不会乱跳。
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
  box.querySelectorAll("[data-rmterm]").forEach((btn) => {
    btn.addEventListener("click", () => removeTerm(btn.dataset.rmterm));
  });
  box.querySelectorAll("[data-rmgroup]").forEach((btn) => {
    btn.addEventListener("click", () => removeCustomGroup(btn.dataset.rmgroup));
  });
  if (list && keep > 0) {
    list.scrollTop = keep;
  }
}

// 取消一个词：只从提示词框里拿掉，词库本身不动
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
  // 列表里的「已选」标记跟着更新（不重画整个列表，免得滚动位置乱跳）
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
    // 另一个仍然存在的自定义组合也依赖这个原子时，把贡献权转给它，
    // 这样先删 A 不会把仍被 B 使用的公共 tag 一并删掉。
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

  // 若外层容器（如手机端 .lib-main）已下滑使列表占满屏幕，先平滑复位回初始顶部，再对下方列表执行横向翻页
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
    // 等浏览器应用回顶后的布局再采样下方列表区域并翻页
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
  // 点当前页页签时，从「自定义」或跨页「全部」回到本页全部；
  // 已在本页某个具体分类时保持现有选择，避免误丢掉分类上下文。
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

function bindLibraryNavigation() {
  const onCategory = (event) => {
    const button = event.target?.closest?.(".lib-cat");
    if (!button) return;
    event.preventDefault();
    event.stopPropagation();
    selectLibraryCategory(button.dataset.cat || "");
  };
  $("libCats").onclick = onCategory;
  $("libQuick").onclick = onCategory;
  $("libTabs").onclick = (event) => {
    const button = event.target?.closest?.(".lib-tab");
    if (!button) return;
    event.preventDefault();
    event.stopPropagation();
    selectLibraryPage(button.dataset.page);
  };
}

function renderLibrary() {
  const cats = S.library?.categories || [];
  if (!cats.length) {
    $("libList").innerHTML = `<p class="hint" style="padding:12px">词库是空的</p>`;
    return;
  }
  const total = cats.reduce((sum, c) => sum + c.items.length, 0);
  const sel = S.libSel[S.libPage] ?? "";
  const chip = (key, label, count) =>
    `<button class="lib-cat ${sel === key ? "active" : ""}" data-cat="${escapeHtml(key)}">` +
    `${escapeHtml(label)}<span class="n">${count}</span></button>`;
  const byName = new Map(cats.map((c) => [c.zh, c]));
  const known = new Set(CATEGORY_ORDER);

  // 「全部 / 自定义」是跨页的，固定放在页签上面，永远点得到
  $("libQuick").innerHTML = chip("", "全部", total + (S.custom?.length || 0)) +
                            chip("__custom", "自定义", S.custom?.length || 0);

  // 页签显示本页词条数，当前页高亮。
  $("libTabs").innerHTML = LIB_PAGES.map((page, i) => {
    const n = page.categories.map((name) => byName.get(name)).filter(Boolean)
      .reduce((sum, c) => sum + c.items.length, 0);
    // 页签代表「这一页全部」：点了它要亮；选「全部 / 自定义」（跨页）时不亮，
    // 免得看起来像还停在某一页
    const on = i === S.libPage && !!sel && sel !== "__custom";
    return `<button class="lib-tab ${on ? "active" : ""}" data-page="${i}">` +
           `${escapeHtml(page.name)}<span class="n">${n}</span></button>`;
  }).join("");
  renderMods();                    // 修饰语的勾选状态跟着一起刷新

  // 分类栏只画当前这一页；「其它」固定跟着最后一页
  const blocks = [];
  const page = LIB_PAGES[S.libPage] || LIB_PAGES[0];
  page.categories.map((name) => byName.get(name)).filter(Boolean)
    .forEach((c) => blocks.push(chip(c.zh, c.zh, c.items.length)));
  if (S.libPage === LIB_PAGES.length - 1) {
    const others = cats.filter((c) => !known.has(c.zh));
    if (others.length) {
      blocks.push(`<div class="lib-group">其它</div>`);
      blocks.push(others.map((c) => chip(c.zh, c.zh, c.items.length)).join(""));
    }
  }
  // 重画会丢掉滚动位置（innerHTML 一换就归零），先把现在的位置读出来、写完再写回去 ——
  // 只有切换大分类才清空偏移，重画同页分类时保留当前位置。
  const catsEl = $("libCats");
  const keepCatsScroll = catsEl.scrollTop;
  const keepCatsLeft = catsEl.scrollLeft;   // 手机上分类栏是横滑的，别把横向位置顶回开头
  catsEl.innerHTML = blocks.join("");
  catsEl.scrollTop = keepCatsScroll;
  catsEl.scrollLeft = keepCatsLeft;

  if (sel === "__custom") {
    renderCustomLibrary();
    return;
  }

  const q = S.libQuery.trim().toLowerCase();
  const rows = [];
  const pageCats = new Set((LIB_PAGES[S.libPage] || LIB_PAGES[0]).categories);
  cats.forEach((c) => {
    if (sel === "__page") {
      if (!pageCats.has(c.zh)) return;          // 「这一页全部」：只收本页的分类
    } else if (sel && c.zh !== sel) {
      return;
    }
    const catalogItems = window.SDLibraryCatalogOrder
      ? window.SDLibraryCatalogOrder.sortItems(c.items, c.zh)
      : c.items;
    catalogItems.forEach((it) => {
      if (q) {
        const hay = `${it.en} ${it.jp} ${it.jp_display || ""} ${(it.aliases || []).join(" ")} ${c.zh} ${c.jp}`.toLowerCase();
        if (!hay.includes(q)) return;
      }
      rows.push({ en: it.en, jp: it.jp_display || it.jp, cat: c.zh });
    });
  });
  if (!sel) {                            // 「全部」里也带上自定义的
    (S.custom || []).forEach((it) => {
      if (q && !`${it.name} ${it.text} 自定义`.toLowerCase().includes(q)) return;
      rows.push({ en: it.text, jp: it.name, cat: "自定义", custom: it });
    });
  }

  const pageName = (LIB_PAGES[S.libPage] || LIB_PAGES[0]).name;
  $("libTitle").textContent = sel === "__page" ? `提示词库（${pageName}）`
    : (sel || "提示词库（全部）");
  $("libCount").textContent = `${rows.length} 条${q ? "（搜索结果）" : ""}`;
  if ($("libJpHint")) {
    const stats = S.libDuplicateStats;
    $("libJpHint").textContent = stats && stats.duplicate_groups
      ? `已采用社区标签 ${stats.community_labels || 0} 条；仍有 ${stats.duplicate_groups} 组同名待核实`
      : (stats?.community_labels ? `已采用社区标签 ${stats.community_labels} 条` : "");
  }
  const pickedSet = new Set(pickedTerms().map((p) => promptTermKey(p.text)));
  $("libList").innerHTML = rows.length
    ? rows.slice(0, 600).map((r) => `
      <div class="lib-row ${pickedSet.has(String(r.en).toLowerCase()) ? "picked" : ""}" data-en="${escapeHtml(r.en)}" data-cat="${escapeHtml(r.cat)}">
        <span><span class="lib-en">${escapeHtml(r.en)}</span>${r.jp ? `<span class="lib-jp">${escapeHtml(r.jp)}</span>` : ""}</span>
        <span class="lib-row-actions"><span class="lib-category-label">${escapeHtml(r.cat)}</span>${CLOTHING_CATS.has(r.cat) && !String(r.en).includes(",") ? '<button class="ghost small" data-combine>组合</button>' : ""}</span>
      </div>`).join("")
    : searchEmptyHtml();

  $("libList").querySelectorAll(".lib-row").forEach((row) => {
    row.addEventListener("click", (e) => {
      if (e.target.dataset.del !== undefined) return;
      if (!row.dataset.en) return;             // 翻译保护词那些行不带提示词，点了不该插词
      if (e.target.closest("[data-combine]")) {
        startCombo(row.dataset.en);
        return;
      }
      const custom = (S.custom || []).find((item) => item.text === row.dataset.en);
      if (custom) pickCustomTerm(custom);
      else pickTerm(row.dataset.en, row.dataset.cat);
      row.classList.add("picked");             // 立刻打勾，不用重画整个列表
    });
  });
  bindCustomDelete();
}

// 自定义板块：上面是新建表单，下面是可以直接点进提示词的条目
function renderCustomLibrary() {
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
      renderLibrary();                  // 连分类上的计数一起重画
      toast(`${editingId ? "已保存修改" : "已加入自定义"}：${name || text.slice(0, 16)}`, "ok");
    } catch (err) { toast(uiError(err), "err"); }
  });
  $("btnCustomCancelEdit")?.addEventListener("click", () => {
    S.customEditId = "";
    renderCustomLibrary();
  });
  $("libList").querySelectorAll(".lib-row").forEach((row) => {
    row.addEventListener("click", (e) => {
      if (e.target.dataset.del !== undefined) return;
      if (e.target.dataset.edit !== undefined) {
        S.customEditId = e.target.dataset.edit;
        renderCustomLibrary();
        $("customName").focus();
        return;
      }
      pickCustomTerm(items.find((item) => item.text === row.dataset.en));
    });
  });
  bindCustomDelete();
}

function bindCustomDelete() {
  $("libList").querySelectorAll("[data-del]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!await uiConfirm("删除这条自定义提示词？")) return;
      try {
        const res = await api("/api/library/custom",
          { method: "POST", body: JSON.stringify({ action: "delete", id: btn.dataset.del }) });
        if (!res.ok) throw new Error(res.error || "删除失败");
        S.custom = res.items || [];
        if (S.customEditId === btn.dataset.del) S.customEditId = "";
        renderLibrary();
        toast("已删除");
      } catch (err) { toast(uiError(err), "err"); }
    });
  });
}

// 词库只往正向提示词里加词（加到哪个框由 S.libraryTarget 决定）
function pickCustomTerm(item) {
  if (!item) return;
  return addTerm(item.text, { customItem: item });
}

function addTerm(text, options = {}) {
  const box = libraryBox();
  const parts = splitPromptParts(box.value);
  // 自定义词条是一整段（逗号分隔的多个词），要逐项比对，
  // 否则整段字符串永远匹配不上，点两次就会插两遍。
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
  sortPromptTerms();                   // 触发词 → 自定义 → 词库词，不按点击先后
  renderPickedTerms();                 // 已选词条面板立刻反映
  if (typeof renderPromptProvenance === "function") {
    renderPromptProvenance(S.libraryTarget);
  }
  toast(uiText("已加入") + "：" + text, "ok");
}

/* ---------------------------------------------------------------- 修饰语 */

// 当前修饰语 + 主语 → 合成**一个**标签（white + hoodie → "white hoodie"，不是两个标签）
function comboText(base) {
  // 修饰语固定按「颜色 → 花纹 → 材质」拼，和点击先后无关（white lace hoodie）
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

// 普通选词始终只插入原词，不读取组合草稿。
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

// 勾选只更新草稿和预览；不会查找、替换提示词里已经输入的词。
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

function renderMods() {
  const selected = S.libSel[S.libPage] ?? "";
  const shouldHide = selected === "__custom" ||
    (selected === "__page" ? LIB_PAGES[S.libPage]?.name !== "衣着" : !!selected && !CLOTHING_CATS.has(selected));
  if (shouldHide && (S.modBase || S.modPick.length || S.modsOpen)) {
    resetLibraryDrafts();
  }
  if ($("libMods")) $("libMods").hidden = shouldHide;
  const box = $("libModsBody");
  if (!box) return;
  const picked = new Set(S.modPick.map((m) => m.toLowerCase()));
  box.innerHTML = MOD_GROUPS.map(([key, label]) => {
    const candidates = S.mods?.[key] || [];
    if (!candidates.length) return "";
    // 按钮上显示的是日文原词（用户要求别直接上英文），英文词放进 tooltip；
    // 点下去插进提示词的仍然是英文（SD 认的是英文标签）
    return `<div class="mod-row"><span class="mod-label">${label}</span><div class="mod-chips">` +
      candidates.map((m) => {
        return `<button class="mod-chip ${picked.has(String(m.en).toLowerCase()) ? "active" : ""}" ` +
          `data-mod="${escapeHtml(m.en)}" ${S.modBase ? "" : "disabled"} title="${escapeHtml(m.en)}">${escapeHtml(m.jp || m.en)}</button>`;
      }).join("") +
      `</div></div>`;
  }).join("");
  box.querySelectorAll("[data-mod]").forEach((btn) => {
    btn.addEventListener("click", () => toggleMod(btn.dataset.mod));
  });
  const now = $("libModsNow");
  if (now) {
    const jpOf = (en) => S.modIndex?.get(String(en).toLowerCase())?.jp || en;
    const on = S.modPick.map(jpOf).join("・");
    const baseJp = S.modBase
      ? (libraryIndex().get(S.modBase.toLowerCase())?.jp || S.modBase) : "";
    now.textContent = S.modBase
      ? `本次：${baseJp}${on ? ` + ${on}` : "（请选择修饰语）"} → ${comboText(S.modBase)}`
      : "点词条旁的「组合」，选择修饰语后插入。";
  }
  if ($("btnComboInsert")) $("btnComboInsert").disabled = !S.modBase || !S.modPick.length;
  if ($("btnComboCancel")) $("btnComboCancel").disabled = !S.modBase;
  if ($("libModsBody")) $("libModsBody").hidden = !S.modsOpen;
  const btn = $("btnModsToggle");
  if (btn) btn.textContent = S.modsOpen ? "收起" : "展开";
}

/* ---------------------------------------------------------------- 组合预输入 */

// 只有本次打开期间的草稿；不恢复旧页面的选择，也不接管已插入的词。

// ---------------------------------------------------------------- 负面词与来源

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
    // 只有真正完整的附加网络标签才把尖括号当容器；>` 这类表情里的 `<`
    // 必须保持普通字符，否则它后面的逗号会全部被吞成一个巨型 tag。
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

const TEXT_ARTIFACTS = "(text:1.3), (speech bubble:1.35), dialogue, sound effects, thought bubble, comic panel, english text, japanese text, (watermark:1.25), signature, artist name, username, logo, subtitles";
const NEGATIVE_DEFAULTS = {
  sdxl: TEXT_ARTIFACTS + ", worst quality, low quality, lowres, bad anatomy, bad hands, extra digits, jpeg artifacts",
  pony: TEXT_ARTIFACTS + ", worst quality, low quality, blurry",
  anima: "comic, manga, " + TEXT_ARTIFACTS + ", worst quality, low quality, lowres, bad anatomy, blurry",
  moss: TEXT_ARTIFACTS + ", worst quality, bad anatomy, jpeg artifacts",
  sd15: TEXT_ARTIFACTS + ", worst quality, low quality, lowres, bad anatomy, bad hands, blurry, jpeg artifacts",
  generic: TEXT_ARTIFACTS + ", worst quality, low quality, blurry",
};
const STOCK_NEGATIVE_UPGRADES = new Map([
  ["worst quality, low quality, lowres, bad anatomy, bad hands, extra digits, jpeg artifacts, watermark, signature, text", NEGATIVE_DEFAULTS.sdxl],
  ["worst quality, low quality, blurry, watermark, text", NEGATIVE_DEFAULTS.pony],
  ["worst quality, low quality, lowres, bad anatomy, blurry, watermark", NEGATIVE_DEFAULTS.anima],
  ["worst quality, bad anatomy, watermark, jpeg artifacts", NEGATIVE_DEFAULTS.moss],
  ["worst quality, low quality, lowres, bad anatomy, bad hands, blurry, jpeg artifacts, watermark, signature, text", NEGATIVE_DEFAULTS.sd15],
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

/* 提示词来源 / 最终发送预览。只显示能从当前状态证明的来源：
   - autoTriggers 记录的是本函数真正写入的词；未记录的同形词算手写，不伪猜。
   - LoRA 基础词/当前衣装来自 selectedTriggerTags 的结构化来源。
   - 负面只显示输入框里的最终文本，不再拆出隐藏的固定词。 */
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

// 后端探测结果：显示在「目录与后端设置」弹窗顶部。
// 换台电脑、或者自动探测找错了，用户在这里一眼能看到客户端到底在用哪个后端。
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

// 版本与自更新：检查更新只是「问一下」，装不装由人点。
// 升级前服务端会先把当前版本整包备份到 data\backup\，升完要重启客户端才生效。
async function renderUpdateInfo(force = false) {
  const el = $("updateInfo");
  if (!el) return null;
  el.className = "hint";
  el.textContent = "检查中…";
  try {
    const info = await api(`/api/update/check${force ? "?force=1" : ""}`);
    // 界面只显示公开版本；内部号放在括号里，升级判断仍由后端按内部号做。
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
      // 路径是启动时算一次的，所以这里只能提示重启 —— 别让人以为点了没反应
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
  // 参考图（ControlNet）：槽位是 renderControlNet() 现搭的，这里只接全局那几个
  $("cnAdd").addEventListener("click", () => {
    S.controlnets.push(newControlNetSlot(defaultControlNetType()));
    renderControlNet();
  });
  $("cnFile").addEventListener("change", (e) => {
    pickControlNetFile(e.target.files?.[0], S.cnPickTarget)
      .catch((err) => toast(uiError(err), "err"));
    e.target.value = "";              // 同一张图能再选一次
  });
  $("posePickClose").addEventListener("click", closePosePicker);
  $("posePickModal").querySelector(".modal-bg").addEventListener("click", closePosePicker);
  // 直接把图拖进窗口也能当参考图（电脑上比点两次文件框快）：挂到第一个空槽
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
  // 「启动后端」：电脑顶栏那个按钮走这一套；手机页面上没有它，走壳的 ⋮ 菜单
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
  // 「关闭后端」只停当前后端，不退出客户端；再次生成前需要点「启动后端」。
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
  // 「重启后端」：电脑顶栏、目录弹窗和手机入口共用同一套应用内确认弹窗。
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
  // 手机上看大图：碰屏幕就唤醒翻页箭头，停手 2.5 秒再淡掉
  ["pointerdown", "touchstart", "wheel"].forEach((evt) =>
    $("modal").addEventListener(evt, wakeModalUi, { passive: true }));

  // 手机上把「宽高数字框」收起来：预设 chips 已经覆盖常用比例，需要精确尺寸时再展开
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

  // 手机版：底部 tab 切换。电脑上 html 没有 .mobile 这个 class，这段等于不存在。
  const tabBar = document.getElementById("mobileTabs");
  if (tabBar && document.documentElement.classList.contains("mobile")) {
    const showTab = (name) => {
      if (window.SDStudio) return window.SDStudio.show(name);
      document.documentElement.setAttribute("data-tab", name);
      for (const btn of tabBar.querySelectorAll("button")) {
        btn.classList.toggle("on", btn.dataset.tab === name);
      }
      window.scrollTo(0, 0);
      // 重绘页（2026-10-03 起取代「姿势」tab）：缩略图和画布尺寸都要现算
      if (name === "rp" && window.SDRepaint && SDRepaint.refresh) SDRepaint.refresh();
      // 姿势库是页面加载时的快照，切回姿势页时重拉一次，免得看到旧列表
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
    // App 或整个页面重新进入时固定在模型页；生成页由中央加号独立打开。
    showTab("models");
  }

  // 手机配对页：通道开关、配对码、设备名单、壳 APK 分发都在那一页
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
    // 顺手把窗口也关掉。独立窗口（--app 模式）通常允许；普通标签页浏览器会拒绝，
    // 那就留着下面这段提示文字让人手动关 —— 托盘那边还有一道兜底。
    setTimeout(() => { try { window.close(); } catch (error) { /* 浏览器不允许就算了 */ } }, 600);
    document.body.innerHTML =
      `<div style="display:flex;align-items:center;justify-content:center;height:100vh;
        color:#8b93a7;font:14px system-ui;text-align:center;line-height:1.9">
        <div>
          <div>${escapeHtml(uiText("客户端已退出，可以关掉这个窗口了"))}</div>
          <div>${escapeHtml(uiText("再次双击 SD Studio 后，此页面会自动重新连接。"))}</div>
        </div>
      </div>`;
    // 退出之后服务是停的，这个页面留着没用。等下次双击启动器把服务拉起来，
    // 自己刷新回界面 —— 这样就不会多堆一个窗口出来。
    const timer = setInterval(async () => {
      try {
        await api("/api/status");
        clearInterval(timer);
        location.reload();
      } catch { /* 服务还没回来，继续等 */ }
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
  // 手机上选 LoRA 走那个全屏弹窗；生成页那份列表默认收着，想摊开看全部再点「展开全部」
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
  $("loraGrid").addEventListener("scroll", () => {
    if (onlineAtLoadThreshold()) scheduleOnlineAutoFill();
  }, {passive: true});
  $("btnDownloadPicked").addEventListener("click", downloadPicked);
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
    S.onlinePicked.clear();
    S.onlineCursor = "";
    window.SDOnlineCovers?.clear($("loraGrid"));
    $("loraGrid").replaceChildren();
    $("loraGridCount").textContent = "在线目录未连接";
    $("btnOnlineGo").disabled = false;
    $("btnOnlineGo").textContent = "搜索";
  });
  window.addEventListener("online", () => {
    if (S.loraMode && !S.onlineRequest && !S.onlineItems.length) searchOnline();
  });
  $("onlineQuery").addEventListener("keydown", (e) => {
    if (e.key === "Enter") searchOnline();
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
  // 封面弹窗是叠在 LoRA 库上面的：关它只关自己，别把 LoRA 库一起收掉
  $("coverModal").querySelectorAll("[data-cover-close]").forEach((el) => {
    el.addEventListener("click", () => { $("coverModal").hidden = true; disarmModalHistory(); });
  });
  $("delLoraConfirm").addEventListener("change", (e) => {
    $("btnDelLoraGo").disabled = !e.target.checked;      // 必须手动勾一下才给删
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
  $("btnPickMode").addEventListener("click", () => setSelectMode(!selectMode()));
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
  // 修饰语面板的初始状态：安卓默认收起（用户要求：手机上直接进词表不用先划过去），
  // 桌面默认展开；用户手动开合过就按记住的状态来。
  // 修饰语面板：每次刷新都默认叠起（展开状态只在本次会话里有效，不写 localStorage）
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
  // 手改提示词（或别的按钮改了它）时，已选词条/来源预览也跟着更新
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
    if (["INPUT", "SELECT", "TEXTAREA"].includes(e.target?.tagName)) return;   // 别抢输入框的方向键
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
  // 相册式大图：详情抽屉的开关（手机底部那排按钮）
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
  // 打开图片存放目录（data\images）：桌面端专用；接口也只认本机请求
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
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) generate();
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

/* ------------------------------------------------------------------ 启动 */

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
  try { localStorage.removeItem(CN_STORE_KEY); } catch { /* 忽略存储异常 */ }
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
  // 浏览器可能在脚本执行后恢复表单值；仅在用户尚未操作前于 pageshow 重置一次，绝不覆写用户刚挂载的参考图或参数。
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
  renderSizeChips();                 // 先画默认画幅，别让左栏空着等资源扫描
  setGalleryCollapsed(true);   // 每次进入默认收起，旧的展开记录不覆盖此默认值

  // 能立刻拿到的东西先出：图库读 SQLite 最快，状态和队列放后台
  loadGallery(true).catch((err) => toast(`${uiText("图库读取失败")}：${uiError(err)}`, "err"));
  refreshStatus().catch(() => { /* 状态栏下次轮询会补上 */ });
  refreshJobs().catch(() => { /* 同上 */ });
  // 页面可能是下载中途打开的（或者刚刷新过），先查一次下载状态再接上轮询
  pollDownloads().catch(() => { /* 后端旧版本时忽略 */ });

  try {
    S.settings = await api("/api/settings");
    renderQualityTagOptions();
    $("steps").value = S.settings.default_steps ?? 28;
    $("cfg").value = S.settings.default_cfg ?? 5.5;
    if ($("attnPreserve")) {
      $("attnPreserve").checked = S.settings.attention_preserve !== false;
    }
  } catch { /* 用页面默认值 */ }

  try {
    await loadResources();
  } catch (err) {
    toast(`${uiText("资源扫描失败")}：${uiError(err)}`, "err");
  }

  // 每次重启保持干净默认状态，不恢复旧会话的 ControlNet 槽位或旧草稿参数。
  S.controlnets = [];
  try { localStorage.removeItem(CN_STORE_KEY); } catch { /* 忽略存储异常 */ }
  renderControlNet();
  await window.SDLocal?.restoreDraft();
  selectTopSelectableModel({force: true});
  onModelChange();
  refreshModelControls();
  markActiveSize();
  loadControlNet().catch(() => { /* 后端旧版本没有这个接口，忽略 */ });

  // 词库数据后台预取：排序要知道分类顺序，不打开词库也要能排对
  loadLibraryData().then(() => refreshCustomLibrary()).catch(() => {});

  setInterval(refreshStatus, 3000);
  setInterval(refreshJobs, 1500);
}

init();
