/* 词库选词的排序规则 —— 纯函数，不碰 DOM，方便单独跑自检。

   规则（三档，档内各有自己的顺序）：
     1. LoRA 触发词（按当前实装 LoRA 的顺序）；
     2. 自定义词条；
     3. 词库词 —— 按「分类在词库里的先后 → 条目在该分类里的先后」，
        分类顺序就是词库侧栏的顺序（本来就是按写提示词的先后定的）。
     例外：触发词如果本身也是词库词，就按词库词的位置算，不往前挤。
     手写的词（不属于以上三档）不参与排序，留在原来的位置。
     修饰语拼标签按「颜色 → 花纹 → 材质 → 主语」，和点击先后无关
     （white + lace + hoodie → "white lace hoodie"）。

   为什么要单独一个文件：这段规则最容易被改坏，独立成纯函数就能直接用 node 跑测试。 */
(function (global) {
  "use strict";

  // 三档顺序：LoRA 触发词 → 自定义词条 → 词库词（手写的词不参与排序）
  const TRIGGER_BASE = 0;
  const CUSTOM_BASE = 1000;
  const LIBRARY_BASE = 2000;

  // 返回 [档位序号, 档内序号]；不属于这三档的词返回 null（不参与排序）
  function termKey(text, index, combos, customs, triggers) {
    let low = String(text == null ? "" : text).trim().toLowerCase();
    const weighted = low.match(/^\(([^()]*(?:\([^()]*\)[^()]*)*):\s*[+-]?(?:\d+(?:\.\d*)?|\.\d+)\)$/);
    if (weighted) low = weighted[1].trim();
    if (!low) return null;
    const libraryHit = index && typeof index.get === "function" ? index.get(low) : null;
    const triggerRank = triggers && typeof triggers.get === "function"
      ? triggers.get(low) : undefined;
    const isTrigger = triggerRank !== undefined && triggerRank !== null;
    // 1) LoRA 触发词档；如果它本身也是词库词，就按词库词算（见文件头例外）
    if (isTrigger && !libraryHit) return [TRIGGER_BASE + Number(triggerRank), 0];
    if (isTrigger && libraryHit) {
      return [LIBRARY_BASE + Number(libraryHit.catIndex ?? 9990),
              Number(libraryHit.itemIndex ?? 0)];
    }
    // 2) 自定义词条
    const list = customs || [];
    for (let i = 0; i < list.length; i += 1) {
      const parts = String((list[i] && list[i].text) || "")
        .split(",").map((s) => s.trim().toLowerCase());
      const at = parts.indexOf(low);
      if (at >= 0) return [CUSTOM_BASE + i, at];
    }
    // 3) 词库词；修饰语拼出来的标签按主语所在分类排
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

  // 只重排「词库来的词」：手写的词留在原来的下标上，词库词按规则填回这些位置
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

  // 修饰语排序：颜色 → 花纹 → 材质；同组内保持点击顺序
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
