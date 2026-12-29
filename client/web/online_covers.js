/* Online covers: load only visible cards and persist covers locally; keep them after rendering completes or pages change to avoid repeated requests hitting platform rate limits. */
(function () {
  let current;
  const CACHE_NAME = "sd-online-covers-v1";
  const memoryCache = new Map();
  const memoryLimit = 32 * 1024 * 1024;
  const memoryMaxItems = 300;
  let memorySize = 0;
  let cacheBucketPromise = null;
  let blockedUntil = 0;

  function isLocalShell() {
    return document.documentElement.classList.contains("local-shell");
  }

  function persistentCache() {
    if (isLocalShell() || typeof window.caches?.open !== "function") return Promise.resolve(null);
    if (!cacheBucketPromise) {
      cacheBucketPromise = window.caches.open(CACHE_NAME).catch(() => null);
    }
    return cacheBucketPromise;
  }

  function rememberMemory(url, blob) {
    if (!url || !blob || blob.size > memoryLimit) return null;
    const existing = memoryCache.get(url);
    if (existing) {
      memoryCache.delete(url);
      memoryCache.set(url, existing);
      return existing.objectUrl;
    }
    while (memorySize + blob.size > memoryLimit || memoryCache.size >= memoryMaxItems) {
      const oldestEntry = memoryCache.entries().next().value;
      if (!oldestEntry) break;
      const [key, oldest] = oldestEntry;
      memoryCache.delete(key);
      memorySize = Math.max(0, memorySize - oldest.size);
      URL.revokeObjectURL(oldest.objectUrl);
    }
    const objectUrl = URL.createObjectURL(blob);
    memoryCache.set(url, { objectUrl, size: blob.size });
    memorySize += blob.size;
    return objectUrl;
  }

  function evictMemory(url) {
    const existing = memoryCache.get(url);
    if (!existing) return;
    memoryCache.delete(url);
    memorySize = Math.max(0, memorySize - existing.size);
    URL.revokeObjectURL(existing.objectUrl);
  }

  async function readPersistent(url) {
    const bucket = await persistentCache();
    if (!bucket) return null;
    try {
      const response = await bucket.match(url);
      if (!response || !response.ok) return null;
      const blob = await response.blob();
      if (!blob || !blob.size) return null;
      return blob;
    } catch {
      return null;
    }
  }

  const persistentMaxItems = 1500;
  let persistentWrites = 0;

  async function writePersistent(url, blob, contentType) {
    const bucket = await persistentCache();
    if (!bucket || !blob || !blob.size) return;
    try {
      await bucket.put(url, new Response(blob, {
        status: 200,
        headers: {
          "Content-Type": contentType || blob.type || "image/jpeg",
          "Cache-Control": "private, max-age=15552000, immutable",
        },
      }));
      if (++persistentWrites % 32 === 0) {
        const keys = await bucket.keys();
        if (keys.length > persistentMaxItems) {
          const drop = keys.slice(0, keys.length - persistentMaxItems);
          await Promise.all(drop.map(req => bucket.delete(req).catch(() => {})));
        }
      }
    } catch {
      // Silently fall back to memory and server disk cache when storage quota is low or the browser restricts storage.
    }
  }

  async function removePersistent(url) {
    const bucket = await persistentCache();
    if (!bucket) return;
    try { await bucket.delete(url); } catch {}
  }

  function clear(root) {
    if (!current || (root && current.root !== root)) return;
    current.stopped = true;
    current.observer?.disconnect();
    current.timers.forEach(clearTimeout);
    current.items.forEach(({ image, controller, tempBlob }) => {
      controller?.abort();
      if (tempBlob) URL.revokeObjectURL(tempBlob);
      image.onload = image.onerror = null;
      image.removeAttribute("src");
    });
    current = null;
  }

  function mount(root, options = {}) {
    const append = options.append === true;
    if (!append || (current && current.root !== root)) clear();
    const state = current = current || {
      root, stopped: false, active: 0, queue: [], items: [], timers: new Set(),
    };
    if (append && Array.isArray(options.elements) && !options.elements.length) return;
    function enqueue(item) {
      if (state.stopped || item.queued || item.loading || item.done) return;
      item.queued = true; state.queue.push(item); pump();
    }
    function pump() {
      const limit = isLocalShell() ? 4 : 6;
      while (!state.stopped && state.active < limit && state.queue.length) {
        const item = state.queue.shift();
        item.queued = false; item.loading = true; state.active++;
        const { image, button } = item;
        image.hidden = true;
        if (button) button.hidden = true;
        const finish = (success, opts = {}) => {
          if (state.stopped || !item.loading) return;
          item.loading = false; state.active--;
          image.onload = image.onerror = null;
          if (item.tempBlob) { URL.revokeObjectURL(item.tempBlob); item.tempBlob = null; }
          if (!success && item.cachedUrl) {
            evictMemory(item.cachedUrl);
            removePersistent(item.cachedUrl);
          }
          if (success) {
            if (item.pendingPersist) {
              const { url: cacheKey, blob, contentType } = item.pendingPersist;
              writePersistent(cacheKey, blob, contentType);
            }
            item.done = true; image.hidden = false;
          } else if (opts.rateLimited) {
            item.pendingPersist = null;
            image.removeAttribute("src");
            image.hidden = true;
            if (button) button.hidden = false;
          } else if (++item.index < item.urls.length || item.round < 2) {
            item.pendingPersist = null;
            image.removeAttribute("src");
            if (item.index < item.urls.length) enqueue(item);
            else {
              item.index = 0;
              item.round++;
              const delay = item.round === 1 ? 1200 : 2500;
              const timer = setTimeout(() => { state.timers.delete(timer); enqueue(item); }, delay);
              state.timers.add(timer);
            }
          } else {
            image.hidden = true;
            if (button) button.hidden = false;
          }
          item.cachedUrl = null;
          item.pendingPersist = null;
          pump();
        };
        image.onload = () => finish(true);
        image.onerror = () => finish(false);
        const base = item.urls[item.index];
        const url = base + (item.round ? "&retry=1" : "");

        // Prefer the in-memory cache first so paging, filtering, and redraws do not re-request the network or bridge.
        const inMemory = !item.round && memoryCache.get(base);
        if (inMemory) {
          memoryCache.delete(base);
          memoryCache.set(base, inMemory);
          item.cachedUrl = base;
          image.src = inMemory.objectUrl;
          continue;
        }
        if (Date.now() < blockedUntil) {
          finish(false, { rateLimited: true });
          continue;
        }

        // 2. Load and persist cache through fetch uniformly: on web prefer browser Cache Storage then request and store server data; on Android use the native async gateway and OfflineClient to persist on local disk.
        item.controller = new AbortController();
        const signal = item.controller.signal;
        (async () => {
          if (!item.round && !isLocalShell()) {
            const stored = await readPersistent(base);
            if (state.stopped || signal.aborted) return;
            if (stored) {
              const objectUrl = rememberMemory(base, stored);
              item.cachedUrl = base;
              if (objectUrl) image.src = objectUrl;
              else image.src = item.tempBlob = URL.createObjectURL(stored);
              return;
            }
          }
          if (Date.now() < blockedUntil) {
            finish(false, { rateLimited: true });
            return;
          }
          const response = await fetch(url, { signal });
          if (response.status === 429) {
            const retryAfter = Math.max(15, Number(response.headers.get("Retry-After")) || 15);
            blockedUntil = Math.max(blockedUntil, Date.now() + retryAfter * 1000);
            // Existing retry timers will hit the cooldown gate and restore their buttons.
            finish(false, { rateLimited: true });
            return;
          }
          if (!response.ok || !response.headers.get("Content-Type")?.startsWith("image/")) {
            throw new Error();
          }
          const contentType = response.headers.get("Content-Type") || "image/jpeg";
          const blob = await response.blob();
          if (state.stopped || signal.aborted) return;
          const objectUrl = rememberMemory(base, blob);
          item.cachedUrl = base;
          if (!isLocalShell()) {
            item.pendingPersist = { url: base, blob, contentType };
          }
          if (objectUrl) image.src = objectUrl;
          else image.src = item.tempBlob = URL.createObjectURL(blob);
        })().catch(() => finish(false));
      }
    }
    const added = [];
    const seen = new Set();
    const scopes = options.elements?.length ? options.elements : [root];
    for (const scope of scopes) {
      const images = scope.matches?.("[data-online-cover]") ? [scope]
        : scope.querySelectorAll("[data-online-cover]");
      for (const image of images) {
        if (seen.has(image)) continue;
        seen.add(image);
        const button = image.parentElement.querySelector(".cover-retry");
        const urls = image.dataset.onlinePreviews ? JSON.parse(image.dataset.onlinePreviews) : [image.dataset.onlineCover];
        const item = { image, button, urls, index: 0, round: 0 };
        state.items.push(item);
        added.push(item);
        if (button) button.onclick = event => {
          event.preventDefault(); event.stopPropagation();
          if (!state.stopped) { item.index = 0; item.round = 1; enqueue(item); }
        };
      }
    }
    if (typeof IntersectionObserver === "function") {
      state.observer ||= new IntersectionObserver(entries => {
        for (const entry of entries) if (entry.isIntersecting) {
          const item = state.items.find(item => item.image.parentElement === entry.target);
          if (item) { state.observer.unobserve(entry.target); enqueue(item); }
        }
      }, { rootMargin: "480px" });
      added.forEach(item => state.observer.observe(item.image.parentElement));
    } else added.forEach(enqueue);
  }
  window.SDOnlineCovers = { mount, clear };
})();
