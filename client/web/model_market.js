/* Civitai base model marketplace handles only base search, download, and local base switching; external LoRA navigation continues using existing local and online LoRA libraries. */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[ch]));
  const ui = (text) => window.SDLanguage?.t?.(text) || text;
  const uiText = (text, fields = {}) => {
    const label = ui(text);
    return typeof label === "string"
      ? label.replace(/\{(\w+)\}/g, (token, key) => Object.hasOwn(fields, key) ? String(fields[key]) : token)
      : label;
  };
  const state = {
    items: [],
    filters: null,
    cursor: "",
    request: null,
    token: 0,
    loading: false,
    loaded: false,
    failed: false,
    active: false,
  };
  let autoFillFrame = 0;

  function updateDisconnectedWatermark() {
    const mark = $("modelMarketWatermark");
    if (!mark) return;
    const show = !state.items.length
      && (!onlineCatalogAvailable() || state.failed || (!state.loading && !state.loaded));
    mark.hidden = !show;
  }

  function toastSafe(message, kind = "") {
    if (typeof toast === "function") toast(message, kind);
  }

  function formatSize(bytes) {
    const value = Number(bytes || 0);
    if (!Number.isFinite(value) || value <= 0) return ui("大小未知");
    if (value >= 1024 ** 3) return `${(value / 1024 ** 3).toFixed(2)} GB`;
    return `${(value / 1024 ** 2).toFixed(1)} MB`;
  }

  function activeModel() {
    return $("model")?.value || "";
  }

  function renderInstalled() {
    const box = $("installedModelList");
    if (!box) return;
    const checkpoints = S.resources?.checkpoints || [];
    const current = activeModel();
    const byName = new Map();
    let unavailable = 0;
    for (const model of checkpoints) {
      if (!byName.has(model.name)) byName.set(model.name, model);
      if (model.supported === false) unavailable++;
    }
    $("installedModelHint").textContent = checkpoints.length
      ? uiText("{count} 个本机底模{unavailable}", {
        count: checkpoints.length,
        unavailable: unavailable
          ? ` · ${uiText("{count} 个当前工作流不支持", {count: unavailable})}` : "",
      })
      : ui("没有找到本机底模");
    box.innerHTML = checkpoints.length ? checkpoints.map((model) => {
      const name = model.name || model.title || "";
      const on = name === current;
      return `<button type="button" class="installed-model ${on ? "on" : ""}" data-installed-model="${esc(name)}">
        <span class="installed-model-mark">${on ? "✓" : "◇"}</span>
        <span class="installed-model-copy"><strong>${esc(model.title || name)}</strong>
          <small>${esc(model.filename || name)} · ${esc(String(model.size_gb || "?"))} GB</small></span>
        <span class="installed-model-state">${on ? ui("当前使用") : ui("使用")}</span>
      </button>`;
    }).join("") : `<p class="hint">${ui("先在设置里配置底模目录，或从下方 Civitai 下载。")}</p>`;
    box.querySelectorAll("[data-installed-model]").forEach((button) => {
      const model = byName.get(button.dataset.installedModel);
      if (model?.supported === false) {
        button.classList.add("unsupported");
        button.setAttribute("aria-disabled", "true");
        const state = button.querySelector(".installed-model-state");
        if (state) state.textContent = ui("当前工作流不支持");
      }
      button.addEventListener("click", () => {
        if (model?.supported === false) {
          window.SDModelPicker?.open?.(button.dataset.installedModel);
          return;
        }
        const select = $("model");
        if (!select) return;
        select.value = button.dataset.installedModel;
        select.dispatchEvent(new Event("change", {bubbles: true}));
        toastSafe(`${ui("已切换到")} ${button.dataset.installedModel}`, "ok");
      });
    });
    box.querySelectorAll("[data-delete-model]").forEach(button => {
      button.onclick = () => window.SDModelPicker?.delete(button.dataset.deleteModel, button);
    });
  }

  function applyVersion(item, versionId) {
    const version = (item.versions || []).find((row) => String(row.id) === String(versionId))
      || (item.versions || [])[0];
    if (!version) return item;
    return {
      ...item,
      version_id: version.id,
      version: version.name,
      version_name: version.name,
      paid: !!version.paid,
      base: version.base,
      family: version.family,
      thumb: version.thumb || item.thumb,
      preview_urls: version.preview_urls?.length ? version.preview_urls : item.preview_urls,
      file_size: version.file_size,
      trained_words: version.trained_words || [],
      version_description: version.description || "",
    };
  }

  function modelPage(item) {
    if (!item?.page) return "";
    const base = String(item.page).split("?")[0];
    return item.version_id ? `${base}?modelVersionId=${encodeURIComponent(item.version_id)}` : base;
  }

  function cardHtml(item, index) {
    const versions = item.versions || [];
    const previews = (item.preview_urls?.length ? item.preview_urls : [item.thumb]).filter(Boolean)
      .map(url => `/api/online/cover?url=${encodeURIComponent(url)}`);
    const cover = previews.length
      ? `<img data-online-cover="${previews[0]}" data-online-previews="${esc(JSON.stringify(previews))}" decoding="async" alt="${esc(item.name)}" hidden><button type="button" class="cover-retry ghost small" hidden>${ui("重试封面")}</button>`
      : "";
    const picker = versions.length > 1
      ? `<select class="oc-version" data-model-version="${index}" aria-label="${ui("选择模型版本")}">${versions.map((version) =>
          `<option value="${esc(version.id)}" ${String(version.id) === String(item.version_id) ? "selected" : ""}>${esc(version.name || version.base || version.id)} · ${esc(version.base || "")}${version.paid ? " · " + ui("付费") : ""}</option>`
        ).join("")}</select>`
      : '<span class="oc-version-placeholder" aria-hidden="true"></span>';
    const name = esc(item.name || ui("未命名模型"));
    return `<article class="lora-card online-card" data-model-index="${index}">
      <div class="thumb"><span class="cover-fallback">${esc((item.name || "SD").slice(0, 1))}</span>${cover}</div>
      <div class="lc-body">
        <div class="lc-name" title="${name}">${name}</div>
        <div class="oc-meta">${item.paid ? `<span class="paid-badge">${ui("付费")}</span>` : ""}<span class="badge-fam">${esc(item.base || item.family || "SD")}</span>
          <span>${ui("底模")}</span><span>${formatSize(item.file_size)}</span></div>
        ${picker}
        <button class="accent small oc-download" type="button" data-model-download="${index}" ${item.version_id ? "" : "disabled"}>${ui("下载")}</button>
        <details class="oc-details"><summary>${ui("详情")}</summary>
          <div class="oc-meta"><span class="src-chip">${esc(item.source_host || "Civitai")}</span> · ↓ ${Number(item.downloads || 0).toLocaleString()}</div>
          ${modelPage(item) ? `<a href="${esc(modelPage(item))}" target="_blank" rel="noopener noreferrer">${ui("打开网页")}</a>` : ""}
        </details>
      </div>
    </article>`;
  }

  function bindCards(cards) {
    cards.forEach((card) => {
      card.querySelectorAll("[data-model-version]").forEach((select) => {
        select.addEventListener("change", () => {
          const index = Number(select.dataset.modelVersion);
          state.items[index] = applyVersion(state.items[index], select.value);
          renderResults(false, {replaceIndex:index});
        });
      });
      card.querySelectorAll("[data-model-download]").forEach((button) => {
        button.addEventListener("click", () => download(Number(button.dataset.modelDownload), button));
      });
    });
  }

  function renderResults(reset = true, options = {}) {
    const grid = $("modelMarketGrid");
    if (!grid) return;
    if (!state.items.length) {
      grid.innerHTML = state.active && state.loaded && !state.failed && onlineCatalogAvailable()
        ? searchEmptyHtml() : "";
      window.SDOnlineCovers?.clear(grid);
    } else {
      const replaceIndex = Number.isInteger(options.replaceIndex) ? options.replaceIndex : -1;
      const targets = [];
      if (!reset) {
        if (replaceIndex >= 0 && state.items[replaceIndex]) {
          targets.push({item: state.items[replaceIndex], index: replaceIndex});
        } else {
          const rendered = new Set([...grid.querySelectorAll(".online-card")]
            .map(card => Number(card.dataset.modelIndex)));
          state.items.forEach((item, index) => {
            if (!rendered.has(index)) targets.push({item, index});
          });
        }
      }
      let cards = [];
      if (reset) {
        grid.innerHTML = state.items.map(cardHtml).join("");
        cards = [...grid.querySelectorAll(".online-card")];
      } else if (targets.length) {
        grid.querySelector(".online-empty")?.remove();
        const template = document.createElement("template");
        template.innerHTML = targets.map(({item, index}) => cardHtml(item, index)).join("");
        cards = [...template.content.children];
        if (replaceIndex >= 0) {
          const old = grid.querySelector(`.online-card[data-model-index="${replaceIndex}"]`);
          if (old) old.replaceWith(template.content);
          else grid.append(template.content);
        } else {
          grid.append(template.content);
        }
      }
      bindCards(cards);
      if (state.active) {
        window.SDOnlineCovers?.mount(grid, {append: !reset, elements: cards});
      }
    }
    $("modelMarketHint").textContent = !onlineCatalogAvailable() ? ui("在线目录未连接") : state.items.length
      ? `${state.items.length} ${ui("个结果")}${state.cursor ? ` · ${ui("还有更多")}` : ""}`
      : (reset && state.active ? ui("没有结果") : "");
    if (state.retry && state.cursor) catalogRetry(grid, () => search(false));
    else if (state.autoPaused && state.cursor) catalogRetry(grid, () => search(false), "加载更多");
    updateDisconnectedWatermark();
    scheduleAutoFill();
  }

  function scrollHost() {
    const page = $("modelsPage"), grid = $("modelMarketGrid");
    if (page && page.scrollHeight > page.clientHeight + 2) return page;
    return grid || page;
  }

  function atLoadThreshold() {
    const host = scrollHost();
    if (!host) return false;
    return host.scrollHeight - host.scrollTop - host.clientHeight <= 180;
  }

  function scheduleAutoFill() {
    cancelAnimationFrame(autoFillFrame);
    autoFillFrame = requestAnimationFrame(() => {
      const grid = $("modelMarketGrid"), host = scrollHost();
      if (!state.active || state.retry || state.autoPaused || !state.cursor || state.loading || !grid || !host || grid.offsetParent === null) return;
      // Keep filling when the first screen is not full and when scrolling near the bottom.
      if (host.scrollHeight <= host.clientHeight + 180 || atLoadThreshold()) search(false);
    });
  }

  async function search(reset = true) {
    if (!onlineCatalogAvailable()) {
      state.failed = false;
      state.loaded = false;
      $("modelMarketHint").textContent = ui("在线目录未连接");
      if (reset) renderResults(true);
      else updateDisconnectedWatermark();
      return;
    }
    if (!reset && (!state.filters || !state.cursor || state.loading)) return;
    const filters = reset ? {query: $("modelMarketQuery").value.trim(), type: "Checkpoint",
      hide_paid: !!$("modelMarketHidePaid")?.checked, source: $("modelMarketSource").value || "civitai.com", base: $("modelMarketBase").value || ""} : state.filters;
    if (reset && state.loading && !state.cursor && JSON.stringify(filters) === JSON.stringify(state.filters)) return;
    state.filters = filters;
    state.request?.abort();
    const controller = new AbortController();
    state.request = controller;
    const token = ++state.token;
    state.loading = true;
    state.retry = false;
    if (reset) {
      state.loaded = false;
      state.failed = false;
      state.seen = new Set();
      state.autoPaused = false;
    } else $("modelMarketHint").textContent = ui("加载中…");
    if (reset) {
      state.items = [];
      state.cursor = "";
      const grid = $("modelMarketGrid");
      window.SDOnlineCovers?.clear(grid);
      grid.replaceChildren();
      grid.scrollTop = 0;
      if ($("modelsPage")) $("modelsPage").scrollTop = 0;
      $("btnModelMarketSearch").disabled = true;
      $("modelMarketSourceLabel").textContent = state.filters.source;
      $("modelMarketHint").textContent = ui(state.filters.query ? "搜索中…" : "正在加载推荐…");
      updateDisconnectedWatermark();
    }
    try {
      const result = await fetchOnlineCatalog({...state.filters, cursor: reset ? "" : state.cursor}, controller.signal);
      if (token !== state.token) return;
      const incoming = result.items.filter((item) => item.type === "Checkpoint")
        .map((item) => applyVersion(item, item.version_id));
      const previousCount = state.items.length;
      state.items = mergeCatalogItems(state.items, incoming);
      state.cursor = nextCatalogCursor(state.seen, state.cursor, result.next_cursor);
      state.autoPaused = !reset && state.items.length === previousCount && Boolean(state.cursor);
      state.loaded = true;
      state.failed = false;
      renderResults(reset);
    } catch (error) {
      if (error.name === "AbortError") return;
      if (token === state.token) {
        if (reset) {
          state.loaded = false;
          state.failed = true;
          renderResults(true);
        }
        $("modelMarketHint").textContent = error.retryAfter ? error.message : ui("搜索未完成");
        if (!reset) {
          state.retry = true;
          catalogRetry($("modelMarketGrid"), () => search(false));
        }
        if (reset) $("modelMarketGrid").innerHTML = `<p class="hint online-empty">${esc(ui(error.message))}</p>`;
        updateDisconnectedWatermark();
      }
    } finally {
      if (token === state.token) {
        state.loading = false;
        state.request = null;
        $("btnModelMarketSearch").disabled = false;
        updateDisconnectedWatermark();
      }
    }
  }

  async function download(index, button) {
    const item = state.items[index];
    if (!item || !item.version_id) return;
    const original = button.textContent;
    button.disabled = true;
    button.textContent = ui("开始…");
    try {
      const result = await api("/api/online/download", {
        method: "POST",
        body: JSON.stringify({
          version_id: item.version_id,
          kind: "Checkpoint",
          name: item.name,
          base: item.base,
          page: modelPage(item),
          query: state.query,
          description: item.version_description || "",
          model_description: item.model_description || "",
          model_id: item.model_id || item.id,
          version_name: item.version_name,
          source_host: item.source_host || state.source,
          thumb: item.thumb,
          preview_urls: item.preview_urls,
        }),
      });
      if (!result.ok) throw new Error(result.error || ui("下载失败"));
      toastSafe(`${ui("开始下载")}：${item.name}`, "ok");
      if (typeof startDownloadPolling === "function") startDownloadPolling();
      else if (typeof pollDownloads === "function") pollDownloads();
    } catch (error) {
      toastSafe(uiError(error), "err");
    } finally {
      button.disabled = false;
      button.textContent = original;
    }
  }

  function bind() {
    if (!$("modelsPage")) return;
    $("btnModelMarketSearch").addEventListener("click", () => search(true));
    $("modelMarketQuery").addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.isComposing && !event.repeat) {
        event.preventDefault();
        search(true);
      }
    });
    const onScroll = () => {
      if (atLoadThreshold()) scheduleAutoFill();
    };
    $("modelMarketGrid").addEventListener("scroll", onScroll, {passive: true});
    $("modelsPage").addEventListener("scroll", onScroll, {passive: true});
    $("modelMarketBase").addEventListener("change", () => {
      search(true);
    });
    $("modelMarketSource").addEventListener("change", () => {
      search(true);
    });
    $("model").addEventListener("change", renderInstalled);
    document.addEventListener("sd-resources-updated", renderInstalled);
    document.addEventListener("sd-languagechange", () => {
      renderInstalled();
      renderResults(true);
    });
    window.addEventListener("offline", () => {
      state.request?.abort();
      state.token++;
      state.request = null;
      state.loading = false;
      state.loaded = false;
      state.failed = false;
      state.items = [];
      state.cursor = "";
      $("btnModelMarketSearch").disabled = false;
      renderResults();
    });
    window.addEventListener("online", () => {
      if (state.active && !state.loading && !state.items.length) search(true);
    });
    renderInstalled();
    renderResults(true);
    if (state.active && !state.loading && !state.items.length) search(true);
  }

  window.SDModelMarket = {
    refilter: () => { if (state.active) search(true); else { state.items = []; state.cursor = ""; } },
    refresh: () => {
      state.active = true;
      renderInstalled();
      if (state.items.length) renderResults();
      else if (!state.loading) search(true);
    },
    leave: () => {
      state.active = false;
      state.request?.abort();
      state.request = null;
      state.token++;
      state.loading = false;
      state.loaded = false;
      state.failed = false;
      $("modelMarketQuery").value = "";
      state.filters = null;
      state.items = [];
      state.cursor = "";
      $("modelMarketGrid").replaceChildren();
      $("modelMarketGrid").scrollTop = 0;
      if ($("modelsPage")) $("modelsPage").scrollTop = 0;
      $("btnModelMarketSearch").disabled = false;
      window.SDOnlineCovers?.clear($("modelMarketGrid"));
      updateDisconnectedWatermark();
    },
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bind, {once: true});
  } else {
    bind();
  }
})();
