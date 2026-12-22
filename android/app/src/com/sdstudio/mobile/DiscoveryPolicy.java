package com.sdstudio.mobile;

import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;

/* Pure auto-discovery policy excludes VPN or virtual interfaces and 198.18.0.0/15 benchmark space while keeping 172.16.0.0/12 private addresses. */
final class DiscoveryPolicy {

    private DiscoveryPolicy() {
    }

    /* Maximum addresses tried per search to keep /8 style configurations from exhausting the budget. */
    static final int MAX_CANDIDATES = 1024;

    /* Detects VPN or virtual network interface names; Android has no unified flag besides TRANSPORT_VPN, so fallback enumeration relies on names and over-excludes to avoid scanning tun0 as the phone subnet. */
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

    /* 198.18.0.0/15 is the RFC 2544 benchmark reserve range, not a real LAN. */
    static boolean isVirtualBenchmark(String ip) {
        long value = toLong(ip);
        if (value < 0) {
            return false;
        }
        return ((value >>> 24) == 198L) && (((value >>> 16) & 0xFE) == 18L);
    }

    /* Validates that /api/version looks like the image station; returns null when it passes and otherwise reports the missing field, isolated for targeted tests because an open TCP port does not count as found. */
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

    /* Check whether an address is scannable private IPv4 (10/8, 172.16/12, 192.168/16). */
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

    /* Normalize address and prefix length to network text such as 192.168.3.176/24 to 192.168.3.0/24. */
    static String subnet(String ip, int prefixLength) {
        long value = toLong(ip);
        if (value < 0) {
            return "";
        }
        int bits = prefixLength;
        if (bits < 8 || bits > 30) {
            // Prefix lengths 0, 1, 31, and 32 are uncommon on Wi-Fi and find no meaningful hosts, so treat them as /24 and keep the reason.
            bits = 24;
        }
        long mask = bits == 0 ? 0 : (0xFFFFFFFFL << (32 - bits)) & 0xFFFFFFFFL;
        long network = value & mask;
        return fromLong(network) + "/" + bits;
    }

    /* Generates candidate probe addresses nearest first; really uses the prefix length, scanning 254 hosts for /24 but capping large prefixes near the local host while diagnostics show the full subnet. */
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
