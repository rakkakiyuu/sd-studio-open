// The built-in library replaces whole categories on reload. Index only visited
// categories and keep user-defined entries live so edits appear immediately.
const categoryRows = new WeakMap();
function indexedCategory(category) {
  if (!categoryRows.has(category)) {
    const items = window.SDLibraryCatalogOrder
      ? window.SDLibraryCatalogOrder.sortItems(category.items, category.zh)
      : category.items;
    categoryRows.set(category, items.map(item => ({
      en: item.en,
      jp: item.jp_display || item.jp,
      cat: category.zh,
      search: `${item.en} ${item.jp} ${item.jp_display || ""} ${(item.aliases || []).join(" ")} ${category.zh} ${category.jp} ${category.section || ''}`.toLowerCase()
    })));
  }
  return categoryRows.get(category);
}

function libraryRows(categories, selection, page, query, custom) {
  const rows = [];
  let total = 0;
  const pageCats = selection === "__page" ? new Set(page.categories) : null;
  function include(row) {
    if (query && !row.search.includes(query)) return;
    total++;
    if (rows.length < 600) rows.push(row);
  }
  for (const category of categories) {
    if (pageCats ? !pageCats.has(category.zh) : selection && category.zh !== selection) continue;
    if (!query && rows.length >= 600) {
      total += category.items.length;
      continue;
    }
    for (const row of indexedCategory(category)) include(row);
  }
  if (!selection) {
    for (const item of custom) {
      include({en: item.text, jp: item.name, cat: "自定义",
               search: `${item.name} ${item.text} 自定义`.toLowerCase()});
    }
  }
  return {rows, total};
}

function bindLibraryNavigation() {
  const onCategory = (event) => {
    const button = event.target?.closest?.(".lib-cat");
    if (!button) return;
    event.preventDefault();
    event.stopPropagation();
    selectLibraryCategory(button.dataset.cat || "");
  };
  $("libList").onclick = onLibraryRowClick;
  $("libPickedList").onclick = (event) => {
    const button = event.target.closest("[data-rmterm], [data-rmgroup]");
    if (!button) return;
    if (button.hasAttribute("data-rmterm")) removeTerm(button.dataset.rmterm);
    else removeCustomGroup(button.dataset.rmgroup);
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
  const sel = S.libSel[S.libPage] ?? "";
  const customCount = S.custom?.length || 0;
  const nav = lastLibraryNav;
  if (!nav || nav.cats !== cats || nav.page !== S.libPage || nav.sel !== sel || nav.customCount !== customCount) {
    renderLibraryNavigation(cats, sel);
    lastLibraryNav = {cats, page: S.libPage, sel, customCount};
  }
  renderMods();
  renderLibraryResults(cats, sel);
}

let lastLibraryNav;
function renderLibraryNavigation(cats, sel) {
  const total = cats.reduce((sum, c) => sum + c.items.length, 0);
  const chip = (key, label, count) =>
    `<button class="lib-cat ${sel === key ? "active" : ""}" data-cat="${escapeHtml(key)}">` +
    `${escapeHtml(label)}<span class="n">${count}</span></button>`;
  const byName = new Map(cats.map((c) => [c.zh, c]));
  const known = new Set(CATEGORY_ORDER);

  $("libQuick").innerHTML = chip("", "全部", total + (S.custom?.length || 0)) +
                            chip("__custom", "自定义", S.custom?.length || 0);

  $("libTabs").innerHTML = LIB_PAGES.map((page, i) => {
    const n = page.categories.map((name) => byName.get(name)).filter(Boolean)
      .reduce((sum, c) => sum + c.items.length, 0);
    const on = i === S.libPage && !!sel && sel !== "__custom";
    return `<button class="lib-tab ${on ? "active" : ""}" data-page="${i}">` +
           `${escapeHtml(page.name)}<span class="n">${n}</span></button>`;
  }).join("");

  const blocks = [];
  const page = LIB_PAGES[S.libPage] || LIB_PAGES[0];
  // Sections are visual only. The original category and item order determines prompt order.
  let section;
  for (const key of page.categories) {
    const category = byName.get(key);
    if (!category) continue;
    if (category.section && section !== category.section) {
      section = category.section;
      blocks.push(`<div class="lib-group lib-section">${escapeHtml(section)}</div>`);
    }
    blocks.push(chip(key, key, category.items.length));
  }
  if (S.libPage === LIB_PAGES.length - 1) {
    const others = cats.filter((c) => !known.has(c.zh));
    if (others.length) {
      blocks.push(`<div class="lib-group">其它</div>`);
      blocks.push(others.map((c) => chip(c.zh, c.zh, c.items.length)).join(""));
    }
  }
  const catsEl = $("libCats");
  // Preserve vertical desktop and horizontal mobile scrolling within a page.
  const keepCatsScroll = catsEl.scrollTop;
  const keepCatsLeft = catsEl.scrollLeft;
  catsEl.innerHTML = blocks.join("");
  catsEl.scrollTop = keepCatsScroll;
  catsEl.scrollLeft = keepCatsLeft;
}

function renderLibraryResults(cats, sel) {
  if (sel === "__custom") {
    renderCustomLibrary();
    return;
  }

  const q = S.libQuery.trim().toLowerCase();
  const {rows, total} = libraryRows(cats, sel, LIB_PAGES[S.libPage], q, S.custom || []);
  const pageName = (LIB_PAGES[S.libPage] || LIB_PAGES[0]).name;
  $("libTitle").textContent = sel === "__page" ? `提示词库（${pageName}）`
    : (sel || "提示词库（全部）");
  $("libCount").textContent = `${total} 条${q ? "（搜索结果）" : ""}`;
  if ($("libJpHint")) {
    const stats = S.libDuplicateStats;
    $("libJpHint").textContent = stats && stats.duplicate_groups
      ? `已采用社区标签 ${stats.community_labels || 0} 条；仍有 ${stats.duplicate_groups} 组同名待核实`
      : (stats?.community_labels ? `已采用社区标签 ${stats.community_labels} 条` : "");
  }
  const pickedSet = new Set(pickedTerms().map((p) => promptTermKey(p.text)));
  $("libList").innerHTML = rows.length
    ? rows.map((r) => `
      <div class="lib-row ${pickedSet.has(String(r.en).toLowerCase()) ? "picked" : ""}" data-en="${escapeHtml(r.en)}" data-cat="${escapeHtml(r.cat)}">
        <span><span class="lib-en">${escapeHtml(r.en)}</span>${r.jp ? `<span class="lib-jp">${escapeHtml(r.jp)}</span>` : ""}</span>
        <span class="lib-row-actions"><span class="lib-category-label">${escapeHtml(r.cat)}</span>${CLOTHING_CATS.has(r.cat) && !String(r.en).includes(",") ? '<button class="ghost small" data-combine>组合</button>' : ""}</span>
      </div>`).join("")
    : searchEmptyHtml();
}


function onLibraryRowClick(event) {
  const row = event.target.closest(".lib-row");
  if (!row) return;
  const action = event.target.closest("[data-edit], [data-del], [data-combine]");
  if (action?.hasAttribute("data-del")) return deleteCustomTerm(action.dataset.del);
  if (action?.hasAttribute("data-edit")) {
    S.customEditId = action.dataset.edit;
    renderCustomLibrary();
    $("customName").focus();
    return;
  }
  const {en, cat} = row.dataset;
  if (!en) return;
  if (action) return startCombo(en);
  const custom = (S.custom || []).find(item => item.text === en);
  if (custom) pickCustomTerm(custom);
  else if (cat !== undefined) pickTerm(en, cat);
  if (cat !== undefined) row.classList.add("picked");
}

// The catalog is immutable after loading. Keep focus, scroll and button nodes
// when a draft changes, including repeated visits to the library.
let modifierPanel;
function updateModifierButtons(box) {
  if (modifierPanel?.box !== box || modifierPanel.source !== S.mods) {
    box.innerHTML = MOD_GROUPS.map(([key, label]) => {
      const candidates = S.mods?.[key] || [];
      if (!candidates.length) return "";
      const chips = candidates.map(({en, jp}) =>
        `<button class="mod-chip" data-mod="${escapeHtml(en)}" title="${escapeHtml(en)}">${escapeHtml(jp || en)}</button>`
      ).join("");
      return `<div class="mod-row"><span class="mod-label">${label}</span><div class="mod-chips">${chips}</div></div>`;
    }).join("");
    box.onclick = (event) => {
      const chip = event.target.closest("[data-mod]");
      if (chip && !chip.disabled) toggleMod(chip.dataset.mod);
    };
    modifierPanel = {box, source: S.mods, buttons: [...box.querySelectorAll("[data-mod]")]};
  }
  const picked = new Set(S.modPick.map(m => m.toLowerCase()));
  for (const button of modifierPanel.buttons) {
    const active = picked.has(button.dataset.mod.toLowerCase());
    if (button.disabled !== !S.modBase) button.disabled = !S.modBase;
    if (button.getAttribute("aria-pressed") !== String(active)) {
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", String(active));
    }
  }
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
  updateModifierButtons(box);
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
  box.hidden = !S.modsOpen;
  const btn = $("btnModsToggle");
  if (btn) btn.textContent = S.modsOpen ? "收起" : "展开";
}
