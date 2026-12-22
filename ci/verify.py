"""Fail closed on missing package inputs, release identity drift and APK substitution."""
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
IDENTITY = json.loads((ROOT / "release-identity.json").read_text("utf8"))
VERSION = IDENTITY["public_version"]
CODE = IDENTITY["android_version_code"]
APK = f"sd-shell-{CODE}.apk"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def catalog():
    data = json.loads((ROOT / "installer/model-catalog.json").read_text("utf8"))
    require(all(data[k] == IDENTITY[k] for k in ("product", "public_version", "build_version")), "catalog version")
    models = data["models"]
    require(len(set(m["id"] for m in models)) == len(models), "duplicate model id")
    notices = (ROOT / "Licenses/THIRD-PARTY.md").read_text("utf8")
    for m in models:
        require(re.search(r"(?<![\w-])" + re.escape(m["id"]) + r"(?![\w-])", notices),
                "Missing third-party entry: " + m["id"])
        urls = m.get("urls", [])
        require(not m.get("embedded") and not m["required"] and urls and
                all(url.startswith("https://") for url in urls) and
                re.fullmatch("[0-9a-f]{64}", m["sha256"]) and m["size"] > 0, m["id"])
    return models


def entries(path):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        require(len(names) == len(set(names)), "duplicate APK entry")
        return {name: sha(z.read(name)) for name in names}


def verify_apk(aligned, signed):
    # Ignore only the JAR signature envelope. Every payload entry must match.
    actual = entries(signed)
    actual = {k: v for k, v in actual.items() if not re.fullmatch(
        r"META-INF/(MANIFEST\.MF|[A-Z0-9_-]{1,8}\.(?:RSA|DSA|EC|SF))", k)}
    require("classes.dex" in actual and "AndroidManifest.xml" in actual, "missing Android code")
    require(entries(aligned) == actual, "signed APK differs from the CI build")
    for name, digest in actual.items():
        if name.startswith("assets/studio/"):
            file = ROOT / "client/web" / name.split("/")[-1]
            require(sha(file.read_bytes()) == digest, name)


def verify_zip(folder, apk):
    versioned = f"SD-Studio-{VERSION}"
    archive = folder / (versioned + ".zip")
    setup = versioned + "-Setup.exe"
    android = f"SD-Studio-Android-{VERSION}.apk"
    guides = {"README.txt", "README.zh-CN.txt", "README.ja-JP.txt"}
    legal = {"Licenses/" + n for n in ("LZMA-SDK.txt", "tagdb-MIT.txt", "ASSETS.md", "assets.sha256", "THIRD-PARTY.md")}
    with zipfile.ZipFile(archive) as z:
        require(sorted(z.namelist()) == sorted(guides | legal | {setup, android}), "ZIP layout")
        require(z.read(android) == apk.read_bytes(), "APK mismatch")
        for name in guides | legal:
            require(z.read(name) == (ROOT / name).read_bytes(), name)
        data = z.read(setup)
        require(data == (folder / setup).read_bytes(), "Setup mismatch")
    magic, offset, length = struct.unpack("<8sqi60x", data[-80:])
    require(magic == b"SDSTUD01" and offset + length == len(data)-80, "Setup footer")
    package = json.loads(data[offset:-80])
    require(all(package[k] == v for k, v in IDENTITY.items()), "Setup identity")
    core = data[package["core_offset"]:offset]
    require(sha(core) == package["core_sha256"] and len(core) == package["core_length"], "core")
    decoder = (folder / "tools/bin/x64/7zr.exe").read_bytes()
    for part in (data[:package["core_offset"]], core):
        require(part.count(decoder) == 1, "Unexpected SDK binary count")
        for legacy in ("7z.exe", "7z.dll"):
            for enc in ("ascii", "utf-16le"):
                require(legacy.encode(enc) not in part, "Legacy 7-Zip resource")
    print(archive.name, sha(archive.read_bytes()))


if __name__ == "__main__":
    for line in (ROOT / "Licenses/assets.sha256").read_text("utf8").splitlines():
        expected, name = line.split("  ", 1)
        asset = (ROOT / name).read_bytes()
        if name.endswith((".json", ".xml", ".txt")):
            asset = asset.replace(b"\r\n", b"\n")
        require(sha(asset) == expected, "Review asset provenance for " + name)
    models = catalog()
    if len(sys.argv) == 3:
        verify_apk(Path(sys.argv[1]), Path(sys.argv[2]))
    elif len(sys.argv) == 2:
        verify_zip(Path(sys.argv[1]), ROOT / "client/dist/android" / APK)
    else:
        print(f"{len(models)} optional downloads checked")
