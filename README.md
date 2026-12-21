# SD Studio

> Desktop & mobile companion client for Stable Diffusion / ComfyUI workflows with unified gallery, prompt library, LoRA management, and multilingual UI (EN / 简体中文 / 日本語).
>
> **Product Positioning**: SD Studio is designed with lower- to mid-spec personal PCs in mind (e.g., 8 GB VRAM / 16 GB RAM laptops and desktops). Setup's preset downloads therefore prioritize quantized, low-VRAM-friendly weights (such as MOSS-Image SFT INT8 + W4A8 text encoder) that retain near-full visual fidelity without OOMs or heavy disk paging. Users with high-end GPUs (24 GB+ VRAM / 32 GB+ RAM) may optionally download full-precision BF16 weights manually.

## Features

- **Unified Studio Client (`client/`)**: Local web-based desktop UI & backend server wrapping ComfyUI portable runtime with isolated ports and automatic path migration.
- **Multilingual Support**: English, 简体中文, and 日本語 across client UI, installer notices, and documentation.
- **Android Companion (`android/`)**: LAN discovery, pairing, and mobile gallery/viewer shell.
- **Modular Installer & Uninstaller (`installer/`)**: Resumable SHA-256 verified model/component downloader (`model-catalog.json`) and selective user-data retention during uninstall (`data-modules.json`).

## Repository Structure

```text
sd-studio/
├── client/          # Desktop Python backend & Web frontend (excludes runtime data/)
├── android/         # Android companion app source
├── installer/       # Setup scripts, model catalog, and data-module manifests
├── Licenses/        # Third-party open-source licenses & model cards
├── portable.py      # Portable entrypoint (auto-configures runtime & paths)
├── Launch SD Studio.vbs
├── CHANGELOG.md
└── LICENSE          # GNU GPL v3.0
```

> **Note**: Large binary runtimes (`comfyui/`, PyTorch wheels), AI model weights (`*.safetensors`, `*.pth`, `*.pt`), personal user data (`client/data/`), and release installers (`*.exe`, `*.apk`) are intentionally excluded via `.gitignore` and distributed separately via Releases / external mirrors.

## System Requirements

- **OS**: Windows 10 / 11 (64-bit)
- **GPU**: NVIDIA GPU with CUDA support (8 GB+ VRAM recommended for SDXL / Illustrious / NoobAI / Anima)
- **Disk Space**: ~6 GB for core runtime + additional space for selected base models and LoRAs

## Base model compatibility

- **Pony Diffusion V6 XL** is available in Setup's model downloads and uses the SDXL workflow. **Pony V7 (AuraFlow) is unsupported.**
- **MOSS-Image** uses its own ComfyUI workflow. It is primarily suited for backgrounds, landscapes, and scenery; its character generation capability is limited. Select **MOSS-Image SFT INT8** in Setup to download the model, W4A8 GPTQ text encoder, and small Flux2 VAE together. For a manual install, get the files from [Comfy-Org/MOSS-Image](https://huggingface.co/Comfy-Org/MOSS-Image) and put the base model in `models/diffusion_models`, the Qwen 3.5 9B text encoder in `models/text_encoders`, and the Flux2 VAE in `models/vae`. Refresh the model list and choose the MOSS-Image model. The existing SDXL and Anima ControlNet weights are incompatible with MOSS-Image.

## Quick Start (Development)

1. Ensure the portable ComfyUI runtime is installed at `comfyui/ComfyUI_windows_portable/` (or run from an installed SD Studio root).
2. Verify environment:
   ```powershell
   comfyui\ComfyUI_windows_portable\python_embeded\python.exe -I portable.py --check
   ```
3. Launch the client:
   ```powershell
   wscript.exe "Launch SD Studio.vbs"
   ```

## Build 1.0.0

Build Android first with JDK 17, Android SDK and the existing signing keystore.
Set SD_STUDIO_SIGNING_PASS in the build environment. The Windows online installer
uses .NET Framework C# and 7-Zip (7z.exe and 7z.dll). ComfyUI downloads at install time.

```powershell
pwsh -File android/tools/build.ps1 -SdkRoot <sdk-path> -BuildDir <new-build-dir> -KeyStore <keystore-path>
python client/tools/build_release.py
python installer/pack/build_setup.py --sevenzip "<path-to-7z.exe>" --work "<scratch>" --out "<output>/SD-Studio-1.0.0-Setup.exe" --zip-out "<output>/SD-Studio-1.0.0.zip"
```

Update client/runtime-files.json when adding runtime files. The old Inno Setup definition
is historical and is not used by the release build.

## License

This project is licensed under the **GNU General Public License v3.0** — see [LICENSE](LICENSE) for details.  
Third-party components (ComfyUI, Python, model licenses) are documented in [Licenses/](Licenses/).
