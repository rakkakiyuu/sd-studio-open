# SD Studio

> Desktop & mobile companion client for Stable Diffusion / ComfyUI workflows with unified gallery, prompt library, LoRA management, and multilingual UI (English, Simplified Chinese and Japanese).
>
> **Product Positioning**: SD Studio is designed with lower- to mid-spec personal PCs in mind (e.g., 8 GB VRAM / 16 GB RAM laptops and desktops). Setup's preset downloads therefore prioritize quantized, low-VRAM-friendly weights (such as MOSS-Image SFT INT8 + W4A8 text encoder) that retain near-full visual fidelity without OOMs or heavy disk paging. Users with high-end GPUs (24 GB+ VRAM / 32 GB+ RAM) may optionally download full-precision BF16 weights manually.

[![Build verification](https://github.com/rakkakiyuu/sd-studio-open/actions/workflows/studio.yml/badge.svg?branch=main)](https://github.com/rakkakiyuu/sd-studio-open/actions/workflows/studio.yml)

## Download and support

Version 1.0.9 adds a centered lightning-torn Wi-Fi disconnected watermark for unloaded Android online markets, scrolls the Android gallery back to the top on repeat navigation taps, upgrades gallery multi-select to single-button 20-item batch selection (`Select multiple` → `Batch select`), and completes trilingual (`zh / ja / en`) localization including Setup online catalog errors. See the [changelog](CHANGELOG.md) for library and interface updates.

[Code signing policy](CODE_SIGNING.md) · [Privacy policy](PRIVACY.md) · [Third-party materials](Licenses/THIRD-PARTY.md) · [Release procedure](RELEASING.md)

Windows Setup is unsigned. Download only from the official release page.
The Android companion is signed. CI artifacts are for maintainers only.

Download [SD-Studio-1.0.9.zip](https://github.com/rakkakiyuu/sd-studio-open/releases/download/v1.0.9/SD-Studio-1.0.9.zip) for Windows and Android, or browse [all releases](https://github.com/rakkakiyuu/sd-studio-open/releases).
The GitHub-generated source archives do not contain the installer or APK.

Setup restores optional detailer and upscaler downloads and uses the reduced LZMA SDK extractor. Extract the ZIP before running Setup. For an Android upgrade, install the APK over the existing app to keep pairing and offline data.

- Windows: run Setup to install or update the existing installation. Setup downloads the portable backend and any models you select. Back up your personal data before upgrading. The installer does not have an Authenticode signature.
- Android: install the signed companion APK, then pair it with your own Windows host on a trusted network. The phone does not run the diffusion model.
- Help: open **Settings → App → Report an issue** or use the [bug form](https://github.com/rakkakiyuu/sd-studio-open/issues/new?template=bug_report.yml). Sign in to GitHub to submit. Remove sensitive data before sharing logs.
- [Feature requests](https://github.com/rakkakiyuu/sd-studio-open/issues/new?template=feature_request.yml) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md)

Public source history starts at v1.0.0. Earlier development notes in the changelog are retained for context.

## Combining clothing tags

Choose **Combine** next to a clothing tag in the prompt library, select modifiers and review the preview. Scroll long previews to see the full tag. **Insert combination** adds a single tag to the current prompt. Cancel discards the draft. Selecting a normal entry still inserts that entry directly.

## Features

- **Unified Studio Client (`client/`)**: Local web-based desktop UI & backend server wrapping ComfyUI portable runtime with isolated ports and automatic path migration.
- **Multilingual Support**: English, Simplified Chinese, and Japanese across client UI, installer notices, and documentation.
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

## Build from source

Build Android first with JDK 17, Android SDK and a private signing keystore (use your own for development).
Set SD_STUDIO_SIGNING_PASS in the build environment. The Windows online installer
uses .NET Framework C# and [LZMA SDK 26.02](https://github.com/ip7z/7zip/releases/download/26.02/lzma2602.7z) (bin/x64/7zr.exe). ComfyUI downloads at install time.

```powershell
pwsh -File android/tools/build.ps1 -SdkRoot <sdk-path> -BuildDir <new-build-dir> -KeyStore <keystore-path>
python client/tools/build_release.py
python installer/pack/build_setup.py --sevenzip "<sdk>/bin/x64/7zr.exe" --work "<scratch>" --out "<output>/SD-Studio-1.0.9-Setup.exe" --zip-out "<output>/SD-Studio-1.0.9.zip"
```

Update client/runtime-files.json when adding runtime files. The old Inno Setup definition
is historical and is not used by the release build.

## License

This project is licensed under the **GNU General Public License v3.0 only (GPL-3.0-only)** — see [LICENSE](LICENSE) for details.
Third-party components and model weights retain their own terms. See [Licenses/](Licenses/), including the [SDK notice](Licenses/LZMA-SDK.txt) and [asset sources](Licenses/ASSETS.md).
