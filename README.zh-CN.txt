SD Studio 1.0.8 - 使用须知
安装向导预选底模改为仅显示模型名且不预先联网，勾选在线下载时严格联网拉取最新版本与精确 SHA-256（Anima Turbo 默认升级至 v1.2b）；同步将 Anima Turbo 默认出图参数优化为 12 步 / CFG 1.5 / Euler a / Simple，并改为动态识别任意版本 Turbo 模型名；英文标签及提示词顺序保持不变。

请先解压 ZIP 再运行安装程序。升级时选择原安装目录。安卓端直接覆盖安装 APK，保留配对信息及离线数据。

在词库中点击服装词旁的「组合」，勾选修饰词后点击「插入组合」。插入前只更新预览，不会改写提示词。预览内容过长时可上下滚动查看。

【产品简介】
SD Studio 是在 Windows 电脑上运行的本地出图工作台。浏览器里可以管理模型、LoRA 和提示词，从生成到修补图片，再到图库整理。ComfyUI 在同一台电脑上负责推理，安卓端可配对后操控电脑出图。
本产品定位偏向于面对配置较低或主流入门级电脑用户（如 8 GB 显存、16 GB 内存设备）。因此安装器预设下载优先提供低显存友好、画质接近完全体的量化/轻量模型组合（如 MOSS-Image SFT INT8 与 W4A8 文本编码器），避免高显存完全体权重在主流配置下显存溢出或严重卡顿；高配显卡（24 GB+ 显存、32 GB+ 内存）用户可按需自行获取完全体权重放入对应目录。

【配置要求】
本包采用 NVIDIA/CUDA 环境，要求 Windows 10/11 64 位。建议 NVIDIA 显卡显存 8 GB、内存 16 GB 及以上，使用 SSD；安装一份 SDXL 模型及环境，建议预留约 30 GB。
安装器下载选择页会按勾选项显示预计下载量和完成安装所需的可用磁盘空间，其中磁盘空间包含临时解包预留。

【如何启动】
双击 Launch SD Studio.vbs 或桌面快捷方式。安装完成页的“打开出图台”会打开同一安装实例。
安装器本身不内置 ComfyUI。首次全新安装时，安装器会自动联网下载官方 ComfyUI 便携运行环境（固定 SHA-256 校验，支持断点续传）及必要依赖；已有安装目录覆盖升级时会直接复用现有 ComfyUI，无需重新下载。模型权重仅按勾选项下载，无需个人 API 密钥。实际出图需要至少一个兼容底模。
打开安装目录的 comfyui/ComfyUI_windows_portable/ComfyUI/models，将 SDXL 底模放入 checkpoints，Anima 和 MOSS-Image 放入 diffusion_models，编码器放入 text_encoders，VAE 放入 vae，自备 LoRA 放入 loras，然后刷新模型列表。

【模型与高清放大】
预设模型：
- Illustrious XL v0.1 / NoobAI XL Epsilon 1.1（SDXL）：二次元底模，使用英文 Danbooru 标签，LoRA 生态最全，支持完整 ControlNet 与局部重绘。
- Pony Diffusion V6 XL（SDXL）：二次元/欧美卡通通用底模，常用 score_9 等质量前缀；暂不支持 Pony V7。
- Anima Base / Turbo（DiT）：轻量二次元底模，构图与人体稳定（Turbo 仅需 8–12 步）。
- MOSS-Image SFT INT8（DiT）：擅长风景、光影、自然语言与画面文字/海报；不支持现有 SDXL/Anima 的 ControlNet，宽高须为 16 的倍数。
  · 自动扩写：「生成选项 → MOSS 自动扩写」默认开启，支持中/日/英自然语言；加入「海报/排版/分镜」「ポスター/レイアウト」「poster/layout」等词会自动触发海报排版模式。

高清放大：
- 放大算法：4x_NMKD-Superscale-SP_178000_G（自然通用、低伪影）、R-ESRGAN 4x+（柔和写实/风景）、4x-UltraSharp（高频纹理/厚涂）、R-ESRGAN 4x+ Anime6B（硬边平涂动漫）、Lanczos/Nearest（传统插值）。
- 细节补正：「图库 → 高清重绘」中「细节补正强度」为 0% 时仅纯超分放大；调至 20%–35% 会在放大后由扩散模型自动分块补正细节。生成时也可在「生成选项」开启出图高清放大（Hires Fix）。

【主要功能】
1. 首次出图：打开出图台，点击「启动后端」，在「模型与 LoRA」选择底模，输入提示词后点击「生成」。
2. 参考图与修补：「参考」页可添加景深、姿势、边缘或线稿控制（取决于底模与权重）；「局部重绘」可用蒙版修补指定区域。
3. 自建工作流：从「维护」打开 ComfyUI 页面可编辑独立工作流，使用 SaveImage 保存的结果可在刷新图库时导入。
4. 安卓配对：安装本压缩包内的 APK（要求 Android 10+），在电脑端打开「维护 → 手机配对」开启手机通道，按提示输入配对码；手机出图由电脑执行，电脑须保持开机且网络可达。

【使用前注意】
更新或清理数据前，先备份重要图片、自定义词库和设置。不要自行替换运行环境或单独升级其依赖。
后端使用 ComfyUI。已有 Beta 1 安装的 A1111 模型保存在原 backend/models 目录，可按需导入 ComfyUI。

【卸载与问题反馈】
运行本目录中的 Uninstall.exe。本体卸载与数据清理分开，未勾选的数据及安装目录外的下载保留。卸载无需联网，不会中断运行或排队的生图任务。
在 https://github.com/rakkakiyuu/sd-studio-open/issues 提交反馈，附版本、Windows 和显卡驱动版本、复现步骤、预期与实际结果及故障时间。安卓问题另附系统和 APK 版本，出图问题可附任务 ID 和底模名。
安装或卸载看 installer/logs，启动看 client/data/logs 下的 startup.log、launcher.log 或 client.err.log，出图看同目录的 comfyui.log、guard.log 或 generation-audit.jsonl。若无日志，附错误原文或截图。
公开提交前，只摘取故障前后的相关日志，去掉密钥、配对码、个人路径、提示词及其他隐私信息。
电脑端可在设置里点击「导出日志」下载诊断 ZIP，分享前请检查内容。
第三方许可见 Licenses，用户协议见 Release-Notice.zh.txt；模型须遵守各自许可。
