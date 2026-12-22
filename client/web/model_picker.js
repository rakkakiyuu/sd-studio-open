/* Local base-model selection reuses the LoRA library cover-card interaction but reads data from resources.checkpoints. */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const ui = (text) => window.SDLanguage?.t?.(text) || text;
  const uiText = (text, fields = {}) => {
    const label = ui(text);
    return typeof label === "string"
      ? label.replace(/\{(\w+)\}/g, (token, key) => Object.hasOwn(fields, key) ? String(fields[key]) : token)
      : label;
  };
  const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[ch]));
  let detailName = "";
  let deleteTarget = "";
  let deleteTrigger = null;

  function models() {
    return S.resources?.checkpoints || [];
  }

  function selectedName() {
    return $("model")?.value || "";
  }

  function modelByName(name) {
    return models().find(model => model.name === name);
  }

  function modelSupported(model) {
    return !!model && model.supported !== false;
  }

  function needsFamilyChoice(model) {
    return !!model?.family_editable && !modelSupported(model);
  }

  function workflowLabel(model) {
    return String(model?.workflow_label || model?.family_label || model?.family || ui("未知架构"));
  }

  function unsupportedReason(model) {
    if (needsFamilyChoice(model)) return ui("请选择模型类型后使用此模型");
    return uiText("当前 ComfyUI 工作流不支持 {model} 模型", {model: workflowLabel(model)});
  }

  function syncFamilyEditor(model) {
    const editor = $("modelFamilyEditor");
    const select = $("modelFamilySelect");
    const button = $("saveModelFamily");
    if (!editor || !select || !button) return;
    const editable = !!model?.family_editable;
    editor.hidden = !editable;
    if (!editable) {
      select.value = "";
      button.disabled = true;
      return;
    }
    const current = String(model.family_override || model.family || "").toLowerCase();
    select.value = [...select.options].some(option => option.value === current) ? current : "";
    button.disabled = !select.value;
  }

  function coverUrl(model) {
    if (!model) return "";
    if (model.cover) {
      return `/api/model/cover?name=${encodeURIComponent(model.name)}&v=${Number(model.cover_ver || 0)}`;
    }
    if (model.thumb) {
      const host = /civitai\.red/i.test(model.source_url || "") ? "civitai.red" : "civitai.com";
      return `/api/online/cover?url=${encodeURIComponent(model.thumb)}&referer=${encodeURIComponent(`https://${host}/`)}`;
    }
    return "";
  }

  function updateCurrentLabel() {
    const model = modelByName(selectedName());
    if ($("modelPickerCurrent")) {
      $("modelPickerCurrent").textContent = model?.title || selectedName() || ui("没有可用模型");
    }
    const summary = $("modelPickerSummary");
    summary.hidden = !model;
    if (!model) {
      summary.replaceChildren();
      return;
    }
    const name = model.title || model.name;
    const cover = coverUrl(model);
    const source = String(model.source_url || "");
    const meta = [ui(model.base_model || model.family_label || ""), model.version_name,
      model.size_gb ? `${model.size_gb} GB` : ""].filter(Boolean).join(" · ");
    summary.innerHTML = `<span class="model-picker-summary-cover">${esc(name.slice(0, 1).toUpperCase())}${cover
      ? `<img src="${esc(cover)}" alt="" onerror="this.remove()">` : ""}</span>
      <span class="model-picker-summary-copy"><strong>${esc(name)}</strong><small>${esc(meta)}</small></span>
      ${/^https?:\/\//i.test(source) ? `<a class="ghost small" href="${esc(source)}" target="_blank" rel="noopener noreferrer">${ui("原页")}</a>` : ""}`;
  }

  function renderGrid(resetScroll = false) {
    const grid = $("modelPickerGrid");
    if (!grid) return;
    const prevScroll = resetScroll ? 0 : grid.scrollTop;
    const query = $("modelPickerQuery").value.trim().toLowerCase();
    const rows = models().filter((model) =>
      [model.name, model.title, model.base_model].some(value => String(value || "").toLowerCase().includes(query)));
    const chosen = selectedName();
    const unavailable = rows.filter(model => !modelSupported(model)).length;
    $("modelPickerHint").textContent = unavailable
      ? `${rows.length} ${ui("个本机底模")} · ${unavailable} ${ui("个当前工作流不支持")}`
      : `${rows.length} ${ui("个可用底模")}`;
    if (!rows.length) {
      grid.innerHTML = `<p class="hint model-picker-empty">${ui(query ? "没有结果" : "没有找到本机底模")}</p>`;
      updateCurrentLabel();
      return;
    }
    grid.innerHTML = rows.map((model) => {
      const name = model.title || model.stem || model.name || "";
      const letter = esc(name.slice(0, 1).toUpperCase() || "M");
      const cover = coverUrl(model);
      const active = model.name === chosen;
      const supported = modelSupported(model);
      return `<button class="lora-card model-picker-card ${active ? "sel" : ""} ${supported ? "" : "unsupported"}" type="button"
          data-model-pick="${esc(model.name)}" aria-label="${esc(name)}" aria-pressed="${active}"
          aria-disabled="${supported ? "false" : "true"}" title="${esc(supported ? name : `${name} · ${unsupportedReason(model)}`)}">
        <span class="thumb">${letter}${cover ? `<img src="${esc(cover)}" loading="lazy" alt="" onerror="this.remove()">` : ""}<span class="pick" aria-hidden="true" ${active ? "" : "hidden"}></span></span>
        <span class="lc-body">
          <span class="lc-name">${esc(name)}</span>
          ${supported ? "" : `<span class="model-workflow-blocked">${esc(ui(needsFamilyChoice(model) ? "选择模型类型" : "当前工作流不支持"))}</span>`}
        </span>
      </button>`;
    }).join("");
    grid.querySelectorAll("[data-model-pick]").forEach((button) => {
      button.addEventListener("click", () => {
        const picker = $("desktopModelPicker");
        if (picker?.open) picker.close();
        openInfo(button.dataset.modelPick);
      });
    });
    grid.scrollTop = prevScroll;
    updateCurrentLabel();
  }

  function closeInfo() {
    const modal = $("modelInfoModal");
    if (modal) modal.hidden = true;
  }

  function openInfo(nameKey, focus = true) {
    const model = modelByName(nameKey);
    const modal = $("modelInfoModal");
    if (!model || !modal) return;
    const changed = detailName !== nameKey || modal.hidden;
    if (changed) {
      $("modelNegativePrompt").value = modelNegativeDefault(nameKey);
      $("modelNegativeStatus").textContent = "";
      $("modelFamilyStatus").textContent = "";
    }
    detailName = nameKey;
    syncFamilyEditor(model);
    modal.classList.toggle("detail-subdrawer", document.documentElement.classList.contains("mobile"));
    const name = model.title || model.stem || model.name || "";
    const cover = coverUrl(model);
    const source = String(model.source_url || "").trim();
    $("modelInfoTitle").textContent = modal.classList.contains("detail-subdrawer") ? "模型信息" : (name || "模型信息");
    $("modelInfoSummary").innerHTML = `
      <div class="model-info-hero">
        <div class="model-info-cover">${cover
          ? `<span aria-hidden="true">${esc(name.slice(0, 1).toUpperCase() || "M")}</span><img src="${esc(cover)}" alt="${esc(name)}" onerror="this.remove()">`
          : `<span>${esc(name.slice(0, 1).toUpperCase() || "M")}</span>`}</div>
        <div class="model-info-summary">
          <strong>${esc(name)}</strong>
          <span>${esc(ui(model.family_label || model.family || "架构未知"))}</span>
          <span>${esc(workflowLabel(model))}</span>
          <span>${esc(String(model.size_gb || "?"))} GB</span>
          ${model.base_model ? `<span>${ui("底模系列")} ${esc(model.base_model)}</span>` : ""}
          ${model.version_name ? `<span>${ui("版本")} ${esc(model.version_name)}</span>` : ""}
          ${modelSupported(model) ? "" : `<span class="model-workflow-blocked">${esc(unsupportedReason(model))}</span>`}
        </div>
      </div>`;
    const link = $("modelInfoSource");
    link.hidden = !source;
    link.href = source || "#";
    const supported = modelSupported(model);
    $("modelInfoUse").disabled = !supported || model.name === selectedName();
    $("modelInfoUse").textContent = !supported
      ? ui(needsFamilyChoice(model) ? "请选择模型类型" : "当前工作流不支持")
      : (model.name === selectedName() ? ui("当前使用") : ui("使用此模型"));
    modal.hidden = false;
    if (changed) {
      const infoBody = modal.querySelector(".model-info-body");
      modal.scrollTop = 0;
      if (infoBody) infoBody.scrollTop = 0;
      requestAnimationFrame(() => {
        modal.scrollTop = 0;
        if (infoBody) infoBody.scrollTop = 0;
      });
    }
    if (focus) {
      const target = $("modelInfoUse").disabled ? modal.querySelector("button[data-model-info-close]") : $("modelInfoUse");
      target?.focus({preventScroll: true});
    }
  }

  function selectModel(name) {
    const select = $("model");
    const model = modelByName(name);
    if (!select || !model || !modelSupported(model) || select.value === name) return false;
    select.value = name;
    if (select.value === name) select.dispatchEvent(new Event("change", {bubbles: true}));
    return select.value === name;
  }

  function useCurrent() {
    selectModel(detailName);
    closeInfo();
  }

  function deleteModel(name, trigger) {
    if (!modelByName(name)) return;
    deleteTarget = name;
    deleteTrigger = trigger;
    $("delModelName").textContent = name;
    $("delModelError").hidden = true;
    $("delModelStatus").hidden = true;
    $("delModelModal").hidden = false;
    armModalHistory();
    $("delModelModal").querySelector("button[data-model-delete-close]").focus({preventScroll: true});
  }

  function closeDeleteModel() {
    if ($("btnDelModelGo").disabled) return;
    $("delModelModal").hidden = true;
    deleteTarget = "";
    deleteTrigger?.focus({preventScroll: true});
    deleteTrigger = null;
    disarmModalHistory();
  }

  async function confirmDeleteModel() {
    const name = deleteTarget;
    const button = $("btnDelModelGo");
    if (!name || button.disabled) return;
    const errorBox = $("delModelError");
    const status = $("delModelStatus");
    errorBox.hidden = true;
    status.textContent = "删除中…";
    status.hidden = false;
    button.disabled = true;
    try {
      let result;
      try {
        result = await api("/api/models/delete", {
          method: "POST", body: JSON.stringify({name}), signal: AbortSignal.timeout?.(15000),
        });
      } catch {
        status.textContent = "正在确认删除结果…";
        const resources = await api("/api/resources?force=1", {signal: AbortSignal.timeout?.(12000)}).catch(() => null);
        if (!Array.isArray(resources?.checkpoints) || resources.checkpoints.some(model => model.name === name)) {
          throw new Error("未能确认是否已删除，请刷新模型列表后再试");
        }
        result = {ok: true, resources};
      }
      if (!result.ok) throw new Error(result.error);
      button.disabled = false;
      closeDeleteModel();
      if (detailName === name) closeInfo();
      acceptResources(result.resources);
      $("model").dispatchEvent(new Event("change", {bubbles: true}));
      toast("已删除", "ok");
    } catch (error) {
      errorBox.textContent = uiError(error);
      errorBox.hidden = false;
    } finally {
      status.hidden = true;
      button.disabled = false;
    }
  }

  function bind() {
    if (!$("modelPickerGrid")) return;
    const desktop = !document.documentElement.classList.contains("mobile");
    const picker = $("desktopModelPicker");
    if (desktop) {
      $("model").removeAttribute("tabindex");
      $("model").removeAttribute("aria-hidden");
      picker.append($("createModelPage"));
    }
    $("btnModelPicker")?.addEventListener("click", () => {
      if (desktop) {
        $("modelPickerQuery").value = "";
        renderGrid(true);
        picker.showModal();
        $("modelPickerQuery").focus();
      } else if (window.SDStudio?.isCreateOpen?.()) window.SDStudio.showCreateSection("model");
      else openInfo(selectedName());
    });
    $("modelPickerQuery").addEventListener("input", () => renderGrid(true));
    $("modelInfoUse")?.addEventListener("click", useCurrent);
    $("modelFamilySelect")?.addEventListener("change", (event) => {
      const button = $("saveModelFamily");
      if (button) button.disabled = !event.currentTarget.value;
      $("modelFamilyStatus").textContent = "";
    });
    $("saveModelFamily")?.addEventListener("click", async event => {
      const name = detailName;
      const family = $("modelFamilySelect")?.value || "";
      const button = event.currentTarget;
      if (!name || !family || button.disabled) return;
      const status = $("modelFamilyStatus");
      button.disabled = true;
      status.textContent = ui("正在保存模型类型…");
      try {
        const result = await api("/api/models/family", {
          method: "POST", body: JSON.stringify({model: name, family}),
        });
        if (!result.ok) throw new Error(result.error || ui("无法保存模型类型"));
        acceptResources(result.resources);
        if (detailName === name) {
          openInfo(name, false);
          status.textContent = ui("模型类型已保存");
        }
      } catch (error) {
        if (detailName === name) status.textContent = uiError(error);
      } finally {
        const select = $("modelFamilySelect");
        button.disabled = !select?.value;
      }
    });
    $("saveModelNegative")?.addEventListener("click", async event => {
      const name = detailName, button = event.currentTarget;
      if (!name || button.disabled) return;
      const nextNegative = $("modelNegativePrompt").value;
      const detail = nextNegative.trim()
        ? "保存后，切换到此模型时将自动应用新的默认负面提示词。"
        : "当前内容为空，保存后切换到此模型时默认负面提示词将被清空。";
      if (typeof uiConfirm === "function") {
        const confirmed = await uiConfirm(
          "确认保存「{name}」的默认负面提示词？",
          "确认保存负面提示词",
          {name},
          detail,
          {},
          "保存",
        );
        if (!confirmed || detailName !== name) return;
      }
      const status = $("modelNegativeStatus");
      button.disabled = true;
      status.textContent = ui("保存中…");
      try {
        const result = await api("/api/models/negative", {
          method: "POST", body: JSON.stringify({model: name, negative: nextNegative}),
        });
        if (!result.ok) {
          const err = new Error(result.error || "保存失败");
          if (result.error_code) err.code = result.error_code;
          if (result.error_params) err.params = result.error_params;
          throw err;
        }
        refreshNegativeDefaults(result.settings);
        if (detailName === name) status.textContent = ui("已保存");
        toast(ui("固定负面提示词已保存"), "ok");
      } catch (error) {
        const message = uiError(error);
        if (detailName === name) status.textContent = message;
        toast(message, "err");
      } finally { button.disabled = false; }
    });
    $("modelInfoDelete")?.addEventListener("click", event => deleteModel(detailName, event.currentTarget));
    $("btnDelModelGo")?.addEventListener("click", confirmDeleteModel);
    $("delModelModal")?.querySelectorAll("[data-model-delete-close]").forEach(node =>
      node.addEventListener("click", closeDeleteModel));
    document.querySelectorAll("[data-model-info-close]").forEach((node) => node.addEventListener("click", closeInfo));
    $("model")?.addEventListener("change", () => {
      updateCurrentLabel();
      const current = selectedName();
      $("modelPickerGrid").querySelectorAll("[data-model-pick]").forEach(button => {
        const active = button.dataset.modelPick === current;
        button.classList.toggle("sel", active);
        button.setAttribute("aria-pressed", String(active));
        button.querySelector(".pick").hidden = !active;
      });
    });
    const refresh = () => {
      renderGrid();
      if (!detailName || $("modelInfoModal").hidden) return;
      if (modelByName(detailName)) openInfo(detailName, false);
      else closeInfo();
    };
    document.addEventListener("sd-resources-updated", refresh);
    document.addEventListener("sd-languagechange", refresh);
    renderGrid();
  }

  window.SDModelPicker = {
    render: renderGrid,
    open: openInfo,
    close: closeInfo,
    delete: deleteModel,
    reset: () => {
      detailName = "";
      closeInfo();
      renderGrid();
    },
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bind, {once: true});
  } else {
    bind();
  }
})();
