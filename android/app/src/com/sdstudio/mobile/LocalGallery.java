package com.sdstudio.mobile;

import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.Uri;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.List;

/* Phone private gallery keyed by computer CA identity so IP changes keep images and different computers do not mix. */
final class LocalGallery extends SQLiteOpenHelper {
    final String scope;
    final File root;
    private final File originals, thumbs, extras, uploads;

    LocalGallery(Context context, String scope) {
        super(context, "sd-local.db", null, 1);
        this.scope = scope.matches("[0-9a-fA-F]{64}") ? scope.toLowerCase() : "unpaired";
        root = new File(context.getFilesDir(), "gallery/" + this.scope);
        originals = new File(root, "originals"); thumbs = new File(root, "thumbs");
        extras = new File(root, "extras"); uploads = new File(root, "uploads");
        for (File folder : new File[]{root, originals, thumbs, extras, uploads}) folder.mkdirs();
        try { new File(root, ".nomedia").createNewFile(); } catch (Exception ignored) {}
    }

    @Override public void onCreate(SQLiteDatabase db) {
        db.execSQL("CREATE TABLE images(server TEXT,id INTEGER,json TEXT,sha TEXT,bytes INTEGER,file TEXT,ready INTEGER DEFAULT 0,"
                + "prompt TEXT,negative TEXT,seed TEXT,model TEXT,source TEXT,favorite INTEGER,group_id TEXT,group_size INTEGER,group_index INTEGER,"
                + "PRIMARY KEY(server,id))");
        db.execSQL("CREATE INDEX image_groups ON images(server,group_id,group_index)");
        db.execSQL("CREATE TABLE responses(server TEXT,path TEXT,json TEXT,PRIMARY KEY(server,path))");
        db.execSQL("CREATE TABLE uploads(server TEXT,id TEXT,mime TEXT,remote_id TEXT,PRIMARY KEY(server,id))");
        db.execSQL("CREATE TABLE pending_favorites(server TEXT,id INTEGER,value INTEGER,PRIMARY KEY(server,id))");
    }
    @Override public void onUpgrade(SQLiteDatabase db, int before, int after) {}

    synchronized boolean accept(JSONObject incoming) throws Exception {
        JSONObject row = new JSONObject(incoming.toString());
        int id = row.getInt("id"); String sha = row.getString("image_sha256");
        if (id <= 0 || !sha.matches("[0-9a-f]{64}")) throw new IllegalArgumentException(UiText.t("图库元数据无效", "ギャラリーメタデータが無効です", "Invalid gallery metadata"));
        File file = originalTarget(id, sha);
        boolean ready = file.isFile() && file.length() == row.getLong("image_bytes");
        try (Cursor pending = getReadableDatabase().rawQuery(
                "SELECT value FROM pending_favorites WHERE server=? AND id=?", new String[]{scope, "" + id})) {
            if (pending.moveToFirst()) row.put("favorite", pending.getInt(0));
        }
        ContentValues values = new ContentValues();
        values.put("server", scope); values.put("id", id); values.put("json", row.toString());
        values.put("sha", sha); values.put("bytes", row.getLong("image_bytes")); values.put("file", file.getName());
        values.put("ready", ready ? 1 : 0);
        for (String field : new String[]{"prompt", "negative", "seed", "model", "source", "group_id"})
            values.put(field, row.optString(field, ""));
        String promptOrig = row.optString("prompt_original", "").trim();
        if (!promptOrig.isEmpty() && !promptOrig.equals(values.getAsString("prompt")))
            values.put("prompt", promptOrig + "\n" + values.getAsString("prompt"));
        values.put("favorite", row.optInt("favorite", 0)); values.put("group_size", row.optInt("group_size", 1));
        values.put("group_index", row.optInt("group_index", 0));
        getWritableDatabase().insertWithOnConflict("images", null, values, SQLiteDatabase.CONFLICT_REPLACE);
        return !ready;
    }

    File originalTarget(int id, String sha) {
        if (id <= 0 || !sha.matches("[0-9a-f]{64}")) throw new IllegalArgumentException(UiText.t("原图标识无效", "原画像 ID が無効です", "Invalid original image ID"));
        return new File(originals, id + "-" + sha + ".img");
    }
    synchronized void markReady(int id, String sha) {
        ContentValues values = new ContentValues(); values.put("ready", 1);
        getWritableDatabase().update("images", values, "server=? AND id=? AND sha=?", new String[]{scope, ""+id, sha});
    }
    JSONObject image(int id) throws Exception {
        try (Cursor row = getReadableDatabase().rawQuery("SELECT json FROM images WHERE server=? AND id=? AND ready=1", new String[]{scope, ""+id})) {
            return row.moveToFirst() ? new JSONObject(row.getString(0)) : null;
        }
    }
    File original(int id) {
        try (Cursor row = getReadableDatabase().rawQuery("SELECT file FROM images WHERE server=? AND id=? AND ready=1", new String[]{scope, ""+id})) {
            if (!row.moveToFirst()) return null;
            File file = new File(originals, row.getString(0));
            return file.isFile() ? file : null;
        }
    }

    JSONObject list(Uri uri) throws Exception {
        int limit = number(uri.getQueryParameter("limit"), 60, 1, 100);
        int offset = number(uri.getQueryParameter("offset"), 0, 0, Integer.MAX_VALUE);
        boolean grouped = "1".equals(uri.getQueryParameter("grouped"));
        String where = "server=? AND ready=1";
        List<String> args = new ArrayList<>(); args.add(scope);
        String query = uri.getQueryParameter("query");
        if (query != null && !query.trim().isEmpty()) {
            where += " AND (prompt LIKE ? OR negative LIKE ? OR seed LIKE ?)";
            for (int i=0;i<3;i++) args.add("%" + query.trim() + "%");
        }
        if ("1".equals(uri.getQueryParameter("favorite"))) where += " AND favorite=1";
        for (String field : new String[]{"model", "source"}) {
            String value = uri.getQueryParameter(field);
            if (value != null && !value.isEmpty()) { where += " AND " + field + "=?"; args.add(value); }
        }
        String key = "CASE WHEN group_size>1 AND group_id!='' THEN 'g:'||group_id ELSE 'i:'||id END";
        JSONArray items = new JSONArray(); int total;
        String[] bound = args.toArray(new String[0]);
        try (Cursor count = getReadableDatabase().rawQuery("SELECT COUNT(" + (grouped ? "DISTINCT " + key : "*") + ") FROM images WHERE " + where, bound)) {
            count.moveToFirst(); total = count.getInt(0);
        }
        String page = " LIMIT " + limit + " OFFSET " + offset;
        String sql = "SELECT json FROM images WHERE " + where + " ORDER BY id DESC" + page;
        if (grouped) {
            // Paginate by group only; matching the desktop behavior returns the whole group when any member matches, with one cursor to avoid querying the database per group.
            sql = "WITH page AS (SELECT " + key + " AS k, MAX(id) AS newest FROM images WHERE "
                    + where + " GROUP BY k ORDER BY newest DESC" + page + ") "
                    + "SELECT json, page.k FROM images JOIN page ON (" + key + ")=page.k "
                    + "WHERE server=? AND ready=1 ORDER BY newest DESC, group_index, id";
            args.add(scope);
        }
        try (Cursor rows = getReadableDatabase().rawQuery(sql, args.toArray(new String[0]))) {
            String previous = "";
            JSONArray members = null;
            while (rows.moveToNext()) {
                JSONObject row = new JSONObject(rows.getString(0));
                String group = grouped ? rows.getString(1) : "";
                if (!group.startsWith("g:")) {
                    items.put(row);
                    continue;
                }
                if (!group.equals(previous)) {
                    members = new JSONArray();
                    items.put(new JSONObject(row.toString()).put("members", members));
                    previous = group;
                }
                members.put(row);
            }
        }
        return new JSONObject().put("items", items).put("total", total).put("local", true);
    }

    synchronized boolean favorite(int id) throws Exception {
        JSONObject row = image(id);
        if (row == null) throw new IllegalArgumentException(UiText.t("本地没有这张图", "この画像は端末に保存されていません", "Image not found locally"));
        boolean value = row.optInt("favorite", 0) == 0;
        setFavorite(id,value);
        return value;
    }
    synchronized void setFavorite(int id, boolean value) throws Exception {
        JSONObject row = image(id);
        if (row == null) throw new IllegalArgumentException(UiText.t("本地没有这张图", "この画像は端末に保存されていません", "Image not found locally"));
        row.put("favorite", value ? 1 : 0);
        ContentValues image = new ContentValues(); image.put("json", row.toString()); image.put("favorite", value ? 1 : 0);
        ContentValues pending = new ContentValues(); pending.put("server", scope); pending.put("id", id); pending.put("value", value ? 1 : 0);
        SQLiteDatabase db = getWritableDatabase(); db.beginTransaction();
        try {
            db.update("images", image, "server=? AND id=?", new String[]{scope, ""+id});
            db.insertWithOnConflict("pending_favorites", null, pending, SQLiteDatabase.CONFLICT_REPLACE);
            db.setTransactionSuccessful();
        } finally { db.endTransaction(); }
    }
    JSONArray pendingFavorites() throws Exception {
        JSONArray items = new JSONArray();
        try (Cursor rows = getReadableDatabase().rawQuery("SELECT id,value FROM pending_favorites WHERE server=?", new String[]{scope})) {
            while (rows.moveToNext()) items.put(new JSONObject().put("id", rows.getInt(0)).put("value", rows.getInt(1)));
        }
        return items;
    }
    void favoriteSent(int id, int value) {
        getWritableDatabase().delete("pending_favorites", "server=? AND id=? AND value=?", new String[]{scope, ""+id, ""+value});
    }
    void remove(int id) {
        removeAll(new JSONArray().put(id));
    }
    synchronized void removeAll(JSONArray ids) {
        SQLiteDatabase db = getWritableDatabase();
        List<File> files = new ArrayList<>();
        db.beginTransaction();
        try {
            for (int i=0;i<ids.length();i++) {
                int id=ids.optInt(i);
                if(id<=0)continue;
                File file=original(id);if(file!=null)files.add(file);
                db.delete("images", "server=? AND id=?", new String[]{scope,""+id});
                db.delete("pending_favorites", "server=? AND id=?", new String[]{scope,""+id});
            }
            db.setTransactionSuccessful();
        } finally {db.endTransaction();}
        for(File file:files)file.delete();
    }

    void cache(String path, JSONObject data) {
        if ("/api/settings".equals(path)) {
            data.remove("civitai_token");
            data.remove("network_proxy");
        }
        cacheText(path, data.toString());
    }
    void cacheText(String path, String data) {
        ContentValues values = new ContentValues(); values.put("server", scope); values.put("path", path); values.put("json", data);
        getWritableDatabase().insertWithOnConflict("responses", null, values, SQLiteDatabase.CONFLICT_REPLACE);
    }
    void removeCachedText(String path) {
        getWritableDatabase().delete("responses", "server=? AND path=?", new String[]{scope, path});
    }
    JSONObject cached(String path) throws Exception {
        String text = cachedText(path);
        return text == null ? null : new JSONObject(text);
    }
    String cachedText(String path) {
        try (Cursor row = getReadableDatabase().rawQuery("SELECT json FROM responses WHERE server=? AND path=?", new String[]{scope, path})) {
            return row.moveToFirst() ? row.getString(0) : null;
        }
    }
    File extra(String path) throws Exception {
        return new File(extras, OfflineFiles.hex(MessageDigest.getInstance("SHA-256").digest(path.getBytes(StandardCharsets.UTF_8))));
    }
    File upload(String id) {
        if (!id.matches("local-[a-f0-9]{32}\\.[a-z]+")) throw new IllegalArgumentException(UiText.t("参考图标识无效", "参照画像 ID が無効です", "Invalid reference image ID"));
        return new File(uploads, id);
    }
    void saveUpload(String id, String mime) {
        ContentValues v = new ContentValues(); v.put("server", scope); v.put("id", id); v.put("mime", mime); v.put("remote_id", "");
        getWritableDatabase().insertWithOnConflict("uploads", null, v, SQLiteDatabase.CONFLICT_REPLACE);
    }
    String remoteUpload(String id) {
        try (Cursor row = getReadableDatabase().rawQuery("SELECT remote_id FROM uploads WHERE server=? AND id=?", new String[]{scope,id})) {
            return row.moveToFirst() ? row.getString(0) : "";
        }
    }
    void mappedUpload(String id, String remote) {
        ContentValues v = new ContentValues(); v.put("remote_id", remote);
        getWritableDatabase().update("uploads", v, "server=? AND id=?", new String[]{scope,id});
    }
    void clearRemoteUpload(String id) {
        mappedUpload(id, "");
    }
    synchronized File thumbnail(int id) throws Exception {
        File source = original(id); if (source == null) return null;
        File target = new File(thumbs, source.getName() + ".jpg");
        if (target.isFile()) return target;
        BitmapFactory.Options options = new BitmapFactory.Options(); options.inJustDecodeBounds = true;
        BitmapFactory.decodeFile(source.getPath(), options);
        options.inSampleSize = 1;
        while (Math.max(options.outWidth, options.outHeight) / options.inSampleSize > 512) options.inSampleSize *= 2;
        options.inJustDecodeBounds = false;
        Bitmap bitmap = BitmapFactory.decodeFile(source.getPath(), options);
        if (bitmap == null) throw new IllegalArgumentException(UiText.t("本地图片无法解码", "ローカル画像をデコードできません", "Could not decode local image"));
        File partial = new File(target.getPath()+".part");
        try {
            try (FileOutputStream output = new FileOutputStream(partial)) {
                if (!bitmap.compress(Bitmap.CompressFormat.JPEG, 88, output)) throw new java.io.IOException(UiText.t("列表预览生成失败", "サムネイルの生成に失敗しました", "Failed to generate thumbnail"));
            }
            if (!partial.renameTo(target)) throw new java.io.IOException(UiText.t("列表预览未完成", "サムネイルの保存が完了しませんでした", "Thumbnail save incomplete"));
        } finally { bitmap.recycle(); partial.delete(); }
        return target;
    }
    JSONObject stats() throws Exception {
        try (Cursor row = getReadableDatabase().rawQuery("SELECT COUNT(*),COALESCE(SUM(bytes),0) FROM images WHERE server=? AND ready=1", new String[]{scope})) {
            row.moveToFirst(); return new JSONObject().put("count", row.getInt(0)).put("bytes", row.getLong(1)).put("scope", scope);
        }
    }
    synchronized void clearImages() {
        getWritableDatabase().delete("images", "server=?", new String[]{scope});
        for (File folder : new File[]{originals, thumbs}) {
            File[] files = folder.listFiles();
            if (files != null) for (File file : files) if (file.isFile()) file.delete();
        }
    }
    private int extraWrites = 0;
    synchronized void pruneExtrasIfNeeded() {
        if (++extraWrites % 32 != 0) return;
        File[] files = extras.listFiles();
        if (files == null || files.length == 0) return;
        long maxBytes = 256L * 1024 * 1024;
        int maxFiles = 2048;
        List<File> list = new ArrayList<>();
        long total = 0;
        for (File file : files) {
            if (file.isFile()) {
                list.add(file);
                total += file.length();
            }
        }
        if (list.size() <= maxFiles && total <= maxBytes) return;
        java.util.Collections.sort(list, (a, b) -> Long.compare(a.lastModified(), b.lastModified()));
        int index = 0;
        while (index < list.size() && (list.size() - index > maxFiles || total > maxBytes)) {
            File oldest = list.get(index++);
            long size = oldest.length();
            if (oldest.delete()) total = Math.max(0, total - size);
        }
    }
    static int number(String text, int fallback, int low, int high) {
        try { return Math.max(low, Math.min(high, Integer.parseInt(text))); } catch (Exception e) { return fallback; }
    }
}
