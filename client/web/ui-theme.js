/* Web pages stay light, while Android appearance can follow the system or be set manually. */
(function () {
  const root = document.documentElement;
  const shell = window.SDShell;
  if (!shell) {
    root.classList.add("theme-light");
    root.style.colorScheme = "light";
    return;
  }
  const media = matchMedia("(prefers-color-scheme: dark)");
  const key = "sd-ui-theme";
  const options = ["system", "light", "dark"];
  function nativePreference() {
    if (typeof shell.uiThemePreference !== "function") return "";
    try {
      const value = String(shell.uiThemePreference() || "");
      return options.includes(value) ? value : "";
    } catch (_) {
      return "";
    }
  }
  let preference = "system";
  const native = nativePreference();
  if (native) preference = native;
  else {
    try {
      const saved = localStorage.getItem(key);
      if (options.includes(saved)) preference = saved;
    } catch (_) { /* Temporary switching still works when storage is unavailable. */ }
  }

  function apply() {
    const systemDark = shell.systemDarkMode?.() ?? true;
    const dark = preference === "system" ? systemDark : preference === "dark";
    root.classList.toggle("theme-dark", dark);
    root.classList.toggle("theme-light", !dark);
    root.style.colorScheme = dark ? "dark" : "light";
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", dark ? "#151515" : "#faf8fc");
    shell.setUiTheme?.(dark);
    document.querySelectorAll("[data-ui-theme]").forEach(select => { select.value = preference; });
  }
  function bind() {
    document.querySelectorAll("[data-ui-theme]").forEach(select => {
      select.addEventListener("change", () => {
        if (!options.includes(select.value)) return;
        preference = select.value;
        try { localStorage.setItem(key, preference); } catch (_) {}
        shell.setUiThemePreference?.(preference);
        apply();
        document.dispatchEvent(new CustomEvent("sd-themechange", {detail: {preference}}));
      });
    });
    if (!native) {
      try {
        const previous = localStorage.getItem(key);
        if (options.includes(previous)) shell.setUiThemePreference?.(previous);
      } catch (_) { /* No old preference to migrate. */ }
    }
    apply();
  }
  apply();
  media.addEventListener("change", apply);
  window.addEventListener("sd-system-theme", apply);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bind, {once: true});
  else bind();
})();

