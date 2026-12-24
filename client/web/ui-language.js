/* UI strings are separate from prompts, model names, catalogs, and other data. */
(function () {
  "use strict";
  const root = document.documentElement;
  const shell = window.SDShell;
  const android = root.classList.contains("local-shell");
  const storageKey = "sd-ui-language";
  const desktopStore = !android && root.hasAttribute("data-web-language");
  const choices = {ja: "日本語", zh: "中文", en: "English"};
  const words = new Map(`
未知架构|不明なアーキテクチャ|Unknown architecture
品质标签|品質タグ|Quality tags
后端目录|バックエンドフォルダー|Backend folder
停掉当前 SD 后端再重新拉起来|現在の SD バックエンドを停止して再起動します|Stop and restart the current SD backend
返回编辑|編集に戻る|Back to editor
重试加载|再読み込み|Retry loading
服务端没有返回新图片，请重试|サーバーから新しい画像が返されませんでした。再試行してください|The server returned no new images. Please retry
读文件失败|ファイルの読み込みに失敗しました|Failed to read file
这张图读不出来|この画像を読み込めません|Could not read this image
已切换电脑后端，请重新选择底图。|PC バックエンドを切り替えました。元画像を再選択してください。|Switched PC backend. Please reselect the base image.
底图参数读取失败|元画像のパラメーターを読み込めませんでした|Failed to read base image parameters
底图没有透明像素：出图就是普通图片|元画像に透過ピクセルはありません。通常の画像として生成されます|Base image has no transparency; output will be a standard image
涂抹要改的地方，写一句提示词，然后开始重绘。|修正したい箇所を塗りつぶし、プロンプトを入力して再描画を開始してください。|Paint the area to edit, enter a prompt, then start inpainting.
选择重绘参考图|部分修正の元画像を選択|Select base image for inpainting
蒙版导出失败|マスクの書き出しに失敗しました|Failed to export mask
蒙版读不出来|マスクを読み込めません|Could not read mask
蒙版上传失败|マスクのアップロードに失敗しました|Failed to upload mask
已提交，队列跑完就进图库。|送信しました。完了後にギャラリーへ追加されます。|Submitted. It will appear in the gallery once completed.
请求已取消|リクエストはキャンセルされました|Request cancelled
请求超时，草稿已保存在手机|リクエストがタイムアウトしました。下書きはスマホに保存されています|Request timed out. Your draft is saved on this phone
保存中…|保存中…|Saving…
选择|選択|Select
返回工具|ツールに戻る|Back to tools
竖 2:3|縦 2:3|Portrait 2:3
横 3:2|横 3:2|Landscape 3:2
方 1:1|正方形 1:1|Square 1:1
竖 3:4|縦 3:4|Portrait 3:4
横 4:3|横 4:3|Landscape 4:3
拖动：整体|ドラッグ：全体|Drag: whole figure
先点一下要复制的人|複製する人物をタップしてください|Select a figure to duplicate first
先点一下要删的人|削除する人物をタップしてください|Select a figure to delete first
先点一下要改的人|編集する人物をタップしてください|Select a figure to edit first
先点一下要镜像的人|反転する人物をタップしてください|Select a figure to mirror first
先点一下要旋转的人|回転する人物をタップしてください|Select a figure to rotate first
先点一下要缩放的人|拡大・縮小する人物をタップしてください|Select a figure to scale first
正在让 ControlNet 读姿势…（第一次可能要十几秒）|ControlNet でポーズを検出中…（初回は十数秒かかることがあります）|Detecting pose with ControlNet… (first run may take 10–20s)
直接拖关节改，或者「发送到出图台」用这张姿势。|関節をドラッグして調整するか、「SD Studio に送る」でこのポーズを使えます。|Drag joints to adjust, or send this pose to SD Studio.
画布上还没有人|キャンバスに人物がいません|No figures on the canvas yet
正在传到出图台…|SD Studio に送信中…|Sending to SD Studio…
发送失败：出图台的参考图模块没加载好|送信失敗：参照画像モジュールが読み込まれていません|Send failed: reference module is not ready
出图台的参考图模块没加载好，刷新页面再试|参照画像モジュールが読み込まれていません。ページを再読み込みして再試行してください|Reference module is not ready. Reload the page and try again
已送到出图台：到生成页写提示词，按需调强度，直接生成。|SD Studio に送りました。生成画面でプロンプトと強度を設定して生成できます。|Sent to SD Studio. Enter a prompt on Generate, adjust strength, and generate.
已送到出图台（预处理器已关闭）|SD Studio に送りました（プリプロセッサー無効）|Sent to SD Studio (preprocessor disabled)
已开始保存 PNG|PNG の保存を開始しました|Started saving PNG
载入|読み込み|Load
确认删除|削除を確認|Confirm delete
先给姿势起个名字|ポーズに名前を付けてください|Enter a name for this pose first
已更新姿势|ポーズを更新しました|Pose updated
已存进姿势库|ポーズライブラリに保存しました|Saved to pose library
打不开文件夹|フォルダーを開けません|Could not open folder
搜索词不能空|検索語を入力してください|Search query cannot be empty
目录|フォルダー|Folders
未标注|未指定|Unlabeled
重启中…|再起動中…|Restarting…
后端重启中…|バックエンドを再起動中…|Restarting backend…
后端启动中…|バックエンドを起動中…|Starting backend…
后端未启动|バックエンド停止中|Backend stopped
显卡读不到|GPU 情報を取得できません|GPU unavailable
kohya 训练正在占显卡，现在出图会明显变慢|kohya 学習が GPU を使用中のため、生成が大幅に遅くなります|kohya training is using the GPU; generation will be much slower
跑图安全阀已介入|生成セーフティが介入しました|Generation safety guard active
客户端服务异常|クライアントサービス異常|Client service error
人物在画面里偏小时勾上，只重绘检测到的区域，代价很小|画面内で人物が小さい場合に有効にすると、検出領域のみ低コストで補正します|Enable when figures are small; inpaints only detected regions at low cost
本机没有 ADetailer 扩展，这一块用不了|ADetailer 拡張が見つからないため利用できません|ADetailer extension is not installed on this PC
参考图上传失败|参照画像のアップロードに失敗しました|Failed to upload reference image
姿势库里还没有存过姿势 —— 在电脑端「姿势」编辑器里摆好，点「存进姿势库」。|保存済みのポーズがありません。PC 版の「ポーズ」エディターで作成して保存してください。|No saved poses yet. Create one in the desktop Pose editor and save it to the library.
（没名字）|（名前なし）|(Unnamed)
用这个|これを使う|Use this
姿势图上传失败|ポーズ画像のアップロードに失敗しました|Failed to upload pose image
· 未导入|· 未取り込み|· Not imported
切换作者分块会先清掉上一块，只写基础固定输入 + 当前分块|作者ブロックを切り替えると前のブロックを消し、ベース固定入力と選択ブロックのみを適用します|Switching author blocks clears the previous block and applies only base + current block
切换分块会先清掉上一块，只写基础固定输入 + 当前分块|ブロックを切り替えると前のブロックを消し、ベース固定入力と選択ブロックのみを適用します|Switching blocks clears the previous block and applies only base + current block
点卡片 = 勾选；点「下载选中」批量下载，或点单张卡上的「下载」。|カードをタップして選択し、「選択をダウンロード」または各カードの「ダウンロード」を押します。|Select cards to batch download, or click Download on an individual card.
选择 LoRA 后自动装载，可在详情调整权重和衣装。|LoRA を選ぶと自動で適用されます。詳細画面で重みや衣装を調整できます。|Selected LoRAs are applied automatically. Adjust weights and outfits in Details.
点卡片勾选，选好后点「确认使用」。可在详情调整权重和衣装。|カードを選択して「使用」を押してください。詳細画面で重みや衣装を調整できます。|Select cards and click Use. Adjust weights and outfits in Details.
· 当前为缩略图，原图未保存或尚未缓存|· 現在はサムネイル表示です（原画像は未保存または未キャッシュ）|· Showing thumbnail; original image is not saved or cached yet
选择分块|ブロックを選択|Select block
删掉这个 LoRA 的文件（要二次确认）|この LoRA ファイルを削除します（確認あり）|Delete this LoRA file (requires confirmation)
触发词已保存，但刷新 LoRA 资源失败：|トリガーワードを保存しましたが、LoRA 一覧の更新に失敗しました：|Triggers saved, but refreshing LoRA list failed: 
已清掉你设的封面（模型旁边的 .preview.png 还在）|カスタムカバーを削除しました（モデル横の .preview.png は残っています）|Cleared custom cover (.preview.png beside the model remains)
封面已清除|カバーを削除しました|Cover cleared
加载失败|読み込みに失敗しました|Failed to load
已加入队列|キューに追加しました|Added to queue
无法连接 SD Studio 服务，队列尚未恢复；请重新打开 SD Studio 后再试|SD Studio サービスに接続できないためキューを再開できません。SD Studio を開き直して再試行してください|Cannot reach SD Studio service; queue not resumed. Reopen SD Studio and try again
删除失败|削除に失敗しました|Delete failed
打包中…|パッケージ作成中…|Packaging…
未记录|未記録|Not recorded
尺寸宽度|幅|Width
尺寸高度|高さ|Height
逐手|片手ずつ|Per hand
本机没有历史设置：{names}|この PC に履歴の設定がありません：{names}|Missing local resources from history: {names}
句子|文|Phrase
约|約|Approx. 
后段提权开|後半重み補正オン|Late-chunk boost on
后段提权关|後半重み補正オフ|Late-chunk boost off
提示词为空|プロンプトが空です|Prompt is empty
第二块起已温和提权的词：|2 ブロック目以降で軽く重み付けされた語：|Gently boosted terms from chunk 2 onward:
全部词都在第一块，未改动提示词。|すべての語が第 1 ブロックに収まっているため変更なし。|All terms fit in chunk 1; prompt unchanged.
无额外模板或自动触发词|追加テンプレートや自動トリガーワードはありません|No extra templates or auto trigger words
未从模型列表启用 LoRA；手写标签仍按原文发送|モデル一覧から有効にした LoRA はありません。手入力タグはそのまま送信されます|No LoRAs enabled from the list; manual tags are sent as written
（空）|（空）|(empty)
没找到|見つかりません|Not found
检查中…|確認中…|Checking…
还没填更新地址|更新 URL が未入力です|Update URL is empty
已保存并刷新|保存して更新しました|Saved and refreshed
启动中…|起動中…|Starting…
开始导入历史出图|履歴画像の取り込みを開始しました|Started importing image history
点一下展开/收起后段词与提示|クリックして後半タグとヒントを開閉|Click to expand/collapse late-chunk terms and tips
读姿势失败|ポーズ検出に失敗|Pose detection failed
发送失败|送信に失敗|Send failed
保存失败|保存に失敗|Save failed
姿势库读不出来|ポーズライブラリを読み込めません|Could not load pose library
姿势库没刷新|ポーズライブラリを更新できません|Could not refresh pose library
打不开文件夹|フォルダーを開けません|Could not open folder
重绘|部分修正|Inpaint
下载源限流，|配布元がアクセス制限中、|Source rate limited, 
这类表情里的|この種類の表情の|in this expression group
个结果|件の結果| results
导入完成|取り込み完了|Import complete
正在导入|取り込み中|Importing
缺少可确认的 Civitai 底模类别|Civitai のベースモデル分類を確認できません|Civitai base-model category is unavailable
当前 ComfyUI 工作流不支持 {model} 模型|現在の ComfyUI ワークフローは {model} モデルに対応していません|The current ComfyUI workflow does not support {model} models
当前 ComfyUI 工作流不支持所选模型|現在の ComfyUI ワークフローは選択したモデルに対応していません|The current ComfyUI workflow does not support the selected model
{model} 工作流不支持 ControlNet；切换到 SDXL 模型后可用|{model} ワークフローは ControlNet に対応していません。SDXL モデルに切り替えると使用できます|{model} workflow does not support ControlNet. Switch to an SDXL model to use it
当前工作流不支持|現在のワークフローでは使用できません|Unsupported by current workflow
{reason}。模型仍保留在本地列表，可查看详情或删除。|{reason}。モデルはローカル一覧に残り、詳細表示や削除は可能です。|{reason}. The model remains in the local list for details or deletion.
Anima · 推荐 896×1152。Turbo 用 8–12 步、CFG 1.5、ER SDE / Simple。当前工作流不支持 ControlNet。|Anima · 896×1152 を推奨。Turbo は 8–12 ステップ、CFG 1.5、ER SDE / Simple。現在のワークフローは ControlNet に対応していません。|Anima · 896×1152 recommended. Turbo uses 8–12 steps, CFG 1.5, ER SDE / Simple. ControlNet is unsupported by the current workflow.
SDXL · 原生约 1024×1024，可使用 ControlNet。|SDXL · ネイティブ約 1024×1024。ControlNet を使用できます。|SDXL · Native size around 1024×1024. ControlNet is available.
{count} 个本机底模{unavailable}|ローカルモデル {count} 個{unavailable}|{count} local models{unavailable}
个本机底模|個のローカルモデル| local models
{count} 个当前工作流不支持|{count} 個は現在のワークフローで使用できません|{count} unsupported by the current workflow
个当前工作流不支持|個は現在のワークフローで使用できません| unsupported by the current workflow
参考图功能暂时读不到：{error}|参照画像機能を読み込めません：{error}|Could not load reference controls: {error}
最多同时挂 {max} 个（本机 {count} 个控制模型）|最大 {max} 個まで（この PC に {count} 個）|Up to {max} controls ({count} local models)
电脑保护已停止生成：{reason}|PC保護により生成を停止：{reason}|Computer protection stopped generation: {reason}
重绘上下文（像素）|再描画の周辺領域（px）|Inpaint context (pixels)
选择图库底图会继承原图的底模、LoRA、提示词和采样参数；较低重绘幅度和更宽上下文有助于保持画风。|元画像のモデル・LoRA・プロンプト・生成設定を引き継ぎます。低い強度と広い周辺領域で画風を維持しやすくなります。|Gallery sources inherit their model, LoRAs, prompt and sampling settings. Lower denoise and wider context help preserve style.
已继承底图生成参数，可修改重绘提示词|元画像の生成設定を引き継ぎました。プロンプトを編集できます|Source generation settings inherited. You can edit the inpaint prompt
底图使用的 LoRA 或衣装缺失，请先恢复原图资源再重绘|元画像の LoRA または衣装が見つかりません。復元してから再描画してください|A source LoRA or outfit is missing. Restore the source resources before inpainting
电脑保护已暂停生成，请检查电脑状态后恢复队列|PC保護により生成を一時停止しました。状態を確認してから再開してください|Computer protection paused generation. Check the computer before resuming
已处理 {done}/{total} 张|{done}/{total} 枚を処理済み|Processed {done}/{total} images
已处理 {done} 张，未完成 {failed} 张|{done} 枚を処理済み、未完了 {failed} 枚|Processed {done} images; {failed} incomplete
已保存 {done}/{total} 张|{done}/{total} 枚を保存済み|Saved {done}/{total} images
已保存 {done} 张，未完成 {failed} 张|{done} 枚を保存済み、未完了 {failed} 枚|Saved {done} images; {failed} incomplete
正在读取下一组图片…|次の画像を読み込み中…|Loading the next images…
GPU 正忙，请稍后重试|GPU は使用中です。しばらくして再試行してください|GPU busy. Try again shortly.
读取失败，滚动以重试|読み込み失敗。スクロールして再試行|Loading failed. Scroll to retry
请先更新安卓应用再批量保存图片|一括保存するには Android アプリを更新してください|Update the Android app before saving multiple images
保存任务正在进行，请稍后重试|保存中です。しばらくして再試行してください|A save is in progress. Try again shortly
新版发布清单必须明确标识 sd-client 和产品身份|新しい更新一覧には sd-client と製品識別子が必要です|New release manifests must identify sd-client and the product
version/build_version 必须是内部构建号；公开 Beta 名称不能用于升级比较|version/build_version には内部ビルド番号が必要です。公開 Beta 名は更新判定に使用できません|version/build_version must be internal build numbers. Public Beta names cannot be used for upgrade comparisons
此发布通道不是公开 stable/beta，拒绝混入内部更新|公開の stable/beta チャンネルではないため、内部更新を拒否しました|This is not a public stable/beta channel. Internal updates were rejected
客户端更新器只接受 ZIP；EXE 安装器需要直接运行，APK 由安卓端安装|更新機能は ZIP のみ対応します。EXE は直接実行し、APK は Android でインストールしてください|The client updater accepts ZIP only. Run EXE installers directly and install APKs on Android
更新清单超过 1 MiB，请选择 manifest.json 而不是安装包|更新一覧が1 MiBを超えています。インストーラーではなく manifest.json を選択してください|The release manifest exceeds 1 MiB. Choose manifest.json instead of an installer
更新地址应为 manifest.json；请直接运行 EXE 安装器或在安卓端安装 APK|更新先には manifest.json を指定してください。EXE は直接実行し、APK は Android でインストールしてください|Use manifest.json as the update source. Run EXE installers directly or install APKs on Android
这里需要 manifest.json，不能把 EXE/ZIP 安装包当成更新清单|manifest.json が必要です。EXE/ZIP を更新一覧として使用することはできません|manifest.json is required here. EXE/ZIP packages cannot be used as release manifests
更新包文件名无效|更新パッケージのファイル名が無効です|Invalid update package filename
下载到的不是 ZIP 更新包：文件是 EXE（MZ 头），已拒绝安装|取得したファイルは EXE であり ZIP 更新パッケージではないため、インストールを拒否しました|The downloaded file is an EXE, not a ZIP update. Installation was refused
下载到的不是有效的 ZIP 更新包，已拒绝安装|有効な ZIP 更新パッケージではないため、インストールを拒否しました|The downloaded file is not a valid ZIP update. Installation was refused
公开版本|公開バージョン|Public version
内部版本|内部バージョン|Internal build
公开 / 内部|公開 / 内部|Public / internal
管理|管理|Manage
重置|リセット|Reset
（你改过）|（編集済み）| (edited)
已永久删除 {count} 个文件|{count} 件のファイルを完全に削除しました|Permanently deleted {count} files
请等生成队列结束后再删除 LoRA|生成キューが終了してから LoRA を削除してください|Wait for the generation queue to finish before deleting LoRA
过滤付费|有料を非表示|Hide paid
付费|有料|Paid
已选图片操作|選択した画像の操作|Selected image actions
面部正词（可选）|顔のプロンプト（任意）|Face prompt (optional)
面部负词（可选）|顔のネガティブ（任意）|Face negative prompt (optional)
手部正词（可选）|手のプロンプト（任意）|Hand prompt (optional)
手部负词（可选）|手のネガティブ（任意）|Hand negative prompt (optional)
留空沿用生成正词|空欄なら生成プロンプトを使用|Leave empty to use the generation prompt
留空沿用生成负词|空欄なら生成ネガティブを使用|Leave empty to use the generation negative prompt
留空沿用生成提示词；填写后仅用于对应局部修复。使用 [PROMPT] 可保留原提示词。|空欄なら生成時のプロンプトを使用します。入力内容は該当する部分の補正だけに適用されます。[PROMPT] で元のプロンプトを残せます。|Leave empty to use the generation prompts. Custom text applies only to the corresponding repair. Use [PROMPT] to retain the original prompt.
手部修复方式|手の補正方法|Hand repair mode
已安装 ADetailer；检测模型可来自缓存，缺失时会自动下载|ADetailer はインストール済み。検出モデルはキャッシュを使用し、不足分は自動取得します|ADetailer installed. Detection models use the cache and download automatically when missing
用保存的姿势…|保存済みポーズを使う…|Use a saved pose…
独立控制图生图的结构；与生成页分别保存，最多 3 个控制。|画像変換の構造を個別に制御します。生成画面とは別に最大 3 個保存できます。|Control img2img structure independently. Save up to 3 controls separately from generation.
客户端重启时下载中断；已保留断点，点「重试」会继续下载|再起動でダウンロードが中断しました。「再試行」で続きから再開します|Download interrupted by restart; select Retry to resume
客户端重启时下载中断；没有可续传的断点，点「重试」会重新下载|再起動でダウンロードが中断しました。「再試行」で最初から取得します|Download interrupted by restart; select Retry to start again
实验功能|実験機能|Experimental features
确认操作|操作を確認|Confirm action
移除|削除|Remove
控制类型|コントロールの種類|Control type
控制模型|コントロールモデル|Control model
强度|強度|Strength
开始介入|適用開始|Start guidance
结束介入|適用終了|End guidance
总权重|全体の重み|Overall weight
{name} · 总权重 {weight}（未记录主模型/TE 独立值）|{name} · 全体の重み {weight}（主生成モデル/TE の個別値は未記録）|{name} · Overall weight {weight} (separate main-model/TE values not recorded)
只训练主生成模型，使用单个权重|主生成モデルのみ学習したため、単一の重みを使用|Main diffusion model only uses one weight
UNet 独立权重|UNet の個別の重み|Separate UNet weight
TE 独立权重|TE の個別の重み|Separate TE weight
＋ 添加同名 LoRA|＋ 同じ LoRA を追加|＋ Add another instance
换参考图…|参照画像を変更…|Change reference image…
导入参考图…|参照画像を読み込む…|Import reference image…
控制作用于生成进度 {start}%～{end}%（按 {steps} 步估算约 {first}～{last} 步）；结束后继续生成。|生成の {start}%～{end}% に適用（{steps} ステップ中の約 {first}～{last} ステップ）。その後も生成を続けます。|Applies at {start}%–{end}% of generation (about steps {first}–{last} of {steps}); generation continues afterward.
姿势 / 骨架|ポーズ / 骨格|Pose / Skeleton
景深 / 立体|深度 / 立体|Depth / Structure
软边缘 / 线稿风|ソフトエッジ / 線画|Soft edges / Line art
硬边缘 / 描线|ハードエッジ / 輪郭|Hard edges / Outlines
瓦片 / 放大不跑偏|タイル / 拡大時の保持|Tile / Consistent upscale
保留参考图里的人物姿势（专用模型 openpose）|参照画像のポーズを維持（専用モデル openpose）|Preserve the reference pose (openpose model)
保留景深和前后关系，姿势允许变（专用模型 depth）|奥行きと前後関係を維持し、ポーズは変更可能（専用モデル depth）|Preserve depth and spatial relationships while allowing pose changes (depth model)
保留轮廓，线条柔和，适合换画风（专用模型 MistoLine）|柔らかい輪郭を維持。画風の変更向け（専用モデル MistoLine）|Preserve soft contours for style changes (MistoLine model)
动漫线稿那种明确描边（专用模型 MistoLine）|アニメ線画のような明瞭な輪郭（専用モデル MistoLine）|Clear anime-style outlines (MistoLine model)
放大时按原图细节补，抑制「瓦片里长出小人」（专用模型 tile）|元画像の細部を保って拡大し、不要な人物の出現を抑制（専用モデル tile）|Upscale using original details and reduce unwanted figures (tile model)
姿势骨架图：预处理器已关闭（module=none）|ポーズ骨格画像：プリプロセッサー無効（module=none）|Pose skeleton: preprocessor disabled (module=none)
从姿势库挑一个存好的骨架当参考图（预处理器自动关掉）|保存した骨格を参照に使用（プリプロセッサーは自動で無効）|Use a saved skeleton as reference (preprocessor disabled automatically)
SD Studio|SD Studio|SD Studio
创作模式|制作モード|Creation mode
功能|ツール|Tools
LoRA|LoRA|LoRA
文生图|画像生成|Generate
图库|ライブラリ|Gallery
设置|設定|Settings
工具|ツール|Tools
参考|参照|Reference
出图历史|生成履歴|History
已安装底模|インストール済みモデル|Installed models
模型库|モデルライブラリ|Model library
选择模型|モデルを選択|Choose model
正在读取模型…|モデルを読み込み中…|Loading models…
没有可用模型|利用できるモデルがありません|No models available
点击查看|タップして詳細|Tap for details
架构未知|アーキテクチャ不明|Architecture unknown
模型类型|モデルタイプ|Model type
仅自导入且未识别类型的模型可手动选择|手動インポートされ、種類を判別できないモデルのみ選択できます|Only manually imported models with an unknown type can be selected
请选择模型类型后使用此模型|使用する前にモデルタイプを選択してください|Select a model type before using this model
选择模型类型|モデルタイプを選択|Select model type
请选择模型类型|モデルタイプを選択してください|Select a model type
未识别，请选择|未識別。選択してください|Unknown. Select a type
保存类型|タイプを保存|Save type
正在保存模型类型…|モデルタイプを保存中…|Saving model type…
模型类型已保存|モデルタイプを保存しました|Model type saved
无法保存模型类型|モデルタイプを保存できません|Could not save model type
模型类型只能是 SDXL 或 Anima|モデルタイプは SDXL または Anima のみ選択できます|Model type must be SDXL or Anima
只能为类型未识别的自导入模型选择类型|タイプを判別できない手動インポートモデルのみ変更できます|Only manually imported models with an unknown type can be changed
无法确定模型文件身份|モデルファイルの識別情報を取得できません|Could not identify the model file
参数来源：手动保存（{variant}）|パラメータ元：手動保存（{variant}）|Parameter source: manual ({variant})
参数来源：规则默认（{variant}）|パラメータ元：ルール既定（{variant}）|Parameter source: rule default ({variant})
恢复规则默认|ルール既定に戻す|Reset to rule default
已恢复规则默认参数|ルール既定のパラメータに戻しました|Restored rule default parameters
无法保存模型参数|モデルパラメータを保存できません|Could not save model parameters
无法恢复规则默认参数|ルール既定のパラメータに戻せません|Could not restore rule default parameters
SD 1.5 系|SD 1.5 系|SD 1.5 family
SD 2.x 系|SD 2.x 系|SD 2.x family
SDXL 系|SDXL 系|SDXL family
其它架构|その他のアーキテクチャ|Other architectures
底模系列|ベースモデル系列|Base model family
版本|バージョン|Version
说明|説明|Description
使用此模型|このモデルを使う|Use this model
没有找到本机底模。请先在设置里配置目录，或从模型库下载。|ローカルモデルが見つかりません。設定でフォルダーを指定するか、モデルライブラリからダウンロードしてください。|No local models found. Configure a folder in Settings or download from the model library.
打开源站页|配布元を開く|Open source page
模型信息|モデル情報|Model information
在线模型|オンラインモデル|Online models
下载任务|ダウンロードタスク|Download jobs
任务列表|タスク一覧|Tasks
训练组件 · 暂时无法读取|学習対象 · 読み込み不可|Training target · Temporarily unavailable
暂无下载任务|ダウンロードタスクはありません|No download jobs yet
下载任务读取失败|ダウンロードタスクを読み込めませんでした|Could not load download jobs
取消中…|キャンセル中…|Cancelling…
正在取消…|キャンセル中…|Cancelling…
正在准备下载…|ダウンロードを準備中…|Preparing download…
已发送取消，正在收尾|キャンセルを要求しました。終了処理中です|Cancellation requested. Finishing cleanup
已请求换线重连，当前断点会保留|接続し直します。ダウンロードの進捗は保持されます|Reconnecting. Download progress will be kept
开始下载：{name}|ダウンロードを開始：{name}|Starting download: {name}
✓ 已安装到 {path}|✓ インストール先：{path}|✓ Installed to {path}
本地文件不可用|ローカルファイルを利用できません|Local file unavailable
本地文件已删除，可重新下载|ローカルファイルは削除されています。再ダウンロードできます|Local file was deleted. You can download it again
本地文件已变化，可重新下载|ローカルファイルが変更されています。再ダウンロードできます|Local file has changed. You can download it again
无法确认本地文件，可重新下载|ローカルファイルを確認できません。再ダウンロードできます|Could not verify the local file. You can download it again
重新下载|再ダウンロード|Download again
下载源正在限流，暂停当前连接等待冷却|配布元のアクセス制限が解除されるまで接続を一時停止します|Source rate limit reached. Pausing the connection until it clears
已按新线路重连下载|新しい経路でダウンロードに再接続しました|Reconnected to the download on the new route
已请求换线重连；下一段会使用新节点|再接続を要求しました。次の区間は新しい経路を使います|Reconnect requested. The next segment will use the new route
断点持续增长，正在继续续传|進捗を保持してダウンロードを続けています|Download is resuming from the latest saved point
连接失败，正在第 {count} 次重试|接続に失敗しました。{count} 回目の再試行中|Connection failed. Retry {count} in progress
分段断流，正在第 {count} 次续传|区間の接続が切れました。{count} 回目の再開を試行中|Segment interrupted. Resume attempt {count} in progress
分段下载失败（已重试 {count} 次）|区間のダウンロードに失敗しました（{count} 回再試行）|Segment download failed after {count} retries
下载不完整：已收到 {received} / {total} 字节|ダウンロードが途中で終了しました（{received} / {total} バイト）|Incomplete download: received {received} / {total} bytes
SHA256 不一致|SHA-256 が一致しません|SHA-256 mismatch
断点续传响应范围不对|途中からのダウンロードで応答範囲が正しくありません|The server returned an invalid range for the resumed download
无法重建下载地址|ダウンロード URL を再生成できませんでした|Could not recreate the download URL
校验下载文件失败|ダウンロードしたファイルを検証できませんでした|Could not verify the downloaded file
读不了下载的文件|ダウンロードしたファイルを読み取れませんでした|Could not read the downloaded file
下载连接失败|ダウンロードの接続に失敗しました|Download connection failed
下到的是网页/JSON（多半是需要登录，或者这个模型不让下载），不是模型文件|モデルファイルではなく、ウェブページか JSON が返されました。ログインとダウンロード権限を確認してください|The server returned a web page or JSON instead of a model file. Check your login and download permissions
已按模型类型切换到 ComfyUI 对应目录|モデルの種類に合った ComfyUI フォルダーに変更しました|Switched to the ComfyUI folder for this model type
下载完成后按文件包格式切换到 ComfyUI 对应目录|ダウンロード後、形式に合った ComfyUI フォルダーに変更しました|After download, switched to the ComfyUI folder for this package format
校验失败，已清理损坏断点；这次会从零重新下载|検証に失敗したため破損した一時ファイルを削除しました。最初からダウンロードします|Verification failed. Corrupted partial files were cleared. The download will start over
客户端重启时下载中断|クライアントの再起動でダウンロードが中断されました|Download interrupted when the client restarted
下载中断|ダウンロードが中断されました|Download interrupted
已保留断点，点「重试」会继续下载|進捗を保持しました。「再試行」で続きからダウンロードします|Progress saved. Select Retry to resume the download
没有可续传的断点，点「重试」会重新下载|再開できるデータがありません。「再試行」で最初からダウンロードします|No partial download was saved. Select Retry to start over
已保留损坏断点，点「重试」会先清理再从零下载|破損した一時ファイルが残っています。「再試行」で削除してから最初からダウンロードします|Corrupted partial files remain. Select Retry to clear them and start over
Civitai 正在限流，稍等几分钟再重试|Civitai がアクセスを制限しています。数分後に再試行してください|Civitai is rate-limiting requests. Try again in a few minutes
这个模型需要登录 Civitai，去设置里填 API key|このモデルには Civitai へのログインが必要です。設定で API キーを入力してください|This model requires a Civitai login. Enter your API key in Settings
这个模型需要先在 Civitai 登录/授权才能下载 —— 去「目录…」设置里填 Civitai API key|このモデルのダウンロードには Civitai の認証が必要です。設定で API キーを入力してください|This model requires Civitai authorization. Enter your Civitai API key in Settings
此版本带有付费访问标记，源站未向当前 API key 返回文件；请确认账号下载权限及 API key 后重试，已保留原版本和任务|このバージョンは有料アクセス用です。現在の API キーではファイルが提供されませんでした。権限とキーを確認して再試行してください。バージョンとタスクは保持されています|This version has paid access and no file was returned for the current API key. Check your permissions and key, then retry. The version and job were kept
源站未返回当前版本的模型文件，而是模型介绍页；已保留任务，不会更换版本|配布元からモデルファイルではなく紹介ページが返されました。タスクとバージョンは保持されています|The source returned a model page instead of the file. The job and version were kept
下载源返回了网页而不是模型文件；已保留任务，请检查该版本的下载条件|配布元からモデルファイルではなくウェブページが返されました。タスクは保持されています。このバージョンのダウンロード条件を確認してください|The source returned a web page instead of the file. The job was kept. Check the download requirements for this version
没有这个任务|このタスクは見つかりません|Download job not found
这个任务已经结束了|このタスクは終了しています|This job has already ended
还在跑，先点「取消」|処理中です。先に「キャンセル」を選択してください|This job is still running. Cancel it first
没有这个任务，回搜索结果里重新下载|このタスクは見つかりません。検索結果から再ダウンロードしてください|Job not found. Start a new download from the search results
这个任务没有目标目录，请回搜索结果里重新下载|保存先がありません。検索結果から再ダウンロードしてください|The job has no destination folder. Start a new download from the search results
✓ 已安装|✓ インストール済み|✓ Installed
✓ 已安装（带来源预览图）|✓ インストール済み（プレビューあり）|✓ Installed with preview
✗ 失败|✗ 失敗|✗ Failed
换线重连|接続し直す|Reconnect
切换 Clash/网络节点后，让旧连接立即断开并走新线路|ネットワーク切替後に接続を張り直す|Reconnect after switching networks
从列表里去掉（文件不动）|一覧から削除（ファイルは保持）|Remove from list (keep file)
选择已安装底模，或在线搜索并下载新的 AI 绘画模型。|インストール済みモデルを選ぶか、Civitai から新しい AI モデルを検索・ダウンロードします。|Choose an installed model or search Civitai for a new AI model.
搜索模型名称、关键词或粘贴 Civitai 链接|モデル名・キーワード・Civitai リンクを入力|Search by model name, keyword, or Civitai link
个可用底模|個のモデルが利用可能| models available
没有找到本机底模|ローカルモデルが見つかりません|No local models found
当前使用|使用中|In use
使用|使用する|Use
先在设置里配置底模目录，或从下方 Civitai 下载。|設定でモデルフォルダーを指定するか、下の Civitai からダウンロードしてください。|Configure a model folder in Settings, or download one from Civitai below.
已切换到|切り替えました|Switched to
原页|元ページ|Source page
搜索 Civitai 底模|Civitai モデルを検索|Search Civitai models
支持名称、关键词和模型链接；下载后会自动刷新本机底模列表。|名前・キーワード・モデルリンクに対応。ダウンロード後にローカル一覧を更新します。|Search by name, keyword, or model link. Local models refresh after download.
搜索失败|検索に失敗しました|Search failed
个结果|件の結果| results
还有更多|さらにあります|More available
输入关键词开始搜索|キーワードを入力して検索|Enter a keyword to search
输入模型名称、关键词或链接|モデル名、キーワード、リンクを入力|Enter a model name, keyword, or link
先输入模型名称、关键词或链接|先にモデル名、キーワード、リンクを入力してください|Enter a model name, keyword, or link first
开始…|開始…|Starting…
开始下载|ダウンロードを開始|Starting download
准备中|準備中|Preparing
正在取消|キャンセル中|Cancelling
已安装|インストール済み|Installed
文件待检查|ファイルを確認待ち|File needs checking
失败|失敗|Failed
已取消|キャンセル済み|Cancelled
操作失败|操作に失敗しました|Operation failed
底模下载完成，已刷新本机模型|モデルのダウンロードが完了し、ローカル一覧を更新しました|Model downloaded and local models refreshed
界面语言|表示言語|Language
跟随系统|端末の設定|System default
外观|外観|Appearance
浅色|ライト|Light
深色|ダーク|Dark
检测后端…|バックエンドを確認中…|Checking backend…
显卡 —|GPU —|GPU —
启动后端|バックエンドを起動|Start backend
关闭后端|バックエンドを停止|Stop backend
关闭当前 SD 后端，正在生成的任务会中断|現在の SD バックエンドを停止します。実行中の生成は中断されます|Stop the current SD backend. Running jobs will be interrupted.
维护|メンテナンス|Maintenance
刷新资源|リソースを更新|Refresh resources
导入历史|履歴を取り込む|Import history
重启后端|バックエンドを再起動|Restart backend
手机配对|スマホをペアリング|Pair phone
退出客户端|終了|Quit
打开 ComfyUI 页面|ComfyUI を開く|Open ComfyUI
ComfyUI 自建工作流|ComfyUI の自作ワークフロー|Custom ComfyUI workflow
Anima 每次支持一个 ControlNet 控制|Anima では一度に1つの ControlNet を使用できます|Anima supports one ControlNet per generation
Anima · 推荐 896×1152。Turbo 用 8–12 步、CFG 1.5、ER SDE / Simple。|Anima · 推奨 896×1152。Turbo は 8〜12 ステップ、CFG 1.5、ER SDE / Simple。|Anima · 896×1152 recommended. For Turbo use 8–12 steps, CFG 1.5 and ER SDE / Simple.
请先启动 ComfyUI 后端|先に ComfyUI を起動してください|Start ComfyUI first
出图台未能退出|SD Studio を終了できませんでした|Could not quit SD Studio
后端正在启动或重启，请稍后再退出|バックエンドの起動または再起動後に終了してください|Try quitting again after the backend finishes starting or restarting
本实例的后端尚未退出，请稍后重试|このバックエンドはまだ実行中です。しばらくして再試行してください|This instance's backend is still running. Try again shortly.
客户端已退出，可以关掉这个窗口了|クライアントは終了しました。このウィンドウを閉じられます。|SD Studio has closed. You can close this window.
再次双击 SD Studio 后，此页面会自动重新连接。|SD Studio を再度ダブルクリックすると、このページは自動で再接続します。|Double-click SD Studio again to reconnect this page automatically.
← 功能|← ツール|← Tools
图生图|画像変換|Img2img
创作工具|制作ツール|Creation tools
局部重绘|部分修正|Inpaint
姿势编辑器|ポーズ編集|Pose editor
LoRA 多次叠加|LoRA 重ね掛け|LoRA stacking
实验|試験版|Beta
启动电脑后端|PC のバックエンドを起動|Start PC backend
重启电脑后端|PC のバックエンドを再起動|Restart PC backend
电脑地址|PC のアドレス|PC address
自动搜索电脑|PC を自動検出|Find PC
刷新|更新|Refresh
检查壳更新|アプリの更新を確認|Check app update
重新配对|再ペアリング|Pair again
反馈问题|不具合を報告|Report an issue
关于|アプリ情報|About
管理界面、创作与电脑连接|表示・制作・PC 接続を管理します|Manage appearance, creation, and PC connection
偏好设置|環境設定|Preferences
界面与创作|表示と制作|Appearance & creation
应用|アプリ|App
底模|ベースモデル|Base model
画幅|縦横比|Aspect ratio
自定义尺寸…|カスタムサイズ…|Custom size…
收起自定义|カスタムサイズを閉じる|Hide custom size
宽|幅|Width
高|高さ|Height
附加模型|追加モデル|Add-on model
选择 LoRA…|LoRA を選択…|Choose LoRA…
选 LoRA…|LoRA を選択…|Choose LoRA…
确认使用|適用|Apply
取消选择|選択解除|Deselect
全部…|すべて…|All…
负面提示词|ネガティブプロンプト|Negative prompt
填写负面提示词，可直接增删修改|ネガティブプロンプトを入力|Enter a negative prompt
细节修复|ディテール補正|Detail repair
面部修复|顔を補正|Face repair
手部修复|手を補正|Hand repair
手部方式 / 修复专用词|手の補正方法・専用プロンプト|Hand repair options
手部检测框|手の検出枠|Hand detection boxes
不限制数量|上限なし|Unlimited
双手一起修（合并 mask，保留交互）|両手をまとめて補正|Repair hands together
双手一起修（合并 mask）|両手をまとめて補正|Repair hands together
逐手分别修|片手ずつ補正|Repair each hand
面部专用补充正词（可选）|顔の追加プロンプト（任意）|Extra face prompt (optional)
面部专用补充负词（可选）|顔の追加ネガティブ（任意）|Extra face negative prompt (optional)
手部专用补充正词（可选）|手の追加プロンプト（任意）|Extra hand prompt (optional)
手部专用补充负词（可选）|手の追加ネガティブ（任意）|Extra hand negative prompt (optional)
参考图|参照画像|Reference image
已上传图片|アップロード画像|Uploaded image
参考图强度|参照画像の強さ|Reference strength
选择参考图|参照画像を選択|Choose reference image
移除参考图|参照画像を外す|Remove reference image
参考图正在上传…|参照画像をアップロード中…|Uploading the reference image…
电脑端需要更新后才能使用参考图出图|参照画像で生成するには PC 版の更新が必要です|Update the desktop client to generate from a reference image
正在查本机的 ControlNet…|ControlNet を確認中…|Checking ControlNet…
＋ 加一个控制|＋ コントロールを追加|＋ Add control
摆姿势…|ポーズを設定…|Set pose…
摆姿势：拖好骨架直接发给 ControlNet（手机上请用「用保存的姿势…」）|ポーズを設定|Set pose
高级设置|詳細設定|Advanced settings
高级选项|詳細オプション|Advanced options
生成选项|生成オプション|Generation options
模型默认负面提示词|モデル既定のネガティブプロンプト|Default negative prompt for model
保存负面提示词|ネガティブプロンプトを保存|Save negative prompt
确认保存负面提示词|ネガティブプロンプトの保存確認|Confirm saving negative prompt
确认保存「{name}」的默认负面提示词？|「{name}」のデフォルトネガティブプロンプトを保存しますか？|Save default negative prompt for "{name}"?
保存后，切换到此模型时将自动应用新的默认负面提示词。|保存後、このモデルに切り替えると新しいデフォルトネガティブプロンプトが自動適用されます。|After saving, switching to this model will automatically apply this default negative prompt.
当前内容为空，保存后切换到此模型时默认负面提示词将被清空。|内容が空のため、保存後はこのモデルに切り替えた際のデフォルトネガティブプロンプトがクリアされます。|The input is empty; saving will clear the default negative prompt for this model.
固定负面提示词已保存|既定のネガティブプロンプトを保存しました|Default negative prompt saved
无效的模型负面提示词|無効なネガティブプロンプトです|Invalid model negative prompt
MOSS 自动扩写|MOSS 自動プロンプト拡張|MOSS auto prompt expansion
使用 MOSS-Image 出图时，自动用本地 Qwen3.5 规范扩写提示词|MOSS-Image 生成時にローカルの Qwen3.5 でプロンプトを自動拡張|Automatically expand prompts with local Qwen3.5 when generating with MOSS-Image
正在停旧的后端…|既存のバックエンドを停止中…|Stopping previous backend…
后端正在重启|バックエンドを再起動中|Backend is restarting
后端已就绪|バックエンドの準備ができました|Backend is ready
重启没成功|再起動に失敗しました|Restart failed
待执行任务继续，失败任务不自动重试|待機中タスクを再開します（失敗タスクは自動再試行しません）|Resuming queued jobs; failed jobs are not retried automatically
监听端口的 ComfyUI 由外部启动|このポートの ComfyUI は外部プロセスで起動されています|ComfyUI on this port was started externally
本机未找到此模型|端末上にモデルが見つかりません|Model was not found on the PC
品质标签|品質タグ|Quality tags
不加|追加しない|None
品质标签编辑|品質タグを編集|Edit quality tags
品质标签 {number}|品質タグ {number}|Quality tag {number}
品质标签 {number} 名称|品質タグ {number} の名前|Quality tag {number} name
品质标签 {number} 内容|品質タグ {number} の内容|Quality tag {number} content
标签内容|タグ内容|Tag content
编辑品质标签|品質タグを編集|Edit quality tags
添加品质标签|品質タグを追加|Add quality tag
暂无品质标签|品質タグはまだありません|No quality tags yet
请填写名称和标签内容|名前とタグ内容を入力してください|Enter a name and tag content
品质标签名称不能重复|品質タグの名前は重複できません|Quality tag names must be unique
删除后会自动保存到共享设置。|削除は共有設定に自動保存されます。|This deletion is saved automatically to shared settings.
自动保存|自動保存|Autosave
自动保存失败：{reason}|自動保存に失敗しました：{reason}|Autosave failed: {reason}
＋ 追加|＋ 追加|＋ Add
删除品质标签“{name}”？|品質タグ「{name}」を削除しますか？|Delete quality tag “{name}”?
确认删除品质标签|品質タグの削除を確認|Confirm deleting quality tag
只会从当前编辑中移除；点击“保存”后才会写入共享设置。|現在の編集からのみ削除されます。「保存」を押すと共有設定に反映されます。|Removes it from this edit only; choose Save to write the change to shared settings.
采样器|サンプラー|Sampler
调度器|スケジューラー|Scheduler
步数|ステップ数|Steps
建议 20～28|推奨 20～28|Suggested 20–28
引导强度|ガイダンス強度|Guidance scale
建议 5～7|推奨 5～7|Suggested 5–7
种子|シード|Seed
-1 = 随机|-1 = ランダム|-1 = Random
用上次|前回の値|Use last
生成中…|生成中…|Generating…
生成中|生成中|Generating
排队|待機中|Queued
生成中，还有 {count} 个排队|生成中 · {count} 件待機中|Generating · {count} queued
{count} 个排队|{count} 件待機中|{count} queued
生成中 · {percent}%|生成中 · {percent}%|Generating · {percent}%
生成中 · {percent}% · 约 {seconds} 秒|生成中 · {percent}% · 残り約 {seconds} 秒|Generating · {percent}% · about {seconds}s left
所选 LoRA 尚未装载|選択した LoRA はまだ適用されていません|Selected LoRA is not loaded
正在装载 LoRA，请稍候|LoRA を適用中です|Loading LoRA. Please wait
LoRA 装载失败：{reason}|LoRA の適用に失敗しました：{reason}|LoRA loading failed: {reason}
生成中 · 剩余约 {seconds} 秒|生成中 · 残り約 {seconds} 秒|Generating · about {seconds} seconds left
本次结果|今回の結果|Current results
还没有出图|まだ画像はありません|No images yet
在下面写好提示词，点「生成」|プロンプトを入力して「生成」を押す|Enter a prompt and press Generate
任务记录|タスク履歴|Task history
暂无任务记录|タスク履歴はありません|No task history
查看任务记录|タスク履歴を表示|View task history
清空结束记录|終了済みの履歴を消去|Clear finished history
原种子重试|同じシードで再試行|Retry with original seed
原种子重跑|同じシードで再生成|Retry with original seed
任务不能重试，或已提交过重试|このタスクは再試行できないか、すでに再試行済みです|This task cannot be retried or a retry has already been submitted
原种子恢复整组|同じシードでセットを再開|Resume set with original seeds
保留原参数和种子，只补未完成图片|元の設定とシードで未完了の画像だけを生成|Keep original settings and seeds and generate only missing images
已使用原种子排队，保留已完成图片|同じシードでキューに追加しました。完了済みの画像は保持されます|Queued with original seeds. Completed images were kept
任务队列|キュー|Queue
清空已完成|完了済みを消去|Clear completed
恢复队列|キューを再開|Resume queue
姿势|ポーズ|Pose
关闭|閉じる|Close
点「加人」开始，或在下面从姿势库载入|人物を追加、またはポーズを読み込む|Add a person or load a pose
加人|人物を追加|Add person
复制|コピー|Copy
删除|削除|Delete
清空|消去|Clear
清空基础提示词？|共通プロンプトを消去しますか？|Clear the base prompt?
确认清空|消去の確認|Confirm clearing
删除后会自动保存到 LoRA。|削除は LoRA の設定に自動保存されます。|This deletion is saved automatically to the LoRA.
恢复作者原始触发词？|作者の元のトリガーワードに戻しますか？|Restore the author's original trigger words?
撤销|元に戻す|Undo
重做|やり直す|Redo
拖动：关节|ドラッグ：関節|Drag joints
镜像|反転|Mirror
左转 15°|左へ 15°|Rotate left 15°
右转 15°|右へ 15°|Rotate right 15°
放大|拡大|Zoom in
缩小|縮小|Zoom out
画布比例|キャンバス比率|Canvas ratio
从图片读姿势…|画像からポーズを抽出…|Extract pose from image…
打开图库文件夹|ライブラリフォルダーを開く|Open gallery folder
全身、清晰、单人为主的图最容易读准|全身が写った鮮明な単人物画像を推奨|Use a clear full-body image of one person
背景图…|背景画像…|Background image…
清背景|背景を消去|Clear background
网格：开|グリッド：オン|Grid: On
网格：关|グリッド：オフ|Grid: Off
背景浓度|背景の濃さ|Background opacity
姿势名字（存下来以后能直接用）|ポーズ名|Pose name
存进姿势库|ポーズライブラリに保存|Save pose
存 PNG|PNG を保存|Save PNG
发送到出图台|生成画面に送る|Send to generation
添加人物，或从图片读取姿势。|人物を追加するか、画像から抽出。|Add a person or extract a pose.
姿势库|ポーズライブラリ|Pose library
存下来的姿势跟着客户端数据走|保存したポーズはクライアントデータに保存されます|Saved poses are stored with client data
先选一张底图|元画像を選択|Choose a source image
从图库选择参考图，或上传图片|画像を選択またはアップロード|Choose or upload an image
从图库选图…|ライブラリから選択…|Choose from gallery…
上传图片…|画像をアップロード…|Upload image…
最近 24 张，可加载更多|最近の 24 枚|24 recent images
加载更多|さらに読み込む|Load more
提示词|プロンプト|Prompt
从词库挑词|タグライブラリから選ぶ|Choose from tag library
词库|タグライブラリ|Tags
例：sironora_style, Minato Aqua, white maid outfit, on bed|例：sironora_style, Minato Aqua, white maid outfit, on bed|e.g. sironora_style, Minato Aqua, white maid outfit, on bed
长提示词关注度：统计中…|プロンプトを分析中…|Analyzing prompt…
负向|ネガティブ|Negative
负面提示词（已预填，可直接修改）|ネガティブプロンプト（編集可）|Negative prompt (editable)
和生成页共用同一套 LoRA|生成画面と LoRA を共有|Shares LoRA with generation
未使用|未使用|Not used
客户端出图|クライアントで生成|Generated in SD Studio
高清放大|高解像度化|Upscaled image
图像放大|画像のアップスケール|Image upscaling
历史导入（任务单）|履歴からインポート（タスク）|Imported history (task manifest)
历史导入（PNG）|履歴からインポート（PNG）|Imported history (PNG)
停止处理|処理を停止|Stop processing
保存任务无响应，未完成图片已保留，请重试|保存処理が応答しません。未完了の画像を再試行してください|The save task is not responding. Remaining images are selected for retry
批处理进度|一括処理の進捗|Batch progress
无效的批处理请求标识|一括処理の識別子が無効です|Invalid batch request identifier
批处理请求标识与图片不一致|一括処理の識別子と画像が一致しません|The batch request identifier does not match the images
批处理任务繁忙，请稍后重试|一括処理が混み合っています。後で再試行してください|Batch processing is busy. Try again shortly
批处理任务已失效，请重试未完成图片|一括処理の有効期限が切れました。未完了の画像を再試行してください|The batch task expired. Retry the remaining images
每批最多处理256张图片|1回の処理は256枚までです|Each batch can process at most 256 images
负面|ネガティブ|Negative prompt
耗时|所要時間|Elapsed time
文件|ファイル|File
尺寸|サイズ|Size
步数 / CFG|ステップ数 / CFG|Steps / CFG
未启用 LoRA|LoRA 未使用|No LoRA enabled
重绘幅度|変化の強さ|Denoise strength
0.45～0.55 换衣服 / 细节；0.55～0.65 换角色；再高动作会漂|0.45～0.55：衣装・細部、0.55～0.65：キャラクター|0.45–0.55: outfit/details; 0.55–0.65: character
结构控制|構図コントロール|Structure control
用底图控制结构|元画像で構図を固定|Guide structure with source
复制生成页控制|生成画面の設定をコピー|Copy controls from generation
提示词来源 / 最终发送预览|プロンプト内訳・送信内容|Prompt breakdown and preview
自动预注入 / 模板|自動追加・テンプレート|Automatic additions / templates
LoRA 基础词 / 当前衣装|LoRA 基本タグ・衣装|LoRA base tags / outfit
用户手写|手入力|Manual
手写|手入力|Manual
生成成功|生成完了|Generation succeeded
任务已结束，但图库没有可用图片|タスクは終了しましたが、ギャラリーに表示できる画像がありません|Job ended with no available gallery images
电脑已生成，手机图库缓存已关闭|PCで生成済み。端末ギャラリーのキャッシュはオフです|Generated on PC. Phone gallery caching is off
电脑已生成，手机图库同步已暂停|PCで生成済み。端末ギャラリーの同期は一時停止中です|Generated on PC. Phone gallery sync is paused
电脑已生成，手机图库同步遇到错误|PCで生成済み。端末ギャラリーの同期中にエラーが発生しました|Generated on PC. Phone gallery sync encountered an error
电脑已生成，等待同步到手机图库|PCで生成済み。端末ギャラリーへの同期を待機中です|Generated on PC. Waiting for phone gallery sync
连接中断，等待确认任务状态|接続が切断されました。タスクの状態を確認中です|Connection interrupted. Waiting to check job status
参数已填回，种子锁定在 {seed}|設定を復元しました。シードは {seed} に固定されています|Settings restored with seed {seed}
参数已填回，种子设为随机|設定を復元しました。シードはランダムです|Settings restored with a random seed
已复用 {count}/{total} 个 LoRA，未找到：{names}|LoRA を {count}/{total} 件復元しました。見つからない項目：{names}|Restored {count}/{total} LoRAs. Missing: {names}
已复用 {count} 个 LoRA|LoRA を {count} 件復元しました|Restored {count} LoRAs
实际提示词含多个分流token，无法确定单个version，请手动选择|プロンプトに複数のバージョン用トークンがあります。バージョンを手動で選んでください|The prompt contains tokens for multiple versions. Select the version manually
实际提示词无法区分 {versions}|プロンプトから {versions} を区別できません|The prompt does not distinguish {versions}
原分流 {version} 已不存在，请手动选择版本|元のバージョン {version} が見つかりません。バージョンを手動で選んでください|The original version {version} is missing. Select a version manually
按实际提示词还原 {detail}|プロンプトに基づいて復元：{detail}|Restored from the actual prompt: {detail}
历史叠加条目已保留，请在设置中开启 LoRA 多次叠加后使用|過去の重ねがけは保持されています。使用するには設定で LoRA の重ねがけを有効にしてください|Saved LoRA stacks were kept. Enable LoRA stacking in Settings to use them
创作分区|作成メニュー|Creation sections
搜索 Civitai 模型|Civitai モデルを検索|Search Civitai models
生成预览|生成プレビュー|Generation preview
1 张|1 枚|1 image
已选 0 张|0 枚 選択中|0 images selected
网络代理|ネットワークプロキシ|Network proxy
姿势名称|ポーズ名|Pose name
未知错误|不明なエラー|Unknown error
后端未提供失败原因|バックエンドから失敗理由が返されませんでした|The backend did not report a failure reason
显存不足|GPU メモリ不足|GPU ran out of memory
系统内存不足|システムメモリ不足|System ran out of memory
请求超时|リクエストがタイムアウトしました|The request timed out
无法连接后端|バックエンドに接続できません|Could not connect to the backend
后端没有返回图片|バックエンドから画像が返されませんでした|The backend did not return an image
没有选底图|元画像を選択してください|Select a source image
底图文件名不对|元画像のファイル名が無効です|Invalid source image filename
ControlNet 参考图文件名不对|ControlNet 参照画像のファイル名が無効です|Invalid ControlNet reference filename
资源不足，被安全阀拦下|リソース不足のため安全機能が生成を停止しました|Generation was stopped because resources were too low
客户端运行中断，可使用原种子重试|クライアントが中断しました|The client was interrupted
GPU 被其他客户端占用超过 300 秒，已停止本次请求|GPU が他のクライアントで使用中のため、要求を停止しました|The request stopped because another client was using the GPU
文件不存在或不可访问|ファイルが見つからないか、アクセスできません|The file is missing or inaccessible
没有足够的磁盘空间|ディスクの空き容量が不足しています|Not enough disk space
权限不足|アクセス権限がありません|Permission denied
请求参数有误|リクエストの設定が無効です|Invalid request settings
后端返回错误|バックエンドからエラーが返されました|The backend returned an error
无法识别失败原因，详见日志|失敗理由を特定できません。ログを確認してください|Could not identify the cause. See the logs
队列已恢复|キューを再開しました|Queue resumed
队列已暂停|キューは一時停止中です|Queue paused
正在取消任务|タスクをキャンセルしています|Cancelling task
已取消排队任务|待機中のタスクをキャンセルしました|Queued task cancelled
任务不存在|タスクが見つかりません|Task not found
后端未就绪，请恢复后端后再恢复队列|バックエンドが準備できていません。起動後にキューを再開してください|Start the backend before resuming the queue
组名不能为空|グループ名を入力してください|Enter a group name
组名重复|グループ名が重複しています|Duplicate group name
每组前先写一行 [组名]|各グループの先頭に [グループ名] を入力してください|Start each group with a line containing [group name]
至少写一组手工分组|手動グループを 1 つ以上入力してください|Enter at least one manual group
已自动链接|リンクしました|Linked
封面已设为图库 {id}|ライブラリの {id} をカバーに設定しました|Set library image {id} as the cover
参考图已就绪（{size}）|参照画像の準備ができました（{size}）|Reference image is ready ({size})
已挂上姿势「{name}」|ポーズ「{name}」を設定しました|Attached pose “{name}”
已永久删除整组 {count} 张|セットの {count} 枚を完全に削除しました|Permanently deleted all {count} images in the set
已打包 {count} 张（{size} MB），开始下载|{count} 枚をまとめました（{size} MB）。ダウンロードを開始します|Packaged {count} images ({size} MB). Starting download
资源已刷新：{models} 底模 / {loras} LoRA|リソースを更新しました：モデル {models} 件、LoRA {loras} 件|Resources refreshed: {models} models / {loras} LoRAs
已装 v{version}，重启客户端后生效|v{version} をインストールしました。再起動後に反映されます|Installed v{version}. Restart to apply
已经是最新版本（v{public}{internal}）|最新バージョンです（v{public}{internal}）|Up to date (v{public}{internal})
内部版本 {version}|内部バージョン {version}|Internal build {version}
有新版本 v{remote}（当前 v{current}）|v{remote} が利用可能です（現在 v{current}）|v{remote} is available (current v{current})
体积 {size} MB|サイズ {size} MB|Size: {size} MB
检查失败：{reason}|確認に失敗しました：{reason}|Check failed: {reason}
更新中…|更新中…|Updating…
没有可更新的版本|利用可能な更新はありません|No update is available
有新版本 v{remote}（当前 v{current}）—— 打开「目录…」可以更新|v{remote} が利用可能です（現在 v{current}）。フォルダー設定から更新できます|v{remote} is available (current v{current}). Update from folder settings
生成失败|生成失敗|Generation failed
生成失败：{reason}|生成失敗：{reason}|Generation failed: {reason}
出图张数|生成枚数|Image count
选择套装|衣装を選択|Select outfit
已选 LoRA|選択中の LoRA|Selected LoRAs
已加入|追加しました|Added
收起详情|詳細を閉じる|Hide details
永久删除此底模文件并释放空间？删除后无法从回收站恢复。|このモデルを完全に削除して空き容量を増やしますか？ごみ箱から復元できません。|Permanently delete this model to free space? It cannot be restored from the Recycle Bin.
请等生成队列结束后再删除底模|生成キューの完了後にモデルを削除してください|Wait for the generation queue to finish before removing a model
已发送中断|中断を送信しました|Interrupt sent
句子 / 句式|文章・フレーズ|Sentences / phrases
最终发送预览|送信内容|Final prompt
开始重绘|修正を開始|Start inpainting
画笔：涂抹要重画的区域|修正範囲を塗る|Paint the area to edit
画笔|ブラシ|Brush
橡皮：擦掉涂过的区域|塗った範囲を消す|Erase painted areas
橡皮|消しゴム|Eraser
移动：拖动画布（也可按住空格或鼠标中键）|キャンバスを移動|Pan canvas
移动|移動|Pan
清空整个蒙版|マスクを消去|Clear mask
撤销上一笔|直前の操作を取り消す|Undo last stroke
适应窗口|画面に合わせる|Fit to window
适应|フィット|Fit
显示蒙版|マスクを表示|Show mask
选图后标记重绘区域。|画像を選び、修正範囲を塗る。|Choose an image and mark the edit area.
笔刷大小|ブラシサイズ|Brush size
笔刷不透明度|ブラシ不透明度|Brush opacity
笔刷形状|ブラシ形状|Brush shape
圆形|円形|Round
方形|四角形|Square
蒙版羽化|マスクのぼかし|Mask feather
例：large red bow, red ribbon（写「涂过的地方应该长什么样」）|例：large red bow, red ribbon|e.g. large red bow, red ribbon
与文生图共用设置。|生成画面と設定を共有。|Shares generation settings.
底图带透明时：送出去前先合成到幕布色，出图后按原 alpha 装回，结果仍是透明 PNG|元画像の透過を保持|Keep source transparency
保留透明|透過を保持|Keep transparency
展开 / 收起图库|ライブラリを開閉|Toggle gallery
◂ 收起历史图库|◂ ライブラリを閉じる|◂ Hide gallery
历史图库|生成ライブラリ|Image gallery
打开文件夹|フォルダーを開く|Open folder
搜提示词 / 种子|プロンプト・シードを検索|Search prompts / seed
只看收藏|お気に入りのみ|Favorites only
多选|複数選択|Select multiple
多选中|複数選択中|Selecting multiple
要选图片文件|画像ファイルを選んでください|Choose an image file
这张是 HEIC 格式，先在相册里转成 JPG 再选|HEIC 画像は JPG に変換してから選んでください|Convert this HEIC image to JPG before selecting it
参考图太大了（上限 12 MB）|参照画像が大きすぎます（上限 12 MB）|Reference image exceeds 12 MB
姿势模块没加载好，刷新页面再试|ポーズ機能を読み込めませんでした。ページを更新してください|Pose tools did not load. Refresh the page
挂姿势失败|ポーズを設定できませんでした|Could not attach pose
收藏失败|お気に入りに追加できませんでした|Could not save favorite
触发词已复制|トリガーワードをコピーしました|Trigger words copied
复制失败|コピーできませんでした|Copy failed
先点卡片勾选|先にカードを選択してください|Select a card first
重新开始下载|ダウンロードを再開します|Restarting download
先勾选要用的 LoRA（上面的卡片点一下）|使う LoRA をカードから選択してください|Select a LoRA card first
同步失败|同期に失敗しました|Sync failed
已取消 LoRA 选择|LoRA の選択を解除しました|LoRA selection cleared
先写提示词|プロンプトを入力してください|Enter a prompt first
后端没在运行|バックエンドが起動していません|The backend is not running
已排队|キューに追加しました|Queued
完成|完了|Completed
已永久删除|完全に削除しました|Permanently deleted
部分图片未删除，请检查后重试|一部の画像を削除できませんでした。確認して再試行してください|Some images could not be deleted. Check and retry
先选几张|画像を選択してください|Select images first
已加入高清队列（通常 3～8 秒）|高解像度化をキューに追加しました（通常 3～8 秒）|Upscale queued (usually 3–8 seconds)
提示词库读取失败|タグライブラリを読み込めませんでした|Could not load the tag library
目录不能空|フォルダーを指定してください|Enter a folder path
后端目录已保存，重启客户端后生效|バックエンドのフォルダーを保存しました。再起動後に反映されます|Backend folder saved. Restart to apply
后端的 LoRA 目录|バックエンドの LoRA フォルダー|Backend LoRA folder
切换后端|バックエンドを切り替え|Switch backend
切换到 {backend}|{backend} に切り替え|Switch to {backend}
切换到 {backend}？保存后需要重新启动 SD出图台。|{backend} に切り替えますか？保存後に SD Studio を再起動してください。|Switch to {backend}? Restart SD Studio after saving.
后端已保存，请重新启动客户端|バックエンドを保存しました。クライアントを再起動してください|Backend saved. Restart the client.
后端已保存，重新启动 SD出图台 后生效|バックエンドを保存しました。SD Studio を再起動すると反映されます|Backend saved. Restart SD Studio to apply.
（ComfyUI 通过统一出图台适配层运行，切换后需重启客户端）|（ComfyUI は共通生成 UI のアダプター経由で動作します。切り替え後はクライアントを再起動してください）|(ComfyUI runs through the unified generation UI adapter. Restart the client after switching.)
切换失败：{reason}|切り替えに失敗しました：{reason}|Switch failed: {reason}
手动指定|手動指定|Manually selected
上次扫到的（缓存）|前回検出（キャッシュ）|Last scan (cached)
刚扫到的|今回検出|Just scanned
正在运行的后端|実行中のバックエンド|Running backend
（settings.json 里填的）|（settings.json で指定）|(set in settings.json)
已找到后端|バックエンドを検出|Backend found
没找到 SD 后端|SD バックエンドが見つかりません|SD backend not found
Python：{path}|Python：{path}|Python: {path}
来源：{source}|提供元：{source}|Source: {source}
读取失败：{reason}|読み込みに失敗しました：{reason}|Load failed: {reason}
正在拉起 A1111，冷启动约 56 秒，请稍等|A1111 を起動中です。約 56 秒かかります|Starting A1111. Allow about 56 seconds
正在拉起 {backend}，首次启动可能需要约 1 分钟，请稍等|{backend} を起動中です。初回は約 1 分かかる場合があります|Starting {backend}. The first launch may take about one minute.
已套用 {model} 推荐参数|{model} の推奨設定を適用しました|Applied recommended settings for {model}
Anima · 推荐 896×1152；Turbo 用 8–12 步、CFG 1.5、ER SDE / Simple。模型权重为非商业授权。|Anima · 896×1152 推奨。Turbo は 8–12 ステップ、CFG 1.5、ER SDE / Simple。モデルの重みは非商用ライセンスです。|Anima · Recommended 896×1152. Turbo: 8–12 steps, CFG 1.5, ER SDE / Simple. Model weights use a non-commercial license.
{backend} 后端没在运行 —— 点右上角「启动后端」，起来之后这里自动就能用|{backend} バックエンドが停止しています。右上の「バックエンドを起動」を押すと、起動後に使えます|The {backend} backend is stopped. Choose Start backend in the top-right corner to enable this.
后端已经在重启中|バックエンドは再起動中です|The backend is already restarting
后端正在重启，不能关闭|バックエンドを再起動中のため停止できません|The backend is restarting and cannot be stopped.
正在重启后端：先停旧的再拉新的，约 1 分钟|バックエンドを再起動中：旧プロセスを停止して新しく起動します。約 1 分かかります|Restarting the backend: stopping the old process and launching a new one. About one minute.
后端已就绪|バックエンドの準備ができました|The backend is ready
重启没成功|再起動に失敗しました|Restart failed
正在关闭后端…|バックエンドを停止しています…|Stopping the backend…
后端已关闭|バックエンドを停止しました|Backend stopped
关闭后端失败|バックエンドを停止できませんでした|Could not stop the backend
端口被其他程序占用，未停止|ポートが別のプログラムに使用中のため停止しませんでした|The port is used by another program; the backend was not stopped
后端进程已结束，但端口尚未释放|バックエンドのプロセスは終了しましたが、ポートはまだ解放されていません|The backend process exited, but the port is still in use
ComfyUI 关闭超时|ComfyUI の停止がタイムアウトしました|ComfyUI shutdown timed out
无本客户端启动的 ComfyUI 进程|このクライアントが起動した ComfyUI プロセスはありません|No ComfyUI process was started by this client
已拉起，仍在加载，稍后自动就绪|起動しました。まだ読み込み中です。準備ができ次第利用できます|Started. It is still loading and will become ready automatically
已按词库分类顺序重排|タグライブラリの分類順に並べ替えました|Sorted by library category
提示词已经是有序的|プロンプトはすでに並べ替え済みです|The prompt is already sorted
已在资源管理器里选中该文件|エクスプローラーでファイルを選択しました|File selected in Explorer
已打开图片目录|画像フォルダーを開きました|Opened the image folder
关注度设置没保存|アテンション設定を保存できませんでした|Attention settings could not be saved
图库读取失败|ライブラリを読み込めませんでした|Could not load the library
资源扫描失败|リソースのスキャンに失敗しました|Resource scan failed
已切换电脑后端，图生图和局部重绘草稿已清空|接続先を変更し、画像生成と部分修正の下書きを消去しました|PC changed. Image-to-image and inpainting drafts cleared
最多 3 个控制，请先移除一个|参照コントロールは最大 3 個です。先に 1 個削除してください|Up to three controls are allowed. Remove one first
图库分页脚本没加载出来，请刷新页面|ライブラリを読み込めませんでした。ページを更新してください|Library pagination did not load. Refresh the page
上传失败|アップロードに失敗しました|Upload failed
提交失败|送信に失敗しました|Submission failed
LoRA 库没加载出来（app.js 还没就绪）|LoRA ライブラリを読み込めませんでした|The LoRA library did not load
词库没加载出来（app.js 还没就绪）|タグライブラリを読み込めませんでした|The tag library did not load
撤销「{name}」的这条授权？使用该授权的 App 将无法继续连接。|「{name}」の認証を取り消しますか？この認証を使うアプリは接続できなくなります。|Revoke access for “{name}”? Apps using this authorization will lose access.
已删除|削除しました|Deleted
提示词不能空|プロンプトを入力してください|Enter a prompt
没搜到，换个词试试|見つかりませんでした。別のキーワードを試してください|No matches. Try another keyword
词库是空的|タグライブラリは空です|The tag library is empty
缺少版本名称|バージョン名を入力してください|Enter a version name
缺少提示词|プロンプトを入力してください|Enter a prompt
未识别到可分组的作者提示词，已保留来源词|分類できる作者のタグが見つからないため、元のタグを保持しました|No groupable creator tags found. The original tags were kept.
版本名称|バージョン名|Version name
这组互斥提示词|この衣装専用のプロンプト|Prompts specific to this outfit
例如 校服 / 私服 / 泳装|例：制服・私服・水着|For example, uniform / casual wear / swimsuit
只填这一套衣装的触发词|この衣装のトリガーワードだけを入力|Enter trigger words for this outfit only
当前只有基础第0套。需要多套衣服时点「添加衣装版本」。|現在は共通のセット 0 のみです。衣装を追加するには「衣装を追加」を押してください。|Only base set 0 is present. Use Add outfit to add more outfits.
提示词里没有这个词|このタグはプロンプトにありません|This tag is not in the prompt
已取消自定义组合|カスタムの組み合わせを解除しました|Removed custom combination
这个自定义组合已经不在提示词里|この組み合わせはプロンプトにありません|This combination is no longer in the prompt
已经在提示词里了|すでにプロンプトにあります|Already in the prompt
从提示词里取消这个词|このタグをプロンプトから削除|Remove this tag from the prompt
取消这个自定义组合所贡献的全部 tag|このカスタムの組み合わせが追加したタグを削除|Remove all tags added by this custom combination
已保存修改|変更を保存しました|Changes saved
已加入自定义|カスタムに追加しました|Added to custom tags
全选|すべて選択|Select all
收藏|お気に入り|Favorite
取消收藏|お気に入りを解除|Unfavorite
导出 ZIP|ZIP で書き出す|Export ZIP
退出多选|選択を終了|Exit selection
例：masterpiece, best quality, 1girl, solo, ...|例：masterpiece, best quality, 1girl, solo, ...|e.g. masterpiece, best quality, 1girl, solo, ...
只对第二块起、没有显式权重的词加温和权重；手写的 (tag:1.2) 不会被覆盖|後半の重み未指定タグのみ補正|Boost later tags with no explicit weight
后段词温和提权|後半のタグを軽く強調|Boost later tags
每组张数|1 組の枚数|Images per batch
4 张一组|4 枚 1 組|4 per batch
生成|生成|Generate
中断|中断|Interrupt
一组图片|画像セット|Image set
删除整组|セットを削除|Delete set
返回图库|ライブラリに戻る|Back to gallery
上一张（← 方向键）|前の画像（←）|Previous image (←)
下一张（→ 方向键）|次の画像（→）|Next image (→)
详情|詳細|Details
图片详情|画像の詳細|Image details
一键高清|高解像度化|Upscale
出图时高清放大|生成時に高解像度化|High-resolution upscale during generation
需要安装放大模型|アップスケールモデルが必要です|An upscale model is required
默认底模|既定のベースモデル|Default base model
默认放大算法|既定のアップスケール方式|Default upscaler
默认采样器|既定のサンプラー|Default sampler
默认调度器|既定のスケジューラー|Default scheduler
面部检测模型|顔検出モデル|Face detection model
手部检测模型|手の検出モデル|Hand detection model
{label}「{wanted}」本机没有，已改用「{now}」|{label}「{wanted}」が見つからないため「{now}」を使用します|{label} “{wanted}” was unavailable. Using “{now}”.
{label}「{wanted}」本机没有，而且一个可用的都没有|{label}「{wanted}」が見つかりません。利用可能な候補もありません|{label} “{wanted}” was unavailable and no alternatives were found.
没设{label}，已用「{now}」|{label}が未設定のため「{now}」を使用します|{label} was unset. Using “{now}”.
未找到放大模型「{wanted}」，已选用内置缩放「{now}」|アップスケールモデル「{wanted}」が見つからないため、内蔵の「{now}」を使用します|Upscale model “{wanted}” was unavailable. Using built-in “{now}” resizing.
ADetailer 扩展没装：面部/手部修复这一块用不了|ADetailer が未導入のため、顔と手の補正を使用できません|Face and hand refinement requires ADetailer.
；|。| · 
，共 {count} 项|（全 {count} 件）| ({count} notices)
需要安装 CodeFormer 权重|CodeFormer の重みが必要です|CodeFormer weights are required
请先启动后端|先にバックエンドを起動してください|Start the backend first
需要安装对应的检测模型|対応する検出モデルが必要です|The matching detection model is required
高清放大适用于纯文生图|高解像度化はテキストからの生成で使用できます|High-resolution upscale is available for text-to-image
需要安装 ControlNet 模型和对应预处理权重|ControlNet モデルと対応する前処理の重みが必要です|ControlNet models and matching preprocessing weights are required
复用参数|設定を再利用|Reuse settings
连同种子一起复用，能一模一样地复现|同じシードで再生成|Regenerate with the same seed
同种子重跑|同じシードで再生成|Regenerate with seed
下载|ダウンロード|Download
所在文件夹|保存フォルダー|Containing folder
放大倍率|拡大倍率|Scale
放大算法|アップスケーラー|Upscaler
面部修复强度|顔補正の強さ|Face repair strength
细节补正强度|ディテール補正の強さ|Detail refinement strength
高清重绘|高画質化|Image enhancement
开始高清重绘|高画質化を開始|Enhance image
放大当前图片，可选修复人脸。|現在の画像を拡大し、必要に応じて顔を補正します。|Upscale the current image with optional face restoration.
放大当前图片，可选用扩散模型补正全图细节。|現在の画像を拡大し、必要に応じて拡散モデルで細部を補正します。|Upscale the current image with optional diffusion detail refinement.
0% 关闭。数值越大，修复结果混入越多。|0% でオフ。値を上げるほど補正結果を強く反映します。|0% turns it off. Higher values blend in more of the restored face.
0% 关闭（纯超分放大）。20%–35% 推荐，过高会改变原图构图。|0% でオフ（純粋な拡大のみ）。20%〜35% を推奨、高すぎると構図が変わります。|0% turns it off (upscale only). 20%–35% recommended; higher values may alter composition.
0 = 关闭|0 = オフ|0 = Off
LoRA 库|LoRA ライブラリ|LoRA library
搜索名称 / 触发词|名前・トリガーワードで検索|Search names / trigger words
在线搜索|オンライン検索|Online search
筛选|絞り込み|Filters
分类|カテゴリ|Category
全部 LoRA|すべての LoRA|All LoRA
全部|すべて|All
只看已收藏的 LoRA|お気に入りの LoRA のみ|Favorite LoRA only
只训了 UNet（画风 / 画面那半）：触发词认不出来也照样出画面效果|UNet のみ|UNet only
只训了 Anima 的 DiT（画风 / 画面那半）：触发词认不出来也照样出画面效果|Anima の DiT のみ|Anima DiT only
只训了文本编码器 TE：几乎不改画面，改的是提示词权重，要靠触发词生效|テキストエンコーダーのみ|Text encoder only
UNet 和文本编码器都训了|UNet とテキストエンコーダー|UNet and text encoder
Anima 的 DiT 和文本编码器都训了|Anima の DiT とテキストエンコーダー|Anima DiT and text encoder
从权重键名认不出训的是哪一半（LyCORIS / 老格式等）|学習対象を特定できません|Training target unavailable
未识别|未識別|Unknown
搜索在线模型|オンラインモデルを検索|Search online models
名称、关键词或模型链接|名前・キーワード・モデル URL|Name, keyword or model URL
搜索|検索|Search
来源|提供元|Source
类型|種類|Type
不限底模|ベースモデル指定なし|Any base model
仅显示当前底模系列|現在のモデル系列のみ|Current model family only
下载选中|選択項目をダウンロード|Download selected
LoRA 信息|LoRA 情報|LoRA info
主生成模型与 TE 分别调节；只训练主生成模型的 LoRA 使用单个总权重。点击封面可放大原图。|主生成モデルと TE は個別調整。主生成モデルのみの場合は単一の重み。|Adjust the main model and TE separately. Main-model-only LoRAs use one weight.
选择此 LoRA|この LoRA を選択|Select this LoRA
LoRA 原始封面|LoRA の元カバー|Original LoRA cover
原图|元画像|Original
选封面：|カバーを選択：|Choose cover:
搜提示词 / 底模 / 标签|プロンプト・モデル・タグを検索|Search prompt / model / tags
清除封面|カバーを消去|Clear cover
取消|キャンセル|Cancel
选择图片作为封面。|カバー画像を選ぶ。|Choose a cover image.
加载更多图片|画像をさらに読み込む|Load more images
分块|ブロック|Blocks
固定词与分块：|固定語とブロック：|Fixed prompt and blocks:
基础始终输入；1、2、3… 按作者原文顺序保存，使用时单选一个分块。|ベースは常に入力されます。1、2、3…は作者の原文順に保存され、使用時は1ブロックを選択します。|The base prompt is always included. Blocks 1, 2, 3… keep the author’s order and one block is selected at a time.
基础 · 固定提示词|ベース · 固定プロンプト|Base · Fixed prompt
分块 {number}|ブロック {number}|Block {number}
作者原始分块：基础固定输入 + {count} 个单选分块（当前：{current}）|作者の元ブロック：ベース固定入力 + {count} 個の単一選択ブロック（選択中：{current}）|Author blocks: base prompt + {count} single-select block(s) (current: {current})
固定输入：{fixed}；分块 {count} 个（当前 {current}）|固定入力：{fixed}；ブロック {count} 個（選択中 {current}）|Base prompt: {fixed}; {count} block(s) (current {current})
未设置|未設定|Not set
＋ 添加分块|＋ ブロックを追加|＋ Add block
分块名称|ブロック名|Block name
本块提示词|このブロックのプロンプト|Block prompt
加入基础|ベースに追加|Add to base
当前没有作者分块；基础固定输入仍会作为这份 LoRA 的固定提示词。|作者ブロックはありません。ベース固定入力は引き続きこの LoRA に適用されます。|No author blocks are available. The base prompt is still applied for this LoRA.
基础固定输入始终追加；作者原始分块共 {count} 个，使用时单选其中一块。|ベース固定入力は常に追加されます。作者の元ブロックは {count} 個あり、使用時は1つを選択します。|The base prompt is always included. Select one of {count} author blocks.
没有作者分块，基础固定输入可手工填写|作者ブロックはありません。ベース固定入力を手動で入力できます|No author blocks; edit the base prompt manually
将分块“{name}”的提示词追加到基础？|ブロック「{name}」のプロンプトをベースに追加しますか？|Append the “{name}” block prompt to the base?
确认追加到基础|ベースへの追加を確認|Confirm adding to base
当前基础提示词会保留，新内容追加在末尾。|現在のベースプロンプトを保持し、末尾に追記します。|The current base prompt is kept and the new content is appended.
追加|追加|Add
确认删除分块|ブロックを削除しますか？|Confirm deleting block
删除分块“{name}”？|ブロック「{name}」を削除しますか？|Delete block “{name}”?
只会从当前编辑中移除；点击“保存”后才会写入 LoRA。|現在の編集からのみ削除されます。「保存」を押すと LoRA に反映されます。|Removes it from this edit only; choose Save to write the change to the LoRA.
保存触发词|トリガーワードを保存|Save trigger words
触发词已保存|トリガーワードを保存しました|Trigger words saved
提示词保存成功|プロンプトを保存しました|Prompts saved
已填入上次种子：{seed}|前回のシードを入力しました：{seed}|Applied last seed: {seed}
暂无可复用的上次种子|再利用できる前回のシードがありません|No previous seed available yet
保存触发词失败：{reason}|トリガーワードを保存できませんでした：{reason}|Could not save trigger words: {reason}
已恢复作者原始触发词|作者の元トリガーワードを復元しました|Restored the author trigger words
编辑基础固定输入与作者触发词|ベース固定入力と作者のトリガーワードを編集|Edit the base prompt and author trigger words
保存|保存|Save
从作者元数据重新分流，并清除当前手工覆盖|作者メタデータで再分類|Reclassify from author metadata
重新自动分流|自動分類をやり直す|Reclassify
删除 LoRA：|LoRA を削除：|Delete LoRA:
删除底模|ベースモデルを削除|Delete checkpoint
清除失败历史|失敗履歴を消去|Clear failure history
重跑|再試行|Retry
已清除失败历史|失敗履歴を消去しました|Failure history cleared
无法清除失败历史|失敗履歴を消去できませんでした|Could not clear failure history
以下文件将永久删除并释放空间，无法从回收站恢复。|以下のファイルを完全に削除します。ごみ箱から復元できません。|These files will be permanently deleted to free space and cannot be restored from the Recycle Bin.
已跳过 LoRA 目录之外的文件：{files}|LoRA フォルダー外のファイルをスキップしました：{files}|Skipped files outside the LoRA folders: {files}
确认删除 {name} 的 {count} 个文件|{name} のファイル {count} 件を削除することを確認|Confirm deletion of {count} files for {name}
已处理 {count} 个文件|{count} 件のファイルを処理しました|Processed {count} files
{count} 个已移到回收站|{count} 件をごみ箱へ移動しました|Moved {count} to the Recycle Bin
{count} 个已加上 .deleted 后缀|{count} 件に .deleted を付けました|Added .deleted to {count} files
{count} 个删除失败|{count} 件の削除に失敗しました|Could not delete {count} files
{count} 个删除失败：{details}|{count} 件の削除に失敗しました：{details}|Could not delete {count} files: {details}
删除中…|削除中…|Deleting…
正在确认删除结果…|削除結果を確認中…|Checking deletion…
未能确认是否已删除，请刷新模型列表后再试|削除を確認できませんでした。モデル一覧を更新してから再試行してください|Could not confirm deletion. Refresh the model list before retrying
清除|消去|Clear
下面这些文件会被移到回收站（回收站不可用时改名为|対象ファイルをごみ箱へ移動します。利用できない場合は|Files will be moved to the Recycle Bin or renamed to
，不会凭空消失）：|に変更します：|:
我知道这会把这个 LoRA 的所有快照一起删掉|この LoRA の全バージョンを削除することを確認|I understand this removes all versions of this LoRA
目录与后端设置|フォルダーとバックエンド|Folders and backend
SD 后端|SD バックエンド|SD backend
后端|バックエンド|Backend
读取中…|読み込み中…|Loading…
手动指定后端目录|バックエンドのフォルダー|Backend folder
（更改后重启）|（変更後に再起動）|(restart after changes)
留空 = 自动探测|空欄で自動検出|Blank = auto-detect
客户端版本|クライアントバージョン|Client version
客户端版本（公开 / 内部）|クライアントバージョン（公開 / 内部）|Client version (public / internal)
更新地址|更新 URL|Update URL
留空 = 不检查更新|空欄で更新確認なし|Blank = no update checks
还没填更新地址（目录与后端设置里可以填）|更新 URL が未設定です（フォルダーとバックエンド設定で入力できます）|No update URL configured (set one in Folders and backend).
扫描目录（每行一个）|検索フォルダー（1 行に 1 件）|Scan folders (one per line)
A1111 的 LoRA 目录|A1111 の LoRA フォルダー|A1111 LoRA folder
自动链接 LoRA|LoRA を自動リンク|Automatically link LoRA
留空 = 匿名下载|空欄で匿名ダウンロード|Blank = anonymous downloads
出网代理|外部接続プロキシ|Outbound proxy
（Civitai 搜索与下载）|（Civitai の検索とダウンロード）|(Civitai search and downloads)
留空 = 自动（系统代理）|空欄でシステムプロキシを使用|Blank = system proxy
保存并刷新|保存して更新|Save and refresh
停掉 A1111 再重新拉起来，约 1 分钟|A1111 を再起動（約 1 分）|Restart A1111 (about 1 min)
检查更新|更新を確認|Check for updates
立即更新|今すぐ更新|Update now
导出日志|ログをエクスポート|Export logs
正在导出日志…|ログをエクスポート中…|Exporting logs…
日志已导出，分享前请检查内容|ログをエクスポートしました。共有前に内容を確認してください|Logs exported. Review them before sharing.
日志导出失败|ログのエクスポートに失敗しました|Could not export logs
搜索：中文 / 日本語 / English|検索：中文 / 日本語 / English|Search: 中文 / 日本語 / English
提示词库|タグライブラリ|Tag library
自定义提示词|カスタムタグ|Custom tags
标签（英文逗号分隔）|タグ（半角カンマ区切り）|Tags (comma-separated)
添加|追加|Add
保存修改|変更を保存|Save changes
取消修改|編集を取り消す|Cancel editing
暂无自定义词条|カスタムタグはまだありません|No custom tags yet
已选词条|選択中のタグ|Selected tags
LoRA 触发词 → 自定义词条 → 词库词；手写的词不动|LoRA → カスタム → ライブラリ。手入力は維持|LoRA → custom → library. Manual tags stay in place
重排顺序|並べ替え|Reorder
点 ✕ 从提示词移除。|✕ でプロンプトから削除。|Select ✕ to remove from the prompt.
复合词|複合タグ|Compound tag
插入组合|組み合わせを追加|Insert combination
取消组合|組み合わせを解除|Cancel combination
收起|折りたたむ|Collapse
展开|展開|Expand
组合|組み合わせる|Combine
颜色|色|Color
花纹|柄|Pattern
材质|素材|Material
装饰|装飾|Decoration
版型|シルエット|Cut
修饰语|修飾語|Modifier
请选择修饰语|修飾語を選択|Select modifiers
先点服装词旁的「组合」选择对象|衣装タグの「組み合わせる」から対象を選択してください|Choose Combine beside a clothing tag first
先选择对象和修饰语|対象と修飾語を選択してください|Choose a clothing tag and modifiers first
输入位置已切换，请重新选择组合对象|入力先が変わりました。組み合わせるタグを選び直してください|The prompt target changed. Select the clothing tag again
提示词里还没有内容。点下面的条目就会加进提示词；自定义多 tag 组合会作为一组显示和撤回。|まだタグがありません。下の項目を押すとプロンプトに追加されます。カスタムの複数タグは 1 つの組み合わせとして追加・解除できます。|No tags selected yet. Choose an item below to add it. Custom multi-tag combinations appear and clear as one group.
点词条旁的「组合」，选择修饰语后插入。|タグ横の「組み合わせる」から修飾語を選んで追加します。|Choose Combine beside a tag, then select modifiers to insert.
用保存的姿势|保存済みポーズを使う|Use a saved pose
正在读姿势库…|ポーズを読み込み中…|Loading poses…
还没有存过姿势|保存したポーズはまだありません|No saved poses yet
创作|制作|Create
运行状态|稼働状況|System status
后端就绪|バックエンド準備完了|Backend ready
模型与 LoRA|モデルと LoRA|Models & LoRA
参数|パラメーター|Parameters
参考控制|参照コントロール|Reference controls
模型与兼容性|モデルの互換性|Model compatibility
使用说明|使用方法|Help
创作设置|制作設定|Creation settings
展开或收起历史图库|生成ライブラリを開閉|Toggle gallery
请先更新安卓壳，再使用此设置|Android アプリを更新してから、この設定を使用してください|Update the Android app before using this setting
已开启 · 每份权重独立设置|オン · 各 LoRA の重みを個別に設定|On · Separate weight per LoRA
已关闭 · 每个 LoRA 仅使用第一份|オフ · 各 LoRA は最初の 1 件のみ使用|Off · Use only the first entry per LoRA
设置未保存，请更新或重启客户端后重试|設定を保存できませんでした。クライアントを更新または再起動して再試行してください|Settings were not saved. Update or restart the client and try again.
本机已保存，连接电脑后同步|この端末に保存しました。PC に接続すると同期されます|Saved on this device and will sync when connected
已开启 LoRA 多次叠加|LoRA の重ね掛けを有効にしました|LoRA stacking enabled
已关闭，附加条目已暂停使用|無効にしました。追加項目は一時停止中です|Disabled. Additional entries are paused.
返回功能|ツールに戻る|Back to tools
今天，想画些什么|何を描きますか|What will you create
今天，想画些什么？|何を描きますか？|What will you create?
？|？|?
从一句描述开始，把灵感变成画面。|プロンプトを入力して生成。|Enter a prompt to generate.
电源未知|電源状態不明|Power unknown
已接电源|AC 接続|AC power
电脑连接与供电状态|PC の接続・電源状態|PC connection and power
未连接电脑|PC に未接続|PC disconnected
已连接电脑|PC 接続済み|PC connected
本地模式|ローカルモード|Local mode
电脑在线|PC 接続済み|PC online
电脑离线|PC に未接続|PC offline
正在连接…|接続中…|Connecting…
在线|オンライン|Online
离线|オフライン|Offline
稍后重试|後で再試行|Try again later
重试|再試行|Retry
重试封面|カバーを再試行|Retry cover
复制触发词|トリガーワードをコピー|Copy trigger words
打开网页|ウェブページを開く|Open web page
训练组件 · 待检查|学習対象 · 未確認|Training target · unchecked
展开详情查看训练组件|詳細で学習対象を確認|Open details for training target
请求过于频繁，请在 {seconds} 秒后重试|アクセス制限中です。{seconds} 秒後に再試行してください|Rate limited. Retry in {seconds} seconds.
训练组件 · 检查中|学習対象 · 確認中|Training target · checking
训练组件 · UNet|学習対象 · UNet|Training target · UNet
训练组件 · DiT|学習対象 · DiT|Training target · DiT
训练组件 · TE|学習対象 · TE|Training target · TE
训练组件 · UNet+TE|学習対象 · UNet+TE|Training target · UNet+TE
训练组件 · DiT+TE|学習対象 · DiT+TE|Training target · DiT+TE
训练组件 · 未能识别|学習対象 · 未識別|Training target · unknown
大小未知|サイズ不明|Unknown size
查看原页|元ページを見る|View source page
尚未选择 LoRA。|LoRA が選択されていません。|No LoRA selected.
没找到匹配的 LoRA|条件に合う LoRA が見つかりません|No matching LoRA found
返回本地|ローカルに戻る|Back to local
输入名称、关键词或粘贴模型链接|名前・キーワード・モデル URL を入力|Enter a name, keyword or model URL
匹配当前底模|現在のベースモデルに一致|Match current base model
搜索未完成|検索が完了しませんでした|Search did not complete
未命名模型|名前のないモデル|Unnamed model
原图加载中…|元画像を読み込み中…|Loading original image…
点击放大原图|クリックして元画像を表示|Click to open the original
换封面|カバーを変更|Change cover
选封面|カバーを選択|Choose cover
未识别出触发词（可以自己填）|トリガーワードを識別できません（手入力可）|No trigger words detected (you can enter them)
收藏状态没有保存|お気に入り状態を保存できませんでした|Favorite state was not saved
已收藏 LoRA|LoRA をお気に入りに追加しました|LoRA favorited
已取消收藏|お気に入りを解除しました|Unfavorited
当前资源还不适合继续|現在のリソース状態では続行できません|Current resource state cannot continue
队列已恢复；失败任务可点原种子重试|キューを再開しました。失敗したタスクは元のシードで再試行できます|Queue resumed; failed jobs can retry with the original seed
选择模型版本|モデルのバージョンを選択|Choose model version
搜索中…|検索中…|Searching…
正在加载推荐…|おすすめを読み込み中…|Loading recommendations…
请更新电脑版以加载推荐|おすすめを表示するには PC 版を更新してください|Update the desktop app to load recommendations
请检查与电脑的连接|PC との接続を確認してください|Check the connection to your PC
无法连接在线目录，请重试|オンラインカタログに接続できません。再試行してください|Cannot reach the online catalog. Try again.
无法加载在线目录，请重试|オンラインカタログを読み込めません。再試行してください|Cannot load the online catalog. Try again.
请输入名称、标签或作者|名前、タグ、または作者を入力してください|Enter a name, tag, or creator
请粘贴 Civitai 模型或版本链接|Civitai のモデルまたはバージョンの URL を貼り付けてください|Paste a Civitai model or version URL
请使用具体模型链接，如 /models/123|個別モデルの URL を使用してください（例 /models/123）|Use a specific model URL, such as /models/123
没有找到底模|ベースモデルが見つかりません|No base models found
自定义|カスタム|Custom
人物|人物|Character
衣着|服装|Clothing
动作|動作|Action
构图|構図|Composition
表情|表情|Expression
五官变化|目・口・眉|Facial features
瞳|瞳|Eyes
发型|髪型|Hairstyle
发色|髪色|Hair color
发长与刘海|髪の長さ・前髪|Length & bangs
造型发型|ヘアスタイル|Hairstyles
全身姿势|全身ポーズ|Body poses
手势动作|手・腕の動作|Hand gestures
穿着状态|着衣状態|Clothing state
视线|視線|Gaze
互动|相互動作|Interaction
体位|体位|Position
亲密行为|親密な行為|Intimacy
多人|複数人|Multiple people
情趣用品|アダルト用品|Adult items
体液|体液|Fluids
取景范围|フレーミング|Framing
摄影技巧|撮影技法|Photography
角度|アングル|Angle
画面|画面|Rendering
特殊效果|特殊効果|Effects
情境|シチュエーション|Scenario
背景|背景|Background
室内背景|室内背景|Indoor
室外背景|屋外背景|Outdoor
基础主体|基本の被写体|Subjects
体型|体型|Body type
身体特征|身体的特徴|Body features
胸部・乳首|胸・乳首|Chest & nipples
阴部|性器|Genitals
耳・羽・角|耳・翼・角|Ears, wings & horns
上装|トップス|Tops
下装|ボトムス|Bottoms
连衣裙・连体服|ワンピース・つなぎ|Dresses & one-pieces
外套|アウター|Outerwear
成套服饰・风格|衣装・スタイル|Outfits & styles
内衣|下着|Underwear
泳装|水着|Swimwear
袜・鞋|靴下・靴|Socks & shoes
头部饰品|頭部アクセサリー|Head accessories
身体配饰|身体アクセサリー|Body accessories
随身物品|持ち物|Personal items
服装细节|服装のディテール|Clothing details
其它|その他|Other
強度 / denoise|変化の強さ|Denoise strength
打开图库目录|ライブラリフォルダーを開く|Open gallery folder
正在加载…|読み込み中…|Loading…
加载中…|読み込み中…|Loading…
正在下载…|ダウンロード中…|Downloading…
下载中|ダウンロード中|Downloading
下载完成|ダウンロード完了|Download complete
下载失败|ダウンロード失敗|Download failed
未下载|未ダウンロード|Not downloaded
已下载|ダウンロード済み|Downloaded
正在生成…|生成中…|Generating…
处理中…|処理中…|Working…
正在保存…|保存中…|Saving…
已保存|保存済み|Saved
已复制|コピーしました|Copied
没有结果|結果なし|No results
正在检查更新…|更新を確認中…|Checking for updates…
已是最新版本|最新バージョンです|Up to date
已连接|接続済み|Connected
未配对|未ペアリング|Not paired
配对|ペアリング|Pair
电脑连接|PC 接続|PC connection
确认|確認|Confirm
确定|OK|OK
返回|戻る|Back
删除选中|選択項目を削除|Delete selected
当前模型|現在のモデル|Current model
触发词|トリガーワード|Trigger words
重量|重み|Weight
权重|重み|Weight
默认|既定|Default
模型|モデル|Model
启用|有効|Enable
停用|無効|Disable
使用中|使用中|In use
已导入|読み込み済み|Imported
在线目录未连接|オンラインカタログは未接続です|Online catalog is offline
搜索模型|モデルを検索|Search models
＋ 参考图|＋ 参考画像|＋ Reference image
改触发词|トリガーワードを編集|Edit trigger words
按作者 description 的明确标题 / 分行分组|作者の説明にある見出し・改行で分類|Grouped by headings and line breaks in the creator’s description
未找到作者明确分行结构，使用原始触发词（不分组）|作者による分類がないため、元のトリガーワードを使用|Using the original, ungrouped trigger words
原始触发词（不分组）：整份写入，不做衣装切换|元のトリガーワードをまとめて使用|Use all original trigger words
按衣装分组：角色基础词 + 当前所选衣装|キャラクター基本タグと選択中の衣装タグ|Base character tags and selected outfit
按作者 trainedWords 明确分行：首行人物基础，其余每行一套衣装|作者のトリガーワードを基本タグと衣装別に分類|Creator trigger words grouped into base tags and outfits
每行自带独立 token，整行作为一套，互斥不叠加|各行が独立したセット。重ね掛けなし|Each line is a separate, mutually exclusive set
改这个 LoRA 的触发词（实装时自动写进提示词的那份）|適用時にプロンプトへ追加するトリガーワードを編集|Edit trigger words added to the prompt when applied
需同步到 A1111|A1111 への同期が必要|Needs A1111 sync
需同步|同期が必要|Needs sync
未导入|未読み込み|Not imported
原始|元|Original
收起列表|リストを閉じる|Collapse list
共有 LoRA|LoRA を共有|Shared LoRA
收藏 LoRA|LoRA をお気に入りに追加|Favorite LoRA
取消收藏 LoRA|LoRA をお気に入りから削除|Unfavorite LoRA
关闭预览|プレビューを閉じる|Close preview
先选底图|元画像を選択|Choose a source image
底图：刚上传的图片|元画像：アップロード画像|Source: uploaded image
底图读取失败|元画像を読み込めません|Could not load source image
底图导入失败|元画像を取り込めません|Could not import source image
这张底图读不出来|元画像を読み込めません|Could not load source image
手机本地图库|端末内ライブラリ|Local gallery
缓存新图库图片|新しい画像を端末に保存|Cache new gallery images
已缓存的图片保留|保存済みの画像は保持されます|Previously cached images are kept
连接电脑后开始缓存新图片|PC に接続後、新しい画像の保存を開始|Caching new images starts after connecting to the PC
本地图库暂无图片，连接电脑后会自动同步原图。|端末内に画像はまだありません。PC に接続すると元画像を自動同期します。|No local images yet. Originals sync automatically after connecting to the PC.
图库暂无图片。|ライブラリに画像はまだありません。|The gallery is empty.
重新同步|再同期|Sync again
继续同步|同期を再開|Resume sync
立即同步|今すぐ同期|Sync now
清理本地|端末内を整理|Clear local files
添加到词库|ライブラリに追加|Add to library
新建分组|グループを追加|New group
编辑|編集|Edit
从图像读取|画像から読み込む|Load from image
仅在同类模型之间切换|同じモデル系列のみ|Same model family only
未找到 LoRA|LoRA が見つかりません|No LoRA found
未添加控制|コントロール未追加|No controls added
ControlNet 不可用|ControlNet は利用できません|ControlNet unavailable
A1111 后端没在运行 —— 点右上角「启动后端」，起来之后这里自动就能用|A1111 バックエンドが停止しています。右上の「バックエンドを起動」を押すと、起動後に使えます|The A1111 backend is stopped. Choose Start backend in the top-right corner to enable this.
这台机器的 ControlNet 不可用|この PC では ControlNet を利用できません|ControlNet is unavailable on this PC
SD 1.5 · 原生 512×512，请使用同系列 LoRA / ControlNet。|SD 1.5 · 512×512。同系列の LoRA / ControlNet を使用。|SD 1.5 · 512×512. Use matching LoRA / ControlNet.
SDXL · 原生约 1024×1024。|SDXL · 約 1024×1024。|SDXL · About 1024×1024.
MOSS-Image · 推荐 1024×1024、50 步、CFG 3、Euler / SGM Uniform。尺寸须为 16 的倍数。|MOSS-Image · 推奨は 1024×1024、50 ステップ、CFG 3、Euler / SGM Uniform。画像サイズは 16 の倍数にしてください。|MOSS-Image · Recommended 1024×1024, 50 steps, CFG 3, Euler / SGM Uniform. Dimensions must be multiples of 16.
{model} 缺少 {files}|{model} に必要なファイルがありません。{files}|{model} is missing {files}
长提示词关注度：统计服务暂不可用|プロンプトの分析は一時利用できません|Prompt analysis unavailable
写一句「想画成什么」|プロンプトを入力|Enter a prompt
写一句「涂过的地方要画成什么」|修正用のプロンプトを入力|Enter an inpainting prompt
先在图上涂抹要改的地方|修正範囲を塗る|Mark the area to edit
已排进队列，完成后会出现在图库里|キューに追加しました|Added to queue
图片太大了（上限 12 MB）|画像は 12 MB 以下にしてください|Image exceeds 12 MB
下载 {n} 个文件？可能占用数百 MB。|{n} 件をダウンロードしますか？数百 MB になる場合があります。|Download {n} files? This may use several hundred MB.
永久删除这张图片及原文件？删除后无法从回收站恢复。|この画像と元ファイルを完全に削除しますか？ごみ箱から復元できません。|Permanently delete this image and its original file? It cannot be restored from the Recycle Bin.
永久删除整组 {n} 张图片及原文件？删除后无法从回收站恢复。|セットの {n} 枚と元ファイルを完全に削除しますか？ごみ箱から復元できません。|Permanently delete all {n} images and original files in this set? They cannot be restored from the Recycle Bin.
包含 {n} 张导入图，也会永久删除原文件。|インポートした画像 {n} 枚の元ファイルも完全に削除します。|Includes {n} imported images; their original files will also be permanently deleted.
永久删除选中的 {n} 张图片及原文件？删除后无法从回收站恢复。|選択した {n} 枚と元ファイルを完全に削除しますか？ごみ箱から復元できません。|Permanently delete the {n} selected images and original files? They cannot be restored from the Recycle Bin.
删除这条自定义提示词？|このカスタムプロンプトを削除しますか？|Delete this custom prompt?
关闭后端？正在生成的任务会中断。|バックエンドを停止しますか？実行中の生成は中断されます。|Stop the backend? Running jobs will be interrupted.
重启后端？正在生成的任务会中断。|バックエンドを再起動しますか？実行中の生成は中断されます。|Restart the backend? Running jobs will be interrupted.
现在更新？旧版本会备份，更新后需重启。|今すぐ更新しますか？旧版をバックアップします。更新後に再起動が必要です。|Update now? The previous version will be backed up. Restart after updating.
SD Studio · 手机配对|SD Studio · スマホペアリング|SD Studio · Pair phone
回到 SD Studio|SD Studio に戻る|Back to SD Studio
连接手机|スマホを接続|Connect phone
读取中|読み込み中|Loading
手机 App 中选择“自动搜索”，或输入此地址。|スマホアプリで「PC を自動検出」を選ぶか、このアドレスを入力してください。|Choose Find PC in the mobile app, or enter this address.
配对码|ペアリングコード|Pairing code
刷新配对码|コードを更新|New pairing code
首次连接输入配对码，之后换网络使用“自动搜索”即可。|初回はコードを入力。次回以降は「PC を自動検出」を使えます。|Enter the code on first connection. Use Find PC after changing networks.
复制配对链接|ペアリングリンクをコピー|Copy pairing link
下载安卓 App|Android アプリをダウンロード|Download Android app
开启连接|接続を開始|Start connection
关闭连接|接続を停止|Stop connection
配对记录|ペアリング履歴|Pairing history
每次重新配对会保存一条授权记录，记录数不代表手机数量。撤销后，对应的旧授权将失效。|再ペアリングするたびに認証履歴を 1 件保存します。件数はスマホ数ではありません。取り消した認証は使用できなくなります。|Each re-pair adds one authorization record. The count is not the number of phones. Revoked authorization stops working.
名称|名前|Name
授权指纹|認証フィンガープリント|Authorization fingerprint
配对时间|ペアリング日時|Paired at
最近使用|最終使用|Last used
连接排查|接続診断|Connection diagnostics
网络地址|ネットワークアドレス|Network address
局域网|LAN|LAN
端口|ポート|Port
虚拟地址|仮想アドレス|Virtual address
其它地址|その他のアドレス|Other addresses
配对链接|ペアリングリンク|Pairing link
防火墙|ファイアウォール|Firewall
连接超时时，可检查此端口的入站规则；以下命令需在管理员 PowerShell 中运行。|接続がタイムアウトする場合は、このポートの受信規則を確認してください。次のコマンドは管理者 PowerShell で実行します。|If connections time out, check the inbound rule for this port. Run the command below in an administrator PowerShell.
复制命令|コマンドをコピー|Copy command
连通性与证书|接続確認と証明書|Connectivity and certificate
手机浏览器仅用于检查网络，正常使用请通过已配对的 App。|スマホのブラウザーはネットワーク確認用です。通常はペアリング済みアプリを使用してください。|Use the paired app for normal access; the mobile browser is for network checks only.
手机显示信息|スマホの表示情報|Phone display information
暂无上报。|まだ情報がありません。|No report yet.
错误日志|エラーログ|Error log
最近没有报错。|最近のエラーはありません。|No recent errors.
安卓安装包|Android インストールファイル|Android package
本页仅在电脑本机开放，用于管理配对授权。|このページは PC 上でのみ開き、ペアリング認証を管理します。|This page is available only on the PC and manages pairing authorization.
运行中|稼働中|Running
未启动|停止中|Stopped
已过期|期限切れ|Expired
点击刷新配对码|コードを更新してください|Refresh the pairing code
暂无配对记录|ペアリング履歴はありません|No pairing records
撤销授权|認証を取り消す|Revoke authorization
手机|スマホ|Phone
（没找到物理局域网地址）|（物理 LAN アドレスが見つかりません）|(No physical LAN address found)
没有找到物理局域网地址：请先确认电脑已连上 Wi-Fi/网线。198.18/15 基准测试虚拟地址不会用于配对或探测。|物理 LAN アドレスが見つかりません。PC が Wi-Fi または有線 LAN に接続されているか確認してください。198.18/15 のベンチマーク用仮想アドレスはペアリングや検出には使用しません。|No physical LAN address found. Check that the PC is connected to Wi-Fi or Ethernet. 198.18/15 benchmark addresses are never used for pairing or discovery.
198.18/15 是基准测试保留段（Clash/Meta TUN 常用），手机连不到；配对链接和探测只使用上面的物理局域网地址。|198.18/15 はベンチマーク用の予約範囲（Clash/Meta TUN でよく使われます）で、スマホから接続できません。ペアリングリンクと接続確認には上の物理 LAN アドレスだけを使用します。|198.18/15 is reserved for benchmarking and commonly used by Clash/Meta TUN; phones cannot reach it. Pairing and probing use only the physical LAN address above.
可更新|更新可能|Update available
还没有 APK|APK はまだありません|No APK yet
仅重绘蒙版区域|マスク領域のみ再描画|Only masked area
选择要添加的 LoRA…|追加する LoRA を選択…|Select LoRA to add…
添加|追加|Add
已沿用原图底模与 LoRA，可在此独立更改。|元画像のモデルと LoRA を引き継ぎました。ここで個別に変更できます。|Inherited source model & LoRAs; you can override them here independently.
已沿用原图底模与 LoRA，可在此独立更改|元画像のモデルと LoRA を引き継ぎました。ここで個別に変更できます|Inherited source model & LoRAs; you can override them here independently
未启用 LoRA（独立于生成页）|LoRA 未使用（生成ページとは独立）|No LoRA active (independent of Generate)
该 LoRA 已在重绘列表中|この LoRA はすでに追加されています|This LoRA is already in the repaint list
重绘底模|再描画モデル|Repaint model
添加 LoRA|LoRA を追加|Add LoRA
选择 LoRA…|LoRA を選択…|Select LoRA…
选择重绘 LoRA|再描画用 LoRA を選択|Select LoRAs for repaint
搜索 LoRA 名称或触发词…|LoRA 名・トリガーワードを検索…|Search LoRA name or triggers…
采样参数|サンプリング設定|Sampling parameters
重绘采样器|再描画サンプラー|Repaint sampler
重绘调度器|再描画スケジューラー|Repaint scheduler
状态已刷新|状態を更新しました|Status refreshed
留空沿用生成提示词。|空欄時は生成プロンプトを使用します。|Leave blank to use the generation prompt.
0% 关闭，20%–35% 推荐。|0% でオフ。20%〜35% 推奨。|0% off; 20%–35% recommended.
撤销后对应授权即失效。|取り消すと該当の認証は無効になります。|Revoked authorization stops working immediately.
需在管理员 PowerShell 中运行。|管理者 PowerShell で実行してください。|Run in an administrator PowerShell.
配对链接已复制|ペアリングリンクをコピーしました|Pairing link copied
防火墙命令已复制|ファイアウォールコマンドをコピーしました|Firewall command copied
复制失败，手动选中上面那行吧|コピーに失敗しました。上の行を手動で選択してください|Copy failed; please select the line above manually
（还没生成 CA）|（CA は未生成です）|(CA not generated yet)
（如果提示「没有这个接口」，说明客户端还是旧进程，重启一次即可）|（「この API はありません」と表示される場合は古いプロセスが残っています。クライアントを再起動してください）|(If you see "endpoint not found", restart the client to update the running process)
`.trim().split("\n").map(line => {
    const [zh, ja, en] = line.split("|");
    return [zh, {ja, en}];
  }));
  function supported(locale) {
    const key = String(locale || "").toLowerCase().split(/[-_]/)[0];
    return Object.hasOwn(choices, key) ? key : "";
  }
  function nativeSetting() {
    if (!android || typeof shell?.uiLanguagePreference !== "function") return "";
    try {
      const value = String(shell.uiLanguagePreference() || "");
      return value === "system" || Object.hasOwn(choices, value) ? value : "";
    } catch (_) {
      return "";
    }
  }
  function readSetting() {
    const native = nativeSetting();
    if (native) return native;
    if (desktopStore) {
      const saved = supported(root.dataset.webLanguage);
      if (saved) return saved;
      const cookie = document.cookie.split("; ").find(value => value.startsWith(`${storageKey}=`))?.split("=")[1];
      if (Object.hasOwn(choices, cookie)) return cookie;
    }
    try {
      const value = localStorage.getItem(storageKey);
      if (Object.hasOwn(choices, value) || (android && value === "system")) return value;
    } catch (_) { /* Can still switch this time. */ }
    return android ? "system" : supported(root.dataset.webLanguage) || "en";
  }
  function saveLanguage(language) {
    try { localStorage.setItem(storageKey, language); } catch (_) { /* Still effective for this run. */ }
    if (desktopStore) document.cookie = `${storageKey}=${language}; Max-Age=31536000; Path=/; SameSite=Strict`;
    if (android && typeof shell?.setUiLanguagePreference === "function") {
      shell.setUiLanguagePreference(language);
    }
    saveDesktopLanguage(language);
  }
  let pendingDesktopLanguage = null;
  let desktopSaveRunning = false;
  let desktopSaveRetry;
  async function saveDesktopLanguage(language, onlyIfUnset = false) {
    if (!desktopStore) return;
    pendingDesktopLanguage = {language, only_if_unset: onlyIfUnset};
    clearTimeout(desktopSaveRetry);
    if (desktopSaveRunning) return;
    desktopSaveRunning = true;
    try {
      while (pendingDesktopLanguage) {
        const saved = pendingDesktopLanguage;
        const response = await fetch("/api/web-language", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify(saved), keepalive: true,
        });
        if (!response.ok) throw new Error("语言尚未保存");
        if (pendingDesktopLanguage === saved) pendingDesktopLanguage = null;
      }
    } catch (_) {
      desktopSaveRetry = setTimeout(() => {
        if (pendingDesktopLanguage) saveDesktopLanguage(pendingDesktopLanguage.language, pendingDesktopLanguage.only_if_unset);
      }, 2000);
    } finally { desktopSaveRunning = false; }
  }
  function systemLanguage() {
    try { if (typeof shell?.systemLocale === "function") return supported(shell.systemLocale()) || "en"; }
    catch (_) { /* Compatible with old shells. */ }
    return supported(navigator.language) || "en";
  }
  let setting = readSetting();
  let current = setting === "system" ? systemLanguage() : setting;
  root.lang = current === "zh" ? "zh-CN" : current;

  function translate(source) {
    if (current === "zh" || !source) return source;
    const key = source.trim().replace(/\s+/g, " ");
    const triggerSummary = key.match(/^触发词(（你改过）)?：(.+)$/);
    if (triggerSummary) {
      const detail = triggerSummary[2].split("；").map(part => {
        const base = part.match(/^基础：(.+)$/);
        if (base) return (current === "ja" ? "共通タグ：" : "Base: ") + base[1];
        const outfit = part.match(/^衣装 (\d+) 套(?:（当前：(.+)）)?$/);
        if (!outfit) return part;
        const label = outfit[2] ? translate(outfit[2]) : "";
        return current === "ja"
          ? `衣装 ${outfit[1]} 種類${label ? `（選択中：${label}）` : ""}`
          : `${outfit[1]} outfit(s)${label ? ` (current: ${label})` : ""}`;
      }).join(current === "ja" ? "；" : "; ");
      return translate("触发词") + (triggerSummary[1] ? translate("（你改过）") : "")
        + (current === "ja" ? "：" : ": ") + detail;
    }
    let value = words.get(key)?.[current];
    const switchBackend = !value && key.match(/^切换到 (.+)$/);
    if (switchBackend) {
      value = current === "ja"
        ? `${switchBackend[1]} に切り替え`
        : `Switch to ${switchBackend[1]}`;
    }
    const backendSource = !value && key.match(/^来源：(.+?)(（settings\.json 里填的）)?$/);
    if (backendSource) {
      value = (current === "ja" ? "提供元：" : "Source: ")
        + translate(backendSource[1])
        + (backendSource[2] ? (current === "ja" ? "（settings.json で指定）" : " (set in settings.json)") : "");
    }
    const stoppedBackend = !value && key.match(/^(A1111|Forge|ComfyUI) 后端没在运行 —— 点右上角「启动后端」，起来之后这里自动就能用$/);
    if (stoppedBackend) {
      value = current === "ja"
        ? `${stoppedBackend[1]} バックエンドが停止しています。右上の「バックエンドを起動」を押すと、起動後に使えます`
        : `The ${stoppedBackend[1]} backend is stopped. Choose Start backend in the top-right corner to enable this.`;
    }
    const comfyInvisible = !value && key.match(/^ComfyUI 的 (\w+) 看不到此文件或名字不唯一；应检查 (\w+) 目录$/);
    if (comfyInvisible) {
      value = current === "ja"
        ? `ComfyUI の ${comfyInvisible[1]} からこのファイルが見つからないか、名前が一意ではありません。${comfyInvisible[2]} フォルダーを確認してください`
        : `ComfyUI ${comfyInvisible[1]} cannot see this file or the name is ambiguous. Check the ${comfyInvisible[2]} folder.`;
    }
    const unsupportedComfyType = !value && key.match(/^不支持的 ComfyUI 模型类型：(.+)$/);
    if (unsupportedComfyType) {
      value = current === "ja"
        ? `未対応の ComfyUI モデル種別：${unsupportedComfyType[1]}`
        : `Unsupported ComfyUI model type: ${unsupportedComfyType[1]}`;
    }
    if (!value) {
      const feedback = source.trim().match(/^([^：\n]+)：(.+)$/s);
      const label = feedback && words.get(feedback[1])?.[current];
      if (label && !label.includes("{")) return label + (current === "ja" ? "：" : ": ") + feedback[2];
      const queued = key.match(/^(生成中，还有 )?(\d+) 个排队$/);
      if (queued) value = current === "ja"
        ? (queued[1] ? "生成中 · " : "") + queued[2] + " 件待機中"
        : (queued[1] ? "Generating · " : "") + queued[2] + " queued";
      const modelLinks = key.match(/^已自动链接 (\d+) 个 LoRA 给 A1111（没占额外磁盘）$/);
      if (modelLinks) value = current === "ja" ? modelLinks[1] + " 件の LoRA を A1111 にリンクしました" : "Linked " + modelLinks[1] + " LoRAs to A1111 without using extra disk space";
      const downloads = key.match(/^已开始下载 (\d+) 个$/);
      if (downloads) value = current === "ja" ? downloads[1] + " 件のダウンロードを開始しました" : "Started " + downloads[1] + " download(s)";
      const applied = key.match(/^已实装 (\d+) 个 LoRA$/);
      if (applied) value = current === "ja" ? applied[1] + " 件の LoRA を適用しました" : "Applied " + applied[1] + " LoRA(s)";
      const batchFeedback = key.match(/^(已收藏|已取消收藏|已删除) (\d+) 张$/);
      if (batchFeedback) value = current === "ja" ? batchFeedback[2] + " 枚 · " + translate(batchFeedback[1]) : translate(batchFeedback[1]) + " · " + batchFeedback[2] + " image(s)";
      const outfits = key.match(/^已分为基础第0套和 (\d+) 套衣装。保存会保留各套分类，使用时只带基础词和选中的衣装。$/);
      if (outfits) value = current === "ja"
        ? `共通のセット 0 と衣装 ${outfits[1]} 種類に分けました。保存後も分類は維持され、使用時は共通タグと選択した衣装のタグだけを追加します。`
        : `Grouped into base set 0 and ${outfits[1]} outfit(s). Saving preserves the groups. Only base tags and the selected outfit are applied.`;
      const outfitError = key.match(/^version (\d+) (缺少版本名称|缺少提示词)$/);
      if (outfitError) value = "version " + outfitError[1] + " · " + translate(outfitError[2]);
      const regrouped = key.match(/^已重新分流为 (\d+) 套衣装$/);
      if (regrouped) value = current === "ja"
        ? "衣装 " + regrouped[1] + " 種類に再分類しました"
        : "Regrouped into " + regrouped[1] + " outfit(s)";
      let match = key.match(/^提示词库（(.+)）$/);
      if (match) {
        const label = translate(match[1]);
        value = current === "ja" ? `タグライブラリ（${label}）` : `Tag library (${label})`;
      }
      match = key.match(/^(\d+) 条(（搜索结果）)?$/);
      if (match) {
        const count = Number(match[1]);
        value = current === "ja"
          ? `${count} 件${match[2] ? "（検索結果）" : ""}`
          : `${count} tag${count === 1 ? "" : "s"}${match[2] ? " (search results)" : ""}`;
      }
      match = key.match(/^已采用社区标签 (\d+) 条；仍有 (\d+) 组同名待核实$/);
      if (match) value = current === "ja"
        ? `コミュニティタグ ${match[1]} 件を採用済み。同名タグ ${match[2]} 組を確認待ち`
        : `${match[1]} community tags applied; ${match[2]} same-name groups still need review`;
      match = key.match(/^已采用社区标签 (\d+) 条$/);
      if (match) value = current === "ja"
        ? `コミュニティタグ ${match[1]} 件を採用済み`
        : `${match[1]} community tags applied`;
      match = key.match(/^本次：(.+)$/);
      if (match) {
        const draft = match[1].replace("（请选择修饰语）", () => " (" + translate("请选择修饰语") + ")");
        value = (current === "ja" ? "今回：" : "Current: ") + draft;
      }
      match = key.match(/^自定义组合 (\d+\/\d+)$/);
      if (match) value = (current === "ja" ? "カスタムの組み合わせ " : "Custom combination ") + match[1];
      match = key.match(/^已载入 (\d+) \/ (\d+) 张$/);
      if (match) value = current === "ja"
        ? `${match[1]} / ${match[2]} 枚を読み込み済み`
        : `${match[1]} of ${match[2]} images loaded`;
      match = key.match(/^下载中 (\d+)% · ([\d.]+) MB\/s$/);
      if (match) value = current === "ja"
        ? `ダウンロード中 ${match[1]}% · ${match[2]} MB/s`
        : `Downloading ${match[1]}% · ${match[2]} MB/s`;
      match = key.match(/^已加载 (\d+) 个(?: · 显示 (\d+) 个)?( · 还有更多)?$/);
      if (match) {
        value = current === "ja"
          ? `${match[1]} 件を読み込み済み${match[2] ? ` · ${match[2]} 件を表示` : ""}${match[3] ? " · さらに読み込めます" : ""}`
          : `${match[1]} loaded${match[2] ? ` · ${match[2]} shown` : ""}${match[3] ? " · More available" : ""}`;
      }
      match = key.match(/^(\d+) 张$/);
      if (match) {
        value = current === "ja"
          ? `${match[1]} 枚`
          : `${match[1]} image${match[1] === "1" ? "" : "s"}`;
      }
      match = key.match(/^(\d+) 个$/);
      if (match) value = current === "ja" ? `${match[1]} 件` : `${match[1]} item${match[1] === "1" ? "" : "s"}`;
      match = key.match(/^剩 (\d{2}):(\d{2})$/);
      if (match) value = current === "ja"
        ? `残り ${match[1]}:${match[2]}`
        : `${match[1]}:${match[2]} left`;
      match = key.match(/^确认使用 (\d+) 个$/);
      if (match) value = current === "ja" ? `${match[1]} 件を使用` : `Use ${match[1]}`;
      match = key.match(/^使用中 (\d+) 个$/);
      if (match) value = current === "ja" ? `${match[1]} 件を使用中` : `${match[1]} in use`;
      match = key.match(/^另有 (\d+) 份叠加$/);
      if (match) value = current === "ja" ? `追加で ${match[1]} 件を重ね掛け` : `${match[1]} additional stacked`;
      match = key.match(/^待导入 (\d+) 个$/);
      if (match) value = current === "ja" ? `${match[1]} 件が取り込み待ち` : `${match[1]} waiting to import`;
      match = key.match(/^共 (\d+) 个$/);
      if (match) value = current === "ja" ? `全 ${match[1]} 件` : `${match[1]} total`;
      match = key.match(/^(\d+) \/ (\d+) 个$/);
      if (match) value = current === "ja" ? `${match[1]} / ${match[2]} 件` : `${match[1]} of ${match[2]}`;
      match = key.match(/^version (\d+) · 角色基础$/);
      if (match) value = current === "ja"
        ? `version ${match[1]} · キャラクター基本タグ`
        : `version ${match[1]} · Base character`;
      match = key.match(/^分块 (\d+)$/);
      if (match) value = current === "ja" ? `ブロック ${match[1]}` : `Block ${match[1]}`;
      match = key.match(/^作者原始分块：基础固定输入 \+ (\d+) 个单选分块(?:（当前：分块 (\d+)）)?$/);
      if (match) value = current === "ja"
        ? `作者の元ブロック：ベース固定入力 + ${match[1]} 個の単一選択ブロック${match[2] ? `（選択中：ブロック ${match[2]}）` : ""}`
        : `Author blocks: base prompt + ${match[1]} single-select block(s)${match[2] ? ` (current: block ${match[2]})` : ""}`;
      match = key.match(/^固定输入：(.+)；分块 (\d+) 个(?:（当前 (\d+)）)?$/);
      if (match) value = current === "ja"
        ? `固定入力：${match[1]}；ブロック ${match[2]} 個${match[3] ? `（選択中 ${match[3]}）` : ""}`
        : `Fixed prompt: ${match[1]}; ${match[2]} block(s)${match[3] ? ` (current ${match[3]})` : ""}`;
      match = key.match(/^已恢复 (\d+) 个作者原始分块$/);
      if (match) value = current === "ja"
        ? `作者の元ブロック ${match[1]} 個を復元しました`
        : `Restored ${match[1]} author block(s)`;
      match = key.match(/^基础固定输入始终追加；作者原始分块共 (\d+) 个，使用时单选其中一块。$/);
      if (match) value = current === "ja"
        ? `ベース固定入力は常に追加されます。作者の元ブロックは ${match[1]} 個あり、使用時は1つを選択します。`
        : `The base prompt is always included. Select one of ${match[1]} author blocks when generating.`;
      match = key.match(/^基础固定输入：(.+)$/);
      if (match) value = (current === "ja" ? "ベース固定入力：" : "Base prompt: ") + match[1];
      match = key.match(/^分块 (\d+) 缺少(名称|提示词)$/);
      if (match) value = (current === "ja" ? `ブロック ${match[1]} に` : `Block ${match[1]} is missing `)
        + translate(match[2]);
      match = key.match(/^衣装版本 (\d+)$/);
      if (match) value = current === "ja" ? `衣装 ${match[1]}` : `Outfit ${match[1]}`;
      match = key.match(/^当前触发词：(.+)$/);
      if (match) value = (current === "ja" ? "現在のトリガーワード：" : "Current triggers: ") + match[1];
      match = key.match(/^第 (\d+) 张未完成$/);
      if (match) value = current === "ja" ? `${match[1]} 枚目は未完了` : `Image ${match[1]} unfinished`;
      match = key.match(/^(\d+) 张一组 · (\d+) 张已保存$/);
      if (match) value = current === "ja"
        ? `${match[1]} 枚セット · ${match[2]} 枚保存済み`
        : `${match[1]} per set · ${match[2]} saved`;
      const amount = key.match(/^(已选 )?(\d+) 张$/);
      if (amount) value = current === "ja"
        ? `${amount[2]} 枚${amount[1] ? " 選択中" : ""}`
        : `${amount[2]} image${amount[2] === "1" ? "" : "s"}${amount[1] ? " selected" : ""}`;
      const imported = key.match(/^(.+? (?:MB|GB)) · (已导入|使用中|需同步|需同步到 A1111)$/);
      if (imported) value = `${imported[1]} · ${translate(imported[2])}`;
      const training = key.match(/^训练组件 · (DiT\+TE|DiT|UNet\+TE|UNet|TE)$/);
      if (training) value = (current === "ja" ? "学習対象 · " : "Training target · ") + training[1];
      const control = key.match(/^(开始介入|结束介入)?\s*控制 (\d+)$/);
      if (control) value = (control[1] ? translate(control[1]) + " · " : "") + (current === "ja" ? "コントロール " : "Control ") + control[2];
      const preprocessor = key.match(/^预处理器 (.+)$/);
      if (preprocessor) value = (current === "ja" ? "プリプロセッサー " : "Preprocessor ") + preprocessor[1];
      const controlModel = key.match(/^模型 (.+)$/);
      if (controlModel) value = (current === "ja" ? "モデル " : "Model ") + controlModel[1];
      const removeNamed = key.match(/^移除 (.+)$/);
      if (removeNamed) value = (current === "ja" ? "削除 " : "Remove ") + removeNamed[1];
      const timing = key.match(/^控制作用于生成进度 (\d+)%～(\d+)%（按 (\d+) 步估算约 (\d+)～(\d+) 步）；结束后继续生成。$/);
      if (timing) value = translate("控制作用于生成进度 {start}%～{end}%（按 {steps} 步估算约 {first}～{last} 步）；结束后继续生成。")
        .replace("{start}", timing[1]).replace("{end}", timing[2]).replace("{steps}", timing[3]).replace("{first}", timing[4]).replace("{last}", timing[5]);
      const queueWait = key.match(/^排队等待同一下载源（前方 (\d+) 项任务）$/);
      if (queueWait) value = current === "ja" ? `同じ配布元の順番待ち（前に ${queueWait[1]} 件）` : `Queued for this source (${queueWait[1]} ahead)`;
      const coolWait = key.match(/^下载源限流，等待 (\d+) 秒后继续$/);
      if (coolWait) value = current === "ja" ? `配布元の制限により ${coolWait[1]} 秒後に再開` : `Rate limited; resuming in ${coolWait[1]} seconds`;
      const downloadRetry = key.match(/^(连接失败，正在第|分段断流，正在第) (\d+) (次重试|次续传)$/);
      if (downloadRetry) value = translate(`${downloadRetry[1]} {count} ${downloadRetry[3]}`).replace("{count}", downloadRetry[2]);
      const failedSegment = key.match(/^分段下载失败（已重试 (\d+) 次）：/);
      if (failedSegment) value = translate("分段下载失败（已重试 {count} 次）").replace("{count}", failedSegment[1]);
      const received = key.match(/^下载不完整：已收到 ([\d,]+) \/ ([\d,]+) 字节$/);
      if (received) value = translate("下载不完整：已收到 {received} / {total} 字节")
        .replace("{received}", received[1]).replace("{total}", received[2]);
      const controls = key.match(/^最多同时挂 (\d+) 个（本机 (\d+) 个控制模型）$/);
      if (controls) value = current === "ja"
        ? `最大 ${controls[1]} 個まで（この PC に ${controls[2]} 個）`
        : `Up to ${controls[1]} controls (${controls[2]} local models)`;
      const controlError = key.match(/^参考图功能暂时读不到：(.+)$/);
      if (controlError) value = (current === "ja" ? "参照画像を読み込めません：" : "Could not load reference controls: ") + controlError[1];
      const sourceImage = key.match(/^底图：(#\d+)$/);
      if (sourceImage) value = (current === "ja" ? "元画像：" : "Source: ") + sourceImage[1];
      const battery = key.match(/^电量 (\d+(?:\.\d+)?)%$/);
      if (battery) value = (current === "ja" ? "残量 " : "Battery ") + battery[1] + "%";
      const reqFail = !value && key.match(/^请求失败 (\d+)$/);
      if (reqFail) value = current === "ja" ? `リクエスト失敗 (${reqFail[1]})` : `Request failed (${reqFail[1]})`;
      const backendPort = !value && key.match(/^后端就绪 :(\d+)$/);
      if (backendPort) value = current === "ja" ? `バックエンド準備完了 :${backendPort[1]}` : `Backend ready :${backendPort[1]}`;
      const freeVram = !value && key.match(/^可用 (\d+) MB$/);
      if (freeVram) value = current === "ja" ? `空き ${freeVram[1]} MB` : `${freeVram[1]} MB free`;
      const lowVram = !value && key.match(/^⚠ 显存只剩 (\d+)MB，建议先关掉占显卡的程序$/);
      if (lowVram) value = current === "ja"
        ? `⚠ VRAM 残量が ${lowVram[1]} MB のみです。GPU を使用する他のアプリを閉じてください`
        : `⚠ Only ${lowVram[1]} MB VRAM free. Close other GPU-heavy apps first`;
      const trainingWarn = !value && key.match(/^⚠ 训练中：(.+)$/);
      if (trainingWarn) value = (current === "ja" ? "⚠ 学習中：" : "⚠ Training: ") + trainingWarn[1];
      const staleTrain = !value && key.match(/^（已忽略 (\d+) 条过期训练记录）$/);
      if (staleTrain) value = current === "ja"
        ? `（期限切れの学習記録 ${staleTrain[1]} 件を無視）`
        : ` (ignored ${staleTrain[1]} stale training record(s))`;
      const importDone = !value && key.match(/^导入完成：任务单 (\d+) 张 \/ 补扫 (\d+) 张 \/ 共 (\d+) 张$/);
      if (importDone) value = current === "ja"
        ? `取り込み完了：ジョブ ${importDone[1]} 枚 / 追加スキャン ${importDone[2]} 枚 / 計 ${importDone[3]} 枚`
        : `Import complete: ${importDone[1]} from manifests / ${importDone[2]} scanned / ${importDone[3]} total`;
      const posePeopleDim = !value && key.match(/^(\d+) 人 · (\d+)×(\d+)$/);
      if (posePeopleDim) value = current === "ja"
        ? `${posePeopleDim[1]} 人 · ${posePeopleDim[2]}×${posePeopleDim[3]}`
        : `${posePeopleDim[1]} figure${posePeopleDim[1] === "1" ? "" : "s"} · ${posePeopleDim[2]}×${posePeopleDim[3]}`;
      const poseCustom = !value && key.match(/^自定义 (\d+)×(\d+)$/);
      if (poseCustom) value = (current === "ja" ? "カスタム " : "Custom ") + `${poseCustom[1]}×${poseCustom[2]}`;
      const poseRead = !value && key.match(/^读出 (\d+) 个人(?:（(.+)）；)?$/);
      if (poseRead) value = current === "ja"
        ? `${poseRead[1]} 人のポーズを検出${poseRead[2] ? `（${poseRead[2]}）；` : ""}`
        : `Detected ${poseRead[1]} figure${poseRead[1] === "1" ? "" : "s"}${poseRead[2] ? ` (${poseRead[2]}); ` : ""}`;
      const poseLibCount = !value && key.match(/^(\d+) 个姿势 · (跟着客户端数据走|挑一个就当参考图（预处理器自动关掉）)$/);
      if (poseLibCount) value = current === "ja"
        ? `ポーズ ${poseLibCount[1]} 件 · ${poseLibCount[2].startsWith("跟着") ? "クライアントデータと一緒に保存" : "選ぶと参照画像に設定（プリプロセッサー自動オフ）"}`
        : `${poseLibCount[1]} pose(s) · ${poseLibCount[2].startsWith("跟着") ? "stored with client data" : "select one as reference (preprocessor disabled)"}`;
      const poseLoaded = !value && key.match(/^已载入「(.+)」$/);
      if (poseLoaded) value = current === "ja" ? `「${poseLoaded[1]}」を読み込みました` : `Loaded "${poseLoaded[1]}"`;
      const poseApplied = !value && key.match(/^已挂上姿势「(.+)」（预处理器已关闭）$/);
      if (poseApplied) value = current === "ja"
        ? `ポーズ「${poseApplied[1]}」を適用しました（プリプロセッサー無効）`
        : `Applied pose "${poseApplied[1]}" (preprocessor disabled)`;
      const galleryOpened = !value && key.match(/^已打开图库目录：(.+)$/);
      if (galleryOpened) value = (current === "ja" ? "ギャラリーフォルダーを開きました：" : "Opened gallery folder: ") + galleryOpened[1];
      const stripLoadErr = !value && key.match(/^图库第 (\d+) 张后加载失败：(.+)$/);
      if (stripLoadErr) value = current === "ja"
        ? `ギャラリーの ${stripLoadErr[1]} 枚目以降の読み込みに失敗：${stripLoadErr[2]}`
        : `Failed loading gallery after image ${stripLoadErr[1]}: ${stripLoadErr[2]}`;
      const stripLoading = !value && key.match(/^正在加载图库…（已有 (\d+) 张）$/);
      if (stripLoading) value = current === "ja"
        ? `ギャラリーを読み込み中…（${stripLoading[1]} 枚取得済み）`
        : `Loading gallery… (${stripLoading[1]} loaded)`;
      const stripAll = !value && key.match(/^已加载全部 (\d+) 张图库$/);
      if (stripAll) value = current === "ja"
        ? `全 ${stripAll[1]} 枚のギャラリーを読み込み済み`
        : `Loaded all ${stripAll[1]} gallery images`;
      const stripPart = !value && key.match(/^已加载 (\d+) \/ (\d+) 张（可继续加载）$/);
      if (stripPart) value = current === "ja"
        ? `${stripPart[1]} / ${stripPart[2]} 枚を読み込み済み（さらに読み込めます）`
        : `Loaded ${stripPart[1]} / ${stripPart[2]} images (more available)`;
      const stripCount = !value && key.match(/^已加载 (\d+) 张$/);
      if (stripCount) value = current === "ja" ? `${stripCount[1]} 枚を読み込み済み` : `Loaded ${stripCount[1]} images`;
      const inpaintMissingModel = !value && key.match(/^底图使用的模型不在本机：(.+)$/);
      if (inpaintMissingModel) value = (current === "ja" ? "元画像のモデルがこの PC にありません：" : "Base image model is not installed locally: ") + inpaintMissingModel[1];
      const inpaintAlpha = !value && key.match(/^检测到透明背景（约 (\d+)%）：出图会保留透明，仍是 PNG 贴图$/);
      if (inpaintAlpha) value = current === "ja"
        ? `透過背景を検出（約 ${inpaintAlpha[1]}%）：透過を維持した PNG として出力します`
        : `Transparent background detected (~${inpaintAlpha[1]}%): output preserves transparency as PNG`;
      const inpaintLoras = !value && key.match(/^会带上：(.+)$/);
      if (inpaintLoras) value = (current === "ja" ? "適用する LoRA：" : "Will include: ") + inpaintLoras[1];
      const clashGen = !value && key.match(/^⚠ (\d+) 个与当前底模不同代$/);
      if (clashGen) value = current === "ja"
        ? `⚠ ${clashGen[1]} 件が現在のベースモデルと異なる世代です`
        : `⚠ ${clashGen[1]} LoRA(s) mismatch the current base model generation`;
      const expandAll = !value && key.match(/^展开全部（(\d+) 个）$/);
      if (expandAll) value = current === "ja" ? `すべて表示（${expandAll[1]} 件）` : `Show all (${expandAll[1]})`;
      const dlSelected = !value && key.match(/^下载选中 (\d+) 个$/);
      if (dlSelected) value = current === "ja" ? `選択した ${dlSelected[1]} 件をダウンロード` : `Download ${dlSelected[1]} selected`;
      const groupProg = !value && key.match(/^(\d+)\/(\d+) 张$/);
      if (groupProg) value = current === "ja" ? `${groupProg[1]}/${groupProg[2]} 枚` : `${groupProg[1]}/${groupProg[2]} images`;
      const resUpscale = !value && key.match(/^(\d+) 张 · 点开可一键高清$/);
      if (resUpscale) value = current === "ja"
        ? `${resUpscale[1]} 枚 · 開いてワンクリック高画質化`
        : `${resUpscale[1]} image(s) · Open for one-click upscale`;
      const nthImg = !value && key.match(/^第 (\d+) 张$/);
      if (nthImg) value = current === "ja" ? `${nthImg[1]} 枚目` : `Image ${nthImg[1]}`;
      const clipChunks = !value && key.match(/^(约)?CLIP (\d+) tokens · (\d+) 块（每块 (\d+)）$/);
      if (clipChunks) value = current === "ja"
        ? `${clipChunks[1] ? "約 " : ""}CLIP ${clipChunks[2]} tokens · ${clipChunks[3]} ブロック（各 ${clipChunks[4]}）`
        : `${clipChunks[1] ? "~" : ""}CLIP ${clipChunks[2]} tokens · ${clipChunks[3]} chunk(s) (${clipChunks[4]} each)`;
      const clipTerm = !value && key.match(/^· 第 (\d+) 块 \/ ([\d.]+)x \/ (.+)$/);
      if (clipTerm) value = current === "ja"
        ? `· ブロック ${clipTerm[1]} / ${clipTerm[2]}x / ${clipTerm[3]}`
        : `· Chunk ${clipTerm[1]} / ${clipTerm[2]}x / ${clipTerm[3]}`;
      const clipExplicit = !value && key.match(/^已有显式权重的 (\d+) 个词保持原样。$/);
      if (clipExplicit) value = current === "ja"
        ? `明示的な重みがある ${clipExplicit[1]} 語はそのまま保持しました。`
        : `${clipExplicit[1]} term(s) with explicit weights were left unchanged.`;
      const autoTrigCount = !value && key.match(/^系统写入 (\d+) 个 LoRA 触发词：(.+)$/);
      if (autoTrigCount) value = current === "ja"
        ? `システムが LoRA トリガーワード ${autoTrigCount[1]} 件を追加：${autoTrigCount[2]}`
        : `System added ${autoTrigCount[1]} LoRA trigger(s): ${autoTrigCount[2]}`;
      const savedLinked = !value && key.match(/^已保存，自动链接 (\d+) 个 LoRA$/);
      if (savedLinked) value = current === "ja"
        ? `保存しました。LoRA ${savedLinked[1]} 件を自動リンクしました`
        : `Saved and linked ${savedLinked[1]} LoRA(s)`;
      const groupNoPrompt = !value && key.match(/^组「(.+)」没有提示词$/);
      if (groupNoPrompt) value = current === "ja"
        ? `グループ「${groupNoPrompt[1]}」にプロンプトがありません`
        : `Group "${groupNoPrompt[1]}" has no prompts`;
      const availModels = !value && key.match(/^(\d+) 个可用底模$/);
      if (availModels) value = current === "ja"
        ? `利用可能なモデル ${availModels[1]} 個`
        : `${availModels[1]} available model${availModels[1] === "1" ? "" : "s"}`;
    }
    return value == null ? source : source.replace(source.trim(), () => value);
  }

  // Map structured backend error codes to trilingual templates kept in sync with client/error_codes.py.
  const errorCodes = new Map(`
ERR_MODEL_NAME_MISSING|缺少模型名称|モデル名が指定されていません|Model name is missing
ERR_MODEL_PRESET_OP_UNSUPPORTED|不支持的模型参数操作|未対応のモデルパラメーター操作です|Unsupported model preset operation
ERR_FILE_NOT_FOUND|文件不存在|ファイルが見つかりません|File not found
ERR_INVALID_PATH|非法路径|無効なパスです|Invalid path
ERR_DIST_FILE_MISSING|分发目录里没有这个文件|配布フォルダーにこのファイルがありません|File not found in distribution folder
ERR_INDEX_UNREADABLE|首页读不出来了|トップページを読み込めませんでした|Could not load index page
ERR_PAIR_LOCAL_ONLY|配对只能在电脑本机上操作（这个页面不要在手机上开）。|ペアリングは PC 本体でのみ操作できます（スマホでは開かないでください）。|Pairing must be performed on the PC itself (do not open this page on a phone).
ERR_DEVICE_UNPAIRED|这台设备还没配对（或已被撤销）。|この端末は未ペアリングまたは取り消し済みです。|This device is not paired (or has been revoked).
ERR_EXPORT_LOGS_LOCAL_ONLY|请在电脑本机导出日志|ログのエクスポートは PC 本体で行ってください|Export logs on the PC itself
ERR_OPEN_COMFY_LOCAL_ONLY|请在电脑本机打开 ComfyUI|ComfyUI は PC 本体で開いてください|Open ComfyUI on the PC itself
ERR_BACKEND_NOT_COMFY|当前后端不是 ComfyUI|現在のバックエンドは ComfyUI ではありません|The current backend is not ComfyUI
ERR_REF_IMAGE_MISSING|这张参考图不在了|この参照画像が見つかりません|Reference image not found
ERR_COVER_LOAD_FAILED|封面暂时无法加载|カバー画像を読み込めません|Could not load cover image
ERR_WEB_LANG_LOCAL_ONLY|仅电脑本机可保存网页语言|言語設定の保存は PC 本体でのみ行えます|Language preference can only be saved on the PC
ERR_WEB_LANG_INVALID|无效的网页语言|無効な言語設定です|Invalid language setting
ERR_INVALID_BACKEND_DIR|选择的目录不是可用的 SD 后端|選択したフォルダーは有効な SD バックエンドではありません|The selected folder is not a valid SD backend
ERR_UPDATE_URL_EMPTY|没有填更新地址|更新 URL が設定されていません|No update URL configured
ERR_ORIGINAL_COVER_UNAVAILABLE|原始封面不可用，请重新选择封面保存原图|元のカバー画像が利用できません。再選択して保存してください|Original cover unavailable; please choose a cover again
ERR_LORA_NO_COVER|这个 LoRA 还没设封面|この LoRA にはカバーが設定されていません|This LoRA has no cover set
ERR_MODEL_NO_COVER|这个底模还没有封面|このモデルにはカバーが設定されていません|This model has no cover set
ERR_IMAGE_NOT_FOUND|图不存在|画像が見つかりません|Image not found
ERR_NO_IMAGES_SELECTED|没有选中任何图片|画像が選択されていません|No images selected
ERR_SETTINGS_PATCH_INVALID|设置补丁必须是对象|設定データはオブジェクト形式である必要があります|Settings update must be a JSON object
ERR_SUBMISSION_ID_CONFLICT|此请求号已用于不同的生成参数，请重新提交|このリクエスト ID は別の生成設定で使用済みです。再送信してください|This submission ID was used with different parameters; please resubmit
ERR_SEED_OUT_OF_RANGE|种子超出支持范围，无法分配连续种子|シード値が範囲外のため連続シードを割り当てできません|Seed out of supported range for consecutive seeds
ERR_CLIENT_EXITING|客户端正在退出|クライアントを終了しています|Client is shutting down
ERR_BACKEND_ALREADY_RUNNING|后端已经在运行|バックエンドはすでに起動しています|Backend is already running
ERR_BACKEND_STARTING|后端启动中…|バックエンドを起動中…|Backend is starting…
ERR_A1111_STILL_RUNNING|A1111 仍在运行，关闭后再启动 ComfyUI|A1111 がまだ実行中です。終了してから ComfyUI を起動してください|A1111 is still running; stop it before starting ComfyUI
ERR_COMFY_PORT_IN_USE|ComfyUI 监听端口已被占用|ComfyUI のポートがすでに使用されています|ComfyUI port is already in use
ERR_RESOURCE_SAFETY_FAILED|资源安全检查失败|リソース安全チェックに失敗しました|Resource safety check failed
ERR_COMFY_NO_LIGHT_CLEANUP|ComfyUI 没有保留已加载底模的轻量缓存回收接口|ComfyUI は軽量キャッシュ解放に対応していません|ComfyUI does not support lightweight cache cleanup
ERR_REMOTE_NO_MAINTENANCE|远端后端不允许本机维护扩展调用|リモートバックエンドではローカル保守拡張を実行できません|Local maintenance extensions cannot run on a remote backend
ERR_LORA_STACK_UNSUPPORTED|后端未启用同名 LoRA 独立加载，请更新维护扩展并重启后端|バックエンドが同名 LoRA の個別読み込みに対応していません。拡張を更新して再起動してください|Backend does not support stacked duplicate LoRAs; update the extension and restart
ERR_LORA_STACK_NO_EVIDENCE|后端没有返回 LoRA 独立加载证据，拒绝把结果记为叠加成功|バックエンドから LoRA 個別読み込みの証跡が返されませんでした|Backend returned no evidence of stacked LoRA loading
ERR_LORA_STACK_MISMATCH|实际加载的 LoRA 份数或独立权重与请求不一致|実際に読み込まれた LoRA 数または重みが要求と一致しません|Loaded LoRA count or weights did not match the request
ERR_CONTROLNET_NO_MODELS|装好了扩展，但 models\\ControlNet 里没有控制模型|拡張は導入済みですが、models\\ControlNet にモデルがありません|Extension is installed, but no control models were found in models\\ControlNet
ERR_COMFY_POSE_PREPROCESSOR_UNSUPPORTED|ComfyUI 尚未迁移所选姿势预处理器|選択したポーズプリプロセッサーは ComfyUI で未対応です|Selected pose preprocessor is not supported in ComfyUI yet
ERR_COMFY_INPUT_NOT_REGISTERED|ComfyUI 未按预期登记输入图|ComfyUI への入力画像登録に失敗しました|ComfyUI did not register the input image as expected
ERR_COMFY_CANCEL_NO_ID|取消任务必须指定 ComfyUI 任务 ID|キャンセルには ComfyUI タスク ID が必要です|A ComfyUI prompt ID is required to cancel
ERR_COMFY_CANCELLED|ComfyUI 任务已取消|ComfyUI タスクをキャンセルしました|ComfyUI task cancelled
ERR_COMFY_NO_OUTPUT|ComfyUI 未返回预期的单张输出图|ComfyUI から期待された出力画像が返されませんでした|ComfyUI did not return the expected output image
ERR_COMFY_POSE_ENV_MISSING|ComfyUI 姿势预处理环境尚未配置|ComfyUI のポーズ前処理環境が未構成です|ComfyUI pose preprocessing environment is not configured
ERR_ADETAILER_MODEL_UNCONFIGURED|所选自动细化模型尚未配置|選択した自動補正モデルが未構成です|Selected detailer model is not configured
ERR_MASK_EMPTY|蒙版没有选中任何像素|マスクに選択された領域がありません|Mask has no painted pixels
ERR_COMFY_BUSY|已有出图台任务正在调用 ComfyUI|別の SD Studio タスクが ComfyUI を使用中です|Another SD Studio task is currently using ComfyUI
ERR_DIMENSION_DIV8|生成尺寸必须为正数且能被 8 整除|生成サイズは 8 の倍数の正の整数にしてください|Generation dimensions must be positive multiples of 8
ERR_I2I_INVALID_PARAMS|图生图需要底图和大于 0、不超过 1 的重绘幅度|画像変換には元画像と 0 より大きく 1 以下のノイズ除去強度が必要です|img2img requires a base image and denoise strength in (0, 1]
ERR_SEED_REQUIRED|提交前必须确定种子|送信前にシード値を確定してください|A seed must be set before submission
ERR_CONTROLNET_RANGE_INVALID|ControlNet 强度或介入范围不合法|ControlNet の強度または適用範囲が不正です|Invalid ControlNet strength or guidance range
ERR_HIRES_DIMENSION_DIV8|高清修复的目标尺寸必须为正数且能被 8 整除|高解像度化の目標サイズは 8 の倍数の正の整数にしてください|High-res target dimensions must be positive multiples of 8
ERR_HIRES_INVALID_PARAMS|高清修复需要正步数和大于 0、不超过 1 的重绘幅度|高解像度化には正のステップ数と 0〜1 の強度が必要です|High-res fix requires positive steps and denoise strength in (0, 1]
ERR_UPSCALE_DIMENSION_INVALID|放大目标尺寸必须为正数|拡大サイズは正の数にしてください|Upscale target dimensions must be positive
ERR_UPSCALE_SOURCE_MISSING|图库里找不到待放大的原图|拡大対象の元画像がギャラリーに見つかりません|Source image for upscaling was not found in the gallery
ERR_BACKEND_NOT_READY_RETRY|后端未就绪，请启动后端后使用原种子重试|バックエンドが準備できていません。起動後に同じシードで再試行してください|Backend is not ready. Start the backend and retry with the original seed
ERR_JOB_SNAPSHOT_MISSING|未找到原任务快照|元のタスクスナップショットが見つかりません|Original job snapshot not found
ERR_POWER_STATUS_FAILED|无法读取系统电源状态|システム電源状態を取得できませんでした|Could not read system power status
ERR_BATTERY_STATUS_UNKNOWN|电池状态未知|バッテリー状態が不明です|Battery status unknown
ERR_BATTERY_LEVEL_UNKNOWN|剩余电量未知|バッテリー残量が不明です|Battery level unknown
ERR_DIMENSION_NOT_INT|尺寸必须是整数|サイズは整数にしてください|Dimensions must be integers
ERR_HIRES_NOT_OBJECT|hires 必须是参数对象|hires はパラメーターオブジェクトである必要があります|hires must be a parameter object
ERR_LORA_WEIGHT_INVALID|LoRA 权重必须是有限数值|LoRA の重みは有限の数値にしてください|LoRA weight must be a finite number
ERR_MODEL_PRESET_NOT_OBJECT|模型参数必须是对象|モデルパラメーターはオブジェクト形式である必要があります|Model parameters must be an object
ERR_CFG_NOT_NUMBER|CFG 必须是数字|CFG は数値にしてください|CFG must be a number
ERR_CFG_OUT_OF_RANGE|CFG 必须在 0～30 之间|CFG は 0〜30 の範囲にしてください|CFG must be between 0 and 30
ERR_LIGHT_CLEANUP_COOLDOWN|轻量清理冷却中|軽量クリーンアップのクールダウン中です|Lightweight cleanup is cooling down
ERR_REMOTE_NO_AUTO_RESTART|远端后端不自动重启|リモートバックエンドは自動再起動しません|Remote backend will not auto-restart
ERR_BACKEND_UNREACHABLE_NO_RESTART|后端不可达，不执行自动重启|バックエンドに到達できないため自動再起動しません|Backend unreachable; skipping auto-restart
ERR_BACKEND_IDLE_UNKNOWN|无法确认后端空闲|バックエンドの待機状態を確認できません|Cannot confirm whether backend is idle
ERR_BACKEND_GENERATING|后端正在出图|バックエンドは現在生成中です|Backend is currently generating
ERR_BACKEND_MAINTENANCE_LOCKED|后端维护锁被占用，不执行重启|保守ロックが使用中のため再起動しません|Backend maintenance lock is busy; skipping restart
ERR_LIGHT_CLEANUP_OK|轻量回收生效|軽量キャッシュ解放が完了しました|Lightweight cache cleanup succeeded
ERR_LIGHT_CLEANUP_INEFFECTIVE|轻量回收未生效，且不满足有界重启条件|軽量解放が効かず、自動再起動の条件も満たしません|Lightweight cleanup had no effect and restart conditions were not met
ERR_BACKEND_BUSY_AFTER_CLEANUP|回收后后端已忙，不执行重启|解放後にバックエンドが使用中になったため再起動しません|Backend became busy after cleanup; skipping restart
ERR_UNLOAD_UNSUPPORTED|后端不支持 unload-checkpoint|バックエンドは unload-checkpoint に未対応です|Backend does not support unload-checkpoint
ERR_CLIENT_GENERATING|本客户端正在跑图|クライアントは現在生成中です|Client is currently generating
ERR_BACKEND_STOPPED|后端没在跑|バックエンドは停止しています|Backend is stopped
ERR_PAIR_DEVICE_NOT_FOUND|名单里没有这台设备。|この端末は一覧にありません。|This device is not in the paired list.
ERR_PAIR_CODE_EXPIRED|配对码不对或者已经过期了 —— 回电脑上重新生成一个。|ペアリングコードが無効か期限切れです。PC で再発行してください。|Pairing code is invalid or expired. Generate a new one on the PC.
ERR_PAIR_CODE_EXHAUSTED|配对码试错次数用完了，回电脑上重新生成一个。|ペアリングコードの試行回数上限に達しました。PC で再発行してください。|Too many failed attempts. Generate a new pairing code on the PC.
ERR_PAIR_MISSING_KEY|请求里既没有 CSR 也没有公钥，配对不了。|リクエストに CSR または公開鍵がありません。|Pairing request is missing a CSR or public key.
ERR_PAIR_CERT_REVOKED|这张证书被撤销过，重新在手机上生成一对新密钥再配对。|この証明書は取り消されています。スマホで鍵を再生成してペアリングしてください。|This certificate was revoked. Generate a new key pair on the phone and pair again.
ERR_MODEL_FILE_NOT_UNIQUE|找不到唯一的本地底模文件|一意のローカルベースモデルファイルが見つかりません|Could not locate a unique local base model file
ERR_MODEL_DIR_NOT_ALLOWED|底模文件不在允许的后端模型目录|モデルファイルが許可されたフォルダー外にあります|Model file is outside the allowed backend model directory
ERR_LORA_NAME_EMPTY|LoRA 名字是空的|LoRA 名が空です|LoRA name is empty
ERR_COVER_FORMAT_UNSUPPORTED|不支持的封面图片格式|未対応のカバー画像形式です|Unsupported cover image format
ERR_TAG_NOT_STRING|标签必须是字符串|タグは文字列にしてください|Tag must be a string
ERR_TAGS_INVALID_TYPE|标签得是字符串或字符串数组|タグは文字列または文字列配列にしてください|Tags must be a string or string array
ERR_TRIGGERS_NOT_STRING|原始触发词数组里必须都是字符串|トリガーワード配列の要素はすべて文字列にしてください|Trigger word array entries must all be strings
ERR_TRIGGERS_INVALID_TYPE|原始触发词得是字符串或字符串数组|トリガーワードは文字列または文字列配列にしてください|Trigger words must be a string or string array
ERR_COVER_REDIRECT_INVALID|封面跳转地址不可用|カバー画像のリダイレクト先が無効です|Cover image redirect URL is invalid
ERR_COVER_URL_INVALID|封面地址无效|カバー画像の URL が無効です|Cover image URL is invalid
ERR_COVER_TIMEOUT|封面请求等待超时|カバー画像の取得がタイムアウトしました|Cover image request timed out
ERR_COVER_NOT_IMAGE|封面未返回可用图片|有効なカバー画像が返されませんでした|Cover response did not contain a valid image
ERR_COVER_TOO_LARGE|封面尺寸过大|カバー画像のサイズが大きすぎます|Cover image is too large
ERR_CATALOG_CURSOR_STALE|翻页条件已变化，请重新搜索|検索条件が変更されました。もう一度検索してください|Pagination cursor is stale; please search again
ERR_MODEL_TYPE_UNSUPPORTED|不支持的模型类型|未対応のモデルタイプです|Unsupported model type
ERR_MANIFEST_NOT_OBJECT|manifest 不是 JSON 对象|manifest が JSON オブジェクトではありません|Release manifest is not a JSON object
ERR_MANIFEST_NO_VERSION|manifest 里没有 version 字段，这是个给客户端用的发布清单吗？|manifest に version フィールドがありません|Release manifest is missing the version field
ERR_BATTERY_LOW|电脑未充电且剩余电量 {percent}%，低于20%，已禁止出图；请接通电源或充电至20%后重试|PC が充電されておらずバッテリー残量 {percent}%（20% 未満）のため生成を停止しました。電源を接続するか充電して再試行してください|PC is unplugged at {percent}% battery (<20%). Generation is blocked; plug in power or charge above 20% and retry
ERR_BATTERY_CHECK_FAILED|无法确认电脑剩余电量，已禁止出图：{detail}|PC のバッテリー残量を確認できないため生成を停止しました：{detail}|Could not verify PC battery level; generation blocked: {detail}
ERR_PAIR_CODE_WRONG|配对码不对，还能试 {left} 次。|ペアリングコードが一致しません。残り {left} 回試行できます。|Incorrect pairing code. {left} attempt(s) left.
ERR_ALREADY_LATEST|已经是最新版本（v{version}）|すでに最新バージョンです（v{version}）|Already up to date (v{version})
ERR_PORT_IN_USE|端口 {port} 被别的程序占着，没启动|ポート {port} は別のプログラムに使用されているため起動できません|Port {port} is in use by another program
ERR_MOBILE_PORT_FAILED|端口 {port} 起不来：{detail}|ポート {port} を開けません：{detail}|Could not start port {port}: {detail}
ERR_NO_BACKEND_FOUND|没找到 SD 后端。{detail}|SD バックエンドが見つかりません。{detail}|No SD backend found. {detail}
ERR_BACKEND_NO_PYTHON|找到了后端目录 {dir}，但里面没有可用的 python|バックエンドフォルダー {dir} に使用可能な Python が見つかりません|Found backend folder {dir}, but no usable Python inside
ERR_BACKEND_TEMP_UNWRITABLE|后端临时目录不可写：{detail}|バックエンドの一時フォルダーに書き込めません：{detail}|Backend temp folder is not writable: {detail}
ERR_BACKEND_CACHE_UNWRITABLE|后端缓存数据库不可写：{detail}|バックエンドのキャッシュ DB に書き込めません：{detail}|Backend cache database is not writable: {detail}
ERR_COMFY_REQUEST_FAILED|ComfyUI 请求失败：{detail}|ComfyUI リクエスト失敗：{detail}|ComfyUI request failed: {detail}
ERR_COMFY_GEN_FAILED|ComfyUI 生成失败：{detail}|ComfyUI 生成失敗：{detail}|ComfyUI generation failed: {detail}
ERR_COMFY_HTTP_ERROR|ComfyUI 接口错误（HTTP {code}）：{detail}|ComfyUI API エラー（HTTP {code}）：{detail}|ComfyUI HTTP {code}: {detail}
ERR_COMFY_TIMEOUT|等待 ComfyUI 任务超时：{detail}|ComfyUI タスク待機がタイムアウトしました：{detail}|Timed out waiting for ComfyUI task: {detail}
ERR_COMFY_WORKFLOW_INVALID|工作流未通过验证：{detail}|ワークフロー検証に失敗しました：{detail}|Workflow validation failed: {detail}
ERR_COMFY_MISSING_RESOURCE|ComfyUI 缺少资源或名字不唯一：{name}|ComfyUI でリソースが見つからないか名前が一意ではありません：{name}|ComfyUI resource missing or ambiguous: {name}
ERR_COMFY_LORA_MISSING|ComfyUI 找不到或无法唯一识别 LoRA：{name}|ComfyUI で LoRA「{name}」が見つからないか一意に特定できません|ComfyUI could not uniquely resolve LoRA: {name}
ERR_COMFY_PREPROC_ENV_MISSING|ComfyUI 预处理环境尚未配置：{module}|ComfyUI の前処理環境が未設定です：{module}|ComfyUI preprocessor environment not configured: {module}
ERR_COMFY_UNSUPPORTED_EXT|ComfyUI 尚未迁移这些扩展：{detail}|ComfyUI では次の拡張機能に未対応です：{detail}|Unsupported extensions in ComfyUI mode: {detail}
ERR_CODEFORMER_FAILED|CodeFormer 修复失败：{detail}|CodeFormer 修復に失敗しました：{detail}|CodeFormer restoration failed: {detail}
ERR_DIMENSION_ALIGN|生成尺寸必须为正数且能被 {alignment} 整除|生成サイズは {alignment} の倍数の正の整数にしてください|Image dimensions must be positive multiples of {alignment}
ERR_HIRES_DIMENSION_ALIGN|高清修复的目标尺寸必须为正数且能被 {alignment} 整除|高解像度化の目標サイズは {alignment} の倍数の正の整数にしてください|High-res target dimensions must be positive multiples of {alignment}
ERR_LORA_INCOMPATIBLE|LoRA「{name}」为 {lora_family}，与当前底模（{model_family}）不兼容，请取消挂载或切换对应底模|LoRA「{name}」（{lora_family}）は現在のベースモデル（{model_family}）と互換性がありません。選択を外すか対応モデルに切り替えてください|LoRA "{name}" ({lora_family}) is incompatible with the current base model ({model_family}). Deselect it or switch models
ERR_LORA_NOT_IN_LIST|LoRA「{name}」不在当前本地资源列表，请刷新资源后重新选择|LoRA「{name}」がローカル一覧に見つかりません。リソースを更新してから選び直してください|LoRA "{name}" is not in the local resource list; refresh resources and select again
ERR_LORA_NOT_SYNCED|LoRA「{name}」尚未导入后端目录，请先同步资源|LoRA「{name}」がバックエンドに未同期です。先にリソースを同期してください|LoRA "{name}" is not synced to the backend folder yet; sync resources first
ERR_MODEL_NOT_FOUND|底模「{model}」当前不存在，请刷新资源后重新选择|ベースモデル「{model}」が見つかりません。リソースを更新して選び直してください|Base model "{model}" was not found; refresh resources and select again
ERR_MODEL_UNSUPPORTED|当前 ComfyUI 工作流不支持 {model} 模型|現在の ComfyUI ワークフローは {model} モデルに未対応です|The current ComfyUI workflow does not support {model} models
ERR_MODEL_MISSING_ASSETS|{model} 缺少必要文件：{files}|{model} に必要なファイルが不足しています：{files}|{model} is missing required files: {files}
ERR_WORKFLOW_NO_CONTROLNET|{workflow} 工作流不支持 ControlNet；请关闭参考图控制或切换到 SDXL 模型|{workflow} ワークフローは ControlNet に未対応です。参照制御をオフにするか SDXL モデルに切り替えてください|{workflow} workflow does not support ControlNet; disable reference control or switch to an SDXL model
ERR_BACKEND_OPTION_MISSING|{label}「{value}」后端未提供，请刷新资源|バックエンドが {label}「{value}」を提供していません。リソースを更新してください|Backend does not provide {label} "{value}"; refresh resources
ERR_CONTROLNET_MODEL_MISSING|ControlNet 模型「{model}」后端未提供|ControlNet モデル「{model}」がバックエンドにありません|ControlNet model "{model}" is unavailable on the backend
ERR_MOSS_ASSETS_REQUIRED|MOSS-Image 需要文本编码器和 VAE|MOSS-Image にはテキストエンコーダーと VAE が必要です|MOSS-Image requires a text encoder and VAE
ERR_MOSS_NO_CONTROLNET|MOSS-Image 工作流不支持现有 ControlNet 控制|MOSS-Image ワークフローは既存の ControlNet 制御に未対応です|MOSS-Image workflow does not support existing ControlNet controls
ERR_ANIMA_SINGLE_CONTROLNET|Anima 每次支持一个 ControlNet 控制|Anima は一度に 1 つの ControlNet 制御のみ対応しています|Anima supports at most one ControlNet control at a time
ERR_CONTROLNET_ANIMA_INCOMPATIBLE|所选控制模型不兼容 Anima|選択した制御モデルは Anima と互換性がありません|The selected control model is incompatible with Anima
ERR_CONTROLNET_PREPROC_UNSUPPORTED|此 ControlNet 预处理器尚未迁移；可使用已处理的控制图|この ControlNet 前処理は未対応です。処理済みの制御画像を使用してください|This ControlNet preprocessor is not supported yet; use a pre-processed control image
ERR_CONTROLNET_CTRLMODE_UNSUPPORTED|此 ControlNet 控制模式尚未迁移|この ControlNet 制御モードは未対応です|This ControlNet control mode is not supported yet
ERR_COMFY_DEPTH_ENV_MISSING|ComfyUI 深度预处理环境尚未配置|ComfyUI の深度前処理環境が未設定です|ComfyUI depth preprocessor environment is not configured
ERR_COMFY_MODEL_REQUIRED|ComfyUI 需要明确选择底模|ComfyUI ではベースモデルの選択が必須です|ComfyUI requires selecting a base model
ERR_COMFY_CLIP_SKIP_UNSUPPORTED|ComfyUI 迁移模式尚未支持自定义 Clip skip|ComfyUI モードではカスタム Clip skip に未対応です|Custom Clip skip is not supported in ComfyUI mode
ERR_MASK_FILL_INVALID|遮罩填充模式不合法|マスク塗りつぶしモードが無効です|Invalid mask fill mode
ERR_BASE_IMAGE_TOO_SMALL|底图太小，无法编码|元画像が小さすぎてエンコードできません|Source image is too small to encode
ERR_GFPGAN_UNSUPPORTED|GFPGAN 后处理尚未迁移|GFPGAN 後処理は未対応です|GFPGAN post-processing is not supported yet
ERR_CODEFORMER_WEIGHT_MISSING|CodeFormer 修复权重尚未安装|CodeFormer 修復モデルが未導入です|CodeFormer restoration weights are not installed
ERR_BACKEND_NOT_RUNNING|后端没在运行，先点「启动后端」|バックエンドが停止中です。先に「バックエンドを起動」を押してください|Backend is not running; click Start Backend first
ERR_PROMPT_EMPTY|提示词是空的|プロンプトが空です|Prompt is empty
ERR_PROMPT_EMPTY_I2I|提示词是空的（图生图也要写「想画成什么」）|プロンプトが空です（画像から生成でも内容を入力してください）|Prompt is empty (describe what to generate for img2img)
ERR_PROMPT_EMPTY_INPAINT|提示词是空的（写「涂过的地方要画成什么」）|プロンプトが空です（塗った箇所に何を描くか入力してください）|Prompt is empty (describe what to paint in the masked area)
ERR_MASK_NOT_DRAWN|先涂抹要改的地方（蒙版是空的）|修正したい箇所を塗ってください（マスクが空です）|Paint the area to edit first (mask is empty)
ERR_MASK_FILENAME_INVALID|蒙版文件名不对|マスクのファイル名が無効です|Invalid mask filename
ERR_NO_CHECKPOINT_INSTALLED|请先安装可用的出图底模|使用可能なベースモデルを導入してください|Please install a compatible base model first
ERR_REF_IMAGE_REQUIRED|请选择一张参考图|参照画像を選択してください|Please choose a reference image
ERR_REF_PARAMS_INVALID|参考图参数必须是对象|参照画像パラメーターの形式が無効です|Reference image parameters must be an object
ERR_REF_FILENAME_INVALID|参考图文件名无效|参照画像のファイル名が無効です|Invalid reference image filename
ERR_GEN_PARAMS_NOT_OBJECT|生成参数必须是对象|生成パラメーターの形式が無効です|Generation parameters must be an object
ERR_FACE_MODEL_REQUIRED|需要安装面部检测模型|顔検出モデルの導入が必要です|Face detection model is required
ERR_HAND_MODEL_REQUIRED|需要安装手部检测模型|手検出モデルの導入が必要です|Hand detection model is required
ERR_CONTROLNET_WEIGHTS_REQUIRED|需要安装对应的 ControlNet 模型和预处理权重|対応する ControlNet モデルと前処理モデルの導入が必要です|Required ControlNet model and preprocessor weights are not installed
ERR_CONTROLNET_UNAVAILABLE|已选择参考图，但 ControlNet 当前不可用|参照画像が選択されていますが、ControlNet は現在利用できません|Reference image selected, but ControlNet is currently unavailable
ERR_CONTROLNET_MODEL_AMBIGUOUS|无法唯一确定适合此控制类型的 ControlNet 模型，请明确选择模型|この制御タイプに適した ControlNet モデルを一意に特定できません。明示的に選択してください|Could not uniquely pick a ControlNet model for this control type; please select one explicitly
ERR_MODEL_FAMILY_UNCONFIRMED|缺少可确认的 Civitai 底模类别|確認可能なベースモデル種別がありません|Missing a confirmed base model architecture
ERR_LORA_LIST_INVALID|LoRA 必须是对象列表|LoRA の指定形式が無効です|LoRAs must be a list of objects
ERR_LORA_GONE_REFRESH|LoRA 已不在本地，请刷新资源|LoRA がローカルに見つかりません。リソースを更新してください|LoRA is no longer on disk; refresh resources
ERR_LORA_FILE_MISSING|没找到这个 LoRA 的文件（可能已经被删了）|この LoRA のファイルが見つかりません（削除された可能性があります）|LoRA file not found (it may have been deleted)
ERR_MODEL_IN_USE|该底模正在当前生成任务中使用，请等待任务结束后再删除|このベースモデルは現在生成中のタスクで使用されています。完了後に削除してください|This base model is currently in use by an active generation job; delete it after the job finishes
ERR_LORA_IN_USE|该 LoRA 正在当前生成任务中使用，请等待任务结束后再删除|この LoRA は現在生成中のタスクで使用されています。完了後に削除してください|This LoRA is currently in use by an active generation job; delete it after the job finishes
ERR_LORA_GROUP_ID_INVALID|衣装组标识缺失或重复，请重新打开编辑窗口|ブロック ID が欠落または重複しています。編集画面を開き直してください|Block IDs are missing or duplicated; reopen the editor
ERR_LORA_STACK_DISABLED|请求含多份同名 LoRA，但本页叠加开关已关闭，请刷新页面后重试|同名 LoRA の重ねがけが含まれていますが設定が無効です。ページを更新して再試行してください|Request includes stacked duplicate LoRAs while LoRA stacking is disabled; refresh and retry
ERR_POSE_NO_PERSON|没读出姿势：图里没有能认出来的人体。|姿勢を検出できませんでした：画像内に人物が見つかりません|Could not detect pose: no person recognized in the image
ERR_POSE_NO_PREPROCESSOR|这台机器的 ControlNet 里没有 openpose 预处理器|この PC の ControlNet に OpenPose 前処理がありません|OpenPose preprocessor is not available on this PC
ERR_COMFY_WORKSPACE_PORT_CONFLICT|ComfyUI 工作区端口不能与出图后端相同|ComfyUI ワークスペースのポートは生成バックエンドと同じにできません|ComfyUI workspace port cannot match the generation backend port
ERR_COMFY_WORKSPACE_PORT_IN_USE|ComfyUI 工作区端口 {port} 已被占用|ComfyUI ワークスペースのポート {port} は使用中です|ComfyUI workspace port {port} is already in use
ERR_COMFY_WORKSPACE_NOT_READY|独立 ComfyUI 工作区未就绪，请查看工作区日志|独立 ComfyUI ワークスペースの準備ができていません。ログを確認してください|Standalone ComfyUI workspace is not ready; check workspace logs
ERR_COMFY_PORTABLE_MISSING|未找到 ComfyUI 便携版：{root}|ComfyUI ポータブル環境が見つかりません：{root}|ComfyUI portable runtime not found: {root}
ERR_UPSCALER_REQUIRED|需要安装放大模型|アップスケールモデルの導入が必要です|An upscaler model is required
ERR_MODEL_NEGATIVE_INVALID|无效的模型负面提示词|モデルのネガティブプロンプトが無効です|Invalid model negative prompt
ERR_MODEL_NOT_FOUND_LOCAL|本机未找到此模型|この PC に該当モデルが見つかりません|Model not found on this PC
ERR_ONLINE_SOURCE_INVALID|在线搜索来源只能是 civitai.com 或 civitai.red|オンライン検索元は civitai.com または civitai.red のみ対応しています|Online search source must be civitai.com or civitai.red
ERR_CATALOG_INVALID_RESPONSE|目录未返回有效结果|オンラインカタログから有効な結果が返りませんでした|Online catalog did not return a valid response
ERR_COVER_BUSY|封面请求较多，请稍后重试|サムネイル要求が集中しています。少し待ってから再試行してください|Cover proxy is busy; please retry shortly
ERR_GALLERY_IMAGE_MISSING|图库里找不到 #{id}|ギャラリーに画像 #{id} が見つかりません|Image #{id} not found in gallery
ERR_BASE_IMAGE_GONE|底图已经不在了：{path}|元画像が見つかりません：{path}|Source image is gone: {path}
ERR_MASK_IMAGE_GONE|蒙版已经不在了：{path}|マスク画像が見つかりません：{path}|Mask image is gone: {path}
ERR_BASE_IMAGE_UNREADABLE|底图读不出来：{detail}|元画像を読み込めません：{detail}|Could not read source image: {detail}
ERR_ORIG_IMAGE_GONE|原图已经不在：{path}|元の画像が見つかりません：{path}|Original image is gone: {path}
ERR_GROUP_NAME_DUPLICATE|组名重复：{name}|ブロック名が重複しています：{name}|Duplicate block name: {name}
ERR_REPARSE_FAILED|重新分流失败：{detail}|再解析に失敗しました：{detail}|Failed to reparse triggers: {detail}
ERR_COVER_GEN_FAILED|封面生成失败：{detail}|サムネイル作成に失敗しました：{detail}|Failed to generate cover: {detail}
ERR_GPU_MUTEX_FAILED|无法创建 GPU 互斥（WinError {error}），已停止派发|GPU 排他ロックの作成に失敗しました（WinError {error}）|Failed to create GPU mutex (WinError {error})
ERR_ADETAILER_WEIGHT_MISSING|未安装自动细化检测权重：{model}|自動補正の検出モデルが未導入です：{model}|Detailer detection weights not installed: {model}
ERR_ADETAILER_DETECT_FAILED|自动细化检测失败：{detail}|自動補正の検出に失敗しました：{detail}|Detailer detection failed: {detail}
ERR_CONTROLNET_MODE_UNSUPPORTED|尚未迁移 ControlNet 缩放模式：{mode}|ControlNet のリサイズモード {mode} は未対応です|ControlNet resize mode not supported yet: {mode}
ERR_CONTROLNET_NOT_READY|ControlNet 扩展没就绪：{detail}|ControlNet 拡張の準備ができていません：{detail}|ControlNet extension is not ready: {detail}
ERR_UNKNOWN_ARCH|未知模型架构：{arch}|不明なモデルアーキテクチャ：{arch}|Unknown model architecture: {arch}
ERR_UNKNOWN_GEN_KIND|未知生成类型：{kind}|不明な生成タイプ：{kind}|Unknown generation type: {kind}
ERR_UNKNOWN_JOB_KIND|未知任务类型：{kind}|不明なタスクタイプ：{kind}|Unknown job type: {kind}
ERR_JOB_ALREADY_STATUS|任务已经 {status} 了|タスクはすでに {status} です|Job is already {status}
ERR_REF_IMAGE_GONE|ControlNet 参考图已不存在：{id}|ControlNet 参照画像が見つかりません：{id}|ControlNet reference image no longer exists: {id}
ERR_GUARD_CRITICAL_TEMP|临界温度 {temp}°C（立即停止线 {critical}°C）|危険温度 {temp}°C（即時停止ライン {critical}°C）|Critical temperature {temp}°C (stop threshold {critical}°C)
ERR_MEMORY_RECOVERY_COOLDOWN|内存恢复冷却中，还需 {seconds} 秒|メモリ回復のクールダウン中です（残り {seconds} 秒）|Memory recovery cooling down ({seconds}s left)
ERR_UPDATE_CHECK_FAILED|检查更新出错：{detail}|更新の確認中にエラーが発生しました：{detail}|Update check failed: {detail}
ERR_UPDATE_HTTP_ERROR|更新地址打不开（HTTP {code}）：{url}|更新 URL を開けません（HTTP {code}）：{url}|Could not open update URL (HTTP {code}): {url}
ERR_UPDATE_CONNECT_FAILED|更新地址连不上：{detail}|更新サーバーに接続できません：{detail}|Could not connect to update source: {detail}
ERR_MANIFEST_WRONG_KIND|这个 manifest 是给 {kind} 用的，不是客户端|この manifest はクライアント用ではなく {kind} 用です|This manifest is for {kind}, not the client
ERR_MANIFEST_INVALID_JSON|manifest 不是合法的 JSON：{detail}|manifest が有効な JSON ではありません：{detail}|Release manifest is not valid JSON: {detail}
ERR_MANIFEST_NOT_FOUND|找不到 manifest：{path}|manifest が見つかりません：{path}|Release manifest not found: {path}
ERR_MANIFEST_UNREADABLE|manifest 读不出来：{detail}|manifest を読み込めません：{detail}|Could not read release manifest: {detail}
ERR_IMPORT_FAILED|导入失败：{detail}|取り込みに失敗しました：{detail}|Import failed: {detail}
ERR_PARAM_RANGE|{name} 必须是 {low}～{high} 的有限数字|{name} は {low}〜{high} の数値にしてください|{name} must be a finite number between {low} and {high}
ERR_PARAM_FINITE|{name} 必须是有限数字|{name} は有限の数値にしてください|{name} must be a finite number
ERR_PARAM_INT_MULTIPLE|{name} 必须是 {min}～{max} 之间、且能被 {multiple} 整除的整数|{name} は {min}〜{max} の間で {multiple} の倍数の整数にしてください|{name} must be an integer between {min} and {max} divisible by {multiple}
ERR_PARAM_INT|{name} 必须是整数|{name} は整数にしてください|{name} must be an integer
ERR_PARAM_REQUIRED_LEN|{label}不能为空，且不能超过 120 个字符|{label}は必須で 120 文字以内にしてください|{label} is required and must be at most 120 characters
ERR_GROUP_NOT_OBJECT|第 {index} 组得是对象|グループ {index} はオブジェクト形式にしてください|Group {index} must be an object
ERR_GROUP_NAME_NOT_STR|第 {index} 组的组名必须是字符串|グループ {index} の名前は文字列にしてください|Group {index} name must be a string
ERR_GROUP_NAME_MISSING|第 {index} 组缺少组名|グループ {index} に名前がありません|Group {index} is missing a name
ERR_GROUP_PROMPTS_INVALID|组「{name}」的提示词得是字符串或数组|グループ「{name}」のプロンプトは文字列または配列にしてください|Group "{name}" prompts must be a string or array
ERR_SETTINGS_INVALID_BACKEND|settings.json 里填的 webui_dir 不是有效的 SD 环境：{path}|settings.json の webui_dir は有効な SD 環境ではありません：{path}|webui_dir in settings.json is not a valid SD environment: {path}
ERR_RECOVERY_CHECK_FAILED|恢复检查失败：{detail}|復旧チェックに失敗しました：{detail}|Recovery check failed: {detail}
ERR_A1111_CONNECT_FAILED|连不上 A1111（{detail}）|A1111 に接続できません（{detail}）|Could not connect to A1111 ({detail})
ERR_COMFY_TEXT_GEN_FAILED|ComfyUI 文本生成失败：{detail}|ComfyUI テキスト生成に失敗しました：{detail}|ComfyUI text generation failed: {detail}
ERR_COMFY_TEXT_NO_OUTPUT|ComfyUI 未返回预期的文本输出|ComfyUI から想定されたテキスト出力が返りませんでした|ComfyUI did not return the expected text output
ERR_COMFY_TEXT_TIMEOUT|等待 ComfyUI 文本生成超时：{detail}|ComfyUI テキスト生成の待機がタイムアウトしました：{detail}|Timed out waiting for ComfyUI text generation: {detail}
ERR_MOSS_TEXT_ENCODER_MISSING|未找到 Qwen3.5 文本编码器（需要安装 {files}）|Qwen3.5 テキストエンコーダーが見つかりません（{files} が必要です）|Qwen3.5 text encoder not found (requires {files})
ERR_MOSS_TEXT_ENCODER_REQUIRED|缺少 Qwen3.5 文本编码器|Qwen3.5 テキストエンコーダーが不足しています|Missing Qwen3.5 text encoder
ERR_MOSS_EXPAND_PROMPT_EMPTY|提示词为空，无法扩写|プロンプトが空のため拡張できません|Prompt is empty and cannot be expanded
ERR_COMFY_RESOURCE_TYPE|ComfyUI 资源字段类型不兼容：{detail}|ComfyUI リソース項目の型に互換性がありません：{detail}|Incompatible ComfyUI resource field type: {detail}
ERR_COMFY_RESOURCE_UNREADABLE|无法读取 ComfyUI 资源：{detail}|ComfyUI リソースを読み込めません：{detail}|Could not read ComfyUI resource: {detail}
ERR_COMFY_STEP_FAILED|ComfyUI {name}失败：{detail}|ComfyUI {name}に失敗しました：{detail}|ComfyUI {name} failed: {detail}
ERR_COMFY_JOB_UNREGISTERED|ComfyUI 任务未登记|ComfyUI タスクが未登録です|ComfyUI task is not registered
ERR_COMFY_SINGLE_QUEUE_ONLY|ComfyUI 请求必须由出图台逐张排队|ComfyUI のリクエストは生成キュー経由で 1 件ずつ実行する必要があります|ComfyUI requests must be queued individually by the studio
ERR_ENGINE_STOPPING_OLD|正在停旧的后端…|既存のバックエンドを停止中…|Stopping previous backend…
ERR_ENGINE_RESTARTING|后端正在重启|バックエンドを再起動中|Backend is restarting
ERR_ENGINE_RESTART_FAILED|重启没成功|再起動に失敗しました|Restart failed
ERR_ENGINE_RESTART_ERROR|重启时出错：{detail}|再起動中にエラーが発生しました：{detail}|Error while restarting: {detail}
ERR_ENGINE_EXTERNAL_COMFY|监听端口的 ComfyUI 由外部启动|このポートの ComfyUI は外部プロセスで起動されています|ComfyUI on this port was started externally
ERR_ENGINE_LIFECYCLE_BUSY|后端生命周期操作进行中|バックエンドの起動・停止処理が進行中です|Backend lifecycle operation is already in progress
ERR_ENGINE_MEM_GUARD_STOPPED|已停止内存保护触发的本机后端；队列保持暂停|メモリ保護のためローカルバックエンドを停止しました。キューは一時停止のままです|Stopped local backend due to memory guard; queue remains paused
ERR_ENGINE_NOT_READY_LOG|后端进程起来了但一直没就绪，看看 data\logs\webui.log|バックエンドプロセスは起動しましたが準備完了になりません。data\logs\webui.log を確認してください|Backend process started but never became ready; check data\logs\webui.log
ERR_JOBS_RESUMED_NO_AUTORETRY|待执行任务继续，失败任务不自动重试|待機中タスクを再開します（失敗タスクは自動再試行しません）|Resuming queued jobs; failed jobs are not retried automatically
ERR_JOB_IMAGE_INCOMPLETE|第 {index} 张未完整保存，可使用原种子重试|{index} 枚目が完全に保存されませんでした。元のシードで再試行できます|Image #{index} was not saved completely; retry with the same seed
ERR_SERVER_ERROR|服务端异常：{detail}|サーバーエラー：{detail}|Server error: {detail}
ERR_A1111_ERROR|A1111 出错：{detail}|A1111 エラー：{detail}|A1111 error: {detail}
ERR_FAVORITE_SAVE_FAILED|保存收藏状态失败：{detail}|お気に入り状態の保存に失敗しました：{detail}|Failed to save favorite state: {detail}
ERR_QUIT_LOCAL_ONLY|请在电脑本机退出出图台|クライアントの終了は PC 本体から操作してください|Quit the studio client from the host PC
ERR_THUMB_UNAVAILABLE|缩略图不可用|サムネイルを利用できません|Thumbnail is unavailable
ERR_ORIG_FILE_MISSING|这张图的原文件已经不在了|この画像の元ファイルが見つかりません|Original file for this image is missing
ERR_BATCH_LIMIT_EXCEEDED|每次最多处理 {limit} 张图片，请分批重试|一度に処理できるのは最大 {limit} 枚です。分けて再試行してください|At most {limit} images can be processed at once; retry in smaller batches
ERR_SELECTED_IMAGES_GONE|选中的图都不在了|選択した画像はすでに見つかりません|None of the selected images exist anymore
ERR_DIR_OPEN_FORBIDDEN|不能打开这个目录|このフォルダーは開けません|Cannot open this folder
ERR_EXPLORER_OPEN_FAILED|打不开资源管理器：{detail}|エクスプローラーを開けません：{detail}|Could not open File Explorer: {detail}
ERR_CONTROLNET_STEP_ORDER|ControlNet 开始介入不能晚于结束介入|ControlNet の開始タイミングは終了より後にできません|ControlNet start step cannot be later than end step
ERR_COMFY_TARGET_EXISTS|ComfyUI 目标目录已有同名文件：{path}|ComfyUI の保存先に同名ファイルがすでに存在します：{path}|A file with the same name already exists in the ComfyUI folder: {path}
ERR_DOWNLOAD_RATE_LIMITED|下载源限流或下载中，暂缓头探测|ダウンロード元の制限または通信中のためヘッダー確認を一時保留しています|Download source is rate-limited or busy; deferring header probe
ERR_DOWNLOAD_CHECKING_OTHER|正在检查其他版本，请稍后重试|別バージョンを確認中です。少し待ってから再試行してください|Checking another version; please retry shortly
ERR_DOWNLOAD_TEMP_IN_USE|下载临时文件仍被占用，释放文件后再删除任务|一時ファイルが使用中です。解放されてからタスクを削除してください|Temporary download file is still in use; retry deletion once released
ERR_COVER_TOO_MANY_REDIRECTS|封面跳转次数过多|サムネイルのリダイレクト回数が多すぎます|Too many redirects while loading cover
`.trim().split(/\r?\n/).map(line => {
    const [code, zh, ja, en] = line.split("|");
    return [code.trim(), {zh, ja, en}];
  }));

  function formatErrorCode(code, params) {
    const entry = code && errorCodes.get(String(code));
    if (!entry) return "";
    const template = entry[current] || entry.en || entry.zh || "";
    const data = params && typeof params === "object" ? params : {};
    return template.replace(/\{(\w+)\}/g, (token, key) => {
      if (!Object.hasOwn(data, key)) return token;
      const raw = String(data[key]);
      return ["lora_family", "model_family", "label", "workflow"].includes(key) && words.has(raw)
        ? translate(raw) : raw;
    });
  }

  const errorReasons = [
    [/显存|CUDA.*(?:memory|alloc)|outofmemoryerror|out of GPU memory/i, "显存不足"],
    [/内存不足|out of memory|memoryerror|not enough memory/i, "系统内存不足"],
    [/请求超时|timed out|read timeout|connect timeout/i, "请求超时"],
    [/连不上|连接.*失败|无法连接|connection refused|failed to fetch|network error|ECONN/i, "无法连接后端"],
    [/no space left|disk full|磁盘空间不足|WinError 112/i, "没有足够的磁盘空间"],
    [/permission denied|access is denied|WinError 5|权限不足/i, "权限不足"],
    [/no such file|file not found|WinError 2/i, "文件不存在或不可访问"],
    [/端口 .* 被 .* 占着，没敢动它/i, "端口被其他程序占用，未停止"],
    [/结束了 pid .*，但端口 .* 还没释放/i, "后端进程已结束，但端口尚未释放"],
    [/invalid (?:parameter|argument)|validation error/i, "请求参数有误"],
  ];

  function errorText(reason, code, params) {
    if (reason && typeof reason === "object") {
      const obj = reason;
      const objCode = code || obj.error_code || obj.code;
      const objParams = params || obj.error_params || obj.params;
      const formatted = formatErrorCode(objCode, objParams);
      if (formatted) return formatted;
      reason = obj.error || obj.reason || obj.message || "";
    } else if (code) {
      const formatted = formatErrorCode(code, params);
      if (formatted) return formatted;
    }
    const original = String(reason || "").trim();
    if (!original) return translate("后端未提供失败原因");
    if (words.has(original)) return translate(original);
    const dynamic = translate(original);
    if (dynamic && dynamic !== original) return dynamic;
    const matched = errorReasons.find(([pattern]) => pattern.test(original));
    if (matched) return translate(matched[1]);
    if (current === "zh" && /[\u4e00-\u9fff]/.test(original)) return original;
    // Fallback keeps the real error summary and never swallows a clear error into unknown reason.
    console.warn("SD Studio:", original);
    const compact = original.replace(/\s+/g, " ").slice(0, 220);
    if (current === "ja") return `エラー詳細：${compact}`;
    if (current === "en") return `Error: ${compact}`;
    return `错误详情：${compact}`;
  }

  const originals = new WeakMap();
  const attrs = ["title", "placeholder", "aria-label", "alt"];
  // Body text in these regions comes from prompts, files, models, or user content.
  const dataText = "script,style,textarea,pre,code,[contenteditable],[data-ui-raw],.lc-name,.lc-ver,.lora-name,.lora-trig,.oc-words,.lib-en,.lib-jp,.custom-text,.src-text,.address,.mono,.link,.fingerprint,#screenInfo,#mobileLogs";

  function update(node, key, value, write) {
    if (value == null) return;
    let tracked = originals.get(node);
    const old = tracked?.[key];
    const source = old?.rendered === value ? old.source : value;
    const rendered = translate(source);
    if (!old && rendered === value && !words.has(source.trim().replace(/\s+/g, " "))) return;
    if (!tracked) originals.set(node, tracked = Object.create(null));
    tracked[key] = {source, rendered};
    if (rendered !== value) write(rendered);
  }
  function textNode(node) {
    const parent = node.parentElement;
    if (!parent || parent.closest(dataText)) return;
    // Decorative dividers are drawn with borders so font substitution does not render them as a string of text symbols.
    const marker = node.data.trim();
    if (/^(?:[-_─━]{3,}|[—–]{2,})$/.test(marker)
        && parent.matches("p,div,span") && !parent.classList.contains("code")
        && parent.childNodes.length === 1) {
      const line = document.createElement("span");
      line.className = "ui-divider"; line.setAttribute("role", "separator");
      node.replaceWith(line);
      return;
    }
    update(node, "text", node.data, value => {
      if (parent.tagName === "OPTION" && !parent.hasAttribute("value")) parent.value = parent.textContent;
      node.data = value;
    });
  }
  function attributes(node) {
    if (node.matches(dataText) && node.tagName !== "TEXTAREA") return;
    for (const name of attrs) update(node, name, node.getAttribute(name), value => node.setAttribute(name, value));
  }
  function scan(node) {
    if (node.nodeType === Node.TEXT_NODE) return textNode(node);
    if (node.nodeType !== Node.ELEMENT_NODE) return;
    attributes(node);
    const walker = document.createTreeWalker(node, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    const nodes = [];
    for (let child = walker.nextNode(); child; child = walker.nextNode()) nodes.push(child);
    for (const child of nodes) {
      if (child.nodeType === Node.TEXT_NODE) textNode(child);
      else attributes(child);
    }
  }
  function refresh() {
    current = setting === "system" ? systemLanguage() : setting;
    root.lang = current === "zh" ? "zh-CN" : current;
    if (android) shell?.setUiLocale?.(current);
    document.querySelectorAll("[data-ui-language]").forEach(control => { control.value = setting; });
    scan(root);
    document.dispatchEvent(new CustomEvent("sd-languagechange", {detail: {language: current}}));
  }
  window.SDLanguage = {t: translate, error: errorText, refresh};
  document.addEventListener("DOMContentLoaded", () => {
    for (const control of document.querySelectorAll("[data-ui-language]")) {
      if (android) control.add(new Option("跟随系统", "system"));
      for (const [key, label] of Object.entries(choices)) control.add(new Option(label, key));
      control.addEventListener("change", () => {
        setting = control.value;
        saveLanguage(setting);
        refresh();
      });
    }
    refresh();
    // Write persistent cookie preferences back to the server to recover saves that were incomplete before restart.
    if (desktopStore && root.dataset.webLanguage !== setting) saveDesktopLanguage(setting);
    if (desktopStore) {
      try { localStorage.setItem(storageKey, setting); } catch (_) { /* Cookies and server still save preferences. */ }
      document.cookie = `${storageKey}=${setting}; Max-Age=31536000; Path=/; SameSite=Strict`;
    }
    if (android && !nativeSetting()) {
      try {
        const previous = localStorage.getItem(storageKey);
        if (previous === "system" || Object.hasOwn(choices, previous)) saveLanguage(previous);
      } catch (_) { /* No legacy preferences to migrate. */ }
    }
    new MutationObserver(changes => {
      for (const change of changes) {
        if (change.type === "attributes") attributes(change.target);
        else if (change.type === "characterData") textNode(change.target);
        else change.addedNodes.forEach(scan);
      }
    }).observe(root, {subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: attrs});
    document.addEventListener("visibilitychange", () => {
      if (setting === "system" && !document.hidden && current !== systemLanguage()) refresh();
    });
  });
})();
