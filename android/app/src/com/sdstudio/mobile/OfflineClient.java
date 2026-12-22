package com.sdstudio.mobile;

import android.content.Context;
import android.net.Uri;
import android.graphics.BitmapFactory;
import android.util.Base64;
import android.webkit.WebResourceResponse;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.HashSet;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLSocketFactory;

/* API gateway for local pages: local images never use the network, while computer requests keep mutual certificate authentication. */
final class OfflineClient {
    static final String HOST = "appassets.androidplatform.net";
    static final String HOME = "https://" + HOST + "/index.html";
    static final String LORA_FAVORITES_CACHE = "/local/lora-favorites";
    interface Listener { void changed(JSONObject state); }
    final LocalGallery gallery;
    private final CustomLibraryCache customLibrary;
    final ExecutorService requests = Executors.newFixedThreadPool(4);
    final ExecutorService galleryRequests = Executors.newSingleThreadExecutor();
    final CatalogRequests catalog = new CatalogRequests();
    final ExecutorService onlineCovers = Executors.newFixedThreadPool(3);
    private final ScheduledExecutorService worker = Executors.newSingleThreadScheduledExecutor();
    private final ScheduledExecutorService heartbeats = Executors.newSingleThreadScheduledExecutor();
    private final AtomicBoolean syncRequested = new AtomicBoolean();
    private final ExecutorService recentImages = Executors.newSingleThreadExecutor();
    private final AtomicBoolean recentImagePending = new AtomicBoolean();
    private final Set<Integer> imagesInFlight = ConcurrentHashMap.newKeySet();
    private volatile int recentFailedId;
    private volatile long recentRetryAt;
    private int missedHeartbeats;
    private volatile boolean gallerySyncFailed;
    private final Set<HttpURLConnection> connections = Collections.synchronizedSet(new HashSet<>());
    private final Object[] binaryLocks = new Object[16];
    private final AtomicBoolean syncing = new AtomicBoolean();
    private final Context context;
    private final Store store;
    private final SSLSocketFactory factory;
    private final Listener listener;
    private volatile boolean stopped, connected;
    private volatile String message = "", heartbeatError = "", lastBoot = "";
    private volatile long lastSync, lastCatalog;
    private volatile long galleryOperationUntil;
    void galleryOperation(boolean active) {
        boolean wasActive=galleryOperationUntil>System.currentTimeMillis();
        galleryOperationUntil=active?System.currentTimeMillis()+15000:0;
        if(active&&!wasActive)galleryCacheRevision++;
        if(!active&&wasActive)sync();
    }
    private boolean galleryOperationActive(){return System.currentTimeMillis()<galleryOperationUntil;}
    private volatile int total;
    private static final String GALLERY_CACHE_POLICY = "/local/gallery-cache-policy";
    private volatile String galleryCachePolicy;
    private volatile int galleryCacheRevision;
    private final Object galleryPolicyLock = new Object();

    OfflineClient(Context context, Store store, SSLSocketFactory factory, Listener listener) {
        this.context = context; this.store = store; this.factory = factory; this.listener = listener;
        gallery = new LocalGallery(context, store.localScope());
        // Legacy mobile cache migration removes only PC download credentials while keeping pending synced edits.
        try {
            JSONObject saved = gallery.cached("/api/settings");
            if (saved != null && (saved.has("civitai_token") || saved.has("network_proxy"))) {
                gallery.cache("/api/settings", saved);
            }
        } catch (Exception ignored) {
            // A corrupted cache is replaced by the next sync.
        }
        String cachedPolicy = gallery.cachedText(GALLERY_CACHE_POLICY);
        galleryCachePolicy = cachedPolicy == null ? "0" : cachedPolicy;
        String cachedBoot = gallery.cachedText("/local/server-boot");
        if (cachedBoot != null) lastBoot = cachedBoot;
        customLibrary = new CustomLibraryCache(gallery,
                (method, body) -> remoteJson(method, "/api/library/custom", body));
        heartbeats.scheduleWithFixedDelay(this::heartbeat, 0, 5, TimeUnit.SECONDS);
        worker.scheduleWithFixedDelay(this::tick, 0, 5, TimeUnit.SECONDS);
    }

    static final class Result {
        final int code; final String mime; final byte[] data; final File file;
        Result(int code, String mime, byte[] data, File file) { this.code=code; this.mime=mime; this.data=data; this.file=file; }
        static Result json(JSONObject value) { return new Result(200,"application/json",value.toString().getBytes(StandardCharsets.UTF_8),null); }
        static Result error(String message, int status) {
            try { return new Result(status,"application/json",new JSONObject().put("ok",false).put("error",message).toString().getBytes(StandardCharsets.UTF_8),null); }
            catch (Exception e) { return new Result(500,"text/plain",new byte[0],null); }
        }
        InputStream stream() throws Exception { return file == null ? new ByteArrayInputStream(data) : new FileInputStream(file); }
        byte[] bytes() throws Exception {
            if (file == null) return data;
            try (InputStream input = stream(); ByteArrayOutputStream out = new ByteArrayOutputStream()) {
                byte[] part = new byte[65536]; int count;
                while ((count=input.read(part))!=-1) out.write(part,0,count);
                return out.toByteArray();
            }
        }
        WebResourceResponse web() throws Exception { return web("no-store"); }
        WebResourceResponse web(String cache) throws Exception {
            return new WebResourceResponse(mime,"UTF-8",code,code < 400 ? "OK" : "Unavailable",
                    Collections.singletonMap("Cache-Control",cache),stream());
        }
    }

    boolean paired() { return store.paired() && factory != null; }
    boolean paused() { return "true".equals(gallery.cachedText("/local/paused")); }
    void pause(boolean value) { gallery.cacheText("/local/paused", ""+value); if (!value) sync(); notifyState(); }
    void setGalleryCacheEnabled(boolean enabled) {
        synchronized (galleryPolicyLock) {
            if (enabled == galleryCacheEnabled()) return;
            saveGalleryCachePolicy(enabled ? "pending" : "off");
            galleryCacheRevision++;
        }
        notifyState();
        if (enabled) sync();
    }
    private boolean galleryCacheEnabled() { return !"off".equals(galleryCachePolicy); }
    private void saveGalleryCachePolicy(String policy) {
        gallery.cacheText(GALLERY_CACHE_POLICY, policy);
        galleryCachePolicy = policy;
    }
    void clearLocal(Runnable done) {
        synchronized (galleryPolicyLock) {
            pause(true);
            galleryCacheRevision++;
        }
        worker.execute(()->{gallery.clearImages();notifyState();done.run();});
    }
    JSONObject state() {
        try {
            return gallery.stats().put("connected",connected).put("paired",paired()).put("syncing",syncing.get())
                    .put("paused",paused()).put("total",total).put("message", heartbeatError.isEmpty() ? message : heartbeatError)
                    .put("galleryOperation",galleryOperationActive())
                    .put("galleryCacheEnabled",galleryCacheEnabled())
                    .put("galleryCachePending","pending".equals(galleryCachePolicy))
                    .put("backend",backendIdentity());
        } catch (Exception e) { return new JSONObject(); }
    }
    private String backendIdentity() {
        String target = store.host() + ":" + store.port();
        return lastBoot.isEmpty() ? target : target + ":" + lastBoot;
    }
    private void notifyState() { if (!stopped) listener.changed(state()); }
    void sync() {
        if (stopped || !syncRequested.compareAndSet(false, true)) return;
        try {
            worker.execute(() -> {
                syncRequested.set(false);
                lastSync=0;
                tick();
            });
        } catch (java.util.concurrent.RejectedExecutionException ignored) {
            syncRequested.set(false);
        }
    }

    private void heartbeat() {
        if (stopped || !paired()) return;
        try {
            JSONObject status = remoteJson("GET","/api/status",null);
            // The local page does not refresh when the desktop restarts; drafts do not depend on the desktop process.
            JSONObject server = status.optJSONObject("server");
            if (server != null) {
                lastBoot=server.optString("boot","");
                if (!lastBoot.isEmpty()) gallery.cacheText("/local/server-boot",lastBoot);
                server.remove("boot");
            }
            gallery.cache("/api/status",status);
            missedHeartbeats=0;
            heartbeatError="";
            if (!connected) {
                connected=true;
                sync();
            }
        } catch (Exception e) {
            if (++missedHeartbeats >= 2 || e instanceof SecurityException) connected=false;
            heartbeatError=describe(e);
        }
        notifyState();
    }

    private void tick() {
        if (stopped || !paired() || !connected || galleryOperationActive()) return;
        try {
            syncSettings();
            if (System.currentTimeMillis()-lastCatalog > 60000) {
                for (String path : new String[]{"/api/settings","/api/resources","/api/controlnet","/api/poses"}) {
                    JSONObject data=remoteJson("GET",path,null);
                    if (path.equals("/api/resources")) cacheResourcesIfNewer(data);
                    else gallery.cache(path,data);
                }
                customLibrary.read(true);
                lastCatalog=System.currentTimeMillis();
            }
            flushFavorites();
            flushLoraFavorites();
        } catch (Exception e) { message = describe(e); }
        if (galleryCacheEnabled() && ("pending".equals(galleryCachePolicy)
                || !paused() && System.currentTimeMillis()-lastSync > 30000)) {
            try {
                syncGallery();
                gallerySyncFailed=false;
                message="";
            } catch (Exception e) {
                gallerySyncFailed=true;
                message=describe(e);
            }
        }
        notifyState();
    }

    private void syncGallery() throws Exception {
        if (!syncing.compareAndSet(false,true)) return;
        try {
            int revision = galleryCacheRevision;
            String policy = galleryCachePolicy;
            if ("off".equals(policy)) return;
            if ("pending".equals(policy)) {
                JSONObject baseline = remoteJson("GET","/api/mobile/gallery?after=0&ceiling=0&limit=1",null);
                synchronized (galleryPolicyLock) {
                    if (revision != galleryCacheRevision) return;
                    policy = String.valueOf(baseline.getInt("ceiling"));
                    saveGalleryCachePolicy(policy);
                }
            }
            int after=Integer.parseInt(policy), ceiling=0;
            Exception incomplete=null;
            while (!stopped && !paused() && !galleryOperationActive() && revision == galleryCacheRevision) {
                JSONObject page=remoteJson("GET","/api/mobile/gallery?after="+after+"&ceiling="+ceiling+"&limit=20",null);
                ceiling=page.optInt("ceiling",0); total=page.optInt("total",0);
                JSONArray items=page.getJSONArray("items");
                for (int i=0;i<items.length() && !stopped && !paused() && revision == galleryCacheRevision;i++) {
                    JSONObject row=items.getJSONObject(i);
                    try {
                        if (syncImage(row, revision)) notifyState();
                    } catch (Exception e) {
                        // Continue syncing later images when one original is temporarily unavailable and retry it next time.
                        incomplete=e;
                    }
                }
                int next=page.optInt("after",after);
                if (page.optBoolean("done") || next<=after) break;
                after=next;
            }
            if (!stopped && !paused() && revision == galleryCacheRevision) {
                lastSync=System.currentTimeMillis();
                if (incomplete != null) throw incomplete;
            }
        } finally { syncing.set(false); }
    }

    private boolean syncImage(JSONObject row, int revision) throws Exception {
        int id=row.getInt("id");
        if (!imagesInFlight.add(id)) return false;
        try {
            synchronized (galleryPolicyLock) {
                if (stopped || paused() || revision!=galleryCacheRevision || !gallery.accept(row)) return false;
            }
            String sha=row.getString("image_sha256");
            File target=gallery.originalTarget(id,sha);
            HttpURLConnection conn=open("GET","/api/image/"+id,30000);
            try {
                if (conn.getResponseCode()!=200) throw new IllegalStateException(UiText.t("原图暂时不可用：", "原画像が一時的に利用できません：", "Original image temporarily unavailable: ")+conn.getResponseCode());
                try (InputStream data=conn.getInputStream()) {
                    OfflineFiles.install(data,target,sha,row.getLong("image_bytes"));
                }
                synchronized (galleryPolicyLock) {
                    if (revision!=galleryCacheRevision) {
                        target.delete();
                        return false;
                    }
                    if (stopped || paused()) return false;
                    gallery.markReady(id,sha);
                    return true;
                }
            } finally { close(conn); }
        } finally { imagesInFlight.remove(id); }
    }

    private void prioritizeImage(int id) {
        int revision=galleryCacheRevision;
        // The current computer session history may predate the mobile cache update or enable baseline, so still backfill by ID.
        if (!galleryCacheEnabled() || stopped || paused() || imagesInFlight.contains(id)
                || id==recentFailedId && android.os.SystemClock.elapsedRealtime()<recentRetryAt
                || !recentImagePending.compareAndSet(false,true)) return;
        try {
            recentImages.execute(() -> {
                try {
                    if (revision!=galleryCacheRevision || stopped || paused() || gallery.original(id)!=null) return;
                    // Fetch the manifest directly by image ID while history sync continues on another thread.
                    JSONObject manifest=remoteJson("GET","/api/mobile/gallery?after="+(id-1)+"&ceiling="+id+"&limit=1",null);
                    JSONObject row=manifest.getJSONArray("items").optJSONObject(0);
                    if (row==null || row.optInt("id")!=id) throw new IllegalStateException(UiText.t("新图暂不可用", "新しい画像がまだ利用できません", "New image is not available yet"));
                    if (syncImage(row,revision)) {
                        recentFailedId=0;
                        if (!stopped) listener.changed(state().put("priorityImageReady",id));
                    }
                } catch (Exception e) {
                    recentRetryAt=android.os.SystemClock.elapsedRealtime()+5000;
                    recentFailedId=id;
                } finally { recentImagePending.set(false); }
            });
        } catch (RejectedExecutionException ignored) { recentImagePending.set(false); }
    }

    private synchronized void flushFavorites() throws Exception {
        JSONArray pending=gallery.pendingFavorites();
        for (int i=0;i<pending.length();i++) {
            JSONObject entry=pending.getJSONObject(i); int id=entry.getInt("id"), value=entry.getInt("value");
            JSONObject result=remoteJson("POST","/api/gallery/batch",new JSONObject().put("ids",new JSONArray().put(id))
                    .put("action",value==1 ? "favorite" : "unfavorite"));
            if (result.optBoolean("ok")) gallery.favoriteSent(id,value);
        }
    }

    private synchronized JSONObject loraFavoriteOverrides() throws Exception {
        JSONObject data=gallery.cached(LORA_FAVORITES_CACHE);
        return data==null ? new JSONObject() : data;
    }

    private synchronized JSONObject applyLoraFavoriteOverrides(JSONObject resources) throws Exception {
        JSONObject overrides=loraFavoriteOverrides();
        JSONArray loras=resources==null ? null : resources.optJSONArray("loras");
        if (loras==null || overrides.length()==0) return resources;
        for (int i=0;i<loras.length();i++) {
            JSONObject lora=loras.getJSONObject(i);
            String name=lora.optString("base",lora.optString("name",""));
            if (overrides.has(name)) lora.put("favorite",overrides.optBoolean(name,false));
        }
        return resources;
    }

    private synchronized void updateCachedLoraFavorite(String name, boolean favorite) throws Exception {
        JSONObject resources=gallery.cached("/api/resources");
        JSONArray loras=resources==null ? null : resources.optJSONArray("loras");
        if (loras==null) return;
        for (int i=0;i<loras.length();i++) {
            JSONObject lora=loras.getJSONObject(i);
            if (name.equals(lora.optString("base",lora.optString("name","")))) {
                lora.put("favorite",favorite);
                break;
            }
        }
        gallery.cache("/api/resources",resources);
    }

    private synchronized JSONObject setLoraFavorite(JSONObject input) throws Exception {
        String name=input.optString("name","");
        if (name.isEmpty()) throw new IllegalArgumentException(UiText.t("缺少 LoRA 名称", "LoRA 名が指定されていません", "Missing LoRA name"));
        if (!input.has("favorite") || !(input.get("favorite") instanceof Boolean))
            throw new IllegalArgumentException(UiText.t("favorite 必须是布尔值", "favorite は真偽値にしてください", "favorite must be a boolean"));
        boolean favorite=input.getBoolean("favorite");
        JSONObject result=null;
        if (paired()) {
            try {
                result=remoteJson("POST","/api/loras/favorite",new JSONObject()
                        .put("name",name).put("favorite",favorite));
            } catch (Exception e) {
                message=describe(e);
            }
        }
        JSONObject overrides=loraFavoriteOverrides();
        if (result!=null && result.optBoolean("ok")) {
            overrides.remove(name);
            gallery.cache(LORA_FAVORITES_CACHE,overrides);
        } else {
            overrides.put(name,favorite);
            gallery.cache(LORA_FAVORITES_CACHE,overrides);
            result=new JSONObject().put("ok",true).put("favorite",favorite).put("offline",true);
        }
        updateCachedLoraFavorite(name,favorite);
        return result;
    }

    private synchronized void flushLoraFavorites() throws Exception {
        JSONObject overrides=loraFavoriteOverrides();
        if (overrides.length()==0) return;
        JSONArray names=overrides.names();
        boolean changed=false;
        for (int i=0;i<names.length();i++) {
            String name=names.getString(i); boolean value=overrides.optBoolean(name,false);
            JSONObject result=remoteJson("POST","/api/loras/favorite",new JSONObject()
                    .put("name",name).put("favorite",value));
            if (result.optBoolean("ok")) {
                overrides.remove(name); changed=true;
                gallery.cache(LORA_FAVORITES_CACHE,overrides);
            }
        }
        if (changed) {
            JSONObject resources=remoteJson("GET","/api/resources?force=1",null);
            gallery.cache("/api/resources",applyLoraFavoriteOverrides(resources));
        }
    }

    Result route(String method, String target, byte[] body) {
        try {
            Uri uri=Uri.parse(target); String path=uri.getPath();
            if (path==null || !path.startsWith("/") || path.contains("..") || target.startsWith("//") || uri.getHost()!=null)
                return Result.error(UiText.t("无效的本地请求", "無効なローカルリクエストです", "Invalid local request"),400);
            JSONObject input=body.length==0 ? new JSONObject() : new JSONObject(new String(body,StandardCharsets.UTF_8));
            if ("GET".equals(method)) {
                if (path.equals("/api/gallery")) return Result.json(gallery.list(uri));
                if (path.equals("/api/local/status")) return Result.json(state());
                if (path.matches("/api/gallery/[0-9]+")) {
                    JSONObject row=gallery.image(lastId(path));
                    return row==null ? Result.error(UiText.t("这张原图还未同步到手机", "この原画像はまだスマホに同期されていません", "This original image has not synced to this phone yet"),404) : Result.json(row);
                }
                if (path.matches("/api/(image|thumb|download)/[0-9]+")) {
                    File file=path.startsWith("/api/thumb/") ? gallery.thumbnail(lastId(path)) : gallery.original(lastId(path));
                    return file==null ? Result.error(UiText.t("原图还未同步到手机", "原画像がまだスマホに同期されていません", "Original image has not synced to this phone yet"),404) : new Result(200,path.startsWith("/api/thumb/")?"image/jpeg":mime(file),null,file);
                }
                if (path.matches("/api/export/local-[a-f0-9]{32}\\.zip")) {
                    File file=new File(context.getCacheDir(),"exports/"+path.substring(path.lastIndexOf('/')+1));
                    return file.isFile()?new Result(200,"application/zip",null,file):Result.error(UiText.t("导出文件已清理，请重新导出", "エクスポートファイルは削除済みです。再度エクスポートしてください", "Export file was cleared; please export again"),404);
                }
                if (path.startsWith("/uploads/") || isCover(path) || path.startsWith("/api/pose/image/"))
                    return binary(target,path);
                if (path.equals("/api/status")) return Result.json(localStatus());
                if (path.equals("/api/settings")) {
                    if (paired() && connected) {
                        try {
                            syncSettings();
                            gallery.cache(path,remoteJson("GET",path,null));
                        } catch (Exception e) { message=describe(e); }
                    }
                    return Result.json(settings());
                }
                if (path.equals("/api/version")) return Result.json(new JSONObject().put("ok",true).put("api",1).put("client",MainActivity.CLIENT_BUILD).put("public_version",MainActivity.SHELL_VERSION_NAME).put("local",true));
                if (path.equals("/api/resources")) {
                    if ("1".equals(uri.getQueryParameter("force")) && paired() && connected) {
                        try {
                            JSONObject fresh=cacheResourcesIfNewer(remoteJson("GET","/api/resources?force=1",null));
                            return Result.json(fresh);
                        } catch (Exception e) { message=describe(e); }
                    }
                    JSONObject cached=gallery.cached(path);
                    if (cached==null) cached=new JSONObject("{\"checkpoints\":[],\"loras\":[],\"upscalers\":[],\"samplers\":[\"Euler a\"],\"schedulers\":[\"Automatic\"],\"defaults\":{}}");
                    return Result.json(applyLoraFavoriteOverrides(cached));
                }
                if (path.equals("/api/controlnet")) return remoteOrCached(path,target,"{\"ok\":true,\"available\":false}");
                if (path.equals("/api/library/custom")) return Result.json(customLibrary.read(paired() && connected));
                if (path.equals("/api/poses")) return remoteOrCached(path,target,"{\"poses\":[]}");
                // Generation history is read only from a connected PC, while offline gallery and drafts are kept separately.
                if (path.equals("/api/jobs")) {
                    if (paired() && connected) {
                        try {
                            JSONObject result=remoteJson("GET",target,null);
                            JSONArray jobs=result.optJSONArray("jobs");
                            for (int i=0; jobs!=null && i<jobs.length(); i++) {
                                JSONObject job=jobs.getJSONObject(i);
                                JSONArray images=job.optJSONArray("images");
                                if (images==null || images.length()==0) continue;
                                JSONArray ready=new JSONArray();
                                boolean recentFailed=false;
                                for (int j=0; j<images.length(); j++) {
                                    int id=images.getInt(j);
                                    if (gallery.original(id)!=null) ready.put(id);
                                    else {
                                        recentFailed |= id==recentFailedId;
                                        if (job.optBoolean("history_current",true)) prioritizeImage(id);
                                    }
                                }
                                job.put("gallery_ready", ready);
                                if (ready.length()!=images.length()) {
                                    job.put("gallery_sync", !galleryCacheEnabled() ? "off"
                                            : paused() ? "paused" : recentFailed || gallerySyncFailed ? "error" : "pending");
                                }
                            }
                            return Result.json(result);
                        } catch (Exception e) { message=describe(e); notifyState(); }
                    }
                    return Result.json(new JSONObject().put("offline",true).put("jobs",new JSONArray())
                            .put("queue",new JSONObject().put("paused",false)));
                }
                if (path.equals("/api/progress") && !connected) return Result.json(new JSONObject().put("offline",true));
            } else if ("POST".equals(method)) {
                if (path.equals("/api/upload")) return upload(input);
                if (path.equals("/api/gallery/export")) return exportLocal(input);
                if (path.matches("/api/gallery/[0-9]+/favorite")) {
                    int id=Integer.parseInt(path.split("/")[3]); boolean value=gallery.favorite(id);
                    sync(); return Result.json(new JSONObject().put("ok",true).put("favorite",value));
                }
                if (path.equals("/api/gallery/batch") && ("favorite".equals(input.optString("action")) || "unfavorite".equals(input.optString("action")))) {
                    boolean value="favorite".equals(input.optString("action")); JSONArray ids=input.getJSONArray("ids");
                    for (int i=0;i<ids.length();i++) gallery.setFavorite(ids.getInt(i),value);
                    sync(); return Result.json(new JSONObject().put("ok",true).put("done",ids.length()));
                }
                if (path.equals("/api/loras/favorite")) return Result.json(setLoraFavorite(input));
                if (path.equals("/api/settings")) {
                    return Result.json(writeSettings(input));
                }
            }
            if (!connected || !paired()) return Result.error(UiText.t("电脑未连接；图库和草稿仍可离线使用", "PC 未接続ですが、ギャラリーと下書きはオフラインで利用できます", "PC disconnected; gallery and drafts remain available offline"),503);
            if (!"GET".equals(method) && !"POST".equals(method)) return Result.error(UiText.t("不支持的请求", "未対応のリクエストです", "Unsupported request"),405);
            if (method.equals("POST") && path.equals("/api/library/custom")) {
                JSONObject result=customLibrary.write(input);
                if(result.optBoolean("ok"))sync();
                return Result.json(result);
            }
            java.util.List<String> remappedLocals=new java.util.ArrayList<>();
            JSONObject originalInput=null;
            if (method.equals("POST")) {
                if ((path.equals("/api/generate") || path.equals("/api/img2img") || path.equals("/api/inpaint"))
                        && !input.has("experimental_lora_stack")) {
                    input.put("experimental_lora_stack",settings().optBoolean("experimental_lora_stack",false));
                }
                if (path.equals("/api/generate") || path.equals("/api/img2img") || path.equals("/api/inpaint")) {
                    originalInput=new JSONObject(input.toString());
                }
                remapUploads(input,remappedLocals);
            }
            JSONObject result=remoteJson(method,target,method.equals("POST")?input:null);
            if (originalInput!=null && !remappedLocals.isEmpty() && !result.optBoolean("ok")) {
                String err=result.optString("error","");
                if (err.contains("已不存在") || err.contains("已经不在了") || err.contains("不在了")) {
                    for (String localId : remappedLocals) gallery.clearRemoteUpload(localId);
                    remappedLocals.clear();
                    remapUploads(originalInput,remappedLocals);
                    result=remoteJson(method,target,originalInput);
                }
            }
            boolean deletionStatus=path.equals("/api/gallery/batch/status")||path.equals("/api/gallery/batch/cancel");
            if (method.equals("GET")&&!deletionStatus&&!path.startsWith("/api/online/")) gallery.cache(target,result);
            if((deletionStatus||path.equals("/api/gallery/batch"))&&result.optBoolean("done")) {
                JSONObject completed=result.optJSONObject("result");
                if(completed!=null)removeConfirmedGalleryImages(completed);
            }
            if (method.equals("POST") && result.optJSONObject("resources") != null) {
                JSONObject merged=cacheResourcesIfNewer(result.optJSONObject("resources"));
                if (merged!=null) result.put("resources",merged);
            }
            if (method.equals("POST") && result.optBoolean("ok")) {
                if (path.equals("/api/models/negative")) gallery.cache("/api/settings",result.getJSONObject("settings"));
                if (path.matches("/api/gallery/[0-9]+/delete")) gallery.remove(Integer.parseInt(path.split("/")[3]));
                if (path.equals("/api/gallery/batch") && "delete".equals(input.optString("action"))) {
                    // Remove only images the computer confirms as deleted or missing; failed and unprocessed items must remain for the user to retry.
                    removeConfirmedGalleryImages(result);
                }
                if(!galleryOperationActive())sync();
            }
            return Result.json(result);
        } catch (Exception e) { return Result.error(describe(e),503); }
    }

    private synchronized JSONObject cacheResourcesIfNewer(JSONObject incoming) throws Exception {
        if (incoming==null) return null;
        JSONObject current=gallery.cached("/api/resources");
        long incomingRev=incoming.optLong("revision",0L);
        long currentRev=current==null ? 0L : current.optLong("revision",0L);
        if (current!=null && currentRev>0 && incomingRev>0 && incomingRev<currentRev) {
            return applyLoraFavoriteOverrides(current);
        }
        JSONObject merged=applyLoraFavoriteOverrides(incoming);
        gallery.cache("/api/resources",merged);
        lastCatalog=System.currentTimeMillis();
        return merged;
    }

    private void removeConfirmedGalleryImages(JSONObject result) throws Exception {
        JSONArray ids=new JSONArray();
        for(String key:new String[]{"deleted_ids","missing_ids"}) {
            JSONArray confirmed=result.optJSONArray(key);
            if(confirmed!=null)for(int i=0;i<confirmed.length();i++)ids.put(confirmed.getInt(i));
        }
        if(ids.length()>0)gallery.removeAll(ids);
    }

    private static final String LOCAL_SETTINGS = "/local/settings";
    private static final String[] SHARED = {"experimental_lora_stack", "quality_tags", "attention_preserve"};
    private static final String[] PENDING = {"__lora_stack_pending", "__quality_tags_pending", "__attention_pending"};

    private JSONObject pendingSettings() throws Exception {
        JSONObject local = gallery.cached(LOCAL_SETTINGS);
        JSONObject patch = new JSONObject();
        if (local != null) {
            for (int i = 0; i < SHARED.length; i++) {
                if (local.optBoolean(PENDING[i]) && local.has(SHARED[i]))
                    patch.put(SHARED[i], local.get(SHARED[i]));
            }
        }
        return patch;
    }

    private synchronized JSONObject writeSettings(JSONObject input) throws Exception {
        JSONObject local = gallery.cached(LOCAL_SETTINGS);
        if (local == null) local = new JSONObject();
        for (int i = 0; i < SHARED.length; i++) {
            if (input.has(SHARED[i])) {
                local.put(SHARED[i], input.get(SHARED[i]));
                local.put(PENDING[i], true);
            }
        }
        gallery.cache(LOCAL_SETTINGS, local);
        if (paired() && connected) {
            try { syncSettings(); } catch (Exception e) { message = describe(e); }
        }
        return new JSONObject().put("ok", true).put("settings", settings())
                .put("pending_sync", pendingSettings().length() > 0);
    }

    private synchronized void syncSettings() throws Exception {
        JSONObject patch = pendingSettings();
        if (patch.length() == 0) return;
        JSONObject result = remoteJson("POST", "/api/settings", patch);
        if (!result.optBoolean("ok") || result.optJSONObject("settings") == null)
            throw new Exception(UiText.t("设置同步失败", "設定の同期に失敗しました", "Settings sync failed"));
        gallery.cache("/api/settings", result.getJSONObject("settings"));
        gallery.cache(LOCAL_SETTINGS, new JSONObject());
    }

    private synchronized JSONObject settings() throws Exception {
        JSONObject data = gallery.cached("/api/settings");
        if (data == null) data = new JSONObject();
        JSONObject patch = pendingSettings();
        for (String key : SHARED) if (patch.has(key)) data.put(key, patch.get(key));
        return data;
    }

    private Result remoteOrCached(String path, String target, String fallback) throws Exception {
        if (paired() && connected) {
            try {
                JSONObject fresh = remoteJson("GET", target, null);
                if (fresh.optBoolean("ok", true)) gallery.cache(path, fresh);
                return Result.json(fresh);
            } catch (Exception e) { message = describe(e); }
        }
        String text = gallery.cachedText(path);
        return Result.json(new JSONObject(text == null ? fallback : text));
    }

    private JSONObject localStatus() throws Exception {
        JSONObject data=gallery.cached("/api/status"); if (data==null) data=new JSONObject();
        JSONObject server=data.optJSONObject("server"); if (server!=null) server.remove("boot");
        data.put("backend",backendIdentity());
        if (!connected) data.put("webui",new JSONObject().put("api_alive",false).put("port_open",false));
        data.put("local",state()); return data;
    }

    private Result upload(JSONObject input) throws Exception {
        String data=input.getString("data"); int comma=data.indexOf(',');
        if (!data.startsWith("data:") || comma<0 || data.length()>18*1024*1024) return Result.error(UiText.t("参考图格式或大小无效", "参照画像の形式またはサイズが無効です", "Invalid reference image format or size"),400);
        byte[] bytes=Base64.decode(data.substring(comma+1),Base64.DEFAULT);
        if (bytes.length>12*1024*1024) return Result.error(UiText.t("参考图上限 12 MB", "参照画像は 12 MB までです", "Reference image exceeds 12 MB limit"),400);
        BitmapFactory.Options size=new BitmapFactory.Options(); size.inJustDecodeBounds=true;
        BitmapFactory.decodeByteArray(bytes,0,bytes.length,size);
        if (size.outWidth<=0 || size.outHeight<=0) return Result.error(UiText.t("图片无法读取", "画像を読み込めません", "Could not read image"),400);
        String mime=size.outMimeType==null ? "image/png" : size.outMimeType;
        String suffix=mime.contains("jpeg") ? ".jpg" : mime.contains("webp") ? ".webp" : ".png";
        String id="local-"+UUID.randomUUID().toString().replace("-","")+suffix;
        try (FileOutputStream output=new FileOutputStream(gallery.upload(id))) {output.write(bytes);}
        gallery.saveUpload(id,mime);
        return Result.json(new JSONObject().put("ok",true).put("id",id).put("url","/uploads/"+id).put("width",size.outWidth).put("height",size.outHeight));
    }
    private Result exportLocal(JSONObject input) throws Exception {
        JSONArray ids=input.getJSONArray("ids");
        if(ids.length()==0 || ids.length()>2000)return Result.error(UiText.t("请选择要导出的图片", "エクスポートする画像を選択してください", "Select images to export"),400);
        File folder=new File(context.getCacheDir(),"exports");folder.mkdirs();
        long bytes=0;
        for(int i=0;i<ids.length();i++) {
            File original=gallery.original(ids.getInt(i));
            if(original==null)return Result.error(UiText.t("部分原图还没有同步完成", "一部の原画像がまだ同期されていません", "Some original images have not finished syncing"),409);
            bytes+=original.length();
        }
        if(folder.getUsableSpace()<bytes+128L*1024*1024)return Result.error(UiText.t("手机空间不足以导出这些原图", "端末の空き容量が不足しているためエクスポートできません", "Not enough phone storage to export these images"),409);
        String name="local-"+UUID.randomUUID().toString().replace("-","")+".zip";
        File target=new File(folder,name),part=new File(folder,name+".part");
        try {
            try(java.util.zip.ZipOutputStream zip=new java.util.zip.ZipOutputStream(new FileOutputStream(part))) {
                java.util.HashSet<Integer> included=new java.util.HashSet<>();
                for(int i=0;i<ids.length();i++) {
                    int id=ids.getInt(i);if(!included.add(id))continue;
                    File original=gallery.original(id);String type=mime(original);
                    zip.putNextEntry(new java.util.zip.ZipEntry("image-"+id+(type.contains("jpeg")?".jpg":type.contains("webp")?".webp":".png")));
                    try(InputStream stream=new FileInputStream(original)) {
                        byte[] buffer=new byte[65536];int count;while((count=stream.read(buffer))!=-1)zip.write(buffer,0,count);
                    }zip.closeEntry();
                    zip.putNextEntry(new java.util.zip.ZipEntry("image-"+id+".json"));
                    zip.write(gallery.image(id).toString().getBytes(StandardCharsets.UTF_8));zip.closeEntry();
                }
            }
            if(!part.renameTo(target))throw new java.io.IOException(UiText.t("导出未完成", "エクスポートが完了しませんでした", "Export incomplete"));
            return Result.json(new JSONObject().put("ok",true).put("file",name));
        }finally{part.delete();}
    }
    private void remapUploads(Object value, java.util.List<String> remappedLocals) throws Exception {
        if (value instanceof JSONObject) {
            JSONObject object=(JSONObject)value;
            java.util.Iterator<String> keys=object.keys();
            while (keys.hasNext()) {
                String key=keys.next(); Object field=object.get(key);
                if ((key.equals("upload_id")||key.equals("mask_id")||key.equals("image_id"))
                        && field instanceof String && ((String)field).matches("local-[a-f0-9]{32}\\.[a-z]+")) {
                    String id=(String)field, remote=gallery.remoteUpload(id);
                    if (remote.isEmpty()) {
                        File file=gallery.upload(id);
                        byte[] bytes=java.nio.file.Files.readAllBytes(file.toPath());
                        JSONObject uploaded=remoteJson("POST","/api/upload",new JSONObject().put("data","data:"+mime(file)+";base64,"+Base64.encodeToString(bytes,Base64.NO_WRAP)));
                        if (!uploaded.optBoolean("ok")) throw new IllegalStateException(uploaded.optString("error", UiText.t("参考图上传失败", "参照画像のアップロードに失敗しました", "Reference image upload failed")));
                        remote=uploaded.getString("id"); gallery.mappedUpload(id,remote);
                    }
                    if (remappedLocals!=null) remappedLocals.add(id);
                    object.put(key,remote);
                } else remapUploads(field,remappedLocals);
            }
        } else if (value instanceof JSONArray) {
            JSONArray array=(JSONArray)value; for (int i=0;i<array.length();i++) remapUploads(array.get(i),remappedLocals);
        }
    }

    private static boolean isCover(String path) {
        return path.equals("/api/online/cover") || path.equals("/api/lora/cover") || path.equals("/api/model/cover");
    }

    Result binary(String target, String path) throws Exception {
        // Retry parameters do not split the persistent cache, and only one writer is allowed per cover.
        boolean forced=false;
        if (path.equals("/api/online/cover")) {
            String image=Uri.parse(target).getQueryParameter("url");
            String retry=Uri.parse(target).getQueryParameter("retry");
            forced=retry!=null && !retry.isEmpty();
            target=path+"?url="+Uri.encode(image==null?"":image);
        }
        int slot=(target.hashCode() & 0x7fffffff) % binaryLocks.length;
        Object lock;
        synchronized(binaryLocks) {
            if(binaryLocks[slot]==null)binaryLocks[slot]=new Object();
            lock=binaryLocks[slot];
        }
        synchronized(lock) { return binaryLocked(target,path,forced); }
    }

    private boolean validCover(File file) {
        BitmapFactory.Options options=new BitmapFactory.Options(); options.inJustDecodeBounds=true;
        BitmapFactory.decodeFile(file.getPath(),options);
        if(options.outWidth<=0 || options.outHeight<=0 || (long)options.outWidth*options.outHeight>16000000)return false;
        android.graphics.Bitmap image=BitmapFactory.decodeFile(file.getPath());
        if(image==null)return false;
        image.recycle();return true;
    }

    private boolean cachedCoverValid(File file, String target) throws Exception {
        String stamp=file.length()+":"+file.lastModified();
        if (stamp.equals(gallery.cachedText("cover-valid:"+target))) return true;
        if (!validCover(file)) return false;
        gallery.cacheText("cover-valid:"+target,stamp);
        return true;
    }

    private Result binaryLocked(String target, String path, boolean forced) throws Exception {
        if (path.startsWith("/uploads/local-")) {
            File file=gallery.upload(path.substring("/uploads/".length()));
            return file.isFile() ? new Result(200,mime(file),null,file) : Result.error(UiText.t("本地参考图不存在", "ローカル参照画像が見つかりません", "Local reference image not found"),404);
        }
        File file=gallery.extra(target);
        String type=gallery.cachedText("mime:"+target);
        boolean cover=isCover(path);
        if (cover && file.isFile() && !cachedCoverValid(file,target)) {
            file.delete();
            gallery.removeCachedText("cover-valid:"+target);
        }
        if (file.isFile()) return new Result(200,type==null?"image/png":type,null,file);
        if (!connected) return Result.error(UiText.t("这张附加图片尚未缓存", "この付属画像はまだキャッシュされていません", "This image is not cached yet"),404);
        String failureKey="cover-failed:"+target;
        if (cover && !forced) {
            try {
                long failedAt=Long.parseLong(gallery.cachedText(failureKey));
                if (System.currentTimeMillis()-failedAt<1000)
                    return Result.error(UiText.t("封面刚刚失败，稍后重试", "カバー取得に直前に失敗しました。少し待って再試行してください", "Cover fetch failed recently; retry shortly"),503);
            } catch(Exception ignored) {}
        }
        String remote=forced ? target+"&retry=1" : target;
        HttpURLConnection conn=open("GET",remote,cover?24000:20000);
        File part=new File(file.getPath()+".part-"+UUID.randomUUID());
        try {
            if (conn.getResponseCode()!=200) {
                if(cover) gallery.cacheText(failureKey,""+System.currentTimeMillis());
                return Result.error(UiText.t("图片暂不可用", "画像が一時的に利用できません", "Image temporarily unavailable"),503);
            }
            long total=0;
            try (InputStream in=conn.getInputStream(); FileOutputStream out=new FileOutputStream(part)) {
                byte[] data=new byte[65536]; int count;
                while ((count=in.read(data))!=-1) {total+=count; if(total>32*1024*1024) throw new IllegalStateException(UiText.t("附加图片过大", "付属画像が大きすぎます", "Image is too large")); out.write(data,0,count);}
            }
            long expected=conn.getContentLengthLong();
            if(expected>=0 && total!=expected)throw new IllegalStateException(UiText.t("附加图片未下载完整", "画像のダウンロードが不完全でした", "Image download incomplete"));
            if (cover && !validCover(part)) throw new IllegalStateException(UiText.t("封面无法解码，未写入缓存", "カバー画像をデコードできないためキャッシュしませんでした", "Cover image could not be decoded"));
            if (!part.renameTo(file)) throw new IllegalStateException(UiText.t("图片缓存未完成", "画像のキャッシュ保存が完了しませんでした", "Image cache save incomplete"));
            type=conn.getContentType(); if(type==null) type="image/png";
            gallery.cacheText("mime:"+target,type);
            if(cover) {
                gallery.cacheText("cover-valid:"+target,file.length()+":"+file.lastModified());
                gallery.removeCachedText(failureKey);
                gallery.pruneExtrasIfNeeded();
            }
            return new Result(200,type,null,file);
        } catch(Exception error) {
            if(cover) gallery.cacheText(failureKey,""+System.currentTimeMillis());
            throw error;
        } finally {part.delete(); close(conn);}
    }

    WebResourceResponse intercept(Uri uri) {
        try {
            if (!HOST.equals(uri.getHost()) || !"https".equals(uri.getScheme())) return Result.error(UiText.t("仅允许本地页面资源", "ローカルページのリソースのみ許可されます", "Only local page resources are allowed"),403).web();
            String path=uri.getPath();
            if (path==null || path.contains("..") || path.contains("\\")) return Result.error(UiText.t("无效资源路径", "無効なリソースパスです", "Invalid resource path"),400).web();
            if(path.isEmpty())path="/";
            if (path.startsWith("/api/") || path.startsWith("/uploads/")) {
                Result result=route("GET",path+(uri.getEncodedQuery()==null?"":"?"+uri.getEncodedQuery()),new byte[0]);
                if(result.code==200 && isCover(path))
                    return result.web("private, max-age=604800, immutable");
                if(result.code==200 && (path.startsWith("/api/download/")||path.startsWith("/api/export/"))) {
                    java.util.Map<String,String> headers=new java.util.HashMap<>();headers.put("Cache-Control","no-store");
                    headers.put("Content-Disposition","attachment; filename=\""+(path.endsWith(".zip")?path.substring(path.lastIndexOf('/')+1):"sd-image.png")+"\"");
                    return new WebResourceResponse(result.mime,"UTF-8",200,"OK",headers,result.stream());
                }return result.web();
            }
            String asset=path.equals("/") || path.equals("/index.html") || path.equals("/pair") || path.equals("/pair/") || path.equals("/pair.html") ? "studio/index.html"
                    : path.startsWith("/static/") ? "studio"+path : "studio/static"+path;
            String mime=path.endsWith(".js")?"text/javascript":path.endsWith(".css")?"text/css":path.endsWith(".json")?"application/json":path.endsWith(".png")?"image/png":"text/html";
            return new WebResourceResponse(mime,"UTF-8",200,"OK",Collections.singletonMap("Cache-Control","no-store"),LocalAssets.open(context,asset));
        } catch (Exception error) {
            android.util.Log.e("SDLocalPage","Page load failed: "+uri,error);
            try {return Result.error(UiText.t("本地资源无法读取（壳 "+MainActivity.SHELL_VERSION+"）：", "ローカルリソースを読み込めません（Shell "+MainActivity.SHELL_VERSION+"）：", "Could not read local asset (shell "+MainActivity.SHELL_VERSION+"): ")+uri.getPath(),404).web();} catch (Exception ignored) {return null;}
        }
    }

    private HttpURLConnection open(String method, String path, int timeout) throws Exception {
        if (!paired() || stopped) throw new IllegalStateException(UiText.t("请先配对电脑，离线图库仍可使用", "先に PC とペアリングしてください（オフラインギャラリーは利用可能）", "Pair with a PC first; offline gallery remains available"));
        if (!path.startsWith("/") || path.startsWith("//") || path.contains("\r") || path.contains("\n")) throw new IllegalArgumentException(UiText.t("请求路径无效", "リクエストパスが無効です", "Invalid request path"));
        HttpsURLConnection conn=(HttpsURLConnection)new URL("https://"+store.host()+":"+store.port()+path).openConnection();
        conn.setSSLSocketFactory(factory); conn.setInstanceFollowRedirects(false);
        conn.setConnectTimeout(2500); conn.setReadTimeout(timeout); conn.setRequestMethod(method);
        catalog.attach(conn);
        connections.add(conn); return conn;
    }
    private JSONObject remoteJson(String method, String path, JSONObject body) throws Exception {
        int timeout=path.startsWith("/api/online/models") ? 60000 :
                path.startsWith("/api/online/file-info?") ? 20000 :
                (path.equals("/api/loras/delete") || path.equals("/api/models/delete")
                    || path.equals("/api/resources/refresh") || path.equals("/api/loras/sync")) ? 14000 : 10000;
        try {
            return requestJson(method,path,body,timeout);
        } catch (java.io.IOException first) {
            if (!"GET".equals(method) || stopped || first instanceof javax.net.ssl.SSLException
                    || timeout > 10000) throw first;
            return requestJson(method,path,body,timeout);
        }
    }
    private JSONObject requestJson(String method, String path, JSONObject body, int timeout) throws Exception {
        HttpURLConnection conn=open(method,path,timeout);
        try {
            if (body!=null) {
                conn.setDoOutput(true); conn.setRequestProperty("Content-Type","application/json");
                try (java.io.OutputStream out=conn.getOutputStream()) {out.write(body.toString().getBytes(StandardCharsets.UTF_8));}
            }
            int code=conn.getResponseCode();
            String text=Pairing.read(code<400 ? conn.getInputStream() : conn.getErrorStream());
            if (code==403 && path.equals("/api/status"))
                throw new SecurityException(UiText.t("配对授权无效，请重新配对；本地图仍保留", "ペアリング認証が無効です。再ペアリングしてください（ローカル画像は保持されます）", "Pairing authorization is invalid. Pair again; local images are preserved"));
            if (code<200 || code>=300) throw new IllegalStateException(UiText.t("电脑请求失败 HTTP ", "PC へのリクエスト失敗 HTTP ", "PC request failed HTTP ")+code);
            return new JSONObject(text);
        } finally {close(conn);}
    }
    private void close(HttpURLConnection conn) {connections.remove(conn); conn.disconnect();}
    static String mime(File file) {
        BitmapFactory.Options bounds=new BitmapFactory.Options(); bounds.inJustDecodeBounds=true;
        BitmapFactory.decodeFile(file.getPath(),bounds);
        return bounds.outMimeType==null?"image/png":bounds.outMimeType;
    }
    private static int lastId(String path) {return Integer.parseInt(path.substring(path.lastIndexOf('/')+1));}
    private static String describe(Exception error) {String text=error.getMessage(); return text==null?UiText.t("电脑暂未连接", "PC に接続されていません", "PC not connected"):text;}
    void stop() {
        stopped=true; heartbeats.shutdownNow(); recentImages.shutdownNow();
        requests.shutdownNow(); catalog.shutdownNow(); galleryRequests.shutdownNow(); onlineCovers.shutdownNow(); worker.shutdownNow();
        synchronized(connections) {for(HttpURLConnection conn:connections) conn.disconnect(); connections.clear();}
        // Do not close the shared SQLite early while WebView file streams remain; let the system reclaim it with the Activity.
    }
}
