"""Defines paths and constants where the SD backend location is no longer hardcoded, resolving settings then detected cache then live scanning, with manual override through settings webui_dir or SD_WEBUI_DIR and paths computed once at startup."""

from __future__ import annotations

from pathlib import Path
import os
# Keep the legacy plugin interface that imports constants via paths.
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

# Client itself.
CLIENT_PORT = int(os.environ.get("SD_STUDIO_CLIENT_PORT", "7870"))
DATA_DIR = Path(os.environ["SD_STUDIO_DATA_DIR"]) if os.environ.get("SD_STUDIO_DATA_DIR") else CLIENT_DIR / "data"
IMAGES_DIR = DATA_DIR / "images"      # Original images produced by this client.
THUMBS_DIR = DATA_DIR / "thumbs"      # Thumbnail cache.
COVERS_DIR = DATA_DIR / "covers"      # Manually assigned LoRA cover, one file per image.
ONLINE_COVERS_DIR = DATA_DIR / "cache" / "online-covers"  # Civitai online cover disk cache.
UPLOADS_DIR = DATA_DIR / "uploads"    # Reference image uploaded from phone or browser for ControlNet.
POSES_DIR = DATA_DIR / "poses"        # Saved pose skeletons, one JSON per pose.
LORA_TRIGGERS_PATH = DATA_DIR / "lora_triggers.json"   # Manually edited triggers keyed by LoRA group name.
LORA_FAVORITES_PATH = DATA_DIR / "lora_favorites.json" # LoRA favorites keyed by LoRA group name.
MODEL_FAMILIES_PATH = DATA_DIR / "model_families.json" # Manual type for self-imported base models, keyed by file identity.
MODEL_GENERATION_PRESETS_PATH = DATA_DIR / "model_generation_presets.json"  # Manually saved generation parameters per base model.
EXPORT_DIR = DATA_DIR / "exports"     # Zip archive for batch export.
CUSTOM_LIBRARY_PATH = DATA_DIR / "custom_library.json"   # Custom prompts.
LOGS_DIR = DATA_DIR / "logs"
COMFY_WORKSPACE_DIR = DATA_DIR / "comfy-workspace"
DB_PATH = DATA_DIR / "gallery.db"
SETTINGS_PATH = DATA_DIR / "settings.json"
DOWNLOADS_STATE_PATH = DATA_DIR / "downloads.json"
WEB_DIR = CLIENT_DIR / "web"

# SD backend probing through settings, cache, and disk scan.
#
# Probe results are cached in data/detected.json so later startups need only a few stat calls, and cache hits still run inspect() to invalidate immediately when WebUI is deleted or moved.
DETECT_CACHE_PATH = DATA_DIR / "detected.json"
BACKEND = detect.resolve(SETTINGS_PATH, DETECT_CACHE_PATH)
BACKEND_KIND = BACKEND.get("kind") or ""
BACKEND_API = BACKEND.get("api") or ""
BACKEND_SOURCE = BACKEND.get("source") or ""
BACKEND_NOTE = BACKEND.get("note") or ""

# Tests can explicitly override with SD_STUDIO_COMFY_MIGRATION; when ComfyUI is formally selected as the backend, later adapter layers must switch to the ComfyUI protocol automatically, and here only defaults are filled without overriding caller settings.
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

# A1111 launch arguments can be overridden by webui_args in settings.json; these are local-machine values because 8 GB VRAM needs - -medvram-sdxl and - -skip-prepare-environment skips dependency checks and repo pulls (31.5 of 55.8 seconds of cold start and fails offline), so they likely need adjustment on other machines.
DEFAULT_WEBUI_ARGS = ["-u", "launch.py", "--api", "--api-server-stop", "--medvram-sdxl",
                      "--xformers", "--skip-prepare-environment"]
WEBUI_ARGS = list(BACKEND.get("webui_args") or DEFAULT_WEBUI_ARGS)

# Phone channel uses pairing and mutual TLS on port 7871 bound to 0.0.0.0 with a local-CA client certificate per request and a pairing-only exception, while desktop browsers keep port 7870 bound to 127.0.0.1.
MOBILE_PORT = int(os.environ.get("SD_STUDIO_MOBILE_PORT", "7871"))
PAIR_DIR = DATA_DIR / "pair"                       # CA, server certificate, and paired device list.
PAIR_CA_CRT = PAIR_DIR / "ca.crt"
PAIR_CA_KEY = PAIR_DIR / "ca.key"
PAIR_SERVER_CRT = PAIR_DIR / "server.crt"
PAIR_SERVER_KEY = PAIR_DIR / "server.key"
PAIR_SERVER_SANS_PATH = PAIR_DIR / "server_sans.json"   # Address list used for the last signature, re-signed when the network changes.
PAIR_CODE_PATH = PAIR_DIR / "pair_code.json"            # One-time pairing code.
PAIR_DEVICES_PATH = PAIR_DIR / "devices.json"           # Paired devices, identified by certificate fingerprint.
APP_DIST_DIR = CLIENT_DIR / "dist" / "android"          # Shell APK distribution directory.

# Historical generation pool for the gallery initial import.
OUT_DIR = SD_DIR / "out"
# kohya training log directory used to tell whether training is still running.
TRAIN_LOG_DIR = SD_DIR / "output" / "logs"


def ensure_dirs() -> None:
    for d in (DATA_DIR, IMAGES_DIR, THUMBS_DIR, COVERS_DIR, ONLINE_COVERS_DIR,
              UPLOADS_DIR, POSES_DIR, LOGS_DIR):
        d.mkdir(parents=True, exist_ok=True)


# Default settings editable in the UI and stored in data/settings.json.
DEFAULT_SETTINGS: dict = {
    "experimental_lora_stack": False,
    # Negative prompt defaults to empty with no UI prefill, so write it when needed.
    "negative_prompt": "",
    "default_model": "NoobAI-XL-v1.1.safetensors",
    "default_sampler": "Euler a",
    "default_scheduler": "Automatic",
    "default_steps": 28,
    # On 2026-09-28 the user asked for colors that are not too saturated and light and shadow contrast that is not too harsh while avoiding a flat gray look: CFG was lowered from 5.5 to 5.0 because oversaturation and harshness in this model family mainly come from CFG, and upscaling moved from UltraSharp to anime_6B because the former adds sharpening and contrast; fixed negatives deliberately omit content-related terms like flat color or monochrome that would flatten normal color images.
    "default_cfg": 5.0,
    # Write the WebUI display name from realesrgan_model.py, not the filename, because using RealESRGAN_x4plus_anime_6B.pth makes the client report it as missing and fall back.
    "default_upscaler": "R-ESRGAN 4x+ Anime6B",
    "default_resize": 2.0,
    "default_codeformer": 0.0,
    "adetailer_key": "ADetailer",
    "face_model": "face_yolov8n.pt",
    "hand_model": "hand_yolov8n.pt",
    "auto_triggers": True,
    # For prompts beyond the first 75-token CLIP chunk, gently raise later terms without explicit weights only in the final payload, preserving user-written weights such as (tag:1.2) and showing the diff in the UI.
    "attention_preserve": True,
    # User-defined quality tags; when the array is empty the UI offers only none.
    "quality_tags": [],
    "model_negative_prompts": dict(MODEL_DEFAULTS),
    # SD backend location; leave blank for auto-detection via detect.py, fill only when detection is wrong or multiple environments exist, and restart the client after changes.
    "webui_dir": "",
    "webui_python": "",
    "webui_port": 0,          # 0 means use the detected default port, 7860 for A1111 or Forge and 8188 for ComfyUI.
    "webui_args": [],         # Empty means use paths.DEFAULT_WEBUI_ARGS.

    # Self-update manifest.json URL (local path or HTTP address); blank disables update checks; see tools/build_release.py for the release package script.
    "update_url": "",

    # LoRA library scans these directories, marks files outside webui_lora_dir as not imported for one-click import, and derives defaults from detection; training outputs still come from client parent directory output/lora.
    "lora_dirs": [
        str(A1111_LORA_DIR),
        str(A1111_MODELS / "LyCORIS"),
        str(SD_DIR / "output" / "lora"),
    ],
    "webui_lora_dir": str(A1111_LORA_DIR),
    "webui_ckpt_dir": str(A1111_CKPT_DIR),
    # Civitai API key for online downloads of login-restricted models; leave it empty for anonymous downloads.
    "civitai_token": "",
    # Proxy for outbound requests such as Civitai search and downloads; blank uses the Windows system proxy, or specify a URL like http://127.0.0.1:7890 because NO_PROXY makes urllib ignore system proxy settings.
    "network_proxy": "",
    # Online model downloads use multi-part ranges when Civitai supports Range and auto-resume a stalled segment; four connections are proxy-friendly, up to 8 via settings.json on good networks, and 1 on weak networks.
    "download_connections": 4,
    "download_retries": 5,
    # Each HTTP connection fetches only a short segment; after switching Clash nodes, new connections automatically use the new route.
    "download_route_chunk_mb": 8,
    # Actively switch connections when a single request stays below the low-speed threshold for this many seconds, preventing an old node from stalling large streams.
    "download_stall_seconds": 15,
    "download_stall_min_kb": 128,
    # Auto-link LoRAs from lora_dirs into the A1111 directory using hard links on the same drive to save space, so training outputs work without manual import.
    "auto_sync_loras": True,
    "client_port": CLIENT_PORT,
    # Whether the phone channel starts with the client, also toggleable on the pairing page.
    "mobile_enabled": False,

    # Generation safety guard at the top of guard.py, configured in UI or file, after GPU engine errors and system hangs on an 8 GB VRAM and 16 GB RAM machine.
    "guard_enabled": True,
    # Do not start on battery because full-load laptop inference draws much more instantaneous power than the battery can supply stably.
    "guard_require_ac": False,  # Battery power only triggers a reminder, while memory, VRAM, and temperature protections remain independent.
    # The memory gate watches committed charge, not available physical memory: with medvram SDXL base models stay in CPU RAM and a 16 GB machine often has only hundreds of MB free after loading (471 MB measured), which is normal; danger is committed charge approaching the limit with the page file nearly full.
    "guard_max_commit_percent": 88,    # Block when the commit ratio reaches this threshold.
    "guard_min_commit_mb": 12288,      # Submission headroom reserved for model loading and decoding before generation starts.
    "guard_runtime_commit_mb": 4096,   # Interrupt early during a run to leave headroom for the system and interrupt handling.
    "guard_warn_commit_percent": 75,   # Reaching it only warns.
    "guard_min_free_mb": 250,          # Warn, without blocking, when available physical memory falls below this threshold.
    "guard_warn_free_mb": 500,         # Below this threshold, show a warning.
    # Hard VRAM floor of 256 MB: normal A1111 residency leaves 300 to 400 MB, so 400 would falsely flag healthy runs while real OOM appeared near 257 MB.
    "guard_min_vram_mb": 256,          # Block after waiting when free VRAM falls below this.
    # Startup and runtime limits are separate: wait until 78 C before start; during a run 85 C only warns, 15 seconds at or above 87 C stops, a single sample at 89 C stops immediately, and hysteresis clears below 82 C; protection is disabled by default with thresholds set to 0 while temperature is still recorded and shown.
    "guard_max_temp_c": 0,
    "guard_start_max_temp_c": 0,
    "guard_warn_temp_c": 0,
    "guard_runtime_temp_c": 0,
    "guard_temp_hold_seconds": 0,
    "guard_temp_recover_c": 0,
    "guard_critical_temp_c": 0,
    "guard_temp_min_samples": 3,
    "guard_wait_seconds": 120,         # Only intercept-level issues wait this long.
    "guard_idle_unload_seconds": 900,  # Release the base model after the queue has been idle this long; 0 means never release.
}
