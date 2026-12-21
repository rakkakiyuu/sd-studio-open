"""手机配对与双向证书（mTLS）。

手机第一次连上时，用一次性配对码换一张客户端证书；之后每次连接都出示它。
服务端用 CERT_OPTIONAL 请求证书，除了 /api/pair/claim 与 /api/version，
其它请求都必须带一张已登记、且没被撤销的证书 —— 只认证书，不认密码。

命名和信任模型照抄 SSH 的 authorized_keys：认的是「哪把钥匙」，不是「哪个密码」。
私钥在手机上生成，PC 只签 CSR（或只签一个送过来的公钥），所以私钥永远不离开手机；
配对响应即使被人截获也没用 —— 里面只有公开的证书，没有私钥。

证书由 x509mini 用标准库生成（见那个模块开头的说明）：不再需要 openssl.exe，
也不再需要机器上装过 Git —— 只要这台电脑能跑 SD，它自带的 Python 就能签证书。
"""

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

PAIR_CODE_TTL = 300          # 配对码有效期（秒）
PAIR_CODE_TRIES = 5          # 同一个码最多试错几次，超了就作废
CERT_DAYS = 825              # 客户端 / 服务器证书有效期
CA_DAYS = 3650               # CA 有效期

CA_NAME = "SD Studio Local CA"    # 换名字等于换一套 CA，手机上全部要重新配对
SERVER_CN = "SD Studio"

_CREATE_NO_WINDOW = 0x08000000
_LOCK = threading.RLock()

_ca_fp_cached: dict = {}     # {"key": mtime, "fp": ...}
_ca_cache: dict = {}         # {"stamp": (证书 mtime, 私钥 mtime), "der": ..., "key": ...}


class PairingError(Exception):
    """带中文说明的错误，可以直接显示给用户。"""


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
    """先写 .tmp 再替换：中途出事也不会留下半张证书。"""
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


# ---------------------------------------------------------------- 地址与指纹

def local_ipv4() -> list[str]:
    """本机所有非回环 IPv4，按发现顺序。

    三个来源合并，谁都不权威：getaddrinfo 只看主机名；UDP connect 只给默认路由那一个
    （这台机器开着 Clash TUN，那个地址可能是假的）；ipconfig 覆盖最全但要解析文本。
    手机可能从 Wi-Fi、热点、USB 网段进来，所以都收着放进证书 SAN 里。
    """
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
        # 只看带 "IPv4" 的这一行：同一段里紧跟着的「默认网关」也是 IP，
        # 整段扫下来会把网关当成自己的地址，手机上就会有人照着它去连。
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
    """198.18.0.0/15：RFC 2544 基准测试保留段。

    这台机器的 Clash / Meta TUN 会用 198.18.0.1 之类的地址。它可能被 ipconfig
    报成 IPv4，但手机从 Wi-Fi 根本连不到它，所以配对页不能把它当「本机地址」首推。
    注意：这里只做显示分类，不改 local_ipv4() 与证书 SAN —— 已配对的服务器证书
    依赖原来的 SAN 集合，贸然删地址会触发重签。
    """
    match = re.fullmatch(r"(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})", (ip or "").strip())
    if not match:
        return False
    first, second = int(match.group(1)), int(match.group(2))
    return first == 198 and 18 <= second <= 19


def classify_ipv4(addresses: list[str]) -> dict:
    """把本机 IPv4 分成「物理 LAN / 基准测试虚拟 / 其它」。

    172.16/12 一律算 LAN —— 172.19.x 也可能是真实家用网段，不能因为像 VPN
    就整段排除；真正要区分的是 198.18/15 这种基准测试保留段。
    """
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
    """配对页/配对链接优先用物理 LAN，绝不让 198.18/15 混进可连接目标。"""
    return (groups.get("lan") or groups.get("other") or [""])[0]


def _cert_fingerprint(path) -> str:
    """证书的 SHA-256 指纹（十六进制小写）。指纹就是设备的身份。"""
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
    """给页面看的指纹：AB12 CD34 …（前 32 位就够核对了）。"""
    head = (fp or "")[:32].upper()
    return " ".join(head[i:i + group] for i in range(0, len(head), group))


# ---------------------------------------------------------------- CA 与服务器证书

def _ca_material() -> tuple:
    """读出本机 CA 的证书与私钥（按 mtime 缓存）。只有配对时才真的需要它们。"""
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
    """没有就生成一套本机 CA（RSA 2048，十年）。有了就一直用它。"""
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
    """服务器证书；手机连的是 IP，所以 SAN 里必须带上本机所有内网地址。

    换了 Wi-Fi / 开热点后地址就变了，这里比对上次用的 SAN：变了自动重签，
    否则手机端会因为「证书里的地址对不上」在握手前就失败，而且报错很难懂。
    重签不会影响已经配对的手机：手机认的是 CA 指纹，以及这张证书是不是 CA 签的
    （MainActivity 的 issuedBy + hostMatches），并不绑定某一张服务器证书。
    """
    # 枚举网卡可能等待 ipconfig，不能阻塞每次手机请求的授权检查。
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
    """手机通道用的 TLS 上下文。

    CERT_OPTIONAL：没带证书的客户端也能完成握手（不然它连配对接口都进不去），
    但 HTTP 层会拦住它 —— 只有 /api/pair/claim 放行。
    """
    ensure_server_cert()
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(certfile=str(PAIR_SERVER_CRT), keyfile=str(PAIR_SERVER_KEY))
    ctx.load_verify_locations(cafile=str(PAIR_CA_CRT))
    ctx.verify_mode = ssl.CERT_OPTIONAL
    return ctx


# ---------------------------------------------------------------- 设备名单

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
    """这张证书是不是已登记、且没被撤销？返回设备记录或 None。"""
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
    """记一笔「这台设备什么时候来的」。失败不影响请求。

    手机每张图、每次轮询都会走到这里，所以只在「换了 IP」或者「距上次超过 5 分钟」
    时才落盘，不然纯属拿磁盘 I/O 换一个没人在看的字段。
    """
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


# ---------------------------------------------------------------- 配对码

def code_state() -> dict:
    data = _read_json(PAIR_CODE_PATH, {})
    if not isinstance(data, dict):
        data = {}
    left = float(data.get("expires") or 0) - time.time()
    data["seconds_left"] = max(0, int(left))
    data["active"] = bool(data.get("code")) and left > 0 and not data.get("used")
    return data


def new_code(force: bool = False) -> dict:
    """生成一个 6 位一次性配对码。force=False 时若已有未过期的码就沿用。"""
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


# ---------------------------------------------------------------- 配对

def claim(code: str, csr: str = "", pubkey: str = "", name: str = "", ip: str = "") -> dict:
    """手机拿配对码换证书。

    CSR 和裸公钥都收：CSR 是常规做法（密钥在手机 App 里生成）；裸公钥对应
    「密钥直接在 Android Keystore 里生成、导不出」的情况，那种只能送公钥过来。
    """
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
    """把 CSR 或裸公钥签成客户端证书。返回 (证书 PEM, SHA-256 指纹)。

    CSR 那条路会顺带校验 CSR 自己的签名 —— 能证明对方确实握着那把私钥。
    裸公钥那条路做不到（密钥在手机的 Android Keystore 里导不出来，只能送公钥），
    这条路的信任来自一次性配对码 + 只在局域网开口，和之前的做法一致。
    """
    with _LOCK:
        ensure_ca()
        ca_der, ca_key = _ca_material()
        try:
            subject = None
            if (csr or "").strip():
                parsed = x509.parse_csr(csr)
                spki = parsed["spki_der"]
                subject = parsed["subject_der"]    # 沿用 CSR 里的主题（openssl 也是这么做的）
            else:
                spki = x509.spki_from_public_pem(pubkey)
            der = x509.issue_cert("mobile", spki, ca_der, ca_key, days=CERT_DAYS,
                                  eku="client", subject_der=subject)
        except x509.X509Error as exc:
            raise PairingError(f"证书签不出来：{exc}") from exc
        return x509.pem(der), x509.cert_fingerprint(der)


# ---------------------------------------------------------------- 状态

def status() -> dict:
    """配对页和 /api/version 用的状态快照。不抛异常，缺什么就报什么。"""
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
