/* Android local mode sends LoRA covers to the native gateway cache ahead of time, enabled only in the phone shell while desktop browsers keep native lazy loading. */
(function () {
  "use strict";

  const MAX_PARALLEL = 2;
  const queued = new Set();
  const completed = new Set();
  const inFlight = new Map();
  const queue = [];
  let running = 0;
  let paused = false;

  function coverUrl(lora) {
    if (!lora?.cover) return "";
    const name = lora.base || lora.name;
    if (!name) return "";
    return `/api/lora/cover?name=${encodeURIComponent(name)}&v=${lora.cover_ver || 0}`;
  }

  function pump() {
    if (paused) return;
    while (running < MAX_PARALLEL && queue.length) {
      const url = queue.shift();
      running += 1;
      const controller = new AbortController();
      inFlight.set(url, controller);
      fetch(url, { cache: "force-cache", signal: controller.signal })
        .then((response) => {
          if (!response.ok) throw new Error(`HTTP ${response.status}`);
          return response.arrayBuffer();
        })
        .then(() => {
          queued.delete(url);
          completed.add(url);
        })
        .catch(() => {
          // On disconnect or a corrupt item, allow retry on the next resource refresh instead of marking it permanently completed.
          queued.delete(url);
          // Actively yield local gateway threads when switching to the online download page, then resume offline prefetch on return.
          if (paused && !completed.has(url)) {
            queued.add(url);
            queue.push(url);
          }
        })
        .finally(() => {
          inFlight.delete(url);
          running -= 1;
          pump();
        });
    }
  }

  function prefetch(loras) {
    if (!window.SDLocal?.active || paused) return 0;
    let added = 0;
    for (const lora of Array.isArray(loras) ? loras : []) {
      const url = coverUrl(lora);
      if (!url || completed.has(url) || queued.has(url)) continue;
      queued.add(url);
      queue.push(url);
      added += 1;
    }
    pump();
    return added;
  }

  function setOnlineMode(online) {
    paused = !!online;
    if (paused) {
      for (const controller of inFlight.values()) controller.abort();
    } else {
      pump();
    }
  }

  window.SDLoraCache = { coverUrl, prefetch, setOnlineMode };
})();
