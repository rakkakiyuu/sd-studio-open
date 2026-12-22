/* Lexicon selection sorting rules as a pure function with no DOM for standalone self-tests: 1) LoRA trigger words in active LoRA order; 2) custom entries; 3) lexicon words by lexicon category order then item order within the category; trigger words that are also lexicon words use the lexicon position, and hand-written words outside these three tiers keep their place; modifier tags combine as color, pattern, material, subject regardless of click order (white plus lace plus hoodie becomes white lace hoodie); separate file because these rules are easily broken and a pure function runs directly under node. */
(function (global) {
  "use strict";

  // Order LoRA triggers, custom terms, then lexicon terms, leaving hand-written terms unsorted.
  const TRIGGER_BASE = 0;
  const CUSTOM_BASE = 1000;
  const LIBRARY_BASE = 2000;

  // Return the tier index and within-tier index, or null for words outside the three tiers so they are not sorted.
  function termKey(text, index, combos, customs, triggers) {
    let low = String(text == null ? "" : text).trim().toLowerCase();
    const weighted = low.match(/^\(([^()]*(?:\([^()]*\)[^()]*)*):\s*[+-]?(?:\d+(?:\.\d*)?|\.\d+)\)$/);
    if (weighted) low = weighted[1].trim();
    if (!low) return null;
    const libraryHit = index && typeof index.get === "function" ? index.get(low) : null;
    const triggerRank = triggers && typeof triggers.get === "function"
      ? triggers.get(low) : undefined;
    const isTrigger = triggerRank !== undefined && triggerRank !== null;
    // 1) LoRA trigger tier; if it is also a lexicon term, count it as lexicon per the file header exception.
    if (isTrigger && !libraryHit) return [TRIGGER_BASE + Number(triggerRank), 0];
    if (isTrigger && libraryHit) {
      return [LIBRARY_BASE + Number(libraryHit.catIndex ?? 9990),
              Number(libraryHit.itemIndex ?? 0)];
    }
    // 2) Custom entries.
    const list = customs || [];
    for (let i = 0; i < list.length; i += 1) {
      const parts = String((list[i] && list[i].text) || "")
        .split(",").map((s) => s.trim().toLowerCase());
      const at = parts.indexOf(low);
      if (at >= 0) return [CUSTOM_BASE + i, at];
    }
    // 3) Vocabulary words and modifier-composed tags sort by the category of the subject.
    if (libraryHit) {
      return [LIBRARY_BASE + Number(libraryHit.catIndex ?? 9990),
              Number(libraryHit.itemIndex ?? 0)];
    }
    const combo = combos && typeof combos.get === "function" ? combos.get(low) : null;
    if (combo) {
      const base = index && typeof index.get === "function"
        ? index.get(String(combo.base || "").toLowerCase()) : null;
      return base
        ? [LIBRARY_BASE + Number(base.catIndex ?? 9990), Number(base.itemIndex ?? 0)]
        : [LIBRARY_BASE + 9991, 0];
    }
    return null;
  }

  // Reorder only lexicon-derived words: hand-written words stay at original indices and lexicon words refill those positions by the rules.
  function sortTerms(parts, index, combos, customs, triggers) {
    const source = parts || [];
    const slots = [];
    source.forEach((part, position) => {
      const key = termKey(part, index, combos, customs, triggers);
      if (key) slots.push({ part, position, key });
    });
    if (slots.length < 2) return source.slice();
    const sorted = slots.slice().sort((a, b) =>
      (a.key[0] - b.key[0]) || (a.key[1] - b.key[1]) || (a.position - b.position));
    const before = slots.map((slot) => String(slot.part).toLowerCase()).join("\u0000");
    const after = sorted.map((slot) => String(slot.part).toLowerCase()).join("\u0000");
    if (before === after) return source.slice();
    const out = source.slice();
    slots.forEach((slot, i) => { out[slot.position] = sorted[i].part; });
    return out;
  }

  // Sort modifiers as color then pattern then material, keeping click order within each group.
  function orderedMods(mods, modIndex, groupOrder) {
    const rank = new Map((groupOrder || []).map(([key], index) => [key, index]));
    const list = (mods || []).slice();
    return list.slice().sort((a, b) => {
      const groupOf = (name) => (modIndex && typeof modIndex.get === "function"
        ? (modIndex.get(String(name).toLowerCase()) || {}).group : undefined);
      const rankA = rank.has(groupOf(a)) ? rank.get(groupOf(a)) : 99;
      const rankB = rank.has(groupOf(b)) ? rank.get(groupOf(b)) : 99;
      if (rankA !== rankB) return rankA - rankB;
      return list.indexOf(a) - list.indexOf(b);
    });
  }

  global.SDLibOrder = { termKey, sortTerms, orderedMods };
})(typeof window !== "undefined" ? window : globalThis);
