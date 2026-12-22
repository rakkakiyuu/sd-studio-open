/* Modifier combination freely selects modifiers and replaces existing same-group prefixes on the subject. */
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
    // Parse only known leading modifiers and never delete the garment subject using an arbitrary substring.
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

  // Check evidence only for complete output; do not substitute the popularity of a single prefix or subject for the whole combination.
  function evidence(text, data) {
    const key = String(text).trim().toLowerCase().replaceAll("_", " ");
    const counts = data?.counts?.[key] || [0, 0];
    const limits = data?.common_thresholds || { danbooru_posts: 100, unique_prompts: 5 };
    return { posts: counts[0], prompts: counts[1], common: counts[0] >= limits.danbooru_posts || counts[1] >= limits.unique_prompts };
  }

  global.SDClothingMods = { allowed, compose, evidence };
})(typeof window !== "undefined" ? window : globalThis);
