package com.sdstudio.mobile;

import org.json.JSONArray;
import org.json.JSONObject;

/* Custom vocabulary reads and writes share one order so a saved new list cannot be overwritten by a late old read. */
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
            } catch (Exception ignored) { /* On connection failure, still use the last successfully saved lexicon. */ }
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
