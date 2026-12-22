/* Gallery thumbnail strip: 24 per page and it can keep loading to the 25th item and beyond; i2i.js and inpaint.js share one implementation where paging offset is bounded by the server total, items are deduped by id, failures keep loaded images and show Retry, and selection persists when switching panels or reopening; this file uses only global api() and escapeHtml() without private app.js variables. */
(function () {
  "use strict";

  const PAGE = 24;

  function create(opts) {
    const strip = document.getElementById(opts.stripId);
    const more = document.getElementById(opts.moreId);
    const status = document.getElementById(opts.statusId);
    if (!strip || !more) return null;

    const state = {
      favorites: false,
      items: [],
      byId: new Map(),
      offset: 0,
      total: null,
      loading: false,
      error: "",
      selectedId: null,
      generation: 0,
    };
    const fetchPage = opts.fetchPage || ((offset, limit, favorites) =>
      api(`/api/gallery?limit=${limit}&offset=${offset}&favorite=${favorites ? 1 : 0}`));
    const esc = opts.escape || ((text) => escapeHtml(text));
    const pageSize = Math.max(1, Number(opts.pageSize) || PAGE);
    let picker = null;

    function closePicker() {
      if (!picker) return;
      picker.hidden = true;
      if (typeof disarmModalHistory === "function") disarmModalHistory();
    }

    if (opts.pickerTitle) {
      picker = document.createElement("div");
      picker.className = "modal reference-picker";
      picker.hidden = true;
      picker.setAttribute("role", "dialog");
      picker.setAttribute("aria-modal", "true");
      picker.setAttribute("aria-label", opts.pickerTitle);
      const background = document.createElement("div"); background.className = "modal-bg";
      background.addEventListener("click", closePicker);
      const body = document.createElement("div"); body.className = "reference-picker-body";
      const head = document.createElement("div"); head.className = "reference-picker-head";
      const title = document.createElement("h3"); title.textContent = opts.pickerTitle;
      const back = document.createElement("button"); back.type = "button";
      back.setAttribute("data-reference-picker-close", "");
      back.textContent = "返回编辑"; back.addEventListener("click", closePicker);
      const filter = document.createElement("button");
      filter.type = "button";
      filter.className = "reference-favorites";
      filter.textContent = "只看收藏";
      filter.setAttribute("aria-pressed", "false");
      filter.addEventListener("click", () => {
        state.favorites = !state.favorites;
        filter.setAttribute("aria-pressed", String(state.favorites));
        refresh();
      });
      head.append(title, filter, back);
      const foot = more.closest(".strip-foot");
      body.append(head, strip);
      strip.hidden = false;
      if (foot) body.append(foot);
      else { if (status) body.append(status); body.append(more); }
      if (foot) foot.hidden = false;
      picker.append(background, body);
      document.body.append(picker);
    }

    function selected() {
      return state.selectedId == null ? null : state.byId.get(state.selectedId) || null;
    }

    function appendPage(items) {
      if (!items.length) return;
      strip.insertAdjacentHTML("beforeend", items.map((item) =>
        `<button type="button" class="i2i-thumb${Number(item.id) === Number(state.selectedId) ? " on" : ""}" `
        + `data-id="${Number(item.id)}" title="#${Number(item.id)}">`
        + `<img src="/api/thumb/${Number(item.id)}" loading="lazy" decoding="async" alt="" `
        + `onerror="this.closest('button').remove()"></button>`).join(""));
    }

    strip.addEventListener("click", (event) => {
      const button = event.target.closest(".i2i-thumb");
      if (!button) return;
      const item = state.byId.get(Number(button.dataset.id));
      if (!item) return;
      setSelected(item.id);
      if (typeof opts.onPick === "function") {
        opts.onPick(item);
        closePicker();
      }
    });

    function render() {
      const loaded = state.items.length;
      const total = state.total == null ? null : Number(state.total);
      if (status) {
        if (state.error) {
          status.textContent = `图库第 ${loaded} 张后加载失败：${state.error}`;
        } else if (state.loading) {
          status.textContent = `正在加载图库…（已有 ${loaded} 张）`;
        } else if (total != null) {
          status.textContent = loaded >= total
            ? `已加载全部 ${loaded} 张图库`
            : `已加载 ${loaded} / ${total} 张（可继续加载）`;
        } else {
          status.textContent = `已加载 ${loaded} 张`;
        }
      }
      const complete = total != null && loaded >= total;
      more.hidden = complete && !state.error;
      more.disabled = state.loading;
      more.textContent = state.error ? "重试加载" : "加载更多";
    }

    async function loadMore() {
      if (state.loading) return;
      const generation = state.generation;
      state.loading = true;
      state.error = "";
      render();
      try {
        const data = await fetchPage(state.offset, pageSize, state.favorites);
        if (generation !== state.generation) return;
        const incoming = (Array.isArray(data?.items) ? data.items : [])
          .filter((item) => item && Number.isFinite(Number(item.id)));
        // Advance offset by the actual number of items returned by the server, even when all are duplicates, to avoid an infinite loop.
        state.offset += incoming.length;
        if (data && Number.isFinite(Number(data.total))) state.total = Number(data.total);
        const start = state.items.length;
        incoming.forEach((item) => {
          const id = Number(item.id);
          if (!state.byId.has(id)) {
            state.byId.set(id, { ...item, id });
            state.items.push(state.byId.get(id));
          }
        });
        appendPage(state.items.slice(start));
        if (!incoming.length && state.total != null && state.items.length < state.total) {
          state.error = "服务端没有返回新图片，请重试";
        }
      } catch (error) {
        if (generation === state.generation) {
          state.error = String(error?.message || error || "未知错误");
        }
      } finally {
        if (generation === state.generation) {
          state.loading = false;
          render();
        }
      }
    }

    function reset() {
      state.selectedId = null;
      return refresh();
    }

    function refresh() {
      state.generation += 1;
      state.items = [];
      state.byId.clear();
      state.offset = 0;
      state.total = null;
      state.loading = false;
      strip.replaceChildren();
      strip.scrollTop = 0;
      return loadMore();
    }

    function keepAlive() {
      // Reopening the panel refreshes the latest gallery list while keeping the current selection so newly generated images are immediately selectable.
      return refresh();
    }

    function setSelected(id) {
      state.selectedId = id == null ? null : Number(id);
      strip.querySelector(".on")?.classList.remove("on");
      if (state.selectedId != null) strip.querySelector(`[data-id="${state.selectedId}"]`)?.classList.add("on");
    }

    more.addEventListener("click", () => loadMore());
    render();
    return {
      open() {
        if (picker) {
          picker.hidden = false;
          if (typeof armModalHistory === "function") armModalHistory();
        }
        return refresh();
      },
      reset,
      refresh,
      loadMore,
      keepAlive,
      setSelected,
      selected,
      state,
    };
  }

  window.SDGalleryStrip = { create, PAGE };
})();
