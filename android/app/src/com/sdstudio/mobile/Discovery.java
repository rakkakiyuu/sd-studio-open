package com.sdstudio.mobile;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.LinkAddress;
import android.net.LinkProperties;
import android.net.Network;
import android.net.NetworkCapabilities;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.InterfaceAddress;
import java.net.NetworkInterface;
import java.net.Proxy;
import java.net.Socket;
import java.net.URL;
import java.security.SecureRandom;
import java.security.cert.X509Certificate;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.Callable;
import java.util.concurrent.CompletionService;
import java.util.concurrent.ExecutorCompletionService;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;

import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

/* Trust-all certificates only for discovery /api/version TOFU probing, never stored or used by Pairing.claim or paired connections whose certificate and hostname checks stay intact. */
final class Discovery {

    static final int DEFAULT_PORT = 7871;

    /* Timeout for one TCP probe, which only checks whether the port is open, so shorter is better. */
    private static final int TCP_TIMEOUT_MS = 320;
    private static final int HTTP_CONNECT_TIMEOUT_MS = 1200;
    private static final int HTTP_READ_TIMEOUT_MS = 1800;
    /* Total budget for one auto-search run: cancel remaining tasks at timeout so users never wait indefinitely. */
    private static final int TOTAL_BUDGET_MS = 12000;
    private static final int WORKERS = 48;
    private static final int MAX_VERSION_BYTES = 65536;

    private static final String REASON_FOUND = "found";
    private static final String REASON_NO_WIFI = "no_wifi";
    private static final String REASON_NO_CANDIDATES = "no_candidates";
    private static final String REASON_PROBED_NONE = "probed_none";
    private static final String REASON_HTTP_ONLY = "http_only";
    private static final String REASON_TIMEOUT = "timeout";

    private Discovery() {
    }

    static final class Result {
        String host = "";
        int port = DEFAULT_PORT;
        final List<String> wifiSubnets = new ArrayList<>();
        final List<String> fallbackSubnets = new ArrayList<>();
        final List<String> notes = new ArrayList<>();
        final List<String> tcpHosts = new ArrayList<>();
        final List<String> httpErrors = new ArrayList<>();
        int candidates;
        int probed;
        int tcpOpen;
        int httpFailed;
        long elapsedMs;
        boolean timedOut;
        boolean usedFallback;
        String reason = REASON_NO_WIFI;

        boolean found() {
            return host != null && !host.isEmpty();
        }

        /* User-facing failure diagnostics distinguish no Wi-Fi from probe failure without exposing any secrets. */
        String diagnostics() {
            StringBuilder text = new StringBuilder();
            if (!wifiSubnets.isEmpty()) {
                text.append(UiText.t("Wi-Fi 网段：", "Wi-Fi サブネット：", "Wi-Fi subnets: ")).append(join(wifiSubnets)).append('\n');
            } else {
                text.append(UiText.t(
                        "Wi-Fi 网段：没有拿到（手机可能没连 Wi-Fi，或系统只暴露了 VPN/移动数据）\n",
                        "Wi-Fi サブネット：取得できませんでした（Wi-Fi 未接続、または VPN/モバイル回線のみ表示されています）\n",
                        "Wi-Fi subnets: unavailable (phone may not be on Wi-Fi, or only VPN/cellular is exposed)\n"));
            }
            if (usedFallback) {
                text.append(UiText.t("回退网卡：", "フォールバック NIC：", "Fallback interfaces: ")).append(join(fallbackSubnets)).append('\n');
                text.append(UiText.t(
                        "（已排除 tun/tap/ppp/loopback/virtual 等虚拟网卡）\n",
                        "（tun/tap/ppp/loopback/virtual などの仮想インターフェースは除外済み）\n",
                        "(Virtual interfaces such as tun/tap/ppp/loopback were excluded)\n"));
            }
            text.append(UiText.t("扫描端口：", "スキャンポート：", "Port: ")).append(port)
                    .append(UiText.t("；候选 ", "；候補 ", "; candidates: ")).append(candidates)
                    .append(UiText.t(" 个；已探测 ", " 件；探索済み ", "; probed: ")).append(probed)
                    .append(UiText.t(" 个；耗时 ", " 件；所要 ", "; elapsed: ")).append(elapsedMs).append(" ms\n");
            text.append(UiText.t("TCP 开放：", "TCP 応答：", "TCP open: ")).append(tcpOpen)
                    .append(UiText.t(" 个；HTTP 校验失败：", " 件；HTTP 検証失敗：", "; HTTP check failed: ")).append(httpFailed)
                    .append(UiText.t(" 个\n", " 件\n", "\n"));
            if (!tcpHosts.isEmpty()) {
                text.append(UiText.t("端口开着但不是出图台：", "ポートは開いていますが SD Studio ではありません：", "Port open but not SD Studio: "))
                        .append(join(tcpHosts)).append('\n');
            }
            if (!httpErrors.isEmpty()) {
                text.append(UiText.t("失败样本：", "失敗サンプル：", "Sample errors: ")).append(join(httpErrors)).append('\n');
            }

            if (REASON_FOUND.equals(reason)) {
                text.append(UiText.t("结果：找到 ", "結果：検出 ", "Result: found ")).append(host).append(':').append(port).append('\n');
            } else if (REASON_NO_WIFI.equals(reason)) {
                text.append(UiText.t(
                        "结果：没有可用的 Wi-Fi 网段 —— 这属于「无 Wi-Fi」，不是端口探测失败。\n",
                        "結果：利用可能な Wi-Fi サブネットがありません（ポート探索の失敗ではなく Wi-Fi 未検出）。\n",
                        "Result: no usable Wi-Fi subnet found (not a port probe failure).\n"));
            } else if (REASON_NO_CANDIDATES.equals(reason)) {
                text.append(UiText.t(
                        "结果：网段里没有可探测的主机地址（前缀太小或地址不合法）。\n",
                        "結果：探索可能なホストアドレスがありません。\n",
                        "Result: no scannable host addresses in subnet.\n"));
            } else if (REASON_HTTP_ONLY.equals(reason)) {
                text.append(UiText.t(
                        "结果：有机器开放端口，但 /api/version 不是出图台 —— 属于「探测失败」，不是没 Wi-Fi。\n",
                        "結果：ポート応答はありましたが /api/version が SD Studio ではありません。\n",
                        "Result: a host answered on this port, but /api/version is not SD Studio.\n"));
            } else if (REASON_TIMEOUT.equals(reason)) {
                text.append(UiText.t(
                        "结果：12 秒预算用完，已取消剩余任务 —— 属于「探测没跑完」，不是没 Wi-Fi。\n",
                        "結果：12 秒のタイムアウトに達し残りの探索を中止しました。\n",
                        "Result: 12s scan budget reached; remaining probes were cancelled.\n"));
            } else {
                text.append(UiText.t("结果：网段扫完了，", "結果：スキャン完了、ポート ", "Result: subnet scanned, port "))
                        .append(port)
                        .append(UiText.t(
                                " 端口全部无响应 —— 属于「探测失败」，不是没 Wi-Fi。\n",
                                " に応答がありませんでした。\n",
                                " had no response.\n"));
            }

            for (String note : notes) {
                text.append("· ").append(note).append('\n');
            }
            text.append('\n');
            text.append(UiText.t(
                    "可按顺序查：\n"
                            + "1) 手机和电脑连的是同一个 Wi-Fi（不是 5G/4G，也不是访客网络）\n"
                            + "2) 电脑配对页上「手机通道」正在运行（0.0.0.0:" + port + "）\n"
                            + "3) Windows 防火墙已放行 " + port + " 端口\n"
                            + "4) 手机如果开着 VPN，先关掉再搜 —— VPN 可能把局域网流量一起带走\n"
                            + "5) 还不行就在配对框里手填电脑地址",
                    "順に確認してください：\n"
                            + "1) スマホと PC が同じ Wi-Fi に接続されているか（5G/4G やゲスト Wi-Fi 不可）\n"
                            + "2) PC のペアリング画面で「スマホ接続」が実行中か（0.0.0.0:" + port + "）\n"
                            + "3) Windows ファイアウォールでポート " + port + " が許可されているか\n"
                            + "4) スマホの VPN をオフにして再検索してください\n"
                            + "5) 解決しない場合は PC のアドレスを手入力してください",
                    "Check in order:\n"
                            + "1) Phone and PC are on the same Wi-Fi (not 5G/4G or guest Wi-Fi)\n"
                            + "2) Mobile connection is running on the PC pairing page (0.0.0.0:" + port + ")\n"
                            + "3) Windows Firewall allows port " + port + "\n"
                            + "4) Disable any VPN on the phone and scan again\n"
                            + "5) Or enter the PC address manually in the pairing dialog"));
            return text.toString();
        }
    }

    private static final class Prefix {
        final String ip;
        final int bits;

        Prefix(String ip, int bits) {
            this.ip = ip;
            this.bits = bits;
        }
    }

    private static final class Probe {
        final String host;
        final boolean tcpOpen;
        final boolean verified;
        final String httpError;

        Probe(String host, boolean tcpOpen, boolean verified, String httpError) {
            this.host = host;
            this.tcpOpen = tcpOpen;
            this.verified = verified;
            this.httpError = httpError;
        }
    }

    private static final class VersionProbe {
        final boolean ok;
        final String error;

        VersionProbe(boolean ok, String error) {
            this.ok = ok;
            this.error = error;
        }
    }

    /* Auto-search blocks until found or budget is exhausted, so callers must run it on a background thread; savedHost is only used to hint in diagnostics that it looks like an old VPN address. */
    static Result scan(Context context, int port, String savedHost) {
        long started = System.currentTimeMillis();
        Result result = new Result();
        result.port = port > 0 ? port : DEFAULT_PORT;

        List<Prefix> prefixes = new ArrayList<>();
        collectWifiPrefixes(context, result, prefixes);
        if (prefixes.isEmpty()) {
            result.usedFallback = true;
            collectInterfacePrefixes(result, prefixes);
        }
        if (prefixes.isEmpty()) {
            result.reason = REASON_NO_WIFI;
            result.elapsedMs = System.currentTimeMillis() - started;
            addVpnHint(result, savedHost);
            return result;
        }

        Set<String> seenSubnets = new LinkedHashSet<>();
        List<Prefix> unique = new ArrayList<>();
        for (Prefix prefix : prefixes) {
            String key = DiscoveryPolicy.subnet(prefix.ip, prefix.bits);
            if (key.isEmpty() || seenSubnets.contains(key)) {
                continue;
            }
            seenSubnets.add(key);
            unique.add(prefix);
            if (result.usedFallback) {
                result.fallbackSubnets.add(key);
            } else {
                result.wifiSubnets.add(key);
            }
        }
        if (unique.isEmpty()) {
            result.reason = REASON_NO_WIFI;
            result.elapsedMs = System.currentTimeMillis() - started;
            addVpnHint(result, savedHost);
            return result;
        }

        int perPrefix = Math.max(64, DiscoveryPolicy.MAX_CANDIDATES / unique.size());
        Set<String> uniqueCandidates = new LinkedHashSet<>();
        for (Prefix prefix : unique) {
            for (String candidate : DiscoveryPolicy.candidates(prefix.ip, prefix.bits, perPrefix)) {
                if (uniqueCandidates.size() >= DiscoveryPolicy.MAX_CANDIDATES) {
                    break;
                }
                uniqueCandidates.add(candidate);
            }
            if (uniqueCandidates.size() >= DiscoveryPolicy.MAX_CANDIDATES) {
                break;
            }
        }
        List<String> candidates = new ArrayList<>(uniqueCandidates);
        result.candidates = candidates.size();
        if (candidates.isEmpty()) {
            result.reason = REASON_NO_CANDIDATES;
            result.elapsedMs = System.currentTimeMillis() - started;
            addVpnHint(result, savedHost);
            return result;
        }

        ExecutorService pool = Executors.newFixedThreadPool(Math.min(WORKERS, candidates.size()));
        CompletionService<Probe> done = new ExecutorCompletionService<>(pool);
        List<Future<Probe>> futures = new ArrayList<>();
        final SSLSocketFactory factory;
        try {
            factory = discoveryFactory();
        } catch (Exception error) {
            pool.shutdownNow();
            result.reason = REASON_PROBED_NONE;
            result.notes.add("发现用 TLS 初始化失败：" + shortError(error));
            result.elapsedMs = System.currentTimeMillis() - started;
            return result;
        }

        for (final String candidate : candidates) {
            futures.add(done.submit(new Callable<Probe>() {
                @Override
                public Probe call() {
                    return probe(candidate, result.port, factory);
                }
            }));
        }
        pool.shutdown();

        long deadline = started + TOTAL_BUDGET_MS;
        for (int i = 0; i < candidates.size(); i++) {
            long left = deadline - System.currentTimeMillis();
            if (left <= 0) {
                result.timedOut = true;
                break;
            }
            Future<Probe> future;
            try {
                future = done.poll(left, TimeUnit.MILLISECONDS);
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
                result.timedOut = true;
                break;
            }
            if (future == null) {
                result.timedOut = true;
                break;
            }
            Probe probe;
            try {
                probe = future.get();
            } catch (Exception ignored) {
                continue;
            }
            result.probed++;
            if (!probe.tcpOpen) {
                continue;
            }
            result.tcpOpen++;
            if (probe.verified) {
                result.host = probe.host;
                result.reason = REASON_FOUND;
                break;
            }
            result.httpFailed++;
            if (result.tcpHosts.size() < 4) {
                result.tcpHosts.add(probe.host);
            }
            if (probe.httpError != null && result.httpErrors.size() < 4) {
                result.httpErrors.add(probe.host + " → " + probe.httpError);
            }
        }

        for (Future<Probe> future : futures) {
            future.cancel(true);                 // Budget exhausted: abort first and do not open new connections.
        }
        pool.shutdownNow();
        try {
            pool.awaitTermination(600, TimeUnit.MILLISECONDS);
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
        }

        if (!result.found()) {
            if (result.timedOut) {
                result.reason = REASON_TIMEOUT;
            } else if (result.httpFailed > 0) {
                result.reason = REASON_HTTP_ONLY;
            } else {
                result.reason = REASON_PROBED_NONE;
            }
            addVpnHint(result, savedHost);
        }
        result.elapsedMs = System.currentTimeMillis() - started;
        return result;
    }

    private static void collectWifiPrefixes(Context context, Result result, List<Prefix> prefixes) {
        if (context == null) {
            result.notes.add("拿不到 Android Context，无法通过 ConnectivityManager 取 Wi-Fi 网段。");
            return;
        }
        ConnectivityManager manager;
        try {
            manager = (ConnectivityManager) context.getSystemService(Context.CONNECTIVITY_SERVICE);
        } catch (Exception error) {
            result.notes.add("ConnectivityManager 不可用：" + shortError(error));
            return;
        }
        if (manager == null) {
            result.notes.add("ConnectivityManager 不可用。");
            return;
        }
        try {
            for (Network network : manager.getAllNetworks()) {
                NetworkCapabilities caps = manager.getNetworkCapabilities(network);
                if (caps == null || !caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)) {
                    continue;
                }
                if (caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN)
                        || !caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN)) {
                    continue;                    // Do not scan the VPN address when a VPN overlays Wi-Fi.
                }
                LinkProperties link = manager.getLinkProperties(network);
                if (link == null) {
                    continue;
                }
                for (LinkAddress address : link.getLinkAddresses()) {
                    InetAddress ip = address.getAddress();
                    if (!(ip instanceof Inet4Address)) {
                        continue;
                    }
                    String text = ip.getHostAddress();
                    if (!DiscoveryPolicy.isUsableLanAddress(text)) {
                        continue;
                    }
                    int bits = address.getPrefixLength();
                    if (bits < 8 || bits > 30) {
                        bits = 24;
                    }
                    prefixes.add(new Prefix(text, bits));
                }
            }
        } catch (Exception error) {
            result.notes.add("读取 Wi-Fi 网络信息失败：" + shortError(error));
        }
    }

    private static void collectInterfacePrefixes(Result result, List<Prefix> prefixes) {
        try {
            for (NetworkInterface nic : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (nic == null || !nic.isUp() || nic.isLoopback()) {
                    continue;
                }
                String name = nic.getName();
                if (DiscoveryPolicy.isVirtualInterfaceName(name) || nic.isVirtual() || nic.isPointToPoint()) {
                    continue;
                }
                for (InterfaceAddress address : nic.getInterfaceAddresses()) {
                    if (address == null) {
                        continue;
                    }
                    InetAddress ip = address.getAddress();
                    if (!(ip instanceof Inet4Address) || ip.isLoopbackAddress()) {
                        continue;
                    }
                    String text = ip.getHostAddress();
                    if (!DiscoveryPolicy.isUsableLanAddress(text)) {
                        continue;
                    }
                    int bits = address.getNetworkPrefixLength();
                    if (bits < 8 || bits > 30) {
                        bits = 24;
                    }
                    prefixes.add(new Prefix(text, bits));
                }
            }
        } catch (Exception error) {
            result.notes.add("枚举物理网卡失败：" + shortError(error));
        }
        if (prefixes.isEmpty()) {
            result.notes.add("没有找到可用的物理网卡地址（已排除 VPN / 虚拟 / 回环 / 点对点）。");
        }
    }

    /* IPv4 addresses of VPN or virtual adapters on this machine, used to hint at old VPN candidates. */
    static List<String> virtualAddresses() {
        Set<String> found = new LinkedHashSet<>();
        try {
            for (NetworkInterface nic : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (nic == null) {
                    continue;
                }
                boolean virtual = DiscoveryPolicy.isVirtualInterfaceName(nic.getName())
                        || nic.isLoopback() || nic.isVirtual();
                for (InterfaceAddress address : nic.getInterfaceAddresses()) {
                    InetAddress ip = address == null ? null : address.getAddress();
                    if (!(ip instanceof Inet4Address)) {
                        continue;
                    }
                    String text = ip.getHostAddress();
                    if (virtual || DiscoveryPolicy.isVirtualBenchmark(text)) {
                        found.add(text);
                    }
                }
            }
        } catch (Exception ignored) {
            // Hint only; skip it if unavailable.
        }
        return new ArrayList<>(found);
    }

    /* Warn but never block when a saved address looks like a VPN candidate, since 172.16/12 can be a real LAN; only flag 198.18/15 or addresses actually seen on a virtual interface. */
    static String vpnHint(String host) {
        if (host == null || host.isEmpty()) {
            return null;
        }
        if (DiscoveryPolicy.isVirtualBenchmark(host)) {
            return "当前地址 " + host + " 属于 198.18.0.0/15 基准测试虚拟网段（Clash/Meta TUN 常用），"
                    + "它不是家中 Wi-Fi 的地址，手机通常连不上。请用「自动搜索」或手填电脑的局域网地址。";
        }
        if (virtualAddresses().contains(host)) {
            return "当前地址 " + host + " 出现在 VPN/虚拟网卡上，可能不是真实的局域网地址。"
                    + "如果它其实是路由器分配的 LAN 地址，可以继续用；否则请用「自动搜索」。";
        }
        return null;
    }

    private static void addVpnHint(Result result, String savedHost) {
        String hint = vpnHint(savedHost);
        if (hint != null) {
            result.notes.add(hint);
        }
    }

    private static Probe probe(String host, int port, SSLSocketFactory factory) {
        try (Socket socket = new Socket()) {
            socket.connect(new InetSocketAddress(host, port), TCP_TIMEOUT_MS);
        } catch (Exception closed) {
            return new Probe(host, false, false, null);
        }
        VersionProbe version = fetchVersion(host, port, factory);
        if (version.ok) {
            return new Probe(host, true, true, null);
        }
        return new Probe(host, true, false, version.error);
    }

    /* Accepts only the image-station /api/version shape: ok=true, api>0, shell_min>0, and mobile.port>0; this discovery-time TOFU probe accepts self-signed certificates before the local CA is known, still checks hostname via the default HttpsURLConnection verifier, and sends no pairing code or client certificate, so it cannot replace real pairing. */
    private static VersionProbe fetchVersion(String host, int port, SSLSocketFactory factory) {
        HttpsURLConnection conn = null;
        try {
            URL url = new URL("https://" + host + ":" + port + "/api/version");
            conn = (HttpsURLConnection) url.openConnection(Proxy.NO_PROXY);
            conn.setSSLSocketFactory(factory);
            conn.setConnectTimeout(HTTP_CONNECT_TIMEOUT_MS);
            conn.setReadTimeout(HTTP_READ_TIMEOUT_MS);
            conn.setUseCaches(false);
            conn.setInstanceFollowRedirects(false);
            conn.setRequestProperty("Accept", "application/json");
            conn.setRequestProperty("Connection", "close");
            int status = conn.getResponseCode();
            if (status != 200) {
                return new VersionProbe(false, "HTTP " + status);
            }
            String body = readLimited(conn.getInputStream(), MAX_VERSION_BYTES);
            if (body == null) {
                return new VersionProbe(false, "响应超过 " + MAX_VERSION_BYTES + " 字节");
            }
            JSONObject info = new JSONObject(body);
            JSONObject mobile = info.optJSONObject("mobile");
            int mobilePort = mobile == null ? -1 : mobile.optInt("port", -1);
            String error = DiscoveryPolicy.versionError(info.optBoolean("ok", false),
                    info.optInt("api", -1), info.optInt("shell_min", -1), mobilePort);
            if (error != null) {
                return new VersionProbe(false, error);
            }
            return new VersionProbe(true, null);
        } catch (Exception error) {
            return new VersionProbe(false, shortError(error));
        } finally {
            if (conn != null) {
                conn.disconnect();
            }
        }
    }

    private static SSLSocketFactory discoveryFactory() throws Exception {
        TrustManager[] trust = new TrustManager[]{new X509TrustManager() {
            @Override
            public void checkClientTrusted(X509Certificate[] chain, String authType) {
            }

            @Override
            public void checkServerTrusted(X509Certificate[] chain, String authType) {
                // Discovery phase only: before first contact there is no CA, so accept the self-signed certificate without persisting trust.
            }

            @Override
            public X509Certificate[] getAcceptedIssuers() {
                return new X509Certificate[0];
            }
        }};
        SSLContext context = SSLContext.getInstance("TLS");
        context.init(null, trust, new SecureRandom());
        return context.getSocketFactory();
    }

    private static String readLimited(InputStream in, int limit) throws Exception {
        try (InputStream source = in) {
            ByteArrayOutputStream buffer = new ByteArrayOutputStream();
            byte[] chunk = new byte[4096];
            int total = 0;
            int count;
            while ((count = source.read(chunk)) > 0) {
                total += count;
                if (total > limit) {
                    return null;
                }
                buffer.write(chunk, 0, count);
            }
            return buffer.toString("UTF-8");
        }
    }

    private static String shortError(Exception error) {
        String message = error.getMessage();
        String name = error.getClass().getSimpleName();
        if (message == null || message.isEmpty()) {
            return name;
        }
        if (message.length() > 90) {
            message = message.substring(0, 90) + "…";
        }
        return name + ": " + message;
    }

    private static String join(List<String> items) {
        StringBuilder text = new StringBuilder();
        for (String item : items) {
            if (text.length() > 0) {
                text.append("、");
            }
            text.append(item);
        }
        return text.toString();
    }
}
