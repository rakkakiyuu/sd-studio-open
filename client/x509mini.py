"""纯标准库的 RSA / X.509 生成器（手机配对专用）。

为什么有这个东西：配对流程要生成一套本机 CA、一张服务器证书，以及每台手机的
客户端证书。原来的做法是调 Git for Windows 自带的 openssl.exe，但「任何装了 SD
的电脑」上不保证有 Git；而 SD 环境自己的 Python 里也没有 cryptography —— 实测
A1111 venv（3.10）、ComfyUI 便携版 python_embeded（3.12）、kohya venv 三个环境
都是 False。想做成「有 SD 就能装」，就不能再挑机器上装了什么，于是这里用标准库
把那几件小事自己做掉。

只做这套协议要用的部分：

  * 生成 RSA 密钥（2048 位），PKCS#8 / PKCS#1 的读与写
  * 自签 CA、用 CA 签发服务器 / 客户端证书（sha256WithRSAEncryption）
  * PEM / DER 互转、解析证书、算 SHA-256 指纹、解析并校验 CSR

不做：证书链校验、CRL / OCSP、TLS 本身（TLS 交给标准库的 ssl）。

安全取舍（都写在明面上，不藏着）：

  * 随机数一律走 secrets（操作系统 CSPRNG），代码里不出现 random。
  * 素数判定 = 小素数试除 + 随机底 Miller-Rabin；并保证 p≠q、|p−q| 足够大、
    e 与 φ(n) 互素 —— 即避开 RSA 密钥生成里那几种经典的坑。
  * 私钥明文落盘（与之前 openssl -nodes 的行为一致），靠文件权限保护。
  * 纯 Python 的模幂不是常数时间运算，理论上本机可以靠侧信道观测。这是一台
    局域网自用工具，接受这个取舍；不要拿它去对外网提供服务。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import socket
from datetime import datetime, timedelta, timezone

__all__ = [
    "X509Error", "RsaKey",
    "generate_rsa", "rsa_private_pem", "private_key_from_pem", "rsa_public_spki_der",
    "make_self_signed", "issue_cert", "parse_cert", "cert_fingerprint",
    "pem", "der_from_pem", "spki_from_public_pem", "rsa_public_from_spki",
    "subject_alt_names",
    "parse_csr", "csr_from_key",
]

# ---------------------------------------------------------------- OID 常量

OID_RSA_ENCRYPTION = "1.2.840.113549.1.1.1"
OID_SHA256_WITH_RSA = "1.2.840.113549.1.1.11"
OID_SHA256 = "2.16.840.1.101.3.4.2.1"
OID_CN = "2.5.4.3"
OID_BASIC_CONSTRAINTS = "2.5.29.19"
OID_KEY_USAGE = "2.5.29.15"
OID_EXT_KEY_USAGE = "2.5.29.37"
OID_SUBJECT_ALT_NAME = "2.5.29.17"
OID_SUBJECT_KEY_ID = "2.5.29.14"
OID_AUTHORITY_KEY_ID = "2.5.29.35"

EKU_SERVER_AUTH = "1.3.6.1.5.5.7.3.1"
EKU_CLIENT_AUTH = "1.3.6.1.5.5.7.3.2"

# 密钥用途位（X.509 KeyUsage 的位序号，0 是最高位）
KU_DIGITAL_SIGNATURE = 0
KU_KEY_ENCIPHERMENT = 2
KU_KEY_CERT_SIGN = 5
KU_CRL_SIGN = 6


class X509Error(Exception):
    """带中文说明的错误，可以直接显示给用户。"""


class RsaKey:
    """一把 RSA 私钥（含 CRT 参数，签名时用中国剩余定理加速）。"""

    __slots__ = ("n", "e", "d", "p", "q", "dp", "dq", "qinv")

    def __init__(self, n: int, e: int, d: int, p: int, q: int,
                 dp: int, dq: int, qinv: int) -> None:
        self.n = n
        self.e = e
        self.d = d
        self.p = p
        self.q = q
        self.dp = dp
        self.dq = dq
        self.qinv = qinv

    @property
    def size_bytes(self) -> int:
        return (self.n.bit_length() + 7) // 8


# ---------------------------------------------------------------- DER 编码

def _length(count: int) -> bytes:
    if count < 0x80:
        return bytes([count])
    body = count.to_bytes((count.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(body)]) + body


def _tlv(tag: int, content: bytes) -> bytes:
    return bytes([tag]) + _length(len(content)) + content


def _seq(*items: bytes) -> bytes:
    return _tlv(0x30, b"".join(items))


def _set(*items: bytes) -> bytes:
    return _tlv(0x31, b"".join(items))


def _int(value: int) -> bytes:
    if value < 0:
        raise X509Error("DER 的 INTEGER 只接受非负数")
    if value == 0:
        return _tlv(0x02, b"\x00")
    body = value.to_bytes((value.bit_length() + 7) // 8, "big")
    if body[0] & 0x80:                       # 最高位是符号位，补一个 0 保持正数
        body = b"\x00" + body
    return _tlv(0x02, body)


def _octet_string(data: bytes) -> bytes:
    return _tlv(0x04, data)


def _null() -> bytes:
    return b"\x05\x00"


def _bit_string(data: bytes, unused: int = 0) -> bytes:
    return _tlv(0x03, bytes([unused]) + data)


def _oid(dotted: str) -> bytes:
    parts = [int(part) for part in dotted.split(".")]
    if len(parts) < 2:
        raise X509Error(f"不是合法的 OID：{dotted}")
    body = bytearray([40 * parts[0] + parts[1]])
    for value in parts[2:]:
        chunk = [value & 0x7F]
        value >>= 7
        while value:
            chunk.append(0x80 | (value & 0x7F))
            value >>= 7
        body.extend(reversed(chunk))
    return _tlv(0x06, bytes(body))


def _time(when: datetime) -> bytes:
    """1950–2049 用 UTCTime，其余用 GeneralizedTime（RFC 5280 的规定）。"""
    if 1950 <= when.year < 2050:
        return _tlv(0x17, when.strftime("%y%m%d%H%M%SZ").encode("ascii"))
    return _tlv(0x18, when.strftime("%Y%m%d%H%M%SZ").encode("ascii"))


def _name_cn(cn: str) -> bytes:
    """一个只有 CN 的 Name（RDNSequence），与 openssl 的写法一致。"""
    return _seq(_set(_seq(_oid(OID_CN), _tlv(0x0C, cn.encode("utf-8")))))


# ---------------------------------------------------------------- DER 解析

def _tlv_at(data: bytes, pos: int) -> tuple:
    """读一个 TLV，返回 (tag, 内容起点, 整个 TLV 的终点)。"""
    if pos + 2 > len(data):
        raise X509Error("DER 数据被截断")
    tag = data[pos]
    first = data[pos + 1]
    cursor = pos + 2
    if first & 0x80:
        count = first & 0x7F
        if count == 0 or count > 4:
            raise X509Error("DER 长度字段不合法")
        if cursor + count > len(data):
            raise X509Error("DER 数据被截断")
        want = int.from_bytes(data[cursor:cursor + count], "big")
        cursor += count
    else:
        want = first
    end = cursor + want
    if end > len(data):
        raise X509Error("DER 长度越界")
    return tag, cursor, end


def _children(data: bytes) -> list:
    """把一个 constructed 值的内容拆成 [(tag, 整个 TLV, 内容)]。"""
    items = []
    pos = 0
    while pos < len(data):
        tag, body, end = _tlv_at(data, pos)
        items.append((tag, data[pos:end], data[body:end]))
        pos = end
    return items


def _only_child(data: bytes) -> tuple:
    items = _children(data)
    if len(items) != 1:
        raise X509Error("DER 结构不对（期望只有一个子项）")
    return items[0]


def _int_value(content: bytes) -> int:
    return int.from_bytes(content, "big", signed=True)


def der_from_pem(text: str) -> bytes:
    """把 PEM 拆成 DER。不校验标签 —— 证书、公钥、CSR 都用它。"""
    body = []
    inside = False
    for line in str(text or "").splitlines():
        line = line.strip()
        if line.startswith("-----BEGIN "):
            inside = True
            continue
        if line.startswith("-----END "):
            inside = False
            continue
        if inside and line:
            body.append(line)
    if not body:
        raise X509Error("PEM 里没有读到内容（缺少 BEGIN/END 行？）")
    try:
        return base64.b64decode("".join(body), validate=True)
    except (ValueError, base64.binascii.Error) as exc:
        raise X509Error("PEM 的 base64 内容坏了") from exc


def pem(der: bytes, label: str = "CERTIFICATE") -> str:
    body = base64.b64encode(der).decode("ascii")
    lines = [f"-----BEGIN {label}-----"]
    lines += [body[i:i + 64] for i in range(0, len(body), 64)]
    lines.append(f"-----END {label}-----")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- RSA 密钥

def _small_primes(limit: int = 3000) -> tuple:
    flags = bytearray([1]) * limit
    flags[0:2] = b"\x00\x00"
    for i in range(2, int(limit ** 0.5) + 1):
        if flags[i]:
            flags[i * i::i] = bytearray(len(flags[i * i::i]))
    return tuple(i for i in range(limit) if flags[i])


_SMALL_PRIMES = _small_primes()


def _is_probable_prime(n: int, rounds: int = 8) -> bool:
    if n < 2:
        return False
    for prime in _SMALL_PRIMES[:80]:
        if n % prime == 0:
            return n == prime
    d = n - 1
    shift = 0
    while d % 2 == 0:
        d //= 2
        shift += 1
    for _ in range(rounds):
        base = secrets.randbelow(n - 3) + 2
        x = pow(base, d, n)
        if x == 1 or x == n - 1:
            continue
        for _ in range(shift - 1):
            x = x * x % n
            if x == n - 1:
                break
        else:
            return False
    return True


def _random_prime(bits: int, e: int) -> int:
    while True:
        candidate = secrets.randbits(bits) | (1 << (bits - 1)) | 1
        if any(candidate % prime == 0 for prime in _SMALL_PRIMES):
            continue
        if (candidate - 1) % e == 0:        # 保证 gcd(p−1, e) = 1（e 是素数）
            continue
        if not _is_probable_prime(candidate, 2):      # 先用两轮筛掉绝大多数合数
            continue
        if not _is_probable_prime(candidate, 16):     # 过了再认真确认
            continue
        return candidate


def generate_rsa(bits: int = 2048) -> RsaKey:
    """生成一把 RSA 私钥。2048 位在这台机器上约 1 秒。"""
    if bits < 2048:
        raise X509Error("RSA 密钥不短于 2048 位")
    e = 65537
    half = bits // 2
    while True:
        p = _random_prime(half, e)
        q = _random_prime(bits - half, e)
        if p == q:
            continue
        if abs(p - q) < (1 << (half - 100)):    # 两个素数离太近会被 Fermat 分解
            continue
        n = p * q
        if n.bit_length() != bits:
            continue
        d = pow(e, -1, (p - 1) * (q - 1))
        return RsaKey(n, e, d, p, q, d % (p - 1), d % (q - 1), pow(q, -1, p))


def _pkcs1_private_der(key: RsaKey) -> bytes:
    return _seq(_int(0), _int(key.n), _int(key.e), _int(key.d), _int(key.p),
                _int(key.q), _int(key.dp), _int(key.dq), _int(key.qinv))


def rsa_private_pem(key: RsaKey) -> str:
    """写成 PKCS#8（BEGIN PRIVATE KEY）—— ssl 与各家工具都认这种。"""
    inner = _octet_string(_pkcs1_private_der(key))
    pkcs8 = _seq(_int(0), _seq(_oid(OID_RSA_ENCRYPTION), _null()), inner)
    return pem(pkcs8, "PRIVATE KEY")


def _parse_pkcs1_private(content: bytes) -> RsaKey:
    values = [_int_value(item[2]) for item in _children(content)]
    if len(values) < 9:
        raise X509Error("RSA 私钥结构不完整")
    _, n, e, d, p, q, dp, dq, qinv = values[:9]
    return RsaKey(n, e, d, p, q, dp, dq, qinv)


def private_key_from_pem(text: str) -> RsaKey:
    """读 PKCS#8 / PKCS#1 两种写法的 RSA 私钥（PKCS#8 支持带属性或带公钥的版本）。"""
    der = der_from_pem(text)
    outer = _children(der)
    if not outer:
        raise X509Error("私钥是空的")
    inner = _children(outer[0][2])
    if len(inner) >= 3 and inner[1][0] == 0x30:
        # PKCS#8：version, algorithm, privateKey(OCTET STRING), 可能还有 [0]/[1]
        for tag, _raw, content in inner:
            if tag == 0x04:
                return _parse_pkcs1_private(_only_child(content)[2])
        raise X509Error("PKCS#8 里找不到私钥数据")
    return _parse_pkcs1_private(outer[0][2])


def rsa_public_spki_der(key: RsaKey) -> bytes:
    """RSAPublicKey 外面套上 SubjectPublicKeyInfo。"""
    rsa_public = _seq(_int(key.n), _int(key.e))
    return _seq(_seq(_oid(OID_RSA_ENCRYPTION), _null()), _bit_string(rsa_public))


def rsa_public_from_spki(spki: bytes) -> tuple:
    """从 SPKI 里取出 (模数, 指数)，顺便确认它确实是 RSA。"""
    items = _children(_only_child(spki)[2])
    if len(items) < 2:
        raise X509Error("公钥结构不对")
    algorithm = _children(items[0][2])
    if not algorithm or _oid_text(algorithm[0][2]) != OID_RSA_ENCRYPTION:
        raise X509Error("只接受 RSA 公钥")
    bits = items[1][2]
    if not bits or bits[0] != 0:
        raise X509Error("公钥 BIT STRING 的格式不对")
    # BIT STRING 的内容是 RSAPublicKey 的 DER，再往里一层才是 modulus / exponent
    values = _children(_only_child(bits[1:])[2])
    if len(values) < 2:
        raise X509Error("RSAPublicKey 结构不对")
    return _int_value(values[0][2]), _int_value(values[1][2])


def _oid_text(content: bytes) -> str:
    if not content:
        raise X509Error("OID 是空的")
    first = content[0]
    parts = [first // 40, first % 40]
    value = 0
    for byte in content[1:]:
        value = (value << 7) | (byte & 0x7F)
        if not byte & 0x80:
            parts.append(value)
            value = 0
    return ".".join(str(part) for part in parts)


def spki_from_public_pem(text: str) -> bytes:
    """手机送来的是 SubjectPublicKeyInfo（BEGIN PUBLIC KEY）。原样返回 DER。"""
    der = der_from_pem(text)
    modulus, exponent = rsa_public_from_spki(der)      # 顺带做格式校验
    if modulus.bit_length() < 1024:
        raise X509Error(f"公钥太短（{modulus.bit_length()} 位），至少要 1024 位")
    if exponent < 3 or exponent % 2 == 0:
        raise X509Error("公钥的指数不合法")
    return der


def _spki_key_id(spki: bytes) -> bytes:
    """RFC 5280 的 SKI 做法之一：对 BIT STRING 的内容取 SHA-1。"""
    items = _children(_only_child(spki)[2])
    bits = items[-1][2]
    if not bits or bits[0] != 0:
        raise X509Error("公钥 BIT STRING 的格式不对")
    return hashlib.sha1(bits[1:]).digest()


# ---------------------------------------------------------------- 签名

def _pkcs1_digest_info(digest: bytes) -> bytes:
    return _seq(_seq(_oid(OID_SHA256), _null()), _octet_string(digest))


def _rsa_private_op(key: RsaKey, value: int) -> int:
    """中国剩余定理版的私钥运算（比直接算 m^d mod n 快三倍左右）。"""
    m1 = pow(value % key.p, key.dp, key.p)
    m2 = pow(value % key.q, key.dq, key.q)
    h = (key.qinv * (m1 - m2)) % key.p
    return m2 + h * key.q


def _sign(key: RsaKey, data: bytes) -> bytes:
    size = key.size_bytes
    block = _pkcs1_block(hashlib.sha256(data).digest(), size)
    return _rsa_private_op(key, int.from_bytes(block, "big")).to_bytes(size, "big")


def _pkcs1_block(digest: bytes, size: int) -> bytes:
    info = _pkcs1_digest_info(digest)
    if size < len(info) + 11:
        raise X509Error("密钥长度不够做 PKCS#1 签名")
    return b"\x00\x01" + b"\xff" * (size - len(info) - 3) + b"\x00" + info


def _verify(spki: bytes, data: bytes, signature: bytes) -> bool:
    modulus, exponent = rsa_public_from_spki(spki)
    size = (modulus.bit_length() + 7) // 8
    if len(signature) != size:
        return False
    value = pow(int.from_bytes(signature, "big"), exponent, modulus)
    block = _pkcs1_block(hashlib.sha256(data).digest(), size)
    return hmac.compare_digest(value.to_bytes(size, "big"), block)


# ---------------------------------------------------------------- 证书

def _key_usage_der(bits: list) -> bytes:
    highest = max(bits)
    width = highest // 8 + 1
    data = bytearray(width)
    for bit in bits:
        data[width - 1 - bit // 8] |= 0x80 >> (bit % 8)
    unused = width * 8 - highest - 1
    return _bit_string(bytes(data), unused)


def _extension(oid: str, value: bytes, critical: bool) -> bytes:
    items = [_oid(oid)]
    if critical:
        items.append(b"\x01\x01\xff")
    items.append(_octet_string(value))
    return _seq(*items)


def _general_name(spec: str) -> bytes:
    kind, _, value = str(spec).partition(":")
    value = value.strip()
    if kind.upper() == "DNS":
        try:
            raw = value.encode("ascii")
        except UnicodeEncodeError:                 # 中文主机名走 IDNA，别让证书签不出来
            raw = value.encode("idna")
        return _tlv(0x82, raw)
    if kind.upper() == "IP":
        try:
            return _tlv(0x87, socket.inet_aton(value))
        except OSError as exc:
            raise X509Error(f"不是合法的 IPv4 地址：{value}") from exc
    raise X509Error(f"不认识的地址类型：{spec}")


def _build_cert(subject: bytes, spki: bytes, issuer: bytes, issuer_key: RsaKey,
                issuer_key_id: bytes, days: int, serial: int,
                sans: tuple = (), eku: str = "",
                is_ca: bool = False) -> bytes:
    now = datetime.now(timezone.utc).replace(microsecond=0)
    extensions = [
        # CA 必须标 critical；叶子证书写 CA:FALSE（Java 对这条比较在意）
        _extension(OID_BASIC_CONSTRAINTS,
                   _seq(b"\x01\x01\xff") if is_ca else _seq(), True),
    ]
    if is_ca:
        usages = [KU_KEY_CERT_SIGN, KU_CRL_SIGN, KU_DIGITAL_SIGNATURE]
    elif eku == "server":
        usages = [KU_DIGITAL_SIGNATURE, KU_KEY_ENCIPHERMENT]
    else:
        usages = [KU_DIGITAL_SIGNATURE]
    extensions.append(_extension(OID_KEY_USAGE, _key_usage_der(usages), True))
    if eku:
        extensions.append(_extension(
            OID_EXT_KEY_USAGE,
            _seq(_oid(EKU_SERVER_AUTH if eku == "server" else EKU_CLIENT_AUTH)), False))
    if sans:
        extensions.append(_extension(
            OID_SUBJECT_ALT_NAME, _seq(*[_general_name(item) for item in sans]), False))
    extensions.append(_extension(OID_SUBJECT_KEY_ID, _octet_string(_spki_key_id(spki)), False))
    if issuer_key_id:
        extensions.append(_extension(
            OID_AUTHORITY_KEY_ID, _seq(_tlv(0x80, issuer_key_id)), False))

    tbs = _seq(
        _tlv(0xA0, _int(2)),                       # version: v3
        _int(serial),
        _seq(_oid(OID_SHA256_WITH_RSA), _null()),  # signature
        issuer,
        _seq(_time(now - timedelta(minutes=5)), _time(now + timedelta(days=days))),
        subject,
        spki,
        _tlv(0xA3, _seq(*extensions)),
    )
    return _seq(tbs, _seq(_oid(OID_SHA256_WITH_RSA), _null()), _bit_string(_sign(issuer_key, tbs)))


def make_self_signed(cn: str, days: int = 3650, is_ca: bool = True) -> tuple:
    """生成一把新密钥 + 一张自签证书。返回 (证书 DER, 私钥)。"""
    key = generate_rsa()
    spki = rsa_public_spki_der(key)
    name = _name_cn(cn)
    cert = _build_cert(subject=name, spki=spki, issuer=name, issuer_key=key,
                       issuer_key_id=_spki_key_id(spki), days=days,
                       serial=secrets.randbits(63) | 1, is_ca=is_ca)
    return cert, key


def parse_cert(der: bytes) -> dict:
    """取出后续要用的字段：签发者 / 主体 / 公钥 / SKI / 序列号。"""
    top = _children(_only_child(der)[2])
    if len(top) < 3:
        raise X509Error("证书结构不对")
    tbs_items = _children(top[0][2])
    base = 1 if tbs_items and tbs_items[0][0] == 0xA0 else 0
    if len(tbs_items) < base + 6:
        raise X509Error("证书结构不完整")
    serial = _int_value(tbs_items[base][2])
    issuer = tbs_items[base + 2][1]
    subject = tbs_items[base + 4][1]
    spki = tbs_items[base + 5][1]
    key_id = None
    extensions = {}
    if len(tbs_items) > base + 6 and tbs_items[base + 6][0] == 0xA3:
        wrapped = _only_child(tbs_items[base + 6][2])
        for _tag, _raw, content in _children(wrapped[2]):
            items = _children(content)
            if len(items) < 2:
                continue
            oid = _oid_text(items[0][2])
            rest = items[1:]
            critical = bool(rest and rest[0][0] == 0x01)
            if critical:
                rest = rest[1:]
            if not rest:
                continue
            value = rest[0][2]
            extensions[oid] = (critical, value)
    if OID_SUBJECT_KEY_ID in extensions:
        inner = _children(extensions[OID_SUBJECT_KEY_ID][1])
        if inner:
            key_id = inner[0][2]
    return {"der": der, "tbs": top[0][1], "serial": serial, "issuer_der": issuer,
            "subject_der": subject, "spki_der": spki, "key_id": key_id,
            "extensions": extensions}


def issue_cert(cn: str, spki: bytes, ca_cert_der: bytes, ca_key: RsaKey,
               days: int = 825, sans: tuple = (), eku: str = "",
               subject_der: bytes = None) -> bytes:
    """用 CA 签一张叶子证书。subject_der 不为空时原样使用（CSR 里带的主题）。"""
    ca = parse_cert(ca_cert_der)
    return _build_cert(subject=subject_der or _name_cn(cn), spki=spki,
                       issuer=ca["subject_der"], issuer_key=ca_key,
                       issuer_key_id=ca["key_id"], days=days,
                       serial=secrets.randbits(63) | 1, sans=sans, eku=eku)


def cert_fingerprint(der: bytes) -> str:
    """证书的 SHA-256 指纹（十六进制小写）—— 设备身份就是这个。"""
    return hashlib.sha256(der).hexdigest()


def subject_alt_names(der: bytes) -> list:
    """把证书里的 SAN 读成人看得懂的列表：["DNS:localhost", "IP:127.0.0.1"]。

    注意 IP 在 DER 里是 4 字节二进制，不是字符串 —— 手机端的 hostMatches()
    也是按这个规则比对的。
    """
    extension = parse_cert(der)["extensions"].get(OID_SUBJECT_ALT_NAME)
    if not extension:
        return []
    names = []
    for tag, _raw, content in _children(_only_child(extension[1])[2]):
        if tag == 0x82:
            names.append("DNS:" + content.decode("ascii", "replace"))
        elif tag == 0x87 and len(content) == 4:
            names.append("IP:" + socket.inet_ntoa(content))
        else:
            names.append(f"tag{tag}:{content.hex()}")
    return names


# ---------------------------------------------------------------- CSR

def csr_from_key(cn: str, key: RsaKey) -> str:
    """生成一张 CSR（自检工具用；手机那边是自己生成密钥、直接送公钥）。"""
    body = _seq(_int(0), _name_cn(cn), rsa_public_spki_der(key), _tlv(0xA0, b""))
    csr = _seq(body, _seq(_oid(OID_SHA256_WITH_RSA), _null()), _bit_string(_sign(key, body)))
    return pem(csr, "CERTIFICATE REQUEST")


def parse_csr(text_or_der) -> dict:
    """解析 CSR：取出主题与公钥，并校验它自己的签名。"""
    der = text_or_der if isinstance(text_or_der, bytes) else der_from_pem(text_or_der)
    top = _children(_only_child(der)[2])
    if len(top) < 3:
        raise X509Error("CSR 结构不对")
    algorithm = _children(top[1][2])
    if not algorithm or _oid_text(algorithm[0][2]) != OID_SHA256_WITH_RSA:
        raise X509Error("CSR 用的不是 sha256WithRSAEncryption，签不了")
    info = _children(top[0][2])
    if len(info) < 3:
        raise X509Error("CSR 结构不完整")
    subject = info[1][1]
    spki = info[2][1]
    bits = top[2][2]
    if not bits or bits[0] != 0:
        raise X509Error("CSR 的签名字段格式不对")
    if not _verify(spki, top[0][1], bits[1:]):
        raise X509Error("CSR 的签名校验没过（公钥和私钥对不上？）")
    modulus, _exponent = rsa_public_from_spki(spki)
    if modulus.bit_length() < 1024:
        raise X509Error(f"CSR 里的公钥太短（{modulus.bit_length()} 位）")
    return {"subject_der": subject, "spki_der": spki}
