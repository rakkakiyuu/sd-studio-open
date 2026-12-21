package com.sdstudio.mobile;

import android.content.Context;
import android.content.SharedPreferences;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.Charset;

/** 配对资料与最后一次本地图库命名空间。图库文件和草稿不随解除配对删除。 */
final class Store {

    /**
     * PKCS12 的口令。文件本身就在 app 私有目录里，这口令只是格式要求，
     * 不是安全边界 —— 真正的边界是「私钥不出手机」。
     */
    static final char[] PASS = "sd-studio".toCharArray();

    private static final Charset UTF8 = Charset.forName("UTF-8");

    private final SharedPreferences prefs;
    private final File dir;
    private final SharedPreferences local;

    Store(Context context) {
        prefs = context.getSharedPreferences("sd_shell", Context.MODE_PRIVATE);
        local = context.getSharedPreferences("sd_local", Context.MODE_PRIVATE);
        dir = new File(context.getFilesDir(), "pair");
        if (!dir.isDirectory()) {
            // 建不出来后面写文件会抛错，那里再报给用户看
            dir.mkdirs();
        }
    }

    String host() {
        return prefs.getString("host", "");
    }

    int port() {
        return prefs.getInt("port", 7871);
    }

    String deviceName() {
        return prefs.getString("device", UiText.t("Android 手机", "Android 端末", "Android phone"));
    }

    String caFingerprint() {
        return prefs.getString("ca_fp", "");
    }

    String serverFingerprint() {
        return prefs.getString("server_fp", "");
    }

    String uiLanguagePreference() {
        return local.getString("ui_language", "system");
    }

    String uiThemePreference() {
        return local.getString("ui_theme", "");
    }

    void saveUiLanguagePreference(String value) {
        local.edit().putString("ui_language", value).commit();
    }

    void saveUiThemePreference(String value) {
        local.edit().putString("ui_theme", value).commit();
    }

    String localScope() {
        String current = caFingerprint();
        if (!current.isEmpty()) {local.edit().putString("last_scope",current).apply(); return current;}
        return local.getString("last_scope","unpaired");
    }

    File caFile() {
        return new File(dir, "ca.pem");
    }

    File keyStore() {
        return new File(dir, "client.p12");
    }

    boolean paired() {
        return keyStore().isFile() && caFile().isFile() && host().length() > 0;
    }

    void save(String host, int port, String caFingerprint, String serverFingerprint, String device) {
        prefs.edit()
                .putString("host", host)
                .putInt("port", port)
                .putString("ca_fp", caFingerprint)
                .putString("server_fp", serverFingerprint)
                .putString("device", device)
                .apply();
    }

    /** 只记地址和端口。配对失败时也存 —— 下次打开不用重新敲一遍。 */
    void rememberTarget(String host, int port) {
        prefs.edit().putString("host", host).putInt("port", port).apply();
    }

    void forget() {
        localScope();
        prefs.edit().clear().apply();
        delete(caFile());
        delete(keyStore());
    }

    void writeCa(String pem) throws IOException {
        write(caFile(), pem.getBytes(UTF8));
    }

    void writeKeyStore(byte[] data) throws IOException {
        write(keyStore(), data);
    }

    private static void write(File file, byte[] data) throws IOException {
        try (OutputStream out = new FileOutputStream(file)) {
            out.write(data);
        }
    }

    private static void delete(File file) {
        if (file.isFile() && !file.delete()) {
            file.deleteOnExit();
        }
    }
}
