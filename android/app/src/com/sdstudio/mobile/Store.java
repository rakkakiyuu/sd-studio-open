package com.sdstudio.mobile;

import android.content.Context;
import android.content.SharedPreferences;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.Charset;

/* Pairing data and the last local gallery namespace; gallery files and drafts are not deleted when pairing is removed. */
final class Store {

    /* PKCS12 password is a format requirement because the file is already in app-private storage; the real boundary is that the private key never leaves the phone. */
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
            // If creation fails, later file writes throw and report the error to the user there.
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

    /* Only the address and port are stored, even after pairing fails, so the next launch does not require typing them again. */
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
