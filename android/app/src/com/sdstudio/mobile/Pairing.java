package com.sdstudio.mobile;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.Charset;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.KeyStore;
import java.security.SecureRandom;
import java.security.cert.Certificate;
import java.security.cert.X509Certificate;

import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

/* Pairing exchanges a one-time code for a client certificate issued by the local CA; the key is generated on the phone and only the public key leaves it, so the private key never leaves this device and an intercepted pairing response only contains public certificates. */
final class Pairing {

    private static final Charset UTF8 = Charset.forName("UTF-8");

    static final class Result {
        String caFingerprint = "";
        String serverFingerprint = "";
        String device = "";
    }

    private Pairing() {
    }

    /* First contact has no CA, so accept the peer certificate (TOFU); after pairing, show the CA fingerprint to verify with the desktop pairing page and revoke and restart on mismatch. */
    private static final class Capture implements X509TrustManager {
        X509Certificate leaf;

        @Override
        public void checkClientTrusted(X509Certificate[] chain, String authType) {
        }

        @Override
        public void checkServerTrusted(X509Certificate[] chain, String authType) {
            if (chain != null && chain.length > 0) {
                leaf = chain[0];
            }
        }

        @Override
        public X509Certificate[] getAcceptedIssuers() {
            return new X509Certificate[0];
        }
    }

    static Result claim(String host, int port, String code, String deviceName, Store store)
            throws Exception {
        KeyPairGenerator generator = KeyPairGenerator.getInstance("RSA");
        generator.initialize(2048);
        KeyPair pair = generator.generateKeyPair();

        Capture capture = new Capture();
        SSLContext context = SSLContext.getInstance("TLS");
        context.init(null, new TrustManager[]{capture}, new SecureRandom());

        JSONObject body = new JSONObject();
        body.put("code", code);
        body.put("pubkey", pem("PUBLIC KEY", pair.getPublic().getEncoded()));
        body.put("name", deviceName);

        JSONObject reply = post(context.getSocketFactory(), host, port, "/api/pair/claim", body.toString());
        String caPem = reply.getString("ca_crt");
        String clientPem = reply.getString("client_crt");
        X509Certificate ca = Certs.x509(caPem);
        X509Certificate client = Certs.x509(clientPem);

        KeyStore keys = KeyStore.getInstance("PKCS12");
        keys.load(null, null);
        keys.setKeyEntry("client", pair.getPrivate(), Store.PASS, new Certificate[]{client, ca});
        ByteArrayOutputStream buffer = new ByteArrayOutputStream();
        keys.store(buffer, Store.PASS);

        Result result = new Result();
        result.caFingerprint = Certs.fingerprint(ca);
        result.serverFingerprint = capture.leaf == null ? "" : Certs.fingerprint(capture.leaf);
        result.device = reply.optString("device", deviceName);

        store.writeCa(caPem);
        store.writeKeyStore(buffer.toByteArray());
        store.save(host, port, result.caFingerprint, result.serverFingerprint, result.device);
        return result;
    }

    static JSONObject post(SSLSocketFactory factory, String host, int port, String path, String json)
            throws Exception {
        return post(factory, host, port, path, json, 20000);
    }

    /* Use readTimeoutMs for long endpoints like backend start, since cold-starting A1111 takes 56 seconds and a short read timeout fails while the server is still starting. */
    static JSONObject post(SSLSocketFactory factory, String host, int port, String path, String json,
                           int readTimeoutMs) throws Exception {
        HttpURLConnection conn = open(factory, host, port, path, readTimeoutMs);
        conn.setRequestMethod("POST");
        conn.setDoOutput(true);
        conn.setRequestProperty("Content-Type", "application/json");
        conn.setRequestProperty("Accept", "application/json");
        try (OutputStream out = conn.getOutputStream()) {
            out.write(json.getBytes(UTF8));
        }
        int status = conn.getResponseCode();
        String text = read(status < 400 ? conn.getInputStream() : conn.getErrorStream());
        conn.disconnect();
        JSONObject reply = text.isEmpty() ? new JSONObject() : new JSONObject(text);
        if (status >= 400) {
            throw new IllegalStateException(reply.optString("error", "HTTP " + status));
        }
        return reply;
    }

    static String get(SSLSocketFactory factory, String host, int port, String path) throws Exception {
        HttpURLConnection conn = open(factory, host, port, path);
        int status = conn.getResponseCode();
        String text = read(status < 400 ? conn.getInputStream() : conn.getErrorStream());
        conn.disconnect();
        if (status >= 400) {
            throw new IllegalStateException("HTTP " + status);
        }
        return text;
    }

    private static HttpURLConnection open(SSLSocketFactory factory, String host, int port, String path)
            throws Exception {
        return open(factory, host, port, path, 20000);
    }

    private static HttpURLConnection open(SSLSocketFactory factory, String host, int port, String path,
                                          int readTimeoutMs) throws Exception {
        HttpURLConnection conn = (HttpURLConnection) new URL(
                "https://" + host + ":" + port + path).openConnection();
        if (factory != null && conn instanceof HttpsURLConnection) {
            ((HttpsURLConnection) conn).setSSLSocketFactory(factory);
        }
        conn.setConnectTimeout(8000);
        conn.setReadTimeout(readTimeoutMs);
        return conn;
    }

    static String read(InputStream in) throws Exception {
        if (in == null) {
            return "";
        }
        ByteArrayOutputStream buffer = new ByteArrayOutputStream();
        byte[] chunk = new byte[8192];
        int count;
        while ((count = in.read(chunk)) > 0) {
            buffer.write(chunk, 0, count);
        }
        in.close();
        return buffer.toString("UTF-8");
    }

    static String pem(String label, byte[] der) {
        String body = android.util.Base64.encodeToString(der, android.util.Base64.NO_WRAP);
        StringBuilder text = new StringBuilder();
        text.append("-----BEGIN ").append(label).append("-----\n");
        for (int i = 0; i < body.length(); i += 64) {
            text.append(body, i, Math.min(i + 64, body.length())).append('\n');
        }
        text.append("-----END ").append(label).append("-----\n");
        return text.toString();
    }
}
