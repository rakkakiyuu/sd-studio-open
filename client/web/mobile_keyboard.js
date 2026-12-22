/* Hide bottom navigation while the input method is visible; the native shell provides IME state and mobile browsers fall back to viewport size. */
(function () {
  "use strict";
  const html = document.documentElement;
  if (!html.classList.contains("mobile")) return;
  const viewport = window.visualViewport;
  const height = () => viewport?.height || window.innerHeight;
  let baseline = height(), width = window.innerWidth, nativeVisible = null;
  function editable() {
    const node = document.activeElement;
    if (!node) return false;
    if (node.isContentEditable || node.tagName === "TEXTAREA") return true;
    return node.tagName === "INPUT" && !["button", "submit", "reset", "checkbox", "radio", "file", "range", "color", "hidden"].includes(node.type);
  }
  function update() {
    if (Math.abs(window.innerWidth - width) > 80) {
      baseline = height(); width = window.innerWidth;
    }
    const current = height();
    baseline = Math.max(baseline, current);
    const inferred = editable() && (!viewport || Math.abs(viewport.scale - 1) < 0.05)
      && baseline - current > Math.max(100, baseline * 0.18);
    html.classList.toggle("keyboard-open", nativeVisible === null ? inferred : nativeVisible);
  }
  window.SDKeyboard = {
    setNativeVisible(visible) {
      const dismissed = nativeVisible && !visible;
      nativeVisible = !!visible;
      if (dismissed && document.activeElement?.matches("#qualityTagRows :is([data-quality-name], [data-quality-tag])")) {
        document.querySelector("#qualityTagModal .quality-tag-body")?.focus({preventScroll: true});
      }
      update();
    },
  };
  window.addEventListener("resize", update);
  window.addEventListener("pageshow", update);
  viewport?.addEventListener("resize", update);
  viewport?.addEventListener("scroll", update);
  document.addEventListener("focusin", update);
  document.addEventListener("focusout", () => setTimeout(update, 60));
  update();
})();
