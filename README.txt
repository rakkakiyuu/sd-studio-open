SD Studio 1.0.9 - Important notes
Adds a centered lightning-torn Wi-Fi disconnected watermark for unloaded Android online markets, scrolls the Android gallery back to the top on repeat navigation taps, upgrades gallery multi-select to single-button 20-item batch selection (Select multiple -> Batch select), and completes trilingual localization including Setup online catalog errors. English tags and prompt order are unchanged.

Extract the ZIP before running Setup. For an upgrade, select your existing installation folder. On Android, install the APK over the existing app to retain pairing and offline data.

In the prompt library, choose Combine next to a clothing tag, select modifiers, then insert the combination. The draft stays separate from the text box until insertion. Scroll long previews to read the full tag.

About SD Studio
SD Studio is a local image-generation workspace for Windows. Use the browser UI to manage models, LoRAs and prompts, generate or edit images, and organize the gallery. ComfyUI runs inference on the same PC, which can also be controlled from a paired Android device.
SD Studio is positioned toward users with lower- to mid-spec PCs (such as 8 GB VRAM / 16 GB RAM systems). Setup's preset downloads therefore prioritize quantized, low-VRAM-friendly weight sets (such as MOSS-Image SFT INT8 with the W4A8 text encoder) that keep near-full quality while running reliably on modest hardware. Users with 24 GB+ VRAM and 32 GB+ RAM can manually place full BF16 weights in the corresponding folders if desired.

Requirements
This package uses NVIDIA/CUDA on Windows 10/11 x64. Recommended: NVIDIA GPU with 8 GB VRAM, 16 GB RAM and an SSD; keep about 30 GB free for one SDXL model and the runtime.
The setup download page shows the estimated download and the free disk space needed for the selected components, including temporary extraction space.

Start
Run "Launch SD Studio.vbs" or the desktop shortcut. Setup's "Open SD Studio" option opens the same installed workspace.
Setup does not bundle ComfyUI. On a fresh install, Setup downloads the official ComfyUI Windows Portable runtime online (pinned SHA-256 verification with resume support) and installs required helper packages; upgrading an existing installation reuses the installed ComfyUI without re-downloading. Model weights are installed only for the selected options. Generation requires at least one compatible base model.
Under comfyui/ComfyUI_windows_portable/ComfyUI/models, place SDXL checkpoints in checkpoints, Anima and MOSS-Image models in diffusion_models, text encoders in text_encoders, VAEs in vae, and LoRAs in loras, then refresh the model list.

Models & Upscaling
Preset models:
- Illustrious XL v0.1 / NoobAI XL Epsilon 1.1 (SDXL): Mainstream anime models using English Danbooru tags, with the broadest LoRA ecosystem and full ControlNet/inpaint support.
- Pony Diffusion V6 XL (SDXL): General anime/cartoon model (commonly paired with score_9 quality prefixes). Pony V7 is unsupported.
- Anima Base / Turbo (DiT): Lightweight anime model with strong anatomy and framing (Turbo runs in 8-12 steps).
- MOSS-Image SFT INT8 (DiT): Excels at scenery, lighting, natural language, and in-image text/posters. Incompatible with SDXL/Anima ControlNet; width and height must be multiples of 16.
  * Auto-expand: "MOSS auto prompt expansion" in Generation Options is enabled by default and supports English/Chinese/Japanese. Including keywords like poster/layout/comic panel (or Chinese/Japanese equivalents) automatically triggers poster layout mode.

Upscaling:
- Upscalers: 4x_NMKD-Superscale-SP_178000_G (natural all-rounder, low artifacts), R-ESRGAN 4x+ (smooth photos/landscapes), 4x-UltraSharp (fine textures/painterly), R-ESRGAN 4x+ Anime6B (crisp cel anime), Lanczos/Nearest (non-AI scaling).
- Detail refinement: In Gallery > Image enhancement, set Detail refinement to 0% for fast super-resolution only, or 20%-35% for tiled diffusion detail refinement after upscaling. You can also enable Hires Fix in Generation Options during generation.

Using SD Studio
1. First generation: Start the backend, pick a model under Model & LoRA, enter a prompt, and click Generate.
2. Reference & inpainting: Use Reference for depth, pose, edge, or lineart control (model-dependent), and Inpaint to mask and redraw specific regions.
3. Custom workflows: Open ComfyUI from Maintenance to edit standalone workflows; SaveImage outputs import on gallery refresh.
4. Android pairing: Install the bundled APK (Android 10+), enable mobile access under Maintenance > Pair phone on PC, and enter the pairing code.

Before use
Back up important images, custom tags and settings before updating or clearing data. Do not replace the runtime or update its dependencies separately.
The backend is ComfyUI. Models from a Beta 1 installation remain under backend/models and can be imported into ComfyUI.

Remove / troubleshoot
Run "Uninstall.exe" from this folder. App removal and data cleanup are separate. Unselected data and downloads outside the installation folder are kept. Removal works offline and will not interrupt running or queued generation jobs.
Report bugs at https://github.com/rakkakiyuu/sd-studio-open/issues. Include the app version, OS and GPU driver, steps, expected and actual results, and the approximate time. For Android include the OS and APK versions. For generation include the model and task ID if available.
Installation and removal logs are in installer/logs. For startup, check startup.log, launcher.log, or client.err.log in client/data/logs. For generation, check comfyui.log, guard.log, or generation-audit.jsonl in the same directory. If there is no log, include the exact error or a screenshot.
Share the relevant excerpt after removing keys, pairing codes, private paths, prompts, and other personal information.
Use Export logs in desktop settings to download a diagnostics ZIP. Review it before sharing.
Third-party licenses: Licenses. User agreement: Release-Notice.en.txt. Models retain their individual licenses.
