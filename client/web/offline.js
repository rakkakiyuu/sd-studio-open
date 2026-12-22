/* APK local mode provides the native API gateway, persistent drafts, and local image viewer entry, and is not enabled in desktop browsers. */
(function () {
  "use strict";
  const shell = window.SDShell;
  if (!shell || typeof shell.localVersion !== "function" || shell.localVersion() < 1) return;
  document.documentElement.classList.add("local-shell");
  const originalFetch = window.fetch.bind(window);
  const pending = new Map();
  const session = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
  const scope = shell.scope();
  const key = `sd-draft-v1:${scope}`;
  const resetKey = `${key}:reset`;
  let counter = 0, ready = false, restoring = false, saveTimer, reloadTimer;
  let lastCount = -1, previousConnected = false, pendingLoras = [];
  let editRevision = 0;
  let backendKey = "";
  for (const event of ["input", "change", "click"]) {
    document.addEventListener(event, () => { ++editRevision; }, true);
  }
  let currentState = {}, computerPower = null;

  function encode(bytes) {
    let text = "";
    for (let i = 0; i < bytes.length; i += 32768) text += String.fromCharCode(...bytes.subarray(i, i + 32768));
    return btoa(text);
  }
  window.SDLocalResolve = (id, status, type, data) => {
    const request = pending.get(id);
    if (!request) return;
    pending.delete(id); clearTimeout(request.timer); request.cleanup();
    try {
      const raw = atob(data), bytes = new Uint8Array(raw.length);
      for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
      const body = [204, 205, 304].includes(status) ? null : bytes;
      request.resolve(new Response(body, { status, headers: { "Content-Type": type } }));
    } catch (error) {
      request.reject(error);
    }
  };
  window.fetch = async (input, options = {}) => {
    const url = new URL(typeof input === "string" || input instanceof URL ? input : input.url, location.href);
    if (url.origin !== location.origin || !/^\/(api|uploads)\//.test(url.pathname)) return originalFetch(input, options);
    const request = new Request(input instanceof Request ? input : url, options);
    const signal = options.signal || request.signal;
    if (signal?.aborted) throw new DOMException("请求已取消", "AbortError");
    const body = request.method === "GET" || request.method === "HEAD" ? new Uint8Array() : new Uint8Array(await request.arrayBuffer());
    if (signal?.aborted) throw new DOMException("请求已取消", "AbortError");
    return new Promise((resolve, reject) => {
      const id = `r${session}-${++counter}`;
      const catalog = url.pathname === "/api/online/models";
      const cancel = (error) => {
        const saved = pending.get(id);
        if (!saved) return;
        pending.delete(id);
        clearTimeout(saved.timer);
        saved.cleanup();
        reject(error);
        if (catalog) {
          try { shell.cancelCatalog?.(id); } catch { /* Old shells still ignore late responses. */ }
        }
      };
      const abort = () => cancel(new DOMException("请求已取消", "AbortError"));
      const cleanup = () => signal?.removeEventListener("abort", abort);
      const timer = setTimeout(() => cancel(new Error("请求超时，草稿已保存在手机")), catalog ? 75000 : 45000);
      pending.set(id, { resolve, reject, timer, cleanup });
      signal?.addEventListener("abort", abort, { once: true });
      try { shell.request(id, request.method, url.pathname + url.search, encode(body)); }
      catch (error) { pending.delete(id); clearTimeout(timer); cleanup(); reject(error); }
    });
  };

  function fields() {
    const result = {};
    for (const node of document.querySelectorAll("input[id],textarea[id],select[id]")) {
      if (node.type === "file" || !/^(prompt|negative|model|width|height|steps|cfg|sampler|scheduler|seed|batchCount|directFinish|faceFix|handFix|attnPreserve|i2i(Prompt|Negative|Denoise|KeepAlpha|FaceFix|HandFix)|rp(Prompt|Negative|Denoise|KeepAlpha|FaceFix|HandFix|MaskBlur|Padding|InpaintFullRes))$/.test(node.id)) continue;
      result[node.id] = node.type === "checkbox" ? { checked: node.checked } : { value: node.value };
    }
    return result;
  }
  function snapshot() {
    const state = typeof S === "undefined" ? {} : S;
    const loras = state.loras?.length ? state.loras.map(({ base, name, weight, unet_weight, te_weight, group, active, selected, stack }) => ({ base, name, weight, unet_weight, te_weight, group, active, selected, stack })) : pendingLoras;
    const editors = {};
    if (typeof promptEditorState === "function") for (const target of ["prompt", "i2iPrompt", "rpPrompt"]) editors[target] = promptEditorState(target);
    return { version: 3, scope, backend: backendKey || currentState.backend || "",
      fields: fields(), loras, controls: state.controlnets || [], editors,
      autoTriggers: state.autoTriggers || {}, i2i: window.SDI2I?.draft?.(), repaint: window.SDRepaint?.draft?.() };
  }
  let dbPromise;
  function database() {
    if (!dbPromise) dbPromise = new Promise((resolve, reject) => {
      const request = indexedDB.open("sd-offline-drafts", 1);
      request.onupgradeneeded = () => request.result.createObjectStore("drafts");
      request.onsuccess = () => resolve(request.result); request.onerror = () => reject(request.error);
    });
    return dbPromise;
  }
  async function readDraft() {
    try { if (localStorage.getItem(resetKey) === "1") return null; } catch { /* If storage is unavailable, keep trying IndexedDB. */ }
    try {
      const db = await database();
      const value = await new Promise((resolve, reject) => { const request = db.transaction("drafts").objectStore("drafts").get(key);
        request.onsuccess = () => resolve(request.result); request.onerror = () => reject(request.error); });
      if (value) return value;
    } catch { /* The small draft copy remains usable. */ }
    try { return JSON.parse(localStorage.getItem(key) || "null"); } catch { return null; }
  }
  async function saveDraft() {
    if (!ready || restoring) return;
    const value = snapshot();
    try { localStorage.setItem(key, JSON.stringify({ ...value, repaint: value.repaint ? { ...value.repaint, mask: "" } : null })); } catch { /* IndexedDB saves the full draft. */ }
    try { const db = await database(); await new Promise((resolve, reject) => {
      const transaction = db.transaction("drafts", "readwrite"); transaction.objectStore("drafts").put(value, key);
      transaction.oncomplete = resolve; transaction.onerror = () => reject(transaction.error);
    });
      try { localStorage.removeItem(resetKey); } catch { /* Does not affect saved new drafts. */ }
    } catch { /* Keep a small draft copy when local storage is full. */ }
  }
  function restoreState(value, sources = true) {
    if (!value || value.scope !== scope) return;
    const savedBackend = String(value.backend || "");
    const currentBackend = String(backendKey || currentState.backend || "");
    const resetEditors = sources && (!savedBackend || (currentBackend && savedBackend !== currentBackend));
    restoring = true;
    try {
      applyDraft(value, sources, resetEditors);
    } finally {
      restoring = false;
    }
  }
  function applyDraft(value, sources, resetEditors) {
    const model = document.getElementById("model");
    const savedModel = value.fields?.model?.value;
    if (model && savedModel && [...(model.options || [])].some(option => !option.disabled && option.value === savedModel)) {
      model.value = savedModel;
    }
    const unavailable = savedModel && savedModel !== model?.value;
    if (model?.value && typeof S !== "undefined" && S.modelName !== model.value && typeof onModelChange === "function") {
      onModelChange();
    } else if (typeof applyModelNegativeDefaults === "function") applyModelNegativeDefaults();
    for (const [id, field] of Object.entries(value.fields || {})) {
      // Global settings are owned by the settings endpoint, so old drafts must not overwrite only the appearance checkboxes.
      if (id === "autoTriggers" || id === "attnPreserve" || id === "model") continue;
      if (resetEditors && /^(i2i|rp)/.test(id)) continue;
      if (id === "rpNegative" && value.repaint?.model && value.repaint.model !== document.getElementById("rpModel")?.value) continue;
      if (unavailable && ["negative", "i2iNegative", "steps", "cfg", "sampler", "scheduler"].includes(id)) continue;
      const node = document.getElementById(id); if (!node) continue;
      if ("checked" in field) node.checked = field.checked;
      else if (node.tagName !== "SELECT" || field.value) {
        const neg = ["negative", "i2iNegative", "rpNegative"].includes(id);
        let restored = field.value;
        if (neg && value.version < 3 && typeof upgradeLegacyNegativePreset === "function") {
          restored = upgradeLegacyNegativePreset(restored);
        }
        if (neg && typeof upgradeStockNegative === "function") restored = upgradeStockNegative(restored);
        if (id === "cfg" && Number(restored) === 1 && typeof modelRecommendedParameters === "function"
            && typeof upgradeStockNegative === "function" && value.fields?.negative?.value
            && upgradeStockNegative(value.fields.negative.value) !== value.fields.negative.value) {
          const preset = modelRecommendedParameters(savedModel);
          if (preset.source === "rule" && preset.variant === "anima-turbo") restored = preset.cfg;
        }
        node.value = restored;
        if (id === "directFinish") {
          if (typeof selectQualityTag === "function") selectQualityTag(node.value);
          else if (![...node.options].some(option => option.value === node.value)) node.value = "off";
          node.dispatchEvent(new Event("change"));
        }
      }
    }
    if (typeof S !== "undefined") {
      const attention = document.getElementById("attnPreserve");
      if (attention) attention.checked = S.settings?.attention_preserve !== false;
      pendingLoras = value.loras || [];
      for (const lora of S.loras || []) {
        const saved = pendingLoras.find(item => (item.base || item.name) === (lora.base || lora.name));
        if (saved) {
          Object.assign(lora, saved);
          lora.active = !!(lora.selected && lora.in_webui);
        }
      }
      S.controlnets = value.controls || []; S.autoTriggers = value.autoTriggers || {};
      if (typeof drawLoras === "function") drawLoras();
      if (typeof renderControlNet === "function") renderControlNet();
      if (typeof restorePromptEditor === "function") for (const [target, editor] of Object.entries(value.editors || {})) restorePromptEditor({ prompt_editor: editor }, target);
      if (typeof renderPromptProvenance === "function") for (const target of ["prompt", "i2iPrompt", "rpPrompt"]) renderPromptProvenance(target);
      if (typeof markActiveSize === "function") markActiveSize();
    }
    if (sources) {
      if (resetEditors) {
        window.SDI2I?.resetForBackend?.();
        window.SDRepaint?.resetForBackend?.();
      } else {
        window.SDI2I?.restoreDraft?.(value.i2i, value.fields?.i2iDenoise?.value);
        window.SDRepaint?.restoreDraft?.(value.repaint);
      }
    }
    for (const prefix of ["i2i", "rp"]) {
      const slider=document.getElementById(prefix+"Denoise"), label=document.getElementById(prefix+"DenoiseLabel");
      if (slider && label) label.textContent=Number(slider.value).toFixed(2);
    }
  }
  function badgeText(state, power) {
    if (!state.connected) return "离线";
    if (power?.ac === 1) return "已接电源";
    if (power?.ac === 0 && typeof power.battery_percent === "number"
        && power.battery_percent >= 0 && power.battery_percent <= 100) {
      return `电量 ${power.battery_percent}%`;
    }
    return "电源未知";
  }
  function badge() {
    const node = document.getElementById("localGalleryState"); if (!node) return;
    const state = currentState;
    node.textContent = badgeText(state, computerPower);
    node.classList.toggle("online", !!state.connected);
    node.title = state.message || "电脑连接与供电状态";
  }
  function updateGalleryCacheSetting() {
    if (typeof shell.setGalleryCacheEnabled !== "function") return;
    const toggle = document.getElementById("galleryCacheEnabled");
    if (!toggle) return;
    toggle.checked = currentState.galleryCacheEnabled !== false;
    const note = document.getElementById("galleryCacheNote");
    note.textContent = currentState.galleryCachePending ? "连接电脑后开始缓存新图片" : "已缓存的图片保留";
  }
  function refreshConnectedResources() {
    if (typeof loadResources !== "function") return;
    const draft = snapshot(), revision = editRevision;
    const applyToken = typeof S === "undefined" ? null : S.loraApplyToken;
    loadResources(true).then(() => {
      // During a disk scan, the base model, LoRA, or reused image may already have changed.
      if (revision !== editRevision || (typeof S !== "undefined" && applyToken !== S.loraApplyToken)) return;
      restoreState(draft, false);
      if (typeof syncAllPromptTriggers === "function") syncAllPromptTriggers();
    }).catch(() => {});
  }
  window.SDLocalNativeStatus = state => {
    const nextBackend = String(state.backend || "");
    if (backendKey && nextBackend && backendKey !== nextBackend) {
      window.SDI2I?.resetForBackend?.();
      window.SDRepaint?.resetForBackend?.();
      if (typeof toast === "function") toast("已切换电脑后端，图生图和局部重绘草稿已清空");
      if (ready) setTimeout(saveDraft, 0);
    }
    if (nextBackend) backendKey = nextBackend;
    if (!state.connected || !previousConnected) computerPower = null;
    currentState = state; badge(); updateGalleryCacheSetting();
    if (state.priorityImageReady) {
      clearTimeout(reloadTimer);
      reloadTimer = null;
      lastCount = state.count;
      if (typeof loadGallery === "function") loadGallery(true, true).catch(() => {});
      if (typeof refreshJobs === "function") refreshJobs();
    }
    if (lastCount !== state.count && !state.galleryOperation) {
      const firstStatus = lastCount < 0;
      lastCount = state.count;
      // The first state is the count baseline; the initial gallery request already read the same cache, so do not reread the full page after the user starts scrolling.
      const initiallyEmpty = typeof S !== "undefined" && S.gallery.loaded && !S.gallery.total && state.count > 0;
      if ((!firstStatus || initiallyEmpty) && !reloadTimer) reloadTimer = setTimeout(() => {
        reloadTimer = null;
        if (typeof loadGallery === "function") loadGallery(true, true).catch(() => {});
      }, 800);
    }
    if (ready && state.connected && !previousConnected) refreshConnectedResources();
    const changed = !!state.connected !== previousConnected;
    previousConnected = !!state.connected;
    if (changed) window.dispatchEvent(new Event(previousConnected ? "online" : "offline"));
  };
  window.SDLocal = {
    active: true, scope, saveDraft,
    async resetDraft() {
      // Stop the delayed save first so pagehide does not write the old draft back.
      ready = false; ++editRevision; pendingLoras = [];
      clearTimeout(saveTimer); clearTimeout(reloadTimer);
      try { localStorage.setItem(resetKey, "1"); localStorage.removeItem(key); } catch { /* Continue clearing IndexedDB. */ }
      try {
        const db = await database();
        await new Promise((resolve, reject) => {
          const tx = db.transaction("drafts", "readwrite");
          tx.objectStore("drafts").delete(key);
          tx.oncomplete = resolve; tx.onerror = () => reject(tx.error);
        });
      } catch { /* A refresh marker prevents old IndexedDB drafts from reviving and is cleared after the next successful new draft save. */ }
    },
    get connected() { return !!currentState.connected; },
    updateComputerStatus(status) {
      computerPower = status?.local?.connected === false ? null : status?.guard?.snapshot?.power || null;
      badge();
    },
    async restoreDraft() {
      // Each restart or refresh discards generation parameters, LoRAs, reference images, and inpaint drafts from the previous session; reconnect within the same session still preserves unsubmitted edits via refreshConnectedResources().
      await window.SDLocal.resetDraft();
      ready = true; badge();
      if (currentState.connected) refreshConnectedResources();
    },
    syncSoon() { shell.sync(); },
    openViewer(id, sequence) { return !!shell.viewImage(Number(id), JSON.stringify(sequence || [id])); },
    resumeViewer(id) { shell.resumeViewer?.(Number(id)); },
    discardViewer() { shell.discardViewer?.(); },
  };
  function bind() {
    if (typeof shell.setGalleryCacheEnabled === "function") {
      const toggle = document.getElementById("galleryCacheEnabled");
      if (toggle) {
        document.getElementById("galleryCacheRow").hidden = false;
        document.getElementById("galleryCacheNote").hidden = false;
        toggle.addEventListener("change", () => shell.setGalleryCacheEnabled(toggle.checked));
        updateGalleryCacheSetting();
      }
    }
    const header = document.querySelector(".studio-mobile-header");
    if (header) { const button = document.createElement("button"); button.id = "localGalleryState"; button.className = "local-state";
      button.type = "button"; button.addEventListener("click", () => shell.manageLocal()); header.append(button); }
    try { window.SDLocalNativeStatus(JSON.parse(shell.localStatus())); } catch { badge(); }
    const queue = () => { clearTimeout(saveTimer); saveTimer = setTimeout(saveDraft, 350); };
    for (const event of ["input", "change", "click", "pointerup"]) document.addEventListener(event, queue);
    document.addEventListener("visibilitychange", () => { if (document.hidden) saveDraft(); });
    window.addEventListener("pagehide", saveDraft);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bind); else bind();
})();
