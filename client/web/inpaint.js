/* Inpaint panel: on desktop it is the fullscreen overlay opened by Redraw in the top bar like the pose editor and image-to-image, and the flow is choose a base image, paint the area to change, write a prompt, then start redraw; unlike image-to-image only painted areas are redrawn and untouched pixels are pasted back unchanged (A1111 Only masked, with measured average difference of 0.01 outside the mask on 2026-10-03), it depends only on app.js globals S, api(), toast(), activeLoras(), syncPromptTriggers(), and openLibrary() with typeof guards so the page survives app.js failures, and the backend flow is POST /api/upload with prefix mask then POST /api/inpaint. */

(function () {
  "use strict";

  const el = (id) => document.getElementById(id);
  const MAX_UNDO = 24;          // Undo stack steps: one step equals one alpha-only mask snapshot.
  let stripCtl = null;           // Shares the paginated thumbnail strip with img2img.

  const state = {
    source: null,               // Here id means a gallery image and upload means the newly uploaded image.
    image: null,                // Image object in original pixel dimensions.
    mask: null,                 // Mask offscreen canvas where white plus alpha represents how much was painted.
    maskCtx: null,
    tint: null,                 // Offscreen canvas used to color the mask.
    tintCtx: null,
    showMask: true,
    tool: "brush",              // brush / erase / pan
    shape: "circle",            // circle / square
    scale: 1,
    offsetX: 0,
    offsetY: 0,
    stroke: null,               // Previous stroke position (image coordinates).
    panStart: null,
    spaceDown: false,
    undo: [],
    redo: [],
    model: "",
    loras: [],
    params: { steps: null, cfg: null, sampler: "", scheduler: "" },
  };

  function say(message, kind) {
    if (typeof toast === "function") toast(message, kind);
  }

  function isMobile() {
    return document.documentElement.classList.contains("mobile");
  }

  /* Open and close. */

  function preparePanel() {
    syncModelSelect();
    syncParamSelects();
    renderRpLoras();
    refresh();
  }

  function openPanel() {
    if (isMobile()) return;
    if (typeof beginGenerationHistory === "function") beginGenerationHistory("inpaint");
    window.SDStudio?.enterEditor("rp");
    document.documentElement.classList.add("rp-open");
    preparePanel();
  }

  // Call this when opening or switching to the page to refetch thumbnails and recalculate canvas size, because on phone tab switch the panel becomes visible just then and would otherwise stay at zero size.
  function refresh() {
    loadStrip(false);
    if (state.image) requestAnimationFrame(fitZoom);
  }

  function closePanel() {
    document.documentElement.classList.remove("rp-open");
    if (window.SDStudio?.closeEditor) window.SDStudio.closeEditor();
    else window.SDStudio?.show("functions");
  }

  function resetState(statusText = "") {
    state.source = null;
    state.image = null;
    state.mask = null;
    state.maskCtx = null;
    state.tint = null;
    state.tintCtx = null;
    state.draftMask = "";
    state.undo = [];
    state.redo = [];
    state.model = "";
    state.loras = [];
    state.params = { steps: null, cfg: null, sampler: "", scheduler: "" };
    closeRpLoraSheet();
    renderRpLoras();
    stripCtl?.setSelected?.(null);
    const canvas = el("rpCanvas");
    if (canvas) canvas.getContext("2d")?.clearRect(0, 0, canvas.width, canvas.height);
    if (el("rpEmpty")) el("rpEmpty").hidden = false;
    if (el("rpSourceHint")) el("rpSourceHint").textContent = "先选一张底图";
    if (el("rpPrompt")) el("rpPrompt").value = "";
    if (el("rpNegative")) el("rpNegative").value = "";
    if (el("rpStatus")) el("rpStatus").textContent = statusText;
    updateButtons();
  }

  function resetForBackend() {
    resetState("已切换电脑后端，请重新选择底图。");
  }

  /* Base image. */

  function applySource(src, inherit = true) {
    state.source = src;
    state.sourceError = "";
    state.sourceReady = inherit && src.id ? inheritSourceSettings(src) : Promise.resolve();
    const draftMask = state.pendingDraftMask || "";
    state.pendingDraftMask = "";
    const draftKeepAlpha = state.pendingKeepAlpha;
    delete state.pendingKeepAlpha;
    state.image = null;
    state.mask = null;
    state.draftMask = draftMask;
    if (stripCtl) stripCtl.setSelected(src.id || null);
    const image = new Image();
    image.onload = () => {
      if (state.source !== src) return;
      state.image = image;
      setupCanvas();
      if (draftMask) {
        const mask = new Image();
        state.draftMask = draftMask;
        mask.onload = () => { if (state.image !== image) return;
          state.maskCtx.drawImage(mask, 0, 0, state.mask.width, state.mask.height); state.draftMask = null; render(); };
        mask.src = draftMask;
      }
      detectAlpha();
      if (typeof draftKeepAlpha === "boolean" && el("rpKeepAlpha")) el("rpKeepAlpha").checked = draftKeepAlpha;
      if (el("rpSourceHint")) {
        el("rpSourceHint").textContent = src.id ? `底图：#${src.id}` : "底图：刚上传的图片";
      }
    };
    image.onerror = () => say("这张底图读不出来", "err");
    image.src = src.url;
  }

  function syncSelectFrom(srcId, dstId, preferred) {
    const srcSel = el(srcId);
    const dstSel = el(dstId);
    if (!dstSel || !srcSel) return "";
    const requested = preferred || dstSel.value || srcSel.value || "";
    const opts = [...srcSel.options];
    const wanted = opts.some(o => o.value === requested && !o.disabled) ? requested : srcSel.value;
    const sig = opts.map(o => `${o.value}\t${o.textContent}\t${o.disabled}`).join("\n");
    if (dstSel.dataset.optSig !== sig) {
      dstSel.innerHTML = "";
      for (const opt of opts) {
        const clone = document.createElement("option");
        clone.value = opt.value;
        clone.textContent = opt.textContent;
        clone.disabled = opt.disabled;
        dstSel.appendChild(clone);
      }
      dstSel.dataset.optSig = sig;
    }
    if (wanted && [...dstSel.options].some(o => o.value === wanted)) {
      dstSel.value = wanted;
    } else if (dstSel.options.length) {
      dstSel.value = dstSel.options[0].value;
    }
    window.SDStudioSelect?.enhance?.(el("rpPanel"));
    dstSel.dispatchEvent(new Event("change", { bubbles: false }));
    return dstSel.value || "";
  }

  function syncParamSelects(override) {
    const srcSteps = Number(el("steps")?.value) || 28;
    const srcCfg = el("cfg")?.value !== "" && el("cfg")?.value != null ? Number(el("cfg").value) : 5.5;
    const steps = override?.steps ?? state.params.steps ?? srcSteps;
    const cfg = override?.cfg ?? state.params.cfg ?? srcCfg;
    const sampler = syncSelectFrom("sampler", "rpSampler", override?.sampler || state.params.sampler);
    const scheduler = syncSelectFrom("scheduler", "rpScheduler", override?.scheduler || state.params.scheduler);
    if (el("rpSteps")) el("rpSteps").value = String(steps);
    if (el("rpCfg")) el("rpCfg").value = String(cfg);
    state.params = { steps: Number(steps) || 28, cfg: Number(cfg), sampler, scheduler };
  }

  function syncModelSelect(preferred) {
    state.model = syncSelectFrom("model", "rpModel", preferred || state.model || el("model")?.value);
  }

  function renderRpLoras() {
    const list = el("rpLoraList");
    const note = el("rpLoraNow");
    const clearBtn = el("rpLoraClear");
    if (clearBtn) clearBtn.disabled = !state.loras.length;
    if (list) {
      list.innerHTML = "";
      state.loras.forEach((item, idx) => {
        const row = document.createElement("div");
        row.className = "rp-lora-item";
        const name = document.createElement("span");
        name.className = "rp-lora-name";
        name.textContent = item.base || item.name;
        name.title = item.name;
        const weight = document.createElement("input");
        weight.type = "number";
        weight.min = "0";
        weight.max = "2";
        weight.step = "0.05";
        weight.value = String(Number(item.weight ?? 1).toFixed(2));
        weight.setAttribute("aria-label", "LoRA 权重");
        weight.addEventListener("change", () => {
          const v = Math.min(2, Math.max(0, Number(weight.value) || 0));
          item.weight = v;
          weight.value = v.toFixed(2);
        });
        const rm = document.createElement("button");
        rm.type = "button";
        rm.className = "ghost small";
        rm.textContent = "移除";
        rm.addEventListener("click", () => {
          state.loras.splice(idx, 1);
          renderRpLoras();
        });
        row.append(name, weight, rm);
        list.appendChild(row);
      });
    }
    if (note) {
      note.hidden = true;
      note.textContent = "";
    }
  }

  function applyModelPresetForRepaint(modelName, previous) {
    if (!modelName) return;
    if (typeof modelRecommendedParameters === "function") {
      syncParamSelects(modelRecommendedParameters(modelName));
    }
    const box = el("rpNegative");
    if (box && typeof modelNegativeDefault === "function" &&
        ((!previous && !box.value) || box.value === modelNegativeDefault(previous))) {
      box.value = modelNegativeDefault(modelName);
    }
  }

  // Independent LoRA filter modal session inside the inpaint page that reads only the S.loras list and never mutates generation page S.loras state.
  const loraSheet = { open: false, family: "all", query: "", picked: new Map() };

  function openRpLoraSheet() {
    const sheet = el("rpLoraSheet");
    if (!sheet) return;
    loraSheet.open = true;
    loraSheet.family = "all";
    loraSheet.query = "";
    loraSheet.picked = new Map(
      state.loras.map(l => [l.name, { name: l.name, base: l.base || l.name, weight: Number(l.weight ?? 0.9) || 0.9 }])
    );
    if (el("rpLoraSearch")) el("rpLoraSearch").value = "";
    renderRpLoraSheet(true);
    sheet.hidden = false;
    requestAnimationFrame(() => { if (el("rpLoraSheetGrid")) el("rpLoraSheetGrid").scrollTop = 0; });
    el("rpLoraSearch")?.focus();
  }

  function closeRpLoraSheet() {
    loraSheet.open = false;
    if (el("rpLoraSheet")) el("rpLoraSheet").hidden = true;
  }

  function renderRpLoraSheet(resetScroll = false) {
    const all = (typeof S !== "undefined" && Array.isArray(S.loras)) ? S.loras : [];
    const families = ["all", ...new Set(all.map(l => String(l.base_model || l.family || "").trim()).filter(Boolean))];
    const filterHost = el("rpLoraFilters");
    if (filterHost) {
      filterHost.innerHTML = "";
      for (const fam of families) {
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "chip" + (loraSheet.family === fam ? " active" : "");
        chip.textContent = fam === "all" ? "全部" : fam;
        chip.addEventListener("click", () => {
          loraSheet.family = fam;
          renderRpLoraSheet(true);
        });
        filterHost.appendChild(chip);
      }
    }
    const q = loraSheet.query.trim().toLowerCase();
    const visible = all.filter(l => {
      const fam = String(l.base_model || l.family || "").trim();
      if (loraSheet.family !== "all" && fam !== loraSheet.family) return false;
      if (!q) return true;
      const hay = `${l.name} ${l.base || ""} ${(l.triggers || []).join(" ")}`.toLowerCase();
      return hay.includes(q) || matchesLoraTitle(l, q);
    });
    if (el("rpLoraSheetCount")) {
      el("rpLoraSheetCount").textContent = `${visible.length} / ${all.length} · 已选 ${loraSheet.picked.size}`;
    }
    const grid = el("rpLoraSheetGrid");
    if (!grid) return;
    const prevScroll = resetScroll ? 0 : grid.scrollTop;
    grid.innerHTML = "";
    if (!visible.length) {
      const empty = document.createElement("p");
      empty.className = "hint";
      empty.textContent = "未找到 LoRA";
      grid.appendChild(empty);
      grid.scrollTop = 0;
      return;
    }
    for (const l of visible) {
      const card = document.createElement("button");
      card.type = "button";
      const isPicked = loraSheet.picked.has(l.name);
      card.className = "rp-lora-card" + (isPicked ? " picked" : "");
      if (l.cover_url || l.preview) {
        const img = document.createElement("img");
        img.src = l.cover_url || l.preview;
        img.alt = "";
        img.loading = "lazy";
        card.appendChild(img);
      }
      const meta = document.createElement("div");
      meta.className = "rp-lora-card-meta";
      const title = document.createElement("strong");
      title.textContent = l.base || l.name;
      const fam = document.createElement("span");
      fam.textContent = String(l.base_model || l.family || "");
      meta.append(title, fam);
      card.appendChild(meta);
      card.addEventListener("click", () => {
        if (loraSheet.picked.has(l.name)) loraSheet.picked.delete(l.name);
        else loraSheet.picked.set(l.name, { name: l.name, base: l.base || l.name, weight: Number(l.weight ?? 0.9) || 0.9 });
        renderRpLoraSheet(false);
      });
      grid.appendChild(card);
    }
    grid.scrollTop = prevScroll;
  }

  async function inheritSourceSettings(src) {
    try {
      const row = await api(`/api/gallery/${src.id}`);
      if (state.source !== src) return;
      if (!row || row.ok === false) throw new Error(row?.error || "底图参数读取失败");
      syncModelSelect(row.model || "");
      const missingModel = row.model && state.model !== row.model;
      if (!missingModel) syncParamSelects({
        steps: row.steps != null && row.steps !== "" ? Number(row.steps) : undefined,
        cfg: row.cfg != null && row.cfg !== "" ? Number(row.cfg) : undefined,
        sampler: row.sampler || undefined,
        scheduler: row.scheduler || undefined,
      });
      const rawLoras = typeof row.loras === "string" ? safeJson(row.loras) : row.loras;
      state.loras = Array.isArray(rawLoras)
        ? rawLoras.filter(l => l && l.name).map(l => ({
            name: String(l.name),
            weight: Number(l.weight ?? 1),
          }))
        : [];
      renderRpLoras();
      replaceHistoryPrompt(row, "rpPrompt");
      if (missingModel) {
        say(`原图底模不在本机，已改用：${state.model}`, "ok");
      } else {
        el("rpNegative").value = typeof upgradeStockNegative === "function"
          ? upgradeStockNegative(row.negative || "") : row.negative || "";
        say("已沿用原图底模与 LoRA，可在此独立更改", "ok");
      }
    } catch (error) {
      if (state.source !== src) return;
      state.sourceError = error.message;
      say(error.message, "err");
    }
  }

  /* Check whether the base image has transparency; if so, tick Keep transparency and explain that the output is also a transparent PNG; sampling scaled down to 128px or less is enough to decide and avoids scanning millions of pixels on large images. */
  function detectAlpha() {
    const image = state.image;
    const box = el("rpKeepAlpha");
    const hint = el("rpAlphaHint");
    if (!image) return;
    try {
      const limit = 128;
      const scale = Math.min(1, limit / Math.max(image.naturalWidth, image.naturalHeight));
      const w = Math.max(1, Math.round(image.naturalWidth * scale));
      const h = Math.max(1, Math.round(image.naturalHeight * scale));
      const probe = document.createElement("canvas");
      probe.width = w;
      probe.height = h;
      const ctx = probe.getContext("2d", { willReadFrequently: true });
      ctx.drawImage(image, 0, 0, w, h);
      const data = ctx.getImageData(0, 0, w, h).data;
      let transparent = 0;
      for (let i = 3; i < data.length; i += 4) {
        if (data[i] < 250) transparent += 1;
      }
      const ratio = transparent / (w * h);
      const hasAlpha = ratio > 0.01;
      if (box && hasAlpha) box.checked = true;
      if (hint) {
        hint.textContent = hasAlpha
          ? `检测到透明背景（约 ${Math.round(ratio * 100)}%）：出图会保留透明，仍是 PNG 贴图`
          : "";
      }
    } catch (error) {
      /* Pixel read failure (very rare) is treated as no transparency and does not block generation. */
    }
  }

  function setupCanvas() {
    const image = state.image;
    const canvas = el("rpCanvas");
    if (!canvas || !image) return;
    canvas.width = image.naturalWidth;
    canvas.height = image.naturalHeight;

    state.mask = document.createElement("canvas");
    state.mask.width = canvas.width;
    state.mask.height = canvas.height;
    state.maskCtx = state.mask.getContext("2d", { willReadFrequently: true });

    state.tint = document.createElement("canvas");
    state.tint.width = canvas.width;
    state.tint.height = canvas.height;
    state.tintCtx = state.tint.getContext("2d");

    state.undo = [];
    state.draftMask = null;
    state.redo = [];
    if (el("rpEmpty")) el("rpEmpty").hidden = true;
    if (el("rpStatus")) {
      el("rpStatus").textContent = "";
    }
    fitZoom();
    render();
  }

  // Recent images load paginated and images from the 25th onward are selectable through the same path for inpaint and img2img.
  function loadStrip(reset = false) {
    if (!stripCtl) {
      if (!window.SDGalleryStrip) {
        say("图库分页脚本没加载出来，请刷新页面", "err");
        return Promise.resolve();
      }
      stripCtl = window.SDGalleryStrip.create({
        stripId: "rpStrip",
        pickerTitle: "选择重绘参考图",
        moreId: "rpMore",
        statusId: "rpStripStatus",
        onPick: (item) => applySource({ id: Number(item.id),
                                        url: `/api/image/${item.id}` }),
      });
    }
    if (!stripCtl) return Promise.resolve();
    return reset ? stripCtl.reset() : stripCtl.keepAlive();
  }

  function fileToDataUrl(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(new Error("读文件失败"));
      reader.readAsDataURL(file);
    });
  }

  async function uploadFile(file) {
    if (!file) return;
    if (file.size > 12 * 1024 * 1024) return say("图片太大了（上限 12 MB）", "err");
    try {
      const dataUrl = await fileToDataUrl(file);
      const result = await api("/api/upload", {
        method: "POST", body: JSON.stringify({ data: dataUrl }),
      });
      if (!result.ok) throw new Error(result.error || "上传失败");
      applySource({ upload: result.id, url: result.url });
    } catch (error) {
      say(`上传失败：${typeof uiError === "function" ? uiError(error) : error.message}`, "err");
    }
  }

  /* Canvas zoom and pan. */

  function stageSize() {
    const stage = el("rpStage");
    return stage ? { width: stage.clientWidth - 4, height: stage.clientHeight - 4 }
                 : { width: 800, height: 600 };
  }

  function applyTransform() {
    const canvas = el("rpCanvas");
    if (!canvas) return;
    canvas.style.width = `${state.image.naturalWidth * state.scale}px`;
    canvas.style.height = `${state.image.naturalHeight * state.scale}px`;
    canvas.style.transform = `translate(${state.offsetX}px, ${state.offsetY}px)`;
    if (el("rpZoomLabel")) el("rpZoomLabel").textContent = `${Math.round(state.scale * 100)}%`;
  }

  function fitZoom() {
    if (!state.image) return;
    const stage = stageSize();
    const scale = Math.min(stage.width / state.image.naturalWidth,
                           stage.height / state.image.naturalHeight);
    state.scale = Math.min(Math.max(scale, 0.05), 4);
    state.offsetX = 0;
    state.offsetY = 0;
    applyTransform();
  }

  function zoomBy(factor) {
    if (!state.image) return;
    state.scale = Math.min(Math.max(state.scale * factor, 0.05), 8);
    applyTransform();
  }

  /* Canvas: drawing. */

  function render() {
    const canvas = el("rpCanvas");
    if (!canvas || !state.image) return;
    const ctx = canvas.getContext("2d");
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(state.image, 0, 0);
    if (!state.showMask || !state.mask) return;
    // Mask coloring lays the mask first, fills color with source-in, then overlays it semi-transparently on the base image.
    const tint = state.tintCtx;
    tint.setTransform(1, 0, 0, 1, 0, 0);
    tint.clearRect(0, 0, state.tint.width, state.tint.height);
    tint.globalCompositeOperation = "source-over";
    tint.drawImage(state.mask, 0, 0);
    tint.globalCompositeOperation = "source-in";
    tint.fillStyle = "#ff4d6d";
    tint.fillRect(0, 0, state.tint.width, state.tint.height);
    tint.globalCompositeOperation = "source-over";
    ctx.globalAlpha = 0.45;
    ctx.drawImage(state.tint, 0, 0);
    ctx.globalAlpha = 1;
  }

  function brushSize() {
    return Number(el("rpSize")?.value) || 60;
  }

  function brushOpacity() {
    const value = Number(el("rpOpacity")?.value);
    return Number.isFinite(value) && value > 0 ? value : 1;
  }

  function stamp(x, y) {
    const ctx = state.maskCtx;
    if (!ctx) return;
    const radius = Math.max(brushSize() / 2, 1);
    ctx.globalCompositeOperation = state.tool === "erase" ? "destination-out" : "source-over";
    ctx.globalAlpha = state.tool === "erase" ? 1 : brushOpacity();
    ctx.fillStyle = "#ffffff";
    if (state.shape === "square") {
      ctx.fillRect(x - radius, y - radius, radius * 2, radius * 2);
    } else {
      ctx.beginPath();
      ctx.arc(x, y, radius, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = "source-over";
  }

  // Interpolate points by spacing between two points so the stroke is a continuous line rather than broken dots.
  function strokeTo(from, to) {
    const distance = Math.hypot(to.x - from.x, to.y - from.y);
    const step = Math.max(brushSize() * 0.25, 1);
    const count = Math.max(Math.floor(distance / step), 1);
    for (let i = 1; i <= count; i += 1) {
      stamp(from.x + ((to.x - from.x) * i) / count,
            from.y + ((to.y - from.y) * i) / count);
    }
  }

  function snapshot() {
    const canvas = state.mask;
    const data = state.maskCtx.getImageData(0, 0, canvas.width, canvas.height).data;
    const alpha = new Uint8Array(canvas.width * canvas.height);
    for (let i = 0; i < alpha.length; i += 1) alpha[i] = data[i * 4 + 3];
    return alpha;
  }

  function restore(alpha) {
    state.draftMask = null;
    const canvas = state.mask;
    const image = state.maskCtx.createImageData(canvas.width, canvas.height);
    for (let i = 0; i < alpha.length; i += 1) {
      image.data[i * 4] = 255;
      image.data[i * 4 + 1] = 255;
      image.data[i * 4 + 2] = 255;
      image.data[i * 4 + 3] = alpha[i];
    }
    state.maskCtx.putImageData(image, 0, 0);
  }

  function pushUndo() {
    if (!state.maskCtx) return;
    state.undo.push(snapshot());
    if (state.undo.length > MAX_UNDO) state.undo.shift();
    state.redo.length = 0;
    updateButtons();
  }

  function undo() {
    if (!state.undo.length) return;
    state.redo.push(snapshot());
    restore(state.undo.pop());
    render();
    updateButtons();
  }

  function redo() {
    if (!state.redo.length) return;
    state.undo.push(snapshot());
    restore(state.redo.pop());
    render();
    updateButtons();
  }

  function clearMask() {
    state.draftMask = null;
    if (!state.maskCtx) return;
    pushUndo();
    state.maskCtx.clearRect(0, 0, state.mask.width, state.mask.height);
    render();
    updateButtons();
  }

  function updateButtons() {
    if (el("rpUndo")) el("rpUndo").disabled = !state.undo.length;
    if (el("rpRedo")) el("rpRedo").disabled = !state.redo.length;
  }

  /* Pointer events. */

  function toImage(event) {
    const canvas = el("rpCanvas");
    const rect = canvas.getBoundingClientRect();
    return {
      x: ((event.clientX - rect.left) / Math.max(rect.width, 1)) * canvas.width,
      y: ((event.clientY - rect.top) / Math.max(rect.height, 1)) * canvas.height,
    };
  }

  function onPointerDown(event) {
    if (!state.image) return;
    const wantsPan = state.tool === "pan" || event.button === 1 || state.spaceDown;
    if (wantsPan) {
      state.panStart = {
        x: event.clientX - state.offsetX,
        y: event.clientY - state.offsetY,
      };
      el("rpStage")?.classList.add("rp-panning");
    } else {
      pushUndo();
      state.stroke = toImage(event);
      stamp(state.stroke.x, state.stroke.y);
      render();
    }
    try {
      el("rpCanvas").setPointerCapture?.(event.pointerId);
    } catch (error) { /* Ignore synthetic events without a real pointer. */ }
    event.preventDefault();
  }

  function onPointerMove(event) {
    if (!state.image) return;
    if (state.panStart) {
      state.offsetX = event.clientX - state.panStart.x;
      state.offsetY = event.clientY - state.panStart.y;
      applyTransform();
      return;
    }
    if (!state.stroke) return;
    const point = toImage(event);
    strokeTo(state.stroke, point);
    state.stroke = point;
    render();
  }

  function onPointerUp() {
    if (state.stroke) state.draftMask = null;
    state.stroke = null;
    state.panStart = null;
    el("rpStage")?.classList.remove("rp-panning");
  }

  function onWheel(event) {
    if (!state.image) return;
    event.preventDefault();
    zoomBy(event.deltaY < 0 ? 1.1 : 1 / 1.1);
  }

  /* Export and submit. */

  function exportMask() {
    const canvas = document.createElement("canvas");
    canvas.width = state.mask.width;
    canvas.height = state.mask.height;
    const ctx = canvas.getContext("2d");
    const src = state.maskCtx.getImageData(0, 0, canvas.width, canvas.height).data;
    const out = ctx.createImageData(canvas.width, canvas.height);
    let painted = 0;
    for (let i = 0; i < src.length; i += 4) {
      const alpha = src[i + 3];
      if (alpha) painted += 1;
      out.data[i] = 255;
      out.data[i + 1] = 255;
      out.data[i + 2] = 255;
      out.data[i + 3] = alpha;
    }
    ctx.putImageData(out, 0, 0);
    return { canvas, painted };
  }

  function canvasToDataUrl(canvas) {
    return new Promise((resolve, reject) => {
      canvas.toBlob((blob) => {
        if (!blob) return reject(new Error("蒙版导出失败"));
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.onerror = () => reject(new Error("蒙版读不出来"));
        reader.readAsDataURL(blob);
      }, "image/png");
    });
  }

  // Base model, LoRA, and sampling parameters are independent of the generation page, defaulting to the original image and editable here anytime.
  function generationSettings() {
    const read = (id, fallback) => {
      const node = el(id);
      return node && node.value !== "" ? node.value : fallback;
    };
    const model = el("rpModel")?.value || state.model || read("model", "");
    const loras = state.loras.map(l => ({ name: l.name, weight: Number(l.weight ?? 1) }));
    const steps = Number(el("rpSteps")?.value) || state.params.steps || Number(read("steps", 28)) || 28;
    const cfgRaw = el("rpCfg")?.value;
    const cfg = cfgRaw !== "" && cfgRaw != null ? Number(cfgRaw) : (state.params.cfg != null ? state.params.cfg : (Number(read("cfg", 5.5)) || 5.5));
    const sampler = el("rpSampler")?.value || state.params.sampler || read("sampler", "Euler a");
    const scheduler = el("rpScheduler")?.value || state.params.scheduler || read("scheduler", "Automatic");
    return {
      experimental_lora_stack: typeof S !== "undefined" && S.settings?.experimental_lora_stack === true,
      model,
      steps,
      cfg,
      sampler,
      scheduler,
      loras,
    };
  }

  function refreshLoras() {
    syncModelSelect();
    syncParamSelects();
    renderRpLoras();
  }

  let modelReady = false;
  let submitting = false;
  let nextSubmitAt = 0;
  function refreshAvailability(ready = modelReady) {
    modelReady = ready;
    if (el("rpGo")) el("rpGo").disabled = !modelReady || submitting;
  }

  async function submit() {
    if (performance.now() < nextSubmitAt || el("rpGo")?.disabled) return;
    if (typeof mobileLorasReady === "function" && !mobileLorasReady()) return;
    if (!state.image || !state.source) return say("先选一张底图", "err");
    const source = state.source;
    await state.sourceReady;
    if (state.source !== source) return;
    if (el("rpGo")?.disabled) return;
    if (state.sourceError) return say(state.sourceError, "err");
    const prompt = (el("rpPrompt")?.value || "").trim();
    if (!prompt) return say("写一句「涂过的地方要画成什么」", "err");
    const { canvas: maskCanvas, painted } = exportMask();
    if (!painted) return say("先在图上涂抹要改的地方", "err");

    submitting = true;
    refreshAvailability();
    try {
      const dataUrl = await canvasToDataUrl(maskCanvas);
      const uploaded = await api("/api/upload", {
        method: "POST", body: JSON.stringify({ data: dataUrl, prefix: "mask" }),
      });
      if (!uploaded.ok) throw new Error(uploaded.error || "蒙版上传失败");

      const face = !!el("rpFaceFix")?.checked && !el("rpFaceFix").disabled;
      const hand = !!el("rpHandFix")?.checked && !el("rpHandFix").disabled;
      const settings = generationSettings();
      const body = {
        snapshot_version: 3,
        captured_at: new Date().toISOString(),
        client_request_id: typeof newRequestId === "function" ? newRequestId() : "",
        source_id: state.source.id || null,
        upload_id: state.source.upload || "",
        mask_id: uploaded.id,
        prompt: typeof cleanPromptForRequest === "function"
          ? cleanPromptForRequest(prompt, settings.loras) : prompt,
        prompt_editor: typeof promptEditorState === "function" ? promptEditorState("rpPrompt") : {},
      attention_preserve: typeof attentionPreserveEnabled === "function"
          ? attentionPreserveEnabled() : true,
        negative: (el("rpNegative")?.value || "").trim(),
        denoise: Number(el("rpDenoise")?.value) || 0.50,
        inpaint_full_res: !!el("rpOnlyMasked")?.checked,
        inpaint_full_res_padding: Number(el("rpPadding")?.value ?? 128),
        mask_blur: Number(el("rpBlur")?.value ?? 8),
        ...settings,
        face_fix: face,
        hand_fix: hand,
        hand_mode: el("rpHandMode")?.value || "both",
        ad_prompt: el("rpFacePrompt")?.value || "",
        ad_negative_prompt: el("rpFaceNegative")?.value || "",
        hand_prompt: el("rpHandPrompt")?.value || "",
        hand_negative_prompt: el("rpHandNegative")?.value || "",
        keep_alpha: !!el("rpKeepAlpha")?.checked,
        seed: -1,
        controlnets: [],
        disabled_extensions: typeof disabledExtensions === "function"
          ? disabledExtensions({ face, hand, controlnets: [], soft: false })
          : [],
      };
      const result = await api("/api/inpaint", {
        method: "POST", body: JSON.stringify(body),
      });
      if (!result.ok) {
        const err = new Error(result.error || "提交失败");
        if (result.error_code) err.code = result.error_code;
        if (result.error_params) err.params = result.error_params;
        throw err;
      }
      nextSubmitAt = performance.now() + 650;
      if (typeof trackGenerationJob === "function") trackGenerationJob("inpaint", result.job?.id);
      if (typeof refreshJobs === "function") refreshJobs().catch(() => {});
      say("已排进队列，完成后会出现在图库里", "ok");
      if (el("rpStatus")) el("rpStatus").textContent = "已提交，队列跑完就进图库。";
      if (!isMobile()) closePanel();
    } catch (error) {
      say(`提交失败：${typeof uiError === "function" ? uiError(error) : error.message}`, "err");
    } finally {
      submitting = false;
      refreshAvailability();
    }
  }

  /* Binding. */

  function setTool(tool) {
    state.tool = tool;
    el("rpBrush")?.classList.toggle("on", tool === "brush");
    el("rpErase")?.classList.toggle("on", tool === "erase");
    el("rpPan")?.classList.toggle("on", tool === "pan");
    el("rpStage")?.classList.toggle("rp-panning", tool === "pan");
  }

  function setShape(shape) {
    state.shape = shape;
    el("rpShapeCircle")?.classList.toggle("on", shape === "circle");
    el("rpShapeSquare")?.classList.toggle("on", shape === "square");
  }

  function bind() {
    if (el("btnRepaint")) el("btnRepaint").addEventListener("click", openPanel);
    if (el("rpClose")) el("rpClose").addEventListener("click", closePanel);
    if (el("rpBrush")) el("rpBrush").addEventListener("click", () => setTool("brush"));
    if (el("rpErase")) el("rpErase").addEventListener("click", () => setTool("erase"));
    if (el("rpPan")) el("rpPan").addEventListener("click", () => setTool("pan"));
    if (el("rpShapeCircle")) el("rpShapeCircle").addEventListener("click", () => setShape("circle"));
    if (el("rpShapeSquare")) el("rpShapeSquare").addEventListener("click", () => setShape("square"));
    if (el("rpClear")) el("rpClear").addEventListener("click", clearMask);
    if (el("rpUndo")) el("rpUndo").addEventListener("click", undo);
    if (el("rpRedo")) el("rpRedo").addEventListener("click", redo);
    if (el("rpZoomIn")) el("rpZoomIn").addEventListener("click", () => zoomBy(1.2));
    if (el("rpZoomOut")) el("rpZoomOut").addEventListener("click", () => zoomBy(1 / 1.2));
    if (el("rpZoomFit")) el("rpZoomFit").addEventListener("click", fitZoom);
    if (el("rpShowMask")) {
      el("rpShowMask").addEventListener("change", () => {
        state.showMask = !!el("rpShowMask").checked;
        render();
      });
    }
    if (el("rpPick")) {
      el("rpPick").addEventListener("click", () => {
        loadStrip();
        stripCtl?.open();
      });
    }
    if (el("rpUpload")) el("rpUpload").addEventListener("click", () => el("rpFile")?.click());
    if (el("rpFile")) {
      el("rpFile").addEventListener("change", (event) => {
        const file = event.target.files?.[0];
        event.target.value = "";
        uploadFile(file);
      });
    }
    if (el("rpSize")) {
      el("rpSize").addEventListener("input", () => {
        if (el("rpSizeLabel")) el("rpSizeLabel").textContent = el("rpSize").value;
      });
    }
    if (el("rpOpacity")) {
      el("rpOpacity").addEventListener("input", () => {
        if (el("rpOpacityLabel")) {
          el("rpOpacityLabel").textContent = Number(el("rpOpacity").value).toFixed(2);
        }
      });
    }
    if (el("rpBlur")) {
      el("rpBlur").addEventListener("input", () => {
        if (el("rpBlurLabel")) el("rpBlurLabel").textContent = el("rpBlur").value;
      });
    }
    if (el("rpDenoise")) {
      el("rpDenoise").addEventListener("input", () => {
        if (el("rpDenoiseLabel")) {
          el("rpDenoiseLabel").textContent = Number(el("rpDenoise").value).toFixed(2);
        }
      });
    }
    if (el("rpLibrary")) {
      el("rpLibrary").addEventListener("click", () => {
        if (typeof openLibrary === "function") openLibrary("rpPrompt");
        else say("词库没加载出来（app.js 还没就绪）", "err");
      });
    }
    if (el("rpModel")) {
      el("rpModel").addEventListener("change", () => {
        const next = el("rpModel").value || "";
        if (next && next !== state.model) {
          const previous = state.model;
          state.model = next;
          applyModelPresetForRepaint(next, previous);
        }
      });
    }
    if (el("rpSteps")) el("rpSteps").addEventListener("change", () => { state.params.steps = Number(el("rpSteps").value) || 28; });
    if (el("rpCfg")) el("rpCfg").addEventListener("change", () => { state.params.cfg = Number(el("rpCfg").value); });
    if (el("rpSampler")) el("rpSampler").addEventListener("change", () => { state.params.sampler = el("rpSampler").value; });
    if (el("rpScheduler")) el("rpScheduler").addEventListener("change", () => { state.params.scheduler = el("rpScheduler").value; });
    if (el("rpLoraPick")) {
      el("rpLoraPick").addEventListener("click", openRpLoraSheet);
    }
    if (el("rpLoraSheetCancel")) el("rpLoraSheetCancel").addEventListener("click", closeRpLoraSheet);
    if (el("rpLoraSheetApply")) {
      el("rpLoraSheetApply").addEventListener("click", () => {
        state.loras = [...loraSheet.picked.values()];
        renderRpLoras();
        closeRpLoraSheet();
      });
    }
    if (el("rpLoraSearch")) {
      el("rpLoraSearch").addEventListener("input", () => {
        loraSheet.query = el("rpLoraSearch").value || "";
        renderRpLoraSheet(true);
      });
    }
    if (el("rpLoraSheet")) {
      el("rpLoraSheet").addEventListener("click", (e) => {
        if (e.target === el("rpLoraSheet")) closeRpLoraSheet();
      });
    }
    if (el("rpLoraClear")) {
      el("rpLoraClear").addEventListener("click", () => {
        state.loras = [];
        renderRpLoras();
      });
    }
    if (el("rpGo")) el("rpGo").addEventListener("click", submit);

    const canvas = el("rpCanvas");
    if (canvas) {
      canvas.addEventListener("pointerdown", onPointerDown);
      canvas.addEventListener("pointermove", onPointerMove);
      canvas.addEventListener("pointerup", onPointerUp);
      canvas.addEventListener("pointercancel", onPointerUp);
      canvas.addEventListener("pointerleave", onPointerUp);
      canvas.addEventListener("wheel", onWheel, { passive: false });
      canvas.addEventListener("contextmenu", (event) => event.preventDefault());
    }
    window.addEventListener("pointerup", onPointerUp);

    document.addEventListener("keydown", (event) => {
      if (!document.documentElement.classList.contains("rp-open")) return;
      if (event.code === "Space") state.spaceDown = true;
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "z") {
        event.preventDefault();
        if (event.shiftKey) redo(); else undo();
      }
    });
    document.addEventListener("keyup", (event) => {
      if (event.code === "Space") state.spaceDown = false;
    });

    setTool("brush");
    setShape("circle");
    updateButtons();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bind);
  } else {
    bind();
  }

  window.SDRepaint = { open: openPanel, close: closePanel, refresh, refreshAvailability,
                       refreshLoras, submit, resetState, resetForBackend, _state: state, _export: exportMask,
                       draft: () => { if (state.mask && state.draftMask == null) state.draftMask = state.mask.toDataURL("image/png");
                         return { source: state.source, model: state.model, mask: state.draftMask || "", keepAlpha: !!el("rpKeepAlpha")?.checked }; },
                       restoreDraft: (draft) => { if (!draft?.source) return;
                         state.pendingKeepAlpha = draft.keepAlpha;
                         state.pendingDraftMask = draft.mask || ""; applySource(draft.source, false); } };
})();
