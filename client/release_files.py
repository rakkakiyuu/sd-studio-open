"""发布包里该有 / 不该有哪些文件 —— 打包和自更新共用这一份规则。

两边必须一致：打包时算进去的文件，更新时才认得出该覆盖哪些；
不一致的话会越更新越脏（旧文件留着、新文件漏掉）。

顺便也是备份的规则：升级前按同一份清单把当前版本整包备份。
"""

from __future__ import annotations

import json
from pathlib import Path

# 这些目录里的东西绝不进发布包：
#   data        —— 图库、配对证书、设置，属于用户数据
#   android-sdk —— 2 GB 的构建工具
#   __pycache__ / .git / release —— 中间产物
EXCLUDE_DIRS = {"data", "android-sdk", "__pycache__", ".git", "release",
                "_tmp", ".mx-work", ".task-work", ".pytest_cache"}
# 签名密钥 / 证书不进包：android\debug.keystore 只是本机给壳 APK 打调试签名用的，
# 客户端运行不需要它（android\tools\build.ps1 发现缺失时会自己重新生成）。
# data\ 下的配对私钥（*.key）本来就因为整个 data\ 被排除而不在包里。
EXCLUDE_SUFFIX = (".pyc", ".pyo", ".keystore", ".jks", ".p12", ".pfx", ".pem", ".key")
EXCLUDE_NAMES = {"cookies.txt", "cookie.txt", "cookies.json", "cookie.json"}
EXCLUDE_MARK = (".bak-", ".bak.")          # 仓库里那堆 *.bak-20260927-xxx


def keep(rel: Path) -> bool:
    parts = rel.parts
    if not parts:
        return False
    if parts[0] in EXCLUDE_DIRS:
        return False
    # 自动测试会在项目根创建这些 UID 临时目录；它们不是运行时文件。
    if parts[0].startswith(("sd-update-test-", "sd-cover-test-")):
        return False
    if any(part in EXCLUDE_DIRS for part in parts[:-1]):
        return False
    name = rel.name
    if name.lower().endswith(EXCLUDE_SUFFIX) or any(mark in name for mark in EXCLUDE_MARK):
        return False
    if name.lower() in EXCLUDE_NAMES:          # cookie 文件不进包
        return False
    # android\build\ 是编译产物；要发的 APK 在 dist\android\ 里
    if len(parts) > 1 and parts[0] == "android" and parts[1] == "build":
        return False
    # 历史词库修正稿不参与运行，不能把旧 JSON 和维护中间产物当成发布内容。
    if len(parts) > 1 and parts[0] == "docs" and parts[1] == "词库维护":
        return False
    return True


# Android、桌面安装器和更新包共用同一份显式清单。
MANIFEST = "runtime-files.json"
RUNTIME_FILES = (MANIFEST, *json.loads(Path(__file__).with_name(MANIFEST).read_text("utf-8")))
if len(set(RUNTIME_FILES)) != len(RUNTIME_FILES) or any(
    Path(name).anchor or ".." in Path(name).parts or not keep(Path(name)) for name in RUNTIME_FILES
):
    raise ValueError("Invalid client runtime manifest")


def included_files(root, *, strict=False) -> list[Path]:
    """打包时缺文件即失败。旧版升级备份只选择实际存在的文件。"""
    root = Path(root).resolve()
    paths = [Path(name) for name in RUNTIME_FILES]
    latest = Path("dist/android/latest.json")
    try:
        data = json.loads((root / latest).read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or not {"version", "file"} <= data.keys():
            raise ValueError("Missing Android release metadata")
        code = data["version"]
        name = f"sd-shell-{code}.apk"
        if type(code) is not int or code <= 0 or data["file"] != name:
            raise ValueError("Invalid Android release metadata")
        paths.extend([latest, latest.with_name(name)])
    except (OSError, KeyError, TypeError, ValueError):
        if strict:
            raise
    out = []
    for rel in sorted(paths):
        src = root / rel
        if src.is_file() and keep(rel) and src.resolve() == src:
            out.append(rel)
        elif strict:
            raise ValueError(f"Missing or unsafe release file: {rel}")
    return out
