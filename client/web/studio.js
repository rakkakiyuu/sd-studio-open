/* Visual and navigation presentation layer; reuse existing controls and events, build no requests, and change no generation parameters. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const mobile = document.documentElement.classList.contains("mobile");
  const root = document.documentElement;
  if (mobile) {
    document.addEventListener("pointerdown", () => delete root.dataset.keyboardNavigation, true);
    document.addEventListener("keydown", (event) => {
      if (event.key === "Tab" || event.key.startsWith("Arrow")) root.dataset.keyboardNavigation = "true";
    }, true);
  }
  const paths = {
    brand: '<path fill-rule="evenodd" fill="currentColor" stroke="none" d="M12 2.8c1 5.8 3.4 8.2 9.2 9.2-5.8 1-8.2 3.4-9.2 9.2-1-5.8-3.4-8.2-9.2-9.2 5.8-1 8.2-3.4 9.2-9.2ZM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6Z"/>',
    generate: '<g><path d="M12.5 4H7.5a3.5 3.5 0 0 0-3.5 3.5v9A3.5 3.5 0 0 0 7.5 20h9a3.5 3.5 0 0 0 3.5-3.5v-5"/><path d="M5 17.5 9.2 13.3a1.4 1.4 0 0 1 2 0l2.1 2.1 1.6-1.6a1.4 1.4 0 0 1 2 0l2.6 2.6"/></g><path class="icon-spark" d="M18 2.5c.35 1.85 1.35 2.85 3.2 3.2-1.85.35-2.85 1.35-3.2 3.2-.35-1.85-1.35-2.85-3.2-3.2 1.85-.35 2.85-1.35 3.2-3.2Z" fill="currentColor" stroke="none"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    image: '<rect x="3.5" y="3.5" width="17" height="17" rx="4"/><circle cx="8.75" cy="8.75" r="1.5" fill="currentColor" stroke="none"/><path d="M4.5 18l4.7-4.7a1.5 1.5 0 0 1 2.12 0L14 16l2.2-2.2a1.5 1.5 0 0 1 2.12 0L20 15.5"/>',
    brush: '<path d="M14.8 4.4a2.1 2.1 0 0 1 3 0l1.8 1.8a2.1 2.1 0 0 1 0 3L10.3 18.5a2 2 0 0 1-.95.53l-3.85.97a.6.6 0 0 1-.73-.73l.97-3.85a2 2 0 0 1 .53-.95L14.8 4.4Z"/><path d="m13 6.2 4.8 4.8"/>',
    pose: '<circle cx="12" cy="5" r="2.1"/><path d="M5.5 8.8c2.2 1.2 4.3 1.7 6.5 1.7s4.3-.5 6.5-1.7M12 10.5v4.3m0 0-3.8 5.2m3.8-5.2 3.8 5.2"/>',
    history: '<path d="M4.2 10.5a8 8 0 1 1 1.1 5.8"/><path d="M3.8 5.5v4.8h4.8"/><path d="M12 8v4.2l2.8 1.8"/>',
    sliders: '<g><path d="M4 7.5h3.5M12.5 7.5H20"/><circle cx="10" cy="7.5" r="2.2"/></g><g><path d="M4 16.5h7.5M16.5 16.5H20"/><circle cx="14" cy="16.5" r="2.2"/></g>',
    generationOptions: '<path d="M4.5 7l1.5 1.5 2.6-2.8M11.5 7h8"/><path d="M4.5 12.2l1.5 1.5 2.6-2.8M11.5 12.2h8"/><circle cx="6.5" cy="17.5" r="1.5"/><path d="M11.5 17.5h8"/>',
    layers: '<path d="M11.3 3.8a1.5 1.5 0 0 1 1.4 0l7 3.9a.9.9 0 0 1 0 1.6l-7 3.9a1.5 1.5 0 0 1-1.4 0l-7-3.9a.9.9 0 0 1 0-1.6l7-3.9Z"/><path d="M4.2 13.5l7.1 3.9a1.5 1.5 0 0 0 1.4 0l7.1-3.9"/>',
    grid: '<rect x="3.5" y="3.5" width="7" height="7" rx="2.2"/><rect x="13.5" y="3.5" width="7" height="7" rx="2.2"/><rect x="3.5" y="13.5" width="7" height="7" rx="2.2"/><rect x="13.5" y="13.5" width="7" height="7" rx="2.2"/>',
    lora: '<g><rect x="4" y="4.2" width="16" height="6.2" rx="2.4"/><circle cx="7.5" cy="7.3" r="1" fill="currentColor" stroke="none"/></g><g><rect x="4" y="13.6" width="16" height="6.2" rx="2.4"/><circle cx="16.5" cy="16.7" r="1" fill="currentColor" stroke="none"/></g>',
    arrow: '<path d="M12 19V5.5M6.5 11L12 5.5 17.5 11"/>',
    chevron: '<path d="M9.5 6.5L15 12l-5.5 5.5"/>',
  };
  let brandGradSeq = 0;
  function brandMarkIcon() {
    const gid = `sdBrandGrad${++brandGradSeq}`;
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 100 100");
    svg.setAttribute("aria-hidden", "true");
    svg.classList.add("studio-icon", "studio-brand-svg");
    svg.innerHTML = `<defs><linearGradient id="${gid}" x1="18" y1="18" x2="82" y2="82" gradientUnits="userSpaceOnUse"><stop offset="0%" stop-color="#4285F4"/><stop offset="52%" stop-color="#7C4DFF"/><stop offset="100%" stop-color="#EA4335"/></linearGradient></defs><path fill-rule="evenodd" fill="url(#${gid})" d="M50 12C54 36 64 46 88 50C64 54 54 64 50 88C46 64 36 54 12 50C36 46 46 36 50 12ZM50 38A12 12 0 1 0 50 62A12 12 0 1 0 50 38Z"/>`;
    return svg;
  }
  const mobileNames = {
    gen: "生成", functions: "工具", models: "模型", lora: "LoRA",
    gallery: "图库", settings: "设置",
  };
  const mobileIcons = {
    gen: "plus", functions: "layers", models: "layers", lora: "lora",
    gallery: "grid", settings: "sliders",
  };
  function icon(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none"); svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.85"); svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round"); svg.setAttribute("aria-hidden", "true");
    svg.classList.add("studio-icon"); svg.innerHTML = paths[name] || paths.brand;
    return svg;
  }
  function decorateButton(id, name) {
    const button = $(id);
    if (button && !button.querySelector(".studio-icon")) button.prepend(icon(name));
  }
  function decorateSettingsIcons() {
    document.querySelectorAll("[data-settings-icon]").forEach((node) => {
      if (!node.querySelector(".studio-icon")) node.append(icon(node.dataset.settingsIcon || "brand"));
    });
  }

  const brand = document.querySelector(".brand");
  if (brand) {
    const mark = document.createElement("span"); mark.className = "studio-mark";
    mark.append(brandMarkIcon()); brand.prepend(mark);
  }
  [["btnText2Img", "generate"], ["btnRepaint", "brush"],
    ["btnPose", "pose"],
    ["rpGo", "generate"]].forEach(([id, name]) => decorateButton(id, name));
  decorateSettingsIcons();
  if (!mobile) decorateButton("btnGenerate", "generate");
  (mobile ? ["rpGo"] : ["btnGenerate", "rpGo"]).forEach((id) => {
    const button = $(id);
    if (button) new MutationObserver(() => decorateButton(id, "generate")).observe(button, { childList: true });
  });

  const nav = document.querySelector(".workspace-modes");

  // Parameter groups only change visibility, so inputs in hidden pages keep their DOM nodes and current values.
  const settings = document.querySelector(".settings-panel");
  if (settings) {
    const tabs = document.createElement("div"); tabs.className = "studio-settings-tabs";
    tabs.setAttribute("role", "tablist"); tabs.setAttribute("aria-label", "创作设置");
    const groups = [...settings.children].filter((n) => n.tagName === "SECTION");
    groups.forEach((section) => {
      section.dataset.studioGroup = section.id === "generationReference" || section.id === "cnSection" ? "control"
        : section.id === "generationOptionsSection" ? "options"
        : section.querySelector("#model, #loraList") ? "model" : "settings";
    });
    function showGroup(name) {
      settings.dataset.studioTab = name;
      groups.forEach((section) => section.classList.toggle("studio-inactive", section.dataset.studioGroup !== name));
      [...tabs.children].forEach((button) => {
        const on = button.dataset.group === name;
        button.classList.toggle("on", on); button.setAttribute("aria-selected", String(on));
      });
    }
    [["model", "模型与 LoRA"], ["settings", "参数"], ["options", "生成选项"], ["control", "参考"]].forEach(([key, label]) => {
      const button = document.createElement("button"); button.type = "button";
      button.setAttribute("role", "tab"); button.dataset.group = key; button.textContent = label;
      button.addEventListener("click", () => showGroup(key)); tabs.append(button);
    });
    if (!mobile) {
      let scrollIdle;
      tabs.addEventListener("scroll", () => {
        tabs.classList.add("is-scrolling");
        clearTimeout(scrollIdle);
        scrollIdle = setTimeout(() => tabs.classList.remove("is-scrolling"), 900);
      }, {passive: true});
      tabs.addEventListener("wheel", (event) => {
        if (event.deltaX || event.shiftKey || event.ctrlKey) return;
        const step = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? tabs.clientWidth : 1;
        const before = tabs.scrollLeft;
        tabs.scrollLeft += event.deltaY * step;
        if (tabs.scrollLeft !== before) event.preventDefault();
      }, {passive: false});
    }
    settings.prepend(tabs); showGroup("model");
  }

  // Keep lengthy notes in collapsible sections so they do not take up core creation space.
  [["loraHint", "使用说明"], ["modelHint", "模型与兼容性"]].forEach(([id, title]) => {
    const node = $(id); if (!node || node.hidden) return;
    const details = document.createElement("details"); details.className = "studio-help";
    const summary = document.createElement("summary"); summary.textContent = title;
    node.before(details); details.append(summary, node);
  });

  const center = document.querySelector(".center");
  const composer = document.querySelector(".promptbar");
  if (center && composer && !mobile) {
    // Desktop prompt card returns to canvas center while phones keep the separate generation page and order.
    $("resultsEmpty").after(composer);
  }
  // Run details remain viewable while the top bar keeps only a short status so long device info does not squeeze navigation.
  const status = $("status");
  if (status) {
    const system = document.createElement("div");
    system.className = "studio-system";
    const summary = document.createElement("div");
    summary.className = "studio-system-label";
    summary.setAttribute("role", "status");
    summary.setAttribute("aria-live", "polite");
    const dot = document.createElement("span"); dot.className = "studio-status-dot";
    const text = document.createElement("span"); text.textContent = "运行状态";
    summary.append(dot, text);
    // Status is display-only and carries no expansion or popup behavior; detailed configuration lives in Settings.
    status.hidden = true;
    status.setAttribute("aria-hidden", "true");
    status.before(system);
    system.append(summary, status);
    const update = () => {
      const source = $("dotBackend");
      dot.classList.toggle("on", !!source?.classList.contains("on"));
      text.textContent = source?.classList.contains("on") ? "后端就绪" : "运行状态";
    };
    new MutationObserver(update).observe(status, { attributes: true, childList: true, subtree: true }); update();
  }

  // Desktop keeps side creative navigation, persistent workspace, and maintenance menu; five-page navigation is mobile-only.
  if (!mobile) {
    ["btnGalleryPage", "btnSettings"].forEach((id) => $(id)?.remove());
    decorateButton("btnModelsPage", "layers");
    decorateButton("btnLoraPage", "lora");
    ["btnRepaint", "btnPose"].forEach((id) => {
      const button = $(id);
      button.className = "ghost";
      button.replaceChildren(icon(id === "btnRepaint" ? "brush" : "pose"),
        navLabel(id === "btnRepaint" ? "局部重绘" : "姿势"));
      nav.append(button);
    });
    const generate = $("btnText2Img");
    for (const child of [...generate.childNodes]) {
      if (child.nodeType === Node.TEXT_NODE && child.data.trim()) child.replaceWith(navLabel(child.data.trim()));
    }
    const galleryToggle = $("btnGalleryToggle");
    if (galleryToggle) {
      nav.append(galleryToggle);
      galleryToggle.setAttribute("aria-label", "展开或收起历史图库");
      const label = document.createElement("span"); label.className = "studio-nav-label";
      label.textContent = "图库";
      galleryToggle.prepend(icon("history")); galleryToggle.append(label);
    }
    const syncModeState = () => {
      const classes = root.classList;
      const workspace = root.dataset.workspace;
      const mode = workspace === "models" ? "btnModelsPage" : workspace === "lora" ? "btnLoraPage"
        : classes.contains("rp-open") ? "btnRepaint"
        : classes.contains("pose-open") ? "btnPose" : "btnText2Img";
      const active = document.body.classList.contains("gallery-collapsed") ? mode : "btnGalleryToggle";
      nav.querySelectorAll("button").forEach((button) => {
        button.setAttribute("aria-pressed", String(button.id === active));
      });
    };
    for (const id of ["btnText2Img", "btnRepaint", "btnPose"]) {
      $(id)?.addEventListener("click", () => {
        if (!document.body.classList.contains("gallery-collapsed")) setGalleryCollapsed(true);
        if (["models", "lora"].includes(root.dataset.workspace)) show("gen");
      }, {capture: true});
    }
    $("btnModelsPage")?.addEventListener("click", () => show("models"));
    $("btnLoraPage")?.addEventListener("click", () => show("lora"));
    new MutationObserver(syncModeState).observe(document.documentElement, { attributes: true, attributeFilter: ["class", "data-workspace"] });
    document.addEventListener("sd-gallery-toggle", syncModeState);
    syncModeState();
    // Keep the new LoRA experimental toggle in the desktop settings dialog.
    const stackRow = $("loraStackEnabled").closest("label");
    $("dirModal").querySelector(".dir-body").append(stackRow);
    $("loraStackEnabled").checked = S.settings.experimental_lora_stack === true;
    ["btnTopSettings"].forEach((id) => {
      $(id)?.addEventListener("click", () => {
        $("loraStackEnabled").checked = S.settings.experimental_lora_stack === true;
      });
    });
    $("loraStackEnabled").addEventListener("change", async (event) => {
      const input = event.target; input.disabled = true;
      try {
        const response = await api("/api/settings", {method: "POST", body: JSON.stringify({experimental_lora_stack: input.checked})});
        S.settings.experimental_lora_stack = response.settings.experimental_lora_stack === true;
        redrawLoraWeights();
      } catch (error) { toast(error.message, "err"); }
      finally { input.checked = S.settings.experimental_lora_stack === true; input.disabled = false; }
    });
    return;
  }
  const createSectionNames = {
    generate: "生成", model: "模型", lora: "LoRA",
    parameters: "参数", options: "生成选项", reference: "参考",
  };
  const createSectionIcons = {
    generate: "generate", model: "layers", lora: "lora",
    parameters: "sliders", options: "generationOptions", reference: "image",
  };
  function navLabel(text) {
    const label = document.createElement("span");
    label.className = "studio-nav-label";
    label.textContent = text;
    return label;
  }
  [["btnModelsPage", "layers"], ["btnLoraPage", "lora"], ["btnGalleryPage", "grid"],
    ["btnSettings", "sliders"], ["btnTopSettings", "sliders"]]
    .forEach(([id, name]) => decorateButton(id, name));
  document.querySelectorAll("[data-icon]").forEach((node) => node.append(icon(node.dataset.icon)));
  $("btnPose")?.remove();

  let activePreferenceDropdown = null;
  function closePreferenceDropdown(restoreFocus = true) {
    if (!activePreferenceDropdown) return false;
    const {trigger, list} = activePreferenceDropdown;
    activePreferenceDropdown = null;
    list.hidden = true;
    trigger.setAttribute("aria-expanded", "false");
    if (restoreFocus) trigger.focus({preventScroll: true});
    return true;
  }

  function bindSelectDropdown(container, select, trigger, list) {
    if (!container || !select || !trigger || !list || trigger.dataset.dropdownReady === "true") return;
    trigger.dataset.dropdownReady = "true";
    const label = trigger.querySelector(".select-picker-value") || trigger.firstElementChild;
    const galleryUpscale = select.closest(".gallery-upscale");
    const sync = () => {
      const option = select.selectedOptions[0];
      if (option && label) label.textContent = option.textContent;
      if (galleryUpscale) {
        if (!option && label) label.textContent = "—";
        trigger.disabled = select.disabled || !option;
      }
    };
    const open = () => {
      if (activePreferenceDropdown?.trigger === trigger) return closePreferenceDropdown();
      closePreferenceDropdown(false);
      list.replaceChildren(...[...select.options].map(option => {
        const button = document.createElement("button");
        button.type = "button";
        button.dataset.value = option.value;
        button.textContent = option.textContent;
        button.setAttribute("role", "option");
        button.setAttribute("aria-selected", String(option.selected));
        if (option.selected) button.classList.add("on");
        button.addEventListener("click", () => {
          select.value = option.value;
          select.dispatchEvent(new Event("change", {bubbles: true}));
          closePreferenceDropdown();
        });
        return button;
      }));
      activePreferenceDropdown = {container, trigger, list};
      list.hidden = false;
      trigger.setAttribute("aria-expanded", "true");
      list.querySelector('[aria-selected="true"]')?.focus({preventScroll: true});
    };
    trigger.addEventListener("click", open);
    select.addEventListener("change", sync);
    if (galleryUpscale) {
      new MutationObserver(sync).observe(select, {childList: true});
      document.addEventListener("sd-gallery-upscale-options", sync);
    }
    document.addEventListener("sd-languagechange", sync);
    document.addEventListener("sd-create-open", sync);
    sync();
  }

  let customSelectIndex = 0;
  function enhanceCustomSelect(select) {
    if (!select || select.tagName !== "SELECT") return;
    if (select.hidden || select.dataset.customDropdown === "true") return;
    if (select.closest("[data-preference-dropdown]") || select.classList.contains("model-native-select") || select.classList.contains("language-native-select")) return;
    select.dataset.customDropdown = "true";
    const control = document.createElement("div");
    control.className = "filter-select-control";
    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "select-picker-button";
    trigger.setAttribute("aria-expanded", "false");
    trigger.setAttribute("aria-haspopup", "listbox");
    const fieldLabel = select.closest(".field")?.querySelector("label")?.textContent?.trim();
    trigger.setAttribute("aria-label", select.getAttribute("aria-label") || select.closest("label")?.firstChild?.textContent?.trim() || fieldLabel || "选择");
    const labelledBy = select.getAttribute("aria-labelledby");
    if (labelledBy) trigger.setAttribute("aria-labelledby", labelledBy);
    const value = document.createElement("span");
    value.className = "select-picker-value";
    value.textContent = select.selectedOptions[0]?.textContent || "";
    const chevron = document.createElement("span");
    chevron.className = "settings-chevron";
    chevron.setAttribute("aria-hidden", "true");
    trigger.append(value, chevron);
    const list = document.createElement("div");
    list.className = "select-options";
    list.id = `filterOptions${customSelectIndex++}`;
    list.setAttribute("role", "listbox");
    list.hidden = true;
    trigger.setAttribute("aria-controls", list.id);
    select.before(control);
    control.append(select, trigger, list);
    select.classList.add("filter-native-select");
    select.tabIndex = -1;
    select.setAttribute("aria-hidden", "true");
    bindSelectDropdown(control, select, trigger, list);
  }
  function enhanceCustomSelects(scope = document) {
    if (!scope || typeof scope.querySelectorAll !== "function") return;
    scope.querySelectorAll("select:not([hidden])").forEach(enhanceCustomSelect);
  }
  window.SDStudioSelect = {enhance: enhanceCustomSelects};

  function initPreferenceDropdowns() {
    document.querySelectorAll("[data-preference-dropdown]").forEach(row => {
      bindSelectDropdown(row, row.querySelector("select"),
        row.querySelector(".language-picker-button"), row.querySelector(".preference-options"));
    });
    enhanceCustomSelects(document);
    ["cnSlots", "i2iCnSlots"].forEach(id => {
      const host = document.getElementById(id);
      if (!host) return;
      new MutationObserver(() => enhanceCustomSelects(host)).observe(host, {childList: true, subtree: true});
    });
    document.addEventListener("click", event => {
      if (activePreferenceDropdown && !activePreferenceDropdown.container.contains(event.target)) {
        closePreferenceDropdown(false);
      }
    });
    document.addEventListener("keydown", event => {
      if (event.key !== "Escape" || !closePreferenceDropdown()) return;
      event.preventDefault();
      event.stopImmediatePropagation();
    }, true);
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initPreferenceDropdowns, {once: true});
  } else {
    initPreferenceDropdowns();
  }

  // Native menu actions reuse the shell handlers directly, while desktop keeps the original buttons and events.
  const nativeShell = typeof window.SDShell?.version === "function";
  document.querySelectorAll("[data-shell-action]").forEach((button) => {
    button.hidden = !nativeShell;
    button.addEventListener("click", () => {
      if (typeof window.SDShell.settingsAction === "function") window.SDShell.settingsAction(Number(button.dataset.shellAction));
      else toast("请先更新安卓壳，再使用此设置", "err");
    });
  });
  const moveSetting = (id, target) => {
    const button = $(id);
    if (!button) return;
    button.className = "settings-row";
    $(target).append(button);
  };
  if (nativeShell) {
    $("settingsDesktop").hidden = true;
    $("btnStartBackend").hidden = true;
  } else {
    moveSetting("btnStartBackend", "settingsComputerActions");
    moveSetting("btnRestartBackend", "settingsComputerActions");
    ["btnRefreshRes", "btnImport", "btnPair", "btnQuit"].forEach((id) => moveSetting(id, "settingsDesktopActions"));
  }
  const oldMenu = document.querySelector(".service-menu");
  if (oldMenu) oldMenu.hidden = true;
  $("settingsReload").addEventListener("click", async () => {
    await resetGenerationDefaults();
    if (nativeShell && typeof window.SDShell.settingsAction === "function") window.SDShell.settingsAction(1);
    else location.reload();
  });
  if (!nativeShell) $("settingsFeedback").target = "_blank";
  $("settingsAbout").addEventListener("click", async () => {
    if (nativeShell && typeof window.SDShell.settingsAction === "function") return window.SDShell.settingsAction(4);
    try {
      const version = await api("/api/version");
      const shown = version.public_version || version.client || "";
      const internalLabel = window.SDLanguage?.t?.("内部版本") || "Internal build";
      const internal = version.client && version.client !== shown ? ` (${internalLabel} ${version.client})` : "";
      toast(`SD Studio ${shown}${internal}`);
    }
    catch (error) { toast(error.message, "err"); }
  });
  let stackSettingsSaving = false, stackSettingsRevision = 0;
  function syncStackSetting() {
    $("loraStackEnabled").checked = S.settings.experimental_lora_stack === true;
    $("loraStackStatus").textContent = $("loraStackEnabled").checked ? "已开启 · 每份权重独立设置" : "已关闭 · 每个 LoRA 仅使用第一份";
  }
  async function refreshStackSetting() {
    if (stackSettingsSaving || document.hidden) return;
    const revision = stackSettingsRevision;
    try {
      const settings = await api("/api/settings");
      if (stackSettingsSaving || revision !== stackSettingsRevision) return;
      refreshNegativeDefaults(settings);
      if (Array.isArray(settings.quality_tags)) {
        S.settings.quality_tags = settings.quality_tags;
        renderQualityTagOptions();
      }
      const enabled = settings.experimental_lora_stack === true;
      const changed = (S.settings.experimental_lora_stack === true) !== enabled;
      S.settings.experimental_lora_stack = enabled;
      syncStackSetting();
      if (changed) redrawLoraWeights();
    } catch (_) { /* Keep recent state offline and resume syncing after reconnect. */ }
  }
  let pageMotion;
  const homePages = ["models", "lora", "gallery", "settings"];
  const reduceMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  function animatePage(node, direction = 1, full = false) {
    if (!mobile) return;
    pageMotion?.cancel();
    if (!node?.animate || reduceMotion()) return;
    // Keep content opaque to avoid background bleed causing flicker.
    pageMotion = node.animate([
      {transform: `translateX(${direction * (full ? 100 : 8)}${full ? "%" : "px"})`},
      {transform: "translateX(0)"},
    ], {duration: full ? 280 : 180, easing: "cubic-bezier(.22,.75,.22,1)"});
  }
  function workspaceNode(name) {
    return name === "lora" ? $("loraModal") : name === "models" ? $("modelsPage")
      : name === "settings" ? $("preferencesPage") : document.querySelector(".gallery-panel");
  }
  let finishWorkspaceMotion;
  function animateIcon(svg, key) {
    if (!svg || reduceMotion()) return;
    const ease = "cubic-bezier(.22, 1, .36, 1)";
    const dur = 760;
    if (key === "brand") {
      svg.getAnimations().forEach(a => a.cancel());
      svg.style.transformOrigin = "50% 50%";
      svg.animate(
        [{ transform: "rotate(0deg) scale(1)" }, { transform: "rotate(45deg) scale(1.08)", offset: 0.45 }, { transform: "rotate(90deg) scale(1)" }],
        { duration: 780, easing: ease }
      );
      return;
    }
    if (key === "generate") {
      const spark = svg.querySelector(".icon-spark");
      if (spark) {
        spark.getAnimations().forEach(a => a.cancel());
        spark.style.transformBox = "fill-box";
        spark.style.transformOrigin = "50% 50%";
        spark.animate(
          [{ transform: "scale(0.6) rotate(-45deg)", opacity: 0.5 }, { transform: "scale(1.16) rotate(12deg)", opacity: 1, offset: 0.55 }, { transform: "scale(1) rotate(0deg)", opacity: 1 }],
          { duration: 780, easing: ease }
        );
      }
      return;
    }
    if (key === "brush") {
      svg.getAnimations().forEach(a => a.cancel());
      svg.style.transformOrigin = "30% 75%";
      svg.animate(
        [{ transform: "rotate(0deg)" }, { transform: "rotate(-14deg) translate(1px,-1px)", offset: 0.35 }, { transform: "rotate(6deg)", offset: 0.7 }, { transform: "rotate(0deg)" }],
        { duration: 720, easing: ease }
      );
      return;
    }
    if (key === "pose") {
      svg.getAnimations().forEach(a => a.cancel());
      svg.style.transformOrigin = "50% 60%";
      svg.animate(
        [{ transform: "scale(0.9) translateY(1.5px)" }, { transform: "scale(1.08) translateY(-1.5px)", offset: 0.5 }, { transform: "scale(1) translateY(0)" }],
        { duration: 720, easing: ease }
      );
      return;
    }
    const parts = key === "settings" ? [...svg.querySelectorAll("circle")] : [...svg.children];
    parts.forEach((part, i) => {
      part.getAnimations().forEach(animation => animation.cancel());
      const start = key === "models" ? `translateY(${i ? 3.5 : -3.5}px)`
        : key === "lora" ? `translateX(${i ? 4.5 : -4.5}px)`
        : key === "gallery" ? `translate(${i % 2 ? 2.5 : -2.5}px,${i < 2 ? -2.5 : 2.5}px)`
        : `translateX(${i % 2 ? 3.5 : -3.5}px)`;
      part.animate([{ transform: start }, { transform: "translate(0,0)" }],
        { duration: dur, easing: ease });
    });
  }
  function animateNav(name) {
    const svg = document.querySelector(`#mobileTabs [data-tab="${name}"] svg`);
    if (svg) animateIcon(svg, name);
  }
  if (!mobile) {
    [["btnText2Img", "generate"], ["btnRepaint", "brush"], ["btnPose", "pose"],
      ["btnModelsPage", "models"], ["btnLoraPage", "lora"], ["btnGalleryPage", "gallery"],
      ["btnSettings", "settings"], ["btnGenerate", "generate"], ["rpGo", "generate"]].forEach(([id, key]) => {
      const btn = $(id);
      if (btn) btn.addEventListener("click", () => animateIcon(btn.querySelector("svg.studio-icon"), key));
    });
    const markSvg = document.querySelector(".studio-mark svg.studio-icon");
    if (markSvg) markSvg.parentElement?.addEventListener("click", () => animateIcon(markSvg, "brand"));
  }
  const galleryPosition = {windowY: 0, panelY: 0};
  function rememberGalleryPosition() {
    if (root.dataset.workspace !== "gallery") return;
    galleryPosition.windowY = window.scrollY;
    galleryPosition.panelY = document.querySelector(".gallery-panel")?.scrollTop || 0;
  }
  function show(name) {
    rememberGalleryPosition();
    if (!mobile) return applyWorkspace(name);
    finishWorkspaceMotion?.();
    const previous = root.dataset.workspace;
    const homeClick = mobile && homePages.includes(name) && !isCreateOpen();
    // Icons start synchronously with clicks, and the bottom bar always uses live DOM and never enters page snapshots.
    if (homeClick) animateNav(name);
    if (!homeClick || !homePages.includes(previous) || previous === name || reduceMotion()) {
      return applyWorkspace(name);
    }
    const direction = homePages.indexOf(name) > homePages.indexOf(previous) ? 1 : -1;
    const old = workspaceNode(previous);
    const anchor = document.createComment("workspace-motion");
    const oldStyle = old.getAttribute("style");
    const oldInert = old.inert;
    const display = getComputedStyle(old).display;
    // Move main out while hidden so the exit page completes its slide within the fixed viewport and then returns.
    old.before(anchor);
    document.body.append(old);
    old.style.setProperty("display", display, "important");
    old.style.zIndex = "51";
    old.inert = true;
    const backdrop = old.querySelector(".modal-bg");
    const backdropStyle = backdrop?.getAttribute("style");
    if (backdrop) backdrop.style.display = "none";
    applyWorkspace(name, true);
    const next = workspaceNode(name);
    const nextStyle = next.getAttribute("style");
    next.style.zIndex = "50";
    const timing = {duration: 260, fill: "both", easing: "cubic-bezier(.22,.75,.22,1)"};
    const outgoing = old.animate([{transform: "translateX(0)"},
      {transform: `translateX(${-direction * 100}%)`}], timing);
    const incoming = next.animate([{transform: `translateX(${direction * 100}%)`},
      {transform: "translateX(0)"}], timing);
    const restoreStyle = (node, style) => style === null ? node.removeAttribute("style") : node.setAttribute("style", style);
    const finish = () => {
      if (finishWorkspaceMotion !== finish) return;
      finishWorkspaceMotion = null;
      outgoing.cancel();
      incoming.cancel();
      restoreStyle(old, oldStyle);
      restoreStyle(next, nextStyle);
      old.inert = oldInert;
      if (backdrop) restoreStyle(backdrop, backdropStyle);
      anchor.replaceWith(old);
      if (previous === "models" && root.dataset.workspace !== "models") window.SDModelMarket?.leave();
      if (previous === "lora" && root.dataset.workspace !== "lora") window.SDLoraLibraryPage?.leave();
    };
    finishWorkspaceMotion = finish;
    incoming.finished.then(finish, finish);
  }
  function applyWorkspace(name, deferLeave = false) {
    if (name === "rp") {
      window.SDRepaint?.open();
      return;
    }
    if (!mobileNames[name]) name = mobile ? "models" : "gen";
    if (!mobile && name !== "gallery" && !document.body.classList.contains("gallery-collapsed")) setGalleryCollapsed(true);
    const previous = root.dataset.workspace;
    const repeatGallery = mobile && previous === "gallery" && name === "gallery" && !isCreateOpen();
    if (previous === "gallery" && name !== "gallery" && typeof setSelectMode === "function") setSelectMode(false);
    const leavingLora = previous === "lora" && name !== "lora";
    if (!deferLeave && previous === "models" && name !== "models") window.SDModelMarket?.leave();
    root.dataset.workspace = name;
    root.dataset.tab = name;
    delete root.dataset.editor;
    root.classList.remove("i2i-open", "rp-open", "pose-open");
    document.querySelectorAll("#mobileTabs button[data-tab]").forEach((button) => {
      const active = button.dataset.tab === name;
      button.classList.toggle("on", active);
      button.setAttribute("aria-current", active ? "page" : "false");
    });
    if (leavingLora && !deferLeave) window.SDLoraLibraryPage?.leave();
    if (name === "lora") window.SDLoraLibraryPage?.enter();
    if (name === "models") window.SDModelMarket?.refresh();
    if (name === "gallery") {
      if (mobile && document.activeElement?.matches("input, textarea, [contenteditable]")) {
        document.activeElement.blur();
      }
      setGalleryCollapsed(false);
    }
    if (name === "settings") { syncStackSetting(); refreshStackSetting(); }
    if (name === "gallery") {
      if (repeatGallery) {
        galleryPosition.windowY = 0;
        galleryPosition.panelY = 0;
        const resetGalleryScroll = () => {
          if (root.dataset.workspace !== "gallery") return;
          window.scrollTo(0, 0);
          const panel = document.querySelector(".gallery-panel");
          if (panel) {
            panel.scrollTop = 0;
            panel.querySelectorAll(".gallery-sec, #galleryGrid").forEach((el) => { el.scrollTop = 0; });
          }
          queueGalleryAutoLoad();
        };
        resetGalleryScroll();
        requestAnimationFrame(resetGalleryScroll);
      } else requestAnimationFrame(() => {
        const panel = document.querySelector(".gallery-panel");
        if (root.dataset.workspace !== "gallery") return;
        if (panel) panel.scrollTop = galleryPosition.panelY;
        window.scrollTo(0, galleryPosition.windowY);
        queueGalleryAutoLoad();
      });
    }
    else {
      const resetWorkspaceScroll = () => {
        if (root.dataset.workspace !== name) return;
        window.scrollTo(0, 0);
        const node = workspaceNode(name);
        if (node) {
          node.scrollTop = 0;
          node.querySelectorAll(".lora-body, .lora-grid, #loraGrid, #modelMarketGrid, .settings-panel, .studio-settings-body").forEach((el) => {
            el.scrollTop = 0;
          });
        }
      };
      resetWorkspaceScroll();
      requestAnimationFrame(resetWorkspaceScroll);
    }
  }

  function updateCreateTitle() {
    const title = $("createPageTitle");
    if (!title) return;
    if (root.dataset.createOpen === "true" && root.dataset.editor) {
      title.textContent = root.dataset.editor === "rp" ? "局部重绘" : root.dataset.editor === "pose" ? "姿势" : "图生图";
      return;
    }
    title.textContent = "生成";
  }

  function closeEditor() {
    if (!root.dataset.editor) return false;
    root.classList.remove("i2i-open", "rp-open", "pose-open");
    delete root.dataset.editor;
    if (isCreateOpen()) {
      root.dataset.createSection = "generate";
      updateCreateSectionButtons();
      updateCreateTitle();
      animatePage($("createPageBody"), -1);
    } else {
      show("functions");
    }
    return true;
  }

  function updateCreateSectionButtons() {
    const active = root.dataset.createDrawer || root.dataset.createSection || "generate";
    document.querySelectorAll("#createSectionNav button").forEach((button) => {
      const on = button.dataset.createSection === active;
      button.classList.toggle("on", on);
      if (button.dataset.createSection === "generate") {
        button.setAttribute("aria-current", on ? "page" : "false");
      } else {
        button.setAttribute("aria-controls", "createDrawer");
        button.setAttribute("aria-expanded", String(root.dataset.createDrawer === button.dataset.createSection));
      }
    });
  }

  let restoreDrawerContent;
  let drawerTrigger;
  let drawerExit;
  function closeCreateDrawer(restoreFocus = true, offset = 0) {
    if (!root.dataset.createDrawer) return false;
    const drawer = $("createDrawer");
    const sheet = drawer.querySelector(".create-drawer-sheet");
    if (restoreFocus && sheet.animate && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
      if (drawerExit) return true;
      drawer.inert = true;
      const from = offset ? `translateY(${offset}px)` : getComputedStyle(sheet).transform;
      const motion = sheet.animate(
        [{transform: from}, {transform: "translateY(100%)"}],
        {duration: 220, easing: "cubic-bezier(.4,0,1,1)", fill: "forwards"});
      drawer.querySelector(".create-drawer-shade").animate(
        [{opacity: 1}, {opacity: 0}], {duration: 220, fill: "none"});
      drawerExit = motion;
      motion.finished.then(() => {
        if (drawerExit !== motion) return;
        const trigger = drawerTrigger;
        closeCreateDrawer(false);
        trigger?.focus({preventScroll: true});
      }, () => {});
      return true;
    }
    drawerExit?.cancel();
    drawerExit = null;
    drawer.inert = false;
    if (root.dataset.createDrawer === "lora") window.SDLoraLibraryPage?.leaveCreateTab();
    restoreDrawerContent?.();
    restoreDrawerContent = null;
    drawer.hidden = true;
    $("createPageBody").inert = false;
    $("createSectionNav").inert = false;
    $("createPage").querySelector(".create-page-head").inert = false;
    delete root.dataset.createDrawer;
    updateCreateSectionButtons();
    if (restoreFocus) drawerTrigger?.focus({preventScroll: true});
    drawerTrigger = null;
    return true;
  }

  function showCreateSection(name) {
    if (!isCreateOpen()) return false;
    closeCreateDrawer(false);
    if (!createSectionNames[name] || name === "generate") {
      closeEditor();
      return true;
    }
    const host = $("createDrawerContent");
    root.dataset.createDrawer = name;
    drawerTrigger = $("createSectionNav").querySelector(`[data-create-section="${name}"]`);
    $("createDrawerTitle").textContent = window.SDLanguage?.t?.(createSectionNames[name])
      || createSectionNames[name];
    if (name === "lora") {
      window.SDLoraLibraryPage?.enterCreateTab();
    } else {
      const selector = name === "model" ? "#createModelPage"
        : name === "options" ? "#generationOptionsSection"
        : name === "reference" ? "#generationReference, #cnSection"
        : ".settings-panel > [data-studio-group='settings'], #loraSettingsSection, #negativePromptSection";
      const sources = [...document.querySelectorAll(selector)];
      const anchors = sources.map((source) => {
        const anchor = document.createComment("create-drawer");
        source.before(anchor);
        host.append(source);
        return anchor;
      });
      restoreDrawerContent = () => sources.forEach((source, i) => anchors[i].replaceWith(source));
      if (name === "model") window.SDModelPicker?.render?.(true);
    }
    $("createDrawer").hidden = false;
    $("createPageBody").inert = true;
    $("createSectionNav").inert = true;
    $("createPage").querySelector(".create-page-head").inert = true;
    host.scrollTop = 0;
    updateCreateSectionButtons();
    $("createDrawer").querySelector(".create-drawer-handle").focus({preventScroll: true});
    return true;
  }

  function enterEditor(mode) {
    if (mobile && mode === "pose") return false;
    if (isCreateOpen()) {
      closeCreateDrawer(false);
      show("gen");
      root.dataset.createSection = "tools";
      updateCreateSectionButtons();
    } else {
      show("functions");
    }
    root.dataset.editor = mode;
    root.classList.toggle("rp-open", mode === "rp");
    root.classList.toggle("pose-open", mode === "pose");
    $("editorTitle").textContent = mode === "rp" ? "局部重绘" : mode === "pose" ? "姿势" : "图生图";
    if (isCreateOpen() && $("createPageBody")) {
      requestAnimationFrame(() => { $("createPageBody").scrollTop = 0; });
      animatePage($("createPageBody"), 1);
    }
    updateCreateTitle();
  }
  const appMain = document.querySelector("body > main");
  const appPromptbar = document.querySelector("body > footer.promptbar");
  const mainAnchor = document.createComment("main-anchor");
  const promptbarAnchor = document.createComment("promptbar-anchor");
  const history = $("generationHistory");
  const historyAnchor = document.createComment("history-anchor");
  const libraryButton = $("btnLibrary");
  const libraryAnchor = document.createComment("library-anchor");
  libraryButton.before(libraryAnchor);
  appMain?.before(mainAnchor);
  appPromptbar?.before(promptbarAnchor);
  history?.before(historyAnchor);
  let createReturnState = null;
  function openCreatePage() {
    if (!mobile || !appMain || !appPromptbar || !$("createPage")) return show("gen");
    if (root.dataset.createOpen === "true") return;
    closePreferenceDropdown(false);
    window.SDLoraLibraryPage?.leave();
    window.SDLoraLibraryPage?.leaveCreateTab();
    createReturnState = {
      workspace: root.dataset.workspace || "functions",
      editor: root.dataset.editor || "",
      pose: root.classList.contains("pose-open"),
      scrollY: window.scrollY,
    };
    show("gen");
    window.SDGenerationHistory?.begin("txt2img");
    root.dataset.createSection = "generate";
    root.dataset.createOpen = "true";
    root.classList.add("create-open");
    const page = $("createPage");
    page.hidden = false;
    page.setAttribute("aria-hidden", "false");
    document.dispatchEvent(new Event("sd-create-open"));
    const body = $("createPageBody");
    body.replaceChildren();
    if (history) body.append(history);
    body.append(appMain, appPromptbar);
    appPromptbar.querySelector(".gen-col").prepend(libraryButton);
    updateCreateSectionButtons();
    updateCreateTitle();
    $("createPageBody").scrollTop = 0;
    animatePage(page, 1, true);
    requestAnimationFrame(() => page.focus({preventScroll: true}));
  }
  let createExit;
  function closeCreatePage(animated = true) {
    if (root.dataset.createOpen !== "true") return false;
    closeCreateDrawer(false);
    const page = $("createPage");
    if (animated && page.animate && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
      if (createExit) return true;
      pageMotion?.cancel();
      page.inert = true;
      const motion = page.animate([{transform: getComputedStyle(page).transform}, {transform: "translateX(100%)"}],
        {duration: 260, easing: "cubic-bezier(.4,0,.6,1)", fill: "forwards"});
      createExit = motion;
      motion.finished.then(() => {
        if (createExit === motion) closeCreatePage(false);
      }, () => {});
      return true;
    }
    createExit?.cancel();
    createExit = null;
    page.inert = false;
    page.hidden = true;
    page.setAttribute("aria-hidden", "true");
    delete root.dataset.createOpen;
    root.classList.remove("create-open");
    delete root.dataset.createSection;
    window.SDLoraLibraryPage?.leaveCreateTab();
    historyAnchor.before(history);
    mainAnchor.before(appMain);
    promptbarAnchor.before(appPromptbar);
    libraryAnchor.after(libraryButton);
    const restore = createReturnState || {workspace: "functions"};
    createReturnState = null;
    if (restore.editor) {
      enterEditor(restore.editor);
    } else {
      show(mobileNames[restore.workspace] ? (restore.workspace || "models") : "models");
      if (restore.pose) root.classList.add("pose-open");
    }
    requestAnimationFrame(() => window.scrollTo(0, restore.scrollY || 0));
    document.dispatchEvent(new Event("sd-create-close"));
    return true;
  }
  function isCreateOpen() {
    return root.dataset.createOpen === "true";
  }

  window.SDStudio = {
    show,
    enterEditor,
    openCreatePage,
    closeCreatePage,
    isCreateOpen,
    showCreateSection,
    closeCreateDrawer,
    backCreateDrawer() {
      return closeCreateDrawer();
    },
    closeEditor,
    closePreferenceDropdown,
  };
  let swipeStart;
  let suppressSwipeClickUntil = 0;
  document.addEventListener("click", event => {
    if (Date.now() < suppressSwipeClickUntil) {
      event.preventDefault();
      event.stopPropagation();
    }
  }, true);
  document.addEventListener("touchstart", event => {
    swipeStart = null;
    if (isCreateOpen() || event.touches.length !== 1 || !homePages.includes(root.dataset.workspace) || document.body.classList.contains("gallery-select")) return;
    const target = event.target;
    if (target.closest('input:not([type="checkbox"]):not([type="radio"]):not([type="button"]):not([type="submit"]), textarea, .select-options:not([hidden]), .preference-options:not([hidden]), .lora-filters, #selectedLoraStrip, .create-section-nav, .i2i-strip, #batchBar')
        || [...document.querySelectorAll('.modal:not([hidden]):not(.lora-page-mode), dialog[open]')].length) return;
    const touch = event.touches[0];
    const grid = target.closest("#loraGrid, #modelMarketGrid, #loraModal.lora-page-mode .lora-body, #modelsPage, .gallery-panel, #preferencesPage");
    swipeStart = {x: touch.clientX, y: touch.clientY, id: touch.identifier, time: Date.now(),
      page: root.dataset.workspace, grid, scroll: grid?.scrollTop};
  }, {passive: true});
  // Once the list starts vertical scrolling, a later horizontal finger move must not switch categories on release.
  document.addEventListener("touchmove", event => {
    if (!swipeStart) return;
    const touch = event.touches[0], start = swipeStart;
    if (event.touches.length !== 1 || touch.identifier !== start.id
        || (start.grid && Math.abs(start.grid.scrollTop - start.scroll) > 2)) {
      swipeStart = null;
      return;
    }
    const dx = Math.abs(touch.clientX - start.x), dy = Math.abs(touch.clientY - start.y);
    if (dy > 8 && dy >= dx) swipeStart = null;
  }, {passive: true});
  document.addEventListener("touchend", event => {
    if (!swipeStart || !event.changedTouches.length) return;
    const start = swipeStart;
    swipeStart = null;
    const touch = event.changedTouches[0], dx = touch.clientX - start.x, dy = touch.clientY - start.y;
    if (start.page !== root.dataset.workspace || touch.identifier !== start.id || isCreateOpen()
        || (start.grid && Math.abs(start.grid.scrollTop - start.scroll) > 2)) return;
    if (Math.abs(dx) < 64 || Math.abs(dx) < Math.abs(dy) * 1.6 || Date.now() - start.time > 700) return;
    const next = homePages[homePages.indexOf(root.dataset.workspace) + (dx < 0 ? 1 : -1)];
    if (next) {
      suppressSwipeClickUntil = Date.now() + 350;
      show(next);
    }
  }, {passive: true});
  document.addEventListener("touchcancel", () => { swipeStart = null; }, {passive: true});
  S.showTab = show;
  $("btnBackFunctions").addEventListener("click", () => show("functions"));
  nav?.querySelectorAll("button").forEach((button) => button.addEventListener("click", () => show(button.dataset.page || "gen")));
  ["i2iClose", "rpClose"].forEach((id) => { if ($(id)) $(id).textContent = "返回工具"; });
  $("loraStackEnabled").addEventListener("change", async (event) => {
    const input = event.target, enabled = input.checked;
    stackSettingsSaving = true;
    ++stackSettingsRevision;
    input.disabled = true;
    try {
      const response = await api("/api/settings", {method: "POST", body: JSON.stringify({experimental_lora_stack: enabled})});
      if (response.settings?.experimental_lora_stack !== enabled) throw new Error("设置未保存，请更新或重启客户端后重试");
      S.settings.experimental_lora_stack = enabled;
      redrawLoraWeights();
      toast(response.pending_sync ? "本机已保存，连接电脑后同步" : enabled ? "已开启 LoRA 多次叠加" : "已关闭，附加条目已暂停使用", "ok");
    } catch (error) { toast(error.message, "err"); }
    finally { stackSettingsSaving = false; ++stackSettingsRevision; input.disabled = false; syncStackSetting(); }
  });
  setInterval(refreshStackSetting, 5000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshStackSetting(); });
  $("btnCreateBack")?.addEventListener("click", () => {
    if (!closeEditor()) closeCreatePage();
  });
  const drawer = $("createDrawer");
  const sheet = drawer.querySelector(".create-drawer-sheet");
  const handle = drawer.querySelector(".create-drawer-handle");
  for (const button of drawer.querySelectorAll(".create-drawer-shade, .create-drawer-close")) {
    button.addEventListener("click", () => closeCreateDrawer());
  }
  handle.addEventListener("click", (event) => {
    if (event.detail === 0) closeCreateDrawer();
  });
  function bindDrawerDrag(handle, sheet, close) {
    let dragStart = null;
    handle.addEventListener("pointerdown", (event) => {
      if (!event.isPrimary || event.button !== 0) return;
      dragStart = event.clientY;
      handle.setPointerCapture(event.pointerId);
    });
    handle.addEventListener("pointermove", (event) => {
      if (dragStart !== null) sheet.style.transform = `translateY(${Math.max(0, event.clientY - dragStart)}px)`;
    });
    function finishDrawerDrag(event) {
      if (dragStart === null) return;
      const distance = event.clientY - dragStart;
      dragStart = null;
      sheet.style.removeProperty("transform");
      if (event.type === "pointerup" && distance >= 64) close(distance);
    }
    handle.addEventListener("pointerup", finishDrawerDrag);
    handle.addEventListener("pointercancel", finishDrawerDrag);
  }
  bindDrawerDrag(handle, sheet, distance => closeCreateDrawer(true, distance));
  for (const modal of [$("loraInfoModal"), $("modelInfoModal")]) {
    const detailHandle = modal.querySelector(".detail-sheet-handle");
    bindDrawerDrag(detailHandle, detailHandle.parentElement, () => detailHandle.click());
  }
  drawer.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      event.stopPropagation();
      closeCreateDrawer();
    }
  });
  document.querySelectorAll("#createSectionNav button").forEach((button) => {
    const key = button.dataset.createSection;
    button.prepend(icon(createSectionIcons[key] || "brand"));
    button.addEventListener("click", () => showCreateSection(key));
  });
  updateCreateSectionButtons();
  show("models");
  document.querySelectorAll("#mobileTabs button").forEach((button) => {
    const key = button.dataset.tab || (button.dataset.action === "create" ? "create" : "");
    const target = button.querySelector(".mobile-create-visual") || button;
    target.prepend(icon(key === "create" ? "plus" : mobileIcons[key]));
    if (key === "settings") {
      target.querySelectorAll("svg path").forEach((rail, i) => rail.setAttribute("d", `M4 ${i ? 17 : 7}h16`));
      target.querySelectorAll("svg circle").forEach(knob => {
        knob.style.fill = root.classList.contains("local-shell") ? "var(--bg)" : "#f8f3ff";
      });
    }
    if (key !== "create") {
      for (const child of [...button.childNodes]) {
        if (child.nodeType === Node.TEXT_NODE && child.data.trim()) child.replaceWith(navLabel(child.data.trim()));
      }
    }
    button.setAttribute("aria-label", key === "create" ? "生成" : mobileNames[key]);
    const sync = () => button.setAttribute("aria-current", button.classList.contains("on") ? "page" : "false");
    new MutationObserver(sync).observe(button, { attributes: true, attributeFilter: ["class"] }); sync();
  });
  if (mobile) {
    const header = document.createElement("header"); header.className = "studio-mobile-header";
    const mark = document.createElement("span"); mark.className = "studio-mark"; mark.append(brandMarkIcon());
    const title = document.createElement("strong");
    const note = document.createElement("span"); note.textContent = "SD Studio";
    header.append(mark, title, note); document.body.prepend(header);
    const updateTitle = () => { title.textContent = mobileNames[document.documentElement.dataset.tab] || "创作"; };
    new MutationObserver(updateTitle).observe(document.documentElement, { attributes: true, attributeFilter: ["data-tab"] });
    updateTitle();
    homePages.forEach(name => workspaceNode(name)?.classList.add("home-workspace"));
    const updateHomeInsets = () => {
      if (isCreateOpen()) return;
      const top = header.getBoundingClientRect().height;
      const bottom = $("mobileTabs").getBoundingClientRect().height;
      if (top > 0) root.style.setProperty("--home-top", `${top}px`);
      if (bottom > 0) root.style.setProperty("--home-bottom", `${bottom}px`);
    };
    const homeSizeObserver = new ResizeObserver(updateHomeInsets);
    homeSizeObserver.observe(header);
    homeSizeObserver.observe($("mobileTabs"));
    updateHomeInsets();
  }
})();
