package com.sdstudio.mobile;

import android.util.Base64;

import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.security.KeyStore;
import java.security.MessageDigest;
import java.security.PrivateKey;
import java.security.SecureRandom;
import java.security.cert.Certificate;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;

import javax.net.ssl.KeyManagerFactory;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManagerFactory;

/** 证书相关的杂活：PEM 拆包、指纹、TLS 上下文、地址核对。 */
final class Certs {

    private Certs() {
    }

    /** 从 PEM 里抠出 DER。手机侧不需要生成密钥，只要读电脑发回来的证书。 */
    static byte[] pemToDer(String pem) {
        String body = pem
                .replaceAll("-----BEGIN [^-]+-----", "")
                .replaceAll("-----END [^-]+-----", "")
                .replaceAll("\\s", "");
        return Base64.decode(body, Base64.DEFAULT);
    }

    static X509Certificate x509(String pem) throws Exception {
        CertificateFactory factory = CertificateFactory.getInstance("X.509");
        return (X509Certificate) factory.generateCertificate(new ByteArrayInputStream(pemToDer(pem)));
    }

    static String sha256Hex(byte[] data) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        byte[] out = digest.digest(data);
        StringBuilder text = new StringBuilder(out.length * 2);
        for (byte item : out) {
            text.append(Character.forDigit((item >> 4) & 0xF, 16));
            text.append(Character.forDigit(item & 0xF, 16));
        }
        return text.toString();
    }

    static String fingerprint(X509Certificate cert) throws Exception {
        return sha256Hex(cert.getEncoded());
    }

    /** 好看一点：AB12 CD34 …（和电脑上配对页显示的格式一致，方便肉眼核对） */
    static String pretty(String fingerprint) {
        String head = fingerprint == null ? "" : fingerprint.toUpperCase();
        if (head.length() > 32) {
            head = head.substring(0, 32);
        }
        StringBuilder text = new StringBuilder();
        for (int i = 0; i < head.length(); i += 4) {
            if (i > 0) {
                text.append(' ');
            }
            text.append(head, i, Math.min(i + 4, head.length()));
        }
        return text.toString();
    }

    /** 只信任指定 CA 的 TLS 上下文。 */
    static SSLSocketFactory trustFactory(X509Certificate ca) throws Exception {
        TrustManagerFactory tmf = anchorFactory(ca);
        SSLContext context = SSLContext.getInstance("TLS");
        context.init(null, tmf.getTrustManagers(), new SecureRandom());
        return context.getSocketFactory();
    }

    /** 带客户端证书的 TLS 上下文 —— mTLS 的另一半。 */
    static SSLSocketFactory clientFactory(File keyStore, char[] password, X509Certificate ca)
            throws Exception {
        KeyStore keys = KeyStore.getInstance("PKCS12");
        try (FileInputStream in = new FileInputStream(keyStore)) {
            keys.load(in, password);
        }
        KeyManagerFactory kmf = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm());
        kmf.init(keys, password);
        SSLContext context = SSLContext.getInstance("TLS");
        context.init(kmf.getKeyManagers(), anchorFactory(ca).getTrustManagers(), new SecureRandom());
        return context.getSocketFactory();
    }

    static PrivateKey clientKey(File keyStore, char[] password) throws Exception {
        return (PrivateKey) readKeyStore(keyStore, password).getKey("client", password);
    }

    static X509Certificate[] clientChain(File keyStore, char[] password) throws Exception {
        Certificate[] chain = readKeyStore(keyStore, password).getCertificateChain("client");
        List<X509Certificate> out = new ArrayList<>();
        if (chain != null) {
            for (Certificate item : chain) {
                out.add((X509Certificate) item);
            }
        }
        return out.toArray(new X509Certificate[0]);
    }

    /** 这张服务器证书是不是我们那张 CA 签的。 */
    static boolean issuedBy(X509Certificate leaf, X509Certificate ca) {
        if (leaf == null || ca == null) {
            return false;
        }
        try {
            leaf.verify(ca.getPublicKey());
            return true;
        } catch (Exception ignored) {
            return false;
        }
    }

    /**
     * 证书里的地址和要连的主机对不对得上。只看 SAN，不看 CN（CN 早废弃了）。
     * 防的是「有人拿我们这张 CA 签了别的名字」——虽然概率极低，但检查很便宜。
     */
    static boolean hostMatches(X509Certificate cert, String host) {
        if (cert == null || host == null || host.isEmpty()) {
            return false;
        }
        boolean wantIp = host.matches("\\d{1,3}(\\.\\d{1,3}){3}");
        try {
            Collection<List<?>> names = cert.getSubjectAlternativeNames();
            if (names == null) {
                return false;
            }
            for (List<?> entry : names) {
                if (entry == null || entry.size() < 2) {
                    continue;
                }
                Object type = entry.get(0);
                Object value = entry.get(1);
                if (!(type instanceof Integer) || !(value instanceof String)) {
                    continue;
                }
                int kind = (Integer) type;
                if (wantIp && kind == 7 && host.equals(value)) {
                    return true;
                }
                if (!wantIp && kind == 2 && host.equalsIgnoreCase((String) value)) {
                    return true;
                }
            }
        } catch (Exception ignored) {
            return false;
        }
        return false;
    }

    private static KeyStore readKeyStore(File file, char[] password) throws Exception {
        KeyStore keys = KeyStore.getInstance("PKCS12");
        try (FileInputStream in = new FileInputStream(file)) {
            keys.load(in, password);
        }
        return keys;
    }

    private static TrustManagerFactory anchorFactory(X509Certificate ca) throws Exception {
        KeyStore anchors = KeyStore.getInstance(KeyStore.getDefaultType());
        anchors.load(null, null);
        anchors.setCertificateEntry("ca", ca);
        TrustManagerFactory tmf = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());
        tmf.init(anchors);
        return tmf;
    }
}
