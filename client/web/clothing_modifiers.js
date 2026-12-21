/* 修饰语组合：自由选择修饰语，替换主体已有的同组前缀。 */
(function (global) {
  "use strict";
  function allowed(base, modifier) {
    return Boolean(base && modifier);
  }

  function compose(base, picks, index, order) {
    const byName = index || new Map();
    const chosen = [];
    for (const name of picks || []) {
      const item = byName.get(String(name).toLowerCase());
      if (allowed(base, item)) chosen.push(item);
    }
    if (!chosen.length) return String(base);
    const replaced = new Set(chosen.map(m => m.group));
    const prefixes = [];
    for (const item of byName.values()) {
      for (const name of [item.en, ...(item.aliases || [])]) {
        if (name) prefixes.push({ name: String(name).toLowerCase(), item });
      }
    }
    prefixes.sort((a, b) => b.name.length - a.name.length);
    let rest = String(base).trim();
    const kept = [];
    // 只解析开头已知修饰语，绝不按任意子串删掉衣物主体。
    while (rest) {
      const low = rest.toLowerCase();
      const hit = prefixes.find(p => low.startsWith(p.name + " "));
      if (!hit) break;
      if (!replaced.has(hit.item.group)) kept.push(hit.item);
      rest = rest.slice(hit.name.length).trim();
    }
    const rank = new Map((order || []).map(([name], n) => [name, name === "cuts" ? -2 : name === "decorations" ? -1 : n]));
    const selected = [...kept, ...chosen].sort((a, b) => (rank.get(a.group) ?? 99) - (rank.get(b.group) ?? 99));
    const seen = new Set();
    const words = selected.map(m => m.en).filter(s => {
      const key = s.toLowerCase();
      if (seen.has(key)) return false;
      seen.add(key); return true;
    });
    return [...words, rest].filter(Boolean).join(" ");
  }

  // 只对完整输出查证据；不能拿单个前缀或主体的热度替代整个组合。
  function evidence(text, data) {
    const key = String(text).trim().toLowerCase().replaceAll("_", " ");
    const counts = data?.counts?.[key] || [0, 0];
    const limits = data?.common_thresholds || { danbooru_posts: 100, unique_prompts: 5 };
    return { posts: counts[0], prompts: counts[1], common: counts[0] >= limits.danbooru_posts || counts[1] >= limits.unique_prompts };
  }

  global.SDClothingMods = { allowed, compose, evidence };
})(typeof window !== "undefined" ? window : globalThis);
