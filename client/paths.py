"""路径与常量。

分发版：SD 后端（A1111 / Forge / ComfyUI）的位置**不再写死**。
顺序是 data\\settings.json 里的 webui_dir / webui_python → data\\detected.json 缓存
→ detect.py 现场扫盘（见那个模块开头的说明）。所以同一份代码在这台机器和别人的
机器上都能跑，不用改文件。

想手动指定后端：改 data\\settings.json 里的 webui_dir（或设环境变量 SD_WEBUI_DIR），
然后重启客户端 —— 路径是启动时算一次的。
"""

from __future__ import annotations

from pathlib import Path
import os
# 保留旧插件通过 paths 导入常量的接口。
from negative_prompts import (  # noqa: F401 - public compatibility exports
    MODEL_DEFAULTS, NEGATIVE_ANIMA, NEGATIVE_GENERIC, NEGATIVE_MOSS, NEGATIVE_PONY,
    NEGATIVE_SD15, NEGATIVE_SDXL_ANIME, NOOBAI_NEGATIVE, TEXT_ARTIFACTS,
    LEGACY_AUTO_NEGATIVES, STOCK_NEGATIVE_UPGRADES, default_negative_for_model,
    generation_conditioning,
)

import detect
from client_version import (  # noqa: F401 - public compatibility exports
                            API_VERSION, CLIENT_VERSION, PRODUCT_ID, PUBLIC_VERSION,
                            RELEASE_CHANNEL, SHELL_MIN_VERSION)

CLIENT_DIR = Path(__file__).resolve().parent
SD_DIR = CLIENT_DIR.parent
WORK_DIR = SD_DIR.parent

# --- 客户端自身 ---
CLIENT_PORT = int(os.environ.get("SD_STUDIO_CLIENT_PORT", "7870"))
DATA_DIR = Path(os.environ["SD_STUDIO_DATA_DIR"]) if os.environ.get("SD_STUDIO_DATA_DIR") else CLIENT_DIR / "data"
IMAGES_DIR = DATA_DIR / "images"      # 本客户端产出的原图
THUMBS_DIR = DATA_DIR / "thumbs"      # 缩略图缓存
COVERS_DIR = DATA_DIR / "covers"      # 手工给 LoRA 指定的封面（一张一个文件）
ONLINE_COVERS_DIR = DATA_DIR / "cache" / "online-covers"  # Civitai 在线封面磁盘缓存
UPLOADS_DIR = DATA_DIR / "uploads"    # 手机/浏览器传上来的参考图（ControlNet 用）
POSES_DIR = DATA_DIR / "poses"        # 姿势编辑器存下来的骨架（一个姿势一个 JSON）
LORA_TRIGGERS_PATH = DATA_DIR / "lora_triggers.json"   # 手工改过的触发词（按 LoRA 组名）
LORA_FAVORITES_PATH = DATA_DIR / "lora_favorites.json" # LoRA 收藏（按 LoRA 组名）
MODEL_FAMILIES_PATH = DATA_DIR / "model_families.json" # 自导入底模的手工类型（按文件身份）
MODEL_GENERATION_PRESETS_PATH = DATA_DIR / "model_generation_presets.json"  # 每个底模手动保存的出图参数
EXPORT_DIR = DATA_DIR / "exports"     # 批量导出的 zip
CUSTOM_LIBRARY_PATH = DATA_DIR / "custom_library.json"   # 自定义提示词
LOGS_DIR = DATA_DIR / "logs"
COMFY_WORKSPACE_DIR = DATA_DIR / "comfy-workspace"
DB_PATH = DATA_DIR / "gallery.db"
SETTINGS_PATH = DATA_DIR / "settings.json"
DOWNLOADS_STATE_PATH = DATA_DIR / "downloads.json"
WEB_DIR = CLIENT_DIR / "web"

# --- SD 后端：探测（settings → 缓存 → 扫盘）---
#
# 探测结果缓存在 data\detected.json：下次启动只做几次 stat 就够。
# 缓存命中时也会用 inspect() 复核一遍，WebUI 被删/被移动会立刻失效重扫。
DETECT_CACHE_PATH = DATA_DIR / "detected.json"
BACKEND = detect.resolve(SETTINGS_PATH, DETECT_CACHE_PATH)
BACKEND_KIND = BACKEND.get("kind") or ""
BACKEND_API = BACKEND.get("api") or ""
BACKEND_SOURCE = BACKEND.get("source") or ""
BACKEND_NOTE = BACKEND.get("note") or ""

# 测试可以显式用 SD_STUDIO_COMFY_MIGRATION 覆盖；正式选择 ComfyUI 后端时，
# 后续适配层必须自动切到 ComfyUI 协议。这里只补默认值，不覆盖调用方显式设置。
if BACKEND_API == detect.API_COMFY and "SD_STUDIO_COMFY_MIGRATION" not in os.environ:
    os.environ["SD_STUDIO_COMFY_MIGRATION"] = "1"

A1111_DIR = Path(BACKEND["root"]) if BACKEND.get("root") else (SD_DIR / "backend")
A1111_PY = (Path(BACKEND["python"]) if BACKEND.get("python")
            else A1111_DIR / "venv" / "Scripts" / "python.exe")
A1111_MODELS = (Path(BACKEND["models_dir"]) if BACKEND.get("models_dir")
                else A1111_DIR / "models")
A1111_CKPT_DIR = (Path(BACKEND["ckpt_dir"]) if BACKEND.get("ckpt_dir")
                  else A1111_MODELS / "Stable-diffusion")
A1111_LORA_DIR = (Path(BACKEND["lora_dir"]) if BACKEND.get("lora_dir")
                  else A1111_MODELS / "Lora")
A1111_ESRGAN_DIR = (Path(BACKEND["esrgan_dir"]) if BACKEND.get("esrgan_dir")
                    else A1111_MODELS / "ESRGAN")
A1111_OUTPUTS = A1111_DIR / "outputs"

WEBUI_HOST = "127.0.0.1"
WEBUI_PORT = int(BACKEND.get("port") or 7860)
WEBUI_URL = f"http://{WEBUI_HOST}:{WEBUI_PORT}"
API_BASE = f"{WEBUI_URL}/sdapi/v1"

# A1111 的启动参数，可以用 settings.json 里的 webui_args 覆盖。
# 这一份是**本机**的参数：8 GB 显存靠 --medvram-sdxl 才不爆；--skip-prepare-environment
# 跳过依赖检查与仓库拉取（实测占冷启动 55.8 秒里的 31.5 秒，而且断网就失败）。
# 装到别的机器上大概率要改：显存够就去掉 --medvram-sdxl，没装 xformers 就去掉 --xformers。
DEFAULT_WEBUI_ARGS = ["-u", "launch.py", "--api", "--api-server-stop", "--medvram-sdxl",
                      "--xformers", "--skip-prepare-environment"]
WEBUI_ARGS = list(BACKEND.get("webui_args") or DEFAULT_WEBUI_ARGS)

# --- 手机通道（配对 + 双向证书）---
# 桌面浏览器继续用 7870（只绑 127.0.0.1，行为不变）；手机走 7871（绑 0.0.0.0，
# 但每个请求都必须带一张本机 CA 签发的客户端证书，只有配对那一条路放行）。
MOBILE_PORT = int(os.environ.get("SD_STUDIO_MOBILE_PORT", "7871"))
PAIR_DIR = DATA_DIR / "pair"                       # CA、服务器证书、已配对设备名单
PAIR_CA_CRT = PAIR_DIR / "ca.crt"
PAIR_CA_KEY = PAIR_DIR / "ca.key"
PAIR_SERVER_CRT = PAIR_DIR / "server.crt"
PAIR_SERVER_KEY = PAIR_DIR / "server.key"
PAIR_SERVER_SANS_PATH = PAIR_DIR / "server_sans.json"   # 上次签名用的地址清单（换网就重签）
PAIR_CODE_PATH = PAIR_DIR / "pair_code.json"            # 一次性配对码
PAIR_DEVICES_PATH = PAIR_DIR / "devices.json"           # 已配对设备（按证书指纹认人）
APP_DIST_DIR = CLIENT_DIR / "dist" / "android"          # 壳 APK 的分发目录

# 图库首次导入的历史出图池
OUT_DIR = SD_DIR / "out"
# kohya 训练日志目录（用来判断训练是不是还在跑）
TRAIN_LOG_DIR = SD_DIR / "output" / "logs"


def ensure_dirs() -> None:
    for d in (DATA_DIR, IMAGES_DIR, THUMBS_DIR, COVERS_DIR, ONLINE_COVERS_DIR,
              UPLOADS_DIR, POSES_DIR, LOGS_DIR):
        d.mkdir(parents=True, exist_ok=True)


# 默认设置（可在界面上改，存 data\settings.json）
DEFAULT_SETTINGS: dict = {
    "experimental_lora_stack": False,
    # 负面提示词默认留空：界面不预填，需要时自己写
    "negative_prompt": "",
    "default_model": "NoobAI-XL-v1.1.safetensors",
    "default_sampler": "Euler a",
    "default_scheduler": "Automatic",
    "default_steps": 28,
    # 2026-09-28 用户要求「色彩别太饱和、光影对比别太冲，但也别压成灰平」：
    # CFG 从 5.5 降到 5.0（该族模型的过饱和/发硬主要来自 CFG），放大从 UltraSharp
    # 换成 anime_6B（前者会加锐化和对比）。固定负向刻意不加 flat color /
    # monochrome 这类会把正常彩色画面压平的内容相关词。
    "default_cfg": 5.0,
    # 注意：这里要写 WebUI 的**显示名**（realesrgan_model.py 里的 name），不是文件名。
    # 文件名是 RealESRGAN_x4plus_anime_6B.pth，写文件名客户端会提示「本机没有」并回退。
    "default_upscaler": "R-ESRGAN 4x+ Anime6B",
    "default_resize": 2.0,
    "default_codeformer": 0.0,
    "adetailer_key": "ADetailer",
    "face_model": "face_yolov8n.pt",
    "hand_model": "hand_yolov8n.pt",
    "auto_triggers": True,
    # 长提示词超过 CLIP 第一块（75 token）后，对没有显式权重的后段词做温和提权。
    # 只改最终发送内容，不覆盖用户手写的 (tag:1.2)；界面会显示实际差异。
    "attention_preserve": True,
    # 用户自建的品質タグ；空数组时界面只有“不加”。
    "quality_tags": [],
    "model_negative_prompts": dict(MODEL_DEFAULTS),
    # SD 后端的位置：留空 = 自动探测（detect.py）。
    # 只有「自动探测找错了」或者「一台机器上装了好几套环境」时才需要填，改完要重启客户端。
    "webui_dir": "",
    "webui_python": "",
    "webui_port": 0,          # 0 = 用探测到的默认端口（A1111/Forge 7860，ComfyUI 8188）
    "webui_args": [],         # 空 = 用 paths.DEFAULT_WEBUI_ARGS

    # 自更新：manifest.json 的地址（本地路径或 http 地址）。留空 = 不检查更新。
    # 生成发布包的脚本见 tools\build_release.py。
    "update_url": "",

    # LoRA 库：扫这些目录。A1111 只能加载 webui_lora_dir 里的文件，
    # 其它目录（比如训练产出）扫出来标记成「未导入」，界面上一键拷进来。
    # 这几个默认目录跟着探测结果走，不再写死 —— 还原到别的盘符/目录也能对。
    # （训练产出目录仍然按「客户端上一级\output\lora」推算。）
    "lora_dirs": [
        str(A1111_LORA_DIR),
        str(A1111_MODELS / "LyCORIS"),
        str(SD_DIR / "output" / "lora"),
    ],
    "webui_lora_dir": str(A1111_LORA_DIR),
    "webui_ckpt_dir": str(A1111_CKPT_DIR),
    # 在线下载用的 Civitai API key（部分模型需要登录才能下），留空就用匿名下载
    "civitai_token": "",
    # 出网走哪个代理（civitai 搜索 / 下载）。留空 = 自动用 Windows 的系统代理；
    # 填了就是它，比如 http://127.0.0.1:7890（本机 Clash 混合端口）。
    # 为什么要专门有这个开关：环境里只要有 NO_PROXY，urllib 就不再读系统代理，
    # 于是「浏览器能开 civitai、客户端连不上」（2026-10-07 踩过）。
    "network_proxy": "",
    # 在线模型下载：Civitai 支持 Range 时用多路分段，单段断流会自动续传重试。
    # 4 路对代理较友好；网络较好时可在 settings.json 调到最多 8，弱网可设 1。
    "download_connections": 4,
    "download_retries": 5,
    # 每条 HTTP 连接只取一小段；换 Clash 节点后，新建连接会自动走新线路。
    "download_route_chunk_mb": 8,
    # 单次请求持续低速超过这段秒数时主动换连接，避免旧节点把大段拖死。
    "download_stall_seconds": 15,
    "download_stall_min_kb": 128,
    # 自动把 lora_dirs 里的 LoRA 链接进 A1111 目录（同盘用硬链接，不占额外空间），
    # 这样训练产出不用手动导入就能直接用。
    "auto_sync_loras": True,
    "client_port": CLIENT_PORT,
    # 手机通道是否随客户端一起启动（也可以在配对页上手动开关）
    "mobile_enabled": False,

    # ---- 跑图安全阀：见 guard.py 开头的诊断说明（2026-10-01 加）----
    # 这台机器（8 GB 显存 / 16 GB 内存）出图时出现过 nvlddmkm 153（GPU 引擎异常）
    # 和两次整机挂死（Kernel-Power 41）。下面每一项都能在界面上/文件里改。
    "guard_enabled": True,
    # 电池供电时不开跑：笔记本满载推理的瞬时功耗远高于电池能平稳供给的水平
    "guard_require_ac": False,  # 电池供电只提醒；内存、显存与温度保护独立保留。
    # 内存闸门看的是「提交量」而不是「可用物理内存」：medvram 下 SDXL 底模常驻
    # CPU 内存，16 GB 机器加载完模型后可用物理内存常年只剩几百 MB（实测 471 MB），
    # 那是常态不是危险。提交量逼近上限（页面文件也快满）才是真危险。
    "guard_max_commit_percent": 88,    # 提交量占比达到它 → 拦截
    "guard_min_commit_mb": 12288,      # 开跑前留出模型加载与解码的提交余量
    "guard_runtime_commit_mb": 4096,   # 运行中提前中断，给系统及中断操作留余量
    "guard_warn_commit_percent": 75,   # 达到它 → 只提示
    "guard_min_free_mb": 250,          # 可用物理内存低于它 → 提示（不拦截）
    "guard_warn_free_mb": 500,         # 低于它 → 提示
    # 显存硬底线：A1111 常驻底模时正常只剩 300–400 MB。2026-10 的日志里
    # 302–369 MB 都能正常出图，257/264 MB 附近才出现真实 OOM；400 会把
    # 正常驻留误判成不足。这里只留真正接近耗尽的 256 MB 底线。
    "guard_min_vram_mb": 256,          # 显存空闲低于它 → 等待后拦截
    # 启动前与运行中分开：启动前先等降到 78°C；运行中 85°C 只提醒，
    # 连续 15 秒 >=87°C 才停，89°C 单次采样立即停；回落到 82°C 以下才解除滞回。
    # 温控保护已取消，默认温度阈值全部置 0（仍记录与展示 GPU 温度）。
    "guard_max_temp_c": 0,
    "guard_start_max_temp_c": 0,
    "guard_warn_temp_c": 0,
    "guard_runtime_temp_c": 0,
    "guard_temp_hold_seconds": 0,
    "guard_temp_recover_c": 0,
    "guard_critical_temp_c": 0,
    "guard_temp_min_samples": 3,
    "guard_wait_seconds": 120,         # 只有「拦截级」问题才会等这么久
    "guard_idle_unload_seconds": 900,  # 队列空闲这么久后释放底模；0 = 不释放
}
