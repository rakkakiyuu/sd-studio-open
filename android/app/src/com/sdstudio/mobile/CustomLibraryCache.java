package com.sdstudio.mobile;

import org.json.JSONArray;
import org.json.JSONObject;

/** 自定义词库读写共用顺序，防止保存后的新列表被迟到的旧读取覆盖。 */
final class CustomLibraryCache {
    interface Remote { JSONObject request(String method, JSONObject body) throws Exception; }
    private static final String PATH = "/api/library/custom";
    private final LocalGallery gallery;
    private final Remote remote;

    CustomLibraryCache(LocalGallery gallery, Remote remote) {
        this.gallery = gallery;
        this.remote = remote;
    }

    synchronized JSONObject read(boolean online) throws Exception {
        if (online) {
            try {
                JSONObject latest = remote.request("GET", null);
                if (latest.optJSONArray("items") != null) {
                    gallery.cache(PATH, latest);
                    return latest;
                }
            } catch (Exception ignored) { /* 连接失败时仍可使用上次保存成功的词库。 */ }
        }
        JSONObject cached = gallery.cached(PATH);
        return cached != null ? cached : new JSONObject().put("items", new JSONArray());
    }

    synchronized JSONObject write(JSONObject body) throws Exception {
        JSONObject result = remote.request("POST", body);
        if (result.optBoolean("ok") && result.optJSONArray("items") != null) {
            gallery.cache(PATH, new JSONObject().put("items", result.getJSONArray("items")));
        }
        return result;
    }
}
