package com.sdstudio.mobile;

import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;

/**
 * 自动搜索电脑时的纯策略代码（不依赖 Android，能单独跑测试）。
 *
 * 这里刻意只做「哪些地址值得试」的判断：
 * - VPN / 虚拟网卡不算局域网；
 * - 198.18.0.0/15 是基准测试保留段（Clash/Meta TUN 常用），不能当成 Wi-Fi 网段；
 * - 172.16.0.0/12 是正常私有地址，不能因为「看起来像 VPN」就整段排除。
 */
final class DiscoveryPolicy {

    private DiscoveryPolicy() {
    }

    /** 一次搜索最多试多少个地址，避免 /8 之类的配置把预算撑爆。 */
    static final int MAX_CANDIDATES = 1024;

    /**
     * 网卡名像不像 VPN / 虚拟网卡。
     *
     * Android 上没有统一的「这是 VPN 网卡」标志（除了 ConnectivityManager 的
     * TRANSPORT_VPN），退回枚举网卡时只能看名字。宁可多排除几个，也不能把
     * tun0 的地址当成手机所在网段去扫。
     */
    static boolean isVirtualInterfaceName(String name) {
        if (name == null) {
            return true;
        }
        String text = name.toLowerCase();
        if (text.equals("lo") || text.startsWith("lo:")) {
            return true;
        }
        String[] prefixes = {
                "tun", "tap", "ppp", "utun", "ipsec", "wg", "tailscale", "zerotier",
                "zt", "vpn", "clash", "meta", "cfw-", "mihomo", "singbox", "sing-box",
                "veth", "vmnet", "vboxnet", "docker", "virbr", "br-", "dummy", "gre",
                "sit", "rmnet", "ccmni", "pdp", "ip6tnl", "erspan"
        };
        for (String prefix : prefixes) {
            if (text.startsWith(prefix)) {
                return true;
            }
        }
        return false;
    }

    /** 198.18.0.0/15：RFC 2544 基准测试保留段，不是真实局域网。 */
    static boolean isVirtualBenchmark(String ip) {
        long value = toLong(ip);
        if (value < 0) {
            return false;
        }
        return ((value >>> 24) == 198L) && (((value >>> 16) & 0xFE) == 18L);
    }

    /**
     * /api/version 必须像出图台。返回 null 表示通过，否则返回缺哪一项。
     *
     * 单独抽出来是为了能跑定向测试：TCP 端口开着不算找到，必须过这一关。
     */
    static String versionError(boolean ok, int api, int shellMin, int mobilePort) {
        if (!ok) {
            return UiText.t("JSON 里 ok!=true", "JSON の ok が true ではありません", "JSON ok!=true");
        }
        if (api <= 0) {
            return UiText.t("JSON 里缺 api", "JSON に api がありません", "JSON missing api");
        }
        if (shellMin <= 0) {
            return UiText.t("JSON 里缺 shell_min", "JSON に shell_min がありません", "JSON missing shell_min");
        }
        if (mobilePort <= 0) {
            return UiText.t("JSON 里缺 mobile.port", "JSON に mobile.port がありません", "JSON missing mobile.port");
        }
        return null;
    }

    /** 是不是可以扫的私有 IPv4（10/8、172.16/12、192.168/16）。 */
    static boolean isUsableLanAddress(String ip) {
        long value = toLong(ip);
        if (value < 0 || isVirtualBenchmark(ip)) {
            return false;
        }
        long a = (value >>> 24) & 0xFF;
        long b = (value >>> 16) & 0xFF;
        if (a == 10) {
            return true;
        }
        if (a == 192 && b == 168) {
            return true;
        }
        return a == 172 && b >= 16 && b <= 31;
    }

    /** 把地址与前缀长度归成网段文本：192.168.3.176/24 → 192.168.3.0/24。 */
    static String subnet(String ip, int prefixLength) {
        long value = toLong(ip);
        if (value < 0) {
            return "";
        }
        int bits = prefixLength;
        if (bits < 8 || bits > 30) {
            // 0/1/31/32 在 Wi-Fi 上不常见，也扫不出有意义的主机；按 /24 处理并保留原因。
            bits = 24;
        }
        long mask = bits == 0 ? 0 : (0xFFFFFFFFL << (32 - bits)) & 0xFFFFFFFFL;
        long network = value & mask;
        return fromLong(network) + "/" + bits;
    }

    /**
     * 生成要探测的候选地址，按「离本机越近越先试」排序。
     *
     * 前缀长度真的用上了：/24 就扫 254 个；/16 不会真扫 6.5 万个，而是截取
     * 本机附近最多 max 个（仍然落在真实前缀里），并在诊断里显示完整网段。
     */
    static List<String> candidates(String ip, int prefixLength, int max) {
        List<String> out = new ArrayList<>();
        long value = toLong(ip);
        if (value < 0 || max <= 0) {
            return out;
        }
        int bits = prefixLength;
        if (bits < 8 || bits > 30) {
            bits = 24;
        }
        long mask = (0xFFFFFFFFL << (32 - bits)) & 0xFFFFFFFFL;
        long network = value & mask;
        long broadcast = network | (~mask & 0xFFFFFFFFL);
        long first = network + 1;
        long last = broadcast - 1;
        if (first > last) {
            return out;
        }
        long total = last - first + 1;
        long from = first;
        long to = last;
        if (total > max) {
            long half = max / 2;
            from = Math.max(first, value - half);
            to = Math.min(last, from + max - 1);
            from = Math.max(first, to - max + 1);
        }
        for (long candidate = from; candidate <= to; candidate++) {
            if (candidate == value) {
                continue;
            }
            out.add(fromLong(candidate));
        }
        Collections.sort(out, new Comparator<String>() {
            @Override
            public int compare(String left, String right) {
                long a = toLong(left);
                long b = toLong(right);
                long da = Math.abs(a - value);
                long db = Math.abs(b - value);
                if (da != db) {
                    return da < db ? -1 : 1;
                }
                return a < b ? -1 : (a == b ? 0 : 1);
            }
        });
        return out;
    }

    static long toLong(String ip) {
        if (ip == null) {
            return -1;
        }
        String[] parts = ip.trim().split("\\.");
        if (parts.length != 4) {
            return -1;
        }
        long value = 0;
        for (String part : parts) {
            if (part.isEmpty() || part.length() > 3) {
                return -1;
            }
            for (int i = 0; i < part.length(); i++) {
                char ch = part.charAt(i);
                if (ch < '0' || ch > '9') {
                    return -1;
                }
            }
            int number = Integer.parseInt(part);
            if (number < 0 || number > 255) {
                return -1;
            }
            value = (value << 8) | number;
        }
        return value;
    }

    static String fromLong(long value) {
        return ((value >>> 24) & 0xFF) + "." + ((value >>> 16) & 0xFF) + "."
                + ((value >>> 8) & 0xFF) + "." + (value & 0xFF);
    }
}
