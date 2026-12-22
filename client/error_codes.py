"""Structured error-code and parameter extraction that auto-fills error_code and optional error_params in backend JSON responses while preserving error and reason text for old clients and enabling precise Chinese, Japanese, and English UI rendering."""

from __future__ import annotations

import re
from typing import Any

# (error_code, compiled_regex_or_exact_str)
# Exact matches first, then regex order, extracting named capture groups as error_params.
EXACT_CODES: dict[str, str] = {
    # server.py common helpers, permissions, and paths.
    "缺少模型名称": "ERR_MODEL_NAME_MISSING",
    "不支持的模型参数操作": "ERR_MODEL_PRESET_OP_UNSUPPORTED",
    "文件不存在": "ERR_FILE_NOT_FOUND",
    "非法路径": "ERR_INVALID_PATH",
    "分发目录里没有这个文件": "ERR_DIST_FILE_MISSING",
    "首页读不出来了": "ERR_INDEX_UNREADABLE",
    "配对只能在电脑本机上操作（这个页面不要在手机上开）。": "ERR_PAIR_LOCAL_ONLY",
    "这台设备还没配对（或已被撤销）。": "ERR_DEVICE_UNPAIRED",
    "请在电脑本机导出日志": "ERR_EXPORT_LOGS_LOCAL_ONLY",
    "请在电脑本机打开 ComfyUI": "ERR_OPEN_COMFY_LOCAL_ONLY",
    "当前后端不是 ComfyUI": "ERR_BACKEND_NOT_COMFY",
    "这张参考图不在了": "ERR_REF_IMAGE_MISSING",
    "封面暂时无法加载": "ERR_COVER_LOAD_FAILED",
    "仅电脑本机可保存网页语言": "ERR_WEB_LANG_LOCAL_ONLY",
    "无效的网页语言": "ERR_WEB_LANG_INVALID",
    "选择的目录不是可用的 SD 后端": "ERR_INVALID_BACKEND_DIR",
    "没填更新地址": "ERR_UPDATE_URL_EMPTY",
    "没有填更新地址": "ERR_UPDATE_URL_EMPTY",
    "原始封面不可用，请重新选择封面保存原图": "ERR_ORIGINAL_COVER_UNAVAILABLE",
    "这个 LoRA 还没设封面": "ERR_LORA_NO_COVER",
    "这个底模还没有封面": "ERR_MODEL_NO_COVER",
    "图不存在": "ERR_IMAGE_NOT_FOUND",
    "没有选中任何图片": "ERR_NO_IMAGES_SELECTED",
    "设置补丁必须是对象": "ERR_SETTINGS_PATCH_INVALID",
    "此请求号已用于不同的生成参数，请重新提交": "ERR_SUBMISSION_ID_CONFLICT",
    "种子超出支持范围，无法分配连续种子": "ERR_SEED_OUT_OF_RANGE",
    # engine.py / a1111.py / comfy_*.py
    "客户端正在退出": "ERR_CLIENT_EXITING",
    "后端已经在运行": "ERR_BACKEND_ALREADY_RUNNING",
    "后端启动中…": "ERR_BACKEND_STARTING",
    "A1111 仍在运行，关闭后再启动 ComfyUI": "ERR_A1111_STILL_RUNNING",
    "ComfyUI 监听端口已被占用": "ERR_COMFY_PORT_IN_USE",
    "资源安全检查失败": "ERR_RESOURCE_SAFETY_FAILED",
    "ComfyUI 没有保留已加载底模的轻量缓存回收接口": "ERR_COMFY_NO_LIGHT_CLEANUP",
    "远端后端不允许本机维护扩展调用": "ERR_REMOTE_NO_MAINTENANCE",
    "后端未启用同名 LoRA 独立加载，请更新维护扩展并重启后端": "ERR_LORA_STACK_UNSUPPORTED",
    "后端没有返回 LoRA 独立加载证据，拒绝把结果记为叠加成功": "ERR_LORA_STACK_NO_EVIDENCE",
    "实际加载的 LoRA 份数或独立权重与请求不一致": "ERR_LORA_STACK_MISMATCH",
    "装好了扩展，但 models\\ControlNet 里没有控制模型": "ERR_CONTROLNET_NO_MODELS",
    "ComfyUI 尚未迁移所选姿势预处理器": "ERR_COMFY_POSE_PREPROCESSOR_UNSUPPORTED",
    "ComfyUI 未按预期登记输入图": "ERR_COMFY_INPUT_NOT_REGISTERED",
    "取消任务必须指定 ComfyUI 任务 ID": "ERR_COMFY_CANCEL_NO_ID",
    "ComfyUI 任务已取消": "ERR_COMFY_CANCELLED",
    "ComfyUI 未返回预期的单张输出图": "ERR_COMFY_NO_OUTPUT",
    "ComfyUI 未返回预期的文本输出": "ERR_COMFY_TEXT_NO_OUTPUT",
    "ComfyUI 任务未登记": "ERR_COMFY_JOB_UNREGISTERED",
    "ComfyUI 请求必须由出图台逐张排队": "ERR_COMFY_SINGLE_QUEUE_ONLY",
    "缺少 Qwen3.5 文本编码器": "ERR_MOSS_TEXT_ENCODER_REQUIRED",
    "提示词为空，无法扩写": "ERR_MOSS_EXPAND_PROMPT_EMPTY",
    "ComfyUI 姿势预处理环境尚未配置": "ERR_COMFY_POSE_ENV_MISSING",
    "所选自动细化模型尚未配置": "ERR_ADETAILER_MODEL_UNCONFIGURED",
    "蒙版没有选中任何像素": "ERR_MASK_EMPTY",
    "已有出图台任务正在调用 ComfyUI": "ERR_COMFY_BUSY",
    "生成尺寸必须为正数且能被 8 整除": "ERR_DIMENSION_DIV8",
    "图生图需要底图和大于 0、不超过 1 的重绘幅度": "ERR_I2I_INVALID_PARAMS",
    "提交前必须确定种子": "ERR_SEED_REQUIRED",
    "ControlNet 强度或介入范围不合法": "ERR_CONTROLNET_RANGE_INVALID",
    "高清修复的目标尺寸必须为正数且能被 8 整除": "ERR_HIRES_DIMENSION_DIV8",
    "高清修复需要正步数和大于 0、不超过 1 的重绘幅度": "ERR_HIRES_INVALID_PARAMS",
    "放大目标尺寸必须为正数": "ERR_UPSCALE_DIMENSION_INVALID",
    "MOSS-Image 需要文本编码器和 VAE": "ERR_MOSS_ASSETS_REQUIRED",
    "MOSS-Image 工作流不支持现有 ControlNet 控制": "ERR_MOSS_NO_CONTROLNET",
    "Anima 每次支持一个 ControlNet 控制": "ERR_ANIMA_SINGLE_CONTROLNET",
    "所选控制模型不兼容 Anima": "ERR_CONTROLNET_ANIMA_INCOMPATIBLE",
    "此 ControlNet 预处理器尚未迁移；可使用已处理的控制图": "ERR_CONTROLNET_PREPROC_UNSUPPORTED",
    "此 ControlNet 控制模式尚未迁移": "ERR_CONTROLNET_CTRLMODE_UNSUPPORTED",
    "ComfyUI 深度预处理环境尚未配置": "ERR_COMFY_DEPTH_ENV_MISSING",
    "ComfyUI 需要明确选择底模": "ERR_COMFY_MODEL_REQUIRED",
    "ComfyUI 迁移模式尚未支持自定义 Clip skip": "ERR_COMFY_CLIP_SKIP_UNSUPPORTED",
    "遮罩填充模式不合法": "ERR_MASK_FILL_INVALID",
    "底图太小，无法编码": "ERR_BASE_IMAGE_TOO_SMALL",
    "GFPGAN 后处理尚未迁移": "ERR_GFPGAN_UNSUPPORTED",
    "CodeFormer 修复权重尚未安装": "ERR_CODEFORMER_WEIGHT_MISSING",
    "后端没在运行，先点「启动后端」": "ERR_BACKEND_NOT_RUNNING",
    "提示词是空的": "ERR_PROMPT_EMPTY",
    "提示词是空的（图生图也要写「想画成什么」）": "ERR_PROMPT_EMPTY_I2I",
    "提示词是空的（写「涂过的地方要画成什么」）": "ERR_PROMPT_EMPTY_INPAINT",
    "先涂抹要改的地方（蒙版是空的）": "ERR_MASK_NOT_DRAWN",
    "蒙版文件名不对": "ERR_MASK_FILENAME_INVALID",
    "请先安装可用的出图底模": "ERR_NO_CHECKPOINT_INSTALLED",
    "请选择一张参考图": "ERR_REF_IMAGE_REQUIRED",
    "参考图参数必须是对象": "ERR_REF_PARAMS_INVALID",
    "参考图文件名无效": "ERR_REF_FILENAME_INVALID",
    "生成参数必须是对象": "ERR_GEN_PARAMS_NOT_OBJECT",
    "需要安装面部检测模型": "ERR_FACE_MODEL_REQUIRED",
    "需要安装手部检测模型": "ERR_HAND_MODEL_REQUIRED",
    "需要安装对应的 ControlNet 模型和预处理权重": "ERR_CONTROLNET_WEIGHTS_REQUIRED",
    "已选择参考图，但 ControlNet 当前不可用": "ERR_CONTROLNET_UNAVAILABLE",
    "无法唯一确定适合此控制类型的 ControlNet 模型，请明确选择模型": "ERR_CONTROLNET_MODEL_AMBIGUOUS",
    "缺少可确认的 Civitai 底模类别": "ERR_MODEL_FAMILY_UNCONFIRMED",
    "LoRA 必须是对象列表": "ERR_LORA_LIST_INVALID",
    "LoRA 名称不能为空": "ERR_LORA_NAME_EMPTY",
    "缺少 LoRA 名称": "ERR_LORA_NAME_EMPTY",
    "LoRA 已不在本地，请刷新资源": "ERR_LORA_GONE_REFRESH",
    "没找到这个 LoRA 的文件（可能已经被删了）": "ERR_LORA_FILE_MISSING",
    "该底模正在当前生成任务中使用，请等待任务结束后再删除": "ERR_MODEL_IN_USE",
    "该 LoRA 正在当前生成任务中使用，请等待任务结束后再删除": "ERR_LORA_IN_USE",
    "衣装组标识缺失或重复，请重新打开编辑窗口": "ERR_LORA_GROUP_ID_INVALID",
    "请求含多份同名 LoRA，但本页叠加开关已关闭，请刷新页面后重试": "ERR_LORA_STACK_DISABLED",
    "没读出姿势：图里没有能认出来的人体。": "ERR_POSE_NO_PERSON",
    "这台机器的 ControlNet 里没有 openpose 预处理器": "ERR_POSE_NO_PREPROCESSOR",
    "ComfyUI 工作区端口不能与出图后端相同": "ERR_COMFY_WORKSPACE_PORT_CONFLICT",
    "独立 ComfyUI 工作区未就绪，请查看工作区日志": "ERR_COMFY_WORKSPACE_NOT_READY",
    "需要安装放大模型": "ERR_UPSCALER_REQUIRED",
    "需要安装 CodeFormer 权重": "ERR_CODEFORMER_WEIGHT_MISSING",
    "无效的模型负面提示词": "ERR_MODEL_NEGATIVE_INVALID",
    "本机未找到此模型": "ERR_MODEL_NOT_FOUND_LOCAL",
    "在线搜索来源只能是 civitai.com 或 civitai.red": "ERR_ONLINE_SOURCE_INVALID",
    "目录未返回有效结果": "ERR_CATALOG_INVALID_RESPONSE",
    "封面请求较多，请稍后重试": "ERR_COVER_BUSY",
    "封面跳转次数过多": "ERR_COVER_TOO_MANY_REDIRECTS",
    "正在停旧的后端…": "ERR_ENGINE_STOPPING_OLD",
    "后端正在重启": "ERR_ENGINE_RESTARTING",
    "重启没成功": "ERR_ENGINE_RESTART_FAILED",
    "监听端口的 ComfyUI 由外部启动": "ERR_ENGINE_EXTERNAL_COMFY",
    "后端生命周期操作进行中": "ERR_ENGINE_LIFECYCLE_BUSY",
    "已停止内存保护触发的本机后端；队列保持暂停": "ERR_ENGINE_MEM_GUARD_STOPPED",
    "后端进程起来了但一直没就绪，看看 data\\logs\\webui.log": "ERR_ENGINE_NOT_READY_LOG",
    "待执行任务继续，失败任务不自动重试": "ERR_JOBS_RESUMED_NO_AUTORETRY",
    "请在电脑本机退出出图台": "ERR_QUIT_LOCAL_ONLY",
    "缩略图不可用": "ERR_THUMB_UNAVAILABLE",
    "这张图的原文件已经不在了": "ERR_ORIG_FILE_MISSING",
    "选中的图都不在了": "ERR_SELECTED_IMAGES_GONE",
    "不能打开这个目录": "ERR_DIR_OPEN_FORBIDDEN",
    "ControlNet 开始介入不能晚于结束介入": "ERR_CONTROLNET_STEP_ORDER",
    "下载源限流或下载中，暂缓头探测": "ERR_DOWNLOAD_RATE_LIMITED",
    "正在检查其他版本，请稍后重试": "ERR_DOWNLOAD_CHECKING_OTHER",
    "下载临时文件仍被占用，释放文件后再删除任务": "ERR_DOWNLOAD_TEMP_IN_USE",
    # jobs.py / guard.py / backend_recovery.py / generation_safety.py
    "图库里找不到待放大的原图": "ERR_UPSCALE_SOURCE_MISSING",
    "后端未就绪，请启动后端后使用原种子重试": "ERR_BACKEND_NOT_READY_RETRY",
    "未找到原任务快照": "ERR_JOB_SNAPSHOT_MISSING",
    "GetSystemPowerStatus 失败": "ERR_POWER_STATUS_FAILED",
    "电池状态未知": "ERR_BATTERY_STATUS_UNKNOWN",
    "剩余电量未知": "ERR_BATTERY_LEVEL_UNKNOWN",
    "尺寸必须是整数": "ERR_DIMENSION_NOT_INT",
    "hires 必须是参数对象": "ERR_HIRES_NOT_OBJECT",
    "LoRA 权重必须是有限数值": "ERR_LORA_WEIGHT_INVALID",
    "模型参数必须是对象": "ERR_MODEL_PRESET_NOT_OBJECT",
    "CFG 必须是数字": "ERR_CFG_NOT_NUMBER",
    "CFG 必须在 0～30 之间": "ERR_CFG_OUT_OF_RANGE",
    "轻量清理冷却中": "ERR_LIGHT_CLEANUP_COOLDOWN",
    "远端后端不自动重启": "ERR_REMOTE_NO_AUTO_RESTART",
    "后端不可达，不执行自动重启": "ERR_BACKEND_UNREACHABLE_NO_RESTART",
    "无法确认后端空闲": "ERR_BACKEND_IDLE_UNKNOWN",
    "后端正在出图": "ERR_BACKEND_GENERATING",
    "后端维护锁被占用，不执行重启": "ERR_BACKEND_MAINTENANCE_LOCKED",
    "轻量回收生效": "ERR_LIGHT_CLEANUP_OK",
    "轻量回收未生效，且不满足有界重启条件": "ERR_LIGHT_CLEANUP_INEFFECTIVE",
    "回收后后端已忙，不执行重启": "ERR_BACKEND_BUSY_AFTER_CLEANUP",
    "后端不支持 unload-checkpoint": "ERR_UNLOAD_UNSUPPORTED",
    "本客户端正在跑图": "ERR_CLIENT_GENERATING",
    "后端没在跑": "ERR_BACKEND_STOPPED",
    # pairing.py
    "名单里没有这台设备。": "ERR_PAIR_DEVICE_NOT_FOUND",
    "配对码不对或者已经过期了 —— 回电脑上重新生成一个。": "ERR_PAIR_CODE_EXPIRED",
    "配对码试错次数用完了，回电脑上重新生成一个。": "ERR_PAIR_CODE_EXHAUSTED",
    "请求里既没有 CSR 也没有公钥，配对不了。": "ERR_PAIR_MISSING_KEY",
    "这张证书被撤销过，重新在手机上生成一对新密钥再配对。": "ERR_PAIR_CERT_REVOKED",
    # resources.py / online_catalog.py / update.py
    "找不到唯一的本地底模文件": "ERR_MODEL_FILE_NOT_UNIQUE",
    "底模文件不在允许的后端模型目录": "ERR_MODEL_DIR_NOT_ALLOWED",
    "LoRA 名字是空的": "ERR_LORA_NAME_EMPTY",
    "不支持的封面图片格式": "ERR_COVER_FORMAT_UNSUPPORTED",
    "标签必须是字符串": "ERR_TAG_NOT_STRING",
    "标签得是字符串或字符串数组": "ERR_TAGS_INVALID_TYPE",
    "原始触发词数组里必须都是字符串": "ERR_TRIGGERS_NOT_STRING",
    "原始触发词得是字符串或字符串数组": "ERR_TRIGGERS_INVALID_TYPE",
    "封面跳转地址不可用": "ERR_COVER_REDIRECT_INVALID",
    "封面地址无效": "ERR_COVER_URL_INVALID",
    "封面请求等待超时": "ERR_COVER_TIMEOUT",
    "封面未返回可用图片": "ERR_COVER_NOT_IMAGE",
    "封面尺寸过大": "ERR_COVER_TOO_LARGE",
    "翻页条件已变化，请重新搜索": "ERR_CATALOG_CURSOR_STALE",
    "不支持的模型类型": "ERR_MODEL_TYPE_UNSUPPORTED",
    "manifest 不是 JSON 对象": "ERR_MANIFEST_NOT_OBJECT",
    "manifest 里没有 version 字段，这是个给客户端用的发布清单吗？": "ERR_MANIFEST_NO_VERSION",
}

REGEX_CODES: list[tuple[str, re.Pattern[str]]] = [
    ("ERR_BATTERY_LOW", re.compile(r"^电脑未充电且剩余电量 (?P<percent>\d+)%，低于20%，已禁止出图；请接通电源或充电至20%后重试$")),
    ("ERR_BATTERY_CHECK_FAILED", re.compile(r"^无法确认电脑剩余电量，已禁止出图：(?P<detail>.+)$")),
    ("ERR_PAIR_CODE_WRONG", re.compile(r"^配对码不对，还能试 (?P<left>\d+) 次。$")),
    ("ERR_ALREADY_LATEST", re.compile(r"^已经是最新版本（v(?P<version>[^）]+)）$")),
    ("ERR_PORT_IN_USE", re.compile(r"^端口 (?P<port>\d+) 被别的程序占着，没启动$")),
    ("ERR_MOBILE_PORT_FAILED", re.compile(r"^端口 (?P<port>\d+) 起不来：(?P<detail>.+)$")),
    ("ERR_NO_BACKEND_FOUND", re.compile(r"^没找到 SD 后端。(?P<detail>.*)$")),
    ("ERR_BACKEND_NO_PYTHON", re.compile(r"^找到了后端目录 (?P<dir>.+?)，但里面没有可用的 python$")),
    ("ERR_BACKEND_TEMP_UNWRITABLE", re.compile(r"^后端临时目录不可写：(?P<detail>.+)$")),
    ("ERR_BACKEND_CACHE_UNWRITABLE", re.compile(r"^后端缓存数据库不可写：(?P<detail>.+)$")),
    ("ERR_COMFY_REQUEST_FAILED", re.compile(r"^ComfyUI 请求失败：(?P<detail>.+)$")),
    ("ERR_COMFY_GEN_FAILED", re.compile(r"^ComfyUI 生成失败：(?P<detail>.+)$", re.S)),
    ("ERR_COMFY_TEXT_GEN_FAILED", re.compile(r"^ComfyUI 文本生成失败：(?P<detail>.+)$", re.S)),
    ("ERR_COMFY_HTTP_ERROR", re.compile(r"^ComfyUI HTTP (?P<code>\d+): (?P<detail>.+)$", re.S)),
    ("ERR_COMFY_TIMEOUT", re.compile(r"^等待 ComfyUI 任务超时：(?P<detail>.+)$")),
    ("ERR_COMFY_TEXT_TIMEOUT", re.compile(r"^等待 ComfyUI 文本生成超时：(?P<detail>.+)$")),
    ("ERR_MOSS_TEXT_ENCODER_MISSING", re.compile(r"^未找到 Qwen3\.5 文本编码器（需要安装 (?P<files>.+)）$")),
    ("ERR_COMFY_RESOURCE_TYPE", re.compile(r"^ComfyUI 资源字段类型不兼容：(?P<detail>.+)$")),
    ("ERR_COMFY_RESOURCE_UNREADABLE", re.compile(r"^无法读取 ComfyUI 资源：(?P<detail>.+)$")),
    ("ERR_COMFY_STEP_FAILED", re.compile(r"^ComfyUI (?P<name>.+?)失败：(?P<detail>.+)$", re.S)),
    ("ERR_COMFY_WORKFLOW_INVALID", re.compile(r"^工作流未通过验证：(?P<detail>.+)$", re.S)),
    ("ERR_COMFY_MISSING_RESOURCE", re.compile(r"^ComfyUI 缺少资源或名字不唯一：(?P<name>.+)$")),
    ("ERR_COMFY_LORA_MISSING", re.compile(r"^ComfyUI 找不到或无法唯一识别 LoRA：(?P<name>.+)$")),
    ("ERR_COMFY_PREPROC_ENV_MISSING", re.compile(r"^ComfyUI 预处理环境尚未配置：(?P<module>.+)$")),
    ("ERR_COMFY_UNSUPPORTED_EXT", re.compile(r"^ComfyUI 尚未迁移这些扩展：(?P<detail>.+)$")),
    ("ERR_CODEFORMER_FAILED", re.compile(r"^CodeFormer 修复失败：(?P<detail>.+)$")),
    ("ERR_DIMENSION_ALIGN", re.compile(r"^生成尺寸必须为正数且能被 (?P<alignment>\d+) 整除$")),
    ("ERR_HIRES_DIMENSION_ALIGN", re.compile(r"^高清修复的目标尺寸必须为正数且能被 (?P<alignment>\d+) 整除$")),
    ("ERR_LORA_INCOMPATIBLE", re.compile(r"^LoRA「(?P<name>.+)」为 (?P<lora_family>.+)，与底模 (?P<model_family>.+) 不兼容$")),
    ("ERR_LORA_NOT_IN_LIST", re.compile(r"^LoRA「(?P<name>.+)」不在当前本地资源列表，请刷新资源后重新选择$")),
    ("ERR_LORA_NOT_SYNCED", re.compile(r"^LoRA「(?P<name>.+)」尚未导入后端目录，请先同步资源$")),
    ("ERR_MODEL_NOT_FOUND", re.compile(r"^底模「(?P<model>.+)」当前不存在，请刷新资源后重新选择$")),
    ("ERR_MODEL_UNSUPPORTED", re.compile(r"^当前 ComfyUI 工作流不支持 (?P<model>.+) 模型$")),
    ("ERR_MODEL_MISSING_ASSETS", re.compile(r"^(?P<model>.+?) 缺少 (?P<files>.+)$")),
    ("ERR_WORKFLOW_NO_CONTROLNET", re.compile(r"^(?P<workflow>.+?) 工作流不支持 ControlNet；请关闭参考图控制或切换到 SDXL 模型$")),
    ("ERR_BACKEND_OPTION_MISSING", re.compile(r"^(?P<label>.+?)「(?P<value>.+)」后端未提供，请刷新资源$")),
    ("ERR_CONTROLNET_MODEL_MISSING", re.compile(r"^ControlNet 模型「(?P<model>.+)」后端未提供$")),
    ("ERR_COMFY_WORKSPACE_PORT_IN_USE", re.compile(r"^ComfyUI 工作区端口 (?P<port>\d+) 已被占用$")),
    ("ERR_COMFY_PORTABLE_MISSING", re.compile(r"^未找到 ComfyUI 便携版：(?P<root>.+)$")),
    ("ERR_GALLERY_IMAGE_MISSING", re.compile(r"^图库里找不到 #(?P<id>\d+)$")),
    ("ERR_BASE_IMAGE_GONE", re.compile(r"^底图已经不在了：(?P<path>.+)$")),
    ("ERR_MASK_IMAGE_GONE", re.compile(r"^蒙版已经不在了：(?P<path>.+)$")),
    ("ERR_BASE_IMAGE_UNREADABLE", re.compile(r"^底图读不出来：(?P<detail>.+)$")),
    ("ERR_ORIG_IMAGE_GONE", re.compile(r"^原图已经不在：(?P<path>.+)$")),
    ("ERR_GROUP_NAME_DUPLICATE", re.compile(r"^组名重复：(?P<name>.+)$")),
    ("ERR_REPARSE_FAILED", re.compile(r"^重新分流失败：(?P<detail>.+)$")),
    ("ERR_COVER_GEN_FAILED", re.compile(r"^封面生成失败：(?P<detail>.+)$")),
    ("ERR_GPU_MUTEX_FAILED", re.compile(r"^无法创建 GPU 互斥（WinError (?P<error>.+)），已停止派发$")),
    ("ERR_ADETAILER_WEIGHT_MISSING", re.compile(r"^未安装自动细化检测权重：(?P<model>.+)$")),
    ("ERR_ADETAILER_DETECT_FAILED", re.compile(r"^自动细化检测失败：(?P<detail>.+)$")),
    ("ERR_CONTROLNET_MODE_UNSUPPORTED", re.compile(r"^尚未迁移 ControlNet 缩放模式：(?P<mode>.+)$")),
    ("ERR_CONTROLNET_NOT_READY", re.compile(r"^ControlNet 扩展没就绪：(?P<detail>.+)$")),
    ("ERR_UNKNOWN_ARCH", re.compile(r"^未知模型架构：(?P<arch>.+)$")),
    ("ERR_UNKNOWN_GEN_KIND", re.compile(r"^未知生成类型：(?P<kind>.+)$")),
    ("ERR_UNKNOWN_JOB_KIND", re.compile(r"^未知任务类型：(?P<kind>.+)$")),
    ("ERR_JOB_ALREADY_STATUS", re.compile(r"^任务已经 (?P<status>.+) 了$")),
    ("ERR_REF_IMAGE_GONE", re.compile(r"^ControlNet 参考图已不存在：(?P<id>.+)$")),
    ("ERR_GUARD_CRITICAL_TEMP", re.compile(r"^临界温度 (?P<temp>[\d.]+)°C（立即停止线 (?P<critical>[\d.]+)°C）$")),
    ("ERR_MEMORY_RECOVERY_COOLDOWN", re.compile(r"^内存恢复冷却中，还需 (?P<seconds>\d+) 秒$")),
    ("ERR_UPDATE_CHECK_FAILED", re.compile(r"^检查更新出错：(?P<detail>.+)$")),
    ("ERR_UPDATE_HTTP_ERROR", re.compile(r"^更新地址打不开（HTTP (?P<code>\d+)）：(?P<url>.+)$")),
    ("ERR_UPDATE_CONNECT_FAILED", re.compile(r"^更新地址连不上：(?P<detail>.+)$")),
    ("ERR_MANIFEST_WRONG_KIND", re.compile(r"^这个 manifest 是给 (?P<kind>.+) 用的，不是客户端$")),
    ("ERR_MANIFEST_INVALID_JSON", re.compile(r"^manifest 不是合法的 JSON：(?P<detail>.+)$")),
    ("ERR_MANIFEST_NOT_FOUND", re.compile(r"^找不到 manifest：(?P<path>.+)$")),
    ("ERR_MANIFEST_UNREADABLE", re.compile(r"^manifest 读不出来：(?P<detail>.+)$")),
    ("ERR_IMPORT_FAILED", re.compile(r"^导入失败：(?P<detail>.+)$")),
    ("ERR_PARAM_RANGE", re.compile(r"^(?P<name>.+) 必须是 (?P<low>[^～]+)～(?P<high>.+) 的有限数字$")),
    ("ERR_PARAM_FINITE", re.compile(r"^(?P<name>.+) 必须是有限数字$")),
    ("ERR_PARAM_INT_MULTIPLE", re.compile(r"^(?P<name>.+) 必须是 (?P<min>\d+)～(?P<max>\d+) 之间、且能被 (?P<multiple>\d+) 整除的整数$")),
    ("ERR_PARAM_INT", re.compile(r"^(?P<name>.+) 必须是整数$")),
    ("ERR_PARAM_REQUIRED_LEN", re.compile(r"^(?P<label>.+)不能为空，且不能超过 120 个字符$")),
    ("ERR_GROUP_NOT_OBJECT", re.compile(r"^第 (?P<index>\d+) 组得是对象$")),
    ("ERR_GROUP_NAME_NOT_STR", re.compile(r"^第 (?P<index>\d+) 组的组名必须是字符串$")),
    ("ERR_GROUP_NAME_MISSING", re.compile(r"^第 (?P<index>\d+) 组缺少组名$")),
    ("ERR_GROUP_PROMPTS_INVALID", re.compile(r"^组「(?P<name>.+)」的提示词得是字符串或数组$")),
    ("ERR_SETTINGS_INVALID_BACKEND", re.compile(r"^settings\.json 里填的 webui_dir 不是有效的 SD 环境：(?P<path>.+)$")),
    ("ERR_RECOVERY_CHECK_FAILED", re.compile(r"^恢复检查失败：(?P<detail>.+)$")),
    ("ERR_A1111_CONNECT_FAILED", re.compile(r"^连不上 A1111（(?P<detail>.+)）$")),
    ("ERR_ENGINE_RESTART_ERROR", re.compile(r"^重启时出错：(?P<detail>.+)$")),
    ("ERR_JOB_IMAGE_INCOMPLETE", re.compile(r"^第 (?P<index>\d+) 张未完整保存，可使用原种子重试$")),
    ("ERR_SERVER_ERROR", re.compile(r"^服务端异常：(?P<detail>.+)$", re.S)),
    ("ERR_A1111_ERROR", re.compile(r"^A1111 出错：(?P<detail>.+)$", re.S)),
    ("ERR_FAVORITE_SAVE_FAILED", re.compile(r"^保存收藏状态失败：(?P<detail>.+)$")),
    ("ERR_BATCH_LIMIT_EXCEEDED", re.compile(r"^每次最多处理 (?P<limit>\d+) 张图片，请分批重试$")),
    ("ERR_EXPLORER_OPEN_FAILED", re.compile(r"^打不开资源管理器：(?P<detail>.+)$")),
    ("ERR_COMFY_TARGET_EXISTS", re.compile(r"^ComfyUI 目标目录已有同名文件：(?P<path>.+)$")),
]


def classify_error(message: Any) -> tuple[str, dict[str, str]]:
    """Extract a normalized error_code and error_params from backend messages, returning an empty string and empty dict when unmatched."""
    text = str(message or "").strip()
    if not text:
        return "", {}
    exact = EXACT_CODES.get(text)
    if exact:
        return exact, {}
    for code, pattern in REGEX_CODES:
        match = pattern.match(text)
        if match:
            params = {k: str(v) for k, v in match.groupdict().items() if v is not None}
            return code, params
    return "", {}


def attach_error_code(obj: dict[str, Any], *text_keys: str) -> dict[str, Any]:
    """Non-destructively add error_code and error_params to a dictionary containing an error message."""
    if obj.get("error_code"):
        return obj
    for key in text_keys:
        value = obj.get(key)
        if isinstance(value, str) and value.strip():
            code, params = classify_error(value)
            if code:
                enriched = dict(obj)
                enriched["error_code"] = code
                if params:
                    enriched["error_params"] = params
                return enriched
    return obj


def enrich_payload(data: Any, status_code: int = 200) -> Any:
    """Add structured error codes centrally in server.py _json() output while keeping all existing fields compatible."""
    if not isinstance(data, dict):
        return data
    out = data
    if status_code >= 400 or data.get("ok") is False or data.get("error") or data.get("reason"):
        out = attach_error_code(out, "error", "reason", "message")
    # Also fill in nested queue, guard, and import reasons in /api/status plus failed tasks in /api/jobs.
    for nested_key in ("queue", "guard", "import", "job"):
        nested = out.get(nested_key)
        if isinstance(nested, dict) and (nested.get("reason") or nested.get("error") or nested.get("message")):
            patched = attach_error_code(nested, "error", "reason", "message")
            if patched is not nested:
                if out is data:
                    out = dict(data)
                out[nested_key] = patched
    jobs_list = out.get("jobs")
    if isinstance(jobs_list, list):
        patched_jobs = None
        for idx, item in enumerate(jobs_list):
            if isinstance(item, dict) and (item.get("error") or item.get("reason")):
                patched = attach_error_code(item, "error", "reason")
                if patched is not item:
                    if patched_jobs is None:
                        patched_jobs = list(jobs_list)
                    patched_jobs[idx] = patched
        if patched_jobs is not None:
            if out is data:
                out = dict(data)
            out["jobs"] = patched_jobs
    return out
