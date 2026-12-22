"""Handle phone pairing with mutual TLS where a one-time pairing code exchanges for a client certificate used on every later connection; the server requests certificates with CERT_OPTIONAL and rejects unregistered or revoked ones except on /api/pair/claim and /api/version, private keys are generated on the phone and never leave it, and x509mini signs certificates using only the standard library without openssl.exe or Git."""

from __future__ import annotations

import json
import re
import secrets
import socket
import ssl
import subprocess
import threading
import time
from datetime import datetime

import x509mini as x509
from paths import (API_VERSION, APP_DIST_DIR, PAIR_CA_CRT, PAIR_CA_KEY, PAIR_CODE_PATH,
                   PAIR_DEVICES_PATH, PAIR_DIR, PAIR_SERVER_CRT, PAIR_SERVER_KEY,
                   PAIR_SERVER_SANS_PATH, SHELL_MIN_VERSION, ensure_dirs)

PAIR_CODE_TTL = 300          # Pairing code validity in seconds.
PAIR_CODE_TRIES = 5          # Allow only a few wrong attempts per code, then invalidate it.
CERT_DAYS = 825              # Client and server certificate validity period.
CA_DAYS = 3650               # CA validity period.

CA_NAME = "SD Studio Local CA"    # Changing the name equals changing the CA set, so every phone must pair again.
SERVER_CN = "SD Studio"

_CREATE_NO_WINDOW = 0x08000000
_LOCK = threading.RLock()

_ca_fp_cached: dict = {}     # {"key": mtime, "fp": ...}
_ca_cache: dict = {}         # Certificate cache key combining certificate mtime, private key mtime, DER bytes, and key bytes.


class PairingError(Exception):
    """Error with a Chinese explanation that can be displayed directly to users."""


def _read_json(path, default):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return data


def _write_json(path, data) -> None:
    ensure_dirs()
    PAIR_DIR.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _write_text(path, text: str) -> None:
    """Write to a .tmp file before replacing so an interruption never leaves a half-written certificate."""
    ensure_dirs()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _read_pem(path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PairingError(f"读不到 {path.name}：{exc}") from exc


# Addresses and fingerprints.

def local_ipv4() -> list[str]:
    """Returns all local non-loopback IPv4 addresses in discovery order from merged getaddrinfo, UDP-connect, and ipconfig sources because none is authoritative alone and phones may connect over Wi-Fi, hotspot, or USB networks for certificate SANs."""
    found: list[str] = []

    def add(value: str) -> None:
        value = (value or "").strip()
        if not re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", value):
            return
        if value.startswith(("127.", "169.254.", "255.", "0.")):
            return
        if value not in found:
            found.append(value)

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            add(info[4][0])
    except OSError:
        pass

    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("8.8.8.8", 80))
        add(probe.getsockname()[0])
    except OSError:
        pass
    finally:
        probe.close()

    try:
        text = subprocess.run(["ipconfig"], capture_output=True, timeout=15,
                              creationflags=_CREATE_NO_WINDOW).stdout.decode("utf-8", "replace")
        # Read only the line containing IPv4; the default gateway in that block is also an IP, and scanning the whole block would treat the gateway as the local address and make phones connect to it.
        for line in text.splitlines():
            if "ipv4" not in line.lower():
                continue
            match = re.search(r"\d{1,3}(?:\.\d{1,3}){3}", line)
            if match:
                add(match.group(0))
    except (OSError, subprocess.SubprocessError):
        pass
    return found


def is_virtual_benchmark(ip: str) -> bool:
    """Treat 198.18.0.0/15, the RFC 2544 benchmark range often used by Clash or Meta TUN on this machine, as non-primary local addresses in the pairing UI because phones cannot reach it over Wi-Fi, classifying for display only without changing local_ipv4 or certificate SANs."""
    match = re.fullmatch(r"(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})", (ip or "").strip())
    if not match:
        return False
    first, second = int(match.group(1)), int(match.group(2))
    return first == 198 and 18 <= second <= 19


def classify_ipv4(addresses: list[str]) -> dict:
    """Split local IPv4 addresses into physical LAN, benchmark virtual, and other, treating all of 172.16/12 as LAN while distinguishing the 198.18/15 benchmark range."""
    groups = {"lan": [], "benchmark": [], "other": []}
    for value in addresses or []:
        ip = (value or "").strip()
        if not ip:
            continue
        if is_virtual_benchmark(ip):
            groups["benchmark"].append(ip)
        elif re.fullmatch(r"10\.\d{1,3}\.\d{1,3}\.\d{1,3}", ip) \
                or re.fullmatch(r"192\.168\.\d{1,3}\.\d{1,3}", ip) \
                or re.fullmatch(r"172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}", ip):
            groups["lan"].append(ip)
        else:
            groups["other"].append(ip)
    return groups


def recommended_ipv4(groups: dict) -> str:
    """Prefer physical LAN addresses for pairing pages and links, never allowing 198.18/15 addresses into connectable targets."""
    return (groups.get("lan") or groups.get("other") or [""])[0]


def _cert_fingerprint(path) -> str:
    """Returns the certificate SHA-256 fingerprint as lowercase hexadecimal, which is the device identity."""
    try:
        return x509.cert_fingerprint(x509.der_from_pem(_read_pem(path)))
    except x509.X509Error as exc:
        raise PairingError(f"{path.name} 读不出来：{exc}") from exc


def ca_fingerprint() -> str:
    if not PAIR_CA_CRT.exists():
        return ""
    mtime = PAIR_CA_CRT.stat().st_mtime
    if _ca_fp_cached.get("key") != mtime:
        try:
            _ca_fp_cached.update({"key": mtime, "fp": _cert_fingerprint(PAIR_CA_CRT)})
        except PairingError:
            return ""
    return _ca_fp_cached.get("fp", "")


def fingerprint_display(fp: str, group: int = 4) -> str:
    """Format the fingerprint for display as groups like AB12 CD34 with 32 bits enough for verification."""
    head = (fp or "")[:32].upper()
    return " ".join(head[i:i + group] for i in range(0, len(head), group))


# CA and server certificates.

def _ca_material() -> tuple:
    """Read the local CA certificate and private key with mtime caching, needed only during pairing."""
    with _LOCK:
        try:
            stamp = (PAIR_CA_CRT.stat().st_mtime, PAIR_CA_KEY.stat().st_mtime)
        except OSError as exc:
            raise PairingError(f"读不到本机 CA：{exc}") from exc
        if _ca_cache.get("stamp") != stamp:
            try:
                der = x509.der_from_pem(_read_pem(PAIR_CA_CRT))
                key = x509.private_key_from_pem(_read_pem(PAIR_CA_KEY))
            except x509.X509Error as exc:
                raise PairingError(f"本机 CA 读不出来：{exc}") from exc
            _ca_cache.update({"stamp": stamp, "der": der, "key": key})
        return _ca_cache["der"], _ca_cache["key"]


def ensure_ca() -> None:
    """Generate a local CA with RSA 2048 for ten years if absent, and keep reusing it once created."""
    with _LOCK:
        PAIR_DIR.mkdir(parents=True, exist_ok=True)
        if PAIR_CA_CRT.exists() and PAIR_CA_KEY.exists():
            return
        try:
            cert_der, key = x509.make_self_signed(CA_NAME, days=CA_DAYS, is_ca=True)
        except x509.X509Error as exc:
            raise PairingError(f"生成 CA 失败：{exc}") from exc
        _write_text(PAIR_CA_KEY, x509.rsa_private_pem(key))
        _write_text(PAIR_CA_CRT, x509.pem(cert_der))
        _ca_cache.clear()
        _ca_fp_cached.clear()


def _server_sans() -> list[str]:
    names = ["DNS:localhost", "DNS:sd-studio.local"]
    try:
        host = socket.gethostname()
        if host:
            names.append("DNS:" + host)
    except OSError:
        pass
    names.append("IP:127.0.0.1")
    for ip in local_ipv4():
        names.append("IP:" + ip)
    return names


def ensure_server_cert(force: bool = False) -> None:
    """Returns the server certificate whose SAN includes all local LAN IPs, reissuing automatically when addresses change while preserving existing phone pairings because phones trust the CA fingerprint and CA issuance rather than a specific server certificate."""
    # Network interface enumeration may wait on ipconfig and must not block authorization checks for every phone request.
    sans = _server_sans()
    with _LOCK:
        ensure_ca()
        if not force and PAIR_SERVER_CRT.exists() and PAIR_SERVER_KEY.exists():
            if _read_json(PAIR_SERVER_SANS_PATH, None) == sans:
                return
        ca_der, ca_key = _ca_material()
        try:
            key = x509.generate_rsa()
            der = x509.issue_cert(SERVER_CN, x509.rsa_public_spki_der(key), ca_der, ca_key,
                                  days=CERT_DAYS, sans=tuple(sans), eku="server")
        except x509.X509Error as exc:
            raise PairingError(f"签服务器证书失败：{exc}") from exc
        _write_text(PAIR_SERVER_KEY, x509.rsa_private_pem(key))
        _write_text(PAIR_SERVER_CRT, x509.pem(der))
        _write_json(PAIR_SERVER_SANS_PATH, sans)


def server_context() -> ssl.SSLContext:
    """Build the phone channel TLS context with CERT_OPTIONAL so clients without certificates can still complete the handshake and reach pairing while HTTP blocks them except for /api/pair/claim."""
    ensure_server_cert()
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(certfile=str(PAIR_SERVER_CRT), keyfile=str(PAIR_SERVER_KEY))
    ctx.load_verify_locations(cafile=str(PAIR_CA_CRT))
    ctx.verify_mode = ssl.CERT_OPTIONAL
    return ctx


# Device list.

def load_devices() -> dict:
    data = _read_json(PAIR_DEVICES_PATH, {})
    if not isinstance(data, dict):
        data = {}
    if not isinstance(data.get("devices"), list):
        data["devices"] = []
    if not isinstance(data.get("revoked"), list):
        data["revoked"] = []
    return data


def devices() -> list[dict]:
    items = load_devices()["devices"]
    return sorted(items, key=lambda item: str(item.get("created") or ""), reverse=True)


def device_count() -> int:
    return len(load_devices()["devices"])


def is_allowed(fingerprint: str) -> dict | None:
    """Check whether this certificate is registered and not revoked, returning the device record or None."""
    if not fingerprint:
        return None
    data = load_devices()
    if fingerprint in data["revoked"]:
        return None
    for item in data["devices"]:
        if item.get("fp") == fingerprint:
            return item
    return None


def touch_device(fingerprint: str, ip: str = "") -> None:
    """Record when a device was last seen without failing the request, writing to disk only when the IP changes or more than 5 minutes have passed to avoid needless disk I/O."""
    if not fingerprint:
        return
    with _LOCK:
        data = load_devices()
        for item in data["devices"]:
            if item.get("fp") == fingerprint:
                last = str(item.get("last_seen") or "")
                fresh = False
                if last and item.get("last_ip") == ip:
                    try:
                        fresh = (datetime.now() - datetime.fromisoformat(last)).total_seconds() < 300
                    except ValueError:
                        fresh = False
                if fresh:
                    return
                item["last_seen"] = datetime.now().isoformat(timespec="seconds")
                item["last_ip"] = ip
                try:
                    _write_json(PAIR_DEVICES_PATH, data)
                except OSError:
                    pass
                return


def revoke(fingerprint: str) -> dict:
    with _LOCK:
        data = load_devices()
        hit = [item for item in data["devices"] if item.get("fp") == fingerprint]
        if not hit:
            raise PairingError("名单里没有这台设备。")
        data["devices"] = [item for item in data["devices"] if item.get("fp") != fingerprint]
        if fingerprint not in data["revoked"]:
            data["revoked"].append(fingerprint)
        _write_json(PAIR_DEVICES_PATH, data)
        return {"revoked": fingerprint, "name": hit[0].get("name") or "手机", "devices": devices()}


# Pairing code.

def code_state() -> dict:
    data = _read_json(PAIR_CODE_PATH, {})
    if not isinstance(data, dict):
        data = {}
    left = float(data.get("expires") or 0) - time.time()
    data["seconds_left"] = max(0, int(left))
    data["active"] = bool(data.get("code")) and left > 0 and not data.get("used")
    return data


def new_code(force: bool = False) -> dict:
    """Generates a six-digit one-time pairing code and reuses the unexpired one when force is False."""
    with _LOCK:
        current = code_state()
        if current["active"] and not force:
            return current
        data = {
            "code": f"{secrets.randbelow(1_000_000):06d}",
            "expires": time.time() + PAIR_CODE_TTL,
            "created": datetime.now().isoformat(timespec="seconds"),
            "used": False,
            "tries": 0,
        }
        _write_json(PAIR_CODE_PATH, data)
        return code_state()


def _finish_code(used: bool) -> None:
    data = _read_json(PAIR_CODE_PATH, {})
    if isinstance(data, dict):
        data["used"] = used
        try:
            _write_json(PAIR_CODE_PATH, data)
        except OSError:
            pass


def _bump_tries() -> int:
    data = _read_json(PAIR_CODE_PATH, {})
    if not isinstance(data, dict):
        return 0
    data["tries"] = int(data.get("tries") or 0) + 1
    left = max(0, PAIR_CODE_TRIES - data["tries"])
    if left <= 0:
        data["used"] = True
    _write_json(PAIR_CODE_PATH, data)
    return left


# Pairing.

def claim(code: str, csr: str = "", pubkey: str = "", name: str = "", ip: str = "") -> dict:
    """Exchange a pairing code for a certificate on the phone, accepting either a CSR generated in the app or a bare public key when the private key is non-exportable in Android Keystore."""
    with _LOCK:
        state = code_state()
        if not state.get("active"):
            raise PairingError("配对码不对或者已经过期了 —— 回电脑上重新生成一个。")
        if str(code or "").strip() != state["code"]:
            left = _bump_tries()
            if left <= 0:
                raise PairingError("配对码试错次数用完了，回电脑上重新生成一个。")
            raise PairingError(f"配对码不对，还能试 {left} 次。")
        if not (csr or "").strip() and not (pubkey or "").strip():
            raise PairingError("请求里既没有 CSR 也没有公钥，配对不了。")

        cert_pem, fingerprint = _sign(csr=csr, pubkey=pubkey)
        data = load_devices()
        if fingerprint in data["revoked"]:
            raise PairingError("这张证书被撤销过，重新在手机上生成一对新密钥再配对。")

        display = _clean_name(name) or "手机"
        now = datetime.now().isoformat(timespec="seconds")
        data["devices"] = [item for item in data["devices"] if item.get("fp") != fingerprint]
        data["devices"].append({"name": display, "fp": fingerprint, "created": now,
                                "last_seen": now, "last_ip": ip})
        _write_json(PAIR_DEVICES_PATH, data)
        _finish_code(used=True)

        return {
            "device": display,
            "fingerprint": fingerprint,
            "fingerprint_display": fingerprint_display(fingerprint),
            "client_crt": cert_pem,
            "ca_crt": PAIR_CA_CRT.read_text(encoding="utf-8"),
            "expires_days": CERT_DAYS,
        }


def _clean_name(name: str) -> str:
    text = re.sub(r"\s+", " ", str(name or "")).strip()
    return text[:24]


def _sign(csr: str = "", pubkey: str = "") -> tuple[str, str]:
    """Sign a CSR or bare public key into a client certificate and return the certificate PEM and SHA-256 fingerprint, verifying CSR signatures while bare public keys rely on the one-time pairing code and LAN-only exposure."""
    with _LOCK:
        ensure_ca()
        ca_der, ca_key = _ca_material()
        try:
            subject = None
            if (csr or "").strip():
                parsed = x509.parse_csr(csr)
                spki = parsed["spki_der"]
                subject = parsed["subject_der"]    # Keep the theme from the CSR, as openssl also does.
            else:
                spki = x509.spki_from_public_pem(pubkey)
            der = x509.issue_cert("mobile", spki, ca_der, ca_key, days=CERT_DAYS,
                                  eku="client", subject_der=subject)
        except x509.X509Error as exc:
            raise PairingError(f"证书签不出来：{exc}") from exc
        return x509.pem(der), x509.cert_fingerprint(der)


# Status.

def status() -> dict:
    """Return the status snapshot for the pairing page and /api/version without throwing, reporting whatever is missing."""
    info: dict = {"api": API_VERSION, "shell_min": SHELL_MIN_VERSION,
                  "signer": "内置 RSA / X.509（纯标准库，不需要 openssl.exe）",
                  "error": "", "ca_ready": False, "ca_fp": "", "ca_fp_display": "",
                  "code": {}, "device_count": 0,
                  "addresses": [], "app_dir": str(APP_DIST_DIR)}
    info["addresses"] = local_ipv4()
    groups = classify_ipv4(info["addresses"])
    info["addresses_lan"] = groups["lan"]
    info["addresses_benchmark"] = groups["benchmark"]
    info["addresses_other"] = groups["other"]
    info["recommended"] = recommended_ipv4(groups)
    info["ca_ready"] = PAIR_CA_CRT.exists() and PAIR_CA_KEY.exists()
    if info["ca_ready"]:
        fp = ca_fingerprint()
        if not fp:
            info["error"] = "本机 CA 读不出来。删掉 data\\pair 里的 ca.crt / ca.key 会重新生成一套（手机上要重新配对）。"
        info["ca_fp"] = fp
        info["ca_fp_display"] = fingerprint_display(fp)
    info["code"] = code_state()
    info["device_count"] = device_count()
    return info
