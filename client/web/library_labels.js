/* Community name display: show no category, English, number, or explanatory suffix; use only reviewed labels with sources, keep the original text for duplicates without reliable matches and count them for review, and never rewrite the raw vocabulary or the English used for generation. */
(function (global) {
  "use strict";

  function norm(text) {
    return String(text == null ? "" : text)
      .normalize("NFKC")
      .replace(/\s+/g, " ")
      .trim();
  }

  function decorate(categories, reviewed = {}) {
    const source = Array.isArray(categories) ? categories : [];
    const rows = [];
    const byPosition = new Map();
    source.forEach((cat, catIndex) => {
      (cat.items || []).forEach((item, itemIndex) => {
        const entry = (reviewed.entries || {})[norm(item.en).toLowerCase()];
        const valid = entry && entry.status === "reviewed" && norm(entry.label)
          && Array.isArray(entry.sources) && entry.sources.some((url) => /^https:\/\//.test(url));
        rows.push({ cat, catIndex, item, itemIndex,
          jp: norm(valid ? entry.label : item.jp), en: norm(item.en), entry: valid ? entry : null });
        byPosition.set(`${catIndex}:${itemIndex}`, rows[rows.length - 1]);
      });
    });

    const groups = new Map();
    rows.forEach((row) => {
      if (!row.jp) return;
      const key = row.jp.toLowerCase();
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(row);
    });

    const meta = new Map();
    let duplicateGroups = 0;
    let duplicateRows = 0;
    groups.forEach((group) => {
      if (group.length < 2) return;
      duplicateGroups += 1;
      duplicateRows += group.length;
      group.forEach((row) => {
        meta.set(`${row.catIndex}:${row.itemIndex}`, true);
      });
    });

    const output = source.map((cat, catIndex) => ({
      ...cat,
      items: (cat.items || []).map((item, itemIndex) => {
        const row = byPosition.get(`${catIndex}:${itemIndex}`);
        return { ...item, jp_display: row.entry ? row.entry.label : (item.jp || ""),
          label_source: row.entry ? row.entry.sources : [],
          label_pending: meta.has(`${catIndex}:${itemIndex}`) };
      }),
    }));

    return {
      categories: output,
      stats: {
        duplicate_groups: duplicateGroups,
        duplicate_rows: duplicateRows,
        display_labels: rows.length,
        community_labels: rows.filter((r) => r.entry && r.entry.label !== r.item.jp).length,
      },
    };
  }

  global.SDLibraryLabels = { decorate, norm };
})(typeof window !== "undefined" ? window : globalThis);
