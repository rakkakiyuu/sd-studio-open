package com.sdstudio.mobile;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Dialog;
import android.app.PendingIntent;
import android.content.ClipData;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageInstaller;
import android.graphics.Color;
import android.graphics.drawable.ColorDrawable;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Build;
import android.os.Bundle;
import android.text.InputType;
import android.view.Menu;
import android.view.MenuItem;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.webkit.ClientCertRequest;
import android.webkit.CookieManager;
import android.webkit.DownloadListener;
import android.webkit.JavascriptInterface;
import android.webkit.JsResult;
import android.webkit.SslErrorHandler;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebChromeClient.FileChooserParams;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;
import org.json.JSONArray;
import android.util.Base64;

import java.io.File;
import java.io.FileInputStream;
import java.io.OutputStream;
import java.security.cert.X509Certificate;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import javax.net.ssl.SSLSocketFactory;

/* Mobile client: the APK bundles the UI and stores originals in its private directory, while the computer handles network access and generation. */
public class MainActivity extends Activity {

    /* Shell integer version number compared with version in desktop /app/latest.json. */
    static final int SHELL_VERSION = 278;
    static final String CLIENT_BUILD = "1.8.184";
    /* User-visible version name also synced into the APK manifest by the build script. */
    static final String SHELL_VERSION_NAME = "1.0.10";
    static final int WORKSPACE_BACKGROUND = 0xff151515;
    private volatile String uiLocale;
    private volatile String uiLanguagePreference = "system";
    private volatile String uiThemePreference = "system";
    private static final int DARK_SYSTEM_ICONS =
            View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;

    private final OperationRunner operations = new OperationRunner();
    private Store store;
    private WebView web;
    private boolean darkUi = true;
    private boolean showingViewerDetails;
    private boolean backPending;
    private int backGeneration;
    private long resumeBackAfter;
    private boolean imeVisible;
    private X509Certificate ca;
    private SSLSocketFactory apiFactory;
    private volatile OfflineClient offline;
    private LocalViewer viewer;
    /* Address field in the current pairing box, filled directly when automatic search finds the computer. */
    private EditText pairHostField;
    /* Handles file input requests for reference images and returns the selection result to the page. */
    private ValueCallback<Uri[]> fileChooser;
    /* startActivityForResult request code chosen not to collide with others. */
    private static final int REQUEST_FILE = 0x5101;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        store = new Store(this);
        uiLanguagePreference = store.uiLanguagePreference();
        uiThemePreference = store.uiThemePreference();
        uiLocale = resolvedUiLocale(uiLanguagePreference);
        UiText.setLocale(uiLocale);
        darkUi = resolvedDarkUi(uiThemePreference);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_DRAWS_SYSTEM_BAR_BACKGROUNDS);
        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_TRANSLUCENT_STATUS
                | WindowManager.LayoutParams.FLAG_TRANSLUCENT_NAVIGATION);
        getWindow().setBackgroundDrawable(new ColorDrawable(WORKSPACE_BACKGROUND));

        web = new WebView(this);
        configureScrolling(web);
        web.setBackgroundColor(WORKSPACE_BACKGROUND);
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(WORKSPACE_BACKGROUND);
        root.addView(web, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        applyWorkspaceBarColors();
        // Shows the local home page directly without an extra standalone splash page.
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                boolean visible = insets.isVisible(WindowInsets.Type.ime());
                if (imeVisible != visible) {
                    imeVisible = visible;
                    syncKeyboardVisibility();
                }
            }
            return view.onApplyWindowInsets(insets);
        });
        setContentView(root);

        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);      // app.js uses localStorage, so disabling it loses settings.
        settings.setDatabaseEnabled(true);
        settings.setUseWideViewPort(true);
        settings.setLoadWithOverviewMode(true);
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setCacheMode(WebSettings.LOAD_DEFAULT);
        settings.setAllowFileAccess(false);
        settings.setAllowFileAccessFromFileURLs(false);
        settings.setAllowUniversalAccessFromFileURLs(false);
        // Page zoom is disabled on purpose; pinch and double-tap zoom only the image in the web layer, not tabs and text.
        settings.setSupportZoom(false);
        settings.setBuiltInZoomControls(false);
        CookieManager.getInstance().setAcceptCookie(true);

        web.addJavascriptInterface(new Bridge(), "SDShell");
        web.setWebViewClient(new Client());
        web.setWebChromeClient(new Chooser());
        web.setDownloadListener(new Downloads());
        // Long press an image to save it to the album, which works better than the web save action and does not apply to the iPhone flow.
        web.setOnLongClickListener(view -> longPressImage());

        if (store.paired()) loadCertificates();
        loadPage(); // The local generation studio remains accessible even when unpaired.
    }

    private boolean systemNightMode() {
        int mode = getResources().getConfiguration().uiMode & android.content.res.Configuration.UI_MODE_NIGHT_MASK;
        return mode != android.content.res.Configuration.UI_MODE_NIGHT_NO;
    }

    private String resolvedUiLocale(String preference) {
        if ("zh".equals(preference) || "ja".equals(preference) || "en".equals(preference)) {
            return preference;
        }
        String language = android.content.res.Resources.getSystem().getConfiguration()
                .getLocales().get(0).getLanguage();
        return "zh".equals(language) || "ja".equals(language) ? language : "en";
    }

    private boolean resolvedDarkUi(String preference) {
        if ("dark".equals(preference)) return true;
        if ("light".equals(preference)) return false;
        return systemNightMode();
    }

    void setViewerDetails(boolean visible) {
        showingViewerDetails = visible;
        applyWorkspaceBarColors();
    }

    private void applyWorkspaceBarColors() {
        Window window = getWindow();
        View decor = window.getDecorView();
        int color = showingViewerDetails ? Color.BLACK : darkUi ? WORKSPACE_BACKGROUND : 0xfffaf8fc;
        decor.setBackgroundColor(color);
        if (web != null) {
            web.setBackgroundColor(color);
            if (web.getParent() instanceof View) ((View) web.getParent()).setBackgroundColor(color);
        }
        int flags = decor.getSystemUiVisibility();
        decor.setSystemUiVisibility(darkUi || showingViewerDetails ? flags & ~DARK_SYSTEM_ICONS : flags | DARK_SYSTEM_ICONS);
        window.setStatusBarColor(color);
        window.setNavigationBarColor(color);
    }

    static void configureScrolling(WebView view) {
        // Pages and lists scroll themselves, and the shell no longer draws an empty-page scrollbar or edge-stretch feedback.
        view.setVerticalScrollBarEnabled(false);
        view.setHorizontalScrollBarEnabled(false);
        view.setOverScrollMode(View.OVER_SCROLL_NEVER);
    }

    private void syncKeyboardVisibility() {
        web.evaluateJavascript("window.SDKeyboard&&window.SDKeyboard.setNativeVisible(" + imeVisible + ");", null);
    }

    // Certificates and pages

    private boolean loadCertificates() {
        try {
            ca = Certs.x509(readFile(store.caFile()));
            apiFactory = Certs.clientFactory(store.keyStore(), Store.PASS, ca);
            return true;
        } catch (Exception error) {
            ca = null;
            apiFactory = null;
            return false;
        }
    }

    private void loadPage() {
        if (offline != null) offline.stop();
        offline = new OfflineClient(this, store, apiFactory, state -> postResult(() -> {
            if (!isDestroyed()) web.evaluateJavascript("window.SDLocalNativeStatus&&window.SDLocalNativeStatus("+state.toString()+");",null);
        }));
        web.loadUrl(OfflineClient.HOME);
    }

    @Override public void onConfigurationChanged(android.content.res.Configuration config) {
        super.onConfigurationChanged(config);
        darkUi = resolvedDarkUi(uiThemePreference);
        if (web != null) {
            applyWorkspaceBarColors();
            web.evaluateJavascript("window.dispatchEvent(new Event('sd-system-theme'))", null);
        }
    }

    private boolean localPairingLink(Uri uri) {
        if(!OfflineClient.HOST.equals(uri.getHost()))return false;
        String path=uri.getPath();
        return "/pair".equals(path)||"/pair/".equals(path)||"/pair.html".equals(path);
    }

    private static String readFile(File file) throws Exception {
        try (FileInputStream in = new FileInputStream(file)) {
            return Pairing.read(in);
        }
    }

    // Pairing.

    private void pair(String reason) {
        float density = getResources().getDisplayMetrics().density;
        int pad = (int) (18 * density);

        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(pad, pad, pad, 0);

        TextView hint = new TextView(this);
        String vpnHint = localizedVpnHint(store.host());
        hint.setText(ui("在电脑的配对页获取地址和配对码。",
                "PC のペアリング画面でアドレスとコードを確認。",
                "Get the address and code from the PC pairing page.")
                + "\nhttp://127.0.0.1:7870/pair"
                + (reason == null ? "" : "\n\n" + reason)
                + (vpnHint == null ? "" : "\n\n" + vpnHint));
        hint.setTextSize(13f);
        box.addView(hint);

        EditText host = new EditText(this);
        host.setContentDescription(ui("电脑地址", "PC のアドレス", "PC address"));
        host.setText(store.host());
        host.setInputType(InputType.TYPE_CLASS_TEXT);
        addLabeledField(box, host);
        pairHostField = host;

        EditText port = new EditText(this);
        port.setContentDescription(ui("端口", "ポート", "Port"));
        port.setText(String.valueOf(store.port()));
        port.setInputType(InputType.TYPE_CLASS_NUMBER);
        addLabeledField(box, port);

        EditText code = new EditText(this);
        code.setContentDescription(ui("六位配对码", "6 桁のペアリングコード", "Six-digit pairing code"));
        code.setInputType(InputType.TYPE_CLASS_NUMBER);
        addLabeledField(box, code);

        AlertDialog dialog = new AlertDialog.Builder(this)
                .setTitle(ui("配对这台手机", "スマホをペアリング", "Pair this phone"))
                .setView(box)
                .setCancelable(true)
                .setPositiveButton(ui("配对", "ペアリング", "Pair"), null)
                .setNegativeButton(ui("取消", "キャンセル", "Cancel"), (target, which) -> cancelPairing())
                .setOnCancelListener(target -> cancelPairing())
                .setNeutralButton(ui("自动搜索", "自動検出", "Find PC"), null)
                .create();
        ShellDialog.showAlert(dialog);
        ShellDialog.styleForm(this,dialog);
        dialog.getButton(AlertDialog.BUTTON_NEUTRAL).setOnClickListener(view -> searchInto(host));
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(view -> {
            String address = host.getText().toString().trim();
            String secret = code.getText().toString().trim();
            int number = parseInt(port.getText().toString().trim(), 7871);
            if (address.isEmpty() || secret.isEmpty()) {
                toast(ui("地址和配对码都要填", "アドレスとコードを入力してください", "Enter the address and code"));
                return;
            }
            store.rememberTarget(address, number);      // Keep failed entries so they need not be retyped next time.
            dialog.dismiss();
            toast(ui("正在配对…", "ペアリング中…", "Pairing…"));
            operations.execute("pair", () -> {
                try {
                    Pairing.Result result = Pairing.claim(address, number, secret,
                            Build.MODEL == null ? ui("Android 手机", "Android 端末", "Android phone") : Build.MODEL, store);
                    postResult(() -> {
                        if (!loadCertificates()) {
                            toast(ui("配对成功但证书读不出来，重来一次", "ペアリング済みですが証明書を読み込めません。再試行してください", "Paired, but the certificate could not be read. Try again"));
                            pair(null);
                            return;
                        }
                        Dialog pairedDialog=ShellDialog.alert(this,ui("配对成功", "ペアリング完了", "Paired"),
                                ui("设备：", "端末：", "Device: ") + result.device
                                        + "\n\n" + ui("核对电脑证书指纹：", "PC 証明書の指紋を確認：",
                                        "Verify the PC certificate fingerprint:") + "\n" + Certs.pretty(result.caFingerprint),
                                ui("开始使用", "使い始める", "Get started"), () -> loadPage());
                        pairedDialog.setCancelable(false);
                        pairedDialog.show();
                    });
                } catch (Exception error) {
                    boolean unreachable = isUnreachableError(error);
                    String message = describe(error, address, number);
                    postResult(() -> pair(message));
                    // Connection failures are usually due to a changed address, so scan the subnet for the user and fill the field when found.
                    if (unreachable) autoScanForPair();
                }
            });
        });
    }

    private boolean isUnreachableError(Exception error) {
        String raw = error.getMessage() == null ? error.toString() : error.getMessage();
        return error instanceof java.net.ConnectException
                || error instanceof java.net.SocketTimeoutException
                || raw.contains("failed to connect")
                || raw.contains("timed out");
    }

    /* Translates network errors into plain language, especially the common case where the phone is not on the same Wi-Fi. */
    private String describe(Exception error, String host, int port) {
        String raw = error.getMessage() == null ? error.toString() : error.getMessage();
        if (isUnreachableError(error)) {
            return ui(
                    "连不上 " + host + ":" + port + " —— 上一次没成功，再试一次。\n\n"
                            + "最常见的原因：手机没连上和电脑同一个 Wi-Fi。"
                            + "走 5G/4G 是到不了家里这个内网地址的。\n\n"
                            + "还不行就按顺序查：\n"
                            + "1) 电脑配对页上的「手机通道」是不是运行中\n"
                            + "2) 防火墙那条命令是不是用管理员 PowerShell 跑过\n"
                            + "3) 路由器有没有开 AP 隔离（访客网络常见）\n"
                            + "4) 手机如果开着 VPN，先关掉再试 —— VPN 可能把局域网流量一起带走",
                    host + ":" + port + " に接続できませんでした。もう一度お試しください。\n\n"
                            + "よくある原因：スマホと PC が同じ Wi-Fi に接続されていません。"
                            + "モバイル回線（5G/4G）からは自宅のローカルアドレスに届きません。\n\n"
                            + "順に確認してください：\n"
                            + "1) PC のペアリング画面で「スマホ接続」が実行中か\n"
                            + "2) Windows ファイアウォールでポートが許可されているか\n"
                            + "3) ルーターの AP 隔離（ゲスト Wi-Fi 等）が無効か\n"
                            + "4) スマホの VPN をオフにして再試行してください",
                    "Could not connect to " + host + ":" + port + ". Please try again.\n\n"
                            + "Most common cause: the phone is not on the same Wi-Fi as the PC "
                            + "(5G/4G cannot reach a local LAN address).\n\n"
                            + "Check in order:\n"
                            + "1) Mobile connection is running on the PC pairing page\n"
                            + "2) Windows Firewall allows this port\n"
                            + "3) Router AP isolation / guest Wi-Fi is disabled\n"
                            + "4) Turn off any VPN on the phone and try again");
        }
        return ui("上一次没成功，再试一次。\n\n", "前回の操作は失敗しました。再試行してください。\n\n",
                "The previous attempt failed. Please try again.\n\n") + raw;
    }

    // Viewing and saving images.

    boolean usesDarkUi() { return darkUi; }

    private boolean longPressImage() {
        WebView.HitTestResult hit = web.getHitTestResult();
        if (hit == null) {
            return false;
        }
        int type = hit.getType();
        if (type != WebView.HitTestResult.IMAGE_TYPE
                && type != WebView.HitTestResult.SRC_IMAGE_ANCHOR_TYPE) {
            return false;
        }
        String url = hit.getExtra();
        if (url == null || url.isEmpty()) {
            return false;
        }
        String path = Uri.parse(url).getPath();
        if ("/api/model/cover".equals(path) || "/api/lora/cover".equals(path) || "/api/online/cover".equals(path)) {
            return true;
        }
        if (path != null && path.matches("/api/thumb/[0-9]+")) {
            String imageId = path.substring(path.lastIndexOf('/') + 1);
            web.evaluateJavascript("window.SDGallerySelect&&SDGallerySelect(" + imageId + ")", null);
            return true;
        }
        ShellDialog.confirm(this,
                ui("保存这张图", "画像を保存", "Save image"),
                ui("把这张图存进手机相册（SD Studio）。", "この画像をスマホの写真（SD Studio）に保存します。", "Save this image to your phone's SD Studio album."),
                ui("保存到相册", "写真に保存", "Save to Photos"), () -> saveImage(url),
                ui("取消", "キャンセル", "Cancel"), null).show();
        return true;
    }

    private final java.util.concurrent.atomic.AtomicBoolean gallerySaving = new java.util.concurrent.atomic.AtomicBoolean();
    private final java.util.concurrent.atomic.AtomicBoolean gallerySaveCancelled = new java.util.concurrent.atomic.AtomicBoolean();
    private volatile String gallerySaveSnapshot="{}", gallerySaveRequest="";

    private void gallerySaveProgress(String request, int processed, int total, int saved, org.json.JSONArray failed, boolean finished,
                                     org.json.JSONArray ids, org.json.JSONArray savedIds) {
        try {
            JSONObject result=new JSONObject().put("processed",processed).put("total",total).put("saved",saved)
                    .put("failed",new org.json.JSONArray(failed.toString())).put("finished",finished)
                    .put("ids",ids).put("saved_ids",savedIds).put("request",request).put("cancelled",gallerySaveCancelled.get());
            gallerySaveSnapshot=result.toString();
            String script="window.SDGallerySaveProgress&&window.SDGallerySaveProgress("+JSONObject.quote(request)+","+result+");";
            postResult(()->{if(!isDestroyed())web.evaluateJavascript(script,null);});
        }catch(Exception ignored){}
    }

    private void saveImage(String url) {
        toast(ui("正在保存…", "保存中…", "Saving…"));
        new Thread(() -> {
            try {
                Uri source = Uri.parse(url);
                if (OfflineClient.HOST.equals(source.getHost()) && offline != null) {
                    OfflineClient.Result result=offline.route("GET",source.getPath()+(source.getEncodedQuery()==null?"":"?"+source.getEncodedQuery()),new byte[0]);
                    if(result.code!=200 || result.file==null) throw new IllegalStateException(ui("本地原图尚未同步", "ローカル原画像がまだ同期されていません", "Local original image is not synced yet"));
                    if("application/zip".equals(result.mime))Files.saveDownload(this,result.file,result.mime);
                    else Files.saveImage(this,result.file,result.mime);
                } else Files.saveImage(this, url, apiFactory);
                toast(url.endsWith(".zip") ? ui("已保存到下载目录", "ダウンロードに保存しました", "Saved to Downloads")
                        : ui("已存进相册的 SD Studio 里", "写真の SD Studio に保存しました", "Saved to the SD Studio album"));
            } catch (Exception error) {
                toast(ui("保存失败：", "保存に失敗しました：", "Save failed: ") + error.getMessage());
            }
        }, "save").start();
    }

    private final class Downloads implements DownloadListener {
        @Override
        public void onDownloadStart(String url, String userAgent, String contentDisposition,
                                    String mimeType, long contentLength) {
            if (url == null) {
                return;
            }
            if (url.toLowerCase().endsWith(".apk")) {
                checkUpdate();
            } else {
                saveImage(url);
            }
        }
    }

    // Shell self-update

    private void checkUpdate() {
        if (apiFactory == null) {
            pair(null);
            return;
        }
        toast(ui("正在检查更新…", "更新を確認中…", "Checking for updates…"));
        operations.execute("update", () -> {
            try {
                JSONObject info = new JSONObject(Pairing.get(apiFactory, store.host(), store.port(),
                        "/app/latest.json"));
                if (!info.optBoolean("available")) {
                    toast(ui("电脑的分发目录里还没有 APK", "PC に APK がありません", "No APK on the PC"));
                    return;
                }
                int version = info.optInt("version", 0);
                if (version <= 0) {
                    // When desktop latest.json is unreadable, at least compare by sd-shell-<n>.apk filename; a missing version must never be treated as up to date or new shells would never ship.
                    version = versionFromApkName(info.optString("file", ""));
                }
                if (version <= 0) {
                    toast(ui("无法读取更新版本", "更新バージョンを読み取れません", "Could not read update version"));
                    return;
                }
                if (version <= SHELL_VERSION) {
                    toast(ui("已是最新版 ", "最新バージョンです ", "Up to date · ") + SHELL_VERSION_NAME);
                    return;
                }
                final int latest = version;            // Must be effectively final for use in the lambda.
                String displayVersion = info.optString("versionName", "").trim();
                String path = info.optString("url", "");
                if (path.isEmpty()) {
                    path = "/app/" + info.optString("file", "");
                }
                String url = "https://" + store.host() + ":" + store.port() + path;
                File apk = Files.download(this, url, apiFactory, "sd-shell-" + latest + ".apk");
                postResult(() -> ShellDialog.confirm(this,
                        ui("有新版本", "アップデートがあります", "Update available"),
                        displayVersion.isEmpty()
                                ? ui("可以安装更新", "更新をインストールできます", "Ready to install")
                                : ui("版本 ", "バージョン ", "Version ") + SHELL_VERSION_NAME + " → " + displayVersion,
                        ui("安装", "インストール", "Install"), () -> install(apk, latest),
                        ui("以后", "後で", "Later"), null).show());
            } catch (Exception error) {
                toast(ui("检查更新失败", "更新を確認できませんでした", "Could not check for updates"));
            }
        });
    }

    private void install(File apk, int expectedVersion) {
        try {
            PackageInfo archive = getPackageManager().getPackageArchiveInfo(apk.getAbsolutePath(), 0);
            if (archive == null || !getPackageName().equals(archive.packageName)
                    || archive.getLongVersionCode() != expectedVersion) {
                toast(ui("更新包的应用或版本与电脑上的更新信息不一致", "APK が更新情報と一致しません", "APK does not match the update information"));
                return;
            }
            PackageInstaller installer = getPackageManager().getPackageInstaller();
            PackageInstaller.SessionParams params = new PackageInstaller.SessionParams(
                    PackageInstaller.SessionParams.MODE_FULL_INSTALL);
            int session = installer.createSession(params);
            Intent result = new Intent(this, InstallReceiver.class);
            result.setAction(InstallReceiver.ACTION);
            result.putExtra(InstallReceiver.EXTRA_TARGET_VERSION, archive.getLongVersionCode());
            // FLAG_MUTABLE only exists from Android 12 onward, and passing it on Android 10 or 11 causes problems.
            int flags = PendingIntent.FLAG_UPDATE_CURRENT;
            if (Build.VERSION.SDK_INT >= 31) {
                flags |= PendingIntent.FLAG_MUTABLE;
            }
            PendingIntent pending = PendingIntent.getBroadcast(this, session, result,
                    flags);
            // Since API 34 removed PackageInstaller.commit(int, ...) from the SDK, commit on the session instead with the same behavior.
            try (PackageInstaller.Session target = installer.openSession(session)) {
                OutputStream out = target.openWrite("base.apk", 0, apk.length());
                try (FileInputStream in = new FileInputStream(apk)) {
                    byte[] chunk = new byte[131072];
                    int count;
                    while ((count = in.read(chunk)) > 0) {
                        out.write(chunk, 0, count);
                    }
                }
                target.fsync(out);
                out.close();
                target.commit(pending.getIntentSender());
            }
            toast(ui("交给系统安装了，按提示点「安装」", "システム画面で「インストール」を選択", "Select Install in the system prompt"));
        } catch (Exception error) {
            toast(ui("安装失败：", "インストールに失敗しました：", "Installation failed: ") + error.getMessage());
        }
    }

    // Menu.

    @Override
    public boolean onCreateOptionsMenu(Menu menu) {
        return false;
    }

    /* Starts the generation backend currently configured on the computer. */
    private void startBackend() {
        if (apiFactory == null) {
            pair(null);
            return;
        }
        toast(ui("正在请求启动电脑后端…", "PC のバックエンドに起動を要求しています…", "Requesting PC backend startup…"));
        operations.execute("backend-start", () -> {
            try {
                JSONObject res = Pairing.post(apiFactory, store.host(), store.port(),
                        "/api/engine/start?wait=0", "{}", 12000);
                String kind = res.optString("backend_kind");
                String backend = "comfyui".equals(kind) ? "ComfyUI" : "forge".equals(kind) ? "Forge"
                        : "a1111".equals(kind) ? "A1111" : ui("电脑后端", "PC バックエンド", "PC backend");
                if (res.optBoolean("ready")) {
                    toast(ui(backend + " 已就绪", backend + " の準備ができました", backend + " is ready"));
                } else if (res.optBoolean("started") || res.optBoolean("starting")) {
                    toast(ui("正在启动 " + backend + "…", backend + " を起動中です…", "Starting " + backend + "…"));
                } else {
                    toast(ui("无法启动 " + backend, backend + " を起動できません", "Could not start " + backend));
                }
            } catch (java.net.SocketTimeoutException waiting) {
                // Older server may still be waiting for the backend to become ready.
                toast(ui("已发起启动，请查看后端状态", "起動を要求しました。バックエンドの状態を確認してください", "Startup requested. Check the backend status"));
            } catch (Exception error) {
                String message = error.getMessage() == null ? error.toString() : error.getMessage();
                toast(ui("启动失败：", "起動に失敗しました：", "Startup failed: ") + message);
            }
        });
    }

    /* Restart the A1111 backend on the computer in a background thread and return immediately; track readiness via the restart field of /api/status. */
    private void restartBackend() {
        if (apiFactory == null) {
            pair(null);
            return;
        }
        toast(ui("正在重启电脑后端，约 1 分钟后可用…", "PC のバックエンドを再起動中です。約 1 分で利用できます…", "Restarting the PC backend. Allow about one minute…"));
        operations.execute("backend-restart", () -> {
            try {
                JSONObject res = Pairing.post(apiFactory, store.host(), store.port(),
                        "/api/engine/restart", "{}", 20000);
                toast(res.optBoolean("already")
                        ? ui("后端已经在重启中", "バックエンドは再起動中です", "Backend is already restarting")
                        : ui("已发起重启，约 1 分钟后可用", "再起動を開始しました。約 1 分で利用できます", "Restart requested. Allow about one minute"));
            } catch (java.net.SocketTimeoutException waiting) {
                // Do not report an error on a slow network because the server-side restart is already running.
                toast(ui("已发起重启，约 1 分钟后可用", "再起動を開始しました。約 1 分で利用できます", "Restart requested. Allow about one minute"));
            } catch (Exception error) {
                String message = error.getMessage() == null ? error.toString() : error.getMessage();
                toast(ui("重启失败：", "再起動に失敗しました：", "Restart failed: ") + message);
            }
        });
    }

    /* Finds SD generation studios on the phone current Wi-Fi subnet; Discovery prefers ConnectivityManager Wi-Fi, falls back to naming exclusions for tun/tap/ppp/loopback/virtual adapters, and requires /api/version studio JSON validation before handing results to the UI. */
    private void searchInto(EditText host) {
        toast(ui("正在搜索 Wi-Fi 网段…", "Wi-Fi ネットワークを検索中…", "Scanning the Wi-Fi network…"));
        operations.execute("scan", () -> {
            Discovery.Result result = Discovery.scan(this, store.port(), store.host());
            postResult(() -> {
                if (isFinishing()) {
                    return;
                }
                if (!result.found()) {
                    showScanFailure(result);
                    return;
                }
                host.setText(result.host);
                toast(ui("找到出图台：", "SD Studio が見つかりました：", "Found SD Studio: ") + result.host + ":" + result.port);
            });
        });
    }

    /* Use this after changing networks to jump directly when discovery succeeds without reconfiguring certificates. */
    private void searchAndUse() {
        if (!store.paired()) {
            pair(null);
            return;
        }
        toast(ui("正在搜索 Wi-Fi 网段…", "Wi-Fi ネットワークを検索中…", "Scanning the Wi-Fi network…"));
        operations.execute("scan-use", () -> {
            Discovery.Result result = Discovery.scan(this, store.port(), store.host());
            postResult(() -> {
                if (isFinishing()) {
                    return;
                }
                if (!result.found()) {
                    showScanFailure(result);
                    return;
                }
                store.rememberTarget(result.host, result.port);
                if (loadCertificates()) {
                    loadPage();
                    toast(ui("已切到 ", "接続先を変更しました：", "Switched to ") + result.host);
                }
            });
        });
    }

    /* After pairing fails, scans the subnet once automatically and fills the found address back into the pairing box so the user only needs to enter the pairing code again. */
    private void autoScanForPair() {
        operations.execute("scan-auto", () -> {
            Discovery.Result result = Discovery.scan(this, store.port(), store.host());
            if (!result.found()) {
                return;
            }
            final String found = result.host;
            postResult(() -> {
                if (pairHostField != null && !isFinishing()) {
                    pairHostField.setText(found);
                    toast(ui("自动找到出图台：", "SD Studio を検出しました：", "Detected SD Studio: ") + found + ui("，填上配对码再点「配对」", "。コードを入力して「ペアリング」を押してください", ". Enter the code and tap Pair"));
                }
            });
        });
    }

    /* Search failure shows the Wi-Fi subnet, candidate count, and TCP/HTTP results so users can tell no Wi-Fi from port, firewall, or certificate probe failure. */
    private void showScanFailure(Discovery.Result result) {
        if (isFinishing()) {
            return;
        }
        ShellDialog.alert(this,ui("没找到电脑", "PC が見つかりません", "PC not found"),
                scanFailureMessage(result),ui("知道了", "OK", "OK"),null)
                .show();
    }

    /* Change only the computer address without touching certificates, since paired certificates are address-independent across Wi-Fi and hotspot switches. */
    private String localizedVpnHint(String host) {
        String hint = Discovery.vpnHint(host);
        return hint == null ? null : ui(hint,
                "現在のアドレス " + host + " は VPN または仮想ネットワークの可能性があります。PC の LAN アドレスを指定してください。",
                "The current address " + host + " may belong to a VPN or virtual network. Enter the PC's LAN address.");
    }

    private String scanFailureMessage(Discovery.Result result) {
        String diagnostic = result.diagnostics();
        String message = ui(
                diagnostic,
                "同じ Wi-Fi に接続しているか、PC のモバイル接続とファイアウォールの設定を確認してください。",
                "Check that the phone and PC share a Wi-Fi network, and verify the PC's mobile connection and firewall settings.");
        if (message.equals(diagnostic)) return message;
        return message + "\n\n" + ui("扫描端口：", "スキャンしたポート：", "Scanned port: ") + result.port
                + "\n" + ui("已探测：", "確認したアドレス：", "Addresses checked: ") + result.probed
                + "\n" + ui("扫描耗时：", "スキャン時間：", "Scan duration: ") + result.elapsedMs + " ms";
    }

    private void addLabeledField(LinearLayout box, EditText field) {
        field.setId(View.generateViewId());
        TextView label = new TextView(this);
        label.setText(field.getContentDescription());
        label.setLabelFor(field.getId());
        int gap=Math.round(8*getResources().getDisplayMetrics().density);
        LinearLayout.LayoutParams labelParams=new LinearLayout.LayoutParams(-1,-2);
        labelParams.topMargin=gap*2; labelParams.bottomMargin=gap;
        box.addView(label,labelParams);
        box.addView(field,new LinearLayout.LayoutParams(-1,-2));
    }

    private void editHost() {
        float density = getResources().getDisplayMetrics().density;
        int pad = (int) (18 * density);

        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(pad, pad, pad, 0);

        EditText host = new EditText(this);
        host.setContentDescription(ui("电脑地址", "PC のアドレス", "PC address"));
        host.setText(store.host());
        host.setInputType(InputType.TYPE_CLASS_TEXT);
        addLabeledField(box, host);

        EditText port = new EditText(this);
        port.setContentDescription(ui("端口", "ポート", "Port"));
        port.setText(String.valueOf(store.port()));
        port.setInputType(InputType.TYPE_CLASS_NUMBER);
        addLabeledField(box, port);

        String hint = localizedVpnHint(store.host());
        AlertDialog dialog = new AlertDialog.Builder(this)
                .setTitle(ui("电脑地址", "PC のアドレス", "PC address"))
                .setMessage(hint)
                .setView(box)
                .setPositiveButton(ui("保存并重连", "保存して再接続", "Save and reconnect"), (target, which) -> {
                    String address = host.getText().toString().trim();
                    if (address.isEmpty()) {
                        toast(ui("地址不能是空的", "アドレスを入力してください", "Enter an address"));
                        return;
                    }
                    store.rememberTarget(address, parseInt(port.getText().toString().trim(), 7871));
                    if (loadCertificates()) {
                        loadPage();
                        toast(ui("已切到 ", "接続先を変更しました：", "Switched to ") + address);
                    } else {
                        pair(ui("本机证书读不出来，重新配一次。", "端末の証明書を読み込めません。もう一度ペアリングしてください。", "Could not read local certificate. Please pair again."));
                    }
                })
                .setNegativeButton(ui("取消", "キャンセル", "Cancel"), null)
                .setNeutralButton(ui("自动搜索", "自動検出", "Find PC"), null)
                .create();
        ShellDialog.showAlert(dialog);
        ShellDialog.styleForm(this,dialog);
        dialog.getButton(AlertDialog.BUTTON_NEUTRAL).setOnClickListener(view -> searchInto(host));
    }

    @Override
    public boolean onOptionsItemSelected(MenuItem item) {
        return performSettingsAction(item.getItemId()) || super.onOptionsItemSelected(item);
    }

    private boolean performSettingsAction(int action) {
        switch (action) {
            case 5:
                startBackend();
                return true;
            case 8:
                restartBackend();
                return true;
            case 6:
                editHost();
                return true;
            case 7:
                searchAndUse();
                return true;
            case 1:
                // Keep native menu refresh aligned with page settings and reload after draft cleanup completes.
                web.evaluateJavascript("typeof resetGenerationDefaults === 'function'", value -> {
                    if ("true".equals(value)) {
                        web.evaluateJavascript("resetGenerationDefaults().then(() => location.reload()).catch(e => { if (typeof toast === 'function') toast(String(e), 'err'); })", null);
                    } else web.reload();
                });
                return true;
            case 2:
                checkUpdate();
                return true;
            case 3:
                ShellDialog.confirm(this,ui("重新配对", "再ペアリング", "Pair again"),
                        ui("会删掉这台手机上存的证书，然后在电脑上重新生成一个配对码。", "このスマホの証明書を削除します。PC で新しいコードを作成してください。", "This removes the phone certificate. Create a new code on the PC."),
                        ui("确定", "OK", "OK"), () -> {
                            store.forget();
                            ca = null;
                            apiFactory = null;
                            loadPage();
                            pair(null);
                        },ui("取消", "キャンセル", "Cancel"),null)
                        .show();
                return true;
            case 4:
                ShellDialog.alert(this,ui("关于", "アプリ情報", "About"),
                        ui("版本：", "バージョン：", "Version: ") + SHELL_VERSION_NAME
                                + " (" + SHELL_VERSION + ")"
                                + "\n" + ui("设备：", "端末：", "Device: ") + store.deviceName()
                                + "\n" + ui("电脑：", "PC：", "PC: ") + store.host() + ":" + store.port()
                                + "\n\n" + ui("证书指纹：", "証明書の指紋：", "Certificate fingerprint:")
                                + "\n" + Certs.pretty(store.caFingerprint()),ui("好", "OK", "OK"),null)
                        .show();
                return true;
            default:
                return false;
        }
    }

    private void cancelPairing() {
        // Canceling pairing returns to the local UI.
    }

    @Override
    public void onBackPressed() {
        if(viewer!=null&&viewer.isImageVisible()){viewer.dismiss();return;}
        if (backPending) return;
        backPending = true;
        final int generation = backGeneration;
        // On screen restore, let WebView restore events and layout before consuming this back action.
        web.postDelayed(() -> dispatchWebBack(generation, 0),
                Math.max(0, resumeBackAfter - android.os.SystemClock.uptimeMillis()));
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (web != null) web.onResume();
        resumeBackAfter = android.os.SystemClock.uptimeMillis() + 350;
    }

    @Override
    protected void onPause() {
        ++backGeneration;
        backPending = false;
        if (web != null) web.onPause();
        super.onPause();
    }

    private void dispatchWebBack(int generation, int attempt) {
        if (generation != backGeneration || isFinishing() || isDestroyed()) return;
        web.evaluateJavascript(
                "(function(){try{return document.readyState!=='loading'&&typeof window.SDShellBack==='function'"
                        + "?!!window.SDShellBack():null}catch(e){return null}})()",
                value -> {
                    if (generation != backGeneration || isFinishing() || isDestroyed()) return;
                    if (!"true".equals(value) && !"false".equals(value)) {
                        // Not-ready or script error responses are not returned as the home page; keep the request pending until available and never mistakenly fall back to the background.
                        if (attempt < 20) web.postDelayed(() -> dispatchWebBack(generation, attempt + 1), 100);
                        else backPending = false;
                        return;
                    }
                    backPending = false;
                    if ("true".equals(value)) {
                        return;
                    }
                    if (web.canGoBack()) {
                        web.goBack();
                    } else {
                        // Home back follows Android task-preservation behavior to avoid losing edit state.
                        moveTaskToBack(true);
                    }
                });
    }

    @Override
    protected void onDestroy() {
        operations.close();
        if(viewer!=null)viewer.dismiss();
        if(offline!=null)offline.stop();
        web.destroy();
        super.onDestroy();
    }

    // WebView callbacks.

    /* Callback for the web HTML input type file; the default WebChromeClient ignores file chooser requests, so handle them, open the system picker, and return the result in onActivityResult, otherwise tapping choose reference image does nothing in the mobile WebView. */
    private final class Chooser extends WebChromeClient {

        @Override
        public boolean onJsConfirm(WebView view, String url, String message, JsResult result) {
            // WebView does not handle JS confirm() by default and returns cancel, so hooks must be handled or delete, update, and restart confirmations always cancel.
            ShellDialog.show(MainActivity.this,
                    ui("确认", "確認", "Confirm"), message,
                    ui("确定", "OK", "OK"), result::confirm,
                    ui("取消", "キャンセル", "Cancel"), result::cancel,
                    result::cancel).show();
            return true;
        }

        @Override
        public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                                         FileChooserParams params) {
            if (fileChooser != null) {
                fileChooser.onReceiveValue(null);      // Release any unfinished previous request so callbacks do not remain pending.
            }
            fileChooser = callback;
            try {
                // createIntent() provides the gallery or file picker based on the web page accept attribute image/*.
                startActivityForResult(params.createIntent(), REQUEST_FILE);
                return true;
            } catch (Exception error) {
                fileChooser = null;
                toast(ui("这台手机上没有能选图的应用：", "画像を選択できるアプリがありません：", "No image picker is available: ") + error.getMessage());
                return false;
            }
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode != REQUEST_FILE) {
            super.onActivityResult(requestCode, resultCode, data);
            return;
        }
        Uri[] picked = null;
        if (resultCode == RESULT_OK && data != null) {
            ClipData clip = data.getClipData();
            if (clip != null) {                        // Some galleries return results in ClipData.
                picked = new Uri[clip.getItemCount()];
                for (int i = 0; i < clip.getItemCount(); i++) {
                    picked[i] = clip.getItemAt(i).getUri();
                }
            } else if (data.getData() != null) {
                picked = new Uri[]{data.getData()};
            }
        }
        if (fileChooser != null) {
            fileChooser.onReceiveValue(picked);        // Return null on cancel so the web side treats it as no selection.
            fileChooser = null;
        }
    }

    private final class Client extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            return navigate(request.getUrl(), request.isForMainFrame());
        }

        @Override public boolean shouldOverrideUrlLoading(WebView view, String url) {
            return navigate(Uri.parse(url), true);
        }

        private boolean navigate(Uri uri, boolean mainFrame) {
            if (localPairingLink(uri)) {
                if (mainFrame) showComputerConnection();
                return true;
            }
            if ("https".equals(uri.getScheme()) && OfflineClient.HOST.equals(uri.getHost())) return false;
            if (!mainFrame || !("https".equals(uri.getScheme()) || "http".equals(uri.getScheme()))) return true;
            try {
                startActivity(new Intent(Intent.ACTION_VIEW, uri));
            } catch (Exception ignored) {
                toast(ui("这个链接打不开", "リンクを開けません", "Cannot open link"));
            }
            return true;
        }

        @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
            OfflineClient current=offline;
            if(current!=null&&OfflineClient.HOST.equals(request.getUrl().getHost()))return current.intercept(request.getUrl());
            return null;
        }
        @Override public void onReceivedClientCertRequest(WebView view, ClientCertRequest request) {
            request.cancel(); // The pairing certificate is used only by the native gateway.
        }

        @Override
        public void onReceivedSslError(WebView view, SslErrorHandler handler, SslError error) {
            handler.cancel();
        }

        @Override
        public void onReceivedHttpError(WebView view, WebResourceRequest request,
                                        WebResourceResponse response) {
            if (response.getStatusCode() == 403 && request.isForMainFrame()) {
                view.stopLoading();
                pair(ui("这台设备还没配对，或者已经在电脑上被撤销了。", "この端末は未ペアリングまたは PC 側で取り消されました。", "This device is not paired or was revoked on the PC."));
            }
        }

        @Override
        public void onPageFinished(WebView view, String url) {
            // The page can read window.SDShellVersion to decide whether to warn about an outdated shell.
            view.evaluateJavascript("window.SDShellVersion = " + SHELL_VERSION + ";", null);
            if (Build.VERSION.SDK_INT >= 30) syncKeyboardVisibility();
        }
    }

    /* A small set of native information for the web page, enough for version negotiation. */
    private String ui(String zh, String ja, String en) {
        String language = uiLocale;
        if (language == null) {
            language = android.content.res.Resources.getSystem().getConfiguration().getLocales().get(0).getLanguage();
        }
        return "zh".equals(language) ? zh : "en".equals(language) ? en : ja;
    }

    private final class Bridge {
        @JavascriptInterface public void settingsAction(int action) {
            if (action < 1 || action > 8) return;
            postResult(() -> performSettingsAction(action));
        }
        @JavascriptInterface public void pair(){postResult(()->showComputerConnection());}
        @JavascriptInterface public int localVersion(){return 1;}
        @JavascriptInterface public String systemLocale(){
            return android.content.res.Resources.getSystem().getConfiguration().getLocales().get(0).toLanguageTag();
        }
        @JavascriptInterface public boolean saveGalleryImages(String request, String rawIds) {
            OfflineClient client=offline;
            if(client==null||request==null||!request.matches("[a-zA-Z0-9_-]{1,80}")||rawIds==null||rawIds.length()>160000)return false;
            final org.json.JSONArray ids;
            try {
                ids=new org.json.JSONArray(rawIds);
                if(ids.length()==0||ids.length()>10000)return false;
                for(int i=0;i<ids.length();i++)if(ids.getInt(i)<=0)return false;
            }catch(Exception error){return false;}
            if(!gallerySaving.compareAndSet(false,true))return false;
            gallerySaveRequest=request;gallerySaveCancelled.set(false);
            gallerySaveProgress(request,0,ids.length(),0,new org.json.JSONArray(),false,ids,new org.json.JSONArray());
            new Thread(()->{
                android.os.Process.setThreadPriority(android.os.Process.THREAD_PRIORITY_BACKGROUND);
                int saved=0,processed=0;org.json.JSONArray failed=new org.json.JSONArray(),savedIds=new org.json.JSONArray();long last=0;
                try {
                    for(int i=0;i<ids.length();i++) {
                        if(gallerySaveCancelled.get()||isDestroyed()||offline!=client)break;
                        client.galleryOperation(true);
                        int imageId=ids.optInt(i);
                        try {
                            OfflineClient.Result image=client.route("GET","/api/image/"+imageId,new byte[0]);
                            if(image.code!=200||image.file==null||!image.mime.startsWith("image/"))throw new IllegalStateException("Image unavailable");
                            Files.saveImage(MainActivity.this,image.file,image.mime);saved++;savedIds.put(imageId);
                        }catch(Exception error){failed.put(imageId);}
                        processed=i+1;
                        long now=android.os.SystemClock.elapsedRealtime();
                        if(now-last>=200||i+1==ids.length()) {
                            gallerySaveProgress(request,processed,ids.length(),saved,failed,false,ids,savedIds);last=now;
                        }
                    }
                }finally{
                    gallerySaveProgress(request,processed,ids.length(),saved,failed,true,ids,savedIds);
                    client.galleryOperation(false);
                    gallerySaving.set(false);
                }
            },"gallery-save-images").start();
            return true;
        }
        @JavascriptInterface public String gallerySaveStatus(String request) {
            if(request==null)return "{}";
            return request.isEmpty()||gallerySaveRequest.equals(request)?gallerySaveSnapshot:"{}";
        }
        @JavascriptInterface public void cancelGallerySave(String request) {
            if(gallerySaveRequest.equals(request))gallerySaveCancelled.set(true);
        }
        @JavascriptInterface public void galleryOperation(boolean active) {
            if(offline!=null)offline.galleryOperation(active);
        }
        @JavascriptInterface public boolean systemDarkMode() { return systemNightMode(); }
        @JavascriptInterface public String uiLanguagePreference() {
            return uiLanguagePreference;
        }
        @JavascriptInterface public String uiThemePreference() {
            return uiThemePreference;
        }
        @JavascriptInterface public void setUiTheme(boolean dark) {
            postResult(() -> {
                darkUi = dark;
                if (!isDestroyed()) applyWorkspaceBarColors();
            });
        }
        @JavascriptInterface public void setUiThemePreference(String preference) {
            if (!"system".equals(preference) && !"light".equals(preference) && !"dark".equals(preference)) return;
            uiThemePreference = preference;
            store.saveUiThemePreference(preference);
            postResult(() -> {
                darkUi = resolvedDarkUi(preference);
                if (!isDestroyed()) applyWorkspaceBarColors();
            });
        }
        @JavascriptInterface public void setUiLocale(String language) {
            if ("ja".equals(language) || "zh".equals(language) || "en".equals(language)) {
                uiLocale = language;
                UiText.setLocale(language);
            }
        }
        @JavascriptInterface public void setUiLanguagePreference(String preference) {
            if (!"system".equals(preference) && !"zh".equals(preference)
                    && !"ja".equals(preference) && !"en".equals(preference)) return;
            uiLanguagePreference = preference;
            store.saveUiLanguagePreference(preference);
            uiLocale = resolvedUiLocale(preference);
        }
        @JavascriptInterface public String scope(){return offline==null?store.localScope():offline.gallery.scope;}
        @JavascriptInterface public String localStatus(){return offline==null?"{}":offline.state().toString();}
        @JavascriptInterface public void sync(){if(offline!=null)offline.sync();}
        @JavascriptInterface public void setGalleryCacheEnabled(boolean enabled) {
            OfflineClient client = offline;
            if (client != null) client.setGalleryCacheEnabled(enabled);
        }
        @JavascriptInterface public void manageLocal(){postResult(()->showLocalStorage());}
        @JavascriptInterface public void cancelCatalog(String id) {
            OfflineClient client = offline;
            if (client != null && id != null) client.catalog.cancel(id);
        }
        @JavascriptInterface public void request(String id,String method,String path,String encodedBody) {
            OfflineClient client=offline;
            if(client==null||!id.matches("[a-zA-Z0-9_-]{1,80}")||encodedBody.length()>24*1024*1024)return;
            boolean onlineCover="GET".equals(method) && path.startsWith("/api/online/cover?");
            boolean catalog="GET".equals(method) && path.startsWith("/api/online/models?");
            Runnable send = () -> {
                OfflineClient.Result result;
                try {result=client.route(method,path,Base64.decode(encodedBody,Base64.DEFAULT));}
                catch(Exception error){result=OfflineClient.Result.error(ui("本地请求失败", "ローカルリクエストに失敗しました", "Local request failed"),500);}
                try {
                    String script="window.SDLocalResolve&&window.SDLocalResolve("+JSONObject.quote(id)+","+result.code+","+
                            JSONObject.quote(result.mime)+","+JSONObject.quote(Base64.encodeToString(result.bytes(),Base64.NO_WRAP))+");";
                    postResult(()->{if(!isDestroyed()&&offline==client)web.evaluateJavascript(script,null);});
                }catch(Exception ignored){}
            };
            try {
                if (catalog) client.catalog.submit(id, send);
                else if (onlineCover) client.onlineCovers.execute(send);
                else if (path.startsWith("/api/gallery/batch")) client.galleryRequests.execute(send);
                else client.requests.execute(send);
            } catch (java.util.concurrent.RejectedExecutionException closed) {
                if (offline == client && !isDestroyed()) throw closed;
            }
        }
        @JavascriptInterface public boolean viewImage(int id,String sequence) {
            OfflineClient client=offline;
            if(client==null||client.gallery.original(id)==null)return false;
            try {
                JSONArray raw = new JSONArray(sequence);
                java.util.List<Integer> ids = ViewerSequence.collect(id, raw.length(), raw::getInt,
                        member -> client.gallery.original(member) != null);
                postResult(()->{
                    if(isDestroyed()||offline!=client)return;
                    viewer=new LocalViewer(MainActivity.this,client.gallery,ids,id,new LocalViewer.Actions(){
                        public void details(int selected,java.util.List<Integer> sequenceIds){
                            // While the native viewer is still on top, switch the underlying page and system bars to pure black first, then let the web page draw the detail view before dismissing the viewer.
                            setViewerDetails(true);
                            String script="(function(){"
                                    +"if(typeof openNativeDetails!=='function')return;"
                                    +"Promise.resolve(openNativeDetails("+selected+","+new JSONArray(sequenceIds).toString()+"))"
                                    +".then(function(ready){if(ready===false)return;requestAnimationFrame(function(){requestAnimationFrame(function(){"
                                    +"try{SDShell.detailsShown();}catch(e){}});});})"
                                    +".catch(function(){});})();";
                            web.evaluateJavascript(script,null);
                        }
                        public void save(int selected){
                            ShellDialog.confirm(MainActivity.this,
                                    ui("保存这张图", "画像を保存", "Save image"),
                                    ui("把这张图存进手机相册（SD Studio）。", "この画像をスマホの写真（SD Studio）に保存します。", "Save this image to your phone's SD Studio album."),
                                    ui("保存到相册", "写真に保存", "Save to Photos"),
                                    () -> saveImage("https://"+OfflineClient.HOST+"/api/image/"+selected),
                                    ui("取消", "キャンセル", "Cancel"),null).show();
                        }
                    });viewer.setLanguage(uiLocale);viewer.show();
                });return true;
            }catch(Exception error){return false;}
        }
        @JavascriptInterface public void resumeViewer(int selected) {
            postResult(()->{
                if(isDestroyed())return;
                if(viewer!=null){
                    viewer.resumeImage(selected);
                    View decor=viewer.getWindow()==null?null:viewer.getWindow().getDecorView();
                    Runnable finish=()->{
                        if(isDestroyed())return;
                        setViewerDetails(false);
                        web.evaluateJavascript("window.SDNativeViewerResumed&&window.SDNativeViewerResumed();",null);
                    };
                    if(decor!=null)decor.postOnAnimation(()->decor.postOnAnimation(finish));
                    else finish.run();
                }else{
                    setViewerDetails(false);
                    web.evaluateJavascript("window.SDNativeViewerResumed&&window.SDNativeViewerResumed();",null);
                }
            });
        }
        /* Hide the native viewer only after the web detail layer has drawn and committed a composited frame, avoiding flashes of gallery or unpainted frames. */
        @JavascriptInterface public void detailsShown() {
            postResult(()->{
                if(isDestroyed()||viewer==null||!viewer.isWaitingForDetails())return;
                final LocalViewer current=viewer;
                setViewerDetails(true);
                web.postVisualStateCallback(android.os.SystemClock.uptimeMillis(), new WebView.VisualStateCallback(){
                    @Override public void onComplete(long requestId){
                        if(!isDestroyed()&&viewer==current&&current.isWaitingForDetails()){
                            current.detailsShown();
                            web.evaluateJavascript("window.SDNativeDetailsReady&&window.SDNativeDetailsReady();",null);
                        }
                    }
                });
            });
        }
        @JavascriptInterface public void discardViewer() {
            postResult(()->{if(viewer!=null){viewer.dismiss();viewer=null;}setViewerDetails(false);});
        }
        @JavascriptInterface
        public int version() {
            return SHELL_VERSION;
        }

        @JavascriptInterface
        public String platform() {
            return "android";
        }

        @JavascriptInterface
        public String device() {
            return store.deviceName();
        }
    }

    // Utility helpers.

    private void showLocalStorage() {
        OfflineClient client=offline;if(client==null)return;
        JSONObject state=client.state();
        String text=state.optInt("count")+ui(" 张原图 · ", " 枚の原画像 · ", " original image(s) · ")+String.format(java.util.Locale.ROOT,"%.1f",state.optLong("bytes")/1048576.0)+" MB\n"
                +(state.optBoolean("connected")?ui("已连接电脑", "PC に接続済み", "Connected to PC"):ui("电脑未连接，已缓存的图仍可翻阅和放大", "PC に未接続です。保存済みの画像は閲覧・拡大できます", "PC disconnected. Cached images can still be viewed and zoomed"))
                +"\n"+ui("原图保存在应用内部，未导出到相册。", "原画像はアプリ内に保存され、写真アプリには書き出されていません。", "Originals are stored in the app. They have not been exported to Photos.")+(state.optString("message").isEmpty()?"":"\n\n"+state.optString("message"));
        AlertDialog gallery = new AlertDialog.Builder(this).setTitle(ui("手机本地图库", "端末内ギャラリー", "Local gallery")).setMessage(text)
                .setPositiveButton(client.paused()?ui("继续同步", "同期を再開", "Resume sync"):ui("立即同步", "今すぐ同期", "Sync now"),(d,w)->{if(client.paired())client.pause(false);else pair(null);})
                .setNeutralButton(ui("清理本地", "端末内を整理", "Clear local files"),(d,w)->confirmClearLocalStorage(client))
                .setNegativeButton(ui("电脑连接", "PC 接続", "PC connection"),(d,w)->showComputerConnection()).create();
        ShellDialog.showAlert(gallery);
    }
    private void confirmClearLocalStorage(OfflineClient client) {
        AlertDialog clear = new AlertDialog.Builder(this).setTitle(ui("清理手机上的原图？", "端末内の画像を削除しますか？", "Clear local images?"))
                        .setMessage(ui("只清理这台手机的图库缓存，不删除电脑原图或编辑草稿。自动同步会暂停，可随后继续同步。", "端末内の画像キャッシュを削除します。PC 上の原画像と下書きは保持されます。自動同期は一時停止し、後で再開できます。", "This clears the phone image cache. PC originals and editing drafts are kept. Auto-sync pauses and can be resumed."))
                        .setPositiveButton(ui("清理", "削除", "Clear"),(a,b)->client.clearLocal(()->web.post(()->{web.evaluateJavascript("loadGallery(true)",null);toast(ui("本地图库已清理，电脑原图保留", "端末内のキャッシュを削除しました。PC 上の原画像は保持されています", "Local cache cleared. PC originals were kept"));})))
                        .setNegativeButton(ui("取消", "キャンセル", "Cancel"),null).create();
        ShellDialog.showAlert(clear);
    }
    private void showComputerConnection() {
        if(!store.paired()){pair(null);return;}
        ShellDialog.choices(this,store.host()+":"+store.port(),
                new String[]{ui("修改电脑地址", "PC のアドレスを変更", "Change PC address"),ui("自动搜索电脑", "PC を自動検索", "Find PC automatically"),ui("启动电脑后端", "PC バックエンドを起動", "Start PC backend"),ui("检查客户端更新", "更新を確認", "Check for updates"),ui("重新配对", "再ペアリング", "Pair again")},which->{
                    if(which==0)editHost();else if(which==1)searchAndUse();else if(which==2)startBackend();else if(which==3)checkUpdate();else pair(null);
                },ui("返回", "戻る", "Back")).show();
    }

    /* Extract the version number from filenames like sd-shell-11.apk as a fallback when the PC manifest cannot be read. */
    private static int versionFromApkName(String name) {
        if (name == null) {
            return 0;
        }
        Matcher match = Pattern.compile("-(\\d+)\\.apk$", Pattern.CASE_INSENSITIVE).matcher(name);
        return match.find() ? parseInt(match.group(1), 0) : 0;
    }

    private static int parseInt(String text, int fallback) {
        try {
            return Integer.parseInt(text);
        } catch (NumberFormatException ignored) {
            return fallback;
        }
    }

    private void postResult(Runnable action) {
        runOnUiThread(() -> {
            if (!isFinishing() && !isDestroyed()) action.run();
        });
    }

    private void toast(String message) {
        postResult(() -> Toast.makeText(this, message, Toast.LENGTH_SHORT).show());
    }
}


