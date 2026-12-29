# Changelog

All notable changes to **SD Studio** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## 1.0.10 (2026-12-29)

- Cancel pending gallery batch selections across pages and restore horizontal swipes on LoRA filters.
- Preserve custom negative prompts during legacy preset migration and respect online catalog retry delays.
- Resolve newer model revisions in Setup and report removed selections before downloading.
- Desktop build 1.8.184, Android version code 278.

## 1.0.9 (2026-12-28)

- Add a centered negative-space lightning-torn Wi-Fi disconnected watermark (`未连接` / `未接続` / `Not connected`) when Android online model and LoRA markets are offline or fail to load.
- Scroll the Android gallery back to the top on repeat taps of the active Gallery navigation icon while preserving saved scroll position when switching from other tabs.
- Upgrade gallery multi-select to a single-button batch-selection flow (`多选` → `批量选择`, `複数選択` → `一括選択`, `Select multiple` → `Batch select`): tapping once enters multi-select mode and each subsequent tap selects the next 20 images or image groups from the top with automatic pagination.
- Complete Chinese, Japanese, and English localization across the new UI controls and the Setup wizard's strict online model catalog error messages.
- Desktop build 1.8.183, Android version code 277.

## 1.0.8 (2026-12-28)

- Show clean versionless model names in the Windows Setup wizard without network requests until online downloads are checked, and strictly resolve the latest online model catalog and HuggingFace LFS releases (e.g. `Anima Turbo v1.2b` with exact SHA-256) on download without silently falling back to outdated versions.
- Update default Anima Turbo generation preset to `12 steps / CFG 1.5 / Euler a / Simple` tuned for `anima-turbo-v1.2b`.
- Detect Anima Turbo checkpoints dynamically by filename pattern across workflow and inpaint paths instead of hardcoding a single version string.
- Desktop build 1.8.182, Android version code 276.

## 1.0.7 (2026-12-26)

- Remove online search multi-select so online cards use single-click Download directly.
- Move LoRA and online filter panels into normal document flow so expanded filters scroll smoothly with the page instead of pinning over cards.
- Fix touch scrolling and horizontal page swiping when gestures start on interactive options, filter chips, or buttons across mobile workspaces and drawers.
- Simplify default negative prompts across model families by removing overly complex text-suppression weights while migrating older bloated stock presets automatically and preserving custom user negatives.
- Desktop build 1.8.181, Android version code 275.

## 1.0.6 (2026-12-24)

- Harden Civitai online search against rate limiting with per-host catalog throttling, short credential-scoped caching, on-demand safetensors header probing, and cover 429 cooldown that stops cross-card retry storms.
- Stop automatic consecutive pagination when filtered or duplicate pages add zero new items, showing a manual Load more button instead.
- Improve generic online search recall across word order, long-vowel romanization variants, direct model links, filenames, tag fallback, and unambiguous built-in vocabulary aliases while keeping full matches first and preserving partial results on secondary failures.
- Desktop build 1.8.180, Android version code 274.

## 1.0.5 (2026-12-23)

- Restore the 1.0.3 Japanese vocabulary, category navigation and search on Windows and Android.
- Keep all 1,550 English tags, aliases and prompt order unchanged.
- Retain the favorites filter, submission guards and other fixes from 1.0.4.
- Desktop build 1.8.179, Android version code 273.

## 1.0.4 (2026-12-23)

- Filter reference images by favorites, reuse gallery thumbnails and avoid redrawing unchanged queues.
- Guard against accidental repeat submissions and align the feedback link with other settings rows.
- Improve Japanese labels and simplify mobile section dividers without changing English tags or insertion order.
- Improve contrast for selected tabs in light mode and remove internal review counters from the library.
- Restore optional model downloads and switch both Windows extraction stages to the public-domain LZMA SDK.
- Include asset provenance and redistribution notices and verify both clients through GitHub Actions.

## 1.0.3 (2026-12-22)

- Fix desktop shortcuts for Windows installation paths containing characters outside the system code page.
- Reduce repeated work when switching models and displaying download history.
- Use indexed lookups for grouped gallery pages while preserving filters and member order.
- Improve Android gallery navigation and thumbnail cache checks for long image sequences.
- Prevent dependency installation failures on mixed-language Windows paths and preserve version file checksums.
- Desktop build 1.8.177, Android version code 271.

## 1.0.2 (2026-12-22)

- Keep the compound tag preview and its controls separate on desktop and mobile.
- Preserve modifier focus and scroll position. Wrap long custom terms before the edit and delete controls.
- Cache ordered category rows, reuse search text and delegate row clicks to the list.
- Desktop build 1.8.176, Android version code 270.

## 1.0.1 (2026-12-22)

- Add a direct bug-report link and English contribution and security guides.
- Serialize gallery maintenance and isolate simultaneous exports.
- Keep custom negative presets during model downloads and fix independent LoRA weights.
- Stop detail refinement on cancellation and align Anima conditioning with the supplied prompt.
- Refresh mobile pose and ControlNet data, sync pending settings, and retain the WebView during theme changes.
- Include 7-Zip redistribution notices. Desktop build 1.8.175, Android version code 269.

## 1.0.0 (2026-12-22)

- Align Android 268 and desktop 1.8.174 on the stable channel.
- Fix stale online search pages, download handling, LoRA lookups and gallery concurrency.
- Apply model-specific negative presets while preserving custom prompts.
- Package only the current Android shell and runtime files for desktop distribution.

## [1.0.0-beta.5] - 2026-12-02

### Added
- Windows Setup now downloads the official pinned **ComfyUI Windows Portable (NVIDIA CUDA v0.47.0)** runtime online with HTTP Range resume, SHA-256 verification, and automatic worker helper package setup instead of bundling ComfyUI inside Setup.exe.
- Added explicit **Save trigger words** button for LoRA trigger editing and trilingual toast confirmation for both LoRA trigger saves and model default negative prompt saves.

### Changed
- Bumped desktop client to build `1.8.150` and Android companion shell to `versionCode 240` (`1.0.0-beta.5`).
- Updated trilingual User Agreement & Disclaimer (`Release-Notice.{en,zh,ja}.txt`) to cover online ComfyUI runtime downloads, third-party platform rate limits/privacy, local cover caching, and default uninstallation boundaries.
- Upgraded online model & LoRA cover caching on both Web and Android so covers persist locally with automatic bounded LRU eviction instead of being discarded on display/tab switch.
- Cleaned non-standard/unusable prompt library tags, fixed cross-category misclassifications and Japanese tag typos (`ニプレス` → `ニップレス`, `リモコンローター`), and split oversized categories (expressions, hair, poses, backgrounds) into natural sub-categories while keeping distinct categories independent.
- Fixed reference image picker not refreshing newly generated gallery images after first selection, and fixed compound tag panel retaining stale state when reopened.

## [1.0.0-beta.4] - 2026-11-27

### Added
- Gallery details now open **Image enhancement** in a separate dialog with a `0%–100%` CodeFormer face-restoration blend slider (ZH / JA / EN, desktop & mobile).
- The Windows installer's download selection page shows the disk space required for the selected files and extraction in EN / ZH / JA.
- Added 140 high-usage canonical Danbooru tags to the prompt library (1,551 items across 39 categories, 100% canonical tags ≥ 300 posts).

### Changed
- Bumped desktop client to build `1.8.139` and Android companion shell to `versionCode 232` (`1.0.0-beta.4`).
- Desktop launcher now uses an isolated Chromium profile directory, respects the default browser (Chrome/Edge), and automatically falls back if a browser fails to open an app window.
- Windows installer now requests administrator elevation (`requireAdministrator`) so `C:\SD Studio` deployments succeed cleanly, grants `Users:(OI)(CI)(M)` write permissions on the install root and `client\data` for normal non-admin daily use, de-elevates post-install app launch via Explorer, normalizes directory integrity to Medium, and reports exact available/required GiB and write-block causes clearly in EN / ZH / JA.
- Small dialogs fade in and out, bottom sheets retain vertical motion, and image viewers (Web & Android) open without window transition animations to prevent screen flicker.
- Fixed Windows uninstaller leftovers by removing unmodified installer-generated default configs when no user data exists, tracking `model_families.json` / `model_generation_presets.json`, clearing empty directories, and releasing the `.sd-studio-uninstall-*` working directory handle on exit.
- Overhauled prompt library Japanese tags to prioritize Pixiv-canonical expressions, removed all trailing parentheses, replaced low-post/alias tags with canonical Danbooru tags, fixed cross-category misplacements, and rebuilt semantic browse ordering (`library_catalog_order.js` v7).
- Refined prompt library category page-flip animation so scrolled lists smoothly reset to the top before clipping/sliding strictly inside the lower tag list viewport.
- Updated trilingual READMEs and release notices for Beta 4.

## [1.0.0-beta.3] - 2026-11-25

### Added
- Desktop client (build `1.8.125`, API `1`) with ComfyUI portable backend adapter, gallery management, prompt library, and multilingual UI (EN / ZH / JA).
- Android companion shell (`versionCode 220`) with LAN pairing and local gallery viewer.
- Modular installer catalog (`model-catalog.json`) supporting resumable SHA-256 verified downloads for Illustrious XL, NoobAI XL, Anima, ControlNet, upscale, and face-restoration components.
- Selective uninstaller data-module manifest (`data-modules.json`) preserving user models, LoRAs, gallery, and settings by default.
- Standardized repository structure with GNU GPL v3.0 license and clean separation of runtime data from source code.
